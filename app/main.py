"""Local commitment tracker. Python standard library; no external services enabled."""
from contextlib import contextmanager
from contextvars import ContextVar
from app import auth, evidence, review, assistance, meetings
from app.mcp_config import decode_json
import datetime as dt
import html
import hashlib
import hmac
from email.parser import BytesParser
from email.policy import default as email_policy
import json
import os
from pathlib import Path
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse, urlencode
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('ASSISTANT_DATA_DIR', ROOT / 'data'))
STATUSES = ('open', 'in progress', 'waiting', 'blocked', 'completed')
KINDS = ('my promise', 'promise to me', 'request')
INTENTS = ('today', 'waiting', 'all')
TOKEN = secrets.token_urlsafe(32)
SEARCH_KEYS=('q','owner','status','kind','due_scope')
DUE_SCOPES=('','overdue','today','undated','next 7 days')
MAX_BACKUP_BYTES=1024*1024
REQUEST_CSRF = ContextVar("request_csrf", default=TOKEN)

def identity():
    return json.loads((ROOT / 'assistant_identity.json').read_text())

@contextmanager
def connect():
    DATA.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATA / 'tracker.sqlite3')
    db.row_factory = sqlite3.Row
    try:
        with db:
            yield db
    finally:
        db.close()

def initialize():
    with connect() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS tasks (
        id INTEGER PRIMARY KEY, title TEXT NOT NULL, kind TEXT NOT NULL,
        owner TEXT NOT NULL, due TEXT NOT NULL, status TEXT NOT NULL,
        notes TEXT NOT NULL, created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS phrases (phrase TEXT PRIMARY KEY, intent TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, task_id INTEGER,
        event TEXT NOT NULL, happened TEXT NOT NULL);''')
        for phrase, intent in [("what's pending today", 'today'), ('what am i waiting for', 'waiting'), ('show all tasks', 'all')]:
            db.execute('INSERT OR IGNORE INTO phrases VALUES (?,?)', (phrase, intent))
        for key, value in [('preferred_user_name',''),('timezone','Asia/Kolkata')]:
            db.execute('INSERT OR IGNORE INTO preferences VALUES (?,?)', (key,value))
        db.execute('CREATE TABLE IF NOT EXISTS saved_searches (name TEXT PRIMARY KEY,filters TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS restored_backups (digest TEXT PRIMARY KEY,imported TEXT NOT NULL)')
        if 'version' not in {r['name'] for r in db.execute('PRAGMA table_info(tasks)')}:
            db.execute('ALTER TABLE tasks ADD COLUMN version INTEGER NOT NULL DEFAULT 0')
        db.executescript('''CREATE TABLE IF NOT EXISTS reminder_plans (
        task_id INTEGER PRIMARY KEY REFERENCES tasks(id), deadline TEXT NOT NULL,
        urgency TEXT NOT NULL, snoozed_until TEXT NOT NULL DEFAULT '',
        updated TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reminder_log (
        id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, event TEXT NOT NULL,
        happened TEXT NOT NULL);''')

class EditConflict(ValueError):
    pass

def get_task(task_id):
    with connect() as db:
        row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
    if row is None:
        raise ValueError('Task was not found.')
    return dict(row)

def edit_task(task_id, fields, version):
    title = fields.get('title', '').strip()
    kind = fields.get('kind', '')
    due = fields.get('due', '')
    owner, notes = fields.get('owner', ''), fields.get('notes', '')
    if not title or len(title) > 240 or kind not in KINDS or len(owner) > 200 or len(notes) > 10000:
        raise ValueError('Enter a valid title, category, owner and notes within their limits.')
    if due:
        due = dt.date.fromisoformat(due).isoformat()
    values = {'title': title, 'kind': kind, 'owner': owner, 'due': due, 'notes': notes}
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM tasks WHERE id=?', (task_id,)).fetchone()
        if row is None:
            raise ValueError('Task was not found.')
        if row['version'] != version:
            raise EditConflict('This commitment changed while you were editing. Reload its details before saving.')
        if due != row['due'] and db.execute("SELECT 1 FROM sqlite_master WHERE name='reminder_plans' AND type='table'").fetchone():
            if db.execute('SELECT 1 FROM reminder_plans WHERE task_id=?', (task_id,)).fetchone():
                raise ValueError('This task has a reminder deadline. Reschedule the reminder instead of editing its due date.')
        changed = [key for key, value in values.items() if row[key] != value]
        if not changed:
            return
        db.execute('UPDATE tasks SET title=?,kind=?,owner=?,due=?,notes=?,version=version+1 WHERE id=?',
                   (title, kind, owner, due, notes, task_id))
        db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)',
                   (task_id, 'Edited manually: ' + ', '.join(changed), dt.datetime.now(dt.timezone.utc).isoformat()))

def task_timeline(task_id):
    get_task(task_id)
    with connect() as db:
        rows = [dict(r) for r in db.execute('SELECT id,event,happened FROM events WHERE task_id=?', (task_id,))]
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='reminder_log' AND type='table'").fetchone():
            rows += [dict(r) for r in db.execute('SELECT id,event,happened FROM reminder_log WHERE task_id=?', (task_id,))]
    return sorted(rows, key=lambda r: (dt.datetime.fromisoformat(r['happened']), r['id']))

def task_detail(task_id):
    row = get_task(task_id)
    body = f'<input type="hidden" name="id" value="{task_id}"><input type="hidden" name="version" value="{row["version"]}">'
    for key, label, limit in [('title', 'Commitment', 240), ('owner', 'Owner', 200)]:
        body += f'<label>{label}<input name="{key}" value="{esc(row[key])}" maxlength="{limit}" {"required" if key=="title" else ""}></label>'
    body += '<label>Category<select name="kind">' + options(KINDS, row['kind']) + '</select></label>'
    body += '<label>Due date<input type="date" name="due" value="' + esc(row['due']) + '"></label>'
    body += '<label>Evidence / notes<textarea name="notes" rows="5" maxlength="10000">' + esc(row['notes']) + '</textarea></label><button>Save changes</button>'
    history = ''.join('<li><time>' + esc(dt.datetime.fromisoformat(e['happened']).astimezone(ZoneInfo(preferences()['timezone'])).isoformat(timespec='seconds')) + '</time><p>' + esc(e['event']) + '</p></li>' for e in task_timeline(task_id))
    return '<a href="/?view=all">Back to commitments</a><h2>Edit commitment</h2><p>Status: ' + esc(row['status']) + '</p>' + form('/edit', body) + '<h2>Activity timeline</h2><ol>' + history + '</ol>'

def initialize_alerts():
    with connect() as db:
        db.execute("CREATE TABLE IF NOT EXISTS alert_state (task_id INTEGER PRIMARY KEY, deadline TEXT NOT NULL, dismissed INTEGER NOT NULL DEFAULT 0)")
        for key, value in [('snooze_minutes', '10'), ('repeat_minutes', '5')]:
            db.execute('INSERT OR IGNORE INTO preferences VALUES (?,?)', (key, value))


def alert_snapshot(now=None):
    now = now or utc_now()
    initialize_alerts()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        rows = db.execute("SELECT t.id,t.title,t.status,p.deadline,p.snoozed_until FROM tasks t JOIN reminder_plans p ON t.id=p.task_id").fetchall()
        result = []
        for row in rows:
            state = db.execute('SELECT * FROM alert_state WHERE task_id=?', (row['id'],)).fetchone()
            if state is None or state['deadline'] != row['deadline']:
                db.execute('INSERT OR REPLACE INTO alert_state VALUES (?,?,0)', (row['id'], row['deadline']))
                dismissed = False
            else:
                dismissed = bool(state['dismissed'])
            if row['status'] == 'completed' or dismissed or instant(row['deadline']) > now:
                continue
            if row['snoozed_until'] and instant(row['snoozed_until']) > now:
                continue
            result.append(dict(row))
        prefs = dict(db.execute('SELECT key,value FROM preferences'))
    return {'alerts': result, 'snooze_minutes': int(prefs['snooze_minutes']), 'repeat_minutes': int(prefs['repeat_minutes'])}


def alert_action(task_id, deadline, action):
    initialize_alerts()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        plan = db.execute('SELECT deadline FROM reminder_plans WHERE task_id=?', (task_id,)).fetchone()
        if not plan or plan['deadline'] != deadline:
            raise ValueError('Reminder changed; refresh the alert.')
        if action == 'dismiss':
            db.execute('INSERT OR REPLACE INTO alert_state VALUES (?,?,1)', (task_id, deadline))
        elif action == 'snooze':
            minutes = int(db.execute("SELECT value FROM preferences WHERE key='snooze_minutes'").fetchone()[0])
            until = (utc_now() + dt.timedelta(minutes=minutes)).isoformat()
            db.execute('UPDATE reminder_plans SET snoozed_until=? WHERE task_id=?', (until,task_id))
            db.execute('INSERT OR REPLACE INTO alert_state VALUES (?,?,0)', (task_id, deadline))
        else:
            raise ValueError('Unknown alert action.')
        db.execute('INSERT INTO reminder_log(task_id,event,happened) VALUES (?,?,?)', (task_id, 'Desktop alert ' + action, utc_now().isoformat()))


def scheduler(stop):
    while not stop.is_set():
        try:
            alert_snapshot()
        except sqlite3.Error:
            pass  # Next tick retries; no records are marked delivered.
        stop.wait(5)


def utc_now():
    return dt.datetime.now(dt.timezone.utc)

def instant(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError('Timestamp must include a UTC offset.')
    return parsed.astimezone(dt.timezone.utc)

def plan_reminder(task_id, deadline, urgency='normal', now=None):
    if urgency not in ('normal', 'urgent'):
        raise ValueError('Choose normal or urgent urgency.')
    deadline = instant(deadline).isoformat()
    now = now or utc_now()
    with connect() as db:
        if not db.execute('SELECT id FROM tasks WHERE id=?', (task_id,)).fetchone():
            raise ValueError('Task was not found.')
        db.execute('INSERT OR REPLACE INTO reminder_plans VALUES (?,?,?,?,?)',
                   (task_id, deadline, urgency, '', now.isoformat()))
        db.execute('UPDATE tasks SET due=?,version=version+1 WHERE id=?',
                   (instant(deadline).astimezone(ZoneInfo(preferences()['timezone'])).date().isoformat(), task_id))
        db.execute('INSERT INTO reminder_log(task_id,event,happened) VALUES (?,?,?)',
                   (task_id, 'Deadline and urgency set explicitly', now.isoformat()))

def snooze_reminder(task_id, minutes, now=None):
    if not 1 <= minutes <= 1440:
        raise ValueError('Snooze must be between 1 and 1440 minutes.')
    now = now or utc_now()
    until = (now + dt.timedelta(minutes=minutes)).isoformat()
    with connect() as db:
        if db.execute('UPDATE reminder_plans SET snoozed_until=? WHERE task_id=?',
                      (until, task_id)).rowcount != 1:
            raise ValueError('Set a reminder deadline first.')
        db.execute('INSERT INTO reminder_log(task_id,event,happened) VALUES (?,?,?)',
                   (task_id, 'Snoozed until ' + until, now.isoformat()))

def reminders(now=None):
    now = now or utc_now()
    with connect() as db:
        rows = [dict(r) for r in db.execute('''SELECT t.*, p.deadline, p.urgency,
        p.snoozed_until FROM tasks t JOIN reminder_plans p ON t.id=p.task_id
        WHERE t.status != 'completed' ORDER BY p.deadline''')]
    result = []
    for row in rows:
        if row['snoozed_until'] and instant(row['snoozed_until']) > now:
            continue
        remaining = instant(row['deadline']) - now
        lead = dt.timedelta(hours=2 if row['urgency'] == 'urgent' else 24)
        if remaining > lead:
            continue
        level = 'overdue' if remaining <= dt.timedelta(0) else ('due soon' if remaining <= dt.timedelta(hours=1) else 'check-in')
        row['level'] = level
        row['reason'] = 'Based on your saved deadline and urgency; progress has not been inferred.'
        result.append(row)
    return result

def reminder_panel():
    cards = ''
    for row in reminders():
        local = instant(row['deadline']).astimezone(ZoneInfo(preferences()['timezone']))
        cards += '<article><div><span class="status ' + ('blocked' if row['level']=='overdue' else 'waiting') + '">' + esc(row['level']) + '</span><h3>' + esc(row['title']) + '</h3><p>Deadline: ' + esc(local.isoformat(timespec='minutes')) + '</p><p>' + esc(row['reason']) + '</p></div>' + form('/snooze', '<input type="hidden" name="id" value="' + str(row['id']) + '"><label>Snooze minutes<input type="number" name="minutes" min="1" max="1440" value="30" required></label><button>Snooze</button>') + '</article>'
    return '<h2>Reminder inbox</h2>' + (cards or '<p>No reminders due. Set a deadline below to schedule a check-in.</p>')

def preferences():
    with connect() as db:
        return dict(db.execute('SELECT key,value FROM preferences').fetchall())

def today():
    return dt.datetime.now(ZoneInfo(preferences()['timezone'])).date().isoformat()

def tasks(view='all'):
    with connect() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM tasks ORDER BY completed_order, due_order, id DESC'.replace('completed_order', "(status='completed')").replace('due_order', "CASE WHEN due='' THEN '9999-12-31' ELSE due END"))]
    if view == 'today':
        return [r for r in rows if r['status'] != 'completed' and r['due'] and r['due'] <= today()]
    if view == 'waiting':
        return [r for r in rows if r['status'] != 'completed' and (r['kind'] != 'my promise' or r['status'] == 'waiting')]
    return rows

def add_task(fields):
    title = fields.get('title','').strip()
    kind, status = fields.get('kind','my promise'), fields.get('status','open')
    due = fields.get('due','')
    if not title or len(title)>240 or kind not in KINDS or status not in STATUSES:
        raise ValueError('Enter a title and valid task category/status.')
    if due:
        due = dt.date.fromisoformat(due).isoformat()
    with connect() as db:
        cursor = db.execute('INSERT INTO tasks(title,kind,owner,due,status,notes,created) VALUES (?,?,?,?,?,?,?)',
            (title,kind,fields.get('owner','')[:200],due,status,fields.get('notes','')[:10000],dt.datetime.now(dt.timezone.utc).isoformat()))
        db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)',(cursor.lastrowid,'Created manually',dt.datetime.now(dt.timezone.utc).isoformat()))
        return cursor.lastrowid

def set_status(task_id,status):
    if status not in STATUSES:
        raise ValueError('Unknown status.')
    with connect() as db:
        result=db.execute('UPDATE tasks SET status=?,version=version+1 WHERE id=?',(status,task_id))
        if result.rowcount != 1:
            raise ValueError('Task was not found.')
        db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)',(task_id,'Status changed manually to '+status,dt.datetime.now(dt.timezone.utc).isoformat()))

def command(phrase):
    normalized=phrase.strip().lower().rstrip('?!.')
    with connect() as db:
        row=db.execute('SELECT intent FROM phrases WHERE phrase=?',(normalized,)).fetchone()
    if not row:
        return 'Unknown phrase. Add an alias in Settings. Reply and ticket checks require a connected service.', []
    result=tasks(row['intent'])
    return f'{len(result)} matching commitments. Based on your saved tasks.', result

def esc(value):
    return html.escape(str(value), quote=True)

def options(values,selected=''):
    return ''.join(f'<option {"selected" if v==selected else ""}>{esc(v)}</option>' for v in values)

def form(action,body):
    return f'<form method="post" action="{action}"><input type="hidden" name="csrf" value="{REQUEST_CSRF.get()}">{body}</form>'

def render(view='today',notice='',command_rows=None,task_id=None,filters=None,backup_preview=None):
    prefs=preferences(); name=identity()['agent_name']
    rows=(search_tasks(filters) if view=='search' else tasks(view)) if command_rows is None else command_rows
    cards=''
    for r in rows:
        overdue=r['due'] and r['due']<today() and r['status']!='completed'
        cards+=f'''<article><div><span class="category">{esc(r['kind'])} · {esc(r['owner'] or 'Owner unset')}</span>
        <h3>{esc(r['title'])}</h3><a href="/task?id={r['id']}">Edit and view history</a><p>{esc(r['notes'])}</p><span class="due">{('Overdue · ' if overdue else '')+esc(r['due'] or 'No deadline')}</span></div>
        <div class="task-action"><span class="status {esc(r['status'].replace(' ','-'))}">{esc(r['status'])}</span>'''+form('/status',f'<input type="hidden" name="id" value="{r["id"]}"><select aria-label="Task status" name="status">{options(STATUSES,r["status"])}</select><button>Update</button>')+form('/reminder',f'<input type="hidden" name="id" value="{r["id"]}"><label>Deadline with UTC offset<input name="deadline" placeholder="2026-10-14T18:00:00+05:30" required></label><label>Urgency<select name="urgency">{options(("normal","urgent"))}</select></label><button>Set / reschedule reminder</button>')+'</div></article>'
    if not cards:
        cards='<div class="empty">No commitments in this view. Add a task, or use All commitments to see undated work.</div>'
    if view=='search': cards=search_panel(filters or {})+'<h2>'+str(len(rows))+' matching commitments</h2>'+cards
    titles={'meetings':'Meetings','endofday':'End of day','inbox':'Evidence inbox','trust':'Review history','briefing':'Briefing','search':'Search','backup':'Backup','reminders':'Reminders','today':'Today','all':'All commitments','waiting':'Waiting for','settings':'Settings'}
    with connect() as db:
        aliases=list(db.execute('SELECT phrase,intent FROM phrases ORDER BY phrase'))
    settings=form('/settings',f'<label>Call me<input name="preferred_user_name" value="{esc(prefs["preferred_user_name"])}"></label><label>Timezone<input name="timezone" value="{esc(prefs["timezone"])}"></label><button>Save preferences</button>')
    settings+=form('/alert-settings',f'<label>Snooze minutes<input name="snooze_minutes" type="number" min="1" max="1440" value="{esc(prefs.get("snooze_minutes","10"))}" required></label><label>Sound repeat minutes<input name="repeat_minutes" type="number" min="1" max="1440" value="{esc(prefs.get("repeat_minutes","5"))}" required></label><button>Save alert settings</button>')
    settings+='<h3>Command aliases</h3><p>Aliases route to saved task queries. They do not grant service access.</p><ul>'+''.join(f'<li>{esc(r[0])} → {esc(r[1])}</li>' for r in aliases)+'</ul>'
    settings+=form('/phrase','<label>Phrase<input name="phrase" required maxlength="240"></label><label>Action<select name="intent">'+options(INTENTS)+'</select></label><button>Save alias</button>')
    settings+='<h3>Optional capabilities</h3><p>Voice is off by default. Host.cmd listen supports a foreground microphone session, optional --wake, and local speech output. Host.cmd record transcribes a foreground session. Model and MCP configuration lives in the native host connector; run Setup.cmd and Host.cmd. This page does not probe credentials. Audio is off in the web app. Host model calls and foreground microphone recording require explicit commands.</p><p>Rename the assistant in assistant_identity.json; restart to apply. The default wake keyword will use that name when --wake is supplied to the foreground host command.</p>'
    add=form('/tasks','<label>Commitment<input name="title" required maxlength="240" placeholder="What needs to happen?"></label><div class="pair"><label>Category<select name="kind">'+options(KINDS)+'</select></label><label>Owner<input name="owner" placeholder="You or someone else"></label></div><div class="pair"><label>Due date<input type="date" name="due"></label><label>Status<select name="status">'+options(STATUSES)+'</select></label></div><label>Evidence / notes<textarea name="notes" rows="3" placeholder="Paste the source or context"></textarea></label><button>Add commitment</button>')
    command_form = form('/command','<label>Command<input name="phrase" placeholder="What\'s pending today?" required></label><button>Run command</button>')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Project {esc(name)}</title>
    <style>
    :root{{color-scheme:light;--ink:#20343e;--muted:#526671;--accent:#166459;--line:#d8e0de}}*{{box-sizing:border-box}}body{{margin:0;background:#f4f5ef;color:var(--ink);font:16px 'Aptos','Noto Sans',sans-serif}}header{{padding:24px 5%;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center}}.brand{{font:700 26px 'Palatino Linotype',serif;letter-spacing:-.6px}}.mode{{font-size:13px;color:var(--accent)}}nav{{padding:20px 5%;display:flex;gap:12px;flex-wrap:wrap}}a{{color:var(--ink)}}nav a{{text-decoration:none;padding:10px 18px;border-radius:6px}}nav a.active{{background:var(--ink);color:white}}main{{max-width:1400px;margin:auto;padding:20px 5% 60px}}.eyebrow{{text-transform:uppercase;letter-spacing:2px;color:var(--accent);font-size:12px}}h1{{font:500 46px 'Palatino Linotype',serif;margin:12px 0}}h2{{font-size:21px}}h3{{margin:8px 0;font-size:19px}}p{{color:var(--muted);line-height:1.6;overflow-wrap:anywhere}}.layout{{display:grid;grid-template-columns:minmax(0,2fr) minmax(280px,1fr);gap:28px}}.panel{{background:white;border:1px solid var(--line);border-radius:10px;padding:24px}}article{{display:flex;justify-content:space-between;gap:20px;padding:24px 0;border-bottom:1px solid var(--line)}}article p{{white-space:pre-wrap}}.category,.due{{font-size:13px;color:var(--muted)}}.task-action{{min-width:145px}}.status{{display:inline-block;border-radius:4px;background:#edf1ee;padding:6px 10px;font-size:12px}}.waiting{{background:#fff0ca;color:#725112}}.blocked{{background:#fae0dc;color:#8c3323}}.completed{{background:#dceee0;color:#205e34}}.in-progress{{background:#dceaf6;color:#285375}}label{{display:block;margin:16px 0 6px;font-size:13px}}input,select,textarea{{width:100%;margin-top:7px;border:1px solid #b4c4c1;border-radius:5px;padding:11px;font:inherit;background:white;color:var(--ink)}}button{{background:var(--accent);border:0;border-radius:5px;color:white;padding:12px 18px;margin-top:14px;font:inherit;cursor:pointer}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}.notice{{padding:14px;background:#e3ede6;margin-bottom:20px;border-radius:6px}}.empty{{padding:40px 0;color:var(--muted)}}:focus-visible{{outline:3px solid #b26328;outline-offset:3px}}footer{{padding-top:25px;font-size:12px;color:var(--muted)}}@media(max-width:850px){{.layout{{grid-template-columns:1fr}}h1{{font-size:36px}}article{{flex-direction:column}}header{{gap:15px}}}}
    </style><header><div class="brand">{esc(name)}<span class="mode"> / personal workspace</span></div><div class="mode">Local tracker · voice off</div></header><nav>'''+''.join(f'<a class="{"active" if view==v else ""}" href="/?view={v}">{label}</a>' for v,label in titles.items())+f'''</nav><main><div class="eyebrow">Project {esc(name)} / first working build</div><h1>{esc(titles.get(view,'Commitments'))}</h1><p>{esc(('Hello, '+prefs['preferred_user_name']+'. ') if prefs['preferred_user_name'] else '')}Keep promises visible. Close them when delivery is confirmed.</p>{f'<div class="notice" role="status">{esc(notice)}</div>' if notice else ''}<div class="layout"><section class="panel">{meeting_panel() if view=='meetings' else eod_panel() if view=='endofday' else evidence_panel() if view=='inbox' else trust_panel() if view=='trust' else briefing_panel() if view=='briefing' else backup_panel(backup_preview) if view=='backup' else task_detail(task_id) if task_id is not None else settings if view=='settings' else reminder_panel() if view=='reminders' else cards}</section><aside class="panel"><h2>Quick capture</h2>{add}<h2>Ask your tracker</h2>{command_form}<p>Today includes overdue tasks and tasks due today. Undated tasks remain in All commitments.</p></aside></div><footer>{form("/logout","<button>Sign out</button>")}Persistent local storage · manual status changes · no automatic messages or recording. Typography uses installed fonts; bundled design fonts remain a release task.</footer></main></html>'''


def daily_briefing(now=None):
    zone = preferences()['timezone']
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError('Briefing time must include a timezone.')
    local_day = now.astimezone(ZoneInfo(zone)).date().isoformat()
    rows = tasks('all')
    active = [r for r in rows if r['status'] != 'completed']
    groups = {key: [] for key in ('overdue', 'due_today', 'blocked', 'waiting', 'undated', 'upcoming')}
    for row in active:
        item = {key: row[key] for key in ('id', 'title', 'owner', 'kind', 'due', 'status')}
        if row['due'] and row['due'] < local_day:
            groups['overdue'].append(dict(item, reason='Saved due date is before today.'))
        elif row['due'] == local_day:
            groups['due_today'].append(dict(item, reason='Saved due date is today.'))
        elif row['due']:
            groups['upcoming'].append(dict(item, reason='Saved due date is after today.'))
        else:
            groups['undated'].append(dict(item, reason='No due date has been saved.'))
        if row['status'] == 'blocked':
            groups['blocked'].append(dict(item, reason='You marked this commitment blocked.'))
        if row['kind'] != 'my promise' or row['status'] == 'waiting':
            groups['waiting'].append(dict(item, reason='This is a request, a promise to you, or marked waiting. A reply has not been checked.'))
    return {'date': local_day, 'timezone': zone, 'generated_at': now.astimezone(dt.timezone.utc).isoformat(),
            'active_count': len(active), 'completed_count': len(rows)-len(active), 'groups': groups,
            'source': 'Saved local commitments only. Groups can overlap; active count counts each task once.'}

def briefing_panel():
    briefing = daily_briefing()
    labels = {'overdue':'Overdue', 'due_today':'Due today', 'blocked':'Blocked work',
              'waiting':'Waiting for others', 'undated':'Needs a deadline', 'upcoming':'Upcoming'}
    result = '<h2>Your daily briefing</h2><p>' + esc(briefing['date']) + ' · ' + esc(briefing['timezone']) + '</p>'
    result += '<p><strong>' + str(briefing['active_count']) + ' active commitments</strong> · ' + str(briefing['completed_count']) + ' currently completed</p>'
    result += '<p>' + esc(briefing['source']) + '</p><a href="/briefing.json">Open briefing as JSON</a>'
    if not briefing['active_count']:
        return result + '<p>No active commitments in your tracker.</p>'
    for key, label in labels.items():
        rows = briefing['groups'][key]
        result += '<h3>' + label + ' · ' + str(len(rows)) + '</h3>'
        if not rows:
            result += '<p>No commitments in this group.</p>'
        for row in rows:
            result += '<article><div><h3>' + esc(row['title']) + '</h3><p>' + esc(row['owner'] or 'Owner unset') + ' · ' + esc(row['status']) + ' · ' + esc(row['due'] or 'No deadline') + '</p><p>' + esc(row['reason']) + '</p></div></article>'
    return result + '<p>Review unresolved items before signing off. Update status only when delivery is confirmed.</p>'


def search_filters(fields):
    result = {key: fields.get(key, 'active' if key=='status' else '') for key in SEARCH_KEYS}
    if any(not isinstance(value,str) for value in result.values()):
        raise ValueError('Search values must be text.')
    result['q'], result['owner'] = result['q'].strip(), result['owner'].strip()
    if len(result['q']) > 240 or len(result['owner']) > 200:
        raise ValueError('Search text or owner is too long.')
    if result['status'] not in ('','active') + STATUSES or result['kind'] not in ('',) + KINDS or result['due_scope'] not in DUE_SCOPES:
        raise ValueError('Choose a valid status, category and due-date filter.')
    return result

def search_tasks(fields=None, local_day=None):
    filters = search_filters(fields or {})
    day = dt.date.fromisoformat(local_day or today())
    query, owner = filters['q'].casefold(), filters['owner'].casefold()
    result = []
    for row in tasks('all'):
        if query and not any(query in row[key].casefold() for key in ('title','owner','notes')):
            continue
        if owner and owner not in row['owner'].casefold():
            continue
        if filters['status'] == 'active' and row['status'] == 'completed':
            continue
        if filters['status'] not in ('','active') and row['status'] != filters['status']:
            continue
        if filters['kind'] and row['kind'] != filters['kind']:
            continue
        due = dt.date.fromisoformat(row['due']) if row['due'] else None
        scope = filters['due_scope']
        if scope == 'overdue' and (row['status']=='completed' or due is None or due >= day):
            continue
        if scope == 'today' and due != day:
            continue
        if scope == 'undated' and due is not None:
            continue
        if scope == 'next 7 days' and (due is None or not day < due <= day + dt.timedelta(days=7)):
            continue
        result.append(row)
    return result

def saved_searches():
    with connect() as db:
        return [r['name'] for r in db.execute('SELECT name FROM saved_searches ORDER BY name COLLATE NOCASE')]

def save_search(name, fields):
    name = name.strip()
    if not name or len(name) > 80:
        raise ValueError('Saved view name must contain 1–80 characters.')
    filters = search_filters(fields)
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        exists = db.execute('SELECT 1 FROM saved_searches WHERE name=?',(name,)).fetchone()
        if not exists and db.execute('SELECT count(*) FROM saved_searches').fetchone()[0] >= 20:
            raise ValueError('Keep up to 20 saved views. Delete one before adding another.')
        db.execute('INSERT INTO saved_searches VALUES (?,?) ON CONFLICT(name) DO UPDATE SET filters=excluded.filters', (name,json.dumps(filters)))

def load_search(name):
    with connect() as db:
        row = db.execute('SELECT filters FROM saved_searches WHERE name=?',(name,)).fetchone()
    if not row:
        raise ValueError('Saved view was not found.')
    return search_filters(json.loads(row['filters']))

def delete_search(name):
    with connect() as db:
        if db.execute('DELETE FROM saved_searches WHERE name=?',(name,)).rowcount != 1:
            raise ValueError('Saved view was not found.')

def search_panel(fields):
    filters = search_filters(fields)
    body = '<form method="get" action="/"><input type="hidden" name="view" value="search">'
    body += '<label>Search title, owner or notes<input name="q" maxlength="240" value="' + esc(filters['q']) + '"></label>'
    body += '<label>Owner contains<input name="owner" maxlength="200" value="' + esc(filters['owner']) + '"></label>'
    for key, label, values in [('status','Status',('','active')+STATUSES),('kind','Category',('',)+KINDS),('due_scope','Due date',DUE_SCOPES)]:
        body += '<label>' + label + '<select name="' + key + '">' + ''.join('<option value="' + esc(value) + '" ' + ('selected' if value==filters[key] else '') + '>' + esc(value or 'All') + '</option>' for value in values) + '</select></label>'
    body += '<button>Search</button> <a href="/?view=search">Reset filters</a></form><p>Search matches literal text. Active excludes completed work; All includes it. Next 7 days means tomorrow through the seventh day in your configured timezone.</p>'
    hidden = ''.join('<input type="hidden" name="' + key + '" value="' + esc(filters[key]) + '">' for key in SEARCH_KEYS)
    body += form('/saved-search',hidden + '<label>Saved view name<input name="name" maxlength="80" required></label><button>Save / update view</button>')
    body += '<h3>Saved views</h3><p>Saving an existing name replaces its filters. Views store filters, so results stay current.</p>'
    for name in saved_searches():
        body += '<p><a href="/?' + esc(urlencode({'view':'search','saved':name})) + '">' + esc(name) + '</a></p>'
        body += form('/delete-search','<input type="hidden" name="name" value="' + esc(name) + '"><button>Delete view: ' + esc(name) + '</button>')
    return body


def backup_snapshot():
    with connect() as db:
        db.execute('BEGIN')
        rows = [dict(r) for r in db.execute('SELECT id,title,kind,owner,due,status,notes,created FROM tasks ORDER BY id')]
        events = [dict(r) for r in db.execute('SELECT task_id,event,happened FROM events ORDER BY id')]
    return {'format': 'local-commitments', 'version': 1, 'tasks': rows, 'events': events}

def validate_backup(raw):
    if len(raw.encode('utf-8')) > MAX_BACKUP_BYTES:
        raise ValueError('Backup exceeds the 1 MiB import limit.')
    try:
        payload = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise ValueError('Backup must be valid JSON.') from exc
    if not isinstance(payload, dict) or set(payload) != {'format','version','tasks','events'} or payload['format'] != 'local-commitments' or type(payload['version']) is not int or payload['version'] != 1:
        raise ValueError('Unsupported backup format or version.')
    if not isinstance(payload['tasks'], list) or not isinstance(payload['events'], list) or len(payload['tasks']) > 1000 or len(payload['events']) > 10000:
        raise ValueError('Backup exceeds the record limits or has invalid lists.')
    ids = set()
    for task in payload['tasks']:
        if not isinstance(task,dict) or set(task) != {'id','title','kind','owner','due','status','notes','created'}:
            raise ValueError('Invalid task fields.')
        if type(task['id']) is not int or task['id'] < 1 or task['id'] in ids:
            raise ValueError('Task IDs must be unique positive integers.')
        ids.add(task['id'])
        if any(not isinstance(task[key],str) for key in ('title','kind','owner','due','status','notes','created')):
            raise ValueError('Task values must be text.')
        if not task['title'].strip() or len(task['title']) > 240 or len(task['owner']) > 200 or len(task['notes']) > 10000 or task['kind'] not in KINDS or task['status'] not in STATUSES:
            raise ValueError('Invalid task content or limits.')
        if task['due']:
            task['due'] = dt.date.fromisoformat(task['due']).isoformat()
        task['created'] = backup_timestamp(task['created'])
    for event in payload['events']:
        if not isinstance(event,dict) or set(event) != {'task_id','event','happened'} or type(event['task_id']) is not int or event['task_id'] not in ids or not isinstance(event['event'],str) or not event['event'] or len(event['event']) > 10000 or not isinstance(event['happened'],str):
            raise ValueError('Invalid task history or orphaned event.')
        event['happened'] = backup_timestamp(event['happened'])
    return payload

def backup_timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError('Backup timestamps require timezone offsets.')
    return parsed.astimezone(dt.timezone.utc).isoformat()

def backup_text(payload):
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',',':'))

