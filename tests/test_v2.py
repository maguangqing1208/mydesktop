import base64
import gzip
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from app import Store,make_server
from knowledge import Knowledge,export_vault,extract_pdf
from common import Invalid
import test_app
KEY=test_app.KEY

class VaultTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Store(Path(self.tmp.name)/'vault.sqlite3');self.a=self.root.for_owner('alice');self.b=self.root.for_owner('bob')
    def tearDown(self):self.tmp.cleanup()
    def test_owner_boundary(self):
        asset=self.a.add({'name':'Private assistant'})['id']
        n=self.a.save_note({'title':'private','body':'secret content','collection':'work/research','asset_ids':[asset]})
        self.assertEqual(self.b.notes(),[]);self.assertEqual(self.b.assets(),[])
        self.assertEqual(self.b.collections(),[])
        with self.assertRaises(Invalid):self.b.save_note({'title':'forbidden','body':'x','asset_ids':[asset]})
        with self.assertRaises(KeyError):self.b.save_note({'title':'forbidden','body':'x'},n['id'])
        with self.assertRaises(KeyError):self.b.publish(asset,'1.0.0')
        self.b.remove(asset);self.b.delete_note(n['id'])
        self.assertEqual(len(self.a.notes()),1)
        self.assertIn('work/research',self.a.collections())
        token=self.a.publish(asset,'1.0.0')
        self.assertEqual(self.b.public(token)['name'],'Private assistant')
    def test_compression_archive_and_links(self):
        asset=self.a.add({'name':'Agent'})['id'];n=self.a.save_note({'title':'Notes','body':'[[other]]\nhello','collection':'Lab/Notes','asset_ids':[asset]})
        raw=b'abc '*10000;f=self.a.attach(n['id'],'source.txt','text/plain',raw)
        self.assertLess(f['compressed_size'],len(raw));self.assertEqual(self.a.attachment(f['id'])[1],raw)
        with self.assertRaises(KeyError):self.b.attachment(f['id'])
        with self.assertRaises(ValueError):self.a.delete_collection('Lab/Notes')
        with zipfile.ZipFile(io.BytesIO(export_vault(self.a,'Lab'))) as z:
            self.assertTrue(any(x.endswith('.md') for x in z.namelist()));self.assertTrue(any(x.startswith('agents/') for x in z.namelist()))
            self.assertEqual(z.read(next(x for x in z.namelist() if x.startswith('attachments/'))),raw)
        self.a.delete_note(n['id'])
        with self.assertRaises(KeyError):self.a.attachment(f['id'])
        self.a.delete_collection('Lab/Notes');self.assertEqual(self.a.collections(),[])
    def test_search_and_ai_opt_in(self):
        self.a.save_note({'title':'Topic','body':'Sequential Monte Carlo particle filtering resampling','collection':'Research'})
        self.b.save_note({'title':'Private other','body':'particle filtering','collection':'Research'})
        self.assertEqual([x['title'] for x in Knowledge().retrieve(self.a,'particle filtering','Research')],['Topic'])
        ai=Knowledge('https://example.invalid','','embed','chat')
        def call(path,body):
            if path=='/embeddings':return {'data':[{'index':i,'embedding':[1.0,0.0]} for i in range(len(body['input']))]}
            return {'choices':[{'message':{'content':'Answer [1]'}}]}
        ai.call=call
        with self.assertRaises(Invalid):ai.index(self.a,'Research',False)
        self.assertEqual(ai.index(self.a,'Research',True)['indexed'],1)
        self.assertEqual(ai.retrieve(self.a,'filter','Research',True,True)[0]['title'],'Topic')
        self.assertEqual(ai.ask(self.a,'particle','Research',False,True)['answer'],'Answer [1]')
        n=self.a.notes()[0];self.a.save_note({**n,'body':'changed'},n['id'])
        with self.assertRaises(Invalid):ai.retrieve(self.a,'filter','Research',True,True)
    def test_pdf_extract(self):
        try:
            from reportlab.pdfgen.canvas import Canvas
        except ImportError:self.skipTest('reportlab not installed')
        b=io.BytesIO();c=Canvas(b);c.drawString(72,700,'Research source');c.save()
        self.assertIn('Research source',extract_pdf(b.getvalue()))
    def test_migrate_v1(self):
        import sqlite3
        p=Path(self.tmp.name)/'v1.sqlite3';c=sqlite3.connect(p)
        c.executescript('CREATE TABLE assets(id TEXT PRIMARY KEY,created INTEGER NOT NULL);CREATE TABLE notes(id TEXT PRIMARY KEY,payload TEXT NOT NULL,created INTEGER NOT NULL,updated INTEGER NOT NULL);')
        c.execute('INSERT INTO notes VALUES(?,?,?,?)',('old',json.dumps({'title':'old','body':'old body','collection':'old','source_url':'','source_platform':'','tags':[]}),1,1));c.commit();c.close()
        s=Store(p);self.assertEqual(s.notes()[0]['title'],'old');self.assertEqual(len(s.indexed_chunks()),1)

class ApiV2(unittest.TestCase):
    setUp=test_app.Integration.setUp
    tearDown=test_app.Integration.tearDown
    req=test_app.Integration.req
    def test_v2_http(self):
        self.assertEqual(self.req('/api/collections','POST',{'name':'Documents/Test'})[0],201)
        self.assertEqual(self.req('/api/collections')[1],['Documents/Test'])
        a=self.req('/api/assets','POST',{'name':'Agent'})[1]['id']
        n=self.req('/api/notes','POST',{'title':'Test','body':'Some data','collection':'Documents/Test','asset_ids':[a]})[1]['id']
        raw=b'a'*3000
        status,meta,_=self.req('/api/notes/'+n+'/attachments','POST',{'filename':'raw.txt','media':'text/plain','data':base64.b64encode(raw).decode()})
        self.assertEqual(status,201);self.assertEqual(self.req('/api/attachments/'+meta['id'])[1],raw)
        self.assertEqual(self.req('/api/attachments/'+meta['id'],auth=False)[0],401)
        self.assertEqual(self.req('/api/knowledge/search','POST',{'query':'data'})[1]['sources'][0]['title'],'Test')
        self.assertEqual(self.req('/api/vault/export',auth=False)[0],401)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(self.req('/api/vault/export')[1])))


class AdapterTests(unittest.TestCase):
    def test_import_profiles(self):
        from interop import convert
        a=convert({'name':'Assistant','object':'assistant','model':'model-x','instructions':'x','tools':[{'type':'function','function':{'name':'search'}}]},'openai-assistant')
        self.assertEqual(a['tools'],['function:search'])
        d=convert({'app':{'name':'Dify','mode':'chat'},'model_config':{'pre_prompt':'hi','model':{'name':'some-model'}}},'dify-json')
        self.assertEqual(d['kind'],'bot');self.assertEqual(d['instructions'],'hi')
        with self.assertRaises(Invalid):convert({'name':'X','api_key':'secret'},'openai-assistant')

if __name__=='__main__':unittest.main()
