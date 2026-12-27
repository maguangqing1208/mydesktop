"""SQLite for local use; optional Supabase/PostgreSQL with owner-scoped rows."""
import gzip
import json
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

class Database:
    def __init__(self, path, dsn=None):
        self.path=path
        self.dsn=dsn
    @contextmanager
    def connect(self):
        if self.dsn:
            import psycopg
            from psycopg.rows import dict_row
            with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=10, prepare_threshold=None) as c:
                c.execute('SET search_path TO mydesktop_private, extensions, pg_catalog')
                yield Connection(c,True)
        else:
            c=sqlite3.connect(self.path,timeout=15)
            c.row_factory=sqlite3.Row
            c.execute('PRAGMA foreign_keys=ON')
            try:
                with c: yield Connection(c,False)
            finally: c.close()
    def initialize(self):
        if self.dsn:
            import psycopg
            with psycopg.connect(self.dsn,connect_timeout=10) as c:
                c.execute('CREATE SCHEMA IF NOT EXISTS mydesktop_private')
                c.execute('REVOKE ALL ON SCHEMA mydesktop_private FROM PUBLIC')
                c.execute('CREATE SCHEMA IF NOT EXISTS extensions')
                c.execute('CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions')
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY, created DOUBLE PRECISION NOT NULL, owner TEXT NOT NULL DEFAULT \'local\')')
            c.execute('CREATE TABLE IF NOT EXISTS versions(asset_id TEXT REFERENCES assets(id) ON DELETE CASCADE, version TEXT, manifest TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, PRIMARY KEY(asset_id, version))')
            c.execute('CREATE TABLE IF NOT EXISTS shares(token TEXT PRIMARY KEY, asset_id TEXT, version TEXT, FOREIGN KEY(asset_id,version) REFERENCES versions(asset_id,version) ON DELETE CASCADE, UNIQUE(asset_id,version))')
            c.execute('CREATE TABLE IF NOT EXISTS notes(id TEXT PRIMARY KEY, payload TEXT NOT NULL, created DOUBLE PRECISION NOT NULL, updated DOUBLE PRECISION NOT NULL, owner TEXT NOT NULL DEFAULT \'local\')')
            if not self.dsn:
                for name in ('assets','notes'):
                    if 'owner' not in [r['name'] for r in c.execute('PRAGMA table_info('+name+')').fetchall()]:
                        c.execute("ALTER TABLE "+name+" ADD COLUMN owner TEXT NOT NULL DEFAULT 'local'")
            c.execute('CREATE TABLE IF NOT EXISTS collections(owner TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(owner,name))')
            c.execute('CREATE TABLE IF NOT EXISTS note_assets(note_id TEXT REFERENCES notes(id) ON DELETE CASCADE, asset_id TEXT REFERENCES assets(id) ON DELETE CASCADE, PRIMARY KEY(note_id,asset_id))')
            binary='BYTEA' if self.dsn else 'BLOB'
            vector='vector' if self.dsn else 'TEXT'
            c.execute(f'CREATE TABLE IF NOT EXISTS attachments(id TEXT PRIMARY KEY, owner TEXT NOT NULL, note_id TEXT REFERENCES notes(id) ON DELETE CASCADE, filename TEXT NOT NULL, media TEXT NOT NULL, raw_size INTEGER NOT NULL, compressed {binary} NOT NULL, created DOUBLE PRECISION NOT NULL)')
            c.execute(f'CREATE TABLE IF NOT EXISTS chunks(note_id TEXT REFERENCES notes(id) ON DELETE CASCADE, idx INTEGER, content TEXT NOT NULL, embedding {vector}, model TEXT, PRIMARY KEY(note_id,idx))')
            c.execute('CREATE INDEX IF NOT EXISTS assets_owner_idx ON assets(owner)')
            c.execute('CREATE INDEX IF NOT EXISTS notes_owner_idx ON notes(owner)')
            c.execute('CREATE INDEX IF NOT EXISTS attachments_owner_idx ON attachments(owner)')
            if self.dsn:
                c.execute('REVOKE ALL ON ALL TABLES IN SCHEMA mydesktop_private FROM PUBLIC')
                # Dedicated private schema, no PostgREST exposure. App enforces owner filters.

class Connection:
    def __init__(self,c,pg): self.c=c; self.pg=pg
    def execute(self,sql,values=()):
        return self.c.execute(sql.replace('?','%s') if self.pg else sql,values)

def js(d):return json.dumps(d,ensure_ascii=False,separators=(',',':'))
def now():return time.time()
def new_id():
    import secrets
    return secrets.token_urlsafe(18)

def chunks(text, size=1100, overlap=180):
    text=text.strip()
    if not text:return []
    return [text[i:i+size] for i in range(0,len(text),size-overlap)][:250]

