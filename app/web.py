"""FastAPI entry point for the local office workspace."""

from contextlib import asynccontextmanager
from datetime import date, timedelta
import hmac
import json
import os
from pathlib import Path
import threading
from urllib.parse import parse_qs
from urllib.request import ProxyHandler, build_opener
import webbrowser

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response
import requests
import sqlite3
import subprocess
import uvicorn

from app import activity, call_presence, goals, local_model, main as tracker, notifications, office, office_calendar
from app.office_views import Pages, local_time
from app.office_web import OfficeView


TITLES = {"office": "Office dashboard", "calendar": "Calendar", "goals": "Goals",
          "activity": "Activity", "voice": "Voice"}
OFFICE_ACTIONS = {"ask", "plan", "preferences", "vote", "estimate", "reset", "capture", "forget-vote"}
LEGACY_GETS = ("/health", "/alerts", "/companion-token", "/task")
LEGACY_POSTS = ("/tasks", "/status", "/edit", "/reminder", "/snooze",
                "/settings", "/alert-settings", "/alert-action", "/phrase", "/command")


def initialize():
    tracker.initialize()
    tracker.initialize_alerts()
    with tracker.connect() as db:
        db.execute("PRAGMA journal_mode=WAL")
        for module in (office_calendar, goals, activity, notifications, call_presence):
            module.initialize(db)


def graph_worker(stop, graph):
    while not stop.is_set():
        try:
            with tracker.connect() as db:
                office.purge_expired_dialogues(db, tracker.utc_now())
        except sqlite3.Error:
            pass
        if graph.connected:
            try:
                graph.sync()
            except ValueError as exc:
                graph.error = str(exc)
            except (requests.RequestException, OSError, KeyError):
                graph.error = "The Microsoft calendar could not be refreshed. Athena will retry."
        stop.wait(30)


def reply(item):
    headers = {"Content-Type": item.kind}
    if item.location:
        headers["Location"] = item.location
    return Response(item.content, item.status, headers)


async def fields(request, limit=20000):
    content_type = request.headers.get("content-type", "").split(";", 1)[0]
    if content_type != "application/x-www-form-urlencoded":
        raise ValueError("Expected a form submission.")
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise OverflowError("Form submission is too large.")
        data.extend(chunk)
    return {key: values[0] for key, values in parse_qs(
        data.decode(), keep_blank_values=True, max_num_fields=30).items()}


def voice_panel():
    with tracker.connect() as db:
        settings = notifications.settings(db)
    enabled, titles = ("checked" if settings[key] == "on" else ""
                       for key in ("voice_enabled", "voice_titles"))
    samples = "".join(f'<li><p>{name}</p><audio controls preload="none" src="/voice/sample/{name}"></audio></li>'
                      for name in notifications.PROFILES)
    form = tracker.form("/voice/settings",
        f'<label class="check"><input name="enabled" type="checkbox" value="1" {enabled}> '
        'Enable spoken reminders in the Windows companion</label>'
        f'<label class="check"><input name="titles" type="checkbox" value="1" {titles}> Speak commitment titles</label>'
        '<div class="pair">'
        f'<label>Quiet hours start<input name="quiet_start" type="time" value="{settings["quiet_start"]}" required></label>'
        f'<label>Quiet hours end<input name="quiet_end" type="time" value="{settings["quiet_end"]}" required></label>'
        '</div><button>Save voice settings</button>')
    status = "Piper is ready for previews." if local_model.VOICE.is_file() else "Piper previews require the voice files."
    return (f'<section><h2>Reminder voice previews</h2><p>{status}</p><ul>{samples}</ul></section>'
            f'<section><h2>Voice and quiet hours</h2>{form}<p>Wake-word listening is enabled in the Windows companion '
            'with your Picovoice key and Windows keyword file.</p></section>')


def export_workspace():
    tables = ("tasks", "events", "reminder_plans", "office_goals", "office_goal_tasks", "office_calendar",
              "office_estimates", "office_activity", "office_profile", "office_priority_votes")
    with tracker.connect() as db:
        db.execute("BEGIN")
        snapshot = {name: [dict(row) for row in db.execute(f"SELECT * FROM {name}")] for name in tables}
    return Response(json.dumps({"exported_at": tracker.utc_now().isoformat(), **snapshot},
                               ensure_ascii=False, indent=2),
                    media_type="application/json", headers={
                        "Content-Disposition": f'attachment; filename="athena-{tracker.today()}.json"'})


