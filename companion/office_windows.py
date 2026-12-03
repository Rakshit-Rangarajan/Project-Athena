"""Global shortcuts and optional local Windows speech."""

import argparse
import ctypes
from datetime import datetime, timedelta
from ctypes import wintypes
import os
from pathlib import Path
import queue
import re
import struct
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog
import webbrowser

from app.jira_quick_connect import load_connection
from app.jira_worklog import JiraClient, JiraError
from app.local_model import speak_wav
from companion.windows_alerts import Companion


HOTKEYS = {
    "PALETTE": "Ctrl+Alt+A", "CAPTURE": "Ctrl+Alt+Q", "SNOOZE": "Ctrl+Alt+S",
    "COMPLETE": "Ctrl+Alt+Enter", "VOICE": "Ctrl+Alt+V",
}
WORKLOG_COMMAND = "log my work"
ISSUE_KEY = re.compile(r"\b[A-Z][A-Z0-9]+-[1-9][0-9]*\b")


def suggest_worklog_issue(description):
    """Return a single explicit issue key, or leave the activity unmapped."""
    candidates = set(ISSUE_KEY.findall(description.upper()))
    return next(iter(candidates)) if len(candidates) == 1 else None


MODIFIERS = {"ctrl": 2, "alt": 1, "shift": 4, "win": 8}
VOICE_COMMANDS = {
    "plan my day": "/office", "show calendar": "/calendar", "show goals": "/goals",
    "show commitments": "/?view=today", "show reminders": "/?view=reminders",
    "show activity": "/activity", "show my brief": "/office#daily-brief",
}


def parse_hotkey(value):
    pieces = [part.strip().lower() for part in value.split("+")]
    control, key = pieces[:-1], pieces[-1]
    if not control or any(mod not in MODIFIERS for mod in control) or len(set(control)) != len(control):
        raise ValueError("Use modifiers followed by a letter, number, or Enter.")
    if key == "enter":
        virtual = 13
    elif len(key) == 1 and key.isascii() and key.isalnum():
        virtual = ord(key.upper())
    else:
        raise ValueError("Use modifiers followed by a letter, number, or Enter.")
    return 0x4000 | sum(MODIFIERS[mod] for mod in control), virtual


def hotkey_listener(stop, out):
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
    user.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
    user.PeekMessageW.argtypes = (ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT,
                                  wintypes.UINT, wintypes.UINT)
    out.put(("info", "Global shortcuts ready."))
    registered, conflicts = {}, []
    for index, (action, default) in enumerate(HOTKEYS.items(), 1):
        value = os.getenv("ATHENA_HOTKEY_" + action, default)
        if not value:
            continue
        try:
            flags, virtual = parse_hotkey(value)
        except ValueError:
            conflicts.append(value)
            continue
        if user.RegisterHotKey(None, index, flags, virtual):
            registered[index] = action
        else:
            conflicts.append(value)
    if conflicts:
        out.put(("info", "Unavailable shortcuts: " + ", ".join(conflicts)))
    try:
        message = wintypes.MSG()
        while not stop.wait(0.05):
            while user.PeekMessageW(ctypes.byref(message), None, 0x0312, 0x0312, 1):
                if action := registered.get(message.wParam):
                    out.put(("action", action))
    finally:
        for index in registered:
            user.UnregisterHotKey(None, index)


def powershell(script, *, environment=None, timeout=15):
    executable = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    return subprocess.run([str(executable), "-NoProfile", "-NonInteractive", "-Command",
                           "$ErrorActionPreference='Stop'; " + script],
        capture_output=True, text=True, timeout=timeout,
        env=environment, creationflags=subprocess.CREATE_NO_WINDOW, check=True)


