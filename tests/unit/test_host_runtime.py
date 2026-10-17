import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock,MagicMock,patch
from app import host,claude_bridge as cb,tool_guard as guard

VERTEX={'project':'test-project','region':'us-east5','model':'pinned-model'}
PROFILE={'provider':'test','tool':'read','approved_read_tools':['read'],'arguments':{},'records_path':['items'],'field_paths':{k:[k] for k in ('external_id','text','occurred_at','source_ref')}}
RECORD={'external_id':'1','text':'Can you send the report?','occurred_at':'2026-10-17T12:00:00Z','source_ref':'source:1'}
RESULT={'structuredContent':{'items':[RECORD]}}

class HostRuntimeTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name)
        self.token=self.root/'token';self.token.write_text('t'*43)
        self.config={'url':'http://127.0.0.1:49173','token_file':str(self.token),'ai':'vertex','vertex':VERTEX,'mcp_config':'unused','server':'work'}

    def test_vertex_environment_has_no_unapproved_provider_credentials(self):
        with patch.dict(os.environ,{'ANTHROPIC_API_KEY':'secret','CLAUDE_CODE_USE_BEDROCK':'1','ANTHROPIC_AUTH_TOKEN':'secret','GOOGLE_APPLICATION_CREDENTIALS':'local.json','PATH':'path'},clear=True):
            env=cb.vertex_environment(VERTEX)
        self.assertEqual(env['CLAUDE_CODE_USE_VERTEX'],'1');self.assertNotIn('ANTHROPIC_API_KEY',env)
        self.assertNotIn('CLAUDE_CODE_USE_BEDROCK',env);self.assertEqual(env['GOOGLE_APPLICATION_CREDENTIALS'],'local.json')
        self.assertEqual(env['CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK'],'1')
        for bad in ({},dict(VERTEX,model=''),dict(VERTEX,project='has space')):
            with self.assertRaises(ValueError):cb.vertex_environment(bad)

    def test_version_and_native_windows_requirement(self):
        with patch.object(cb.platform,'system',return_value='Windows'),patch.object(cb.shutil,'which',return_value='claude.cmd'):
            with self.assertRaises(ValueError):cb.check_version('claude')
        with patch.object(cb.platform,'system',return_value='Linux'),patch.object(cb.subprocess,'run',return_value=Mock(stdout='2.1.295 (Claude Code)')) as run:
            cb.check_version('claude');self.assertEqual(run.call_args.args[0],['claude','--version'])
            for version in ('2.1.294','unrecognized'):
                run.return_value.stdout=version
                with self.assertRaises(ValueError):cb.check_version('claude')

    def test_reasoning_is_restricted_and_mcp_output_is_captured_without_paraphrase(self):
        def execute(command,prompt,root,env):
            settings=json.loads((root/'settings.json').read_text())
            self.assertIn('--restricted',command);self.assertEqual(command[command.index('--tools')+1],'')
            self.assertEqual(settings['hooks']['PreToolUse'][0]['hooks'][0]['onFailure'],'block')
            self.assertNotIn('bypassPermissions',command)
            if '--allowedTools' in command:
                event={'hook_event_name':'PreToolUse','tool_name':'mcp__work__read','tool_input':{},'tool_use_id':'call-1'}
                self.assertEqual(guard.guard(root,event)['hookSpecificOutput']['permissionDecision'],'allow')
                guard.guard(root,dict(event,hook_event_name='PostToolUse',tool_response=RESULT))
            else:self.assertIn('mcp__*',command)
            return json.dumps({'result':'A suggestion, not a tool result'})
        with patch.object(cb,'check_version'),patch.object(cb,'execute',side_effect=execute):
            self.assertIn('suggestion',cb.invoke(VERTEX,'Interpret this'))
            self.assertEqual(cb.invoke(VERTEX,'Read',{'work':{'command':'server'}},'mcp__work__read',{}),RESULT)

    def test_failed_or_missing_claude_results_never_import_model_text_as_mcp(self):
        with patch.object(cb,'check_version'),patch.object(cb,'execute') as run:
            for output in ('[]','{"is_error":true}','{}','{"result":""}'):
                run.return_value=output
                with self.assertRaises(ValueError):cb.invoke(VERTEX,'test')
            run.return_value='x'*(2*1024*1024+1)
            with self.assertRaises(ValueError):cb.invoke(VERTEX,'test')
            run.return_value='{"result":"invented record"}'
            with self.assertRaises(ValueError):cb.invoke(VERTEX,'test',{'work':{}},'mcp__work__read',{})
            def captured(command,prompt,root,env):
                (root/'response.json').write_text('{"isError":true}')
                return '{}'
            run.side_effect=captured
            with self.assertRaises(ValueError):cb.invoke(VERTEX,'test',{'work':{}},'mcp__work__read',{})
            for prompt in ('','x'*100001):
                with self.assertRaises(ValueError):cb.invoke(VERTEX,prompt)
            with self.assertRaises(ValueError):cb.invoke(VERTEX,'test',{},'bad tool',{})

    def test_guard_denies_wrong_arguments_builtin_tools_repeats_and_fake_responses(self):
        (self.root/'policy.json').write_text(json.dumps({'tool':'mcp__work__read','arguments':{'page':1}}))
        event={'hook_event_name':'PreToolUse','tool_name':'mcp__work__read','tool_input':{'page':1},'tool_use_id':'one'}
        for change in ({'tool_name':'Bash'},{'tool_input':{'page':2}}):
            self.assertEqual(guard.guard(self.root,dict(event,**change))['hookSpecificOutput']['permissionDecision'],'deny')
        self.assertEqual(guard.guard(self.root,event)['hookSpecificOutput']['permissionDecision'],'allow')
        self.assertEqual(guard.guard(self.root,event)['hookSpecificOutput']['permissionDecision'],'deny')
        self.assertEqual(guard.guard(self.root,dict(event,hook_event_name='PostToolUse',tool_use_id='wrong',tool_response=RESULT)),{})
        with self.assertRaises(ValueError):guard.guard(self.root,dict(event,hook_event_name='PostToolUse',tool_response={'x':'x'*guard.LIMIT}))
        guard.guard(self.root,dict(event,hook_event_name='PostToolUse',tool_response=RESULT))
        self.assertEqual(json.loads((self.root/'response.json').read_text()),RESULT)
        for raw in ('bad json','x'*(guard.LIMIT+1)):
            with patch.object(sys,'argv',['guard',str(self.root)]),patch.object(sys,'stdin',io.StringIO(raw)),contextlib.redirect_stderr(io.StringIO()):self.assertEqual(guard.main(),2)
        with patch.object(sys,'argv',['guard',str(self.root)]),patch.object(sys,'stdin',io.StringIO('{}')),contextlib.redirect_stdout(io.StringIO()):self.assertEqual(guard.main(),0)
        with patch.object(sys,'argv',['guard',str(self.root)]),patch.object(sys,'stdin',io.StringIO('bad')),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:runpy.run_path(guard.__file__,run_name='__main__')
            self.assertEqual(exc.exception.code,2)

    def test_stdio_sync_continues_server_checkpoint_and_claude_uses_exact_arguments(self):
        profile=dict(PROFILE,cursor_argument='cursor',next_cursor_path=['next'])
        result={'structuredContent':{'items':[RECORD],'next':'page-3'}}
        with patch.object(host,'checkpoint',return_value='page-2'),patch.object(host,'load_server'),patch.object(host,'StdioClient') as client,patch.object(host,'upload',return_value={'added':1}) as upload:
            client.return_value.__enter__.return_value.call_read_tool.return_value=result
            self.assertEqual(host.sync(self.config,profile),{'added':1})
            self.assertEqual(client.return_value.__enter__.return_value.call_read_tool.call_args.args[1],{'cursor':'page-2'})
            self.assertEqual(upload.call_args.args[-1],'page-3')
            client.return_value.__enter__.return_value.call_read_tool.return_value=RESULT
            host.sync(self.config,PROFILE);self.assertEqual(upload.call_args.args[-1],'page-2')
            with patch.object(host,'server_entries',return_value={'work':{'type':'http','url':'https://service.example/mcp'}}),patch.object(cb,'invoke',return_value=result) as invoke:
                host.sync(dict(self.config,transport='claude'),profile)
                self.assertEqual(invoke.call_args.args[-2:],('mcp__work__read',{'cursor':'page-2'}))
            with patch.object(host,'server_entries',return_value={}):
                with self.assertRaises(ValueError):host.sync(dict(self.config,transport='claude'),profile)
            with self.assertRaises(ValueError):host.sync(dict(self.config,transport='unsupported'),PROFILE)

    def test_upload_checkpoint_limits_redirects_and_ollama_local_only(self):
        opener=MagicMock();response=opener.open.return_value.__enter__.return_value
        with patch.object(host.urllib.request,'build_opener',return_value=opener):
            response.read.return_value=b'{"added":1}'
            self.assertEqual(host.upload(self.config,'test',[RECORD]),{'added':1})
            request=opener.open.call_args.args[0]
            self.assertEqual(request.get_header('Authorization'),'Bearer '+'t'*43)
            self.assertEqual(json.loads(request.data)['records'],[RECORD])
            response.read.return_value=b'{"cursor":"next"}'
            self.assertEqual(host.checkpoint(self.config,'test'),'next')
            response.read.return_value=b'{"cursor":42}'
            with self.assertRaises(ValueError):host.checkpoint(self.config,'test')
            response.read.return_value=b'{"message":{"content":"suggested"}}'
            self.assertEqual(host.reason({'ai':'ollama','model':'local'},'text'),'suggested')
            for raw in (b'{}',b'x'*(host.LIMIT+1)):
                response.read.return_value=raw
                with self.assertRaises(ValueError):host.reason({'ai':'ollama','model':'local'},'text')
        for origin in ('https://external.example','http://localhost:11434/path','http://a:b@localhost:11434'):
            with self.assertRaises(ValueError):host.reason({'ai':'ollama','model':'local','ollama_url':origin},'text')
        with patch.object(cb,'invoke',return_value='reasoned') as invoke:
            self.assertEqual(host.reason(self.config,'untrusted'),'reasoned');self.assertIn('Suggestions only',invoke.call_args.args[1])
        with self.assertRaises(ValueError):host.reason({'ai':'off'},'text')
        with self.assertRaises(ValueError):host.NoRedirect().redirect_request(None,None,302,'',{},'https://other')
        self.token.write_text('short')
        with self.assertRaises(ValueError):host.upload(self.config,'test',[])
        self.token.write_text('t'*43)
        with self.assertRaises(ValueError):host.upload(self.config,'test',['x'*host.LIMIT])

    def test_import_git_signal_and_opt_in_microphone_resource_cleanup(self):
        with patch.object(host,'upload',return_value='saved') as upload:
            self.assertEqual(host.import_text(self.config,'text'),'saved')
            self.assertEqual(upload.call_args.args[2][0]['text'],'text')
            with self.assertRaises(ValueError):host.import_text(self.config,'')
            with patch.object(host.subprocess,'run',side_effect=[Mock(stdout=' M a.py\n M b.py\n'),Mock(stdout='abc123 2026-10-17')]):
                signal=json.loads(host.git_signal(self.root));self.assertEqual(signal['tracked_changes'],2)
                self.assertNotIn('a.py',str(signal))
            sound=types.SimpleNamespace(RawInputStream=MagicMock());stream=sound.RawInputStream.return_value.__enter__.return_value
            stream.read.return_value=(b'audio',False)
            recognizer=Mock();recognizer.AcceptWaveform.side_effect=[True,False];recognizer.Result.return_value='{"text":"hello"}';recognizer.FinalResult.return_value='{"text":"world"}'
            vosk=types.SimpleNamespace(Model=Mock(),KaldiRecognizer=Mock(return_value=recognizer))
            with patch.dict(sys.modules,{'sounddevice':sound,'vosk':vosk}):
                self.assertEqual(host.record(self.config,2,str(self.root)),'saved')
                self.assertEqual(upload.call_args.args[2][0]['text'],'hello world')
                sound.RawInputStream.return_value.__exit__.assert_called_once()
                stream.read.return_value=(b'audio',True)
                with self.assertRaises(ValueError):host.record(self.config,1,str(self.root))
            with self.assertRaises(ValueError):host.record(self.config,0,str(self.root))

    def test_cli_dispatch_and_safe_errors(self):
        config=self.root/'host.json';config.write_text(json.dumps(self.config));profile=self.root/'profile.json';profile.write_text(json.dumps(PROFILE));text=self.root/'input.txt';text.write_text('source')
        def invoke(args):
            with patch.object(sys,'argv',['host',*args,'--config',str(config)]),contextlib.redirect_stdout(io.StringIO()),contextlib.redirect_stderr(io.StringIO()):return host.main()
        with patch.object(host,'sync',return_value={}),patch.object(host,'import_text',return_value={}),patch.object(host,'reason',return_value='draft'),patch.object(host,'git_signal',return_value='signal'),patch.object(host,'record',return_value={}):
            for args in (['sync','--profile',str(profile)],['reason','--file',str(text)],['import','--file',str(text)],['git','--repository',str(self.root)],['record','--vosk-model',str(self.root)]):self.assertEqual(invoke(args),0)
            text.write_text('x'*100001);self.assertEqual(invoke(['import','--file',str(text)]),1)
        with patch.object(sys,'argv',['host','import','--config',str(self.root/'missing')]),contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as exc:runpy.run_path(host.__file__,run_name='__main__')
            self.assertEqual(exc.exception.code,1)

    def test_meeting_recording_consumes_consent_before_microphone_and_voice_reads_only(self):
        from app import voice
        opener=MagicMock();response=opener.open.return_value.__enter__.return_value
        with patch.object(host.urllib.request,'build_opener',return_value=opener),patch.object(voice,'capture',return_value='meeting words') as capture,patch.object(host,'import_text',return_value={}) as imported:
            response.read.return_value=b'{"authorized":false}'
            with self.assertRaises(ValueError):host.record(self.config,1,str(self.root),1)
            capture.assert_not_called()
            response.read.return_value=b'{"authorized":true,"provider":"host-meeting-1"}'
            host.record(self.config,1,str(self.root),1)
            self.assertEqual(imported.call_args.args[-1],'meeting-1')
            self.assertEqual(json.loads(opener.open.call_args.args[0].data),{'id':1})
            with patch.object(voice,'speak') as speak:
                response.read.return_value=b'{"notice":"1 match","tasks":[{"title":"Report"}]}'
                capture.return_value='show all tasks'
                self.assertEqual(host.listen(self.config,1,str(self.root),True)['count'],1)
                self.assertEqual(capture.call_args.args[-1],'Athena');speak.assert_called_with('1 match Report')
                self.assertEqual(opener.open.call_args.args[0].get_method(),'GET')
                capture.return_value='';self.assertEqual(host.listen(self.config,1,str(self.root))['status'],'no speech command')
                capture.return_value='x'*241
                with self.assertRaises(ValueError):host.listen(self.config,1,str(self.root))
        config=self.root/'host.json';config.write_text(json.dumps(self.config));text=self.root/'text';text.write_text('speak this')
        with patch.object(host,'listen',return_value={}),patch.object(voice,'speak'),contextlib.redirect_stdout(io.StringIO()):
            for args in (['listen','--vosk-model',str(self.root)],['speak','--file',str(text)]):
                with patch.object(sys,'argv',['host',*args,'--config',str(config)]):self.assertEqual(host.main(),0)

    def test_local_voice_wake_filter_and_speech_engine_cleanup(self):
        from app import voice
        sound=types.SimpleNamespace(RawInputStream=MagicMock());stream=sound.RawInputStream.return_value.__enter__.return_value
        stream.read.return_value=(b'audio',False)
        recognizer=Mock();recognizer.AcceptWaveform.return_value=True;recognizer.Result.return_value='{"text":"Athena show all tasks"}';recognizer.FinalResult.return_value='{"text":""}'
        vosk=types.SimpleNamespace(Model=Mock(),KaldiRecognizer=Mock(return_value=recognizer))
        with patch.dict(sys.modules,{'sounddevice':sound,'vosk':vosk}):
            self.assertEqual(voice.capture(1,str(self.root),'Athena'),'show all tasks')
            self.assertEqual(voice.capture(1,str(self.root),'Other'),'')
            with self.assertRaises(ValueError):voice.capture(0,str(self.root))
        engine=Mock();speech=types.SimpleNamespace(init=Mock(return_value=engine))
        with patch.dict(sys.modules,{'pyttsx3':speech}):
            voice.speak('Hello');engine.say.assert_called_once_with('Hello');engine.stop.assert_called_once()
            engine.runAndWait.side_effect=RuntimeError('device failed')
            with self.assertRaises(RuntimeError):voice.speak('Hello')
            self.assertEqual(engine.stop.call_count,2)
        with self.assertRaises(ValueError):voice.speak('')

    def test_claude_process_timeout_cleanup_on_both_platforms(self):
        process=Mock(pid=1234,returncode=0);process.communicate.return_value=('answer',None)
        with patch.object(cb.subprocess,'Popen',return_value=process),patch.object(cb.platform,'system',return_value='Linux'),patch.object(cb.signal,'SIGKILL',9,create=True):
            self.assertEqual(cb.execute(['claude'],'prompt',self.root,{}),'answer');process.stdout.close.assert_called_once()
            process.returncode=1
            with patch.object(cb.os,'killpg',create=True) as kill:
                with self.assertRaises(subprocess.CalledProcessError):cb.execute(['claude'],'prompt',self.root,{})
                kill.assert_called_once()
            process.returncode=0;process.communicate.side_effect=[subprocess.TimeoutExpired('claude',120),('',None)]
            with patch.object(cb.os,'killpg',side_effect=ProcessLookupError(),create=True):
                with self.assertRaises(subprocess.TimeoutExpired):cb.execute(['claude'],'prompt',self.root,{})
        for failure in (False,True):
            process.communicate.side_effect=[subprocess.TimeoutExpired('claude',120),subprocess.TimeoutExpired('claude',5)]
            with patch.object(cb.subprocess,'Popen',return_value=process),patch.object(cb.platform,'system',return_value='Windows'),patch.object(cb.subprocess,'run',side_effect=OSError('missing') if failure else None) as run:
                with self.assertRaises(subprocess.TimeoutExpired):cb.execute(['claude'],'prompt',self.root,{})
                self.assertEqual(run.call_args.args[0],['taskkill','/PID','1234','/T','/F'])
        self.assertTrue(process.kill.called)
