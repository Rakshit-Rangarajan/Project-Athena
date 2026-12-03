"""Translate Teams presence samples into approximate call intervals."""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import sqlite3

import requests

from app import activity


@dataclass(frozen=True)
class CallInterval:
    started_at: datetime
    ended_at: datetime


@dataclass
class CallPresenceTracker:
    """Keep one active interval and ignore missing or out-of-order samples."""

    _started_at: datetime | None = None
    _last_observed_at: datetime | None = None

    def observe(self, activity: str | None, observed_at: datetime) -> CallInterval | None:
        if observed_at.utcoffset() is None:
            raise ValueError("Presence timestamps must include a timezone.")
        if self._last_observed_at is not None and observed_at <= self._last_observed_at:
            return None
        self._last_observed_at = observed_at

        if activity in (None, "", "PresenceUnknown", "UnknownFutureValue"):
            return None
        if activity == "InACall":
            if self._started_at is None:
                self._started_at = observed_at
            return None
        if self._started_at is None:
            return None

        interval = CallInterval(self._started_at, observed_at)
        self._started_at = None
        return interval


def initialize(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS office_call_drafts (
            id INTEGER PRIMARY KEY, start TEXT NOT NULL, end TEXT NOT NULL,
            UNIQUE(start, end)
        )
    """)


def pending(db, start, end):
    return db.execute(
        "SELECT * FROM office_call_drafts WHERE end > ? AND start < ? ORDER BY start",
        (start.isoformat(), end.isoformat()),
    ).fetchall()


def review(db, fields, zone, confirm):
    row = db.execute("SELECT id FROM office_call_drafts WHERE id = ?", (int(fields["id"]),)).fetchone()
    if row is None:
        return
    if confirm:
        start, end = (datetime.fromisoformat(fields[key]).replace(tzinfo=zone).astimezone(timezone.utc)
                      for key in ("start", "end"))
        activity.log_manual(db, start, end, "meeting", fields.get("detail", "").strip() or "Teams call")
    db.execute("DELETE FROM office_call_drafts WHERE id = ?", (row["id"],))


def monitor(tracker, stop, graph):
    if not graph.presence_enabled:
        return
    calls = CallPresenceTracker()
    while not stop.is_set():
        try:
            status = graph.presence()
            now = datetime.now(timezone.utc)
            if status in (None, "", "PresenceUnknown", "UnknownFutureValue"):
                calls = CallPresenceTracker()
            else:
                interval = calls.observe(status, now)
                if interval:
                    with tracker.connect() as db:
                        db.execute("INSERT OR IGNORE INTO office_call_drafts(start, end) VALUES (?, ?)",
                                   (interval.started_at.isoformat(), interval.ended_at.isoformat()))
                with tracker.connect() as db:
                    db.execute("DELETE FROM office_call_drafts WHERE end < ?",
                               ((now - timedelta(days=14)).isoformat(),))
        except (ValueError, OSError, AttributeError, requests.RequestException, sqlite3.Error):
            calls = CallPresenceTracker()
        stop.wait(30)
