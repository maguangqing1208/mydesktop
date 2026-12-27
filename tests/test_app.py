import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from app import make_server

KEY='a-test-key-only-for-tests-123456789'
M={'schema':'mydesktop.agent/v1','name':'Research Bot','kind':'bot','version':'1.0.0','instructions':'Research SMC','tags':['SMC']}
N={'title':'SMC note','body':'Posterior weights','collection':'Research','source_url':'https://example.com/chat','tags':['SMC']}

class Integration(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.server=make_server('127.0.0.1',0,Path(self.tmp.name)/'test.sqlite3',KEY)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.origin='http://127.0.0.1:'+str(self.server.server_port)
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(); self.tmp.cleanup()
    def req(self,path,method='GET',body=None,auth=True,extra=None):
        heads={'Content-Type':'application/json'}
        if auth: heads['Authorization']='Bearer '+KEY
        heads.update(extra or {})
        req=Request(self.origin+path,data=json.dumps(body).encode() if body is not None else None,headers=heads,method=method)
        try: r=urlopen(req,timeout=3)
        except HTTPError as e: r=e
        with r:
            raw=r.read(); data=json.loads(raw) if 'application/json' in r.headers.get('Content-Type','') else raw
            return r.status,data,r.headers
    def test_registry(self):
        self.assertEqual(self.req('/api/assets',auth=False)[0],401)
        code,created,_=self.req('/api/assets','POST',M);self.assertEqual(code,201)
        aid=created['id']; path='/api/assets/'+aid
        self.assertIsNone(self.req('/api/assets')[1][0]['versions'][0]['share'])
        self.assertEqual(self.req(path+'/versions','POST',M)[0],400)
        self.assertEqual(self.req(path+'/versions','POST',{**M,'version':'2.0.0','instructions':'New'})[0],201)
        token=self.req(path+'/share','POST',{'version':'1.0.0'})[1]['token']
        self.assertEqual(self.req(path+'/share','POST',{'version':'1.0.0'})[1]['token'],token)
        code,data,h=self.req('/api/public/'+token+'/download',auth=False)
        self.assertEqual(code,200); self.assertEqual(data['instructions'], 'Research SMC'); self.assertEqual(h['Access-Control-Allow-Origin'],'*')
        self.assertIn('attachment',h['Content-Disposition'])
        self.assertEqual(self.req('/s/'+token,auth=False)[0],200)
        self.assertEqual(self.req('/api/assets','POST',data)[0],201) # installation via manifest
        self.assertEqual(self.req(path+'/share','DELETE',{'version':'1.0.0'})[0],200)
        self.assertEqual(self.req('/api/public/'+token,auth=False)[0],404)
        new_token=self.req(path+'/share','POST',{'version':'2.0.0'})[1]['token']
        self.assertEqual(self.req(path,'DELETE')[0],200)
        self.assertEqual(self.req('/api/public/'+new_token,auth=False)[0],404)
    def test_notes_and_session(self):
        self.assertEqual(self.req('/api/notes','POST',N,auth=False)[0],401)
        status,_,h=self.req('/api/login','POST',{'key':KEY},auth=False,extra={'X-MyDesktop':'1'});self.assertEqual(status,200)
        cookie=h['Set-Cookie'].split(';')[0]; self.assertIn('HttpOnly',h['Set-Cookie'])
        self.assertEqual(self.req('/api/notes','POST',N,auth=False,extra={'Cookie':cookie})[0],403)
        status,data,_=self.req('/api/notes','POST',N,auth=False,extra={'Cookie':cookie,'X-MyDesktop':'1'});self.assertEqual(status,201)
        nid=data['id'];self.assertEqual(self.req('/api/notes',auth=False)[0],401)
        self.assertEqual(self.req('/api/notes/'+nid,'PUT',{**N,'body':'Updated'})[0],200)
        self.assertEqual(self.req('/api/notes')[1][0]['body'],'Updated')
        self.assertEqual(self.req('/api/notes/'+nid,'DELETE')[0],200)
        self.assertEqual(self.req('/api/notes')[1],[])
    def test_validation(self):
        for bad in ({**M,'api_key':'my-secret'},{**M,'source_url':'javascript:alert(1)'},{**M,'name':''},{**M,'kind':'invalid'},[]):
            self.assertEqual(self.req('/api/assets','POST',bad)[0],400)
        self.assertEqual(self.req('/api/notes','POST',{**N,'body':''})[0],400)
        self.assertEqual(self.req('/api/notes','POST',{**N,'source_url':'https://user:password@example.com'})[0],400)
        self.assertEqual(self.req('/api/login','POST',{'key':KEY},auth=False)[0],403)
        self.assertEqual(self.req('/api/login','POST',{'key':'wrong'},auth=False,extra={'X-MyDesktop':'1'})[0],401)
        self.assertEqual(self.req('/api/public/nonexistent',auth=False)[0],404)
    def test_persistence(self):
        self.req('/api/notes','POST',N)
        from app import Store
        self.assertEqual(Store(Path(self.tmp.name)/'test.sqlite3').notes()[0]['title'],N['title'])

if __name__=='__main__': unittest.main()
