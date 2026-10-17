import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock,MagicMock,patch
from app import setup,manage_owner

class SetupTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)

    def test_podman_commands_do_not_use_shell_and_do_not_delete_volumes(self):
        with patch.object(setup.subprocess,'run',return_value=Mock(stdout='ok')) as run:
            setup.run(['info'],True);self.assertTrue(run.call_args.kwargs['check']);self.assertNotIn('shell',run.call_args.kwargs)
            setup.volume_command('--username','owner',interactive=True);self.assertIn('-it',run.call_args.args[0]);self.assertNotIn('--password',run.call_args.args[0])
            setup.start_new();command=run.call_args.args[0]
            self.assertIn('127.0.0.1:49173:49173',command);self.assertIn('--read-only',command);self.assertIn('athena-data:/data',command)
            self.assertIn('--cap-drop',command);self.assertNotIn('--privileged',command)

    def test_engine_initialization_and_existing_container_identity(self):
        with patch.object(setup.shutil,'which',return_value=None):
            with self.assertRaises(ValueError):setup.ensure_engine()
        with patch.object(setup.shutil,'which',return_value='podman'),patch.object(setup.platform,'system',return_value='Windows'),patch.object(setup,'run') as run:
            run.return_value.stdout='[]';setup.ensure_engine()
            self.assertIn(['machine','init'],[c.args[0] for c in run.call_args_list])
            run.reset_mock();run.return_value.stdout='[{"Running":true}]';setup.ensure_engine();self.assertNotIn(['machine','start'],[c.args[0] for c in run.call_args_list])
        with patch.object(setup.subprocess,'run',return_value=Mock(returncode=1)):self.assertFalse(setup.managed())
        with patch.object(setup.subprocess,'run',return_value=Mock(returncode=125)):
            with self.assertRaises(ValueError):setup.managed()
        with patch.object(setup.subprocess,'run',return_value=Mock(returncode=0)),patch.object(setup,'run',return_value=Mock(stdout='false')):
            with self.assertRaises(ValueError):setup.managed()
        with patch.object(setup.subprocess,'run',return_value=Mock(returncode=0)),patch.object(setup,'run',return_value=Mock(stdout='true')):self.assertTrue(setup.managed())

    def test_health_retries_are_bounded_and_do_not_follow_redirects(self):
        opener=MagicMock();response=opener.open.return_value.__enter__.return_value
        with patch.object(setup.urllib.request,'build_opener',return_value=opener),patch.object(setup.time,'sleep'):
            response.read.return_value=b'{"status":"ok"}';setup.wait_ready()
            response.read.return_value=b'{}'
            with self.assertRaises(ValueError):setup.wait_ready()
            opener.open.side_effect=OSError('not ready')
            with self.assertRaises(ValueError):setup.wait_ready()

    def test_private_files_and_startup_do_not_change_shared_folder_acl(self):
        path=self.root/'Athena'/'host.json'
        with patch.object(setup.platform,'system',return_value='Linux'):
            setup.private_file(path,'settings');self.assertEqual(path.read_text(),'settings');self.assertEqual(path.stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):setup.startup(True)
        with patch.object(setup.platform,'system',return_value='Windows'),patch.object(setup.subprocess,'run',return_value=Mock(stdout='DOMAIN\\owner\n')) as run,patch.dict(os.environ,{'APPDATA':str(self.root)}):
            setup.private_file(path,'private')
            self.assertTrue(any(c.args[0][1]==str(path.parent) for c in run.call_args_list if c.args[0][0]=='icacls'))
            run.reset_mock();setup.startup(True)
            startup=self.root/'Microsoft/Windows/Start Menu/Programs/Startup/ProjectAthena.cmd'
            self.assertIn('app.setup start',startup.read_text())
            acl=[c.args[0] for c in run.call_args_list if c.args[0][0]=='icacls']
            self.assertEqual([c[1] for c in acl],[str(startup)])
            setup.startup(False);self.assertFalse(startup.exists())
            with patch.object(setup,'ROOT',Path('bad%path')):
                with self.assertRaises(ValueError):setup.startup(True)

    def configure(self,answers):
        with patch('builtins.input',side_effect=answers),contextlib.redirect_stdout(io.StringIO()):setup.configure(self.root/'Athena')
        return json.loads((self.root/'Athena/host.json').read_text())

    def test_wizard_off_vertex_ollama_and_explicit_mcp_selection(self):
        self.assertEqual(self.configure(['',''])['ai'],'off')
        with patch('builtins.input',return_value='n'):setup.configure(self.root/'Athena')
        vertex=self.configure(['y','vertex','cloud-project','us-east5','pinned-model',''])
        self.assertEqual(vertex['vertex']['project'],'cloud-project')
        local=self.configure(['y','ollama','local-model','']);self.assertEqual(local['model'],'local-model')
        mcp=self.root/'mcp.json';mcp.write_text('{"mcpServers":{"work":{"type":"http","url":"https://service.example"}}}')
        connected=self.configure(['y','vertex','cloud-project','us-east5','model',str(mcp),'','work','claude'])
        self.assertEqual(connected['transport'],'claude');self.assertEqual(connected['mcp_config'],str(mcp))
        for answers in (['y','bad'],['y','ollama',''],['y','off',str(mcp),'','missing'],['y','off',str(mcp),'','work','claude']):
            with self.assertRaises(ValueError):self.configure(answers)

    def test_install_idempotence_new_install_upgrade_snapshot_and_token_pairing(self):
        directory=self.root/'Athena'
        with patch.object(setup,'ensure_engine'),patch.object(setup,'managed',return_value=True),patch.object(setup,'run') as run,patch.object(setup,'wait_ready'):
            setup.install(directory);self.assertEqual(run.call_args.args[0],['start','athena'])
        def command(args,capture=False):
            if args[:1]==['cp']:Path(args[-1]).write_text('t'*43)
            return Mock(stdout='')
        with patch.object(setup,'ensure_engine'),patch.object(setup,'managed',return_value=False),patch.object(setup,'run',side_effect=command) as run,patch.object(setup,'volume_command',return_value=Mock(stdout='{"configured":false}')) as volume,patch.object(setup.subprocess,'run',return_value=Mock(returncode=1)),patch.object(setup,'start_new'),patch.object(setup,'wait_ready'),patch.object(setup,'configure') as configure,patch('builtins.input',return_value='owner'),patch.object(setup.webbrowser,'open'):
            setup.install(directory)
            self.assertIn(['volume','create','athena-data'],[c.args[0] for c in run.call_args_list])
            self.assertIn(('--username','owner'),[c.args for c in volume.call_args_list]);configure.assert_called_once()
            self.assertEqual((directory/'host.token').read_text(),'t'*43)
            (directory/'host.json').write_text('{}');configure.reset_mock()
            with patch.object(setup,'managed',return_value=True),patch.object(setup.subprocess,'run',return_value=Mock(returncode=0)):
                volume.return_value.stdout='{"configured":true}';setup.install(directory,True)
                calls=[c.args[0] for c in run.call_args_list]
                self.assertTrue(any('--snapshot' in c for c in calls));self.assertIn(['rm','athena'],calls)
                self.assertFalse(any('volume' in c and 'rm' in c for c in calls));configure.assert_not_called()
            with patch.object(setup.subprocess,'run',return_value=Mock(returncode=125)):
                with self.assertRaises(ValueError):setup.install(directory,True)

    def test_doctor_and_cli_lifecycle_errors_and_entrypoint(self):
        with patch.object(setup.shutil,'which',return_value='available'),patch.object(setup,'run',return_value=Mock(stdout='running')),contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(setup.doctor(self.root)['container'],'running')
            with patch.object(setup,'run',side_effect=subprocess.CalledProcessError(1,['podman'])):self.assertEqual(setup.doctor(self.root)['container'],'unavailable')
        def invoke(action):
            with patch.object(sys,'argv',['setup',action]),patch.dict(os.environ,{'LOCALAPPDATA':str(self.root)}),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):return setup.main()
        with patch.object(setup,'install') as install,patch.object(setup,'configure'),patch.object(setup,'doctor'),patch.object(setup,'startup'),patch.object(setup,'ensure_engine'),patch.object(setup,'managed',return_value=True),patch.object(setup,'run',return_value=Mock(stdout='')) as run,patch.object(setup,'wait_ready'):
            for action in ('install','upgrade','configure','doctor','startup-on','startup-off','start','stop','backup'):self.assertEqual(invoke(action),0)
            self.assertTrue(install.call_args.args[1]);self.assertTrue(any('--snapshot' in c.args[0] for c in run.call_args_list))
            with patch.object(setup,'managed',return_value=False):self.assertEqual(invoke('start'),1)
        with patch.object(sys,'argv',['setup','start']),patch.object(setup.shutil,'which',return_value=None),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:runpy.run_path(setup.__file__,run_name='__main__')
            self.assertEqual(exc.exception.code,1)

    def test_old_python_has_actionable_setup_error(self):
        with patch.object(setup.sys,'version_info',(3,10,0)),contextlib.redirect_stderr(io.StringIO()) as error:
            self.assertEqual(setup.main(),1)
            self.assertIn('Python 3.11',error.getvalue())
