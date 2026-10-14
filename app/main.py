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
from urllib.parse import parse_qs, urlparse, urlencode
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get('ASSISTANT_DATA_DIR', ROOT / 'data'))
STATUSES = ('open', 'in progress', 'waiting', 'blocked', 'completed')
KINDS = ('my promise', 'promise to me', 'request')
INTENTS = ('today', 'waiting', 'all')
TOKEN = secrets.token_urlsafe(32)
SEARCH_KEYS = ('q','owner','status','kind','due_scope')
DUE_SCOPES = ('','overdue','today','undated','next 7 days')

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
        db.execute('CREATE TABLE IF NOT EXISTS saved_searches (name TEXT PRIMARY KEY, filters TEXT NOT NULL)')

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
        result=db.execute('UPDATE tasks SET status=? WHERE id=?',(status,task_id))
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

def render(view='today',notice='',command_rows=None,filters=None):
    prefs=preferences(); name=identity()['agent_name']
    rows=(search_tasks(filters) if view=='search' else tasks(view)) if command_rows is None else command_rows
    cards=''
    for r in rows:
        overdue=r['due'] and r['due']<today() and r['status']!='completed'
        cards+=f'''<article><div><span class="category">{esc(r['kind'])} · {esc(r['owner'] or 'Owner unset')}</span>
        <h3>{esc(r['title'])}</h3><p>{esc(r['notes'])}</p><span class="due">{('Overdue · ' if overdue else '')+esc(r['due'] or 'No deadline')}</span></div>
        <div class="task-action"><span class="status {esc(r['status'].replace(' ','-'))}">{esc(r['status'])}</span>'''+form('/status',f'<input type="hidden" name="id" value="{r["id"]}"><select aria-label="Task status" name="status">{options(STATUSES,r["status"])}</select><button>Update</button>')+'</div></article>'
    if not cards:
        cards='<div class="empty">No commitments in this view. Add a task, or use All commitments to see undated work.</div>'
    if view=='search':
        cards=search_panel(filters or {}) + '<h2>' + str(len(rows)) + ' matching commitments</h2>' + cards
    titles={'search':'Search & saved views','today':'Today','all':'All commitments','waiting':'Waiting for','settings':'Settings'}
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
    </style><header><div class="brand">{esc(name)}<span class="mode"> / personal workspace</span></div><div class="mode">Local tracker · voice off</div></header><nav>'''+''.join(f'<a class="{"active" if view==v else ""}" href="/?view={v}">{label}</a>' for v,label in titles.items())+f'''</nav><main><div class="eyebrow">Project {esc(name)} / first working build</div><h1>{esc(titles.get(view,'Commitments'))}</h1><p>{esc(('Hello, '+prefs['preferred_user_name']+'. ') if prefs['preferred_user_name'] else '')}Keep promises visible. Close them when delivery is confirmed.</p>{f'<div class="notice" role="status">{esc(notice)}</div>' if notice else ''}<div class="layout"><section class="panel">{settings if view=='settings' else cards}</section><aside class="panel"><h2>Quick capture</h2>{add}<h2>Ask your tracker</h2>{command_form}<p>Today includes overdue tasks and tasks due today. Undated tasks remain in All commitments.</p></aside></div><footer>Persistent local storage · manual status changes · no automatic messages or recording. Typography uses installed fonts; bundled design fonts remain a release task.</footer></main></html>'''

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
        if url.path!='/': return self.send(404,'Not found')
        view=parse_qs(url.query).get('view',['today'])[0]
        if view not in ('today','all','waiting','settings','search'): view='today'
        try:
            fields={k:v[0] for k,v in parse_qs(url.query,keep_blank_values=True).items()}
            filters=load_search(fields['saved']) if view=='search' and fields.get('saved') else search_filters(fields) if view=='search' else None
            self.send(200,render(view,filters=filters))
        except (ValueError,KeyError): self.send(400,render('all','Invalid search or missing saved view.'))
    def do_POST(self):
        if not self.safe_request(): return self.send(403,'Invalid host')
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<20000: return self.send(413,'Request size rejected')
            fields={k:v[0] for k,v in parse_qs(self.rfile.read(size).decode(),keep_blank_values=True).items()}
            if not secrets.compare_digest(fields.get('csrf','').encode(),TOKEN.encode()): return self.send(403,'Invalid form token')
            if self.path=='/tasks': add_task(fields)
            elif self.path=='/status': set_status(int(fields['id']),fields['status'])
            elif self.path=='/saved-search':
                save_search(fields['name'],fields)
                self.send_response(303); self.send_header('Location','/?'+urlencode({'view':'search','saved':fields['name'].strip()})); self.end_headers(); return
            elif self.path=='/delete-search':
                delete_search(fields['name'])
                self.send_response(303); self.send_header('Location','/?view=search'); self.end_headers(); return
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

