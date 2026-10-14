"""Local commitment tracker. Python standard library; no external services enabled."""
from contextlib import contextmanager
import datetime as dt
import html
import json
import os
from pathlib import Path
import secrets
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('ASSISTANT_DATA_DIR', ROOT / 'data'))
STATUSES = ('open', 'in progress', 'waiting', 'blocked', 'completed')
KINDS = ('my promise', 'promise to me', 'request')
INTENTS = ('today', 'waiting', 'all')
TOKEN = secrets.token_urlsafe(32)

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

def render(view='today',notice='',command_rows=None,task_id=None):
    prefs=preferences(); name=identity()['agent_name']
    rows=tasks(view) if command_rows is None else command_rows
    cards=''
    for r in rows:
        overdue=r['due'] and r['due']<today() and r['status']!='completed'
        cards+=f'''<article><div><span class="category">{esc(r['kind'])} · {esc(r['owner'] or 'Owner unset')}</span>
        <h3>{esc(r['title'])}</h3><a href="/task?id={r['id']}">Edit and view history</a><p>{esc(r['notes'])}</p><span class="due">{('Overdue · ' if overdue else '')+esc(r['due'] or 'No deadline')}</span></div>
        <div class="task-action"><span class="status {esc(r['status'].replace(' ','-'))}">{esc(r['status'])}</span>'''+form('/status',f'<input type="hidden" name="id" value="{r["id"]}"><select aria-label="Task status" name="status">{options(STATUSES,r["status"])}</select><button>Update</button>')+'</div></article>'
    if not cards:
        cards='<div class="empty">No commitments in this view. Add a task, or use All commitments to see undated work.</div>'
    titles={'today':'Today','all':'All commitments','waiting':'Waiting for','settings':'Settings'}
    with connect() as db:
        aliases=list(db.execute('SELECT phrase,intent FROM phrases ORDER BY phrase'))
    settings=form('/settings',f'<label>Call me<input name="preferred_user_name" value="{esc(prefs["preferred_user_name"])}"></label><label>Timezone<input name="timezone" value="{esc(prefs["timezone"])}"></label><button>Save preferences</button>')
    settings+='<h3>Command aliases</h3><p>Aliases route to saved task queries. They do not grant service access.</p><ul>'+''.join(f'<li>{esc(r[0])} → {esc(r[1])}</li>' for r in aliases)+'</ul>'
    settings+=form('/phrase','<label>Phrase<input name="phrase" required maxlength="240"></label><label>Action<select name="intent">'+options(INTENTS)+'</select></label><button>Save alias</button>')
    settings+='<h3>Optional capabilities</h3><p>Wake word: unavailable / off. Microphone capture: unavailable / off. Ollama, Vertex AI, Outlook, Jira, Azure DevOps and Teams: not configured. No audio is captured and no content is sent to a model.</p><p>Rename the assistant in assistant_identity.json; restart to apply. The default wake keyword will use that name when the add-on is implemented.</p>'
    add=form('/tasks','<label>Commitment<input name="title" required maxlength="240" placeholder="What needs to happen?"></label><div class="pair"><label>Category<select name="kind">'+options(KINDS)+'</select></label><label>Owner<input name="owner" placeholder="You or someone else"></label></div><div class="pair"><label>Due date<input type="date" name="due"></label><label>Status<select name="status">'+options(STATUSES)+'</select></label></div><label>Evidence / notes<textarea name="notes" rows="3" placeholder="Paste the source or context"></textarea></label><button>Add commitment</button>')
    command_form = form('/command','<label>Command<input name="phrase" placeholder="What\'s pending today?" required></label><button>Run command</button>')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Project {esc(name)}</title>
    <style>
    :root{{color-scheme:light;--ink:#20343e;--muted:#526671;--accent:#166459;--line:#d8e0de}}*{{box-sizing:border-box}}body{{margin:0;background:#f4f5ef;color:var(--ink);font:16px 'Aptos','Noto Sans',sans-serif}}header{{padding:24px 5%;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center}}.brand{{font:700 26px 'Palatino Linotype',serif;letter-spacing:-.6px}}.mode{{font-size:13px;color:var(--accent)}}nav{{padding:20px 5%;display:flex;gap:12px;flex-wrap:wrap}}a{{color:var(--ink)}}nav a{{text-decoration:none;padding:10px 18px;border-radius:6px}}nav a.active{{background:var(--ink);color:white}}main{{max-width:1400px;margin:auto;padding:20px 5% 60px}}.eyebrow{{text-transform:uppercase;letter-spacing:2px;color:var(--accent);font-size:12px}}h1{{font:500 46px 'Palatino Linotype',serif;margin:12px 0}}h2{{font-size:21px}}h3{{margin:8px 0;font-size:19px}}p{{color:var(--muted);line-height:1.6;overflow-wrap:anywhere}}.layout{{display:grid;grid-template-columns:minmax(0,2fr) minmax(280px,1fr);gap:28px}}.panel{{background:white;border:1px solid var(--line);border-radius:10px;padding:24px}}article{{display:flex;justify-content:space-between;gap:20px;padding:24px 0;border-bottom:1px solid var(--line)}}article p{{white-space:pre-wrap}}.category,.due{{font-size:13px;color:var(--muted)}}.task-action{{min-width:145px}}.status{{display:inline-block;border-radius:4px;background:#edf1ee;padding:6px 10px;font-size:12px}}.waiting{{background:#fff0ca;color:#725112}}.blocked{{background:#fae0dc;color:#8c3323}}.completed{{background:#dceee0;color:#205e34}}.in-progress{{background:#dceaf6;color:#285375}}label{{display:block;margin:16px 0 6px;font-size:13px}}input,select,textarea{{width:100%;margin-top:7px;border:1px solid #b4c4c1;border-radius:5px;padding:11px;font:inherit;background:white;color:var(--ink)}}button{{background:var(--accent);border:0;border-radius:5px;color:white;padding:12px 18px;margin-top:14px;font:inherit;cursor:pointer}}.pair{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}.notice{{padding:14px;background:#e3ede6;margin-bottom:20px;border-radius:6px}}.empty{{padding:40px 0;color:var(--muted)}}:focus-visible{{outline:3px solid #b26328;outline-offset:3px}}footer{{padding-top:25px;font-size:12px;color:var(--muted)}}@media(max-width:850px){{.layout{{grid-template-columns:1fr}}h1{{font-size:36px}}article{{flex-direction:column}}header{{gap:15px}}}}
    </style><header><div class="brand">{esc(name)}<span class="mode"> / personal workspace</span></div><div class="mode">Local tracker · voice off</div></header><nav>'''+''.join(f'<a class="{"active" if view==v else ""}" href="/?view={v}">{label}</a>' for v,label in titles.items())+f'''</nav><main><div class="eyebrow">Project {esc(name)} / first working build</div><h1>{esc(titles.get(view,'Commitments'))}</h1><p>{esc(('Hello, '+prefs['preferred_user_name']+'. ') if prefs['preferred_user_name'] else '')}Keep promises visible. Close them when delivery is confirmed.</p>{f'<div class="notice" role="status">{esc(notice)}</div>' if notice else ''}<div class="layout"><section class="panel">{task_detail(task_id) if task_id is not None else settings if view=='settings' else cards}</section><aside class="panel"><h2>Quick capture</h2>{add}<h2>Ask your tracker</h2>{command_form}<p>Today includes overdue tasks and tasks due today. Undated tasks remain in All commitments.</p></aside></div><footer>Persistent local storage · manual status changes · no automatic messages or recording. Typography uses installed fonts; bundled design fonts remain a release task.</footer></main></html>'''

class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def safe_request(self):
        host=self.headers.get('Host','')
        allowed={f'127.0.0.1:{self.server.server_port}',f'localhost:{self.server.server_port}'}
        return host in allowed
    def send(self,status,content,kind='text/html; charset=utf-8'):
        data=content.encode(); self.send_response(status)
        self.send_header('Content-Type',kind); self.send_header('Content-Length',str(len(data)))
        self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.send_header('X-Content-Type-Options','nosniff'); self.send_header('Cache-Control','no-store')
        self.end_headers(); self.wfile.write(data)
    def do_GET(self):
        if not self.safe_request(): return self.send(403,'Invalid host')
        url=urlparse(self.path)
        if url.path=='/health': return self.send(200,'{"status":"ok"}','application/json')
        if url.path=='/task':
            try: return self.send(200,render('all',task_id=int(parse_qs(url.query).get('id',[''])[0])))
            except (ValueError,KeyError): return self.send(404,'Task was not found.')
        if url.path!='/': return self.send(404,'Not found')
        view=parse_qs(url.query).get('view',['today'])[0]
        if view not in ('today','all','waiting','settings'): view='today'
        self.send(200,render(view))
    def do_POST(self):
        if not self.safe_request(): return self.send(403,'Invalid host')
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<20000: return self.send(413,'Request size rejected')
            fields={k:v[0] for k,v in parse_qs(self.rfile.read(size).decode(),keep_blank_values=True).items()}
            if not secrets.compare_digest(fields.get('csrf','').encode(),TOKEN.encode()): return self.send(403,'Invalid form token')
            if self.path=='/tasks': add_task(fields)
            elif self.path=='/status': set_status(int(fields['id']),fields['status'])
            elif self.path=='/edit':
                task_id=int(fields['id'])
                edit_task(task_id,fields,int(fields['version']))
                self.send_response(303); self.send_header('Location',f'/task?id={task_id}'); self.end_headers(); return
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
    def log_message(self,*args): pass

def run():
    initialize()
    port=int(os.environ.get('ASSISTANT_PORT','49173'))
    if port in (3000,8000,5678,8765): raise SystemExit('Choose an uncommon port.')
    bind=os.environ.get('ASSISTANT_BIND','127.0.0.1')
    try: server=ThreadingHTTPServer((bind,port),Handler)
    except OSError as exc: raise SystemExit(f'Port {port} unavailable; set ASSISTANT_PORT to another free port. {exc}')
    print(f'Project {identity()["agent_name"]}: http://127.0.0.1:{port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=='__main__': run()

