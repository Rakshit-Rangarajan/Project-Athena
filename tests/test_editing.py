import tempfile
import threading
import unittest
from pathlib import Path
from test_tracker import m

class EditingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        m.DATA = Path(self.temp.name)
        m.initialize()
        self.task = m.add_task({'title':'Original','kind':'my promise','owner':'Me','notes':'Source'})

    def tearDown(self):
        self.temp.cleanup()

    def fields(self, **changes):
        values = {k:m.get_task(self.task)[k] for k in ('title','kind','owner','due','notes')}
        values.update(changes)
        return values

    def test_edit_and_preserve_identity_and_status(self):
        original = m.get_task(self.task)
        m.edit_task(self.task, self.fields(title='Updated', owner='Alex', due='20261016', notes='New evidence'), 0)
        row = m.get_task(self.task)
        self.assertEqual((row['title'],row['owner'],row['due'],row['version']), ('Updated','Alex','2026-10-16',1))
        self.assertEqual((row['id'],row['created'],row['status']), (original['id'],original['created'],original['status']))
        self.assertIn('title, owner, due, notes', m.task_timeline(self.task)[-1]['event'])

    def test_restart_migration_keeps_records(self):
        with m.connect() as db:
            db.execute('ALTER TABLE tasks DROP COLUMN version')
        m.initialize(); m.initialize()
        self.assertEqual(m.get_task(self.task)['title'], 'Original')
        self.assertEqual(m.get_task(self.task)['version'], 0)

    def test_stale_edit_rejected_after_status_change(self):
        fields = self.fields(title='Stale')
        m.set_status(self.task,'completed')
        with self.assertRaises(m.EditConflict): m.edit_task(self.task,fields,0)
        self.assertEqual(m.get_task(self.task)['title'],'Original')
        self.assertEqual(m.get_task(self.task)['status'],'completed')

    def test_invalid_edit_is_atomic(self):
        for changes in ({'title':''},{'title':'x'*241},{'kind':'invalid'},{'due':'not-date'},{'owner':'x'*201},{'notes':'x'*10001}):
            with self.assertRaises(ValueError): m.edit_task(self.task,self.fields(**changes),0)
        self.assertEqual(m.get_task(self.task)['version'],0)
        self.assertEqual(len(m.task_timeline(self.task)),1)

    def test_missing_and_noop(self):
        with self.assertRaises(ValueError): m.get_task(999)
        with self.assertRaises(ValueError): m.edit_task(999,self.fields(),0)
        m.edit_task(self.task,self.fields(),0)
        self.assertEqual(m.get_task(self.task)['version'],0)
        self.assertEqual(len(m.task_timeline(self.task)),1)

    def test_concurrent_edit_one_wins(self):
        barrier = threading.Barrier(2)
        outcomes = []
        fields = self.fields()
        def update(title):
            barrier.wait()
            try:
                m.edit_task(self.task,dict(fields,title=title),0)
                outcomes.append('saved')
            except m.EditConflict:
                outcomes.append('conflict')
        threads=[threading.Thread(target=update,args=(title,)) for title in ('One','Two')]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertCountEqual(outcomes,['saved','conflict'])

    def test_detail_and_timeline_escape_content(self):
        m.edit_task(self.task,self.fields(title='<script>bad</script>',notes='</textarea><script>x</script>'),0)
        page=m.render('all',task_id=self.task)
        self.assertIn('&lt;script&gt;',page)
        self.assertNotIn('<script>',page)
        self.assertIn('Created manually',page)
        self.assertIn('Edited manually',page)

    def test_reminder_history_and_deadline_guard(self):
        with m.connect() as db:
            db.executescript('CREATE TABLE reminder_plans(task_id INTEGER,deadline TEXT); CREATE TABLE reminder_log(id INTEGER PRIMARY KEY,task_id INTEGER,event TEXT,happened TEXT);')
            db.execute('INSERT INTO reminder_plans VALUES (?,?)',(self.task,'2026-10-16T12:00:00+00:00'))
            db.execute('INSERT INTO reminder_log(task_id,event,happened) VALUES (?,?,?)',(self.task,'Snoozed','2026-10-14T12:00:00+00:00'))
        with self.assertRaises(ValueError): m.edit_task(self.task,self.fields(due='2026-10-17'),0)
        m.edit_task(self.task,self.fields(title='Allowed'),0)
        self.assertIn('Snoozed',[e['event'] for e in m.task_timeline(self.task)])

    def test_timeline_is_isolated(self):
        other=m.add_task({'title':'Other'})
        m.set_status(other,'blocked')
        self.assertEqual(len(m.task_timeline(self.task)),1)
