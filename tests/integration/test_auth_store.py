import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from app import auth
from test_tracker import m

class AuthStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        m.DATA=Path(self.temp.name);m.initialize()
        # Test persistence/session policy separately from the real scrypt primitive.
        derive=patch.object(auth,'password_hash',side_effect=lambda password,salt:hashlib.sha256(salt+password.encode()).hexdigest())
        derive.start();self.addCleanup(derive.stop)
        self.now=1000
        self.store=auth.AuthStore(m.connect,clock=lambda:self.now)

    def owner(self): self.store.set_owner('rakshit','A long test passphrase')

    def test_owner_validation_and_no_plaintext(self):
        self.assertFalse(self.store.configured())
        for username,password in [('', 'A long test passphrase'),('invalid name','A long test passphrase'),('x'*81,'A long test passphrase'),('rakshit','short'),('rakshit','é'*600)]:
            with self.assertRaises(ValueError):self.store.set_owner(username,password)
        self.owner();self.assertTrue(self.store.configured())
        with self.assertRaises(ValueError):self.owner()
        with m.connect() as db:
            row=db.execute('SELECT * FROM owner_account').fetchone()
            self.assertNotEqual(row['password_hash'],'A long test passphrase')
            self.assertEqual(len(row['salt']),16)

    def test_login_rotation_expiry_logout_and_reset(self):
        self.owner()
        token=self.store.login('rakshit','A long test passphrase')
        csrf=self.store.session(token);self.assertTrue(csrf)
        self.assertEqual(auth.AuthStore(m.connect,clock=lambda:self.now).session(token),csrf)
        with m.connect() as db:
            self.assertNotEqual(db.execute('SELECT digest FROM owner_sessions').fetchone()[0],token)
        newer=self.store.login('rakshit','A long test passphrase')
        self.assertIsNone(self.store.session(token))
        self.store.logout(newer);self.assertIsNone(self.store.session(newer))
        token=self.store.login('rakshit','A long test passphrase')
        self.now+=auth.SESSION_SECONDS
        self.assertIsNone(self.store.session(token))
        token=self.store.login('rakshit','A long test passphrase')
        self.store.set_owner('owner','New long test passphrase',reset=True)
        self.assertIsNone(self.store.session(token))
        self.assertIsNone(self.store.session(''))
        self.assertIsNone(self.store.session('x'*257))
        self.assertIsNone(self.store.session('unknown'))

    def test_failed_attempts_are_durable_and_reset_after_window(self):
        with self.assertRaises(auth.AuthError) as no_owner:self.store.login('rakshit','anything')
        self.assertEqual(no_owner.exception.status,503)
        self.owner()
        for username,password in [('wrong','A long test passphrase'),('rakshit','wrong'),('rakshit','é'*600),('rakshit','wrong'),('rakshit','wrong')]:
            with self.assertRaises(auth.AuthError):self.store.login(username,password)
        with self.assertRaises(auth.AuthError) as blocked:self.store.login('rakshit','A long test passphrase')
        self.assertEqual(blocked.exception.status,429)
        self.now+=300
        self.assertTrue(self.store.login('rakshit','A long test passphrase'))
        with m.connect() as db:self.assertIsNone(db.execute('SELECT * FROM login_limit').fetchone())

    def test_startup_requires_owner_and_valid_pairing(self):
        with self.assertRaisesRegex(SystemExit,'Create an owner'):m.create_access(49173)
        self.owner()
        with patch.dict(m.os.environ,{'ASSISTANT_PUBLIC_ORIGIN':'https://athena.example'}):
            gate=m.create_access(49173)
            self.assertTrue(gate.secure)
            self.assertEqual(gate.companion_token,'')
            path=m.DATA/'companion.token';path.write_text('x'*43)
            self.assertEqual(m.create_access(49173).companion_token,'x'*43)
            path.write_text('short')
            with self.assertRaises(ValueError):m.create_access(49173)
