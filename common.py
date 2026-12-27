import re
from urllib.parse import urlsplit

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
            'tags':tags(d.get('tags',[])),'collection':string(d.get('collection',''),'collection',100)}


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
            'collection':string(d.get('collection',''),'collection',100), 'tags':tags(d.get('tags',[]))}


