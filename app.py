"""MyDesktop single-owner registry and private knowledge vault (stdlib only)."""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent
LIMIT = 512_000
SECRET_KEYS = re.compile(r'password|secret|token|api[-_ ]?key|credential|authorization|private[-_ ]?key|cookie', re.I)

class Invalid(ValueError): pass


def string(v, name, max_len, required=False):
    if not isinstance(v, str) or len(v) > max_len or (required and not v.strip()):
        raise Invalid(f'{name}: expected text (max {max_len} characters)')
    return v.strip()


def url(v):
    v = string(v, 'URL', 2048)
    if v:
        try:
            p = urlsplit(v)
            if p.scheme not in ('http', 'https') or not p.hostname or p.username or p.password:
                raise Invalid('Only HTTP(S) URLs without credentials are supported')
        except ValueError as e:
            raise Invalid('Invalid URL') from e
    return v


def tags(v):
    if not isinstance(v, list) or len(v) > 30:
        raise Invalid('Tags must be a list of up to 30 strings')
    return list(dict.fromkeys(string(x, 'tag', 60, True) for x in v))


def clean_manifest(d):
    if not isinstance(d, dict) or d.get('schema', 'mydesktop.agent/v1') != 'mydesktop.agent/v1':
        raise Invalid('Unsupported agent manifest schema')
    kind = d.get('kind', 'agent')
    if kind not in ('agent', 'bot'): raise Invalid('kind must be agent or bot')
    version = string(d.get('version', '1.0.0'), 'version', 64, True)
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+_-]{0,63}', version): raise Invalid('Invalid version')
    tools = d.get('tools', [])
    if not isinstance(tools, list) or len(tools) > 100: raise Invalid('Invalid tools list')
    return {'schema':'mydesktop.agent/v1', 'kind':kind, 'name':string(d.get('name',''),'name',120,True),
            'version':version, 'description':string(d.get('description',''),'description',8000),
            'source_platform':string(d.get('source_platform',''),'source platform',120),
            'source_url':url(d.get('source_url','')), 'instructions':string(d.get('instructions',''),'instructions',100000),
            'model':string(d.get('model',''),'model',200), 'tools':[string(x,'tool',200,True) for x in tools],
            'tags':tags(d.get('tags',[]))}


def reject_credentials(d):
    # Explicit credential fields are not part of the portable contract. Reject rather than silently publish.
    if isinstance(d, dict):
        for k, v in d.items():
            if SECRET_KEYS.search(k): raise Invalid('Credential fields must not be uploaded: ' + k)
            reject_credentials(v)
    elif isinstance(d, list):
        for v in d: reject_credentials(v)


def note(d):
    if not isinstance(d, dict): raise Invalid('Expected note object')
    return {'title':string(d.get('title',''),'title',200,True), 'body':string(d.get('body',''),'body',200000,True),
            'source_url':url(d.get('source_url','')), 'source_platform':string(d.get('source_platform',''),'source platform',120),
            'collection':string(d.get('collection','Inbox'),'collection',100,True), 'tags':tags(d.get('tags',[]))}


def ident(): return secrets.token_urlsafe(18)
def dumps(d): return json.dumps(d, ensure_ascii=False, separators=(',',':'))