def search(parameters):
    term = parameters.get("q", "").strip()[:240].casefold()
    kind = parameters.get("kind", "")
    status = parameters.get("status", "")
    matches = [row for row in tracker.tasks()
               if (not term or any(term in row[key].casefold() for key in ("title", "owner", "notes")))
               and (not kind or row["kind"] == kind) and (not status or row["status"] == status)]
    return tracker.render("all", f"{len(matches)} matching commitments.", matches, navigation=True)


def create_app(port=49173):
    graph = office_calendar.MicrosoftCalendar(tracker, port)
    pages = Pages(tracker)
    office_view_logic = OfficeView(tracker)

    @asynccontextmanager
    async def lifespan(app):
        initialize()
        stop = threading.Event()
        workers = [
            threading.Thread(target=tracker.scheduler, args=(stop,), daemon=True),
            threading.Thread(target=activity.monitor, args=(tracker, stop), daemon=True),
            threading.Thread(target=call_presence.monitor, args=(tracker, stop, graph), daemon=True),
            threading.Thread(target=graph_worker, args=(stop, graph), daemon=True),
        ]
        for worker in workers:
            worker.start()
        try:
            yield
        finally:
            stop.set()
            for worker in workers:
                worker.join(timeout=2)

    app = FastAPI(title="Athena Office", version="2.0", lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url="/api/openapi.json", redirect_slashes=False)

    @app.middleware("http")
    async def guard(request, call_next):
        host = request.headers.get("host")
        origin = request.headers.get("origin")
        if host not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            response = reply(tracker.Reply(403, "Invalid host"))
        elif request.method == "POST" and origin and origin != f"http://{host}":
            response = reply(tracker.Reply(403, "Invalid origin"))
        else:
            response = await call_next(request)
        response.headers.update(tracker.SECURITY_HEADERS)
        return response

    def page(name, body, notice="", status=200):
        workspace = (TITLES[name], *body) if name == "office" else (TITLES[name], body)
        return reply(tracker.Reply(status, tracker.render(name, notice, [],
            workspace=workspace, navigation=True)))

    @app.get("/", response_class=Response)
    def dashboard(request: Request):
        if "view" not in request.query_params:
            return page("office", office_view_logic.body())
        return reply(tracker.read(str(request.url.path) + "?" + request.url.query, navigation=True))

    @app.get("/today")
    def today_view():
        return reply(tracker.read("/?view=today", navigation=True))

    @app.get("/settings")
    def settings_view():
        return reply(tracker.read("/?view=settings", navigation=True))

    def legacy_get(request: Request):
        return reply(tracker.read(request.url.path + "?" + request.url.query, navigation=True))

    async def legacy_post(request: Request):
        try:
            data = await fields(request)
        except (ValueError, OverflowError):
            return reply(tracker.Reply(400, "Invalid form submission."))
        if request.url.path == "/reminder" and data.get("deadline"):
            if not hmac.compare_digest(data.get("csrf", "").encode(), tracker.TOKEN.encode()):
                return reply(tracker.Reply(403, "Invalid form token"))
            try:
                data["deadline"] = local_time(data["deadline"], pages.zone()).isoformat()
            except ValueError as exc:
                return reply(tracker.Reply(400, str(exc)))
        return await run_in_threadpool(lambda: reply(tracker.write(request.url.path, data, navigation=True)))

    for index, route in enumerate(LEGACY_GETS):
        app.add_api_route(route, legacy_get, methods=["GET"], operation_id=f"tracker_read_{index}")
    for index, route in enumerate(LEGACY_POSTS):
        app.add_api_route(route, legacy_post, methods=["POST"], operation_id=f"tracker_write_{index}")

    @app.get("/office")
    def office_view():
        return page("office", office_view_logic.body())

    @app.get("/office/live-plan", include_in_schema=False)
    def office_live_plan(revision: str = ""):
        day, prefs, rows = office_view_logic.data()
        saved_day, _, saved_minutes = prefs.get("daily_plan", "").partition(":")
        minutes = int(saved_minutes) if saved_day == day and saved_minutes.isdecimal() else None
        zone, events, _ = office_view_logic.schedule(day)
        _, fragment = office_view_logic.live_plan(day, minutes, zone, rows, events, revision, prefs=prefs)
        if fragment is None:
            return Response(status_code=204)
        return Response(fragment, media_type="text/html", headers={"Cache-Control": "no-store"})

    @app.get("/assets/focus-plan.js", include_in_schema=False)
    def focus_plan_script():
        return Response(Path(__file__).with_name("focus-plan.js").read_bytes(), media_type="text/javascript")

    @app.get("/goals")
    def goals_view():
        return page("goals", pages.goals())

    @app.get("/calendar")
    def calendar_view():
        return page("calendar", pages.calendar(graph))

    @app.get("/activity")
    def activity_view(day: str = ""):
        try:
            return page("activity", pages.activity(day))
        except (ValueError, OverflowError):
            return page("activity", pages.activity(""), "Enter a valid activity date.", 400)

    @app.get("/voice")
    def voice_view():
        return page("voice", voice_panel())

    @app.get("/voice/sample/{profile}")
    def sample(profile: str):
        if profile not in notifications.PROFILES:
            return reply(tracker.Reply(404))
        try:
            return Response(local_model.preview_wav(notifications.PROFILES[profile]), media_type="audio/wav")
        except (OSError, subprocess.SubprocessError):
            return reply(tracker.Reply(503, "A local voice could not be loaded."))

    @app.get("/desktop/alerts")
    def desktop_alerts():
        snapshot = notifications.desktop_snapshot(tracker)
        now = tracker.utc_now()
        with tracker.connect() as db:
            gaps = activity.pending_gaps(db, now - timedelta(days=1), now)
        snapshot["gap"] = dict(gaps[0]) if gaps else None
        return snapshot

    @app.get("/desktop/top")
    def desktop_top():
        with tracker.connect() as db:
            rows = office.priorities(db, tracker.today())
        task = next(({"id": row["id"], "title": row["title"]} for row in rows if office.actionable(row)), None)
        return {"task": task}

    @app.get("/search")
    def search_view(request: Request):
        return reply(tracker.Reply(200, search(request.query_params)))

    @app.get("/assets/palette.js", include_in_schema=False)
    def palette_script():
        script = Path(__file__).with_name("palette.js").read_bytes()
        return Response(script, media_type="text/javascript")

    @app.get("/calendar/callback", include_in_schema=False)
    def calendar_callback(request: Request):
        try:
            graph.complete(dict(request.query_params))
            graph.sync()
        except ValueError as exc:
            return page("calendar", pages.calendar(graph), str(exc), 400)
        except (requests.RequestException, OSError, KeyError):
            return page("calendar", pages.calendar(graph), "Microsoft sign-in or sync could not finish.", 502)
        return reply(tracker.Reply(303, location="/calendar"))

    def show(area):
        return {"office": office_view_logic.body, "goals": pages.goals, "calendar": lambda: pages.calendar(graph),
                "activity": lambda: pages.activity(""), "voice": voice_panel}[area]()

    def mutate(area, action, data):
        if area == "office" and action in OFFICE_ACTIONS:
            body = office_view_logic.action(action, data)
            return page("office", body) if body is not None else reply(tracker.Reply(303, location="/office"))
        if area == "calendar":
            if action == "connect":
                uri = tracker.esc(graph.connect())
                return page("calendar", f'<p><a href="{uri}" rel="noreferrer">Continue to Microsoft sign-in</a></p>')
            if action == "sync":
                graph.sync()
            elif action == "disconnect":
                graph.disconnect()
            elif action in ("import", "clear"):
                with tracker.connect() as db:
                    if action == "clear":
                        office_calendar.clear_events(db, "file")
                    else:
                        raw = data["calendar"]
                        if len(raw) > 256000:
                            raise ValueError("The iCalendar file exceeds 256 KB.")
                        events = office_calendar.parse_ics(raw, pages.zone(), date.fromisoformat(tracker.today()))
                        office_calendar.replace_events(db, "file", events)
            else:
                return reply(tracker.Reply(404))
        elif area == "goals":
            with tracker.connect() as db:
                if action == "save":
                    goals.save(db, data, tracker.today())
                elif action in ("link", "unlink"):
                    goals.link(db, int(data["id"]), int(data["task"]), action == "link")
                elif action == "delete":
                    goals.delete(db, int(data["id"]))
                else:
                    return reply(tracker.Reply(404))
        elif area == "activity":
            with tracker.connect() as db:
                if action in ("call-confirm", "call-dismiss"):
                    call_presence.review(db, data, pages.zone(), action == "call-confirm")
                elif action in ("gap-confirm", "gap-dismiss"):
                    activity.review_gap(db, data, action == "gap-confirm")
                elif action == "log":
                    zone = pages.zone()
                    activity.log_manual(db, local_time(data["start"], zone), local_time(data["end"], zone),
                                        data["kind"], data.get("detail", "").strip())
                elif action == "delete":
                    db.execute("DELETE FROM office_activity WHERE id=? AND source='manual'", (int(data["id"]),))
                elif action == "clear":
                    db.execute("DELETE FROM office_activity WHERE source='sample'")
                    db.execute("DELETE FROM office_gap_drafts")
                elif action == "settings":
                    activity.configure(db, data.get("mode"), data.get("titles") == "1")
                else:
                    return reply(tracker.Reply(404))
        elif area == "voice" and action == "settings":
            with tracker.connect() as db:
                notifications.save(db, data)
        else:
            return reply(tracker.Reply(404))
        return reply(tracker.Reply(303, location=f"/{area}"))

    @app.post("/{area}/{action}", include_in_schema=False)
    async def workspace_post(area: str, action: str, request: Request):
        try:
            data = await fields(request, 800000 if (area, action) == ("calendar", "import") else 20000)
        except (ValueError, OverflowError):
            return reply(tracker.Reply(400, "Invalid or oversized form submission."))
        if not hmac.compare_digest(data.get("csrf", "").encode(), tracker.TOKEN.encode()):
            return reply(tracker.Reply(403, "Invalid form token"))
        try:
            if area == "desktop" and action in ("gap-confirm", "gap-dismiss"):
                with tracker.connect() as db:
                    activity.review_gap(db, data, action == "gap-confirm")
                return reply(tracker.Reply(204))
            if (area, action) == ("desktop", "spoken"):
                with tracker.connect() as db:
                    notifications.acknowledge(db, data.get("id", ""), tracker.utc_now())
                return reply(tracker.Reply(204))
            if (area, action) == ("desktop", "toggle-voice"):
                with tracker.connect() as db:
                    db.execute("BEGIN IMMEDIATE")
                    next_value = "off" if notifications.settings(db)["voice_enabled"] == "on" else "on"
                    db.execute("INSERT OR REPLACE INTO preferences VALUES ('voice_enabled',?)", (next_value,))
                return reply(tracker.Reply(204))
            if (area, action) == ("workspace", "export"):
                return await run_in_threadpool(export_workspace)
            if area not in TITLES:
                return reply(tracker.Reply(404))
            return await run_in_threadpool(mutate, area, action, data)
        except (ValueError, KeyError, OSError) as exc:
            message = "Check the submitted details." if isinstance(exc, (KeyError, OSError)) else str(exc)
            if area not in TITLES:
                return reply(tracker.Reply(400, message))
            return await run_in_threadpool(lambda: page(area, show(area), message, 400))
        except requests.RequestException:
            return await run_in_threadpool(lambda: page(area, show(area), "Microsoft could not be reached.", 502))

    return app


def run():
    port = int(os.environ.get("ASSISTANT_PORT", "49173"))
    if not 1024 <= port <= 65535 or port in (3000, 8000, 5678, 8765):
        raise SystemExit("Choose a valid, uncommon port.")
    bind = os.environ.get("ASSISTANT_BIND", "127.0.0.1")
    if bind not in ("127.0.0.1", "0.0.0.0"):
        raise SystemExit("Use 127.0.0.1 for native use or 0.0.0.0 inside the container.")
    if os.environ.get("ATHENA_OPEN_BROWSER") == "1":
        url = f"http://127.0.0.1:{port}/office"
        if open_running_office(url):
            return
        opener = threading.Timer(1, webbrowser.open, args=(url,))
        opener.daemon = True
        opener.start()
    uvicorn.run(create_app(port), host=bind, port=port, proxy_headers=False, access_log=False)


def open_running_office(url):
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=0.5) as response:
            office = b"<h1>Office dashboard</h1>" in response.read(12000)
    except OSError:
        return False
    if office:
        webbrowser.open(url)
    return office


if __name__ == "__main__":
    run()
