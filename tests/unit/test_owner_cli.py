import contextlib
import io
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import auth, manage_owner

class OwnerCLITest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.data=patch.object(manage_owner.tracker,'DATA',Path(self.temp.name));self.data.start();self.addCleanup(self.data.stop)
        derive=patch.object(auth,'password_hash',return_value='derived-hash');derive.start();self.addCleanup(derive.stop)

    def test_provision_confirmation_and_pairing_file(self):
        with self.assertRaises(ValueError):manage_owner.provision('owner','long passphrase','different')
        manage_owner.provision('owner','A long test passphrase','A long test passphrase')
        self.assertTrue(auth.AuthStore(manage_owner.tracker.connect).configured())
        path=manage_owner.pair_companion();first=path.read_text()
        self.assertGreaterEqual(len(first),32)
        manage_owner.pair_companion();self.assertNotEqual(first,path.read_text())

    def invoke(self,args,passwords=()):
        with patch.object(sys,'argv',['manage_owner']+args),patch.object(manage_owner.getpass,'getpass',side_effect=passwords),contextlib.redirect_stdout(io.StringIO()) as output,contextlib.redirect_stderr(io.StringIO()):
            manage_owner.main()
            return output.getvalue()

    def test_cli_success_and_validation(self):
        self.assertIn('Owner configured',self.invoke(['--username','owner'],['A long test passphrase']*2))
        self.assertIn('Owner configured',self.invoke(['--username','owner','--reset'],['Another long passphrase']*2))
        with self.assertRaises(SystemExit):self.invoke([])
        with self.assertRaises(SystemExit):self.invoke(['--username','owner'],['different','confirmation'])
        output=self.invoke(['--pair-companion'])
        self.assertIn('Companion token written',output)
        self.assertNotIn((Path(self.temp.name)/'companion.token').read_text(),output)

    def test_entry_point_runs_without_password_arguments(self):
        with patch.object(sys,'argv',['manage_owner','--pair-companion']),contextlib.redirect_stdout(io.StringIO()):
            runpy.run_path(str(Path(manage_owner.__file__)),run_name='__main__')

    def test_host_pairing_status_and_consistent_full_snapshot(self):
        import json
        import sqlite3
        self.assertFalse(json.loads(self.invoke(['--status']))['configured'])
        self.invoke(['--username','owner'],['A long test passphrase']*2)
        self.assertTrue(json.loads(self.invoke(['--status']))['configured'])
        output=self.invoke(['--pair-host']);self.assertIn('Host token written',output)
        self.assertNotIn((Path(self.temp.name)/'host.token').read_text(),output)
        manage_owner.tracker.add_task({'title':'Preserved in full backup'})
        self.assertIn('Consistent snapshot',self.invoke(['--snapshot','copy.sqlite3']))
        with sqlite3.connect(Path(self.temp.name)/'copy.sqlite3') as db:
            self.assertEqual(db.execute('SELECT title FROM tasks').fetchone()[0],'Preserved in full backup')
            self.assertEqual(db.execute('SELECT username FROM owner_account').fetchone()[0],'owner')
        for bad in ('copy.sqlite3','../escape.sqlite3','bad.txt'):
            with self.assertRaises(SystemExit):self.invoke(['--snapshot',bad])