def restore_signature(raw):
    return hmac.new(TOKEN.encode(), raw.encode(), hashlib.sha256).hexdigest()

def restore_backup(raw, signature):
    if not isinstance(signature,str) or len(signature) != 64 or any(c not in '0123456789abcdef' for c in signature):
        raise ValueError('Invalid restore signature. Preview the backup again.')
    if not hmac.compare_digest(restore_signature(raw), signature):
        raise ValueError('Restore preview expired or changed. Preview the backup again.')
    payload = validate_backup(raw)
    digest = hashlib.sha256(backup_text(payload).encode()).hexdigest()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    with connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT 1 FROM restored_backups WHERE digest=?', (digest,)).fetchone():
            raise ValueError('This exact backup has already been restored.')
        mapping = {}
        for task in payload['tasks']:
            cursor = db.execute('INSERT INTO tasks(title,kind,owner,due,status,notes,created) VALUES (?,?,?,?,?,?,?)', tuple(task[key] for key in ('title','kind','owner','due','status','notes','created')))
            mapping[task['id']] = cursor.lastrowid
        for event in payload['events']:
            db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)', (mapping[event['task_id']],event['event'],event['happened']))
        for task_id in mapping.values():
            db.execute('INSERT INTO events(task_id,event,happened) VALUES (?,?,?)', (task_id,'Restored from task backup',now))
        db.execute('INSERT INTO restored_backups VALUES (?,?)', (digest,now))
    return len(mapping)

