import datetime as dt
import unittest
import tempfile
from pathlib import Path
from test_tracker import m

class ReminderTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        m.DATA = Path(self.temp.name)
        m.initialize()
        self.now = dt.datetime(2026, 10, 14, 10, tzinfo=dt.timezone.utc)
        self.task = m.add_task({'title': 'Deliver report'})

    def tearDown(self):
        self.temp.cleanup()

    def plan(self, hours=2, urgency='normal'):
        m.plan_reminder(self.task, (self.now+dt.timedelta(hours=hours)).isoformat(), urgency, self.now)

    def test_escalation_boundaries(self):
        self.plan(25)
        self.assertEqual(m.reminders(self.now), [])
        self.assertEqual(m.reminders(self.now+dt.timedelta(hours=1))[0]['level'], 'check-in')
        self.assertEqual(m.reminders(self.now+dt.timedelta(hours=24))[0]['level'], 'due soon')
        self.assertEqual(m.reminders(self.now+dt.timedelta(hours=25))[0]['level'], 'overdue')

    def test_urgency_changes_check_in_window(self):
        self.plan(3, 'urgent')
        self.assertEqual(m.reminders(self.now), [])
        self.assertEqual(len(m.reminders(self.now+dt.timedelta(hours=1))), 1)

    def test_snooze_survives_restart_and_expires(self):
        self.plan()
        m.snooze_reminder(self.task, 30, self.now)
        m.initialize()
        self.assertEqual(m.reminders(self.now), [])
        self.assertEqual(len(m.reminders(self.now+dt.timedelta(minutes=30))), 1)

    def test_completion_stops_and_reschedule_clears_snooze(self):
        self.plan()
        m.snooze_reminder(self.task, 30, self.now)
        self.plan()
        self.assertEqual(len(m.reminders(self.now)), 1)
        m.set_status(self.task, 'completed')
        self.assertEqual(m.reminders(self.now), [])

    def test_invalid_plans_leave_no_schedule(self):
        for deadline in ['2026-10-14T18:00', 'invalid']:
            with self.assertRaises(ValueError): m.plan_reminder(self.task, deadline)
        with self.assertRaises(ValueError): m.plan_reminder(999, self.now.isoformat())
        with self.assertRaises(ValueError): self.plan(2, 'unknown')
        self.assertEqual(m.reminders(self.now), [])

    def test_timezone_normalization_and_audit(self):
        m.plan_reminder(self.task, '2026-10-15T00:30:00+05:30', now=self.now)
        with m.connect() as db:
            self.assertEqual(db.execute('SELECT deadline FROM reminder_plans').fetchone()[0], '2026-10-14T19:00:00+00:00')
            self.assertEqual(db.execute('SELECT count(*) FROM reminder_log').fetchone()[0], 1)
        self.assertEqual(m.tasks()[0]['due'], '2026-10-15')

    def test_snooze_validation(self):
        for minutes in [0, 1441]:
            with self.assertRaises(ValueError): m.snooze_reminder(self.task, minutes, self.now)
        with self.assertRaises(ValueError): m.snooze_reminder(self.task, 30, self.now)

    def test_inbox_escapes_title(self):
        m.set_status(self.task, 'completed')
        task = m.add_task({'title':'<script>unsafe</script>'})
        m.plan_reminder(task, '2020-01-01T00:00:00+00:00')
        self.assertIn('&lt;script&gt;', m.render('reminders'))
        self.assertNotIn('<script>unsafe', m.render('reminders'))
