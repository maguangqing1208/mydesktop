"""MyDesktop Bot/Agent registry and user-created knowledge vault."""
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
from urllib.parse import urlsplit, parse_qs, quote

ROOT = Path(__file__).resolve().parent
LIMIT = 512_000
from common import Invalid, string, clean_manifest, reject_credentials, note

def ident(): return secrets.token_urlsafe(18)
def dumps(d): return json.dumps(d, ensure_ascii=False, separators=(',',':'))

from storage import Store
from knowledge import Knowledge, export_vault, extract_pdf, decode_attachment
from auth import SupabaseAuth
from interop import convert

class Handler(BaseHTTPRequestHandler):
    server_version='MyDesktop/2.0'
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
    def owner(self):
        if self.server.auth:
            token=self.headers.get('Authorization','')
            token=token[7:] if token.startswith('Bearer ') else self.cookie()
            return self.server.auth.owner(token)
        return 'local' if self.bearer() or self.session() else None
    def read_json(self,limit=LIMIT):
        if self.headers.get('Content-Type','').split(';')[0].strip()!='application/json': raise Invalid('Expected application/json')
        try: n=int(self.headers.get('Content-Length','0'))
        except ValueError: raise Invalid('Invalid content length')
        if n<=0 or n>limit: raise Invalid('Invalid body size')
        try: return json.loads(self.rfile.read(n))
        except (UnicodeError,json.JSONDecodeError): raise Invalid('Invalid JSON')
    def browser_write(self):
        # Custom header + no private CORS prevents cross-site cookie-authenticated writes.
        return self.headers.get('Authorization','').startswith('Bearer ') or self.headers.get('X-MyDesktop')=='1'
    def route(self,method):
        p=urlsplit(self.path).path; s=self.server.store
        if method=='GET' and (p=='/' or re.fullmatch(r'/s/[A-Za-z0-9_-]+',p)):
            return self.send(200,(ROOT/'static/index.html').read_bytes(),'text/html; charset=utf-8')
        if method=='GET' and p in ('/app.js','/style.css','/manifest.webmanifest','/icon.svg'):
            types={'.js':'text/javascript; charset=utf-8','.css':'text/css; charset=utf-8','.webmanifest':'application/manifest+json','.svg':'image/svg+xml'}
            return self.send(200,(ROOT/'static'/p[1:]).read_bytes(),types[Path(p).suffix])
        if method=='GET' and p=='/api/config':
            return self.send(200,{'auth':'supabase' if self.server.auth else 'local','embedding':bool(self.server.ai.embedding),'chat':bool(self.server.ai.chat)})
        m=re.fullmatch(r'/api/public/([A-Za-z0-9_-]+)(/download)?',p)
        if method=='GET' and m:
            headers={'Access-Control-Allow-Origin':'*'}
            if m[2]: headers['Content-Disposition']='attachment; filename="agent.json"'
            return self.send(200,s.public(m[1]),headers=headers)
        if method=='POST' and p in ('/api/login','/api/register'):
            if not self.browser_write(): return self.send(403,{'error':'Missing write header'})
            d=self.read_json()
            if self.server.auth:
                email=string(d.get('email',''),'email',254,True);password=d.get('password','');
                if not isinstance(password,str) or not password or len(password)>256:raise Invalid('Invalid password')
                if p=='/api/register':
                    self.server.auth.register(email,password)
                    return self.send(200,{'ok':True,'message':'Check your email to confirm your account, then sign in.'})
                session=self.server.auth.login(email,password)
                val=session.get('access_token','');age=min(86400,int(session.get('expires_in',3600)))
                if not val or not re.fullmatch(r'[A-Za-z0-9_.-]+',val):raise Invalid('Invalid authentication response')
            else:
                if p=='/api/register':return self.send(404,{'error':'Registration requires Supabase Auth'})
                supplied=d.get('key','') if isinstance(d,dict) else ''
                if not isinstance(supplied,str) or not hmac.compare_digest(supplied,self.server.key): return self.send(401,{'error':'Invalid access key'})
                age=86400;t=str(int(time.time())+age);val=t+'.'+self.sign(t)
            return self.send(200,{'ok':True},headers={'Set-Cookie':f'md_session={val}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}'+('; Secure' if self.server.secure else '')})
        owner=self.owner()
        if not owner:return self.send(401,{'error':'Sign in required'})
        s=s.for_owner(owner)
        if method!='GET' and not self.browser_write(): return self.send(403,{'error':'Missing write header'})
        if method=='POST' and p=='/api/logout': return self.send(200,{'ok':True},headers={'Set-Cookie':'md_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0'+('; Secure' if self.server.secure else '')})
        if p=='/api/import' and method=='POST':
            d=self.read_json();return self.send(201,s.add(convert(d.get('payload'),d.get('profile','mydesktop'))))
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
        if p=='/api/collections':
            if method=='GET':return self.send(200,s.collections())
            if method=='POST':return self.send(201,{'name':s.add_collection(self.read_json().get('name',''))})
            if method=='DELETE':s.delete_collection(self.read_json().get('name',''));return self.send(200,{'ok':True})
        if p=='/api/pdf' and method=='POST':
            d=self.read_json(14_000_000);name,media,raw=decode_attachment(d)
            if not name.lower().endswith('.pdf') or not raw.startswith(b'%PDF'):raise Invalid('Expected PDF file')
            body=extract_pdf(raw)
            n=s.save_note({'title':d.get('title') or name[:-4],'body':body,'collection':d.get('collection',''),'tags':d.get('tags',[]),'source_url':d.get('source_url','')})
            attachment=s.attach(n['id'],name,'application/pdf',raw)
            return self.send(201,{'note':n,'attachment':attachment})
        m=re.fullmatch(r'/api/notes/([A-Za-z0-9_-]+)/attachments',p)
        if method=='POST' and m:
            name,media,raw=decode_attachment(self.read_json(14_000_000))
            return self.send(201,s.attach(m[1],name,media,raw))
        m=re.fullmatch(r'/api/attachments/([A-Za-z0-9_-]+)',p)
        if m:
            if method=='GET':
                meta,raw=s.attachment(m[1])
                return self.send(200,raw,'application/octet-stream',{'Content-Disposition':"attachment; filename*=UTF-8''"+quote(meta['filename'],safe='')})
            if method=='DELETE':s.delete_attachment(m[1]);return self.send(200,{'ok':True})
        if p=='/api/vault/export' and method=='GET':
            collection=parse_qs(urlsplit(self.path).query).get('collection',[''])[0]
            return self.send(200,export_vault(s,collection),'application/zip',{'Content-Disposition':'attachment; filename="mydesktop-vault.zip"'})
        if method=='POST' and p in ('/api/knowledge/search','/api/knowledge/index','/api/knowledge/ask'):
            d=self.read_json();collection=string(d.get('collection',''),'collection',100);consent=d.get('consent',False)
            if p.endswith('/index'):return self.send(200,self.server.ai.index(s,collection,consent))
            if p.endswith('/search'):return self.send(200,{'sources':self.server.ai.retrieve(s,d.get('query',''),collection,d.get('semantic') is True,consent)})
            return self.send(200,self.server.ai.ask(s,d.get('query',''),collection,d.get('semantic') is True,consent))
        return self.send(404,{'error':'Not found'})
    def handle_method(self,method):
        try: self.route(method)
        except Invalid as e: self.send(400,{'error':str(e)})
        except KeyError as e: self.send(404,{'error':str(e.args[0])})
        except (AttributeError,TypeError,ValueError): self.send(400,{'error':'Invalid payload'})
        except sqlite3.Error: self.send(503,{'error':'Database temporarily unavailable'})
        except Exception: self.send(503,{'error':'Service temporarily unavailable'})
    def do_GET(self): self.handle_method('GET')
    def do_POST(self): self.handle_method('POST')
    def do_PUT(self): self.handle_method('PUT')
    def do_DELETE(self): self.handle_method('DELETE')


