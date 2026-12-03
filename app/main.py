"""Commitment tracker and compatibility server."""
from collections import namedtuple
from contextlib import contextmanager
import datetime as dt
import html
import json
import os
from pathlib import Path
import secrets
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from app import office

DATA = Path(os.environ.get('ASSISTANT_DATA_DIR', ROOT / 'data'))
STATUSES = ('open', 'in progress', 'waiting', 'blocked', 'completed')
KINDS = ('my promise', 'promise to me', 'request')
INTENTS = ('today', 'waiting', 'all')
TOKEN = secrets.token_urlsafe(32)
HTML = 'text/html; charset=utf-8'
JSON = 'application/json'
SECURITY_HEADERS = {
    'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; "
                               "connect-src 'self'; media-src 'self'; form-action 'self'; frame-ancestors 'none'",
    'X-Content-Type-Options': 'nosniff',
    'Cache-Control': 'no-store',
    'Referrer-Policy': 'same-origin',
}
Reply = namedtuple('Reply', 'status content kind location', defaults=('', HTML, None))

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
        if 'version' not in {r['name'] for r in db.execute('PRAGMA table_info(tasks)')}:
            db.execute('ALTER TABLE tasks ADD COLUMN version INTEGER NOT NULL DEFAULT 0')
        db.executescript('''CREATE TABLE IF NOT EXISTS reminder_plans (
        task_id INTEGER PRIMARY KEY REFERENCES tasks(id), deadline TEXT NOT NULL,
        urgency TEXT NOT NULL, snoozed_until TEXT NOT NULL DEFAULT '',
        updated TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS reminder_log (
        id INTEGER PRIMARY KEY, task_id INTEGER NOT NULL, event TEXT NOT NULL,
        happened TEXT NOT NULL);''')
        office.initialize(db)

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
    return f'<form method="post" action="{action}"><input type="hidden" name="csrf" value="{TOKEN}">{body}</form>'