class Store:
    def __init__(self, path):
        self.path = path
        with self.db() as c:
            c.executescript('''CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, created INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS versions(asset_id TEXT REFERENCES assets(id) ON DELETE CASCADE, version TEXT, manifest TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(asset_id, version));
            CREATE TABLE IF NOT EXISTS shares(token TEXT PRIMARY KEY, asset_id TEXT, version TEXT, FOREIGN KEY(asset_id,version) REFERENCES versions(asset_id,version) ON DELETE CASCADE, UNIQUE(asset_id,version));
            CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created INTEGER NOT NULL, updated INTEGER NOT NULL);''')
    @contextmanager
    def db(self):
        c = sqlite3.connect(self.path, timeout=10)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON')
        try:
            with c: yield c
        finally: c.close()
    def assets(self):
        with self.db() as c:
            rows=c.execute('SELECT v.*, s.token FROM versions v LEFT JOIN shares s USING(asset_id,version) ORDER BY v.rowid DESC').fetchall()
        res={}
        for r in rows:
            a=res.setdefault(r['asset_id'],{'id':r['asset_id'],'versions':[]})
            a['versions'].append({'manifest':json.loads(r['manifest']),'created':r['created'],'share':r['token']})
        return list(res.values())
    def add(self,d,asset_id=None):
        reject_credentials(d)
        m=clean_manifest(d)
        with self.db() as c:
            if asset_id:
                if not c.execute('SELECT 1 FROM assets WHERE id=?',(asset_id,)).fetchone(): raise KeyError('Asset not found')
            else:
                asset_id=ident(); c.execute('INSERT INTO assets VALUES(?,?)',(asset_id,int(time.time())))
            try: c.execute('INSERT INTO versions VALUES(?,?,?,?)',(asset_id,m['version'],dumps(m),int(time.time())))
            except sqlite3.IntegrityError as e: raise Invalid('This version already exists; choose another version') from e
        return {'id':asset_id,'manifest':m}
    def publish(self,aid,version):
        with self.db() as c:
            c.execute('BEGIN IMMEDIATE')
            if not c.execute('SELECT 1 FROM versions WHERE asset_id=? AND version=?',(aid,version)).fetchone(): raise KeyError('Version not found')
            c.execute('INSERT OR IGNORE INTO shares VALUES(?,?,?)',(ident(),aid,version))
            return c.execute('SELECT token FROM shares WHERE asset_id=? AND version=?',(aid,version)).fetchone()['token']
    def revoke(self,aid,version):
        with self.db() as c: c.execute('DELETE FROM shares WHERE asset_id=? AND version=?',(aid,version))
    def public(self,token):
        with self.db() as c:
            r=c.execute('SELECT manifest FROM shares JOIN versions USING(asset_id,version) WHERE token=?',(token,)).fetchone()
        if not r: raise KeyError('Link not found or revoked')
        return json.loads(r['manifest'])
    def remove(self,aid):
        with self.db() as c: c.execute('DELETE FROM assets WHERE id=?',(aid,))
    def notes(self):
        with self.db() as c: rows=c.execute('SELECT * FROM notes ORDER BY updated DESC, rowid DESC').fetchall()
        return [{'id':r['id'],'created':r['created'],'updated':r['updated'],**json.loads(r['payload'])} for r in rows]
    def save_note(self,d,nid=None):
        n=note(d); now=int(time.time())
        with self.db() as c:
            if nid:
                if not c.execute('UPDATE notes SET payload=?,updated=? WHERE id=?',(dumps(n),now,nid)).rowcount: raise KeyError('Note not found')
            else:
                nid=ident(); c.execute('INSERT INTO notes VALUES(?,?,?,?)',(nid,dumps(n),now,now))
        return {'id':nid,**n}
    def delete_note(self,nid):
        with self.db() as c: c.execute('DELETE FROM notes WHERE id=?',(nid,))

