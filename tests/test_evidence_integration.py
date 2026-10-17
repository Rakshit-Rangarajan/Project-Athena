"""Real temporary SQLite integration tests; no external service access."""
from pathlib import Path
import sqlite3
import tempfile
import unittest
from test_tracker import m
from test_evidence_unit import e,record

class EvidenceIntegrationTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        m.DATA=Path(self.temp.name);m.initialize();e.initialize(m.connect)

    def test_checkpoint_and_deduplication_survive_restart(self):
        self.assertIsNone(e.checkpoint(m.connect,'Outlook'))
        self.assertEqual(e.ingest_batch(m.connect,'Outlook',[record()],'page-1'),{'added':1,'changed':0,'unchanged':0})
        e.initialize(m.connect)
        self.assertEqual(e.checkpoint(m.connect,'Outlook'),'page-1')
        self.assertEqual(e.ingest_batch(m.connect,'Outlook',[record()],'page-2'),{'added':0,'changed':0,'unchanged':1})
        self.assertEqual(len(e.records(m.connect,'Outlook')),1)
        self.assertEqual(m.tasks(),[])

    def test_updates_existing_record_and_isolates_providers(self):
        e.ingest_batch(m.connect,'Outlook',[record()],'one')
        self.assertEqual(e.ingest_batch(m.connect,'Outlook',[record(text='Revised deadline')],'two')['changed'],1)
        e.ingest_batch(m.connect,'Jira',[record(text='Different source')],'jira-one')
        self.assertEqual(e.records(m.connect,'Outlook')[0]['text'],'Revised deadline')
        self.assertEqual(e.records(m.connect,'Jira')[0]['text'],'Different source')
        self.assertEqual(e.checkpoint(m.connect,'Outlook'),'two')
        self.assertEqual(e.checkpoint(m.connect,'Jira'),'jira-one')

    def test_empty_page_and_validation_never_infer_tasks(self):
        self.assertEqual(e.ingest_batch(m.connect,'Outlook',[],'empty'),{'added':0,'changed':0,'unchanged':0})
        self.assertEqual(e.records(m.connect,'Outlook'),[])
        for invalid in (None,tuple(),[record()]*1001,[record(),record()]):
            with self.assertRaises(ValueError):e.ingest_batch(m.connect,'Outlook',invalid,'bad')
        with self.assertRaises(ValueError):e.ingest_batch(m.connect,'Outlook',[record()],None)
        with self.assertRaises(ValueError):e.ingest_batch(m.connect,'Outlook',[record(),record(external_id='invalid',occurred_at='bad')],'bad')
        self.assertEqual(e.checkpoint(m.connect,'Outlook'),'empty')
        self.assertEqual(e.records(m.connect,'Outlook'),[])

    def test_storage_failure_rolls_back_records_checkpoint_and_log(self):
        e.ingest_batch(m.connect,'Outlook',[record()],'first')
        with m.connect() as db:
            db.execute("CREATE TRIGGER reject_checkpoint BEFORE UPDATE ON evidence_checkpoints BEGIN SELECT RAISE(ABORT,'simulated storage failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            e.ingest_batch(m.connect,'Outlook',[record(text='Must roll back'),record(external_id='message-2')],'second')
        self.assertEqual(e.checkpoint(m.connect,'Outlook'),'first')
        self.assertEqual(e.records(m.connect,'Outlook')[0]['text'],record()['text'])
        self.assertEqual(len(e.records(m.connect,'Outlook')),1)
        with m.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM evidence_sync_log').fetchone()[0],1)