class Store:
    def __init__(self,path,dsn=None,owner='local',db=None):
        self.owner=owner;self.database=db or Database(path,dsn)
        if db is None:self.database.initialize()
    def for_owner(self,owner):
        return Store(None,owner=owner,db=self.database)
    def db(self):return self.database.connect()
    def assets(self):
        with self.db() as c:
            rows=c.execute('SELECT v.*,s.token FROM versions v JOIN assets a ON a.id=v.asset_id LEFT JOIN shares s ON s.asset_id=v.asset_id AND s.version=v.version WHERE a.owner=? ORDER BY v.created DESC,v.version DESC',(self.owner,)).fetchall()
        out={}
        for r in rows:
            a=out.setdefault(r['asset_id'],{'id':r['asset_id'],'versions':[]})
            a['versions'].append({'manifest':json.loads(r['manifest']),'created':r['created'],'share':r['token']})
        return list(out.values())
    def add(self,d,asset_id=None):
        from common import clean_manifest,reject_credentials,Invalid
        reject_credentials(d);m=clean_manifest(d)
        with self.db() as c:
            if asset_id:
                if not c.execute('SELECT 1 FROM assets WHERE id=? AND owner=?',(asset_id,self.owner)).fetchone():raise KeyError('Asset not found')
            else:
                asset_id=new_id();c.execute('INSERT INTO assets(id,created,owner) VALUES(?,?,?)',(asset_id,now(),self.owner))
            r=c.execute('INSERT INTO versions VALUES(?,?,?,?) ON CONFLICT DO NOTHING',(asset_id,m['version'],js(m),now()))
            if not r.rowcount:raise Invalid('This version already exists; choose another version')
            if m['collection']:c.execute('INSERT INTO collections VALUES(?,?) ON CONFLICT DO NOTHING',(self.owner,m['collection']))
        return {'id':asset_id,'manifest':m}
    def publish(self,aid,version):
        with self.db() as c:
            if not c.execute('SELECT 1 FROM versions v JOIN assets a ON a.id=v.asset_id WHERE a.id=? AND a.owner=? AND v.version=?',(aid,self.owner,version)).fetchone():raise KeyError('Version not found')
            c.execute('INSERT INTO shares VALUES(?,?,?) ON CONFLICT DO NOTHING',(new_id(),aid,version))
            return c.execute('SELECT token FROM shares WHERE asset_id=? AND version=?',(aid,version)).fetchone()['token']
    def revoke(self,aid,version):
        with self.db() as c:c.execute('DELETE FROM shares WHERE asset_id IN (SELECT id FROM assets WHERE id=? AND owner=?) AND version=?',(aid,self.owner,version))
    def public(self,token):
        with self.db() as c:r=c.execute('SELECT manifest FROM shares JOIN versions USING(asset_id,version) WHERE token=?',(token,)).fetchone()
        if not r:raise KeyError('Link not found or revoked')
        return json.loads(r['manifest'])
    def remove(self,aid):
        with self.db() as c:c.execute('DELETE FROM assets WHERE id=? AND owner=?',(aid,self.owner))
    def notes(self):
        with self.db() as c:
            rows=c.execute('SELECT * FROM notes WHERE owner=? ORDER BY updated DESC,id DESC',(self.owner,)).fetchall()
            links=c.execute('SELECT l.note_id,l.asset_id FROM note_assets l JOIN notes n ON n.id=l.note_id JOIN assets a ON a.id=l.asset_id WHERE n.owner=? AND a.owner=?',(self.owner,self.owner)).fetchall()
            attachments=c.execute('SELECT id,note_id,filename,media,raw_size,length(compressed) AS compressed_size,created FROM attachments WHERE owner=? ORDER BY created',(self.owner,)).fetchall() if not c.pg else c.execute('SELECT id,note_id,filename,media,raw_size,octet_length(compressed) AS compressed_size,created FROM attachments WHERE owner=? ORDER BY created',(self.owner,)).fetchall()
        by_note={};by_attach={}
        for l in links:by_note.setdefault(l['note_id'],[]).append(l['asset_id'])
        for a in attachments:by_attach.setdefault(a['note_id'],[]).append(dict(a))
        return [{'id':r['id'],'created':r['created'],'updated':r['updated'],**json.loads(r['payload']),'asset_ids':by_note.get(r['id'],[]),'attachments':by_attach.get(r['id'],[])} for r in rows]
    def save_note(self,d,nid=None):
        from common import note,Invalid
        n=note(d);assets=d.get('asset_ids',[])
        if not isinstance(assets,list) or len(assets)>100 or any(not isinstance(x,str) for x in assets):raise Invalid('Invalid asset links')
        assets=list(dict.fromkeys(assets));t=now()
        with self.db() as c:
            if nid:
                if not c.execute('UPDATE notes SET payload=?,updated=? WHERE id=? AND owner=?',(js(n),t,nid,self.owner)).rowcount:raise KeyError('Note not found')
            else:
                nid=new_id();c.execute('INSERT INTO notes(id,payload,created,updated,owner) VALUES(?,?,?,?,?)',(nid,js(n),t,t,self.owner))
            c.execute('DELETE FROM note_assets WHERE note_id=?',(nid,))
            for aid in assets:
                if not c.execute('SELECT 1 FROM assets WHERE id=? AND owner=?',(aid,self.owner)).fetchone():raise Invalid('Unknown asset in workspace')
                c.execute('INSERT INTO note_assets VALUES(?,?)',(nid,aid))
            if n['collection']:c.execute('INSERT INTO collections VALUES(?,?) ON CONFLICT DO NOTHING',(self.owner,n['collection']))
            c.execute('DELETE FROM chunks WHERE note_id=?',(nid,))
            for idx,content in enumerate(chunks(n['title']+'\n'+n['body'])):c.execute('INSERT INTO chunks(note_id,idx,content) VALUES(?,?,?)',(nid,idx,content))
        return {'id':nid,**n,'asset_ids':assets}
    def delete_note(self,nid):
        with self.db() as c:c.execute('DELETE FROM notes WHERE id=? AND owner=?',(nid,self.owner))
    def collections(self):
        names={n['collection'] for n in self.notes() if n['collection']}
        names.update(a['versions'][0]['manifest'].get('collection','') for a in self.assets() if a['versions'][0]['manifest'].get('collection'))
        with self.db() as c:names.update(r['name'] for r in c.execute('SELECT name FROM collections WHERE owner=?',(self.owner,)).fetchall())
        return sorted(names,key=str.casefold)
    def add_collection(self,name):
        from common import string,Invalid
        name=string(name,'folder',100,True)
        if any(x.strip() in ('','.','..') for x in name.split('/')):raise Invalid('Use non-empty folder names')
        with self.db() as c:c.execute('INSERT INTO collections VALUES(?,?) ON CONFLICT DO NOTHING',(self.owner,name))
        return name
    def delete_collection(self,name):
        from common import Invalid
        if any(n['collection']==name or n['collection'].startswith(name+'/') for n in self.notes()) or any(a['versions'][0]['manifest'].get('collection','')==name or a['versions'][0]['manifest'].get('collection','').startswith(name+'/') for a in self.assets()):raise Invalid('Move the notes and assets before deleting this folder')
        with self.db() as c:c.execute('DELETE FROM collections WHERE owner=? AND name=?',(self.owner,name))
    def attach(self,nid,filename,media,raw):
        from common import Invalid
        if not raw or len(raw)>10_000_000:raise Invalid('Attachment must be 1 byte to 10 MB')
        fid=new_id();z=gzip.compress(raw,compresslevel=6)
        with self.db() as c:
            if not c.execute('SELECT 1 FROM notes WHERE id=? AND owner=?',(nid,self.owner)).fetchone():raise KeyError('Note not found')
            c.execute('INSERT INTO attachments VALUES(?,?,?,?,?,?,?,?)',(fid,self.owner,nid,filename,media,len(raw),z,now()))
        return {'id':fid,'filename':filename,'raw_size':len(raw),'compressed_size':len(z)}
    def attachment(self,fid):
        with self.db() as c:r=c.execute('SELECT * FROM attachments WHERE id=? AND owner=?',(fid,self.owner)).fetchone()
        if not r:raise KeyError('Attachment not found')
        return dict(r),gzip.decompress(bytes(r['compressed']))
    def delete_attachment(self,fid):
        with self.db() as c:c.execute('DELETE FROM attachments WHERE id=? AND owner=?',(fid,self.owner))
    def indexed_chunks(self,collection=''):
        ns={n['id']:n for n in self.notes() if not collection or n['collection']==collection or n['collection'].startswith(collection+'/')}
        with self.db() as c:
            rows=c.execute('SELECT ch.* FROM chunks ch JOIN notes n ON n.id=ch.note_id WHERE n.owner=?',(self.owner,)).fetchall()
            # Existing V1 notes have no chunks; create on first retrieval.
            present={r['note_id'] for r in rows}
            for nid,n in ns.items():
                if nid not in present:
                    for idx,txt in enumerate(chunks(n['title']+'\n'+n['body'])):c.execute('INSERT INTO chunks(note_id,idx,content) VALUES(?,?,?) ON CONFLICT DO NOTHING',(nid,idx,txt))
            rows=c.execute('SELECT ch.* FROM chunks ch JOIN notes n ON n.id=ch.note_id WHERE n.owner=?',(self.owner,)).fetchall()
        return [{**dict(r),'title':ns[r['note_id']]['title'],'source_url':ns[r['note_id']]['source_url'],'collection':ns[r['note_id']]['collection']} for r in rows if r['note_id'] in ns]
    def update_vectors(self,items,model):
        # Avoid indexing a stale chunk if the note changed during an external request.
        with self.db() as c:
            for row,vec in items:
                val=js(vec)
                sql='UPDATE chunks SET embedding='+('CAST(? AS vector)' if c.pg else '?')+',model=? WHERE note_id=? AND idx=? AND content=? AND note_id IN (SELECT id FROM notes WHERE owner=?)'
                c.execute(sql,(val,model,row['note_id'],row['idx'],row['content'],self.owner))
