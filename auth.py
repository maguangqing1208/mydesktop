"""Supabase Auth mode; validate every access token with the configured project."""
import json
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlsplit
from common import Invalid

class SupabaseAuth:
    def __init__(self,url,key):
        p=urlsplit(url)
        if p.scheme!='https' or not p.hostname or p.path not in ('','/') or p.query or p.fragment or p.username:raise ValueError('SUPABASE_URL must be an HTTPS origin')
        self.url=url.rstrip('/')+'/auth/v1';self.key=key
    def call(self,path,method='GET',data=None,token=None):
        h={'apikey':self.key,'Content-Type':'application/json'}
        if token:h['Authorization']='Bearer '+token
        try:
            with urlopen(Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method),timeout=12) as r:return json.load(r)
        except HTTPError as e:
            if e.code in (400,401,403,422,429):raise Invalid('Authentication failed or is rate limited. Confirm email and credentials.') from e
            raise
    def login(self,email,password):
        return self.call('/token?grant_type=password','POST',{'email':email,'password':password})
    def register(self,email,password):
        return self.call('/signup','POST',{'email':email,'password':password})
    def owner(self,token):
        if not token:return None
        try:
            u=self.call('/user',token=token)
            return u.get('id') if isinstance(u.get('id'),str) else None
        except Exception:return None
