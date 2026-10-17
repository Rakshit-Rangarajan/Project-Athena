"""Separate meeting records and short-lived, single-use foreground recording consent."""
import datetime as dt
import time
from app import evidence

def initialize(connect):
    evidence.initialize(connect)
    with connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS meetings (
        id INTEGER PRIMARY KEY,title TEXT NOT NULL,start TEXT NOT NULL,end TEXT NOT NULL,
        notes TEXT NOT NULL,consent_until REAL NOT NULL DEFAULT 0)''')

def create(connect,fields):
    initialize(connect)
    title=evidence.text(fields.get('title'),'meeting title',240,True)
    start=dt.datetime.fromisoformat(fields['start']);end=dt.datetime.fromisoformat(fields['end'])
    if start.tzinfo is None or end.tzinfo is None or end<=start or end-start>dt.timedelta(days=1):raise ValueError('Choose offset-aware start/end times, end after start, within one day.')
    with connect() as db:
        return db.execute('INSERT INTO meetings(title,start,end,notes) VALUES (?,?,?,?)',(title,start.astimezone(dt.timezone.utc).isoformat(),end.astimezone(dt.timezone.utc).isoformat(),evidence.text(fields.get('notes',''),'meeting notes',10000))).lastrowid

def consent(connect,meeting_id,now=None):
    initialize(connect)
    with connect() as db:
        if db.execute('UPDATE meetings SET consent_until=? WHERE id=?',((time.time() if now is None else now)+300,meeting_id)).rowcount!=1:raise ValueError('Meeting was not found.')

def consume_consent(connect,meeting_id,now=None):
    initialize(connect)
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row=db.execute('SELECT consent_until FROM meetings WHERE id=?',(meeting_id,)).fetchone()
        if not row or row[0]<=(time.time() if now is None else now):raise ValueError('Open the meeting page and authorize one recording within the last five minutes.')
        db.execute('UPDATE meetings SET consent_until=0 WHERE id=?',(meeting_id,))
    return {'authorized':True,'provider':'host-meeting-'+str(meeting_id)}

def listing(connect):
    initialize(connect)
    with connect() as db:rows=[dict(r) for r in db.execute('SELECT * FROM meetings ORDER BY start DESC LIMIT 100')]
    for row in rows:
        row['transcripts']=evidence.records(connect,'host-meeting-'+str(row['id']))
        row['overlaps']=[other['id'] for other in rows if other['id']!=row['id'] and other['start']<row['end'] and row['start']<other['end']]
    return rows
