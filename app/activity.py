"""Opt-in Windows activity sampling and manual time logs."""

from collections import Counter
from datetime import datetime, timedelta
from heapq import heappop, heappush
import os


TYPES = ("focus", "meeting", "offline", "break")
DEFAULTS = {"activity_mode": "off", "activity_titles": "off"}


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS office_activity (
            id INTEGER PRIMARY KEY AUTOINCREMENT, start TEXT NOT NULL, end TEXT NOT NULL,
            kind TEXT NOT NULL, process TEXT NOT NULL, detail TEXT NOT NULL, source TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS office_activity_start ON office_activity(start, end);
    """)


def preferences(db):
    return {**DEFAULTS, **dict(db.execute("SELECT key,value FROM preferences WHERE key LIKE 'activity_%'"))}


def configure(db, mode, titles):
    if mode not in ("off", "idle", "apps"):
        raise ValueError("Choose Off, Idle only or App names.")
    db.executemany("INSERT OR REPLACE INTO preferences VALUES (?,?)",
                   [("activity_mode", mode), ("activity_titles", "on" if mode == "apps" and titles else "off")])


def log_manual(db, start, end, kind, detail):
    if start >= end or end - start > timedelta(hours=48) or kind not in TYPES or len(detail) > 200:
        raise ValueError("Enter a valid activity, start and end within 48 hours, and a short note.")
    db.execute("INSERT INTO office_activity(start,end,kind,process,detail,source) VALUES (?,?,?,?,?,'manual')",
               (start.isoformat(), end.isoformat(), kind, "", detail))


def sample(now, include_apps, include_titles):
    import ctypes
    from ctypes import wintypes as win
    from pathlib import PureWindowsPath

    class LastInput(ctypes.Structure):
        _fields_ = [("size", win.UINT), ("ticks", win.DWORD)]

    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user.GetForegroundWindow.restype = win.HWND
    user.GetWindowThreadProcessId.argtypes = (win.HWND, ctypes.POINTER(win.DWORD))
    user.GetWindowTextW.argtypes = (win.HWND, win.LPWSTR, ctypes.c_int)
    kernel.OpenProcess.argtypes = (win.DWORD, win.BOOL, win.DWORD)
    kernel.OpenProcess.restype = win.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = (win.HANDLE, win.DWORD, win.LPWSTR, ctypes.POINTER(win.DWORD))
    kernel.CloseHandle.argtypes = (win.HANDLE,)
    if not user.GetForegroundWindow():
        return None
    info = LastInput(ctypes.sizeof(LastInput), 0)
    if not user.GetLastInputInfo(ctypes.byref(info)):
        return None
    idle = ((kernel.GetTickCount() - info.ticks) & 0xFFFFFFFF) // 1000
    if idle >= 300:
        return now, "idle", "", ""
    if not include_apps:
        return now, "active", "", ""
    window = user.GetForegroundWindow()
    pid = win.DWORD()
    user.GetWindowThreadProcessId(window, ctypes.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid)
    process = ""
    if handle:
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            length = win.DWORD(len(buffer))
            if kernel.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(length)):
                process = PureWindowsPath(buffer.value).name.lower()
        finally:
            kernel.CloseHandle(handle)
    detail = ""
    if include_titles and window:
        buffer = ctypes.create_unicode_buffer(201)
        user.GetWindowTextW(window, buffer, len(buffer))
        detail = buffer.value
    kind = "focus" if process in ("code.exe", "devenv.exe", "pycharm64.exe") else "active"
    return now, kind, process, detail


def record(db, previous, current, calendar):
    start, kind, process, detail = previous
    end = current[0]
    if not timedelta(0) < end - start <= timedelta(seconds=25):
        return
    if kind != "idle" and process in ("teams.exe", "ms-teams.exe", "zoom.exe") and calendar:
        kind = "meeting"
    old = db.execute("""
        SELECT id FROM office_activity WHERE source='sample' AND end=? AND kind=? AND process=? AND detail=?
        ORDER BY id DESC LIMIT 1
    """, (start.isoformat(), kind, process, detail)).fetchone()
    if old:
        db.execute("UPDATE office_activity SET end=? WHERE id=?", (end.isoformat(), old[0]))
    else:
        db.execute("INSERT INTO office_activity(start,end,kind,process,detail,source) VALUES (?,?,?,?,?,'sample')",
                   (start.isoformat(), end.isoformat(), kind, process, detail))


def retention(db, now):
    cutoff = (now - timedelta(days=14)).isoformat()
    db.execute("DELETE FROM office_activity WHERE source='sample' AND end<=?", (cutoff,))
    db.execute("UPDATE office_activity SET start=? WHERE source='sample' AND start<?", (cutoff, cutoff))


def report(db, start, end):
    clips = []
    for row in db.execute("SELECT * FROM office_activity WHERE start<? AND end>? ORDER BY start,id",
                          (end.isoformat(), start.isoformat())):
        clips.append((max(start, datetime.fromisoformat(row["start"])),
                      min(end, datetime.fromisoformat(row["end"])), dict(row)))
    starts = {}
    for first, last, row in clips:
        starts.setdefault(first, []).append((row["source"] != "manual", -row["id"], last, row))
    points = sorted(set(starts) | {last for _, last, _ in clips})
    totals, apps = Counter(), Counter()
    active = []
    for first, last in zip(points, points[1:]):
        for interval in starts.get(first, ()):
            heappush(active, interval)
        while active and active[0][2] <= first:
            heappop(active)
        if not active:
            continue
        chosen = active[0][3]
        seconds = (last - first).total_seconds()
        totals[chosen["kind"]] += seconds
        if chosen["process"]:
            apps[chosen["process"]] += seconds
    return totals, apps.most_common(8), [row for _, _, row in clips]


def monitor(tracker, stop):
    if os.name != "nt":
        return
    from app.office_calendar import events
    from sqlite3 import Error
    from zoneinfo import ZoneInfo

    previous, previous_settings, last_cleaned = None, None, None
    while not stop.is_set():
        try:
            now = tracker.utc_now()
            with tracker.connect() as db:
                prefs = preferences(db)
                mode = prefs["activity_mode"]
                if last_cleaned != now.date():
                    retention(db, now)
                    last_cleaned = now.date()
                current = sample(now, mode == "apps", prefs["activity_titles"] == "on") if mode != "off" else None
                if previous and current and prefs == previous_settings:
                    zone = ZoneInfo(tracker.preferences()["timezone"])
                    calendar = events(db, previous[0], now, zone)
                    record(db, previous, current, [event for event in calendar if event["busy"]])
                previous, previous_settings = current, prefs
        except (Error, OSError):
            previous = None
        stop.wait(10)
