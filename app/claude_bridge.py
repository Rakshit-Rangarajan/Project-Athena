"""Vertex-only Claude Code runner. One exact MCP call; captured output, never model paraphrase."""
import json
import os
import signal
from pathlib import Path
import re
import shutil
import platform
import subprocess
import sys
import tempfile
from app.mcp_config import decode_json, SAFE_ENV

MIN_VERSION=(2,1,295)

def vertex_environment(config):
    for key in ('project','region','model'):
        value=config.get(key)
        if not isinstance(value,str) or not value.strip() or len(value)>240 or any(c.isspace() for c in value):
            raise ValueError('Configure a Vertex project, region and pinned model.')
    env={key:value for key,value in os.environ.items() if key in SAFE_ENV or key in ('GOOGLE_APPLICATION_CREDENTIALS','CLOUDSDK_CONFIG','CLAUDE_CODE_GIT_BASH_PATH','HTTPS_PROXY','HTTP_PROXY','NO_PROXY','SSL_CERT_FILE','NODE_EXTRA_CA_CERTS')}
    env.update(CLAUDE_CODE_USE_VERTEX='1',ANTHROPIC_VERTEX_PROJECT_ID=config['project'],CLOUD_ML_REGION=config['region'],ANTHROPIC_MODEL=config['model'],CLAUDE_CODE_DISABLE_MODEL_ACCESS_FALLBACK='1',DISABLE_AUTOUPDATER='1',CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC='1')
    return env

def check_version(executable):
    if platform.system()=='Windows' and Path(shutil.which(executable) or executable).suffix.lower() in ('.cmd','.bat'):
        raise ValueError('Install the native Claude Code executable; batch wrappers are not supported.')
    result=subprocess.run([executable,'--version'],capture_output=True,text=True,timeout=15,check=True)
    match=re.search(r'\b(\d+)\.(\d+)\.(\d+)\b',result.stdout)
    if not match or tuple(map(int,match.groups()))<MIN_VERSION:
        raise ValueError('Claude Code 2.1.295 or newer is required for fail-closed hooks.')

def execute(command,prompt,root,env):
    process=subprocess.Popen(command,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,encoding='utf-8',cwd=root,env=env,start_new_session=platform.system()!='Windows',creationflags=getattr(subprocess,'CREATE_NEW_PROCESS_GROUP',0) if platform.system()=='Windows' else 0)
    try:
        output,_=process.communicate(prompt,timeout=120)
        if process.returncode:raise subprocess.CalledProcessError(process.returncode,command)
        return output
    except BaseException:
        if platform.system()=='Windows':
            try:subprocess.run(['taskkill','/PID',str(process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,check=False)
            except (OSError,subprocess.SubprocessError):process.kill()
        else:
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
        try:process.communicate(timeout=5)
        except subprocess.TimeoutExpired:process.kill()
        raise
    finally:
        for stream in (process.stdin,process.stdout):
            if stream:stream.close()

def invoke(config,prompt,server=None,tool=None,arguments=None):
    env=vertex_environment(config)
    executable=config.get('claude','claude')
    check_version(executable)
    if not isinstance(prompt,str) or not 1<=len(prompt)<=100000:
        raise ValueError('Prompt must contain 1–100000 characters.')
    if server is not None and (not isinstance(server,dict) or not isinstance(tool,str) or not re.fullmatch(r'mcp__[A-Za-z0-9_-]+__[A-Za-z0-9_-]+',tool) or not isinstance(arguments,dict)):
        raise ValueError('Select one exact MCP tool and object arguments.')
    with tempfile.TemporaryDirectory(prefix='athena-claude-') as directory:
        root=Path(directory)
        policy={'tool':tool,'arguments':arguments}
        (root/'policy.json').write_text(json.dumps(policy),encoding='utf-8')
        (root/'mcp.json').write_text(json.dumps({'mcpServers':server or {}}),encoding='utf-8')
        hook={'type':'command','command':sys.executable,'args':[str(Path(__file__).with_name('tool_guard.py')),str(root)],'onFailure':'block','timeout':10}
        settings={'hooks':{event:[{'matcher':'','hooks':[hook]}] for event in ('PreToolUse','PostToolUse')},'permissions':{'defaultMode':'dontAsk'},'disableAllHooks':False}
        (root/'settings.json').write_text(json.dumps(settings),encoding='utf-8')
        command=[executable,'--restricted','-p','--output-format','json','--model',config['model'],'--tools','','--strict-mcp-config','--mcp-config',str(root/'mcp.json'),'--settings',str(root/'settings.json'),'--permission-mode','dontAsk','--max-turns','4','--no-session-persistence']
        command+=['--allowedTools',tool] if tool else ['--disallowedTools','mcp__*']
        output=execute(command,prompt,root,env)
        if len(output.encode())>2*1024*1024:
            raise ValueError('Claude response exceeds the 2 MiB limit.')
        envelope=decode_json(output)
        if not isinstance(envelope,dict) or envelope.get('is_error'):
            raise ValueError('Claude did not complete the requested operation.')
        if tool:
            capture=root/'response.json'
            if not capture.exists():raise ValueError('The approved tool did not return a captured result.')
            response=decode_json(capture.read_bytes())
            if not isinstance(response,dict) or response.get('isError'):raise ValueError('MCP tool failed or returned an unsupported response.')
            return response
        answer=envelope.get('result')
        if not isinstance(answer,str) or not answer.strip():raise ValueError('Claude returned no text.')
        return answer
