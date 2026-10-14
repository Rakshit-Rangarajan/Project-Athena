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
    def request(self,path='/',fields=None,host=None,raw=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3)
        headers={}
        if host: headers['Host']=host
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


    def test_reminder_routes_and_validation(self):
        task=m.add_task({'title':'Scheduled'})
        self.assertEqual(self.request('/reminder',{'csrf':m.TOKEN,'id':task,'deadline':'2026-10-15T18:00:00+05:30','urgency':'normal'})[0],303)
        self.assertEqual(self.request('/snooze',{'csrf':m.TOKEN,'id':task,'minutes':'30'})[0],303)
        self.assertEqual(self.request('/snooze',{'csrf':m.TOKEN,'id':task,'minutes':'0'})[0],400)
        self.assertEqual(self.request('/reminder',{'csrf':m.TOKEN,'id':task,'deadline':'2026-10-15T18:00'})[0],400)
        self.assertEqual(self.request('/?view=reminders')[0],200)
        self.assertEqual(self.request('/snooze',{'id':task,'minutes':'30'})[0],403)

    def test_alert_settings_and_companion_flow(self):
        import json
        task=m.add_task({'title':'Overdue'})
        deadline='2020-01-01T00:00:00+00:00'
        m.plan_reminder(task,deadline)
        self.assertEqual(len(json.loads(self.request('/alerts')[1])['alerts']),1)
        token=json.loads(self.request('/companion-token')[1])['csrf']
        fields={'csrf':token,'snooze_minutes':'20','repeat_minutes':'7'}
        self.assertEqual(self.request('/alert-settings',fields)[0],303)
        self.assertEqual(m.preferences()['repeat_minutes'],'7')
        fields['repeat_minutes']='0'
        self.assertEqual(self.request('/alert-settings',fields)[0],400)
        self.assertEqual(m.preferences()['snooze_minutes'],'20')
        action={'csrf':token,'id':task,'deadline':deadline,'action':'dismiss'}
        self.assertEqual(self.request('/alert-action',{**action,'csrf':'bad'})[0],403)
        self.assertEqual(self.request('/alert-action',action)[0],303)
        self.assertEqual(json.loads(self.request('/alerts')[1])['alerts'],[])
        self.assertEqual(m.tasks()[0]['status'],'open')
        self.assertEqual(self.request('/companion-token',host='attacker.example')[0],403)


    def test_task_details_and_edit_routes(self):
        task=m.add_task({'title':'Before'})
        self.assertEqual(self.request(f'/task?id={task}')[0],200)
        for url in ['/task?id=999','/task','/task?id=bad']:
            self.assertEqual(self.request(url)[0],404)
        fields={'csrf':m.TOKEN,'id':task,'version':0,'title':'After','kind':'request','owner':'Alex','due':'','notes':'Evidence'}
        status,_,headers=self.request('/edit',fields)
        self.assertEqual(status,303)
        self.assertEqual(headers['Location'],f'/task?id={task}')
        self.assertEqual(self.request('/edit',fields)[0],409)
        self.assertEqual(self.request('/edit',dict(fields,version=1,title=''))[0],400)
        self.assertEqual(self.request('/edit',dict(fields,csrf='bad'))[0],403)
        self.assertEqual(m.get_task(task)['title'],'After')

    def test_reminder_reschedule_rejects_old_http_edit(self):
        task=m.add_task({'title':'Original'})
        m.plan_reminder(task,'2026-10-16T12:00:00+00:00')
        old=m.get_task(task)
        fields=dict(old,csrf=m.TOKEN,title='Stale')
        self.assertEqual(self.request('/reminder',{'csrf':m.TOKEN,'id':task,'deadline':'2026-10-16T13:00:00+00:00'})[0],303)
        self.assertEqual(self.request('/edit',fields)[0],409)
        self.assertEqual(m.get_task(task)['title'],'Original')
