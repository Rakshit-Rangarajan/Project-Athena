"""No-network protocol harness; not a real Claude client or model."""
import json
from pathlib import Path
import subprocess
import sys

if '--version' in sys.argv:
    print('2.1.295 (local test harness)')
    raise SystemExit(0)
root=Path.cwd()
settings=json.loads((root/'settings.json').read_text())
policy=json.loads((root/'policy.json').read_text())
assert '--restricted' in sys.argv and '--strict-mcp-config' in sys.argv
assert sys.argv[sys.argv.index('--tools')+1]==''
assert settings['hooks']['PreToolUse'][0]['hooks'][0]['onFailure']=='block'
sys.stdin.read()
if policy['tool']:
    event={'hook_event_name':'PreToolUse','tool_name':policy['tool'],'tool_input':policy['arguments'],'tool_use_id':'call-1'}
    hook=settings['hooks']['PreToolUse'][0]['hooks'][0]
    command=[hook['command'],*hook['args']]
    verdict=subprocess.run(command,input=json.dumps(event),capture_output=True,text=True,check=True)
    assert json.loads(verdict.stdout)['hookSpecificOutput']['permissionDecision']=='allow'
    denied=subprocess.run(command,input=json.dumps(event),capture_output=True,text=True,check=True)
    assert json.loads(denied.stdout)['hookSpecificOutput']['permissionDecision']=='deny'
    response={'structuredContent':{'items':[{'id':'1','body':'Please send report','at':'2026-10-17T12:00:00Z','url':'source:1'}]}}
    event.update(hook_event_name='PostToolUse',tool_response=response)
    subprocess.run(command,input=json.dumps(event),capture_output=True,text=True,check=True)
print(json.dumps({'result':'Model text must never be used as a raw MCP result.'}))