def backup_panel(preview=None):
    body = '<h2>Task backup and restore</h2><p>Backups contain commitments, owners, notes, saved status, dates and task history. Store them somewhere you trust.</p><a href="/backup.json">Download task backup</a><p>Restore adds tasks with new IDs and preserves existing work. Only an identical previously imported backup is blocked; overlapping backups may contain duplicate tasks.</p><p>Settings, assistant identity, credentials, reminder schedules and reminder history are outside this task backup.</p>'
    if preview is None:
        return body + '<form method="post" action="/restore-preview" enctype="multipart/form-data"><input type="hidden" name="csrf" value="' + REQUEST_CSRF.get() + '"><label>Task backup JSON<input type="file" name="backup" accept=".json,application/json" required></label><button>Preview restore</button></form><p>Limit: 1 MiB, 1,000 tasks and 10,000 history entries.</p>'
    raw = backup_text(preview)
    body += '<h3>Review before restoring</h3><p>' + str(len(preview['tasks'])) + ' tasks and ' + str(len(preview['events'])) + ' history entries will be added.</p><ul>'
    body += ''.join('<li>' + esc(t['title']) + ' · ' + esc(t['status']) + ' · ' + esc(t['due'] or 'No deadline') + '</li>' for t in preview['tasks'][:20])
    body += '</ul>' + ('<p>Showing the first 20 tasks.</p>' if len(preview['tasks']) > 20 else '')
    return body + form('/restore', '<input type="hidden" name="backup" value="' + esc(raw) + '"><input type="hidden" name="signature" value="' + restore_signature(raw) + '"><button>Confirm: add these tasks</button>') + '<p><a href="/?view=backup">Cancel</a></p>'

