import test_http
import unittest
import urllib.parse
from test_tracker import m

class BriefingHTTPTest(unittest.TestCase):
    setUp=test_http.HTTPTest.setUp
    tearDown=test_http.HTTPTest.tearDown
    request=test_http.HTTPTest.request

    def test_briefing_page_and_json(self):
        import json
        m.add_task({'title':'Briefed','due':m.today()})
        status,body,_=self.request('/?view=briefing')
        self.assertEqual(status,200)
        self.assertIn('Your daily briefing',body)
        status,body,headers=self.request('/briefing.json')
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body)['active_count'],1)
        self.assertIn('application/json',headers['Content-Type'])
        self.assertEqual(headers['Cache-Control'],'no-store')
        self.assertEqual(self.request('/briefing.json',host='attacker.example')[0],403)