def recognize(*, dictation=False):
    if dictation:
        grammar = '$engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar)); '
    else:
        phrases = ','.join(f"'{phrase}'" for phrase in (*VOICE_COMMANDS, WORKLOG_COMMAND))
        grammar = (
            "$words = New-Object System.Speech.Recognition.Choices; "
            f"$words.Add([string[]]@({phrases})); "
            "$builder = New-Object System.Speech.Recognition.GrammarBuilder; "
            "$builder.Culture = $engine.RecognizerInfo.Culture; $builder.Append($words); "
            "$engine.LoadGrammar((New-Object System.Speech.Recognition.Grammar($builder))); "
        )
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine; "
        + grammar +
        "$engine.SetInputToDefaultAudioDevice(); "
        "$result = $engine.Recognize([TimeSpan]::FromSeconds(5)); "
        "if ($result -and $result.Confidence -ge 0.55) { Write-Output $result.Text }; "
        "$engine.Dispose()"
    )
    heard = powershell(script).stdout.strip()
    return heard if dictation else heard.lower()


def recognition_action(out):
    try:
        heard = recognize()
        if heard in VOICE_COMMANDS:
            out.put(("open", VOICE_COMMANDS[heard]))
        elif heard == WORKLOG_COMMAND:
            out.put(("worklog_prompt", None))
        else:
            out.put(("info", "No command recognized. Try “show calendar” or “plan my day”."))
    except (subprocess.SubprocessError, OSError):
        out.put(("info", "Windows Speech Recognition is unavailable for the current microphone or language."))


def wake_listener(stop, out):
    key, keyword = os.getenv("ATHENA_PICOVOICE_KEY"), os.getenv("ATHENA_WAKE_KEYWORD")
    if not key or not keyword or not Path(keyword).is_file():
        out.put(("info", "Wake word needs a Picovoice key and Windows keyword file."))
        return
    try:
        import pvporcupine
        import sounddevice

        detector = pvporcupine.create(access_key=key, keyword_paths=[keyword])
        try:
            out.put(("info", "Wake word listening locally."))
            while not stop.is_set():
                with sounddevice.RawInputStream(samplerate=detector.sample_rate, channels=1,
                        dtype="int16", blocksize=detector.frame_length) as mic:
                    while not stop.is_set():
                        raw, overflow = mic.read(detector.frame_length)
                        if not overflow and detector.process(struct.unpack(f"<{detector.frame_length}h", raw)) >= 0:
                            break
                if not stop.is_set():
                    recognition_action(out)
        finally:
            detector.delete()
    except Exception:
        out.put(("info", "The wake word could not start. Check the microphone, key and keyword file."))


def playback(text):
    import winsound

    try:
        winsound.PlaySound(speak_wav(text), winsound.SND_MEMORY)
    except Exception:
        environment = {**os.environ, "ATHENA_SPEAK_TEXT": text}
        powershell("Add-Type -AssemblyName System.Speech; "
                   "$speaker = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                   "$speaker.Speak($env:ATHENA_SPEAK_TEXT); $speaker.Dispose()",
                   environment=environment, timeout=25)


