import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from app import evidence,mcp_sync
from test_tracker import m
from unit.test_mcp_sync import profile,payload
from integration.test_mcp_stdio import fixture_client

class EvidenceSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        m.DATA=Path(self.temp.name);m.initialize();evidence.initialize(m.connect)

    def factory(self,result):
        client=Mock();client.call_read_tool.return_value=result
        manager=Mock();manager.__enter__=Mock(return_value=client);manager.__exit__=Mock(return_value=False)
        return Mock(return_value=manager),client

    def test_real_stdio_batch_sync_updates_and_deduplicates(self):
        plan=profile()
        first=mcp_sync.sync_once(m.connect,fixture_client,plan)
        self.assertEqual(first,{'added':1,'changed':0,'unchanged':0})
        self.assertEqual(evidence.checkpoint(m.connect,plan['provider']),'cursor-2')
        self.assertEqual(mcp_sync.sync_once(m.connect,fixture_client,plan)['unchanged'],1)
        self.assertEqual(len(evidence.records(m.connect,plan['provider'])),1)
        self.assertEqual(m.tasks(),[])

    def test_saved_cursor_is_forwarded_and_missing_cursor_mapping_preserves_it(self):
        plan=profile()
        evidence.ingest_batch(m.connect,plan['provider'],[],'old-cursor')
        factory,client=self.factory({'structuredContent':payload()})
        self.assertEqual(mcp_sync.sync_once(m.connect,factory,plan)['added'],1)
        self.assertEqual(client.call_read_tool.call_args.args[1],{'cursor':'old-cursor'})
        del plan['cursor_argument'];del plan['next_cursor_path']
        mcp_sync.sync_once(m.connect,factory,plan)
        self.assertEqual(evidence.checkpoint(m.connect,plan['provider']),'cursor-1')

    def test_invalid_results_and_transport_errors_preserve_checkpoint(self):
        plan=profile();evidence.ingest_batch(m.connect,plan['provider'],[],'old')
        factory,client=self.factory({'structuredContent':{'items':[{}]}})
        with self.assertRaises(ValueError):mcp_sync.sync_once(m.connect,factory,plan)
        self.assertEqual(evidence.checkpoint(m.connect,plan['provider']),'old')
        self.assertEqual(evidence.records(m.connect,plan['provider']),[])
        client.call_read_tool.side_effect=OSError('offline')
        with self.assertRaises(OSError):mcp_sync.sync_once(m.connect,factory,plan)
        with m.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM mcp_sync_leases').fetchone()[0],0)

    def test_lease_prevents_overlap_and_recovers_after_expiry(self):
        with mcp_sync.sync_lease(m.connect,'outlook'):
            with self.assertRaises(ValueError):
                with mcp_sync.sync_lease(m.connect,'outlook'):pass
        with m.connect() as db:db.execute('INSERT INTO mcp_sync_leases VALUES (?,?,?)',('outlook','crashed',0))
        with mcp_sync.sync_lease(m.connect,'outlook'):pass
        with m.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM mcp_sync_leases').fetchone()[0],0)

    def test_invalid_profile_does_not_launch_server(self):
        factory=Mock()
        with self.assertRaises(ValueError):mcp_sync.sync_once(m.connect,factory,{})
        factory.assert_not_called()
