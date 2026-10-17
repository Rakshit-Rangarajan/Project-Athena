import contextlib
import io
import os
from pathlib import Path
import runpy
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch
from test_tracker import m
import test_http

class RuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        m.DATA=Path(self.temp.name);m.initialize()
        with patch.object(m.auth,'password_hash',return_value='test-hash'):
            m.auth.AuthStore(m.connect).set_owner('testowner','A long test passphrase')

    def test_invalid_actions_preserve_records(self):
        task=m.add_task({'title':'Original'})
        deadline='2026-10-14T00:00:00+00:00'
        m.plan_reminder(task,deadline)
        with self.assertRaises(ValueError):m.alert_action(task,deadline,'complete')
        with self.assertRaises(ValueError):m.set_status(task,'invalid')
        self.assertEqual(m.get_task(task)['status'],'open')
        self.assertEqual(len(m.alert_snapshot()['alerts']),1)

    def test_startup_and_shutdown_lifecycle(self):
        for outcome in (None,KeyboardInterrupt()):
            server=Mock();server.serve_forever.side_effect=outcome
            worker=Mock();stop=Mock()
            with patch.dict(os.environ,{'ASSISTANT_PORT':'49173','ASSISTANT_BIND':'127.0.0.1'}),patch.object(m,'ThreadingHTTPServer',return_value=server) as factory,patch.object(m.threading,'Thread',return_value=worker) as thread,patch.object(m.threading,'Event',return_value=stop),contextlib.redirect_stdout(io.StringIO()):
                m.run()
                factory.assert_called_once_with(('127.0.0.1',49173),m.Handler)
                thread.assert_called_once_with(target=m.scheduler,args=(stop,),daemon=True)
            worker.start.assert_called_once()
            stop.set.assert_called_once()
            worker.join.assert_called_once_with(timeout=10)
            server.server_close.assert_called_once()

    def test_startup_port_errors_are_actionable(self):
        with patch.dict(os.environ,{'ASSISTANT_PORT':'8000'}),patch.object(m,'ThreadingHTTPServer') as factory:
            with self.assertRaisesRegex(SystemExit,'uncommon'):m.run()
            factory.assert_not_called()
        with patch.dict(os.environ,{'ASSISTANT_PORT':'49173'}),patch.object(m,'ThreadingHTTPServer',side_effect=OSError('in use')):
            with self.assertRaisesRegex(SystemExit,'49173 unavailable'):m.run()

class MoreHTTPTest(unittest.TestCase):
    setUp=test_http.HTTPTest.setUp
    tearDown=test_http.HTTPTest.tearDown
    request=test_http.HTTPTest.request

    def test_alias_command_and_unknown_post(self):
        m.add_task({'title':'Delivery'})
        status,body,_=self.request('/command',{'csrf':m.TOKEN,'phrase':'show all tasks'})
        self.assertEqual(status,200);self.assertIn('Delivery',body)
        self.assertEqual(self.request('/not-a-route',{'csrf':m.TOKEN})[0],404)
        self.assertEqual(len(m.tasks()),1)

class CompanionEntryTest(unittest.TestCase):
    path=Path(__file__).parents[1]/'companion/windows_alerts.py'

    def test_non_windows_is_rejected(self):
        with patch.object(sys,'platform','linux'),patch.dict(sys.modules,{'tkinter':types.ModuleType('tkinter')}):
            with self.assertRaisesRegex(SystemExit,'Windows only'):
                runpy.run_path(str(self.path),run_name='__main__')

    def test_invalid_port_is_rejected(self):
        for port in ('0','65536'):
            with patch.object(sys,'platform','win32'),patch.dict(sys.modules,{'tkinter':types.ModuleType('tkinter')}),patch.object(sys,'argv',[str(self.path),'--port',port]),contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:runpy.run_path(str(self.path),run_name='__main__')
                self.assertEqual(error.exception.code,2)

    def test_windows_entry_starts_companion_at_configured_port(self):
        fake=types.ModuleType('tkinter')
        fake.Tk=Mock();fake.StringVar=Mock();fake.Label=Mock()
        opener=Mock()
        # Empty snapshot: no real desktop, network or sound is used.
        from unittest.mock import MagicMock
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"alerts":[],"snooze_minutes":10,"repeat_minutes":5}'
        opener.open.return_value=response
        with patch.dict(sys.modules,{'tkinter':fake}),patch.object(sys,'platform','win32'),patch.object(sys,'argv',[str(self.path),'--port','49174']),patch('urllib.request.build_opener',return_value=opener):
            runpy.run_path(str(self.path),run_name='__main__')
        self.assertEqual(opener.open.call_args.args[0].full_url,'http://127.0.0.1:49174/alerts')
        fake.Tk.return_value.mainloop.assert_called_once()
        fake.Tk.return_value.after.assert_called_once()

