import datetime as dt
from http.client import HTTPConnection
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from app import activity, main as tracker, office, office_calendar
from test_tracker import m as legacy
import test_http


@unittest.skipUnless(importlib.util.find_spec("fastapi"), "Install requirements-web.txt")
class OfficeHTTPTest(unittest.TestCase):
    def setUp(self):
        import uvicorn
        from app.web import create_app

        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        data = patch.object(tracker, "DATA", Path(self.temp.name))
        data.start()
        self.addCleanup(data.stop)
        listener = socket.socket()
        self.addCleanup(listener.close)
        listener.bind(("127.0.0.1", 0))
        self.port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_app(self.port), log_level="critical",
                                              access_log=False, ws="none"))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        worker.start()

        def shutdown():
            server.should_exit = True
            worker.join(timeout=6)

        self.addCleanup(shutdown)
        deadline = time.monotonic() + 5
        while not server.started and worker.is_alive() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(server.started, "FastAPI did not start")

    def request(self, path, fields=None, headers=None):
        http = HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(http.close)
        headers = headers or {}
        if fields is None:
            http.request("GET", path, headers=headers)
        else:
            headers = {"Content-Type": "application/x-www-form-urlencoded", **headers}
            http.request("POST", path, urlencode(fields).encode(), headers)
        response = http.getresponse()
        return response.status, response.read(), dict(response.getheaders())

    def post(self, path, **fields):
        return self.request(path, {"csrf": tracker.TOKEN, **fields})

    def test_workspace_routes_and_guards(self):
        for path in ("/", "/office", "/today", "/goals", "/calendar", "/activity", "/settings", "/voice", "/task?id=1"):
            status, _, headers = self.request(path)
            self.assertEqual(status, 404 if path.startswith("/task") else 200)
            self.assertIn("frame-ancestors 'none'", headers["content-security-policy"])
        self.assertIn("/desktop/alerts", json.loads(self.request("/api/openapi.json")[1])["paths"])
        self.assertIn(b"Quick capture", self.request("/?view=wrong")[1])
        self.assertIn(b"function rank", self.request("/assets/palette.js")[1])
        self.assertEqual(self.request("/", headers={"Host": "bad.example"})[0], 403)
        self.assertEqual(self.request("/office/reset", {})[0], 403)
        self.assertEqual(self.request("/office/reset", {"csrf": tracker.TOKEN}, {"Origin": "http://bad.example"})[0], 403)
        self.assertEqual(self.post("/office/estimate", id=999, minutes=90)[0], 400)

    def test_shortcut_reopens_the_running_workspace(self):
        from app.web import open_running_office

        url = f"http://127.0.0.1:{self.port}/office"
        with patch("app.web.webbrowser.open") as browser:
            self.assertTrue(open_running_office(url))
            self.assertFalse(open_running_office(f"http://127.0.0.1:{self.port}/health"))
        browser.assert_called_once_with(url)

    def test_feedback_preferences_followup_and_reset(self):
        self.assertEqual(self.post("/tasks", title="Deploy patch", kind="request")[0], 303)
        self.assertEqual(self.post("/tasks", title="New request", kind="request")[0], 303)
        self.assertEqual(self.post("/tasks", title="Personal commitment", kind="my promise")[0], 303)
        with tracker.connect() as db:
            self.assertEqual(office.priorities(db, tracker.today())[0]["title"], "Deploy patch")
        self.assertEqual(self.post("/office/preferences", context="Keep blocks under an hour", learning="on")[0], 303)
        self.assertEqual(self.post("/office/vote", id=1, direction="lower")[0], 303)
        with tracker.connect() as db:
            self.assertEqual(office.priorities(db, tracker.today())[0]["title"], "Personal commitment")
        self.assertEqual(self.post("/office/vote", id=1, direction="higher")[0], 303)
        self.assertEqual(self.post("/office/estimate", id=1, minutes=30)[0], 303)
        self.assertEqual(self.post("/office/plan", minutes=90, remember="1")[0], 200)
        with patch("app.local_model.respond", side_effect=[
                ("question", "What is the meeting about?"), ("question", "Who is attending?"),
                ("answer", "Review the proposal.")]) as model:
            status, body, _ = self.post("/office/ask", question="Help me prepare")
            self.assertEqual(status, 200)
            self.assertIn(b"What is the meeting about?", body)
            token = re.search(rb'name="dialogue" value="([^"]+)"', body)[1].decode()
            status, body, _ = self.post("/office/ask", question="Budget review", dialogue=token)
            self.assertEqual(status, 200)
            self.assertIn(b"Who is attending?", body)
            current_token = re.search(rb'name="dialogue" value="([^"]+)"', body)[1].decode()
            self.assertNotEqual(token, current_token)
            self.assertEqual(self.post("/office/ask", question="Retry", dialogue=token)[0], 400)
            status, body, _ = self.post("/office/ask", question="The CFO", dialogue=current_token)
            self.assertEqual(status, 200)
            self.assertIn(b"Review the proposal.", body)
            self.assertEqual([message["text"] for message in model.call_args.args[0] if message["role"] == "user"],
                             ["Help me prepare", "Budget review", "The CFO"])
            self.assertIn("Keep blocks under an hour", model.call_args.args[2]["context"])
            self.assertEqual(self.post("/office/ask", question="Retry", dialogue=current_token)[0], 400)
        self.assertEqual(self.post("/office/reset")[0], 303)
        with tracker.connect() as db:
            self.assertNotIn("focus_minutes", office.profile(db))
            self.assertEqual(office.priority_scores(db), {})
            self.assertEqual(office.priorities(db, tracker.today())[0]["minutes"], 30)

    def test_calendar_plan_goals_and_search(self):
        day = dt.date.fromisoformat(tracker.today())
        date_code = day.strftime("%Y%m%d")
        raw = "\r\n".join([
            "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Athena//Tests//EN",
            "BEGIN:VEVENT", "UID:standup", f"DTSTART:{date_code}T033000Z",
            f"DTEND:{date_code}T043000Z", "RRULE:FREQ=DAILY;COUNT=2",
            "SUMMARY:Standup", "END:VEVENT", "END:VCALENDAR", "",
        ])
        self.assertEqual(self.post("/calendar/import", calendar=raw)[0], 303)
        self.assertEqual(self.request("/calendar")[1].count(b"<strong>Standup</strong>"), 2)
        self.assertEqual(self.post("/calendar/import", calendar="incomplete")[0], 400)
        self.assertEqual(self.post("/tasks", title="Prepare status report", due=day.isoformat())[0], 303)
        self.assertEqual(self.post("/office/estimate", id=1, minutes=35)[0], 303)
        at = dt.datetime.combine(day, dt.time(3), dt.timezone.utc)
        with patch.object(tracker, "utc_now", return_value=at):
            status, body, _ = self.post("/office/plan", minutes=60)
        self.assertEqual(status, 200)
        self.assertIn("10:00–10:35".encode(), body)
        self.assertIn(b"Standup", body)
        self.assertEqual(self.post("/goals/save", title="Daily delivery", period="daily",
                                   day=day.isoformat(), metric="completions", target=1)[0], 303)
        self.assertEqual(self.post("/goals/link", id=1, task=1)[0], 303)
        self.assertEqual(self.post("/status", id=1, status="completed")[0], 303)
        self.assertIn(b"1/1 completions", self.request("/goals")[1])
        self.assertIn(b"Prepare status report", self.request("/search?q=status&status=completed")[1])
        self.assertNotIn(b"Prepare status report", self.request("/search?q=status&status=open")[1])
        self.assertEqual(self.post("/goals/unlink", id=1, task=1)[0], 303)
        self.assertEqual(self.post("/goals/delete", id=1)[0], 303)
        self.assertEqual(self.post("/calendar/clear")[0], 303)

    def test_activity_export_reminders_and_voice(self):
        day = tracker.today()
        self.assertEqual(self.post("/activity/log", start=day + "T12:00", end=day + "T13:00",
                                   kind="offline", detail="Workshop")[0], 303)
        self.assertIn(b"60.0 min", self.request("/activity")[1])
        self.assertEqual(self.post("/activity/settings", mode="idle")[0], 303)
        self.assertEqual(self.post("/activity/clear")[0], 303)
        status, body, headers = self.post("/workspace/export")
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers["content-disposition"])
        data = json.loads(body)
        self.assertEqual(data["office_activity"][0]["detail"], "Workshop")
        self.assertNotIn("office_dialogues", data)
        self.assertEqual(self.post("/tasks", title="Submit proposal")[0], 303)
        self.assertEqual(self.post("/reminder", id=1, deadline=day + "T10:00")[0], 303)
        self.assertEqual(self.post("/voice/settings", enabled=1, quiet_start="00:00", quiet_end="00:00")[0], 303)
        self.assertEqual(json.loads(self.request("/desktop/top")[1])["task"]["title"], "Submit proposal")
        with patch.object(tracker, "utc_now", return_value=dt.datetime.fromisoformat(day + "T04:30+00:00")):
            voice = json.loads(self.request("/desktop/alerts")[1])["voice"]
            self.assertEqual(voice[0]["profile"], "Firm")
            self.assertNotIn("Submit proposal", voice[0]["text"])
            self.assertEqual(self.post("/desktop/spoken", id=voice[0]["id"])[0], 204)
            self.assertEqual(json.loads(self.request("/desktop/alerts")[1])["voice"], [])
        self.assertEqual(self.post("/desktop/toggle-voice")[0], 204)
        with patch("app.local_model.speak_wav", return_value=b"RIFF"):
            self.assertEqual(self.request("/voice/sample/Gentle")[:2], (200, b"RIFF"))


class OfficeServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.object(tracker, "DATA", Path(self.temp.name))
        env.start()
        self.addCleanup(env.stop)
        tracker.initialize()
        with tracker.connect() as db:
            office_calendar.initialize(db)
            activity.initialize(db)

    def test_graph_pagination_privacy_and_disconnect(self):
        if importlib.util.find_spec("requests") is None:
            self.skipTest("Install requirements-web.txt")
        graph = office_calendar.MicrosoftCalendar(tracker, 49173)
        graph.cache_file.touch()
        fake_app = Mock()
        fake_app.initiate_auth_code_flow.return_value = {"state": "valid", "auth_uri": "https://login.microsoftonline.com/"}
        fake_app.acquire_token_by_auth_code_flow.return_value = {"access_token": "mock-token"}
        fake_app.get_accounts.return_value = [{"id": "demo"}]
        fake_app.acquire_token_silent.return_value = {"access_token": "mock-token"}
        page = Mock(status_code=200)
        page.json.return_value = {"value": [{
            "id": "private", "subject": "Restricted", "sensitivity": "private",
            "start": {"dateTime": "2026-12-03T09:00:00"}, "end": {"dateTime": "2026-12-03T10:00:00"},
            "isOnlineMeeting": True, "onlineMeetingProvider": "teamsForBusiness",
        }]}
        with patch.object(office_calendar.MicrosoftCalendar, "configured", True), \
                patch.object(graph, "application", return_value=fake_app), patch("requests.get", return_value=page) as get:
            graph.connect()
            with self.assertRaises(ValueError):
                graph.complete({"state": "invalid"})
            graph.complete({"state": "valid", "code": "mock-code"})
            self.assertEqual(graph.sync(), 1)
            self.assertEqual(fake_app.initiate_auth_code_flow.call_args.args[0], ["Calendars.ReadBasic"])
            self.assertFalse(get.call_args.kwargs["allow_redirects"])
            with tracker.connect() as db:
                row = db.execute("SELECT * FROM office_calendar").fetchone()
                self.assertEqual((row["title"], row["type"]), ("Private event", "Teams"))
            graph.disconnect()
            self.assertFalse(graph.cache_file.exists())

    def test_activity_overlap_and_retention(self):
        start = dt.datetime(2026, 12, 3, 9, tzinfo=dt.timezone.utc)
        end = start + dt.timedelta(seconds=10)
        with tracker.connect() as db:
            activity.record(db, (start, "active", "code.exe", "Editor"), (end, "active", "", ""), [])
            activity.log_manual(db, start, start + dt.timedelta(seconds=5), "focus", "")
            totals, apps, _ = activity.report(db, start, end)
            self.assertEqual(dict(totals), {"focus": 5, "active": 5})
            self.assertEqual(apps, [("code.exe", 5)])
            activity.retention(db, end + dt.timedelta(days=15))
            totals, _, _ = activity.report(db, start, end)
            self.assertEqual(dict(totals), {"focus": 5})

    def test_time_change_and_hotkey(self):
        from app.office_views import local_time
        with self.assertRaisesRegex(ValueError, "clock change"):
            local_time("2026-11-01T01:30", ZoneInfo("America/New_York"))
        if os.name == "nt":
            from companion.office_windows import parse_hotkey

            self.assertEqual(parse_hotkey("Ctrl+Alt+Enter"), (0x4003, 13))
            with self.assertRaises(ValueError):
                parse_hotkey("Ctrl+Ctrl+A")


class LegacyCompatibilityTest(unittest.TestCase):
    setUp = test_http.HTTPTest.setUp
    tearDown = test_http.HTTPTest.tearDown
    request = test_http.HTTPTest.request

    def test_old_transport_with_bad_encoding_and_default_view(self):
        self.assertEqual(self.request("/?view=bogus")[0], 200)
        self.assertEqual(self.request("/missing")[0], 404)
        self.assertEqual(self.request("/tasks", raw=b"\xff")[0], 400)
        self.assertEqual(self.request("/tasks", host="bad.example", raw=b"")[0], 403)
        self.assertIn("Local deadline", legacy.render(
            "all", command_rows=[{"id": 1, "title": "Sample", "kind": "request", "owner": "", "notes": "",
                                  "due": "", "status": "open"}], navigation=True))