def request_fields(headers, raw):
    content_type = headers.get('Content-Type', '')
    if content_type.lower().startswith('multipart/form-data'):
        message = BytesParser(policy=email_policy).parsebytes(('Content-Type: ' + content_type + '\r\nMIME-Version: 1.0\r\n\r\n').encode() + raw)
        if not message.is_multipart():
            raise ValueError('Invalid upload form.')
        fields = {}
        for part in message.iter_parts():
            name = part.get_param('name', header='content-disposition')
            if name not in ('csrf','backup') or name in fields:
                raise ValueError('Invalid or duplicate upload field.')
            fields[name] = (part.get_payload(decode=True) or b'').decode('utf-8')
        return fields
    return {k:v[0] for k,v in parse_qs(raw.decode(),keep_blank_values=True).items()}

def meeting_panel():
    body='<h2>Meeting records</h2><p>Scheduled and ad hoc meetings use separate records. Nothing records automatically. Ignored prompts do nothing. Obtain participants’ consent before recording.</p>'
    body+=form('/meeting','<label>Meeting title<input name="title" maxlength="240" required></label><label>Start with UTC offset<input name="start" required placeholder="2026-10-17T14:00:00+05:30"></label><label>End with UTC offset<input name="end" required></label><label>Agenda / minutes<textarea name="notes" maxlength="10000"></textarea></label><button>Add meeting</button>')
    for row in meetings.listing(connect):
        body+='<article><div><h3>'+esc(row['title'])+'</h3><p>'+esc(row['start'])+' to '+esc(row['end'])+'</p><p>'+esc(row['notes'])+'</p><p>Overlaps meeting IDs: '+esc(', '.join(map(str,row['overlaps'])) or 'none')+'</p>'
        body+=form('/meeting-consent','<input type="hidden" name="id" value="'+str(row['id'])+'"><button>Authorize one foreground microphone recording</button>')
        body+='<p>After authorizing, run Host.cmd record --meeting '+str(row['id'])+' --seconds 300 --vosk-model PATH on your host within five minutes. This authorization is single use. Close the host command or press Ctrl+C to stop; no automatic restart. Imports and confirmed tasks appear in the evidence inbox.</p>'
        for record in row['transcripts']:body+='<h4>Local transcript</h4><pre style="white-space:pre-wrap">'+esc(record['text'])+'</pre>'
        body+='</div></article>'
    return body

