"""Quiet hours and local voice notification profiles."""

from datetime import time, timedelta
import hashlib
from zoneinfo import ZoneInfo


PROFILES = {
    "Gentle": "A commitment is due in fifteen minutes.",
    "Firm": "A commitment is due now.",
    "Urgent": "A commitment is overdue.",
    "Completion": "A commitment is complete.",
}


def initialize(db):
    db.execute("CREATE TABLE IF NOT EXISTS office_spoken(id TEXT PRIMARY KEY, happened TEXT NOT NULL)")


def settings(db):
    defaults = {"voice_enabled": "off", "quiet_start": "22:00", "quiet_end": "07:00",
                "voice_titles": "off"}
    return {**defaults, **dict(db.execute(
        "SELECT key,value FROM preferences WHERE key IN ('voice_enabled','quiet_start','quiet_end','voice_titles')"))}


def save(db, fields):
    try:
        first = time.fromisoformat(fields["quiet_start"]).strftime("%H:%M")
        last = time.fromisoformat(fields["quiet_end"]).strftime("%H:%M")
    except (KeyError, ValueError) as exc:
        raise ValueError("Choose a valid start and end time for quiet hours.") from exc
    db.executemany("INSERT OR REPLACE INTO preferences VALUES (?,?)",
        (("voice_enabled", "on" if fields.get("enabled") == "1" else "off"),
         ("voice_titles", "on" if fields.get("titles") == "1" else "off"),
         ("quiet_start", first), ("quiet_end", last)))


def in_quiet_hours(now, settings, zone):
    local = now.astimezone(zone).time()
    first, last = (time.fromisoformat(settings[key]) for key in ("quiet_start", "quiet_end"))
    if first <= last:
        return first <= local < last
    return local >= first or local < last


def voice_entries(db, now, titles):
    data = []
    reminders = db.execute("""
        SELECT t.id,t.title,p.deadline,p.snoozed_until,s.dismissed,s.deadline AS dismissed_deadline
        FROM reminder_plans p JOIN tasks t ON t.id=p.task_id
        LEFT JOIN alert_state s ON s.task_id=t.id WHERE t.status!='completed'
    """)
    from datetime import datetime

    def add(event_id, profile, title):
        key = hashlib.sha256(event_id.encode()).hexdigest()
        if not db.execute("SELECT 1 FROM office_spoken WHERE id=?", (key,)).fetchone():
            prefix = f"{title[:160]}. " if titles else ""
            data.append({"id": key, "profile": profile, "text": prefix + PROFILES[profile]})

    for row in reminders:
        if row["dismissed"] and row["dismissed_deadline"] == row["deadline"]:
            continue
        if row["snoozed_until"] and datetime.fromisoformat(row["snoozed_until"]) > now:
            continue
        remaining = datetime.fromisoformat(row["deadline"]) - now
        if timedelta(minutes=10) < remaining <= timedelta(minutes=15):
            profile = "Gentle"
        elif -timedelta(minutes=2) <= remaining <= timedelta(0):
            profile = "Firm"
        elif -timedelta(minutes=30) <= remaining < -timedelta(minutes=2):
            profile = "Urgent"
        else:
            continue
        add(f'{row["id"]},{row["deadline"]},{profile}', profile, row["title"])
    completed = db.execute("""
        SELECT e.id,t.title FROM events e JOIN tasks t ON t.id=e.task_id
        WHERE e.event='Status changed manually to completed' AND t.status='completed' AND e.happened>=?
    """, ((now - timedelta(minutes=2)).isoformat(),))
    for row in completed:
        add(f'completion,{row["id"]}', "Completion", row["title"])
    return data[:20]


def desktop_snapshot(tracker):
    now = tracker.utc_now()
    snapshot = tracker.alert_snapshot(now)
    zone = ZoneInfo(tracker.preferences()["timezone"])
    with tracker.connect() as db:
        config = settings(db)
        quiet = in_quiet_hours(now, config, zone)
        voice = voice_entries(db, now, config["voice_titles"] == "on") if config["voice_enabled"] == "on" and not quiet else []
    return {**snapshot, "quiet": quiet, "voice": voice}


def acknowledge(db, event_id, now):
    if len(event_id) != 64 or any(char not in "0123456789abcdef" for char in event_id):
        raise ValueError("Unknown voice event.")
    db.execute("INSERT OR IGNORE INTO office_spoken VALUES (?,?)", (event_id, now.isoformat()))
    db.execute("DELETE FROM office_spoken WHERE happened<?", ((now - timedelta(days=7)).isoformat(),))
