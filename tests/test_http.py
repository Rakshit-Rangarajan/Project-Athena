import http.client
import threading
import urllib.parse
import unittest
import tempfile
from pathlib import Path
import test_tracker as tracker
m = tracker.m

class HTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        m.DATA = Path(self.temp.name)
        m.initialize()
        self.server=m.ThreadingHTTPServer(('127.0.0.1',0),m.Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
        self.temp.cleanup()
    def request(self,path='/',fields=None,host=None,raw=None,content_type=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        headers={}
        if host: headers['Host']=host
        if content_type: headers['Content-Type']=content_type
        body=raw if raw is not None else (urllib.parse.urlencode(fields).encode() if fields is not None else None)
        conn.request('POST' if body is not None else 'GET',path,body,headers)
        r=conn.getresponse();result=(r.status,r.read().decode(),dict(r.getheaders()));conn.close();return result
    def test_dashboard_and_health(self):
        self.assertEqual(self.request('/health')[0],200)
        status,body,headers=self.request()
        self.assertEqual(status,200);self.assertIn('Quick capture',body)
        self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
    def test_csrf_and_host_rejection(self):
        self.assertEqual(self.request('/tasks',{'title':'forged'})[0],403)
        self.assertEqual(self.request(host='attacker.example')[0],403)
        self.assertEqual(m.tasks(),[])
    def test_task_status_and_unknown_task(self):
        self.assertEqual(self.request('/tasks',{'csrf':m.TOKEN,'title':'Delivery','due':m.today()})[0],303)
        task=m.tasks()[0]['id']
        self.assertEqual(self.request('/status',{'csrf':m.TOKEN,'id':task,'status':'completed'})[0],303)
        self.assertEqual(m.tasks('today'),[])
        self.assertEqual(self.request('/status',{'csrf':m.TOKEN,'id':999,'status':'completed'})[0],400)
    def test_settings_and_invalid_timezone(self):
        self.assertEqual(self.request('/settings',{'csrf':m.TOKEN,'timezone':'Etc/UTC','preferred_user_name':'R'})[0],303)
        self.assertEqual(self.request('/settings',{'csrf':m.TOKEN,'timezone':'Wrong/Zone','preferred_user_name':'Bad'})[0],400)
        self.assertEqual(m.preferences()['preferred_user_name'],'R')
    def test_alias_and_unapproved_action(self):
        self.assertEqual(self.request('/phrase',{'csrf':m.TOKEN,'phrase':'My list?','intent':'all'})[0],303)
        m.add_task({'title':'Visible'})
        self.assertEqual(len(m.command('My list?')[1]),1)
        self.assertEqual(self.request('/phrase',{'csrf':m.TOKEN,'phrase':'send mail','intent':'send'})[0],400)
    def test_bad_encoding_and_request_size(self):
        self.assertEqual(self.request('/tasks',raw=b'\xff')[0],400)
        self.assertEqual(self.request('/tasks',raw=b'x'*20000)[0],413)
        self.assertEqual(self.request('/tasks',{'csrf':'nonasciié','title':'x'})[0],403)
    def test_date_normalization_and_undated(self):
        m.add_task({'title':'compact','due':'20261014'})
        m.add_task({'title':'undated'})
        self.assertEqual([r['due'] for r in m.tasks() if r['title']=='compact'],['2026-10-14'])
        self.assertFalse(any(r['title']=='undated' for r in m.tasks('today')))


    def test_backup_upload_preview_confirm_and_duplicate(self):
        import json
        import html
        import re
        task=m.add_task({'title':'Restore me'})
        status,body,headers=self.request('/backup.json')
        self.assertEqual(status,200)
        self.assertIn('attachment',headers['Content-Disposition'])
        boundary='local-upload-boundary'
        upload=(f'--{boundary}\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n{m.TOKEN}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="backup"; filename="../../backup.json"\r\nContent-Type: application/json\r\n\r\n{body}\r\n--{boundary}--\r\n').encode()
        status,preview,_=self.request('/restore-preview',raw=upload,content_type=f'multipart/form-data; boundary={boundary}')
        self.assertEqual(status,200)
        self.assertIn('Confirm: add these tasks',preview)
        self.assertEqual(len(m.tasks()),1)
        raw=html.unescape(re.search('name="backup" value="([^"]*)"',preview).group(1))
        signature=re.search('name="signature" value="([^"]*)"',preview).group(1)
        fields={'csrf':m.TOKEN,'backup':raw,'signature':signature}
        self.assertEqual(self.request('/restore',fields)[0],200)
        self.assertEqual(len(m.tasks()),2)
        self.assertEqual(self.request('/restore',fields)[0],400)
        self.assertEqual(self.request('/restore',dict(fields,csrf='bad'))[0],403)
        self.assertEqual(len(m.tasks()),2)

    def test_invalid_backup_requests(self):
        self.assertEqual(self.request('/restore-preview',{'csrf':m.TOKEN,'backup':'not-json'})[0],400)
        self.assertEqual(self.request('/restore-preview',raw=b'broken',content_type='multipart/form-data')[0],400)
        raw=m.backup_text(m.backup_snapshot())
        self.assertEqual(self.request('/restore',{'csrf':m.TOKEN,'backup':raw,'signature':'é'})[0],400)
        self.assertEqual(self.request('/restore',{'csrf':m.TOKEN,'backup':raw})[0],400)

    def test_restore_database_failure_returns_error_without_import(self):
        m.add_task({'title':'Keep'})
        raw=m.backup_text(m.backup_snapshot())
        with m.connect() as db:
            db.execute("CREATE TRIGGER fail_restore BEFORE INSERT ON tasks BEGIN SELECT RAISE(ABORT,'test failure'); END")
        self.assertEqual(self.request('/restore',{'csrf':m.TOKEN,'backup':raw,'signature':m.restore_signature(raw)})[0],503)
        self.assertEqual(len(m.tasks()),1)