def eod_panel():
    report=assistance.end_of_day(connect,preferences()['timezone'],utc_now())
    body='<h2>End of day · '+esc(report['date'])+'</h2><p>'+esc(report['basis'])+'</p>'
    for key,label in [('completed_today','Completed today'),('still_open','Due work still open'),('undated','Needs a confirmed deadline')]:
        body+='<h3>'+label+'</h3><ul>'+''.join('<li>'+esc(row['title'])+'</li>' for row in report[key])+'</ul>'
    return body

def evidence_panel():
    body='<h2>Review incoming evidence</h2><p>Connector results and AI suggestions never create tasks automatically. Confirm the title, owner and date, or dismiss. AI suggestions can be wrong; verify the original source.</p>'
    for row in review.inbox(connect):
        proposed=assistance.suggestion(row,preferences()['timezone'])
        hidden=''.join('<input type="hidden" name="'+key+'" value="'+esc(row[key])+'">' for key in ('provider','external_id','digest'))
        body+='<article><div><h3>'+esc(row['provider'])+'</h3><p>'+esc(row['occurred_at'])+' · '+esc(row['source_ref'])+'</p><pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+esc(row['text'])+'</pre>'
        body+='<p>'+esc(proposed['reason'])+' '+esc(' '.join(proposed['questions']))+' Suggested date: '+esc(proposed['due'] or 'unknown')+' · Category: '+esc(proposed['kind'] or 'unknown')+'</p>'
        body+=form('/review',hidden+'<input type="hidden" name="decision" value="create"><label>Confirmed commitment<input name="title" maxlength="240" required></label><label>Owner (leave blank when unknown)<input name="owner" maxlength="200"></label><label>Category<select name="kind">'+options(KINDS,'request')+'</select></label><label>Confirmed due date (optional)<input type="date" name="due"></label><button>Create task from evidence</button>')
        body+=form('/review',hidden+'<input type="hidden" name="decision" value="dismiss"><button>Dismiss this evidence version</button>')+'</div></article>'
    return body+'<p>Up to 100 unreviewed records shown, newest first. Updated evidence appears again. Local text imports use the host connector.</p>'

