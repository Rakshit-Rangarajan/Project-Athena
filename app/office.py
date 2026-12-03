"""Local planning preferences, priority feedback, and short-lived conversations."""

from datetime import date, datetime, time, timedelta
import json
import secrets


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS office_profile (
            key TEXT PRIMARY KEY, value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS office_priority_votes (
            task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
            kind TEXT NOT NULL, value INTEGER NOT NULL CHECK (value IN (-1, 1))
        );
        CREATE TABLE IF NOT EXISTS office_dialogues (
            id TEXT PRIMARY KEY, messages TEXT NOT NULL,
            expires TEXT NOT NULL, version INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS office_estimates (
            task_id INTEGER PRIMARY KEY REFERENCES tasks(id),
            minutes INTEGER NOT NULL CHECK (minutes BETWEEN 5 AND 480)
        );
    """)


def bounded_minutes(value, minimum, maximum, label):
    try:
        minutes = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Enter {label} in minutes ({minimum}–{maximum}).") from exc
    if not minimum <= minutes <= maximum:
        raise ValueError(f"Enter {label} in minutes ({minimum}–{maximum}).")
    return minutes


def profile(db):
    return dict(db.execute("SELECT key, value FROM office_profile"))


def set_profile(db, key, value):
    db.execute("""
        INSERT INTO office_profile VALUES (?,?)
        ON CONFLICT(key) DO UPDATE SET value=excluded.value
    """, (key, str(value)))


def vote(db, task_id, direction):
    values = {"higher": 1, "lower": -1}
    if direction not in values:
        raise ValueError("Choose higher or lower priority.")
    result = db.execute("""
        INSERT INTO office_priority_votes
        SELECT id, kind, ? FROM tasks WHERE id=? AND status!='completed'
        ON CONFLICT(task_id) DO UPDATE SET kind=excluded.kind, value=excluded.value
    """, (values[direction], task_id))
    if result.rowcount != 1:
        raise ValueError("That commitment is no longer open.")


def set_estimate(db, task_id, value):
    minutes = bounded_minutes(value, 5, 480, "an estimate")
    result = db.execute("""
        INSERT INTO office_estimates
        SELECT id, ? FROM tasks WHERE id=?
        ON CONFLICT(task_id) DO UPDATE SET minutes=excluded.minutes
    """, (minutes, task_id))
    if result.rowcount != 1:
        raise ValueError("Commitment was not found.")


def reset_learning(db):
    db.execute("DELETE FROM office_profile WHERE key!='learning'")
    db.execute("DELETE FROM office_priority_votes")
    db.execute("DELETE FROM office_dialogues")


def priority_scores(db):
    return dict(db.execute("SELECT kind, sum(value) FROM office_priority_votes GROUP BY kind"))


def priorities(db, day):
    votes = priority_scores(db)
    next_week = (date.fromisoformat(day) + timedelta(days=7)).isoformat()
    rows = db.execute("""
        SELECT t.id,t.title,t.kind,t.status,t.due,t.owner,
               COALESCE(v.value, 0) AS vote, e.minutes
        FROM tasks t
        LEFT JOIN office_priority_votes v ON t.id=v.task_id AND t.kind=v.kind
        LEFT JOIN office_estimates e ON t.id=e.task_id
        WHERE t.status!='completed'
    """)

    def key(task):
        due = task["due"]
        if due and due <= day:
            band = 0
        elif due and due <= next_week:
            band = 1
        else:
            band = 2
        score = max(-3, min(3, votes.get(task["kind"], 0))) + 3 * task["vote"]
        return (band, -score, due or "9999-12-31", task["status"] != "in progress", task["id"])

    return sorted((dict(row) for row in rows), key=key)


def free_windows(now, zone, busy, focus_start=time(9), focus_end=time(18)):
    local = now.astimezone(zone)
    rounded = local.replace(second=0, microsecond=0)
    if rounded < local:
        rounded += timedelta(minutes=1)
    start = max(rounded, datetime.combine(local.date(), focus_start, zone))
    end = datetime.combine(local.date(), focus_end, zone)
    windows = []
    for event in busy:
        first = datetime.fromisoformat(event["start"]).astimezone(zone)
        last = datetime.fromisoformat(event["end"]).astimezone(zone)
        if start < first < end:
            windows.append((start, first))
        if last > start:
            start = last
        if start >= end:
            break
    if start < end:
        windows.append((start, end))
    return windows


def build_plan(rows, budget, windows):
    remaining = budget
    planned, followups = [], []
    windows = list(windows)
    for row in rows:
        if not actionable(row):
            followups.append(row)
            continue
        duration = row["minutes"] or 25
        if duration > remaining:
            continue
        for index, (start, end) in enumerate(windows):
            finish = start + timedelta(minutes=duration)
            if finish <= end:
                planned.append({**row, "duration": duration, "start": start, "end": finish})
                windows[index] = (finish, end)
                remaining -= duration
                break
    planned.sort(key=lambda row: row["start"])
    return planned, remaining, followups


def actionable(row):
    return row["kind"] != "promise to me" and row["status"] not in ("waiting", "blocked")


def load_dialogue(db, token, now):
    row = db.execute("""
        SELECT messages, version FROM office_dialogues WHERE id=? AND expires>?
    """, (token, now.isoformat())).fetchone()
    if row is None:
        raise ValueError("That question expired. Start a new question.")
    return json.loads(row["messages"]), row["version"]


def purge_expired_dialogues(db, now):
    db.execute("DELETE FROM office_dialogues WHERE expires<=?", (now.isoformat(),))


def save_dialogue(db, token, version, messages, now):
    purge_expired_dialogues(db, now)
    expires = (now + timedelta(hours=1)).isoformat()
    if token is None:
        if not messages:
            return None
        token = secrets.token_urlsafe(20)
        db.execute("INSERT INTO office_dialogues VALUES (?,?,?,0)",
                   (token, json.dumps(messages), expires))
        return token
    new_token = secrets.token_urlsafe(20) if messages else None
    if messages:
        change = db.execute("""
            UPDATE office_dialogues SET id=?, messages=?, expires=?, version=version+1
            WHERE id=? AND version=?
        """, (new_token, json.dumps(messages), expires, token, version))
    else:
        change = db.execute("DELETE FROM office_dialogues WHERE id=? AND version=?", (token, version))
    if change.rowcount != 1:
        raise ValueError("This question has already advanced. Use its latest follow-up.")
    return new_token
