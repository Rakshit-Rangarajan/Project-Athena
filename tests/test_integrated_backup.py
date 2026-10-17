import http.client
import test_http
import unittest
import urllib.parse
from test_tracker import m

class BackupHTTPTest(unittest.TestCase):
    setUp=test_http.HTTPTest.setUp
    tearDown=test_http.HTTPTest.tearDown

    def request(self,path='/',fields=None,host=None,raw=None,content_type=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        headers={}
        if host: headers['Host']=host
        if content_type: headers['Content-Type']=content_type
        body=raw if raw is not None else (urllib.parse.urlencode(fields).encode() if fields is not None else None)
        conn.request('POST' if body is not None else 'GET',path,body,headers)
        r=conn.getresponse();result=(r.status,r.read().decode(),dict(r.getheaders()));conn.close();return result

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
