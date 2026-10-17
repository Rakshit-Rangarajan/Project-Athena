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
