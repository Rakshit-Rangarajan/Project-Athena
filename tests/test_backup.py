import copy
import json
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from test_tracker import m

class BackupTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        m.DATA=Path(self.temp.name);m.initialize()
        self.task=m.add_task({'title':'Source','owner':'Alex','notes':'Evidence','due':'2026-10-16'})
        m.set_status(self.task,'waiting')
        self.payload=m.backup_snapshot()

    def tearDown(self): self.temp.cleanup()

    def restore(self,payload):
        raw=m.backup_text(payload)
        return m.restore_backup(raw,m.restore_signature(raw))

    def test_roundtrip_preserves_existing_and_remaps_history(self):
        self.assertEqual(self.restore(self.payload),1)
        rows=m.tasks()
        self.assertEqual(len(rows),2)
        original=next(r for r in rows if r['id']==self.task)
        restored=next(r for r in rows if r['id']!=self.task)
        for key in ('title','owner','kind','due','status','notes','created'):
            self.assertEqual(original[key],restored[key])
        with m.connect() as db:
            history=[r['event'] for r in db.execute('SELECT event FROM events WHERE task_id=?',(restored['id'],))]
        self.assertEqual(history,['Created manually','Status changed manually to waiting','Restored from task backup'])

    def test_duplicate_survives_restart(self):
        self.restore(self.payload);m.initialize()
        with self.assertRaises(ValueError): self.restore(self.payload)
        self.assertEqual(len(m.tasks()),2)

    def test_signature_required_and_tampering_rejected(self):
        raw=m.backup_text(self.payload)
        signature=m.restore_signature(raw)
        with self.assertRaises(ValueError): m.restore_backup(raw,'')
        with self.assertRaises(ValueError): m.restore_backup(raw+' ',signature)
        self.assertEqual(len(m.tasks()),1)

    def test_malformed_formats_rejected(self):
        for raw in ('not-json','[]','null','{"version":1}', '['*1100+'0'+']'*1100):
            with self.assertRaises(ValueError): m.validate_backup(raw)
        for change in ({'version':2},{'version':True},{'tasks':{}},{'events':{}},{'format':'other'}):
            payload=dict(self.payload,**change)
            with self.assertRaises(ValueError): m.validate_backup(json.dumps(payload))

    def test_invalid_records_rejected_before_writes(self):
        changes=[{'title':''},{'title':'x'*241},{'kind':'other'},{'status':'done'},{'notes':10},{'owner':'x'*201},{'due':'bad'},{'created':'2026-10-14T12:00:00'},{'id':True}]
        for change in changes:
            payload=copy.deepcopy(self.payload);payload['tasks'][0].update(change)
            with self.assertRaises(ValueError): self.restore(payload)
        self.assertEqual(len(m.tasks()),1)

    def test_orphan_history_and_duplicate_source_ids_rejected(self):
        payload=copy.deepcopy(self.payload);payload['events'][0]['task_id']=999
        with self.assertRaises(ValueError): self.restore(payload)
        payload=copy.deepcopy(self.payload);payload['tasks'].append(dict(payload['tasks'][0]))
        with self.assertRaises(ValueError): self.restore(payload)

    def test_transaction_rolls_back_all_rows_on_storage_failure(self):
        payload=copy.deepcopy(self.payload)
        bad=dict(payload['tasks'][0],id=999,title='Reject')
        payload['tasks'].append(bad)
        with m.connect() as db:
            db.execute("CREATE TRIGGER fail_restore BEFORE INSERT ON tasks WHEN NEW.title='Reject' BEGIN SELECT RAISE(ABORT,'test failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.restore(payload)
        self.assertEqual(len(m.tasks()),1)
        with m.connect() as db: self.assertEqual(db.execute('SELECT count(*) FROM restored_backups').fetchone()[0],0)

    def test_concurrent_duplicate_only_imports_once(self):
        barrier=threading.Barrier(2);results=[]
        def attempt():
            barrier.wait()
            try: self.restore(self.payload);results.append('restored')
            except ValueError: results.append('duplicate')
        threads=[threading.Thread(target=attempt) for _ in range(2)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertCountEqual(results,['restored','duplicate'])
        self.assertEqual(len(m.tasks()),2)

    def test_read_only_export_and_preview_escaping(self):
        payload=copy.deepcopy(self.payload);payload['tasks'][0]['title']='<script>bad</script>'
        preview=m.backup_panel(m.validate_backup(m.backup_text(payload)))
        self.assertNotIn('<script>',preview)
        self.assertIn('&lt;script&gt;',preview)
        self.assertEqual(len(m.tasks()),1)
        self.assertEqual(set(self.payload),{'format','version','tasks','events'})

    def test_import_limits(self):
        with self.assertRaises(ValueError): m.validate_backup(' '* (m.MAX_BACKUP_BYTES+1))
        payload=dict(self.payload,tasks=[self.payload['tasks'][0]]*1001)
        with self.assertRaises(ValueError): m.validate_backup(m.backup_text(payload))

    def test_offset_and_due_normalization(self):
        payload=copy.deepcopy(self.payload)
        payload['tasks'][0]['created']='2026-10-14T18:00:00+05:30'
        payload['tasks'][0]['due']='20261016'
        normalized=m.validate_backup(m.backup_text(payload))
        self.assertEqual(normalized['tasks'][0]['created'],'2026-10-14T12:30:00+00:00')
        self.assertEqual(normalized['tasks'][0]['due'],'2026-10-16')

    def test_empty_backup_allowed_without_removing_work(self):
        self.assertEqual(self.restore({'format':'local-commitments','version':1,'tasks':[],'events':[]}),0)
        self.assertEqual(len(m.tasks()),1)
