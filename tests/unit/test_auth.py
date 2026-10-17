import hashlib
from http.cookies import CookieError
import unittest
from unittest.mock import patch
from app import auth

class PasswordUnitTest(unittest.TestCase):
    def test_scrypt_parameters_and_real_verification(self):
        salt=b'0123456789abcdef'
        with patch.object(auth.hashlib,'scrypt',return_value=b'hashed') as derive:
            self.assertEqual(auth.password_hash('test passphrase',salt),b'hashed'.hex())
            derive.assert_called_once_with(b'test passphrase',salt=salt,n=131072,r=8,p=1,maxmem=256*1024*1024,dklen=32)
        first=auth.password_hash('A real test passphrase',salt)
        self.assertEqual(first,auth.password_hash('A real test passphrase',salt))
        self.assertNotEqual(first,auth.password_hash('Different test passphrase',salt))

class HostingUnitTest(unittest.TestCase):
    def test_origin_normalization(self):
        self.assertEqual(auth.public_origin('https://ATHENA.EXAMPLE/'),'https://athena.example')
        self.assertEqual(auth.public_origin('http://localhost:49173'),'http://localhost:49173')
        self.assertEqual(auth.public_origin('http://[::1]:49173'),'http://[::1]:49173')
        self.assertEqual(auth.public_origin('https://ATHENA.EXAMPLE:443/'),'https://athena.example')
        self.assertEqual(auth.public_origin('http://localhost:80'),'http://localhost')
        self.assertEqual(auth.public_origin('https://athena.example:49443'),'https://athena.example:49443')

    def test_origin_rejects_unsafe_or_invalid_configuration(self):
        for value in ('http://example.com','ftp://example.com','https:///','https://u:p@example.com','https://example.com/path','https://example.com?q=1','https://example.com/#x','https://example.com:0','https://example.com:99999','https://example.com:no','https://ä.example','https://exa mple.com'):
            with self.subTest(value=value),self.assertRaises(ValueError):auth.public_origin(value)

    def test_cookie_parsing_and_security_flags(self):
        self.assertEqual(auth.cookie_value('athena_session=abc; other=value','athena_session'),'abc')
        self.assertEqual(auth.cookie_value(None,'missing'),'')
        with patch.object(auth,'SimpleCookie') as cookie:
            cookie.return_value.load.side_effect=CookieError('invalid')
            self.assertEqual(auth.cookie_value('bad','athena_session'),'')
        gate=auth.AccessGate(None,'https://athena.example',agent_name='<Athena>')
        self.assertIn('Secure',gate.cookie(auth.COOKIE,'token'))
        self.assertIn('HttpOnly; SameSite=Strict',gate.cookie(auth.COOKIE))
        self.assertIn('Max-Age=0',gate.cookie(auth.COOKIE,clear=True))
        self.assertNotIn('<Athena>',gate.login_page('token','<script>bad</script>'))
        self.assertNotIn('<script>',gate.login_page('token','<script>bad</script>'))
