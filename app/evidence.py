"""Deterministic local evidence ingestion; no network, model calls or task inference."""
import datetime as dt

MAX_BATCH=1000

def text(value, label, limit, required=False):
    if not isinstance(value,str) or len(value)>limit or (required and not value.strip()):
        raise ValueError(f'Invalid {label}.')
    return value

def provider_name(value):
    return text(value,'provider',80,True).strip()

def normalize_record(record):
    if not isinstance(record,dict) or set(record)!={'external_id','text','occurred_at','source_ref'}:
        raise ValueError('Evidence must contain external_id, text, occurred_at and source_ref only.')
    external_id=text(record['external_id'],'external ID',240,True)
    content=text(record['text'],'evidence text',100000,True)
    timestamp=text(record['occurred_at'],'timestamp',100,True)
    source_ref=text(record['source_ref'],'source reference',2000,True)
    parsed=dt.datetime.fromisoformat(timestamp)
    if parsed.tzinfo is None:
        raise ValueError('Evidence timestamp must include a UTC offset.')
    return {'external_id':external_id,'text':content,'occurred_at':parsed.astimezone(dt.timezone.utc).isoformat(),'source_ref':source_ref}

def initialize(connect):
    with connect() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS evidence_records (
        provider TEXT NOT NULL, external_id TEXT NOT NULL, text TEXT NOT NULL,
        occurred_at TEXT NOT NULL, source_ref TEXT NOT NULL,
        PRIMARY KEY(provider, external_id));
        CREATE TABLE IF NOT EXISTS evidence_checkpoints (
        provider TEXT PRIMARY KEY, cursor TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS evidence_sync_log (
        id INTEGER PRIMARY KEY, provider TEXT NOT NULL, added INTEGER NOT NULL,
        changed INTEGER NOT NULL, unchanged INTEGER NOT NULL, happened_at TEXT NOT NULL);''')

def ingest_batch(connect, provider, records, cursor):
    provider=provider_name(provider)
    cursor=text(cursor,'sync cursor',10000)
    if not isinstance(records,list) or len(records)>MAX_BATCH:
        raise ValueError('Evidence batch must be a list of at most 1000 records.')
    normalized=[normalize_record(record) for record in records]
    ids=[record['external_id'] for record in normalized]
    if len(set(ids))!=len(ids):
        raise ValueError('Duplicate external IDs within a batch are ambiguous.')
    counts={'added':0,'changed':0,'unchanged':0}
    happened=dt.datetime.now(dt.timezone.utc).isoformat()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        for record in normalized:
            old=db.execute('SELECT text,occurred_at,source_ref FROM evidence_records WHERE provider=? AND external_id=?',(provider,record['external_id'])).fetchone()
            values=(record['text'],record['occurred_at'],record['source_ref'])
            if old is None:
                counts['added']+=1
            elif tuple(old)==values:
                counts['unchanged']+=1
                continue
            else:
                counts['changed']+=1
            db.execute('''INSERT INTO evidence_records VALUES (?,?,?,?,?)
            ON CONFLICT(provider,external_id) DO UPDATE SET text=excluded.text,
            occurred_at=excluded.occurred_at, source_ref=excluded.source_ref''',
            (provider,record['external_id'],*values))
        db.execute('INSERT INTO evidence_checkpoints VALUES (?,?,?) ON CONFLICT(provider) DO UPDATE SET cursor=excluded.cursor,updated_at=excluded.updated_at',(provider,cursor,happened))
        db.execute('INSERT INTO evidence_sync_log(provider,added,changed,unchanged,happened_at) VALUES (?,?,?,?,?)',(provider,counts['added'],counts['changed'],counts['unchanged'],happened))
    return counts

def checkpoint(connect, provider):
    provider=provider_name(provider)
    with connect() as db:
        row=db.execute('SELECT cursor FROM evidence_checkpoints WHERE provider=?',(provider,)).fetchone()
    return None if row is None else row[0]

def records(connect, provider):
    provider=provider_name(provider)
    with connect() as db:
        rows=db.execute('SELECT external_id,text,occurred_at,source_ref FROM evidence_records WHERE provider=? ORDER BY external_id',(provider,)).fetchall()
    return [dict(zip(('external_id','text','occurred_at','source_ref'),row)) for row in rows]