def trust_panel():
    body='<h2>Evidence decisions</h2><p>Latest 100 confirmations and dismissals. Task history records manual status and edits. AI output remains a suggestion until you confirm it.</p>'
    for row in review.history(connect):
        body+='<p>'+esc(row['happened'])+' · '+esc(row['provider'])+' / '+esc(row['external_id'])+' · '+esc(row['decision'])+' · Evidence SHA256 '+esc(row['digest'])+'<details><summary>Original evidence</summary><pre style="white-space:pre-wrap">'+esc(row['original_text'] or 'Source version predates archiving')+'</pre></details>'+(' · Task '+str(row['task_id']) if row['task_id'] else '')+'</p>'
    return body

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def safe_request(self):
        host=self.headers.get('Host','')
        allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
        return host in getattr(self.server,'allowed_hosts',allowed)
    def send(self,status,content,kind='text/html; charset=utf-8',headers=()):
        data=content.encode(); self.send_response(status)
        if urlparse(self.path).path=='/backup.json' and status==200:self.send_header('Content-Disposition','attachment; filename=task-backup.json')
        self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store')
        for key,value in headers: self.send_header(key,value)
        self.end_headers(); self.wfile.write(data)
    def redirect(self,path):
        self.send(303,'Continue',headers=[('Location',path)])
    def authorize(self,method):
        REQUEST_CSRF.set(TOKEN)
        gate=getattr(self.server,'access',None)
        try:
            return gate is None or gate.authorize(self,method,TOKEN,REQUEST_CSRF)
        except sqlite3.Error:
            self.send(503,'Authentication storage is unavailable. Try again later.')
            return False
    def host_request(self,method):
        path=DATA/'host.token'
        try:
            token=path.read_text().strip() if path.exists() else ''
            if len(token)<32 or not secrets.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+token).encode()):
                return self.send(401,'Host pairing required')
            evidence.initialize(connect)
            if method=='GET' and urlparse(self.path).path=='/host/query':
                phrase=parse_qs(urlparse(self.path).query).get('phrase',[''])[0]
                if len(phrase)>240:raise ValueError('Query too long.')
                notice,rows=command(phrase)
                return self.send(200,json.dumps({'notice':notice,'tasks':[dict(id=row['id'],title=row['title']) for row in rows[:100]]}),'application/json')
            if method=='GET' and urlparse(self.path).path=='/host/checkpoint':
                provider=parse_qs(urlparse(self.path).query).get('provider',[''])[0]
                return self.send(200,json.dumps({'cursor':evidence.checkpoint(connect,provider) or ''}),'application/json')
            if method=='POST' and self.path=='/host/meeting-start':
                size=int(self.headers.get('Content-Length','0'))
                if not 0<size<1000:return self.send(413,'Consent request size rejected')
                value=decode_json(self.rfile.read(size))
                if not isinstance(value,dict) or set(value)!={'id'} or type(value['id']) is not int:raise ValueError('Invalid meeting ID.')
                return self.send(200,json.dumps(meetings.consume_consent(connect,value['id'])),'application/json')
            if method!='POST' or self.path!='/host/ingest':return self.send(404,'Not found')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=2*1024*1024:return self.send(413,'Batch size rejected')
            value=decode_json(self.rfile.read(size))
            if not isinstance(value,dict) or set(value) not in ({'provider','records','cursor'},{'provider','records','cursor','expected_cursor'}):raise ValueError('Invalid batch.')
            result=evidence.ingest_batch(connect,value['provider'],value['records'],value['cursor'],value.get('expected_cursor'))
            return self.send(200,json.dumps(result),'application/json')
        except (ValueError,UnicodeError):self.send(400,'Invalid host evidence batch')
        except (OSError,sqlite3.Error):self.send(503,'Host storage unavailable')
    def do_GET(self):
        if not self.safe_request(): return self.send(403,'Invalid host')
        if urlparse(self.path).path.startswith('/host/'):
            return self.host_request('GET')
        if not self.authorize('GET'): return
        url=urlparse(self.path)
        if url.path=='/briefing.json': return self.send(200,json.dumps(daily_briefing()),'application/json')
        if url.path=='/backup.json':
            raw=backup_text(backup_snapshot())
            try: validate_backup(raw)
            except ValueError as exc: return self.send(413,render('backup',str(exc)))
            return self.send(200,raw,'application/json')
        if url.path=='/alerts': return self.send(200,json.dumps(alert_snapshot()),'application/json')
        if url.path=='/companion-token': return self.send(200,json.dumps({'csrf':REQUEST_CSRF.get()}),'application/json')
        if url.path=='/health': return self.send(200,'{"status":"ok"}','application/json')
        if url.path=='/task':
            try: return self.send(200,render('all',task_id=int(parse_qs(url.query).get('id',[''])[0])))
            except (ValueError,KeyError): return self.send(404,'Task was not found.')
        if url.path!='/': return self.send(404,'Not found')
        view=parse_qs(url.query).get('view',['today'])[0]
        if view not in ('today','all','waiting','settings','reminders','briefing','search','backup','inbox','trust','meetings','endofday'): view='today'
        try:
            fields={k:v[0] for k,v in parse_qs(url.query,keep_blank_values=True).items()}
            filters=load_search(fields['saved']) if view=='search' and fields.get('saved') else search_filters(fields) if view=='search' else None
            self.send(200,render(view,filters=filters))
        except (ValueError,KeyError): self.send(400,render('all','Invalid search or missing saved view.'))
    def do_POST(self):
        if not self.safe_request(): return self.send(403,'Invalid host')
        if urlparse(self.path).path.startswith('/host/'):
            return self.host_request('POST')
        if not self.authorize('POST'): return
        try:
            size=int(self.headers.get('Content-Length','0'))
            limit=12*MAX_BACKUP_BYTES if self.path in ('/restore-preview','/restore') else 20000
            if not 0<size<limit: return self.send(413,'Request size rejected')
            fields=request_fields(self.headers,self.rfile.read(size))
            if not secrets.compare_digest(fields.get('csrf','').encode(),REQUEST_CSRF.get().encode()): return self.send(403,'Invalid form token')
            if self.path=='/alert-action': alert_action(int(fields['id']),fields['deadline'],fields['action'])
            elif self.path=='/alert-settings':
                values={key:int(fields[key]) for key in ('snooze_minutes','repeat_minutes')}
                if any(not 1<=v<=1440 for v in values.values()): raise ValueError('Choose 1–1440 minutes.')
                initialize_alerts()
                with connect() as db:
                    for key,value in values.items(): db.execute('UPDATE preferences SET value=? WHERE key=?',(str(value),key))
            elif self.path=='/saved-search':
                save_search(fields['name'],fields)
                return self.redirect('/?'+urlencode({'view':'search','saved':fields['name'].strip()}))
            elif self.path=='/delete-search':
                delete_search(fields['name']); return self.redirect('/?view=search')
            elif self.path=='/restore-preview': return self.send(200,render('backup',backup_preview=validate_backup(fields['backup'])))
            elif self.path=='/restore':
                count=restore_backup(fields['backup'],fields['signature'])
                return self.send(200,render('backup',f'Restored {count} tasks. Existing work was preserved.'))
            elif self.path=='/meeting': meetings.create(connect,fields); return self.redirect('/?view=meetings')
            elif self.path=='/meeting-consent': meetings.consent(connect,int(fields['id'])); return self.redirect('/?view=meetings')
            elif self.path=='/review': review.decide(connect,fields); return self.redirect('/?view=inbox')
            elif self.path=='/tasks': add_task(fields)
            elif self.path=='/status': set_status(int(fields['id']),fields['status'])
            elif self.path=='/edit':
                task_id=int(fields['id'])
                edit_task(task_id,fields,int(fields['version']))
                self.send_response(303); self.send_header('Location',f'/task?id={task_id}'); self.end_headers(); return
            elif self.path=='/reminder': plan_reminder(int(fields['id']),fields['deadline'],fields.get('urgency','normal'))
            elif self.path=='/snooze': snooze_reminder(int(fields['id']),int(fields['minutes']))
            elif self.path=='/settings':
                ZoneInfo(fields['timezone'])
                with connect() as db:
                    for key in ('preferred_user_name','timezone'):
                        db.execute('UPDATE preferences SET value=? WHERE key=?',(fields[key][:200],key))
            elif self.path=='/phrase':
                phrase=fields['phrase'].strip().lower().rstrip('?!.')
                if not phrase or len(phrase)>240 or fields['intent'] not in INTENTS: raise ValueError('Invalid phrase or intent.')
                with connect() as db: db.execute('INSERT OR REPLACE INTO phrases VALUES (?,?)',(phrase,fields['intent']))
            elif self.path=='/command':
                notice,rows=command(fields['phrase']); return self.send(200,render('all',notice,rows))
            else: return self.send(404,'Not found')
            self.send_response(303); self.send_header('Location','/?view=all'); self.end_headers()
        except EditConflict as error: self.send(409,render('all',str(error)))
        except (ValueError,KeyError,UnicodeError) as error: self.send(400,render('all',str(error)))
        except sqlite3.Error:self.send(503,'Local storage unavailable; no restore was committed.')
    def log_message(self,*args): pass

