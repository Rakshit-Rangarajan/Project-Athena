import contextvars
import hashlib
import http.client
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode
from unittest.mock import patch
from app import auth
from test_tracker import m

class AuthHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();m.DATA=Path(self.temp.name);m.initialize()
        self.derive=patch.object(auth,'password_hash',side_effect=lambda password,salt:hashlib.sha256(salt+password.encode()).hexdigest());self.derive.start()
        self.store=auth.AuthStore(m.connect);self.store.set_owner('owner','A long test passphrase')
        m.add_task({'title':'PRIVATE COMMITMENT'})
        self.server=m.ThreadingHTTPServer(('127.0.0.1',0),m.Handler)
        self.origin=f'http://127.0.0.1:{self.server.server_port}'
        self.server.access=auth.AccessGate(self.store,self.origin,'c'*43,'Athena')
        self.server.allowed_hosts={self.origin.removeprefix('http://')}
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.cookie=''

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join();self.derive.stop();self.temp.cleanup()

    def request(self,path='/',fields=None,headers=None,raw=None):
        body=raw if raw is not None else urlencode(fields).encode() if fields is not None else None
        outgoing={'Cookie':self.cookie}
        outgoing.update(headers or {})
        connection=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        connection.request('GET' if body is None else 'POST',path,body,outgoing)
        response=connection.getresponse();data=response.read().decode();all_headers=response.getheaders()
        cookies=[v.split(';')[0] for k,v in all_headers if k.lower()=='set-cookie']
        if cookies:self.cookie='; '.join(c for c in cookies if not c.endswith('='))
        result=response.status,data,dict(all_headers);connection.close();return result

    def login(self):
        status,page,_=self.request('/login');self.assertEqual(status,200)
        csrf=re.search('name="csrf" value="([^"]+)"',page).group(1)
        status,_,_=self.request('/login',{'csrf':csrf,'username':'owner','password':'A long test passphrase'})
        self.assertEqual(status,303)
        return self.store.session(auth.cookie_value(self.cookie,auth.COOKIE))

    def test_private_routes_require_login_and_health_stays_public(self):
        self.assertEqual(self.request('/health')[0],200)
        for path in ('/','/task?id=1','/alerts','/companion-token','/unknown'):
            status,body,_=self.request(path)
            self.assertIn(status,(303,401));self.assertNotIn('PRIVATE COMMITMENT',body)
        status,body,_=self.request('/tasks',{'csrf':m.TOKEN,'title':'forged'})
        self.assertEqual(status,401);self.assertNotIn('PRIVATE COMMITMENT',body)
        self.assertEqual(len(m.tasks()),1)

    def test_login_session_csrf_and_logout(self):
        csrf=self.login()
        self.assertIn('PRIVATE COMMITMENT',self.request('/?view=all')[1])
        self.assertNotEqual(csrf,m.TOKEN)
        self.assertEqual(self.request('/tasks',{'csrf':m.TOKEN,'title':'wrong token'})[0],403)
        self.assertEqual(self.request('/tasks',{'csrf':csrf,'title':'New'})[0],303)
        self.assertEqual(self.request('/logout',{'csrf':'wrong'})[0],403)
        self.assertEqual(self.request('/logout',{'csrf':csrf},headers={'Origin':'https://attacker.example'})[0],403)
        self.assertEqual(self.request('/logout',{'csrf':csrf})[0],303)
        self.assertEqual(self.request('/')[0],303)

    def test_login_errors_never_render_private_records(self):
        status,page,_=self.request('/login')
        csrf=re.search('name="csrf" value="([^"]+)"',page).group(1)
        status,body,_=self.request('/login',{'csrf':csrf,'username':'owner','password':'wrong'})
        self.assertEqual(status,401);self.assertNotIn('PRIVATE COMMITMENT',body)
        status,body,_=self.request('/login',{'username':'owner','password':'A long test passphrase'})
        self.assertEqual(status,403);self.assertNotIn('PRIVATE COMMITMENT',body)
        self.assertEqual(self.request('/login',raw=b'\xff')[0],400)
        self.assertEqual(self.request('/login',raw=b'x'*8193)[0],400)
        self.assertEqual(self.request('/login',raw=b'')[0],400)

    def test_companion_token_is_scoped_to_alerts(self):
        headers={'Authorization':'Bearer '+'c'*43}
        self.assertEqual(self.request('/alerts',headers=headers)[0],200)
        token=json.loads(self.request('/companion-token',headers=headers)[1])['csrf']
        self.assertEqual(token,m.TOKEN)
        self.assertEqual(self.request('/tasks',{'csrf':token,'title':'forged'},headers=headers)[0],401)
        task=m.tasks()[0]['id'];deadline='2020-01-01T00:00:00+00:00';m.plan_reminder(task,deadline)
        self.assertEqual(self.request('/alert-action',{'csrf':token,'id':task,'deadline':deadline,'action':'dismiss'},headers=headers)[0],303)
        self.assertEqual(self.request('/alerts',headers={'Authorization':'Bearer wrong'})[0],401)

    def test_expired_session_and_public_host_rejection(self):
        self.login()
        with m.connect() as db:db.execute('UPDATE owner_sessions SET expires=0')
        self.assertEqual(self.request('/')[0],303)
        self.assertEqual(self.request('/health',headers={'Host':'attacker.example'})[0],403)

    def test_invalid_logout_body(self):
        self.login()
        self.assertEqual(self.request('/logout',raw=b'\xff')[0],403)

    def test_default_port_origin_and_unavailable_auth_storage(self):
        import sqlite3
        csrf=self.login()
        self.server.access.origin=auth.public_origin('https://athena.example:443')
        self.assertEqual(self.request('/tasks',{'csrf':csrf,'title':'Valid origin'},headers={'Origin':'https://athena.example'})[0],303)
        with patch.object(self.store,'session',side_effect=sqlite3.OperationalError('locked')):
            status,body,_=self.request('/')
            self.assertEqual(status,503)
            self.assertNotIn('PRIVATE COMMITMENT',body)

    def test_backup_preview_uses_owner_session_csrf(self):
        csrf=self.login()
        status,page,_=self.request('/?view=backup')
        self.assertEqual(status,200)
        token=re.search('name="csrf" value="([^"]+)"',page).group(1)
        self.assertEqual(token,csrf)
        raw=self.request('/backup.json')[1]
        self.assertEqual(self.request('/restore-preview',{'csrf':token,'backup':raw})[0],200)