def make_server(host,port,db,key,secure=False,dsn=None,auth=None,ai=None):
    if not auth and len(key)<24: raise ValueError('MYDESKTOP_KEY must contain at least 24 characters')
    store=Store(db,dsn);srv=ThreadingHTTPServer((host,port),Handler);srv.store=store;srv.key=key;srv.secure=secure;srv.auth=auth;srv.ai=ai or Knowledge();return srv

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8000);p.add_argument('--db',default='mydesktop.sqlite3');p.add_argument('--secure-cookie',action='store_true');a=p.parse_args()
    key=os.environ.get('MYDESKTOP_KEY','');dsn=os.environ.get('DATABASE_URL');su=os.environ.get('SUPABASE_URL');sk=os.environ.get('SUPABASE_PUBLISHABLE_KEY')
    if bool(su)!=bool(sk):p.error('Configure both SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY')
    if su and not dsn:p.error('Supabase multi-user mode requires DATABASE_URL')
    auth=SupabaseAuth(su,sk) if su else None
    if not auth and len(key)<24:p.error('Set MYDESKTOP_KEY to a random secret of at least 24 characters')
    server=make_server(a.host,a.port,a.db,key,a.secure_cookie,dsn,auth,Knowledge.env())
    print(f'MyDesktop listening at http://{a.host}:{a.port}',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
