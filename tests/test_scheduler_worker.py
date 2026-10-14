import sqlite3
import unittest
from unittest.mock import Mock, patch
from test_tracker import m

class SchedulerWorkerTest(unittest.TestCase):
    def test_stopped_worker_does_no_poll(self):
        stop=Mock();stop.is_set.return_value=True
        with patch.object(m,'alert_snapshot') as snapshot:m.scheduler(stop)
        snapshot.assert_not_called();stop.wait.assert_not_called()

    def test_poll_then_wait_between_ticks(self):
        stop=Mock();stop.is_set.side_effect=[False,False,True]
        with patch.object(m,'alert_snapshot') as snapshot:m.scheduler(stop)
        self.assertEqual(snapshot.call_count,2)
        self.assertEqual([call.args for call in stop.wait.call_args_list],[(5,),(5,)])

    def test_storage_failure_retries_without_marking_delivery(self):
        stop=Mock();stop.is_set.side_effect=[False,False,True]
        with patch.object(m,'alert_snapshot',side_effect=[sqlite3.OperationalError('locked'),{}]) as snapshot:
            m.scheduler(stop)
        self.assertEqual(snapshot.call_count,2)
        self.assertEqual(stop.wait.call_count,2)
