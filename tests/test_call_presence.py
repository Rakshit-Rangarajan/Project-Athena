from datetime import datetime, timedelta, timezone
import unittest

from app.call_presence import CallInterval, CallPresenceTracker


class CallPresenceTests(unittest.TestCase):
    def test_busy_is_not_a_call_and_only_one_interval_is_emitted(self):
        tracker = CallPresenceTracker()
        start = datetime(2026, 12, 3, tzinfo=timezone.utc)
        end = start + timedelta(minutes=15)

        self.assertIsNone(tracker.observe("Busy", start - timedelta(minutes=1)))
        self.assertIsNone(tracker.observe("InACall", start))
        self.assertIsNone(tracker.observe("InACall", start + timedelta(minutes=2)))
        self.assertIsNone(tracker.observe("Busy", start + timedelta(minutes=1)))
        self.assertIsNone(tracker.observe("PresenceUnknown", end - timedelta(minutes=1)))
        self.assertEqual(tracker.observe("Busy", end), CallInterval(start, end))
        self.assertIsNone(tracker.observe("InAMeeting", end + timedelta(minutes=1)))

    def test_timestamp_requires_timezone(self):
        with self.assertRaises(ValueError):
            CallPresenceTracker().observe("InACall", datetime(2026, 12, 3))
