"""Evidence inbox: explicit human confirmation, atomic task creation and provenance."""
import datetime as dt
from app import evidence

def initialize(connect):
    evidence.initialize(connect)
    with connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS evidence_reviews (
        id INTEGER PRIMARY KEY,provider TEXT NOT NULL,external_id TEXT NOT NULL,
        digest TEXT NOT NULL,decision TEXT NOT NULL,task_id INTEGER,happened TEXT NOT NULL,
        UNIQUE(provider,external_id,digest))''')

def digest(row):
    return evidence.source_digest(row)

def inbox(connect):
    initialize(connect)
    with connect() as db:
        rows=[dict(r) for r in db.execute('SELECT * FROM evidence_records ORDER BY occurred_at DESC,provider,external_id')]
        reviewed={(r[0],r[1],r[2]) for r in db.execute('SELECT provider,external_id,digest FROM evidence_reviews')}
    return [dict(row,digest=digest(row)) for row in rows if (row['provider'],row['external_id'],digest(row)) not in reviewed][:100]

def decide(connect,fields):
    initialize(connect)
    action=fields['decision']
    if action not in ('create','dismiss'):raise ValueError('Choose create or dismiss.')
    now=dt.datetime.now(dt.timezone.utc).isoformat()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT * FROM evidence_records WHERE provider=? AND external_id=?',(fields['provider'],fields['external_id'])).fetchone()
        if not row or digest(row)!=fields['digest']:raise ValueError('Evidence changed; reload the inbox before confirming.')
        if db.execute('SELECT 1 FROM evidence_reviews WHERE provider=? AND external_id=? AND digest=?',(fields['provider'],fields['external_id'],fields['digest'])).fetchone():raise ValueError('This evidence version was already reviewed.')
        task_id=None
        if action=='create':
            title=evidence.text(fields.get('title'),'title',240,True).strip()
            owner=evidence.text(fields.get('owner',''),'owner',200)
            kind=fields.get('kind','request')
            if kind not in ('my promise','promise to me','request'):raise ValueError('Choose a valid category.')
            due=fields.get('due','')
            if due:due=dt.date.fromisoformat(due).isoformat()
            notes='Confirmed from '+row['provider']+' / '+row['external_id']+'\nSource: '+row['source_ref']+'\nEvidence: '+row['text'][:6500]
            task_id=db.execute('INSERT INTO tasks(title,kind,owner,due,status,notes,created) VALUES (?,?,?,?,?,?,?)',(title,kind,owner,due,'open',notes,now)).lastrowid
            db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)',(task_id,'Owner confirmed evidence '+fields['digest'],now))
        db.execute('INSERT INTO evidence_reviews(provider,external_id,digest,decision,task_id,happened) VALUES (?,?,?,?,?,?)',(fields['provider'],fields['external_id'],fields['digest'],action,task_id,now))
    return task_id

def history(connect):
    initialize(connect)
    with connect() as db:return [dict(r) for r in db.execute('''SELECT r.*,v.text AS original_text,v.source_ref FROM evidence_reviews r LEFT JOIN evidence_versions v ON r.provider=v.provider AND r.external_id=v.external_id AND r.digest=v.digest ORDER BY r.id DESC LIMIT 100''')]
