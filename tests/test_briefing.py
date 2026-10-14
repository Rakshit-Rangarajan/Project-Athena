import datetime as dt
import tempfile
import unittest
from pathlib import Path
from test_tracker import m

class BriefingTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        m.DATA = Path(self.temp.name)
        m.initialize()
        self.now = dt.datetime(2026,10,14,12,tzinfo=dt.timezone.utc)

    def tearDown(self):
        self.temp.cleanup()

    def test_empty_briefing(self):
        report = m.daily_briefing(self.now)
        self.assertEqual(report['active_count'],0)
        self.assertTrue(all(not group for group in report['groups'].values()))
        self.assertIn('No active commitments',m.render('briefing'))

    def test_grouping_and_overlap_do_not_inflate_total(self):
        overdue=m.add_task({'title':'Overdue','due':'2026-10-13','status':'blocked','kind':'request'})
        today=m.add_task({'title':'Today','due':'2026-10-14'})
        future=m.add_task({'title':'Later','due':'2026-10-15'})
        undated=m.add_task({'title':'Undated','status':'waiting'})
        m.add_task({'title':'Delivered','due':'2026-10-12','status':'completed'})
        report=m.daily_briefing(self.now)
        self.assertEqual(report['active_count'],4)
        self.assertEqual(report['completed_count'],1)
        groups=report['groups']
        self.assertEqual([r['id'] for r in groups['overdue']],[overdue])
        self.assertEqual([r['id'] for r in groups['due_today']],[today])
        self.assertEqual([r['id'] for r in groups['upcoming']],[future])
        self.assertEqual([r['id'] for r in groups['undated']],[undated])
        self.assertEqual([r['id'] for r in groups['blocked']],[overdue])
        self.assertCountEqual([r['id'] for r in groups['waiting']],[overdue,undated])

    def test_timezone_midnight_boundary(self):
        m.add_task({'title':'Next local day','due':'2026-10-15'})
        report=m.daily_briefing(dt.datetime(2026,10,14,19,tzinfo=dt.timezone.utc))
        self.assertEqual(report['date'],'2026-10-15')
        self.assertEqual(len(report['groups']['due_today']),1)
        with m.connect() as db:
            db.execute("UPDATE preferences SET value='America/Los_Angeles' WHERE key='timezone'")
        report=m.daily_briefing(dt.datetime(2026,10,15,1,tzinfo=dt.timezone.utc))
        self.assertEqual(report['date'],'2026-10-14')
        self.assertEqual(len(report['groups']['upcoming']),1)

    def test_naive_time_rejected(self):
        with self.assertRaises(ValueError): m.daily_briefing(dt.datetime(2026,10,14))

    def test_waiting_reason_is_not_reply_claim(self):
        m.add_task({'title':'Response','kind':'promise to me','owner':'Alex'})
        report=m.daily_briefing(self.now)
        self.assertIn('A reply has not been checked',report['groups']['waiting'][0]['reason'])

    def test_read_only_and_excludes_notes(self):
        m.add_task({'title':'Private','notes':'Do not include evidence in summary'})
        before=m.tasks()
        with m.connect() as db: events=db.execute('SELECT count(*) FROM events').fetchone()[0]
        report=m.daily_briefing(self.now)
        self.assertNotIn('notes',report['groups']['undated'][0])
        self.assertEqual(before,m.tasks())
        with m.connect() as db: self.assertEqual(events,db.execute('SELECT count(*) FROM events').fetchone()[0])

    def test_status_updates_reflected_without_cached_snapshot(self):
        task=m.add_task({'title':'Work'})
        self.assertEqual(m.daily_briefing(self.now)['active_count'],1)
        m.set_status(task,'completed')
        self.assertEqual(m.daily_briefing(self.now)['active_count'],0)

    def test_html_escaping(self):
        m.add_task({'title':'<script>bad</script>','owner':'<img src=x>'})
        page=m.render('briefing')
        self.assertNotIn('<script>',page)
        self.assertNotIn('<img src=x>',page)
        self.assertIn('&lt;script&gt;',page)

    def test_deadline_group_order(self):
        m.add_task({'title':'Second','due':'2026-10-13'})
        m.add_task({'title':'First','due':'2026-10-12'})
        self.assertEqual([r['title'] for r in m.daily_briefing(self.now)['groups']['overdue']],['First','Second'])
