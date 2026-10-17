import test_http
import unittest
import urllib.parse
from test_tracker import m

class SearchHTTPTest(unittest.TestCase):
    setUp=test_http.HTTPTest.setUp
    tearDown=test_http.HTTPTest.tearDown
    request=test_http.HTTPTest.request

    def test_search_routes_and_saved_views(self):
        m.add_task({'title':'Release','owner':'Alex','status':'blocked'})
        status,body,_=self.request('/?view=search&q=release&status=blocked')
        self.assertEqual(status,200);self.assertIn('1 matching commitments',body)
        self.assertEqual(self.request('/?view=search&status=invalid')[0],400)
        self.assertEqual(self.request('/?view=search&saved=missing')[0],400)
        fields={'csrf':m.TOKEN,'name':'Blocked work','status':'blocked'}
        status,_,headers=self.request('/saved-search',fields)
        self.assertEqual(status,303)
        self.assertEqual(self.request(headers['Location'])[0],200)
        self.assertEqual(self.request('/saved-search',dict(fields,csrf='bad'))[0],403)
        self.assertEqual(self.request('/delete-search',{'csrf':m.TOKEN,'name':'Blocked work'})[0],303)
        self.assertEqual(m.saved_searches(),[])
        self.assertEqual(self.request('/delete-search',{'csrf':m.TOKEN,'name':'missing'})[0],400)

    def test_unicode_and_url_encoded_saved_view(self):
        m.add_task({'title':'Zürich'})
        encoded=urllib.parse.urlencode({'view':'search','q':'ZÜRICH'})
        self.assertIn('1 matching commitments',self.request('/?'+encoded)[1])
        status,_,headers=self.request('/saved-search',{'csrf':m.TOKEN,'name':'A & B / Zürich','q':'ZÜRICH'})
        self.assertEqual(status,303)
        status,body,_=self.request(headers['Location'])
        self.assertEqual(status,200)
        self.assertIn('1 matching commitments',body)
