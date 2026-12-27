"""Optional automation client. Credentials stay in environment, not URLs."""
import argparse
import json
import os
import sys
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlsplit
from urllib.error import HTTPError

def request(url,method='GET',data=None,token=None):
    u=urlsplit(url)
    if u.scheme!='https' and not(u.scheme=='http' and u.hostname in ('localhost','127.0.0.1','::1')):raise ValueError('Use HTTPS for remote servers')
    headers={}
    if data is not None:headers['Content-Type']='application/json'
    if token:headers['Authorization']='Bearer '+token
    with urlopen(Request(url,data=json.dumps(data).encode() if data is not None else None,method=method,headers=headers),timeout=40) as r:return r.read()

def main():
    p=argparse.ArgumentParser(description='MyDesktop CLI')
    p.add_argument('--url',default=os.getenv('MYDESKTOP_URL','http://127.0.0.1:8000'))
    sub=p.add_subparsers(dest='cmd',required=True)
    for name in ('push-agent','push-note'):
        q=sub.add_parser(name);q.add_argument('file')
    q=sub.add_parser('download');q.add_argument('share');q.add_argument('output')
    q=sub.add_parser('export');q.add_argument('output')
    sub.add_parser('list-agents');sub.add_parser('list-notes')
    a=p.parse_args();origin=a.url.rstrip('/');key=os.getenv('MYDESKTOP_TOKEN') or os.getenv('MYDESKTOP_KEY')
    try:
        if a.cmd=='download':
            u=urlsplit(a.share);path=u.path
            if path.startswith('/s/'):path='/api/public/'+path.split('/')[2]+'/download'
            raw=request(u._replace(path=path,fragment='',query='').geturl());Path(a.output).write_bytes(raw);return
        if not key:raise ValueError('Set MYDESKTOP_TOKEN (or local MYDESKTOP_KEY)')
        if a.cmd=='export':Path(a.output).write_bytes(request(origin+'/api/vault/export',token=key));return
        target='/api/assets' if a.cmd.endswith('agent') or a.cmd=='list-agents' else '/api/notes'
        data=json.loads(Path(a.file).read_text(encoding='utf-8')) if a.cmd.startswith('push') else None
        print(json.dumps(json.loads(request(origin+target,'POST' if data is not None else 'GET',data,key)),ensure_ascii=False,indent=2))
    except (HTTPError,ValueError,OSError) as e:print('MyDesktop request failed:',e,file=sys.stderr);sys.exit(1)
if __name__=='__main__':main()
