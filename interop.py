"""Explicit configuration import profiles; never fetch data from private platforms."""
from common import Invalid,reject_credentials,clean_manifest

def convert(payload,profile='mydesktop'):
    if not isinstance(payload,dict):raise Invalid('Expected JSON object')
    reject_credentials(payload)
    if profile=='mydesktop':return clean_manifest(payload)
    if profile=='openai-assistant':
        # For an authorized, user-supplied Assistant-style JSON object only.
        tools=[]
        for t in payload.get('tools',[]):
            if not isinstance(t,dict):raise Invalid('Invalid assistant tool')
            kind=t.get('type','tool')
            name=(t.get('function') or {}).get('name','') if kind=='function' else ''
            tools.append(kind+(':'+name if name else ''))
        return clean_manifest({'name':payload.get('name') or 'Imported Assistant','kind':'agent','version':'1.0.0','description':payload.get('description') or '',
            'model':payload.get('model') or '','instructions':payload.get('instructions') or '','source_platform':'OpenAI Assistant JSON','source_url':'','tools':tools})
    if profile=='dify-json':
        app=payload.get('app') or {};config=payload.get('model_config') or {};model=config.get('model') or {}
        if not isinstance(app,dict) or not app.get('name'):raise Invalid('Dify JSON profile requires an app object with name')
        nodes=(payload.get('workflow') or {}).get('graph',{}).get('nodes',[])
        tools=[str(n.get('data',{}).get('title') or n.get('data',{}).get('type') or 'workflow node') for n in nodes if isinstance(n,dict)]
        instructions=config.get('pre_prompt') or config.get('prompt_template') or ''
        if isinstance(instructions,list):instructions='\n'.join(str(x.get('text','')) for x in instructions if isinstance(x,dict))
        return clean_manifest({'name':app['name'],'kind':'bot' if app.get('mode') in ('chat','agent-chat') else 'agent','version':'1.0.0','description':(app.get('description') or '')+'\n[Imported metadata only; workflow must be recreated on the destination.]','model':model.get('name','') if isinstance(model,dict) else str(model),'instructions':instructions,'source_platform':'Dify JSON export','tools':tools})
    raise Invalid('Unsupported import profile')
