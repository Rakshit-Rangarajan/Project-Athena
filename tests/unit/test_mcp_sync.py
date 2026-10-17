import copy
import json
import unittest
from app.mcp_sync import map_result,validate_profile,path_value

def profile():
    return {'provider':'outlook-mail','tool':'read_records','approved_read_tools':['read_records'],'arguments':{},'records_path':['items'],'field_paths':{'external_id':['id'],'text':['body'],'occurred_at':['at'],'source_ref':['url']},'cursor_argument':'cursor','next_cursor_path':['next']}

def payload():
    return {'items':[{'id':'mail-1','body':'Please follow up.','at':'2026-10-17T18:00:00+05:30','url':'https://outlook.example/1'}],'next':'cursor-1'}

class MappingTest(unittest.TestCase):
    def test_structured_and_json_text_mapping(self):
        for result in ({'structuredContent':payload()},{'content':[{'type':'text','text':json.dumps(payload())}]}):
            records,cursor=map_result(result,profile())
            self.assertEqual(records[0]['occurred_at'],'2026-10-17T12:30:00+00:00')
            self.assertEqual(cursor,'cursor-1')
        plan=profile();del plan['cursor_argument'];del plan['next_cursor_path']
        self.assertIsNone(map_result({'structuredContent':payload()},plan)[1])
        data=payload();data['next']=None
        self.assertEqual(map_result({'structuredContent':data},profile())[1],'')

    def test_invalid_mapping_and_records(self):
        for content in ([],[{'type':'image'}],[{'type':'text','text':'not-json'}],[{'type':'text','text':'['*1100+'0'+']'*1100}]):
            with self.assertRaises(ValueError):map_result({'content':content},profile())
        for data in ({},{'items':{}},{'items':[{}]},{'items':[{}]*1001}):
            with self.assertRaises(ValueError):map_result({'structuredContent':data},profile())
        data=payload();data['next']=1
        with self.assertRaises(ValueError):map_result({'structuredContent':data},profile())
        with self.assertRaises(ValueError):path_value([],['id'])

    def test_profile_validation_before_any_execution(self):
        self.assertEqual(validate_profile(profile()),profile())
        changes=[{'tool':'send_message'},{'arguments':[]},{'approved_read_tools':[]},{'approved_read_tools':[1]},{'provider':''},{'field_paths':{}},{'records_path':'items'},{'cursor_argument':''},{'unknown':'field'}]
        for change in changes:
            plan=profile();plan.update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):validate_profile(plan)
        plan=profile();del plan['next_cursor_path']
        with self.assertRaises(ValueError):validate_profile(plan)
        with self.assertRaises(ValueError):validate_profile([])
