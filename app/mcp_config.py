"""Read an explicitly selected Claude Code MCP entry without executing config helpers."""
import json
import os
from pathlib import Path
import re

MAX_CONFIG=1024*1024
SAFE_ENV=('PATH','SystemRoot','WINDIR','COMSPEC','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TMP','TEMP','LANG','LC_ALL')

def reject_constant(value):
    raise ValueError('Non-finite numbers are not supported in JSON.')

def decode_json(value):
    value=value.decode('utf-8-sig') if isinstance(value,bytes) else value
    depth=0;quoted=False;escaped=False
    for character in value:
        if quoted:
            if escaped:escaped=False
            elif character=='\\':escaped=True
            elif character=='"':quoted=False
        elif character=='"':quoted=True
        elif character in '[{':
            depth+=1
            if depth>64:raise ValueError('JSON exceeds the supported nesting depth.')
        elif character in ']}':depth-=1
    try:return json.loads(value,parse_constant=reject_constant)
    except RecursionError:raise ValueError('JSON exceeds the supported nesting depth.') from None

def read_json(path):
    with Path(path).open('rb') as file:
        raw=file.read(MAX_CONFIG+1)
    if len(raw)>MAX_CONFIG:
        raise ValueError('Configuration exceeds 1 MiB.')
    value=decode_json(raw)
    if not isinstance(value,dict):
        raise ValueError('Configuration must be a JSON object.')
    return value

def server_entries(path,project=None):
    data=read_json(path)
    if project is not None:
        projects=data.get('projects')
        if not isinstance(projects,dict) or project not in projects:
            raise ValueError('Selected MCP project scope was not found or is malformed.')
        data=projects[project]
    entries=data.get('mcpServers',{}) if isinstance(data,dict) else None
    if not isinstance(entries,dict) or any(not isinstance(value,dict) for value in entries.values()):
        raise ValueError('Invalid mcpServers configuration.')
    return entries

def expand(value,environment):
    if not isinstance(value,str) or '\x00' in value:
        raise ValueError('MCP command, argument and environment values must be text without NUL.')
    def replacement(match):
        name,default=match.group(1),match.group(2)
        result=environment.get(name,default)
        if not isinstance(result,str) or not result:
            raise ValueError('A referenced MCP environment variable is missing or empty.')
        return result
    return re.sub(r'\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}',replacement,value)

def load_server(path,name,project=None,environment=None):
    environment=os.environ if environment is None else environment
    entry=server_entries(path,project).get(name)
    if entry is None:
        raise ValueError('Selected MCP server was not found in that configuration scope.')
    if entry.get('type','stdio')!='stdio' or 'url' in entry:
        raise ValueError('This adapter supports stdio only. HTTP/SSE/OAuth servers need a separate adapter.')
    if set(entry)-{'type','command','args','env','cwd'}:
        raise ValueError('Unsupported MCP entry fields; no helper or plugin code was executed.')
    command=expand(entry.get('command'),environment)
    args=entry.get('args',[]);env=entry.get('env',{})
    if not command.strip() or not isinstance(args,list) or not isinstance(env,dict) or any(not isinstance(key,str) or not key or '=' in key or '\x00' in key for key in env):
        raise ValueError('Invalid stdio command, argument list or environment.')
    inherited={key:value for key,value in environment.items() if key in SAFE_ENV}
    inherited.update({key:expand(value,environment) for key,value in env.items()})
    cwd=expand(entry.get('cwd',str(Path(path).resolve().parent)),environment)
    if not Path(cwd).is_absolute():
        cwd=str(Path(path).resolve().parent/cwd)
    return {'command':[command]+[expand(arg,environment) for arg in args], 'env':inherited, 'cwd':cwd}
