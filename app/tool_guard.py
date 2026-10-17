"""Claude hook: deny every operation except one exact operator-selected MCP call."""
import json
from pathlib import Path
import sys

LIMIT=2*1024*1024

def guard(root,event):
    policy=json.loads((root/'policy.json').read_text(encoding='utf-8'))
    exact=bool(policy['tool']) and event.get('tool_name')==policy['tool'] and event.get('tool_input')==policy['arguments']
    if event.get('hook_event_name')=='PreToolUse':
        allowed=False
        if exact:
            try:
                with (root/'claimed').open('x') as file:file.write(event['tool_use_id'])
                allowed=True
            except FileExistsError:pass
        return {'hookSpecificOutput':{'hookEventName':'PreToolUse','permissionDecision':'allow' if allowed else 'deny','permissionDecisionReason':'Only one exact operator-approved read call is permitted.'}}
    if event.get('hook_event_name')=='PostToolUse' and exact and (root/'claimed').read_text()==event.get('tool_use_id'):
        raw=json.dumps(event['tool_response'],allow_nan=False)
        if len(raw.encode())>LIMIT:raise ValueError('Tool response exceeds limit.')
        with (root/'response.json').open('x',encoding='utf-8') as file:file.write(raw)
    return {}

def main():
    try:
        raw=sys.stdin.read(LIMIT+1)
        if len(raw)>LIMIT:raise ValueError('Hook input exceeds limit.')
        result=guard(Path(sys.argv[1]),json.loads(raw))
        print(json.dumps(result))
        return 0
    except (ValueError,OSError,KeyError,TypeError,IndexError):
        print('Athena policy rejected the operation.',file=sys.stderr)
        return 2

if __name__=='__main__':raise SystemExit(main())