class OfficeCompanion(Companion):
    def __init__(self, root, port, wake):
        self.stop = threading.Event()
        self.events = queue.SimpleQueue()
        self.pending_voice = set()
        self.voice_queue = queue.Queue()
        self.listening = None
        self.gap = None
        super().__init__(root, port)
        root.title("Athena Office companion")
        self.detail = tk.StringVar(value="")
        tk.Label(root, textvariable=self.detail, wraplength=360).pack(pady=4, padx=12)
        tk.Button(root, text="Open command palette", command=lambda: self.open("/office#commands")).pack(pady=4)
        self.gap_button = tk.Button(root, text="What were you doing?", command=self.listen_for_gap)
        if self.gap:
            self.gap_button.pack(pady=4)
        if not wake:
            tk.Button(root, text="Listen for a command", command=self.listen).pack(pady=4)
        root.protocol("WM_DELETE_WINDOW", self.close)
        threading.Thread(target=hotkey_listener, args=(self.stop, self.events), daemon=True).start()
        threading.Thread(target=self.speech_worker, daemon=True).start()
        if wake:
            threading.Thread(target=wake_listener, args=(self.stop, self.events), daemon=True).start()
        root.after(100, self.drain)

    def close(self):
        self.stop.set()
        self.voice_queue.put(None)
        self.root.destroy()

    def listen(self):
        if self.listening is None or not self.listening.is_alive():
            self.detail.set("Listening for a supported command…")
            self.listening = threading.Thread(target=recognition_action, args=(self.events,), daemon=True)
            self.listening.start()

    def open(self, path):
        webbrowser.open(self.base + path)

    def request(self, path, fields=None):
        if path != "/alerts":
            return super().request(path, fields)
        snapshot = super().request("/desktop/alerts")
        gap = snapshot.get("gap")
        if gap != self.gap:
            self.gap = gap
            self.events.put(("gap_changed", gap))
        for item in snapshot["voice"]:
            if item["id"] not in self.pending_voice:
                self.pending_voice.add(item["id"])
                self.voice_queue.put(item)
        return snapshot

    def post(self, path, **fields):
        token = super().request("/companion-token")["csrf"]
        return super().request(path, {"csrf": token, **fields})

    def speech_worker(self):
        while not self.stop.is_set():
            item = self.voice_queue.get()
            if item is None or self.stop.is_set():
                return
            try:
                # Recheck that snooze, dismissal or quiet hours did not change while queued.
                current = super().request("/desktop/alerts")
                if any(row["id"] == item["id"] for row in current["voice"]):
                    playback(item["text"])
                    self.post("/desktop/spoken", id=item["id"])
            except Exception:
                self.events.put(("info", "Speech playback could not finish."))
            finally:
                self.events.put(("spoken", item["id"]))

    def hotkey(self, action):
        if action in ("PALETTE", "CAPTURE"):
            self.open("/office#commands" if action == "PALETTE" else "/office#capture-title")
        elif action == "SNOOZE":
            alerts = self.request("/alerts")["alerts"]
            if alerts:
                self.act(min(alerts, key=lambda alert: alert["deadline"]), "snooze")
            else:
                self.detail.set("No due reminders to snooze.")
        elif action == "COMPLETE":
            task = self.request("/desktop/top").get("task")
            if task and messagebox.askyesno("Complete commitment", f'Mark “{task["title"]}” complete?', parent=self.root):
                self.post("/status", id=task["id"], status="completed")
            elif not task:
                self.detail.set("No open commitments to complete.")
        elif action == "VOICE":
            self.post("/desktop/toggle-voice")
            self.detail.set("Spoken reminders toggled. See Voice settings for the current state.")

    def listen_for_gap(self):
        if not self.gap or (self.listening and self.listening.is_alive()):
            return
        gap = self.gap.copy()
        self.detail.set("Describe the activity, or type your answer after dictation.")
        self.listening = threading.Thread(target=self.dictate_gap, args=(gap,), daemon=True)
        self.listening.start()

    def dictate_gap(self, gap):
        try:
            transcript = recognize(dictation=True)
        except (subprocess.SubprocessError, OSError):
            transcript = ""
        self.events.put(("gap_review", (gap, transcript)))

    def review_gap(self, gap, transcript):
        start, end = (datetime.fromisoformat(gap[key]).astimezone() for key in ("start", "end"))
        answer = simpledialog.askstring(
            "Unexplained time", f"What were you doing from {start:%H:%M} to {end:%H:%M}?",
            initialvalue=transcript or "", parent=self.root,
        )
        try:
            if answer and answer.strip():
                if len(answer.strip()) > 200:
                    self.detail.set("Use up to 200 characters to describe the activity.")
                    return
                self.post("/desktop/gap-confirm", id=gap["id"], detail=answer.strip())
                self.detail.set("Activity saved. See the Activity page for the result.")
            elif messagebox.askyesno("Unexplained time", "Dismiss this gap?", parent=self.root):
                self.post("/desktop/gap-dismiss", id=gap["id"])
        except (OSError, ValueError):
            self.detail.set("Could not update the gap. Try again in Activity.")

    def listen_for_worklog(self):
        try:
            description = recognize(dictation=True)
        except (subprocess.SubprocessError, OSError):
            description = ""
        self.events.put(("worklog_review", description))

    def review_worklog(self, transcript):
        description = simpledialog.askstring(
            "Review work activity", "What were you working on?",
            initialvalue=transcript, parent=self.root,
        )
        if not description or not description.strip():
            self.detail.set("Work activity review cancelled.")
            return
        self.detail.set("Searching Jira for matching issues…")
        threading.Thread(target=self.find_worklog_issues, args=(description.strip(),), daemon=True).start()

    def find_worklog_issues(self, description):
        try:
            connection = load_connection()
        except Exception:
            self.events.put(("info", "Saved Jira settings could not be opened. Open Jira Quick Connect."))
            return
        if connection is None:
            self.events.put(("info", "Open Jira Quick Connect from the Start menu to connect Jira."))
            return
        client = JiraClient(connection)
        try:
            issues = client.find_issues(description, suggest_worklog_issue(description))
        except (JiraError, KeyError, TypeError) as error:
            self.events.put(("info", str(error) if isinstance(error, JiraError) else "Unexpected Jira issue response."))
            return
        self.events.put(("worklog_matches", (client, description, issues)))

    def confirm_worklog(self, client, description, issues):
        if not issues:
            self.detail.set("No Jira issues matched. Try a more specific description or say the issue key.")
            return
        if len(issues) == 1:
            key, title = issues[0]
        else:
            choices = "\n".join(f"{number}. {key} — {title}"
                                for number, (key, title) in enumerate(issues, 1))
            selection = simpledialog.askinteger(
                "Choose a Jira issue", choices, minvalue=1, maxvalue=len(issues), parent=self.root,
            )
            if selection is None:
                self.detail.set("Work logging cancelled.")
                return
            key, title = issues[selection - 1]
        minutes = simpledialog.askinteger(
            "Worklog duration", f"How many minutes did you spend on {key} — {title}?",
            minvalue=1, maxvalue=1440, parent=self.root,
        )
        if minutes is None:
            self.detail.set("Work logging cancelled.")
            return
        started = datetime.now().astimezone() - timedelta(minutes=minutes)
        if not messagebox.askyesno(
            "Confirm Jira worklog",
            f"Log {minutes} minutes on {key} — {title}?\n"
            f"Start: {started:%Y-%m-%d %H:%M %Z}\n\n{description}",
            default=messagebox.NO, parent=self.root,
        ):
            self.detail.set("Work logging cancelled.")
            return
        self.detail.set(f"Submitting worklog to {key}…")
        threading.Thread(
            target=self.submit_worklog, args=(client, key, description, minutes, started), daemon=True,
        ).start()

    def submit_worklog(self, client, key, description, minutes, started):
        try:
            worklog = client.log_work(key, description, minutes, started)
        except (JiraError, KeyError, TypeError):
            self.events.put(("info", f"Could not confirm the worklog on {key}. Check Jira before trying again."))
            return
        self.events.put(("info", f"Logged {minutes} minutes on {key} (worklog {worklog})."))

    def drain(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "spoken":
                    self.pending_voice.discard(value)
                elif kind == "gap_changed":
                    if value:
                        self.gap_button.pack(pady=4)
                    else:
                        self.gap_button.pack_forget()
                elif kind == "gap_review":
                    self.review_gap(*value)
                elif kind == "open":
                    self.open(value)
                elif kind == "worklog_prompt":
                    self.detail.set("What were you working on? Describe your activity now.")
                    threading.Thread(
                        target=self.listen_for_worklog, daemon=True,
                    ).start()
                elif kind == "worklog_review":
                    self.review_worklog(value)
                elif kind == "worklog_matches":
                    self.confirm_worklog(*value)
                elif kind == "action":
                    try:
                        self.hotkey(value)
                    except (OSError, ValueError):
                        self.detail.set("Athena is unavailable. Start the office server first.")
                else:
                    self.detail.set(value)
        except queue.Empty:
            self.root.after(100, self.drain)


def run():
    if sys.platform != "win32":
        raise SystemExit("The office companion supports Windows.")
    parser = argparse.ArgumentParser(description="Athena Windows office companion")
    parser.add_argument("--port", type=int, default=int(os.environ.get("ASSISTANT_PORT", "49173")))
    parser.add_argument("--wake", action="store_true", help="Start configured wake-word detection.")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Invalid port")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    lock = kernel.CreateMutexW(None, False, f"Local\\AthenaOfficeCompanion-{args.port}")
    if not lock:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if ctypes.get_last_error() == 183:
            raise SystemExit("Athena's companion is already open for this port.")
        root = tk.Tk()
        OfficeCompanion(root, args.port, args.wake)
        root.mainloop()
    finally:
        kernel.CloseHandle(lock)


if __name__ == "__main__":
    run()