class Handler(BaseHTTPRequestHandler):
    server_version='MyDesktop/1.0'
    def log_message(self, fmt, *args):
        # Never log URLs, tokens, or captured notes.
        pass
    def send(self,status,data,ctype='application/json; charset=utf-8',headers=None):
        if not isinstance(data,bytes): data=dumps(data).encode()
        self.send_response(status); self.send_header('Content-Type',ctype); self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store'); self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer'); self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self' https: http:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k,v in (headers or {}).items(): self.send_header(k,v)
        self.end_headers(); self.wfile.write(data)
    def cookie(self):
        try:
            jar=cookies.SimpleCookie(self.headers.get('Cookie','')); return jar['md_session'].value if 'md_session' in jar else ''
        except cookies.CookieError: return ''
    def session(self):
        val=self.cookie(); parts=val.split('.')
        if len(parts)!=2: return False
        ts,sig=parts
        try: valid=int(time.time()) < int(ts) <= int(time.time())+86400
        except ValueError: return False
        return valid and hmac.compare_digest(sig,self.sign(ts))
    def sign(self,v): return hmac.new(self.server.key.encode(),('session:'+v).encode(),hashlib.sha256).hexdigest()
    def bearer(self): return hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+self.server.key)
    def authorized(self): return self.bearer() or self.session()
    def read_json(self):
        if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json': raise Invalid('Expected application/json')
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: raise Invalid('Invalid content length')
        if n<=0 or n>LIMIT: raise Invalid('Invalid body size')
        try: return json.loads(self.rfile.read(n))
        except (UnicodeError,json.JSONDecodeError): raise Invalid('Invalid JSON')
    def browser_write(self):
        # Custom header + no private CORS prevents cross-site cookie-authenticated writes.
        return self.bearer() or self.headers.get('X-MyDesktop')=='1'
    def route(self,method):
        p=urlsplit(self.path).path; s=self.server.store
        if method=='GET' and (p=='/' or re.fullmatch(r'/s/[A-Za-z0-9_-]+',p)):
            return self.send(200,(ROOT/'static/index.html').read_bytes(),'text/html; charset=utf-8')
        if method=='GET' and p in ('/app.js','/style.css'):
            return self.send(200,(ROOT/'static'/p[1:]).read_bytes(), 'text/javascript; charset=utf-8' if p.endswith('.js') else 'text/css; charset=utf-8')
        m=re.fullmatch(r'/api/public/([A-Za-z0-9_-]+)(/download)?',p)
        if method=='GET' and m:
            headers={'Access-Control-Allow-Origin':'*'}
            if m[2]: headers['Content-Disposition']='attachment; filename="agent.json"'
            return self.send(200,s.public(m[1]),headers=headers)
        if method=='POST' and p=='/api/login':
            if not self.browser_write(): return self.send(403,{'error':'Missing write header'})
            d=self.read_json(); supplied=d.get('key','') if isinstance(d,dict) else ''
            if not isinstance(supplied,str) or not hmac.compare_digest(supplied,self.server.key): return self.send(401,{'error':'Invalid access key'})
            t=str(int(time.time())+86400); val=t+'.'+self.sign(t)
            return self.send(200,{'ok':True},headers={'Set-Cookie':f'md_session={val}; Path=/; HttpOnly; SameSite=Strict; Max-Age=86400'+('; Secure' if self.server.secure else '')})
        if not self.authorized(): return self.send(401,{'error':'Sign in required'})
        if method!='GET' and not self.browser_write(): return self.send(403,{'error':'Missing write header'})
        if method=='POST' and p=='/api/logout': return self.send(200,{'ok':True},headers={'Set-Cookie':'md_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'+('; Secure' if self.server.secure else '')})
        if p=='/api/assets':
            if method=='GET': return self.send(200,s.assets())
            if method=='POST': return self.send(201,s.add(self.read_json()))
        m=re.fullmatch(r'/api/assets/([A-Za-z0-9_-]+)(?:/(versions|share))?',p)
        if m:
            aid=m[1]
            if method=='POST' and m[2]=='versions': return self.send(201,s.add(self.read_json(),aid))
            if method in ('POST','DELETE') and m[2]=='share':
                d=self.read_json(); v=string(d.get('version',''),'version',64,True)
                if method=='POST': return self.send(201,{'token':s.publish(aid,v)})
                s.revoke(aid,v); return self.send(200,{'ok':True})
            if method=='DELETE' and not m[2]: s.remove(aid); return self.send(200,{'ok':True})
        if p=='/api/notes':
            if method=='GET': return self.send(200,s.notes())
            if method=='POST': return self.send(201,s.save_note(self.read_json()))
        m=re.fullmatch(r'/api/notes/([A-Za-z0-9_-]+)',p)
        if m:
            if method=='PUT': return self.send(200,s.save_note(self.read_json(),m[1]))
            if method=='DELETE': s.delete_note(m[1]); return self.send(200,{'ok':True})
        return self.send(404,{'error':'Not found'})
    def handle_method(self,method):
        try: self.route(method)
        except Invalid as e: self.send(400,{'error':str(e)})
        except KeyError as e: self.send(404,{'error':str(e.args[0])})
        except (AttributeError,TypeError): self.send(400,{'error':'Invalid payload'})
        except sqlite3.Error: self.send(503,{'error':'Database temporarily unavailable'})
    def do_GET(self): self.handle_method('GET')
    def do_POST(self): self.handle_method('POST')
    def do_PUT(self): self.handle_method('PUT')
    def do_DELETE(self): self.handle_method('DELETE')


def make_server(host,port,db,key,secure=False):
    if len(key)<24: raise ValueError('MYDESKTOP_KEY must contain at least 24 characters')
    srv=ThreadingHTTPServer((host,port),Handler); srv.store=Store(db); srv.key=key; srv.secure=secure; return srv

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--host',default='127.0.0.1'); p.add_argument('--port',type=int,default=8000); p.add_argument('--db',default='mydesktop.sqlite3'); p.add_argument('--secure-cookie',action='store_true'); a=p.parse_args()
    key=os.environ.get('MYDESKTOP_KEY','')
    if len(key)<24: p.error('Set MYDESKTOP_KEY to a random secret of at least 24 characters')
    server=make_server(a.host,a.port,a.db,key,a.secure_cookie)
    print(f'MyDesktop listening at http://{a.host}:{a.port}',flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()
