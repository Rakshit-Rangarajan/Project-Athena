"""Headless logic tests; these do not validate Windows rendering or audio."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

spec=importlib.util.spec_from_file_location('windows_companion',Path(__file__).parents[1]/'companion/windows_alerts.py')
c=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'tkinter':types.ModuleType('tkinter')}):
    spec.loader.exec_module(c)

class CompanionTest(unittest.TestCase):
    def setUp(self):
        self.root=Mock()
        self.client=c.Companion.__new__(c.Companion)
        self.client.root=self.root
        self.client.base='http://127.0.0.1:49173'
        self.client.status=Mock()
        self.client.windows={}
        self.client.last_sound={}
        self.client.request=Mock()
        self.alert={'id':1,'title':'Delivery','deadline':'2026-10-14T00:00:00+00:00'}
        self.snapshot={'alerts':[self.alert],'snooze_minutes':10,'repeat_minutes':5}
        self.tk=patch.object(c,'tk',Mock()).start()
        self.addCleanup(patch.stopall)
        self.sound=types.SimpleNamespace(PlaySound=Mock(),SND_ALIAS=1,SND_ASYNC=2)
        patch.dict(sys.modules,{'winsound':self.sound}).start()
        self.client.request.return_value=self.snapshot

    def test_new_alert_and_callbacks(self):
        with patch.object(c.time,'monotonic',return_value=100):self.client.poll()
        self.assertEqual(len(self.client.windows),1)
        self.sound.PlaySound.assert_called_once_with('SystemExclamation',3)
        self.root.after.assert_called_once_with(5000,self.client.poll)
        buttons=self.tk.Button.call_args_list
        with patch.object(self.client,'act') as act:
            buttons[0].kwargs['command']()
            buttons[1].kwargs['command']()
            self.tk.Toplevel.return_value.protocol.call_args.args[1]()
            self.assertEqual([x.args[1] for x in act.call_args_list],['dismiss','snooze','dismiss'])

    def test_repeat_boundary_and_no_duplicate_windows(self):
        for moment in (100,399,400):
            with patch.object(c.time,'monotonic',return_value=moment):self.client.poll(schedule=False)
        self.assertEqual(self.sound.PlaySound.call_count,2)
        self.tk.Toplevel.assert_called_once()
        self.root.after.assert_not_called()

    def test_changed_snooze_setting_updates_existing_window(self):
        with patch.object(c.time,'monotonic',return_value=100):self.client.poll(False)
        self.snapshot['snooze_minutes']=25
        with patch.object(c.time,'monotonic',return_value=101):self.client.poll(False)
        self.tk.Button.return_value.configure.assert_called_with(text='Snooze 25 minutes')

    def test_completion_or_snooze_removes_window_and_sound_state(self):
        self.client.poll(False)
        self.client.request.return_value=dict(self.snapshot,alerts=[])
        self.client.poll(False)
        self.tk.Toplevel.return_value.destroy.assert_called_once()
        self.assertEqual(self.client.windows,{})
        self.assertEqual(self.client.last_sound,{})

    def test_rescheduled_deadline_replaces_old_alert(self):
        self.client.poll(False)
        self.client.request.return_value=dict(self.snapshot,alerts=[dict(self.alert,deadline='2026-10-15T00:00:00+00:00')])
        self.client.poll(False)
        self.assertEqual(set(self.client.windows),{(1,'2026-10-15T00:00:00+00:00')})
        self.assertEqual(self.tk.Toplevel.call_count,2)
        self.assertEqual(self.sound.PlaySound.call_count,2)

    def test_disconnect_keeps_alert_and_schedules_retry(self):
        self.client.poll(False)
        self.client.request.side_effect=OSError('offline')
        self.client.poll()
        self.assertEqual(len(self.client.windows),1)
        self.tk.Toplevel.return_value.destroy.assert_not_called()
        self.root.after.assert_called_once_with(5000,self.client.poll)
        self.assertIn('reconnecting',self.client.status.set.call_args.args[0])

    def test_action_uses_fresh_token_then_refreshes(self):
        self.client.request.side_effect=[{'csrf':'fresh'},None]
        with patch.object(self.client,'poll') as poll:
            self.client.act(self.alert,'snooze')
            self.assertEqual(self.client.request.call_args_list[1].args,('/alert-action',{'csrf':'fresh','id':1,'deadline':self.alert['deadline'],'action':'snooze'}))
            poll.assert_called_once_with(schedule=False)

    def test_failed_action_leaves_alert_active(self):
        for responses in ([OSError('offline')],[{'csrf':'fresh'},OSError('rejected')]):
            self.client.request.side_effect=responses
            with patch.object(self.client,'poll') as poll:
                self.client.act(self.alert,'dismiss')
                poll.assert_not_called()
            self.assertIn('alert remains active',self.client.status.set.call_args.args[0])

    def test_request_transport(self):
        transport=c.Companion.__new__(c.Companion)
        transport.base=self.client.base
        transport.token=""
        transport.http=MagicMock()
        response=transport.http.open.return_value.__enter__.return_value
        response.read.return_value=b'{"alerts": []}'
        self.assertEqual(transport.request('/alerts'),{'alerts':[]})
        request=transport.http.open.call_args.args[0]
        self.assertEqual(request.full_url,self.client.base+'/alerts')
        self.assertIsNone(request.data)
        self.assertEqual(transport.http.open.call_args.kwargs['timeout'],3)
        response.read.assert_called_with(200000)
        response.read.return_value=b''
        transport.token='scoped-test-token'
        self.assertIsNone(transport.request('/alert-action',{'action':'dismiss'}))
        self.assertEqual(transport.http.open.call_args.args[0].data,b'action=dismiss')
        self.assertEqual(transport.http.open.call_args.args[0].get_header('Authorization'),'Bearer scoped-test-token')

    def test_initialization_uses_loopback_without_proxies(self):
        with patch.object(c,'build_opener') as opener,patch.object(c,'ProxyHandler') as proxy,patch.object(c.Companion,'poll') as poll:
            client=c.Companion(self.root,49173)
            self.assertEqual(client.base,'http://127.0.0.1:49173')
            proxy.assert_called_once_with({})
            opener.assert_called_once_with(proxy.return_value)
            poll.assert_called_once_with()


    def test_pairing_token_is_loaded_from_host_file(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'token';path.write_text('scoped-test-token')
            with patch.dict(c.os.environ,{'ASSISTANT_COMPANION_TOKEN_FILE':str(path)}),patch.object(c,'build_opener'),patch.object(c.Companion,'poll'):
                self.assertEqual(c.Companion(self.root,49173).token,'scoped-test-token')
