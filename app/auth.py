"""Local owner authentication; no external identity provider or model calls."""
import hashlib
import hmac
from http.cookies import CookieError, SimpleCookie
import html
import secrets
import time
from urllib.parse import parse_qs, urlsplit

COOKIE = 'athena_session'
LOGIN_COOKIE = 'athena_login'
SESSION_SECONDS = 8 * 60 * 60

class AuthError(ValueError):
    def __init__(self, message, status=401):
        super().__init__(message)
        self.status = status

def password_hash(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=131072,
                          r=8, p=1, maxmem=256*1024*1024, dklen=32).hex()

class AuthStore:
    def __init__(self, connect, clock=time.time):
        self.connect, self.clock = connect, clock
        with connect() as db:
            db.executescript('''CREATE TABLE IF NOT EXISTS owner_account (
            id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL,
            salt BLOB NOT NULL, password_hash TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS owner_sessions (
            digest TEXT PRIMARY KEY, csrf TEXT NOT NULL, expires REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS login_limit (
            id INTEGER PRIMARY KEY CHECK(id=1), attempts INTEGER NOT NULL, reset REAL NOT NULL);''')

    def configured(self):
        with self.connect() as db:
            return db.execute('SELECT 1 FROM owner_account').fetchone() is not None

    def set_owner(self, username, password, reset=False):
        if not 1 <= len(username) <= 80 or any(c not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-' for c in username):
            raise ValueError('Use 1–80 letters, numbers, dots, underscores or hyphens for the login name.')
        if not 14 <= len(password) or len(password.encode('utf-8')) > 1024:
            raise ValueError('Use a passphrase of at least 14 characters and at most 1024 UTF-8 bytes.')
        salt = secrets.token_bytes(16)
        derived = password_hash(password, salt)
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            if db.execute('SELECT 1 FROM owner_account').fetchone() and not reset:
                raise ValueError('Owner already exists. Use the explicit reset command to replace credentials.')
            db.execute('INSERT OR REPLACE INTO owner_account VALUES (1,?,?,?)', (username,salt,derived))
            db.execute('DELETE FROM owner_sessions')
            db.execute('DELETE FROM login_limit')

    def login(self, username, password):
        now = self.clock()
        with self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM owner_account WHERE id=1').fetchone()
            limit = db.execute('SELECT * FROM login_limit WHERE id=1').fetchone()
            attempts = limit['attempts'] if limit and limit['reset'] > now else 0
            reset = limit['reset'] if attempts else now + 300
            if attempts >= 5:
                raise AuthError('Too many login attempts. Try again later.',429)
            if row is None:
                raise AuthError('Owner has not been provisioned.',503)
            valid_size = len(password.encode('utf-8')) <= 1024
            derived = password_hash(password if valid_size else '',row['salt'])
            valid = hmac.compare_digest(derived,row['password_hash']) and valid_size and hmac.compare_digest(username.encode(),row['username'].encode())
            if valid:
                token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                db.execute('DELETE FROM owner_sessions')
                db.execute('INSERT INTO owner_sessions VALUES (?,?,?)', (hashlib.sha256(token.encode()).hexdigest(),csrf,now+SESSION_SECONDS))
                db.execute('DELETE FROM login_limit')
            else:
                db.execute('INSERT OR REPLACE INTO login_limit VALUES (1,?,?)',(attempts+1,reset))
        if not valid:
            raise AuthError('Invalid login name or password.')
        return token

    def session(self, token):
        if not token or len(token) > 256:
            return None
        with self.connect() as db:
            db.execute('DELETE FROM owner_sessions WHERE expires<=?',(self.clock(),))
            row = db.execute('SELECT csrf FROM owner_sessions WHERE digest=?', (hashlib.sha256(token.encode()).hexdigest(),)).fetchone()
        return row['csrf'] if row else None

    def logout(self, token):
        with self.connect() as db:
            db.execute('DELETE FROM owner_sessions WHERE digest=?',(hashlib.sha256(token.encode()).hexdigest(),))

def public_origin(value):
    parsed = urlsplit(value)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password or parsed.path not in ('','/') or parsed.query or parsed.fragment or not value.isascii() or any(c.isspace() for c in value):
        raise ValueError('Set a valid HTTP(S) public origin without a path or credentials.')
    if parsed.scheme == 'http' and parsed.hostname not in ('127.0.0.1','localhost','::1'):
        raise ValueError('Self-hosted access requires an HTTPS public origin.')
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError('Invalid public origin port.')
    host = '[' + parsed.hostname + ']' if ':' in parsed.hostname else parsed.hostname
    port = parsed.port
    authority = host if port is None or (parsed.scheme,port) in (('https',443),('http',80)) else host + ':' + str(port)
    return parsed.scheme + '://' + authority

def cookie_value(header, name):
    jar = SimpleCookie()
    try:
        jar.load(header or '')
    except CookieError:
        return ''
    return jar[name].value if name in jar else ''

class AccessGate:
    def __init__(self, store, origin, companion_token='', agent_name='Assistant'):
        self.store, self.origin = store, public_origin(origin)
        self.secure = self.origin.startswith('https://')
        self.companion_token, self.agent_name = companion_token, agent_name

    def cookie(self, name, value='', clear=False):
        return f'{name}={value}; Path=/; HttpOnly; SameSite=Strict' + ('; Secure' if self.secure else '') + ('; Max-Age=0' if clear else '')

    def login_page(self, csrf, notice=''):
        name = html.escape(self.agent_name)
        return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{name} · Sign in</title>
        <style>body{{margin:0;background:#f4f5ef;color:#20343e;font:16px 'Aptos','Noto Sans',sans-serif;display:grid;min-height:100vh;place-items:center}}main{{box-sizing:border-box;width:min(92vw,460px);padding:42px;background:white;border:1px solid #d8e0de;border-radius:12px}}h1{{font-size:32px;margin-top:12px}}.eyebrow{{font-size:12px;letter-spacing:2px;text-transform:uppercase;color:#166459}}label{{display:block;margin-top:24px}}input{{box-sizing:border-box;width:100%;padding:12px;margin-top:8px;font:inherit;border:1px solid #b4c4c1;border-radius:5px}}button{{background:#166459;color:white;border:0;border-radius:5px;padding:13px;width:100%;font:inherit;margin-top:24px}}p{{line-height:1.6}}:focus-visible{{outline:3px solid #b26328;outline-offset:3px}}</style>
        <main><div class="eyebrow">Personal workspace</div><h1>Welcome to {name}</h1><p>Sign in to your locally hosted assistant.</p><p role="status">{html.escape(notice)}</p><form action="/login" method="post"><input type="hidden" name="csrf" value="{html.escape(csrf,quote=True)}"><label>Login name<input name="username" maxlength="80" autocomplete="username" required></label><label>Passphrase<input type="password" name="password" maxlength="1024" autocomplete="current-password" required></label><button>Sign in</button></form></main></html>'''

    def authorize(self, handler, method, fallback_csrf, csrf_context):
        path = urlsplit(handler.path).path
        if method == 'GET' and path == '/health':
            return True
        if method == 'POST' and handler.headers.get('Origin',self.origin) != self.origin:
            handler.send(403,'Invalid request origin')
            return False
        if path == '/login':
            self.handle_login(handler,method)
            return False
        bearer = handler.headers.get('Authorization','')
        if self.companion_token and hmac.compare_digest(bearer.encode(),('Bearer '+self.companion_token).encode()) and path in ('/alerts','/companion-token','/alert-action'):
            csrf_context.set(fallback_csrf)
            return True
        token = cookie_value(handler.headers.get('Cookie'),COOKIE)
        csrf = self.store.session(token)
        if not csrf:
            handler.send(303 if method=='GET' and path in ('/','/task') else 401,'Sign in required',headers=[('Location','/login')])
            return False
        csrf_context.set(csrf)
        if method == 'POST' and path == '/logout':
            try:
                fields = self.read_form(handler)
                if not hmac.compare_digest(fields.get('csrf','').encode(),csrf.encode()):
                    raise ValueError('Invalid form token')
            except (ValueError,UnicodeError):
                handler.send(403,'Invalid logout request')
                return False
            self.store.logout(token)
            handler.send(303,'Signed out',headers=[('Location','/login'),('Set-Cookie',self.cookie(COOKIE,clear=True))])
            return False
        return True

    def read_form(self, handler):
        size = int(handler.headers.get('Content-Length','0'))
        if not 0 < size <= 8192:
            raise ValueError('Invalid login request size')
        return {k:v[0] for k,v in parse_qs(handler.rfile.read(size).decode(),keep_blank_values=True).items()}

    def handle_login(self, handler, method):
        token = secrets.token_urlsafe(32)
        headers = [('Set-Cookie',self.cookie(LOGIN_COOKIE,token))]
        if method == 'GET':
            handler.send(200,self.login_page(token),headers=headers)
            return
        try:
            fields = self.read_form(handler)
            expected = cookie_value(handler.headers.get('Cookie'),LOGIN_COOKIE)
            if not expected or not hmac.compare_digest(expected.encode(),fields.get('csrf','').encode()):
                raise AuthError('Invalid sign-in form. Try again.',403)
            session = self.store.login(fields.get('username',''),fields.get('password',''))
        except (ValueError,UnicodeError) as exc:
            handler.send(exc.status if isinstance(exc,AuthError) else 400,self.login_page(token,str(exc)),headers=headers)
            return
        handler.send(303,'Signed in',headers=[('Location','/'),('Set-Cookie',self.cookie(COOKIE,session)),('Set-Cookie',self.cookie(LOGIN_COOKIE,clear=True))])
