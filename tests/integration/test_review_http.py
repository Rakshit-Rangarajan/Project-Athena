import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from integration import test_auth_http as auth_http
from app import review,evidence
from fixtures import http_connector as host
RECORD={'external_id':'1','text':'Can you send the report?','occurred_at':'2026-10-17T12:00:00Z','source_ref':'source:1'}
from test_tracker import m

class HostReviewHTTPTest(unittest.TestCase):
    setUp=auth_http.AuthHTTPTest.setUp
    tearDown=auth_http.AuthHTTPTest.tearDown
    request=auth_http.AuthHTTPTest.request
    login=auth_http.AuthHTTPTest.login

    def setUp(self):
        auth_http.AuthHTTPTest.setUp(self)
        self.token=m.DATA/'host.token';self.token.write_text('h'*43)
        self.config={'url':self.origin,'token_file':str(self.token)}
        self.headers={'Authorization':'Bearer '+'h'*43}

    def test_real_host_to_http_upload_checkpoint_review_and_changed_evidence(self):
        self.assertEqual(host.upload(self.config,'test',[RECORD],'next'),{'added':1,'changed':0,'unchanged':0})
        self.assertEqual(host.checkpoint(self.config,'test'),'next')
        self.assertEqual(host.upload(self.config,'test',[RECORD],'next')['unchanged'],1)
        self.assertEqual(len(m.tasks()),1)
        self.assertEqual(self.request('/?view=inbox')[0],303)
        csrf=self.login()
        page=self.request('/?view=inbox')[1];self.assertIn('Can you send the report?',page)
        row=review.inbox(m.connect)[0]
        fields={'csrf':csrf,'provider':'test','external_id':'1','digest':row['digest'],'decision':'create','title':'Send report','owner':'Me','due':'2026-10-18','kind':'my promise'}
        self.assertEqual(self.request('/review',fields)[0],303)
        self.assertEqual(len(m.tasks()),2);self.assertEqual(len(review.inbox(m.connect)),0)
        task=m.tasks()[0] if m.tasks()[0]['title']=='Send report' else m.tasks()[1]
        self.assertIn('source:1',task['notes']);self.assertIn('Owner confirmed evidence',str(m.task_timeline(task['id'])))
        self.assertEqual(self.request('/review',fields)[0],400);self.assertEqual(len(m.tasks()),2)
        self.assertIn('Evidence SHA256',self.request('/?view=trust')[1])
        host.upload(self.config,'test',[dict(RECORD,text='<script>changed</script>')])
        self.assertEqual(len(review.inbox(m.connect)),1)
        self.assertEqual(self.request('/review',fields)[0],400)
        self.assertIn('&lt;script&gt;',self.request('/?view=inbox')[1])
        fields.update(decision='dismiss',digest=review.inbox(m.connect)[0]['digest'])
        self.assertEqual(self.request('/review',fields)[0],303)
        self.assertEqual(len(review.history(m.connect)),2)
        self.assertIn('dismiss',self.request('/?view=trust')[1])

    def test_host_scope_invalid_requests_revocation_and_storage_failures(self):
        raw=json.dumps({'provider':'test','records':[RECORD],'cursor':''}).encode()
        self.assertEqual(self.request('/host/ingest',raw=raw)[0],401)
        self.login();self.assertEqual(self.request('/host/ingest',raw=raw)[0],401)
        self.assertEqual(self.request('/tasks',{'csrf':m.TOKEN,'title':'forged'},headers=self.headers)[0],403)
        self.cookie='';self.assertEqual(self.request('/',headers=self.headers)[0],303)
        self.assertEqual(self.request('/host/unknown',headers=self.headers)[0],404)
        self.assertEqual(self.request('/host/checkpoint',headers=self.headers)[0],400)
        self.assertEqual(self.request('/host/ingest',raw=b'x',headers=self.headers)[0],400)
        self.assertEqual(self.request('/host/ingest',raw=b'[]',headers=self.headers)[0],400)
        self.assertEqual(self.request('/host/ingest',raw=b'',headers=self.headers)[0],413)
        self.assertEqual(self.request('/host/ingest?extra=1',raw=raw,headers=self.headers)[0],404)
        import sqlite3
        with patch.object(evidence,'initialize',side_effect=sqlite3.OperationalError('unavailable')):
            self.assertEqual(self.request('/host/checkpoint?provider=test',headers=self.headers)[0],503)
        self.token.write_text('r'*43);self.assertEqual(self.request('/host/ingest',raw=raw,headers=self.headers)[0],401)
        self.token.unlink();self.assertEqual(self.request('/host/ingest',raw=raw,headers=self.headers)[0],401)

    def test_review_validation_is_atomic_and_requires_current_evidence(self):
        host.upload(self.config,'test',[RECORD])
        row=review.inbox(m.connect)[0];base=dict(row,decision='create',title='Accepted')
        for change in ({'decision':'unknown'},{'digest':'wrong'},{'title':''},{'kind':'invalid'},{'due':'not-date'}):
            with self.assertRaises(ValueError):review.decide(m.connect,dict(base,**change))
        self.assertEqual(len(review.history(m.connect)),0);self.assertEqual(len(m.tasks()),1)
        with m.connect() as db:db.execute("CREATE TRIGGER fail_review BEFORE INSERT ON evidence_reviews BEGIN SELECT RAISE(ABORT,'fail'); END")
        import sqlite3
        with self.assertRaises(sqlite3.Error):review.decide(m.connect,base)
        self.assertEqual(len(m.tasks()),1)

    def test_meeting_consent_single_use_no_ignored_recording_and_transcript_link(self):
        from app import meetings
        csrf=self.login()
        fields={'csrf':csrf,'title':'Planning','start':'2026-10-17T12:00:00Z','end':'2026-10-17T13:00:00Z','notes':'Agenda'}
        self.assertEqual(self.request('/meeting',fields)[0],303)
        self.assertEqual(self.request('/meeting',dict(fields,title='Overlap',start='2026-10-17T12:30:00Z'))[0],303)
        self.assertEqual(meetings.listing(m.connect)[0]['overlaps'],[1])
        page=self.request('/?view=meetings')[1];self.assertIn('Nothing records automatically',page)
        raw=json.dumps({'id':1}).encode()
        self.assertEqual(self.request('/host/meeting-start',raw=raw,headers=self.headers)[0],400)
        self.assertEqual(self.request('/meeting-consent',{'csrf':csrf,'id':'1'})[0],303)
        self.assertEqual(self.request('/host/meeting-start',raw=raw,headers=self.headers)[0],200)
        self.assertEqual(self.request('/host/meeting-start',raw=raw,headers=self.headers)[0],400)
        self.assertEqual(self.request('/host/meeting-start',raw=b'',headers=self.headers)[0],413)
        self.assertEqual(self.request('/host/meeting-start',raw=b'{"id":"1"}',headers=self.headers)[0],400)
        for bad in (dict(fields,start='2026-10-17T14:00:00Z'),dict(fields,start='2026-10-17T12:00:00'),dict(fields,end='2026-10-20T14:00:00Z')):
            self.assertEqual(self.request('/meeting',bad)[0],400)
        with self.assertRaises(ValueError):meetings.consent(m.connect,999)
        meetings.consent(m.connect,1,now=100)
        with self.assertRaises(ValueError):meetings.consume_consent(m.connect,1,now=401)
        meetings.consent(m.connect,1,now=500)
        self.assertTrue(meetings.consume_consent(m.connect,1,now=501)['authorized'])
        host.upload(self.config,'host-meeting-1',[dict(RECORD,text='Meeting transcript')])
        self.assertIn('Meeting transcript',self.request('/?view=meetings')[1])
        self.assertIn('Meeting transcript',self.request('/?view=inbox')[1])

    def test_end_of_day_uses_completion_events_and_host_voice_query_is_read_only(self):
        from app import assistance
        one=m.tasks()[0]['id'];m.set_status(one,'completed')
        two=m.add_task({'title':'Old completion'});m.set_status(two,'completed')
        with m.connect() as db:db.execute("UPDATE events SET happened='2000-01-01T00:00:00Z' WHERE task_id=?",(two,))
        three=m.add_task({'title':'Reopened'});m.set_status(three,'completed');m.set_status(three,'open')
        m.add_task({'title':'Still due','due':'2000-01-01'})
        report=assistance.end_of_day(m.connect,'UTC',m.utc_now())
        self.assertEqual([r['task_id'] for r in report['completed_today']],[one])
        self.assertEqual([r['title'] for r in report['still_open']],['Still due'])
        self.login();self.assertIn('Completed today',self.request('/?view=endofday')[1])
        page=self.request('/host/query?phrase=show+all+tasks',headers=self.headers)
        self.assertEqual(page[0],200);self.assertIn('Reopened',page[1])
        self.assertEqual(self.request('/host/query?phrase='+'x'*241,headers=self.headers)[0],400)

    def test_archived_evidence_survives_correction_with_canonical_digest(self):
        host.upload(self.config,'test',[RECORD]);row=review.inbox(m.connect)[0]
        review.decide(m.connect,dict(row,decision='dismiss'))
        host.upload(self.config,'test',[dict(RECORD,text='Correction')])
        history=review.history(m.connect)
        self.assertEqual(history[0]['original_text'],RECORD['text'])
        with m.connect() as db:self.assertEqual(db.execute('SELECT count(*) FROM evidence_versions').fetchone()[0],2)

    def test_combined_search_and_restore_edge_validation(self):
        self.assertEqual(m.search_tasks({'owner':'nonexistent'}),[])
        with self.assertRaises(ValueError):m.validate_backup(json.dumps({'format':'local-commitments','version':1,'tasks':[{}],'events':[]}))
        boundary='upload'
        raw=('--upload\r\nContent-Disposition: form-data; name="unexpected"\r\n\r\nvalue\r\n--upload--\r\n').encode()
        with self.assertRaises(ValueError):m.request_fields({'Content-Type':'multipart/form-data; boundary=upload'},raw)
        self.login()
        with patch.object(m,'MAX_BACKUP_BYTES',1):self.assertEqual(self.request('/backup.json')[0],413)

    def test_stale_concurrent_batch_is_rejected_atomically_and_legacy_evidence_archives(self):
        host.upload(self.config,'test',[RECORD],'first',expected_cursor='')
        with self.assertRaises(OSError):host.upload(self.config,'test',[dict(RECORD,text='must not save')],'stale',expected_cursor='')
        self.assertEqual(host.checkpoint(self.config,'test'),'first')
        self.assertEqual(evidence.records(m.connect,'test')[0]['text'],RECORD['text'])
        with m.connect() as db:db.execute('DELETE FROM evidence_versions')
        evidence.initialize(m.connect)
        with m.connect() as db:self.assertEqual(db.execute('SELECT text FROM evidence_versions').fetchone()[0],RECORD['text'])
