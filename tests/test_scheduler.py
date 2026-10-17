import datetime as dt
import importlib.util
from pathlib import Path
import tempfile
import unittest
spec=importlib.util.spec_from_file_location('scheduler_tracker',Path(__file__).parents[1]/'app/main.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();m.DATA=Path(self.temp.name);m.initialize()
        self.now=dt.datetime(2026,10,14,12,tzinfo=dt.timezone.utc)
        self.task=m.add_task({'title':'Deliver'})
        self.deadline=(self.now-dt.timedelta(days=2)).isoformat()
        m.plan_reminder(self.task,self.deadline,now=self.now)
    def tearDown(self):self.temp.cleanup()
    def test_startup_catchup_and_defaults(self):
        m.initialize();snapshot=m.alert_snapshot(self.now)
        self.assertEqual(len(snapshot['alerts']),1)
        self.assertEqual((snapshot['snooze_minutes'],snapshot['repeat_minutes']),(10,5))
    def test_dismiss_persists_without_completion(self):
        m.alert_action(self.task,self.deadline,'dismiss');m.initialize()
        self.assertEqual(m.alert_snapshot(self.now)['alerts'],[])
        self.assertEqual(m.tasks()[0]['status'],'open')
    def test_snooze_and_resume(self):
        old=m.utc_now;m.utc_now=lambda:self.now
        try:m.alert_action(self.task,self.deadline,'snooze')
        finally:m.utc_now=old
        self.assertEqual(m.alert_snapshot(self.now+dt.timedelta(minutes=9))['alerts'],[])
        self.assertEqual(len(m.alert_snapshot(self.now+dt.timedelta(minutes=10))['alerts']),1)
    def test_stale_alert_cannot_dismiss_new_deadline(self):
        m.plan_reminder(self.task,(self.now-dt.timedelta(hours=1)).isoformat())
        with self.assertRaises(ValueError):m.alert_action(self.task,self.deadline,'dismiss')
        self.assertEqual(len(m.alert_snapshot(self.now)['alerts']),1)
    def test_completion_and_future_suppressed(self):
        m.set_status(self.task,'completed');self.assertEqual(m.alert_snapshot(self.now)['alerts'],[])
        m.set_status(self.task,'open');m.plan_reminder(self.task,(self.now+dt.timedelta(hours=1)).isoformat())
        self.assertEqual(m.alert_snapshot(self.now)['alerts'],[])
    def test_reschedule_resets_dismiss(self):
        m.alert_action(self.task,self.deadline,'dismiss')
        m.plan_reminder(self.task,(self.now-dt.timedelta(minutes=1)).isoformat())
        self.assertEqual(len(m.alert_snapshot(self.now)['alerts']),1)
