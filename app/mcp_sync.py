"""One reviewed read tool, explicit result mapping, and atomic evidence ingestion."""
from contextlib import contextmanager
import secrets
import time
from app import evidence
from app.mcp_config import decode_json

FIELDS={'external_id','text','occurred_at','source_ref'}

def path_value(value,path):
    for key in path:
        if not isinstance(value,dict) or key not in value:
            raise ValueError('Configured evidence field path was not found in the tool result.')
        value=value[key]
    return value

def validate_profile(profile):
    required={'provider','tool','approved_read_tools','arguments','records_path','field_paths'}
    if not isinstance(profile,dict) or not required<=set(profile) or set(profile)-required-{'cursor_argument','next_cursor_path'}:
        raise ValueError('Invalid sync profile fields.')
    evidence.provider_name(profile['provider'])
    approved=profile['approved_read_tools']
    if not isinstance(approved,list) or not approved or any(not isinstance(name,str) or not 1<=len(name)<=128 for name in approved) or not isinstance(profile['tool'],str) or profile['tool'] not in approved or not isinstance(profile['arguments'],dict):
        raise ValueError('Choose an explicitly approved read tool and object arguments.')
    if not isinstance(profile['field_paths'],dict) or set(profile['field_paths'])!=FIELDS:
        raise ValueError('Map all four evidence fields explicitly.')
    paths=[profile['records_path'],*profile['field_paths'].values()]
    if 'next_cursor_path' in profile:paths.append(profile['next_cursor_path'])
    if any(not isinstance(path,list) or len(path)>16 or any(not isinstance(key,str) or len(key)>240 for key in path) for path in paths):
        raise ValueError('Field paths must be lists of at most 16 object keys.')
    if 'cursor_argument' in profile and (not isinstance(profile['cursor_argument'],str) or not profile['cursor_argument']):
        raise ValueError('Cursor argument must be a non-empty tool argument name.')
    if ('cursor_argument' in profile)!=('next_cursor_path' in profile):
        raise ValueError('Configure both cursor argument and next-cursor path, or neither.')
    return profile

def map_result(result,profile):
    payload=result.get('structuredContent')
    if payload is None:
        content=result.get('content')
        if not isinstance(content,list) or len(content)!=1 or not isinstance(content[0],dict) or content[0].get('type')!='text' or not isinstance(content[0].get('text'),str):
            raise ValueError('Sync needs structuredContent or one JSON text block.')
        payload=decode_json(content[0]['text'])
    items=path_value(payload,profile['records_path'])
    if not isinstance(items,list) or len(items)>evidence.MAX_BATCH:
        raise ValueError('Tool batch must contain at most 1000 records; no records were truncated.')
    records=[evidence.normalize_record({key:path_value(item,path) for key,path in profile['field_paths'].items()}) for item in items]
    cursor=path_value(payload,profile['next_cursor_path']) if 'next_cursor_path' in profile else None
    if cursor is not None:evidence.text(cursor,'sync cursor',10000)
    elif 'next_cursor_path' in profile:cursor=''
    return records,cursor

@contextmanager
def sync_lease(connect,provider):
    owner=secrets.token_hex(16);now=time.time()
    with connect() as db:
        db.execute('CREATE TABLE IF NOT EXISTS mcp_sync_leases (provider TEXT PRIMARY KEY,owner TEXT NOT NULL,expires REAL NOT NULL)')
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT expires FROM mcp_sync_leases WHERE provider=?',(provider,)).fetchone()
        if row and row[0]>now:raise ValueError('Another sync for this provider is running. Retry after it finishes.')
        db.execute('INSERT OR REPLACE INTO mcp_sync_leases VALUES (?,?,?)',(provider,owner,now+600))
    try:yield
    finally:
        with connect() as db:db.execute('DELETE FROM mcp_sync_leases WHERE provider=? AND owner=?',(provider,owner))

def sync_once(connect,client_factory,profile):
    profile=validate_profile(profile)
    provider=evidence.provider_name(profile['provider'])
    evidence.initialize(connect)
    with sync_lease(connect,provider):
        cursor=evidence.checkpoint(connect,provider)
        arguments=dict(profile['arguments'])
        if cursor and 'cursor_argument' in profile:arguments[profile['cursor_argument']]=cursor
        with client_factory() as client:
            result=client.call_read_tool(profile['tool'],arguments,profile['approved_read_tools'])
        records,next_cursor=map_result(result,profile)
        checkpoint=(cursor or '') if next_cursor is None else next_cursor
        return evidence.ingest_batch(connect,provider,records,checkpoint)
