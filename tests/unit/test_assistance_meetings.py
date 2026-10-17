import datetime as dt
import unittest
from app import assistance

class AssistanceTest(unittest.TestCase):
    def record(self,text):return {'text':text,'occurred_at':'2026-10-17T23:30:00Z'}

    def test_relative_dates_use_source_local_day_and_ownership_remains_unknown(self):
        result=assistance.suggestion(self.record("I'll send it tomorrow"),'Asia/Kolkata')
        self.assertEqual(result['kind'],'my promise');self.assertEqual(result['due'],'2026-10-19')
        self.assertEqual(result['owner'],'');self.assertIn('review',result['confidence'])
        result=assistance.suggestion(self.record('Can you send it today?'),'UTC')
        self.assertEqual(result['kind'],'request');self.assertEqual(result['due'],'2026-10-17')
        self.assertEqual(assistance.suggestion(self.record('Lunch was good'),'UTC')['kind'],'')
        result=assistance.suggestion(self.record('Please review by 2026-10-20'),'UTC')
        self.assertEqual(result['due'],'2026-10-20')
        for text in ('2026-99-99','today or tomorrow'):
            result=assistance.suggestion(self.record(text),'UTC')
            self.assertEqual(result['due'],'');self.assertIn('What is the confirmed deadline?',result['questions'])
        self.assertIn('Several dates appear; which one is the deadline?',result['questions'])
