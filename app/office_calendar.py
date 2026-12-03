"""Read-only Outlook calendar sync and local iCalendar import."""

from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from threading import RLock
import os
import re
from urllib.parse import urlsplit


UTC = timezone.utc
SCOPES = ["Calendars.ReadBasic"]
GRAPH_URL = "https://graph.microsoft.com/v1.0/me/calendar/calendarView"


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS office_calendar (
            source TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL,
            start TEXT NOT NULL, end TEXT NOT NULL, type TEXT NOT NULL,
            busy INTEGER NOT NULL, PRIMARY KEY (source, id)
        );
        CREATE INDEX IF NOT EXISTS office_calendar_start ON office_calendar(start, end);
        CREATE TABLE IF NOT EXISTS office_calendar_state (
            source TEXT PRIMARY KEY, synced TEXT NOT NULL
        );
    """)


def local_bounds(day, zone, days=1):
    return (datetime.combine(day, time.min, zone).astimezone(UTC),
            datetime.combine(day + timedelta(days=days), time.min, zone).astimezone(UTC))


def events(db, start, end, zone):
    result = []
    for row in db.execute("""
        SELECT * FROM office_calendar WHERE start<? AND end>? ORDER BY start, end
        """, (end.isoformat(), start.isoformat())):
        entry = dict(row)
        for field in ("start", "end"):
            stamp = datetime.fromisoformat(entry[field]).astimezone(zone)
            entry[field + "_label"] = stamp.strftime("%a %d %b, %H:%M")
        result.append(entry)
    return result


def replace_events(db, source, rows):
    db.execute("DELETE FROM office_calendar WHERE source=?", (source,))
    db.executemany("INSERT OR REPLACE INTO office_calendar VALUES (?,?,?,?,?,?,?)",
        ((source, *row) for row in rows))
    db.execute("INSERT OR REPLACE INTO office_calendar_state VALUES (?,?)",
               (source, datetime.now(UTC).isoformat()))


def clear_events(db, source):
    db.execute("DELETE FROM office_calendar WHERE source=?", (source,))
    db.execute("DELETE FROM office_calendar_state WHERE source=?", (source,))


def as_utc(value, zone=UTC):
    if not isinstance(value, datetime):
        value = datetime.combine(value, time.min)
    if value.tzinfo is None:
        value = value.replace(tzinfo=zone)
    return value.astimezone(UTC).isoformat()


def parse_ics(raw, zone, day):
    import icalendar
    import recurring_ical_events

    if not raw.strip():
        raise ValueError("Paste or select an iCalendar file.")
    start, end = local_bounds(day, zone, 32)
    try:
        calendar = icalendar.Calendar.from_ical(raw)
        components = recurring_ical_events.of(calendar).between(start.astimezone(zone), end.astimezone(zone))
        if len(components) > 3000:
            raise ValueError("The calendar contains too many events in the import window.")
        rows = []
        for event in components:
            if str(event.get("STATUS")) == "CANCELLED":
                continue
            first = event.decoded("DTSTART")
            if "DTEND" in event:
                last = event.decoded("DTEND")
            elif "DURATION" in event:
                last = first + event.decoded("DURATION")
            else:
                last = first + (timedelta(hours=1) if isinstance(first, datetime) else timedelta(days=1))
            first, last = as_utc(first, zone), as_utc(last, zone)
            if first >= last:
                continue
            title = "Private event" if str(event.get("CLASS")) in ("PRIVATE", "CONFIDENTIAL") else str(event.get("SUMMARY", "Calendar event"))
            rows.append((f"{event.get('UID', '')}:{first}", title[:240], first, last,
                         "Imported", int(str(event.get("TRANSP")) != "TRANSPARENT")))
        return rows
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Athena could not read this iCalendar file.") from exc


def graph_events(payload):
    result = []
    for event in payload:
        if event.get("isCancelled"):
            continue
        try:
            start = as_utc(datetime.fromisoformat(event["start"]["dateTime"]))
            end = as_utc(datetime.fromisoformat(event["end"]["dateTime"]))
            if start >= end:
                continue
        except (KeyError, TypeError, ValueError):
            continue
        private = event.get("sensitivity") in ("private", "confidential", "personal")
        title = "Private event" if private else event.get("subject") or "Calendar event"
        event_type = "Teams" if event.get("onlineMeetingProvider") == "teamsForBusiness" else (
            "Online meeting" if event.get("isOnlineMeeting") else "Calendar event")
        result.append((event["id"], title[:240], start, end, event_type,
                       int(event.get("showAs") not in ("free", "workingElsewhere"))))
    return result


class MicrosoftCalendar:
    def __init__(self, tracker, port):
        self.tracker, self.port = tracker, port
        self.client_id = os.environ.get("ATHENA_MICROSOFT_CLIENT_ID", "")
        self.tenant = os.environ.get("ATHENA_MICROSOFT_TENANT_ID", "organizations")
        self.lock = RLock()
        self.pending = {}
        self.error = ""

    @property
    def configured(self):
        return os.name == "nt" and bool(re.fullmatch(r"[0-9a-fA-F-]{36}", self.client_id)) and bool(
            re.fullmatch(r"[A-Za-z0-9.-]+", self.tenant))

    @property
    def cache_file(self):
        return Path(self.tracker.DATA) / "microsoft-tokens.bin"

    @property
    def connected(self):
        return self.configured and self.cache_file.is_file()

    def application(self):
        from msal import PublicClientApplication
        from msal_extensions import FilePersistenceWithDataProtection, PersistedTokenCache

        if not self.configured:
            raise ValueError("Configure your Microsoft Entra app ID on Windows first.")
        self.tracker.DATA.mkdir(parents=True, exist_ok=True)
        cache = PersistedTokenCache(FilePersistenceWithDataProtection(str(self.cache_file)))
        return PublicClientApplication(self.client_id, authority=f"https://login.microsoftonline.com/{self.tenant}",
                                       token_cache=cache, timeout=10)

    @property
    def presence_enabled(self):
        return os.environ.get("ATHENA_TEAMS_PRESENCE") == "1"

    def scopes(self):
        return [*SCOPES, "Presence.Read"] if self.presence_enabled else SCOPES

    def presence(self):
        import requests

        with self.lock:
            if not self.connected or not self.presence_enabled:
                return None
            app = self.application()
            accounts = app.get_accounts()
            token = app.acquire_token_silent(["Presence.Read"], account=accounts[0]) if accounts else None
            if not token or "access_token" not in token:
                raise ValueError("Reconnect Microsoft 365 to grant Teams presence access.")
            response = requests.get(
                "https://graph.microsoft.com/v1.0/me/presence",
                headers={"Authorization": "Bearer " + token["access_token"]},
                timeout=10, allow_redirects=False,
            )
            if response.status_code != 200:
                raise ValueError(f"Microsoft presence sync failed (HTTP {response.status_code}).")
            return response.json().get("activity")

    def connect(self):
        with self.lock:
            flow = self.application().initiate_auth_code_flow(
                self.scopes(), redirect_uri=f"http://127.0.0.1:{self.port}/calendar/callback",
                prompt="select_account")
            self.pending = {flow["state"]: (datetime.now(UTC) + timedelta(minutes=10), flow)}
            return flow["auth_uri"]

    def complete(self, parameters):
        with self.lock:
            pending = self.pending.pop(parameters.get("state", ""), None)
            if not pending or pending[0] <= datetime.now(UTC):
                raise ValueError("Your Microsoft sign-in expired. Start the connection again.")
            app = self.application()
            response = app.acquire_token_by_auth_code_flow(pending[1], parameters)
            if "access_token" not in response:
                raise ValueError("Microsoft did not grant calendar access. Check your tenant's consent settings.")
            current_id = response.get("id_token_claims", {}).get("oid")
            if current_id:
                for account in app.get_accounts():
                    if account.get("local_account_id") != current_id:
                        app.remove_account(account)

    def disconnect(self):
        with self.lock:
            self.pending.clear()
            self.cache_file.unlink(missing_ok=True)
            with self.tracker.connect() as db:
                clear_events(db, "microsoft")
            self.error = ""

    def sync(self):
        import requests
        from zoneinfo import ZoneInfo

        with self.lock:
            if not self.connected:
                raise ValueError("Connect Microsoft 365 first.")
            app = self.application()
            accounts = app.get_accounts()
            token = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
            if not token or "access_token" not in token:
                raise ValueError("Microsoft sign-in needs renewal. Reconnect your calendar.")
            zone = ZoneInfo(self.tracker.preferences()["timezone"])
            start, end = local_bounds(date.fromisoformat(self.tracker.today()), zone, 8)
            params = {"startDateTime": start.isoformat(), "endDateTime": end.isoformat(),
                      "$select": "id,subject,start,end,isCancelled,showAs,sensitivity,isOnlineMeeting,onlineMeetingProvider",
                      "$top": 250}
            headers = {"Authorization": "Bearer " + token["access_token"], "Prefer": 'outlook.timezone="UTC"'}
            url = GRAPH_URL
            rows = []
            for _ in range(20):
                parts = urlsplit(url)
                if (parts.scheme, parts.netloc) != ("https", "graph.microsoft.com") or not re.fullmatch(
                        r"/v1\.0/(?:me|users/[A-Za-z0-9._%@-]+)/(?:calendar/)?calendarview", parts.path.lower()):
                    raise ValueError("Microsoft returned an unexpected calendar page.")
                response = requests.get(url, params=params, headers=headers, timeout=10, allow_redirects=False)
                if response.status_code != 200:
                    raise ValueError(f"Microsoft calendar sync failed (HTTP {response.status_code}).")
                payload = response.json()
                rows.extend(graph_events(payload["value"]))
                url, params = payload.get("@odata.nextLink"), None
                if not url:
                    with self.tracker.connect() as db:
                        replace_events(db, "microsoft", rows)
                    self.error = ""
                    return len(rows)
            raise ValueError("Microsoft calendar returned too many pages for one sync.")
