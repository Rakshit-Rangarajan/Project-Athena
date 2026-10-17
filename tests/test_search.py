import tempfile
import unittest
from pathlib import Path
from test_tracker import m

class SearchTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();m.DATA=Path(self.temp.name);m.initialize()
        self.old=m.add_task({'title':'Release checklist','owner':'Alex','notes':'Deploy Zürich','due':'2026-10-13','status':'blocked'})
        self.today=m.add_task({'title':'Review','owner':'Me','due':'2026-10-14'})
        self.waiting=m.add_task({'title':'Response','owner':'Alice','kind':'promise to me','status':'waiting'})
        self.next=m.add_task({'title':'Next','due':'2026-10-21'})
        self.later=m.add_task({'title':'Later','due':'2026-10-22'})
        self.done=m.add_task({'title':'Delivered','due':'2026-10-12','status':'completed'})

    def tearDown(self): self.temp.cleanup()

    def results(self, **fields):
        return [r['id'] for r in m.search_tasks(fields,local_day='2026-10-14')]

    def test_default_active_and_all_statuses(self):
        self.assertEqual(len(self.results()),5)
        self.assertEqual(len(self.results(status='')),6)
        self.assertEqual(self.results(status='completed'),[self.done])

    def test_literal_casefold_search_title_owner_and_notes(self):
        self.assertEqual(self.results(q='RELEASE'),[self.old])
        self.assertEqual(self.results(q='alex'),[self.old])
        self.assertEqual(self.results(q='ZÜRICH'),[self.old])
        self.assertEqual(self.results(q="%' OR 1=1 --"),[])
        self.assertEqual(self.results(q='%'),[])

    def test_filters_combine(self):
        self.assertEqual(self.results(q='response',owner='ALI',status='waiting',kind='promise to me',due_scope='undated'),[self.waiting])
        self.assertEqual(self.results(q='response',kind='request'),[])

    def test_due_scopes_and_boundary(self):
        self.assertEqual(self.results(due_scope='overdue'),[self.old])
        self.assertEqual(self.results(status='',due_scope='overdue'),[self.old])
        self.assertEqual(self.results(due_scope='today'),[self.today])
        self.assertEqual(self.results(due_scope='undated'),[self.waiting])
        self.assertEqual(self.results(due_scope='next 7 days'),[self.next])

    def test_invalid_search_filters(self):
        for fields in ({'q':'x'*241},{'owner':'x'*201},{'status':'invalid'},{'kind':'other'},{'due_scope':'yesterday'},{'q':[]}):
            with self.assertRaises(ValueError): m.search_tasks(fields)

    def test_save_restart_and_update_live_results(self):
        m.save_search('Blocked',{'status':'blocked'})
        m.initialize()
        self.assertEqual(m.saved_searches(),['Blocked'])
        self.assertEqual([r['id'] for r in m.search_tasks(m.load_search('Blocked'))],[self.old])
        m.set_status(self.today,'blocked')
        self.assertCountEqual([r['id'] for r in m.search_tasks(m.load_search('Blocked'))],[self.old,self.today])
        m.save_search('Blocked',{'status':'waiting'})
        self.assertEqual(m.load_search('Blocked')['status'],'waiting')
        self.assertEqual(len(m.saved_searches()),1)

    def test_saved_view_validation_and_delete(self):
        for name in ('','x'*81):
            with self.assertRaises(ValueError): m.save_search(name,{})
        with self.assertRaises(ValueError): m.save_search('Invalid',{'status':'bad'})
        with self.assertRaises(ValueError): m.load_search('Unknown')
        with self.assertRaises(ValueError): m.delete_search('Unknown')
        m.save_search(' Mine ',{})
        self.assertEqual(m.saved_searches(),['Mine'])
        m.delete_search('Mine')
        self.assertEqual(m.saved_searches(),[])

    def test_saved_view_limit_and_update_at_limit(self):
        for i in range(20): m.save_search('View '+str(i),{})
        with self.assertRaises(ValueError): m.save_search('Extra',{})
        m.save_search('View 0',{'status':'waiting'})
        self.assertEqual(len(m.saved_searches()),20)
        m.delete_search('View 1');m.save_search('Extra',{})
        self.assertEqual(len(m.saved_searches()),20)

    def test_render_escapes_filters_and_saved_names(self):
        m.save_search('<script>bad</script>',{'q':'" onfocus="bad'})
        page=m.render('search',filters=m.load_search('<script>bad</script>'))
        self.assertNotIn('<script>',page)
        self.assertNotIn('value="" onfocus="bad',page)
        self.assertIn('&lt;script&gt;',page)
        self.assertIn('0 matching commitments',page)

    def test_queries_do_not_mutate_tasks_or_history(self):
        before=m.tasks()
        with m.connect() as db: count=db.execute('SELECT count(*) FROM events').fetchone()[0]
        m.search_tasks({'q':'Release'});m.save_search('Read only',{})
        self.assertEqual(m.tasks(),before)
        with m.connect() as db: self.assertEqual(db.execute('SELECT count(*) FROM events').fetchone()[0],count)

    def test_due_scopes_follow_current_local_date(self):
        previous=m.today
        try:
            m.today=lambda:'2026-10-15'
            self.assertIn(self.today,[r['id'] for r in m.search_tasks({'due_scope':'overdue'})])
        finally: m.today=previous
