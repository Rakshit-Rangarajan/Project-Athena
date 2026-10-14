import importlib.util
import tempfile
import unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('tracker',Path(__file__).parents[1]/'app/main.py')
m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); m.DATA=Path(self.temp.name); m.initialize()
    def tearDown(self): self.temp.cleanup()
    def test_persistence_and_explicit_completion(self):
        task=m.add_task({'title':'Deliver report','kind':'promise to me','status':'waiting','due':m.today()})
        m.initialize()
        self.assertEqual(len(m.tasks('today')),1)
        self.assertEqual(len(m.tasks('waiting')),1)
        m.set_status(task,'completed')
        self.assertEqual(m.tasks('today'),[])
        self.assertEqual(m.tasks('all')[0]['status'],'completed')
    def test_commands_and_injection(self):
        m.add_task({'title':'<script>alert(1)</script>','due':m.today()})
        self.assertEqual(len(m.command("What's pending today?")[1]),1)
        self.assertNotIn('<script>alert(1)</script>',m.render('all'))
        self.assertIn('&lt;script&gt;',m.render('all'))
        self.assertEqual(m.command('has Alex replied?')[1],[])
    def test_invalid_input(self):
        with self.assertRaises(ValueError): m.add_task({'title':'','due':''})
        with self.assertRaises(ValueError): m.add_task({'title':'x','status':'done'})
        with self.assertRaises(ValueError): m.set_status(999,'completed')
    def test_connection_closed(self):
        with m.connect() as db:
            db.execute('SELECT 1')
        import sqlite3
        with self.assertRaises(sqlite3.ProgrammingError):
            db.execute('SELECT 1')
    def test_failed_transaction_rolls_back(self):
        with self.assertRaises(RuntimeError):
            with m.connect() as db:
                db.execute("INSERT INTO phrases VALUES ('rollback','all')")
                raise RuntimeError('abort')
        with m.connect() as db:
            self.assertIsNone(db.execute("SELECT intent FROM phrases WHERE phrase='rollback'").fetchone())
    def test_identity_does_not_change_records(self):
        task=m.add_task({'title':'Keep this'})
        previous=m.identity
        try:
            m.identity=lambda:{'agent_name':'Test Name'}
            self.assertIn('Project Test Name',m.render('all'))
            self.assertEqual(m.tasks()[0]['id'],task)
        finally: m.identity=previous
if __name__=='__main__': unittest.main()
