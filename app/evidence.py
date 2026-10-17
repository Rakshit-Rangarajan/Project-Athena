"""Deterministic local evidence ingestion; no network, model calls or task inference."""
import datetime as dt
import hashlib
import json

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

def source_digest(record):
    return hashlib.sha256(json.dumps([record['text'],record['source_ref'],record['occurred_at']],ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def initialize(connect):
    with connect() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS evidence_versions (provider TEXT NOT NULL,external_id TEXT NOT NULL,digest TEXT NOT NULL,text TEXT NOT NULL,occurred_at TEXT NOT NULL,source_ref TEXT NOT NULL,archived_at TEXT NOT NULL,PRIMARY KEY(provider,external_id,digest));
        CREATE TABLE IF NOT EXISTS evidence_records (
        provider TEXT NOT NULL, external_id TEXT NOT NULL, text TEXT NOT NULL,
        occurred_at TEXT NOT NULL, source_ref TEXT NOT NULL,
        PRIMARY KEY(provider, external_id));
        CREATE TABLE IF NOT EXISTS evidence_checkpoints (
        provider TEXT PRIMARY KEY, cursor TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS evidence_sync_log (
        id INTEGER PRIMARY KEY, provider TEXT NOT NULL, added INTEGER NOT NULL,
        changed INTEGER NOT NULL, unchanged INTEGER NOT NULL, happened_at TEXT NOT NULL);''')

        for row in db.execute('''SELECT r.* FROM evidence_records r WHERE NOT EXISTS (SELECT 1 FROM evidence_versions v WHERE v.provider=r.provider AND v.external_id=r.external_id AND v.text=r.text AND v.occurred_at=r.occurred_at AND v.source_ref=r.source_ref)''').fetchall():
            record=dict(zip(('provider','external_id','text','occurred_at','source_ref'),row))
            db.execute('INSERT OR IGNORE INTO evidence_versions VALUES (?,?,?,?,?,?,?)',(record['provider'],record['external_id'],source_digest(record),record['text'],record['occurred_at'],record['source_ref'],dt.datetime.now(dt.timezone.utc).isoformat()))

def ingest_batch(connect, provider, records, cursor, expected_cursor=None):
    provider=provider_name(provider)
    cursor=text(cursor,'sync cursor',10000)
    if not isinstance(records,list) or len(records)>MAX_BATCH:
        raise ValueError('Evidence batch must be a list of at most 1000 records.')
    normalized=[normalize_record(record) for record in records]
    ids=[record['external_id'] for record in normalized]
    if len(set(ids))!=len(ids):
        raise ValueError('Duplicate external IDs within a batch are ambiguous.')
    if expected_cursor is not None:text(expected_cursor,'expected cursor',10000)
    counts={'added':0,'changed':0,'unchanged':0}
    happened=dt.datetime.now(dt.timezone.utc).isoformat()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if expected_cursor is not None:
            current=db.execute('SELECT cursor FROM evidence_checkpoints WHERE provider=?',(provider,)).fetchone()
            if (current[0] if current else '')!=expected_cursor:raise ValueError('Checkpoint changed during sync; retry from the latest cursor.')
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
            if old is not None:
                previous={'text':old[0],'occurred_at':old[1],'source_ref':old[2]}
                db.execute('INSERT OR IGNORE INTO evidence_versions VALUES (?,?,?,?,?,?,?)',(provider,record['external_id'],source_digest(previous),*tuple(previous[key] for key in ('text','occurred_at','source_ref')),happened))
            db.execute('INSERT OR IGNORE INTO evidence_versions VALUES (?,?,?,?,?,?,?)',(provider,record['external_id'],source_digest(record),record['text'],record['occurred_at'],record['source_ref'],happened))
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