def create_access(port):
    store=auth.AuthStore(connect)
    if not store.configured():
        raise SystemExit('Create an owner first: python -m app.manage_owner --username YOUR_NAME')
    origin=auth.public_origin(os.environ.get('ASSISTANT_PUBLIC_ORIGIN',f'http://127.0.0.1:{port}'))
    path=DATA/'companion.token'
    token=path.read_text().strip() if path.exists() else ''
    if token and (len(token)<32 or not token.isascii() or any(c.isspace() for c in token)):
        raise ValueError('Invalid companion token file. Re-pair the Windows companion.')
    return auth.AccessGate(store,origin,token,identity()['agent_name'])

def run():
    initialize()
    initialize_alerts()
    port=int(os.environ.get('ASSISTANT_PORT','49173'))
    if port in (3000,8000,5678,8765): raise SystemExit('Choose an uncommon port.')
    gate=create_access(port)
    bind=os.environ.get('ASSISTANT_BIND','127.0.0.1')
    try: server=ThreadingHTTPServer((bind,port),Handler)
    except OSError as exc: raise SystemExit(f'Port {port} unavailable; set ASSISTANT_PORT to another free port. {exc}')
    server.access=gate
    server.allowed_hosts={urlparse(gate.origin).netloc,f'127.0.0.1:{port}',f'localhost:{port}'}
    print(f'Project {identity()["agent_name"]}: {gate.origin}',flush=True)
    stop=threading.Event()
    worker=threading.Thread(target=scheduler,args=(stop,),daemon=True)
    worker.start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop.set(); worker.join(timeout=10); server.server_close()

if __name__=='__main__': run()


