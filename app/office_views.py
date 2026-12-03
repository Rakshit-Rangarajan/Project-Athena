"""Server-rendered pages for the office integrations."""

from datetime import date, datetime, timedelta, timezone
import re
from zoneinfo import ZoneInfo

from app import activity, call_presence, goals, office, office_calendar


def local_time(value, zone):
    try:
        stamp = datetime.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Enter a valid date and time.") from exc
    if stamp.tzinfo is not None:
        return stamp.astimezone(timezone.utc)
    first, second = stamp.replace(tzinfo=zone, fold=0), stamp.replace(tzinfo=zone, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise ValueError("That local time falls in a clock change. Choose a different time.")
    return first.astimezone(timezone.utc)


class Pages:
    def __init__(self, tracker):
        self.tracker = tracker
        self.esc = tracker.esc
        self.form = tracker.form
        self.options = tracker.options

    def zone(self):
        return ZoneInfo(self.tracker.preferences()["timezone"])

    def goal_form(self, day, row=None):
        row = row or {}
        esc, options = self.esc, self.options
        hidden = f'<input type="hidden" name="id" value="{row["id"]}">' if row else ""
        return self.form("/goals/save", hidden +
            f'<label>Goal<input name="title" value="{esc(row.get("title", ""))}" maxlength="120" required></label>'
            f'<div class="pair"><label>Period<select name="period">{options(("daily", "weekly"), row.get("period"))}</select></label>'
            f'<label>Start date<input name="day" type="date" value="{row.get("day", day)}" required></label></div>'
            f'<div class="pair"><label>Metric<select name="metric">{options(("completions", "minutes"), row.get("metric"))}</select></label>'
            f'<label>Target<input name="target" type="number" min="1" max="10000" value="{row.get("target", 1)}" required></label></div>'
            f'<label>Manual progress<input name="manual" type="number" min="0" max="10000" value="{row.get("manual", 0)}" required></label>'
            '<button>Save goal</button>')

    def goals(self):
        today = date.fromisoformat(self.tracker.today())
        with self.tracker.connect() as db:
            rows = goals.all_goals(db, self.zone(), today)
        tasks = self.tracker.tasks()
        esc, form = self.esc, self.form
        cards = []
        for row in rows:
            target, progress = row["target"], row["progress"]
            hidden = f'<input type="hidden" name="id" value="{row["id"]}">'
            linked_ids = {task["id"] for task in row["tasks"]}
            linked = "".join(f'<li>{esc(task["title"])} {form("/goals/unlink", hidden + f"""<button name="task" value="{task["id"]}">Unlink</button>""")}</li>'
                             for task in row["tasks"])
            select = "".join(f'<option value="{task["id"]}">{esc(task["title"])}</option>'
                             for task in tasks if task["id"] not in linked_ids)
            attach = form("/goals/link", hidden + '<label>Link a commitment<select name="task">' +
                          select + "</select></label><button>Link</button>") if select else ""
            cards.append(f'<section><h3>{esc(row["title"])}</h3>'
                f'<p>{row["day"]} · {esc(row["period"])} · {progress}/{target} {esc(row["metric"])}</p>'
                f'<progress aria-label="Goal progress" value="{min(progress, target)}" max="{target}"></progress>'
                f'<ul>{linked}</ul>{attach}<details><summary>Edit or delete</summary>{self.goal_form(today, row)}'
                f'{form("/goals/delete", hidden + "<button>Delete goal</button>")}</details></section>')
        return '<section><h2>Create a goal</h2>' + self.goal_form(today) + "</section>" + "".join(cards)

    def calendar(self, graph):
        day = date.fromisoformat(self.tracker.today())
        zone = self.zone()
        start, end = office_calendar.local_bounds(day, zone, 8)
        with self.tracker.connect() as db:
            events = office_calendar.events(db, start, end, zone)
            synced = dict(db.execute("SELECT source, synced FROM office_calendar_state"))
            commitments = office.priorities(db, day.isoformat())
        esc, form = self.esc, self.form
        items = "".join(f'<li><strong>{esc(event["title"])}</strong> · {esc(event["type"])}'
                        f'<p>{esc(event["start_label"])} – {esc(event["end_label"])}'
                        f'{" · Free" if not event["busy"] else ""}</p>'
                        + self.meeting_prep(event, commitments) + '</li>' for event in events)
        settings = '<h2>Microsoft 365</h2>'
        if graph.configured:
            if graph.connected:
                settings += form("/calendar/sync", "<button>Sync now</button>")
                settings += form("/calendar/connect", "<button>Reconnect Outlook</button>")
                settings += form("/calendar/disconnect", "<button>Disconnect Microsoft 365</button>")
            else:
                settings += form("/calendar/connect", "<button>Connect Outlook</button>")
        else:
            settings += '<p>Set a Microsoft Entra client ID to connect your work calendar. See the setup guide.</p>'
        if "microsoft" in synced:
            stamp = datetime.fromisoformat(synced["microsoft"]).astimezone(zone).strftime("%d %b %H:%M")
            settings += f"<p>Last synced {esc(stamp)}</p>"
        if graph.error:
            settings += f'<p role="status">{esc(graph.error)}</p>'
        return ('<section><h2>Today and the next seven days</h2>' + (f'<ul>{items}</ul>' if items else
                '<p>No events in this window.</p>') + '</section><section>' + settings +
                '</section><section><h2>Import calendar file</h2>'
                '<p>Importing replaces your previous file import. Outlook events stay separate.</p>'
                + form("/calendar/import", '<label>iCalendar text<textarea id="calendar-content" name="calendar" rows="4" '
                    'required maxlength="256000"></textarea></label>'
                    '<label>Or choose an .ics file<input id="calendar-file" type="file" accept=".ics,text/calendar"></label>'
                    '<p id="calendar-file-error" role="status"></p><button>Import calendar</button>')
                + (form("/calendar/clear", "<button>Clear imported events</button>") if "file" in synced else "") + "</section>")

    def meeting_prep(self, event, commitments):
        if not event["busy"] or event["end"] <= self.tracker.utc_now().isoformat():
            return ""
        terms = set(re.findall(r"\b\w{4,}\b", event["title"].casefold()))
        terms -= {"meeting", "private", "event", "with", "weekly", "daily"}
        related = [row for row in commitments
                   if terms.intersection(re.findall(r"\b\w{4,}\b", row["title"].casefold()))][:5]
        agenda = "".join(
            f'<li>Review <a href="/task?id={row["id"]}">{self.esc(row["title"])}</a> '
            f'({self.esc(row["status"])}).</li>' for row in related
        )
        return ('<details><summary>Prepare for meeting</summary><h3>Suggested agenda</h3><ul>'
                + agenda + '<li>Confirm decisions needed and unresolved blockers.</li>'
                '<li>Agree on next steps, owners, and dates.</li></ul></details>')

    def activity(self, day_value):
        esc, form, options = self.esc, self.form, self.options
        day = date.fromisoformat(day_value or self.tracker.today())
        zone = self.zone()
        start, end = office_calendar.local_bounds(day, zone)
        with self.tracker.connect() as db:
            prefs = activity.preferences(db)
            totals, apps, intervals = activity.report(db, start, end)
            calls = call_presence.pending(db, start, end)
            gaps = activity.pending_gaps(db, start, end)
            commitments = dict(db.execute('SELECT id,title FROM tasks'))
        call_forms = "".join(
            form("/activity/call-confirm",
                 f'<input type="hidden" name="id" value="{row["id"]}">'
                 f'<label>Start<input type="datetime-local" name="start" required value="{datetime.fromisoformat(row["start"]).astimezone(zone):%Y-%m-%dT%H:%M}"></label>'
                 f'<label>End<input type="datetime-local" name="end" required value="{datetime.fromisoformat(row["end"]).astimezone(zone):%Y-%m-%dT%H:%M}"></label>'
                 '<label>Note<input name="detail" maxlength="200"></label><button>Confirm call time</button>')
            + form("/activity/call-dismiss", f'<button name="id" value="{row["id"]}">Dismiss call</button>')
            for row in calls)
        call_panel = (f"<section><h2>Teams calls to review</h2>{call_forms}</section>" if calls else "")
        gap_forms = "".join(
            f'<h3>{datetime.fromisoformat(row["start"]).astimezone(zone):%H:%M}–'
            f'{datetime.fromisoformat(row["end"]).astimezone(zone):%H:%M}</h3>'
            + form("/activity/gap-confirm",
                   f'<input type="hidden" name="id" value="{row["id"]}">'
                   '<label>What were you doing?<input name="detail" maxlength="200" required></label>'
                   f'<label>Activity<select name="kind"><option value="">Choose automatically</option>{options(activity.TYPES)}</select></label>'
                   '<label class="check"><input type="checkbox" name="link" value="off"> Skip commitment matching</label>'
                   '<button>Log activity</button>')
            + form("/activity/gap-dismiss", f'<button name="id" value="{row["id"]}">Dismiss gap</button>')
            for row in gaps)
        gap_panel = f"<section><h2>Unexplained time</h2>{gap_forms}</section>" if gaps else ""
        category = "".join(f'<li>{esc(kind.title())} · {seconds / 60:.1f} min</li>'
                           for kind, seconds in sorted(totals.items()))
        processes = "".join(f'<li>{esc(name)} · {seconds / 60:.1f} min</li>' for name, seconds in apps)
        logs = "".join(
            f'<li>{datetime.fromisoformat(row["start"]).astimezone(zone):%H:%M}–'
            f'{datetime.fromisoformat(row["end"]).astimezone(zone):%H:%M} · {esc(row["kind"])} '
            f'{esc(row["detail"])} {esc(commitments.get(row["commitment_id"], ""))} {form("/activity/delete", f"""<button name="id" value="{row["id"]}">Remove</button>""")}</li>'
            for row in intervals if row["source"] == "manual")
        titles = "".join(f'<li>{esc(row["process"])} · {esc(row["detail"])}</li>' for row in reversed(intervals[-50:])
                         if row["source"] == "sample" and row["detail"])
        configured = form("/activity/settings",
            f'<label>Tracking<select name="mode">{options(("off", "idle", "apps"), prefs["activity_mode"])}</select></label>'
            f'<label class="check"><input type="checkbox" name="titles" value="1" '
            f'{"checked" if prefs["activity_titles"] == "on" else ""}> Collect window titles</label>'
            '<p>Idle and app tracking run in a native Windows session. Samples are kept for 14 days.</p>'
            '<button>Save tracking settings</button>') + form("/activity/clear", "<button>Clear automatic samples</button>")
        manual = form("/activity/log",
            '<div class="pair"><label>Start<input type="datetime-local" name="start" required></label>'
            '<label>End<input type="datetime-local" name="end" required></label></div>'
            f'<label>Activity<select name="kind">{options(activity.TYPES)}</select></label>'
            '<label>Note<input name="detail" maxlength="200"></label><button>Log time</button>')
        return (f'<section><h2>Time report</h2><form action="/activity" method="get">'
                f'<label>Date<input type="date" name="day" value="{day}"></label><button>Show date</button></form>'
                f'{f"<ul>{category}</ul>" if category else "<p>No activity recorded for this day.</p>"}'
                f'{f"<h3>App time</h3><ul>{processes}</ul>" if processes else ""}</section>'
                f'{call_panel}{gap_panel}'
                f'<section><h2>Log time</h2>{manual}<ul>{logs}</ul></section>'
                f'{f"<section><h2>Recent observed window titles</h2><ul>{titles}</ul></section>" if titles else ""}'
                f'<section><h2>Tracking preferences</h2>{configured}</section>')
