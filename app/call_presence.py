"""Translate Teams presence samples into approximate call intervals."""

from dataclasses import dataclass
from datetime import datetime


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