def render(view='today',notice='',command_rows=None,task_id=None,workspace=None,navigation=False):
    prefs=preferences(); name=identity()['agent_name']
    rows=tasks(view) if command_rows is None else command_rows
    cards=''
    deadline_input = ('<label>Local deadline<input type="datetime-local" name="deadline" required></label>'
                      if navigation else '<label>Deadline with UTC offset<input name="deadline" '
                      'placeholder="2026-10-14T18:00:00+05:30" required></label>')
    for r in rows:
        overdue=r['due'] and r['due']<today() and r['status']!='completed'
        cards+=f'''<article><div><span class="category">{esc(r['kind'])} · {esc(r['owner'] or 'Owner unset')}</span>
        <h3>{esc(r['title'])}</h3><a href="/task?id={r['id']}">Edit and view history</a><p>{esc(r['notes'])}</p><span class="due">{('Overdue · ' if overdue else '')+esc(r['due'] or 'No deadline')}</span></div>
        <div class="task-action"><span class="status {esc(r['status'].replace(' ','-'))}">{esc(r['status'])}</span>'''+form('/status',f'<input type="hidden" name="id" value="{r["id"]}"><select aria-label="Task status" name="status">{options(STATUSES,r["status"])}</select><button>Update</button>')+form('/reminder',f'<input type="hidden" name="id" value="{r["id"]}">{deadline_input}<label>Urgency<select name="urgency">{options(("normal","urgent"))}</select></label><button>Set / reschedule reminder</button>')+'</div></article>'
    if not cards:
        cards='<div class="empty">No commitments in this view. Add a task, or use All commitments to see undated work.</div>'
    titles={'reminders':'Reminders','today':'Today','all':'All commitments','waiting':'Waiting for','settings':'Settings'}
    with connect() as db:
        aliases=list(db.execute('SELECT phrase,intent FROM phrases ORDER BY phrase'))
    settings=form('/settings',f'<label>Call me<input name="preferred_user_name" value="{esc(prefs["preferred_user_name"])}"></label><label>Timezone<input name="timezone" value="{esc(prefs["timezone"])}"></label><button>Save preferences</button>')
    settings+=form('/alert-settings',f'<label>Snooze minutes<input name="snooze_minutes" type="number" min="1" max="1440" value="{esc(prefs.get("snooze_minutes","10"))}" required></label><label>Sound repeat minutes<input name="repeat_minutes" type="number" min="1" max="1440" value="{esc(prefs.get("repeat_minutes","5"))}" required></label><button>Save alert settings</button>')
    settings+='<h3>Command aliases</h3><p>Aliases route to saved task queries. They do not grant service access.</p><ul>'+''.join(f'<li>{esc(r[0])} → {esc(r[1])}</li>' for r in aliases)+'</ul>'
    settings+=form('/phrase','<label>Phrase<input name="phrase" required maxlength="240"></label><label>Action<select name="intent">'+options(INTENTS)+'</select></label><button>Save alias</button>')
    settings+='<p>Rename the assistant in assistant_identity.json and restart to apply.</p>'
    if navigation:
        settings += '<h3>Workspace export</h3>' + form('/workspace/export', '<button>Download workspace JSON</button>')
    add=form('/tasks','<label>Commitment<input id="capture-title" name="title" required maxlength="240" placeholder="What needs to happen?"></label><div class="pair"><label>Category<select name="kind">'+options(KINDS)+'</select></label><label>Owner<input name="owner" placeholder="You or someone else"></label></div><div class="pair"><label>Due date<input type="date" name="due"></label><label>Status<select name="status">'+options(STATUSES)+'</select></label></div><label>Evidence / notes<textarea name="notes" rows="3" placeholder="Paste the source or context"></textarea></label><button>Add commitment</button>')
    command_form = form('/command','<label>Command<input name="phrase" placeholder="What\'s pending today?" required></label><button>Run command</button>')
    if navigation:
        command_form += ('<form action="/search" method="get"><label>Search title, owner or notes'
                         '<input id="commitment-search" name="q" maxlength="240"></label>'
                         '<div class="pair"><label>Category<select name="kind"><option value="">Any</option>'
                         + options(KINDS) + '</select></label><label>Status<select name="status">'
                         '<option value="">Any</option>' + options(STATUSES) +
                         '</select></label></div><button>Search</button></form>')
    links = [(v, label, '/?view=' + v) for v, label in titles.items()]
    if navigation:
        links = [('office','Office','/office'), *links,
                 ('goals','Goals','/goals'), ('calendar','Calendar','/calendar'),
                 ('activity','Activity','/activity'), ('voice','Voice','/voice')]
    nav = ''.join(f'<a class="{"active" if view == v else ""}" href="{url}">{label}</a>'
                  for v, label, url in links)
    title = titles.get(view, 'Commitments') if workspace is None else workspace[0]
    panel = (workspace[1] if workspace is not None else task_detail(task_id) if task_id is not None
             else settings if view == 'settings' else reminder_panel() if view == 'reminders' else cards)
    palette = ('<button type="button" id="open-palette" aria-keyshortcuts="Control+k">Commands</button>'
               '<dialog id="palette"><label>Find a command<input id="palette-search" type="search"></label>'
               '<ul id="palette-results"></ul><form method="dialog"><button>Close</button></form></dialog>'
               '<script defer src="/assets/palette.js"></script>') if navigation else ''
    greeting = f'Hello, {prefs["preferred_user_name"]}.' if prefs['preferred_user_name'] else ''
    feedback = f'<div class="notice" role="status">{esc(notice)}</div>' if notice else ''
    overview = (f'<aside class="panel office-overview" aria-label="Office overview">{workspace[2]}</aside>'
                if workspace is not None and len(workspace) > 2 else '')
    layout = 'layout office-layout' if overview else 'layout'
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Project {esc(name)}</title>
    <style>
    :root{{color-scheme:light;--ink:#20343e;--muted:#526671;--accent:#166459;--line:#d8e0de}}*{{box-sizing:border-box}}body{{margin:0;background:#f4f5ef;color:var(--ink);font:16px 'Aptos','Noto Sans',sans-serif}}header{{padding:24px 5%;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center}}.brand{{font:700 26px 'Palatino Linotype',serif;letter-spacing:-.6px}}.mode{{font-size:13px;color:var(--accent)}}nav{{padding:20px 5%;display:flex;gap:12px;flex-wrap:wrap}}a{{color:var(--ink)}}nav a{{text-decoration:none;padding:10px 18px;border-radius:6px}}nav a.active{{background:var(--ink);color:white}}main{{max-width:1400px;margin:auto;padding:20px 5% 60px}}.eyebrow{{text-transform:uppercase;letter-spacing:2px;color:var(--accent);font-size:12px}}h1{{font:500 46px 'Palatino Linotype',serif;margin:12px 0}}h2{{font-size:21px}}h3{{margin:8px 0;font-size:19px}}p{{color:var(--muted);line-height:1.6;overflow-wrap:anywhere}}.layout{{display:grid;grid-template-columns:minmax(0,2fr) minmax(280px,1fr);gap:28px}}.panel{{background:white;border:1px solid var(--line);border-radius:10px;padding:24px}}article{{display:flex;justify-content:space-between;gap:20px;padding:24px 0;border-bottom:1px solid var(--line)}}article p{{white-space:pre-wrap}}.category,.due{{font-size:13px;color:var(--muted)}}.task-action{{min-width:145px}}.status{{display:inline-block;border-radius:4px;background:#edf1ee;padding:6px 10px;font-size:12px}}.waiting{{background:#fff0ca;color:#725112}}.blocked{{background:#fae0dc;color:#8c3323}}.completed{{background:#dceee0;color:#205e34}}.in-progress{{background:#dceaf6;color:#285375}}label{{display:block;margin:16px 0 6px;font-size:13px}}input,select,textarea{{width:100%;margin-top:7px;border:1px solid #b4c4c1;border-radius:5px;padding:11px;font:inherit;background:white;color:var(--ink)}}button{{background:var(--accent);border:0;border-radius:5px;color:white;padding:12px 18px;margin-top:14px;font:inherit;cursor:pointer}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}.notice{{padding:14px;background:#e3ede6;margin-bottom:20px;border-radius:6px}}.empty{{padding:40px 0;color:var(--muted)}}:focus-visible{{outline:3px solid #b26328;outline-offset:3px}}footer{{padding-top:25px;font-size:12px;color:var(--muted)}}@media(max-width:850px){{.layout{{grid-template-columns:1fr}}h1{{font-size:36px}}article{{flex-direction:column}}header{{gap:15px}}}}
    .check input{{width:auto;margin:0 5px 0 0}}.panel>section+section{{border-top:1px solid var(--line);margin-top:26px;padding-top:8px}}
    .assistant-reply{{white-space:pre-wrap;background:#eef4ee;padding:14px;border-radius:6px}}
    aside{{align-self:start}}li{{margin:7px 0}}audio{{max-width:100%}}progress{{width:100%;accent-color:var(--accent)}}
    .office-layout{{grid-template-areas:"main side" "overview overview"}}
    .office-layout .workspace-main{{grid-area:main}}.office-layout .capture{{grid-area:side}}
    .office-overview{{grid-area:overview}}
    @media(min-width:1200px){{.office-layout{{grid-template-areas:"overview main side";
      grid-template-columns:minmax(180px,.75fr) minmax(420px,2fr) minmax(250px,1fr);gap:20px}}}}
    @media(max-width:850px){{.office-layout{{grid-template-areas:"main" "side" "overview"}}}}
    dialog{{border:1px solid var(--line);border-radius:10px;width:min(520px,92vw);padding:24px;color:var(--ink)}}
    dialog::backdrop{{background:#20343e99}}#palette-results{{padding-left:20px}}#palette-results a{{display:block;padding:6px}}
    </style><header><div class="brand">{esc(name)}<span class="mode"> / office workspace</span></div>{palette}</header>
    <nav>{nav}</nav><main><h1>{esc(title)}</h1>{f'<p>{esc(greeting)}</p>' if greeting else ''}{feedback}
    <div class="{layout}"><section class="panel workspace-main">{panel}</section>
    <aside class="panel capture"><h2>Quick capture</h2>{add}<h2>Find commitments</h2>{command_form}</aside>{overview}</div>
    <footer>Stored on this device</footer></main></html>'''

def read(path, navigation=False):
    url = urlparse(path)
    if url.path == '/alerts':
        return Reply(200, json.dumps(alert_snapshot()), JSON)
    if url.path == '/companion-token':
        return Reply(200, json.dumps({'csrf': TOKEN}), JSON)
    if url.path == '/health':
        return Reply(200, '{"status":"ok"}', JSON)
    if url.path == '/task':
        try:
            return Reply(200, render('all', task_id=int(parse_qs(url.query).get('id', [''])[0]), navigation=navigation))
        except (ValueError, KeyError):
            return Reply(404, 'Task was not found.')
    if url.path != '/':
        return Reply(404, 'Not found')
    view = parse_qs(url.query).get('view', ['today'])[0]
    if view not in ('today', 'all', 'waiting', 'settings', 'reminders'):
        view = 'today'
    return Reply(200, render(view, navigation=navigation))


def write(path, fields, navigation=False):
    if not secrets.compare_digest(fields.get('csrf', '').encode(), TOKEN.encode()):
        return Reply(403, 'Invalid form token')
    try:
        if path == '/alert-action':
            alert_action(int(fields['id']), fields['deadline'], fields['action'])
        elif path == '/alert-settings':
            values = {key: int(fields[key]) for key in ('snooze_minutes','repeat_minutes')}
            if any(not 1 <= v <= 1440 for v in values.values()):
                raise ValueError('Choose 1–1440 minutes.')
            initialize_alerts()
            with connect() as db:
                for key, value in values.items():
                    db.execute('UPDATE preferences SET value=? WHERE key=?', (str(value), key))
        elif path == '/tasks':
            add_task(fields)
        elif path == '/status':
            set_status(int(fields['id']), fields['status'])
        elif path == '/edit':
            task_id = int(fields['id'])
            edit_task(task_id, fields, int(fields['version']))
            return Reply(303, location=f'/task?id={task_id}')
        elif path == '/reminder':
            plan_reminder(int(fields['id']), fields['deadline'], fields.get('urgency', 'normal'))
        elif path == '/snooze':
            snooze_reminder(int(fields['id']), int(fields['minutes']))
        elif path == '/settings':
            ZoneInfo(fields['timezone'])
            with connect() as db:
                for key in ('preferred_user_name','timezone'):
                    db.execute('UPDATE preferences SET value=? WHERE key=?', (fields[key][:200], key))
        elif path == '/phrase':
            phrase = fields['phrase'].strip().lower().rstrip('?!.')
            if not phrase or len(phrase) > 240 or fields['intent'] not in INTENTS:
                raise ValueError('Invalid phrase or intent.')
            with connect() as db:
                db.execute('INSERT OR REPLACE INTO phrases VALUES (?,?)', (phrase, fields['intent']))
        elif path == '/command':
            notice, rows = command(fields['phrase'])
            return Reply(200, render('all', notice, rows, navigation=navigation))
        else:
            return Reply(404, 'Not found')
        return Reply(303, location='/?view=all')
    except EditConflict as error:
        return Reply(409, render('all', str(error), navigation=navigation))
    except (ValueError, KeyError, UnicodeError) as error:
        return Reply(400, render('all', str(error), navigation=navigation))


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def safe_request(self):
        host=self.headers.get('Host','')
        allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
        return host in allowed
    def send(self, reply):
        data = reply.content.encode()
        self.send_response(reply.status)
        self.send_header('Content-Type', reply.kind)
        self.send_header('Content-Length', str(len(data)))
        for key, value in SECURITY_HEADERS.items():
            self.send_header(key, value)
        if reply.location:
            self.send_header('Location', reply.location)
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        self.send(read(self.path) if self.safe_request() else Reply(403, 'Invalid host'))
    def do_POST(self):
        if not self.safe_request():
            return self.send(Reply(403, 'Invalid host'))
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size < 20000:
                return self.send(Reply(413, 'Request size rejected'))
            fields = {key: values[0] for key, values in parse_qs(
                self.rfile.read(size).decode(), keep_blank_values=True).items()}
        except (ValueError, UnicodeError) as error:
            return self.send(Reply(400, render('all', str(error))))
        self.send(write(self.path, fields))
    def log_message(self,*args): pass

def run():
    initialize()
    initialize_alerts()
    port=int(os.environ.get('ASSISTANT_PORT','49173'))
    if port in (3000,8000,5678,8765): raise SystemExit('Choose an uncommon port.')
    bind=os.environ.get('ASSISTANT_BIND','127.0.0.1')
    try: server=ThreadingHTTPServer((bind,port),Handler)
    except OSError as exc: raise SystemExit(f'Port {port} unavailable; set ASSISTANT_PORT to another free port. {exc}')
    print(f'Project {identity()["agent_name"]}: http://127.0.0.1:{port}',flush=True)
    stop=threading.Event()
    worker=threading.Thread(target=scheduler,args=(stop,),daemon=True)
    worker.start()
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally:
        stop.set(); worker.join(timeout=10); server.server_close()

if __name__=='__main__': run()

