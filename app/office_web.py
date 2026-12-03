"""Office dashboard components and assistant actions."""

import datetime as dt
import json
import re
from hashlib import sha256
from zoneinfo import ZoneInfo

from app import activity, goals, local_model, office, office_calendar


class OfficeView:
    def __init__(self, tracker):
        self.tracker = tracker
        self.form = tracker.form
        self.esc = tracker.esc

    def data(self):
        day = self.tracker.today()
        with self.tracker.connect() as db:
            return day, office.profile(db), office.priorities(db, day)

    def speak(self, output):
        return f'<p class="assistant-reply">{self.esc(output)}</p>'

    def schedule(self, day):
        zone = ZoneInfo(self.tracker.preferences()["timezone"])
        day = dt.date.fromisoformat(day)
        start, end = office_calendar.local_bounds(day, zone)
        with self.tracker.connect() as db:
            events = office_calendar.events(db, start, end, zone)
            active_goals = [goal for goal in goals.all_goals(db, zone, day) if goal["active"]]
        return zone, events, active_goals

    def overview(self, day, rows, calendar, active_goals):
        focus = next((row for row in rows if office.actionable(row)), None)
        now = self.tracker.utc_now().isoformat()
        meeting = next((event for event in calendar if event["busy"] and event["start"] >= now), None)
        overdue = sum(bool(row["due"]) and row["due"] < day for row in rows)
        due_today = sum(row["due"] == day for row in rows)
        esc = self.esc
        focus_item = (f'<p><a href="/task?id={focus["id"]}">{esc(focus["title"])}</a></p>'
                      if focus else '<p>No actionable commitments.</p>')
        meeting_item = (f'<p>{esc(meeting["title"])}<br>{esc(meeting["start_label"])}</p>'
                        if meeting else '<p>No upcoming busy blocks today.</p>')
        goal_items = "".join(f'<li>{esc(goal["title"])} · {goal["progress"]}/{goal["target"]}</li>'
                             for goal in active_goals[:3])
        goal_summary = f'<ul>{goal_items}</ul>' if goal_items else '<p>No active goals.</p>'
        return (f'<h2 id="daily-brief">Daily brief</h2>'
                f'<p>{due_today} due today · {overdue} overdue</p>'
                f'<h3>Next priority</h3>{focus_item}'
                f'<h3><a href="/calendar">Next calendar block</a></h3>{meeting_item}'
                f'<h3><a href="/goals">Active goals</a></h3>{goal_summary}')

    def waiting_followups(self, day, rows):
        items = []
        for row in rows:
            if office.actionable(row):
                continue
            owner, due = row["owner"].strip(), row["due"]
            title = self.esc(row["title"])
            task_link = f'<a href="/task?id={row["id"]}">{title}</a>'
            fields = f'{self.esc(owner) if owner else "Add an owner"} · {self.esc(due) if due else "Set a due date"}'
            draft = ""
            if owner and due and due <= day:
                greeting = self.esc(owner)
                draft = ('<details><summary>Review follow-up draft</summary>'
                         f'<textarea aria-label="Follow-up draft" rows="4">Hi {greeting},\n\n'
                         f'Could you share an update on “{title}” and let me know the next step?'
                         '</textarea></details>')
            items.append(f'<li>{task_link}<p>{fields}</p>{draft}</li>')
        if not items:
            return ""
        return '<section><h2>Waiting for follow-up</h2><ul>' + "".join(items) + '</ul></section>'

    def body(self, *, minutes=None, answer="", followup="", token="", capture_drafts=""):
        day, prefs, rows = self.data()
        zone, events, active_goals = self.schedule(day)
        esc, form = self.esc, self.form
        saved_day, _, saved_minutes = prefs.get("daily_plan", "").partition(":")
        if minutes is None and saved_day == day and saved_minutes.isdecimal():
            minutes = int(saved_minutes)
        focus = prefs.get("focus_minutes", "")
        context = esc(prefs.get("context", ""))
        checked = " checked" if prefs.get("learning", "on") == "on" else ""
        if token:
            hidden = f'<input type="hidden" name="dialogue" value="{esc(token)}">'
            answer_block = self.speak(followup)
            answer_block += form("/office/ask", hidden +
                '<label>Your answer<textarea name="question" required maxlength="600" rows="2"></textarea></label>'
                '<button>Continue</button>')
            answer_block += form("/office/ask", hidden +
                '<button name="best_effort" value="1">Answer with what you know</button> '
                '<a href="/office">Start a new question</a>')
        else:
            answer_block = self.speak(answer) if answer else ""
            answer_block += form("/office/ask",
                '<label>Your question<textarea name="question" required maxlength="600" rows="2" '
                'placeholder="How should I prepare for my next deadline?"></textarea></label><button>Ask Athena</button>')
            answer_block += form("/office/ask", '<button name="question" value="Summarize my work today">Summarize my day</button>')
        if not local_model.MODEL.is_file():
            answer_block += '<p>The local model is available in the Windows office package.</p>'
        plan_label = "How many minutes can you focus today?" if not focus else "Focus time available today"
        plan_form = form("/office/plan",
            f'<label>{plan_label}<input type="number" name="minutes" min="0" max="720" '
            f'value="{esc(minutes if minutes is not None else focus)}" required></label>'
            '<label class="check"><input type="checkbox" name="remember" value="1"> Remember as my default</label>'
            '<button>Build plan</button>')
        _, plan = self.live_plan(day, minutes, zone, rows, events, prefs=prefs)
        focus_start = esc(prefs.get("focus_start", "09:00"))
        focus_end = esc(prefs.get("focus_end", "18:00"))
        settings = form("/office/preferences",
            f'<label>Focus window starts<input type="time" name="focus_start" value="{focus_start}"></label>'
            f'<label>Focus window ends<input type="time" name="focus_end" value="{focus_end}"></label>'
            f'<label>Planning preferences<textarea name="context" rows="3" maxlength="600" '
            f'placeholder="Examples: protect mornings for review work, keep check-ins brief">{context}</textarea></label>'
            f'<label class="check"><input type="checkbox" name="learning" value="on"{checked}> '
            'Learn from my priority feedback</label><button>Save preferences</button>')
        with self.tracker.connect() as db:
            scores = office.priority_scores(db)
            memories = db.execute("""
                SELECT v.task_id, v.value, t.title FROM office_priority_votes v
                JOIN tasks t ON t.id=v.task_id AND t.kind=v.kind ORDER BY t.title, t.id
            """).fetchall()
        signals = ", ".join(f"{name} ({value:+d})" for name, value in sorted(scores.items()) if value)
        settings += f'<p>Learned category adjustments: {esc(signals or "none yet")}</p>'
        if memories:
            remembered = "".join(
                f'<li>{esc(row["title"])} · {"Higher" if row["value"] > 0 else "Lower"} priority'
                + form("/office/forget-vote",
                       f'<button name="id" value="{row["task_id"]}">Forget this preference</button>')
                + '</li>' for row in memories
            )
            settings += f'<details><summary>Review learned priorities</summary><ul>{remembered}</ul></details>'
        settings += '<details><summary>Clear learned preferences</summary><p>This clears planning defaults, ' \
                    'priority feedback and pending questions.</p>' + form(
                        "/office/reset", "<button>Clear learning</button>") + "</details>"
        shortlist = "".join(self.priority(row, checked != "") for row in rows[:12])
        capture = form('/office/capture', '<label>Paste an Outlook or Teams excerpt, or meeting notes'
                       '<textarea name="source" required maxlength="4000" rows="4"></textarea></label>'
                       '<button>Find action items</button>')
        content = (
            f'<section><h2>Plan my day</h2>{plan_form}<div id="live-focus-plan">{plan}</div></section>'
            '<script src="/assets/focus-plan.js" defer></script>'
            f'<section><h2>Ask Athena</h2>{answer_block}</section>'
            f'<section><h2>Capture action items</h2>{capture}{capture_drafts}</section>'
            f'<section><h2>Open priorities</h2>{shortlist or "<p>No open commitments.</p>"}</section>'
            f'<section><h2>Planning preferences</h2>{settings}</section>'
        )
        return (content + self.waiting_followups(day, rows) + self.weekly_review(day, zone, rows),
                self.overview(day, rows, events, active_goals))

    def weekly_review(self, day, zone, rows):
        today = dt.date.fromisoformat(day)
        monday = today - dt.timedelta(days=today.weekday())
        start, end = office_calendar.local_bounds(monday, zone, 7)
        with self.tracker.connect() as db:
            totals, _, _ = activity.report(db, start, end)
            completed = db.execute("""
                SELECT t.id, t.title, estimates.minutes
                FROM tasks t JOIN events e ON e.task_id=t.id
                LEFT JOIN office_estimates estimates ON estimates.task_id=t.id
                WHERE t.status='completed' AND e.event='Status changed manually to completed'
                  AND e.happened>=? AND e.happened<?
                GROUP BY t.id ORDER BY MAX(e.happened) DESC
            """, (start.isoformat(), end.isoformat())).fetchall()
        planned = sum(row["minutes"] or 0 for row in completed)
        logged = ", ".join(f"{self.esc(kind)} {round(seconds / 60)} min"
                           for kind, seconds in sorted(totals.items()) if seconds)
        carryover = [row for row in rows if row["due"] and row["due"] <= day]
        blockers = [row for row in rows if not office.actionable(row)]
        next_priorities = [row for row in rows if office.actionable(row)][:5]
        sections = []
        for heading, entries in (("Completed", completed), ("Due carryover", carryover),
                                 ("Waiting or blocked", blockers), ("Upcoming priorities", next_priorities)):
            items = "".join(f'<li><a href="/task?id={row["id"]}">{self.esc(row["title"])}</a></li>'
                            for row in entries)
            sections.append(f"<h3>{heading} ({len(entries)})</h3>" +
                            (f"<ul>{items}</ul>" if items else "<p>None.</p>"))
        return (f'<section><details><summary>Weekly review · Week of {monday:%d %b}</summary>'
                f'<p>Saved estimates for completed commitments: {planned} min.</p>'
                f'<p>Recorded activity across the week: {logged or "none"}.</p>'
                + "".join(sections) + '</details></section>')

    def priority(self, row, learning):
        esc, form = self.esc, self.form
        task_id = row["id"]
        hidden = f'<input type="hidden" name="id" value="{task_id}">'
        estimate = form("/office/estimate", hidden +
            f'<label>Estimate in minutes<input name="minutes" type="number" min="5" max="480" '
            f'value="{row["minutes"] or ""}" placeholder="25" required></label><button>Save estimate</button>')
        vote = form("/office/vote", hidden +
            '<button name="direction" value="higher">Higher priority</button> '
            '<button name="direction" value="lower">Lower priority</button>') if learning else ""
        due = row["due"] or "No deadline"
        return (f'<article><div><h3><a href="/task?id={task_id}">{esc(row["title"])}</a></h3>'
                f'<p>{esc(due)} · {esc(row["kind"])} · {esc(row["status"])}</p>{vote}</div>{estimate}</article>')

    def live_plan(self, day, minutes, zone, rows, events, revision="", *, prefs=None):
        prefs = prefs or {}
        focus_start = dt.time.fromisoformat(prefs.get("focus_start", "09:00"))
        focus_end = dt.time.fromisoformat(prefs.get("focus_end", "18:00"))
        busy = [event for event in events if event["busy"]]
        key = sha256(json.dumps([day, minutes, str(zone), str(focus_start), str(focus_end), rows, busy], default=str,
                                sort_keys=True).encode()).hexdigest()
        if key == revision:
            return key, None
        plan = self.plan(day, rows, minutes, zone, busy, focus_start, focus_end) if minutes is not None else ""
        return key, f'<div data-plan-revision="{key}">{plan}</div>'

    def plan(self, day, rows, minutes, zone, busy, focus_start, focus_end):
        now = self.tracker.utc_now()
        windows = office.free_windows(now, zone, busy, focus_start, focus_end)
        planned, remaining, followups = office.build_plan(rows, minutes, windows)
        esc = self.esc
        items = "".join(
            f'<li>{row["start"]:%H:%M}–{row["end"]:%H:%M} · <a href="/task?id={row["id"]}">{esc(row["title"])}</a> · {row["duration"]} min'
            f'{" (default estimate)" if row["minutes"] is None else ""}</li>'
            for row in planned)
        waiting = "".join(f'<li><a href="/task?id={row["id"]}">{esc(row["title"])}</a></li>'
                          for row in followups[:5])
        result = (f'<h3>Suggested time blocks</h3><p>{minutes - remaining} min planned · '
                  f'{remaining} min unallocated · Focus window {focus_start:%H:%M}–{focus_end:%H:%M}</p>')
        result += f'<ol>{items}</ol>' if items else '<p>No open commitment fits the available time.</p>'
        if waiting:
            result += f'<h3>Follow up separately</h3><ul>{waiting}</ul>'
        if busy:
            result += '<h3>Calendar commitments</h3><ul>' + ''.join(
                f'<li>{esc(event["start_label"])} – {esc(event["end_label"])} · {esc(event["title"])}</li>'
                for event in busy) + '</ul>'
        return self.plan_changes(day, minutes, zone, now, rows, busy, planned) + result

    def plan_changes(self, day, minutes, zone, now, rows, busy, planned):
        current = {
            "day": day,
            "minutes": minutes,
            "zone": str(zone),
            "calendar": [[event["start"], event["end"]] for event in busy],
            "tasks": [[row["id"], row["due"], row["status"], row["minutes"]] for row in rows],
            "blocks": {str(row["id"]): [row["title"], row["start"].isoformat(), row["end"].isoformat()]
                       for row in planned},
        }
        with self.tracker.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            profile = office.profile(db)
            previous = json.loads(profile.get("daily_plan_snapshot", "{}"))
            if profile.get("daily_plan") == f"{day}:{minutes}" and previous != current:
                office.set_profile(db, "daily_plan_snapshot", json.dumps(current))
        if previous.get("day") != day or previous.get("zone") != str(zone):
            return ""

        old = {key: block for key, block in previous["blocks"].items()
               if dt.datetime.fromisoformat(block[2]) > now}
        new = current["blocks"]
        changes = []
        for key, (title, start, end) in new.items():
            if key not in old:
                changes.append(f"{title} added at {dt.datetime.fromisoformat(start):%H:%M}.")
            elif old[key][1:] != [start, end]:
                changes.append(f"{title} moved from {dt.datetime.fromisoformat(old[key][1]):%H:%M} "
                               f"to {dt.datetime.fromisoformat(start):%H:%M}.")
        for key, (title, _, _) in old.items():
            if key not in new:
                changes.append(f"{title} removed from the remaining plan.")
        if not changes:
            return ""
        reasons = []
        for field, reason in (
            ("calendar", "Busy calendar blocks changed"),
            ("tasks", "Commitments, deadlines, estimates, or priorities changed"),
            ("minutes", "The focus budget changed"),
        ):
            if previous[field] != current[field]:
                reasons.append(reason)
        explanation = ". ".join(reasons or ["The remaining workday was recalculated from the current time"])
        items = "".join(f"<li>{self.esc(change)}</li>" for change in changes)
        return f"<h3>Plan changes</h3><p>{self.esc(explanation)}.</p><ul>{items}</ul>"

    def ask(self, fields):
        token = fields.get("dialogue") or None
        best_effort = bool(token and fields.get("best_effort") == "1")
        question = fields.get("question", "").strip()
        if best_effort:
            question = "Give a best-effort answer to my request using the details you have. State assumptions if needed."
        if not 0 < len(question) <= 600:
            raise ValueError("Enter a question or follow-up of up to 600 characters.")
        now = self.tracker.utc_now()
        day, prefs, rows = self.data()
        if token:
            with self.tracker.connect() as db:
                messages, version = office.load_dialogue(db, token, now)
        else:
            messages, version = [], 0
        messages.append({"role": "user", "text": question})
        if len(messages) > 7:
            messages = messages[:1] + messages[-6:]
        zone, events, active_goals = self.schedule(day)
        start, end = office_calendar.local_bounds(dt.date.fromisoformat(day), zone)
        with self.tracker.connect() as db:
            totals, _, _ = activity.report(db, start, end)
            completed = db.execute("""
                SELECT t.title FROM tasks t JOIN events e ON e.task_id=t.id
                WHERE t.status='completed' AND e.event='Status changed manually to completed'
                  AND e.happened>=? AND e.happened<?
                GROUP BY t.id ORDER BY MAX(e.happened) DESC LIMIT 8
            """, (start.isoformat(), end.isoformat()))
            outcomes = {"completed": [row["title"][:100] for row in completed],
                        "recorded_minutes": {kind: round(span / 60) for kind, span in totals.items()}}
        kind, output = local_model.respond(messages, rows, prefs, day,
                                          calendar=events, goals=active_goals, outcomes=outcomes,
                                          best_effort=best_effort)
        if kind == "question":
            messages.append({"role": "assistant", "text": output[:600]})
            with self.tracker.connect() as db:
                token = office.save_dialogue(db, token, version, messages, now)
            return self.body(followup=output, token=token)
        if token:
            with self.tracker.connect() as db:
                office.save_dialogue(db, token, version, [], now)
        return self.body(answer=output)

    def capture(self, source):
        source = source.strip()
        if not source or len(source) > 4000:
            raise ValueError("Paste up to 4,000 characters of notes or message text.")
        lines = re.findall(r"^\s*(?:[-*]\s*)?(?:action(?: item)?\s*:|todo\s*:|\[ \])\s*(\S[^\r\n]*)",
                           source, flags=re.IGNORECASE | re.MULTILINE)
        drafts = []
        for title in dict.fromkeys(line.strip()[:240] for line in lines[:10]):
            drafts.append(self.form("/tasks",
                f'<label>Commitment<input name="title" value="{self.esc(title)}" required maxlength="240"></label>'
                '<label>Owner<input name="owner" maxlength="200"></label>'
                '<label>Due date<input name="due" type="date"></label>'
                f'<label>Source excerpt<textarea name="notes" rows="2">{self.esc(source)}</textarea></label>'
                '<button>Save commitment</button>'))
        result = "".join(drafts) or '<p>No marked action items found. Start each action with “Action:” or “TODO:”.</p>'
        return self.body(capture_drafts=result)

    def action(self, name, fields):
        if name == "ask":
            return self.ask(fields)
        if name == "capture":
            return self.capture(fields.get("source", ""))
        plan_day = self.tracker.today() if name == "plan" else None
        with self.tracker.connect() as db:
            if name == "plan":
                minutes = office.bounded_minutes(fields.get("minutes"), 0, 720, "available focus time")
                office.set_profile(db, "daily_plan", f"{plan_day}:{minutes}")
                if fields.get("remember") == "1":
                    office.set_profile(db, "focus_minutes", minutes)
            elif name == "preferences":
                context = fields.get("context", "").strip()
                if len(context) > 600:
                    raise ValueError("Keep planning preferences within 600 characters.")
                if "focus_start" in fields or "focus_end" in fields:
                    start = dt.time.fromisoformat(fields.get("focus_start") or "09:00")
                    end = dt.time.fromisoformat(fields.get("focus_end") or "18:00")
                    if start.tzinfo or end.tzinfo or start >= end:
                        raise ValueError("Choose a focus window with an end after its start.")
                    office.set_profile(db, "focus_start", start.strftime("%H:%M"))
                    office.set_profile(db, "focus_end", end.strftime("%H:%M"))
                office.set_profile(db, "context", context)
                office.set_profile(db, "learning", "on" if fields.get("learning") == "on" else "off")
            elif name == "vote":
                if office.profile(db).get("learning", "on") == "off":
                    raise ValueError("Enable priority learning in planning preferences.")
                office.vote(db, int(fields["id"]), fields.get("direction"))
            elif name == "estimate":
                office.set_estimate(db, int(fields["id"]), fields.get("minutes"))
            elif name == "forget-vote":
                db.execute("DELETE FROM office_priority_votes WHERE task_id=?", (int(fields.get("id", "")),))
            elif name == "reset":
                office.reset_learning(db)
        if name == "plan":
            return self.body(minutes=minutes)
        return None
