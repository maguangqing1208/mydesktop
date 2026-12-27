'use strict';
const $ = s => document.querySelector(s);
const E = (tag, props={}, ...children) => {
  const e=document.createElement(tag);
  for(const [k,v] of Object.entries(props)) {
    if(k==='class') e.className=v; else if(k==='text') e.textContent=v;
    else if(k.startsWith('on')) e.addEventListener(k.slice(2),v);
    else if(v!==undefined && v!==null) e.setAttribute(k,v);
  }
  for(const c of children.flat()) if(c!==null && c!==undefined) e.append(c instanceof Node?c:document.createTextNode(String(c)));
  return e;
};
const B=(text,fn,cls='secondary')=>E('button',{type:'button',class:cls,onclick:()=>Promise.resolve().then(fn).catch(err=>notify(err.message))},text);
const state={assets:[],notes:[],collections:[],tab:'assets',query:'',filter:'',pending:null,selected:null,config:{auth:'local'}};
const lists=v=>(v||'').split(/[,，\n]/).map(x=>x.trim()).filter(Boolean);
const date=t=>new Date(t*1000).toLocaleDateString();
const link=token=>location.origin+'/s/'+token;
const publicAPI=token=>location.origin+'/api/public/'+token+'/download';
let toastTimer;
function notify(message){$('#toast').textContent=message;$('#toast').classList.remove('hidden');clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.add('hidden'),4200);}
async function api(path,method='GET',data){
  const r=await fetch(path,{method,headers:{'Content-Type':'application/json','X-MyDesktop':'1'},body:data===undefined?undefined:JSON.stringify(data)});
  const d=await r.json();if(!r.ok)throw new Error(d.error||'请求失败');return d;
}
async function refresh(){[state.assets,state.notes,state.collections]=await Promise.all([api('/api/assets'),api('/api/notes'),api('/api/collections')]);$('#nav-assets').textContent=state.assets.length;$('#nav-notes').textContent=state.notes.length;render();}
function download(data,name){const u=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=E('a',{href:u,download:name});a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);}
async function copy(text){try{await navigator.clipboard.writeText(text);notify('已复制链接');}catch{window.prompt('复制以下链接',text);}}
function switchTab(tab){state.tab=tab;state.query='';state.filter='';render();}
function head(title,sub,actions){return E('div',{class:'page-head'},E('div',{},E('h1',{},title),E('p',{class:'subtitle'},sub)),E('div',{class:'actions'},actions));}
function pills(tags){return E('div',{class:'pills'},(tags||[]).map(t=>E('span',{class:'pill'},t)));}
function empty(title,sub,button){return E('div',{class:'empty'},E('h3',{},title),E('p',{},sub),button);}
function matches(obj){return JSON.stringify(obj).toLowerCase().includes(state.query.toLowerCase());}
function toolbar(placeholder,options){const input=E('input',{type:'search',placeholder,'aria-label':placeholder,value:state.query,oninput:e=>{state.query=e.target.value;renderList();}});const sel=E('select',{'aria-label':'筛选',onchange:e=>{state.filter=e.target.value;renderList();}},options.map(([v,t])=>E('option',{value:v},t)));sel.value=state.filter;return E('div',{class:'toolbar'},input,sel);}
function render(){const c=$('#content');c.replaceChildren();document.querySelectorAll('[data-tab]').forEach(x=>x.classList.toggle('active',x.dataset.tab===state.tab));$('#crumb').textContent={assets:'Bot & Agent',notes:'知识库',connect:'跨平台连接'}[state.tab];
  if(state.tab==='assets'){
    const all=state.assets;const versions=all.flatMap(a=>a.versions);c.append(head('Bot & Agent 仓库','管理、版本化与分享你的 AI 助手。',[B('导入',()=>importDialog()),B('+ 新建资产',()=>assetDialog(),'primary')]),E('div',{class:'stats'},[['资产',all.length],['版本',versions.length],['已发布',versions.filter(v=>v.share).length]].map(([x,y])=>E('div',{class:'stat'},E('span',{},x),E('b',{},y)))),toolbar('搜索名称、平台、标签…',[['','全部类型'],['agent','Agent'],['bot','Bot'],...state.collections.map(x=>['folder:'+x,'分类：'+x])]),E('div',{id:'items'}));renderList();
  }else if(state.tab==='notes'){
    renderVault(c);
  }else renderConnect(c);
}
function renderList(){const box=$('#items');if(!box)return;box.replaceChildren();if(state.tab==='assets'){
 const items=state.assets.filter(a=>(!state.filter||(state.filter.startsWith('folder:')?(a.versions[0].manifest.collection||'')===state.filter.slice(7):a.versions[0].manifest.kind===state.filter))&&a.versions.some(v=>matches(v.manifest)));
 box.append(items.length?E('div',{class:'grid'},items.map(assetCard)):empty('暂无匹配资产','创建 Agent，或通过分享链接导入已发布的资产。',B('+ 新建资产',()=>assetDialog(),'primary')));
 }else{
 const items=state.notes.filter(n=>(!state.filter||n.collection===state.filter)&&matches(n));
 box.append(items.length?E('div',{class:'grid'},items.map(noteCard)):empty('尚无匹配笔记','在大模型页面选择想要保存的文字，或创建自己的研究笔记。',B('+ 新建笔记',()=>noteDialog(),'primary')));
 }}
function assetCard(a){const latest=a.versions[0].manifest;return E('article',{class:'asset'},E('div',{class:'asset-top'},E('span',{class:'asset-icon'},latest.kind==='bot'?'▣':'◇'),E('div',{},E('h3',{},latest.name),E('p',{},latest.source_platform||'自定义资产')),E('span',{class:'pill'},latest.kind.toUpperCase())),E('p',{class:'desc'},latest.description||'暂无描述'),pills([...(latest.collection?[latest.collection]:[]),...latest.tags]),latest.source_url?E('a',{href:latest.source_url,target:'_blank',rel:'noopener noreferrer'},'打开原平台 ↗'):null,E('div',{class:'versions'},a.versions.map(v=>E('div',{class:'version'},E('strong',{},'v'+v.manifest.version),v.share?E('span',{class:'published'},'已发布'):E('span',{class:'muted'},'私有'),B('查看',()=>inspect(v.manifest)),B('下载',()=>download(v.manifest,'agent.json')),v.share?[B('复制链接',()=>copy(link(v.share))),B('撤销',async()=>{await api('/api/assets/'+a.id+'/share','DELETE',{version:v.manifest.version});await refresh();notify('已撤销链接');},'danger')]:B('发布',async()=>{if(!confirm('公开此版本的全部清单内容（包括指令和原始链接）？请确认没有密钥、私密资料或受限资源。'))return;const r=await api('/api/assets/'+a.id+'/share','POST',{version:v.manifest.version});await refresh();await copy(link(r.token));},'primary')))),E('div',{class:'actions'},B('+ 新版本',()=>assetDialog(latest,a.id)),B('删除资产',async()=>{if(!confirm('删除资产及所有版本、撤销全部共享链接？'))return;await api('/api/assets/'+a.id,'DELETE');await refresh();},'danger')));}
function noteCard(n){return E('article',{class:'note'},E('div',{class:'note-meta'},E('span',{class:'pill'},n.collection),E('span',{},n.source_platform||'个人笔记'),E('span',{},date(n.updated))),E('h3',{},n.title),E('div',{class:'desc'},n.body),pills(n.tags),n.source_url?E('a',{href:n.source_url,target:'_blank',rel:'noopener noreferrer'},'查看原始内容 ↗'):null,E('div',{class:'actions'},B('阅读 / 编辑',()=>noteDialog(n)),B('删除',async()=>{if(confirm('删除这条笔记？')){await api('/api/notes/'+n.id,'DELETE');await refresh();}},'danger')));}
function field(label,name,value='',type='text',required=false){let input=type==='textarea'?E('textarea',{name,rows:5},value):type==='kind'?E('select',{name},E('option',{value:'agent'},'Agent'),E('option',{value:'bot'},'Bot')):E('input',{name,type,value});if(type==='kind')input.value=value;if(required)input.required=true;return E('label',{},label,input);}
function modal(title,fields,save,saveLabel='保存'){const d=$('#editor');$('#editor-title').textContent=title;$('#fields').replaceChildren(...fields);$('#edit-error').textContent='';$('#save').textContent=saveLabel;$('#save').hidden=!save;$('#edit-form').onsubmit=async e=>{e.preventDefault();if(!save)return;$('#save').disabled=true;try{await save(Object.fromEntries(new FormData(e.target)));d.close();}catch(err){$('#edit-error').textContent=err.message;}finally{$('#save').disabled=false;}};d.showModal();}
function assetDialog(m={},id){modal(id?'发布新版本':'新建 Bot / Agent',[E('div',{class:'warning'},'只保存你有权迁移的配置。不要填写 API 密钥、凭证或私人对话。'),E('div',{class:'row2'},field('类型','kind',m.kind||'agent','kind'),field('版本','version',id?'':m.version||'1.0.0','text',true)),field('名称','name',m.name,'text',true),field('描述','description',m.description,'textarea'),E('div',{class:'row2'},field('来源平台','source_platform',m.source_platform),field('模型','model',m.model)),field('原平台链接','source_url',m.source_url,'url'),field('系统指令 / 工作流程','instructions',m.instructions,'textarea'),field('工具或依赖（逗号分隔）','tools',(m.tools||[]).join(', ')),field('知识分类（用 / 创建子文件夹）','collection',m.collection||''),field('标签（逗号分隔）','tags',(m.tags||[]).join(', '))],async v=>{if(!id&&state.pending?.kind==='asset')state.pending=null;await api(id?'/api/assets/'+id+'/versions':'/api/assets','POST',{...v,schema:'mydesktop.agent/v1',tools:lists(v.tools),tags:lists(v.tags)});await refresh();notify('资产已保存');});}
function inspect(m){modal(m.name+' · '+m.version,[E('div',{class:'note-content'},m.description),E('h3',{},'系统指令'),E('div',{class:'note-content'},m.instructions||'未填写'),E('p',{},'模型：'+(m.model||'未指定')),E('p',{},'工具：'+(m.tools.join(', ')||'无')),pills(m.tags)],null);}
function noteDialog(n={}){
 const linked=new Set(n.asset_ids||[]);
 const choices=E('div',{class:'asset-checks'},state.assets.length?state.assets.map(a=>E('label',{class:'check-row'},E('input',{type:'checkbox',name:'asset__'+a.id,value:a.id,checked:linked.has(a.id)?'checked':undefined}),a.versions[0].manifest.name+' · '+a.versions[0].manifest.kind)):E('p',{},'尚无可关联的 Bot 或 Agent'));
 const folderField=field('知识分类（用 / 创建子文件夹；留空为未分类）','collection',n.collection||'');folderField.querySelector('input').setAttribute('list','folders-list');
 modal(n.id?'编辑 Markdown 笔记':'新建 Markdown 笔记',[field('标题','title',n.title,'text',true),field('Markdown 正文（[[笔记名]]、[[agent:名称]]）','body',n.body,'textarea',true),folderField,E('datalist',{id:'folders-list'},state.collections.map(x=>E('option',{value:x}))),field('来源平台','source_platform',n.source_platform),field('原始链接','source_url',n.source_url,'url'),field('标签（逗号分隔）','tags',(n.tags||[]).join(', ')),E('h3',{},'关联 Bot / Agent'),choices],async v=>{
  const asset_ids=Object.keys(v).filter(k=>k.startsWith('asset__')).map(k=>v[k]);const payload={title:v.title,body:v.body,source_platform:v.source_platform,source_url:v.source_url,collection:v.collection,tags:lists(v.tags),asset_ids};
  const result=await api(n.id?'/api/notes/'+n.id:'/api/notes',n.id?'PUT':'POST',payload);state.pending=null;state.selected=result.id;state.tab='notes';state.filter='';await refresh();notify('笔记已保存');
 });
}
async function loadManifest(value){const t=value.trim();if(t.startsWith('{'))return JSON.parse(t);const u=new URL(t);if(!['https:','http:'].includes(u.protocol)||u.username||u.password)throw new Error('请输入安全的 HTTP(S) 分享链接');let path=u.pathname.match(/^\/s\/([A-Za-z0-9_-]+)\/?$/);if(path)u.pathname='/api/public/'+path[1];const r=await fetch(u.href,{credentials:'omit',referrerPolicy:'no-referrer'});if(!r.ok)throw new Error('无法读取链接');return r.json();}
function importDialog(prefill=''){modal('导入 Agent',[E('p',{},'粘贴 MyDesktop 分享链接或 mydesktop.agent/v1 JSON 清单。外部链接需允许跨域读取。仅导入为私有资产。'),E('label',{},'导入格式',E('select',{name:'profile'},E('option',{value:'mydesktop'},'MyDesktop 清单 / 分享链接'),E('option',{value:'openai-assistant'},'OpenAI Assistant 配置 JSON'),E('option',{value:'dify-json'},'Dify 应用配置 JSON（非 YAML）'))),field('分享链接或 JSON','input',prefill,'textarea',true),E('label',{},'或选择 JSON 文件',E('input',{type:'file',accept:'.json,application/json',onchange:async e=>{const file=e.target.files[0];if(!file)return;if(file.size>512000){$('#edit-error').textContent='文件过大';return;}$('#fields [name=input]').value=await file.text();}}))],async v=>{const m=await loadManifest(v.input);await api('/api/import','POST',{payload:m,profile:v.profile});await refresh();notify('已导入私人仓库');},'导入');}
function renderConnect(c){
 const origin=location.origin;
 const snippet="javascript:(()=>{const text=String(window.getSelection());if(!text.trim()){alert('请先选择要保存的文字');return;}const payload={title:document.title.slice(0,200),body:text.slice(0,12000),source_url:location.href.slice(0,2048),source_platform:location.hostname,collection:''};window.open("+JSON.stringify(origin+"/#clip=")+"+encodeURIComponent(JSON.stringify(payload)),'_blank','noopener,noreferrer');})()";
 c.append(head('跨平台连接','用链接、清单和 API 连接其他 AI 工作空间。',[]),E('div',{class:'connect-grid'},
 E('section',{class:'panel'},E('h2',{},'网页内容剪藏'),E('p',{},'将下面的书签拖至浏览器书签栏。在 ChatGPT、Claude、Gemini 等网页中选中文字，然后点击书签，确认保存到私人知识库。'),E('a',{class:'bookmark',href:snippet,onclick:e=>{e.preventDefault();notify('请把此链接拖到书签栏，再在原始网页上使用。');}},'＋ 保存至 MyDesktop'),B('复制书签代码',()=>copy(snippet)),E('p',{},'如网站阻止书签脚本，可直接复制内容并新建笔记。单次最多截取 12,000 字符；不会自动读取整个对话。也可从仓库 browser-extension 目录加载 Chrome / Edge 扩展，通过右键菜单剪藏笔记或登记 Agent 来源。')),
 E('section',{class:'panel'},E('h2',{},'Agent 分享与安装'),E('p',{},'从任意已发布资产复制分享链接，新平台可以读取标准 JSON 清单。原生 Agent 的创建需要目标平台支持导入或由用户映射设置。'),B('通过链接导入',()=>importDialog()),E('code',{},origin+'/api/public/<share-token>/download')),
 E('section',{class:'panel'},E('h2',{},'接入 API'),E('p',{},'授权外部 Agent 或自动化工具通过 HTTPS POST 推送配置或笔记。使用访问密钥作为 Bearer token；请存储在目标平台的安全凭据库中，不要放在 URL。'),E('pre',{},'POST '+origin+'/api/assets\nAuthorization: Bearer <YOUR_KEY>\nContent-Type: application/json\n\n'+JSON.stringify({schema:'mydesktop.agent/v1',kind:'agent',name:'Research Agent',version:'1.0.0',source_platform:'Custom',instructions:'Summarize research papers.',tags:['research']},null,2)),E('pre',{},'POST '+origin+'/api/notes\nAuthorization: Bearer <YOUR_KEY>\nContent-Type: application/json\n\n'+JSON.stringify({title:'研究笔记',body:'Selected insight',collection:'论文',tags:['SMC']},null,2)))));
}
function capturePending(){try{const h=location.hash;if(h.startsWith('#clip=')){state.pending={kind:'clip',data:JSON.parse(decodeURIComponent(h.slice(6)))};history.replaceState(null,'',location.pathname);}else if(h.startsWith('#agent=')){state.pending={kind:'asset',data:JSON.parse(decodeURIComponent(h.slice(7)))};history.replaceState(null,'',location.pathname);}else if(h.startsWith('#import=')){state.pending={kind:'import',data:decodeURIComponent(h.slice(8))};history.replaceState(null,'',location.pathname);}}catch{notify('无法解析传入内容');}}
function openPending(){if(!state.pending)return;const p=state.pending;state.pending=null;if(p.kind==='clip'){switchTab('notes');noteDialog(p.data);}else if(p.kind==='asset'){switchTab('assets');assetDialog(p.data);}else if(p.kind==='import'){switchTab('assets');importDialog(p.data);}}
async function enter(){await refresh();$('#login').classList.add('hidden');$('#workspace').classList.remove('hidden');openPending();}
async function showPublic(token){const c=$('#public');c.classList.remove('hidden');try{const m=await api('/api/public/'+token);c.append(E('div',{class:'public-card'},E('div',{class:'brand'},E('span',{class:'logo'},'M'),'MyDesktop'),E('div',{class:'pills'},E('span',{class:'pill'},m.kind.toUpperCase()),E('span',{class:'pill'},'v'+m.version)),E('h1',{},m.name),E('p',{},m.description),pills(m.tags),E('p',{},'来源：'+(m.source_platform||'自定义')+' · 模型：'+(m.model||'未指定')),E('h3',{},'系统指令'),E('div',{class:'desc'},m.instructions||'未填写'),E('p',{},'工具：'+(m.tools.join(', ')||'无')),E('div',{class:'actions'},E('a',{href:publicAPI(token),class:'bookmark'},'下载 Agent JSON'),B('复制安装链接',()=>copy(publicAPI(token))),E('a',{href:'/#import='+encodeURIComponent(link(token))},'导入 MyDesktop →')),m.source_url?E('a',{href:m.source_url,target:'_blank',rel:'noopener noreferrer'},'打开原平台 ↗'):null,E('p',{class:'warning'},'导入配置不意味着已安装原平台的运行时、私有工具或凭据。请审核指令后再使用。')));}catch(e){c.append(E('div',{class:'public-card'},E('h1',{},'分享链接不可用'),E('p',{},e.message),E('a',{href:'/'},'返回 MyDesktop')));}}
$('#close-modal').onclick=$('#cancel-modal').onclick=()=>$('#editor').close();
document.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>switchTab(b.dataset.tab));
$('#refresh').onclick=()=>refresh().catch(e=>notify(e.message));
$('#logout').onclick=async()=>{try{await api('/api/logout','POST');location.href='/';}catch(e){notify(e.message);}};
async function initLogin(){
 try{state.config=await api('/api/config');}catch(e){notify(e.message);}
 const cloud=state.config.auth==='supabase';$('#cloud-login').classList.toggle('hidden',!cloud);$('#local-login').classList.toggle('hidden',cloud);$('#register').classList.toggle('hidden',!cloud);
 $('#local-login input').required=!cloud;$('#local-login input').disabled=cloud;
 $('#cloud-login').querySelectorAll('input').forEach(i=>{i.required=cloud;i.disabled=!cloud;});
}
$('#register').onclick=async()=>{const form=$('#login-form');if(!form.reportValidity())return;try{const r=await api('/api/register','POST',Object.fromEntries(new FormData(form)));$('#login-error').textContent=r.message;}catch(e){$('#login-error').textContent=e.message;}};
$('#login-form').onsubmit=async e=>{e.preventDefault();try{await api('/api/login','POST',Object.fromEntries(new FormData(e.target)));e.target.reset();await enter();}catch(err){$('#login-error').textContent=err.message;}};
const match=location.pathname.match(/^\/s\/([A-Za-z0-9_-]+)$/);if(match)showPublic(match[1]);else{capturePending();initLogin().then(()=>enter()).catch(()=>$('#login').classList.remove('hidden'));}

function showNote(id){state.selected=id;renderVaultDetail();}
function folderMatch(n){return state.filter==='__none__'?!n.collection:!state.filter||n.collection===state.filter||n.collection.startsWith(state.filter+'/');}
function renderVault(c){
 const archive='/api/vault/export'+(state.filter&&state.filter!=='__none__'?'?collection='+encodeURIComponent(state.filter):'');
 c.append(head('知识工作台','你的笔记、资料、Agent 与 Bot，按自己的方式组织。',[B('新建分类',createFolder),B('导入 PDF',pdfDialog),E('a',{class:'button-link',href:archive},'导出 ZIP'),B('+ 新建笔记',()=>noteDialog({collection:state.filter==='__none__'?'':state.filter}),'primary')]));
 const search=E('input',{type:'search',placeholder:'搜索所有笔记…','aria-label':'搜索笔记',value:state.query,oninput:e=>{state.query=e.target.value;renderVaultList();}});
 c.append(E('div',{class:'vault-tools'},search,B('知识检索 / RAG',()=>ragDialog()),B('关系网络',()=>graphDialog())));
 const folderBox=E('aside',{class:'vault-folders'},E('h3',{},'分类'),E('button',{class:state.filter===''?'folder active-folder':'folder',onclick:()=>{state.filter='';render();}},'全部笔记'),E('button',{class:state.filter==='__none__'?'folder active-folder':'folder',onclick:()=>{state.filter='__none__';render();}},'未分类'),...state.collections.map(f=>E('div',{class:'folder-line'},E('button',{class:state.filter===f?'folder active-folder':'folder',onclick:()=>{state.filter=f;render();}},'▱ '+f),B('×',async()=>{if(confirm('删除空分类 '+f+'？')){await api('/api/collections','DELETE',{name:f});state.filter='';await refresh();}},'subtle'))));
 const visible=state.notes.filter(folderMatch);
 if(!visible.some(n=>n.id===state.selected))state.selected=visible[0]?.id||null;
 c.append(E('div',{class:'vault-layout'},folderBox,E('section',{class:'vault-list',id:'vault-list'}),E('article',{class:'vault-detail',id:'vault-detail'})));
 renderVaultList();renderVaultDetail();
}
function renderVaultList(){
 const list=$('#vault-list');if(!list)return;const ns=state.notes.filter(n=>folderMatch(n)&&matches(n));
 const aa=state.assets.filter(a=>{const m=a.versions[0].manifest;return (!state.query||matches(m))&&(state.filter==='__none__'?!m.collection:!state.filter||m.collection===state.filter||(m.collection||'').startsWith(state.filter+'/'));});
 list.replaceChildren(E('h3',{},'笔记 · '+ns.length),...(ns.length?ns.map(n=>E('button',{class:'note-row'+(n.id===state.selected?' note-active':''),onclick:()=>{showNote(n.id);renderVaultList();}},E('strong',{},n.title),E('small',{},n.collection||'未分类'),E('span',{},n.body.replace(/\n/g,' ').slice(0,80)))):[E('p',{},'这里还没有笔记')]),E('h3',{},'Bot / Agent · '+aa.length),...aa.map(a=>E('button',{class:'note-row',onclick:()=>inspect(a.versions[0].manifest)},E('strong',{},a.versions[0].manifest.name),E('small',{},a.versions[0].manifest.kind.toUpperCase()))));
}
const findTitle=t=>{const matches=state.notes.filter(n=>[n.title,(n.collection+'/'+n.title).replace(/^\//,'')].some(x=>x.toLowerCase()===t.toLowerCase()));return matches.length===1?matches[0]:undefined;};
const findAgent=t=>state.assets.find(a=>a.versions[0].manifest.name.toLowerCase()===t.toLowerCase());
function inlineMarkdown(s){
 const span=E('span',{});const re=/\[\[([^\]]+)\]\]|\*\*([^*]+)\*\*|`([^`]+)`|\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g;let last=0;
 for(const m of s.matchAll(re)){span.append(document.createTextNode(s.slice(last,m.index)));if(m[1]){
  const target=m[1].trim();const isAgent=target.toLowerCase().startsWith('agent:');const a=isAgent?findAgent(target.slice(6).trim()):null;const n=!isAgent?findTitle(target):null;
  span.append(E('button',{type:'button',class:'wiki-link'+(!a&&!n?' unresolved':''),onclick:()=>{if(a)inspect(a.versions[0].manifest);else if(n){state.filter='';state.selected=n.id;render();}else{notify('此链接尚未指向已存在的对象');}}},target));
 }else if(m[2])span.append(E('strong',{},m[2]));else if(m[3])span.append(E('code',{},m[3]));else span.append(E('a',{href:m[5],target:'_blank',rel:'noopener noreferrer'},m[4]));last=m.index+m[0].length;}
 span.append(document.createTextNode(s.slice(last)));return span;
}
function markdown(body){const root=E('div',{class:'markdown'});let code=null;
 for(const line of body.split('\n')){if(line.startsWith('```')){if(code!==null){root.append(E('pre',{},code.join('\n')));code=null;}else code=[];continue;}if(code!==null){code.push(line);continue;}
 const heading=line.match(/^(#{1,6})\s+(.*)$/);if(heading)root.append(E('h'+Math.min(heading[1].length+1,6),{},inlineMarkdown(heading[2])));else if(/^[-*]\s+/.test(line))root.append(E('div',{class:'md-list'},'• ',inlineMarkdown(line.slice(2))));else if(line.startsWith('> '))root.append(E('blockquote',{},inlineMarkdown(line.slice(2))));else if(line.trim())root.append(E('p',{},inlineMarkdown(line)));else root.append(E('div',{class:'md-space'}));
 }if(code!==null)root.append(E('pre',{},code.join('\n')));return root;
}
function renderVaultDetail(){
 const d=$('#vault-detail');if(!d)return;const n=state.notes.find(n=>n.id===state.selected);d.replaceChildren();
 if(!n){d.append(empty('选择或创建笔记','使用 Markdown、内部链接和归档资料建立自己的知识网络。',B('+ 新建笔记',()=>noteDialog({collection:state.filter==='__none__'?'':state.filter}),'primary')));return;}
 const backlinks=state.notes.filter(other=>other.id!==n.id&&[...other.body.matchAll(/\[\[([^\]]+)\]\]/g)].some(m=>findTitle(m[1].trim())?.id===n.id));
 const linked=new Set(n.asset_ids||[]);for(const m of n.body.matchAll(/\[\[agent:([^\]]+)\]\]/gi)){const a=findAgent(m[1].trim());if(a)linked.add(a.id);}
 d.append(E('div',{class:'detail-heading'},E('div',{},E('p',{},n.collection||'未分类'),E('h1',{},n.title),E('p',{},date(n.updated))),E('div',{class:'actions'},B('编辑',()=>noteDialog(n)),B('附件',()=>attachDialog(n)),B('删除',async()=>{if(confirm('删除笔记及其附件？')){await api('/api/notes/'+n.id,'DELETE');state.selected=null;await refresh();}},'danger'))),pills(n.tags),markdown(n.body),n.source_url?E('a',{href:n.source_url,target:'_blank',rel:'noopener noreferrer'},'原始来源 ↗'):null,
 E('section',{class:'detail-section'},E('h3',{},'关联 Bot / Agent'),linked.size?[...linked].map(id=>{const a=state.assets.find(x=>x.id===id);return a?B(a.versions[0].manifest.name,()=>inspect(a.versions[0].manifest)):null;}):E('p',{},'暂无关联资产')),
 E('section',{class:'detail-section'},E('h3',{},'反向链接 · '+backlinks.length),backlinks.length?backlinks.map(x=>B(x.title,()=>{state.filter='';state.selected=x.id;render();})):E('p',{},'其他笔记链接到这里后会自动显示')),
 E('section',{class:'detail-section'},E('h3',{},'压缩归档资料'),(n.attachments||[]).length?n.attachments.map(a=>E('div',{class:'file-row'},E('a',{href:'/api/attachments/'+a.id},a.filename),E('small',{},formatSize(a.raw_size)+' → '+formatSize(a.compressed_size)),B('删除',async()=>{if(confirm('删除附件？')){await api('/api/attachments/'+a.id,'DELETE');await refresh();}},'danger'))):E('p',{},'上传附件后自动 gzip 压缩保存'),B('上传附件',()=>attachDialog(n))));
}
function formatSize(n){return n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';}
function createFolder(){modal('新建知识分类',[field('路径（例如 项目/资料）','name','','text',true)],async v=>{const r=await api('/api/collections','POST',v);state.filter=r.name;await refresh();});}
function fileInput(accept){return E('label',{},'选择文件（≤ 10 MB）',E('input',{type:'file',name:'file',accept,required:'required'}));}
function fileBase64(file){return new Promise((resolve,reject)=>{if(!file||!file.size||file.size>10000000){reject(Error('请选择不超过 10 MB 的文件'));return;}const r=new FileReader();r.onload=()=>resolve(String(r.result).split(',')[1]);r.onerror=()=>reject(Error('文件读取失败'));r.readAsDataURL(file);});}
function pdfDialog(){modal('导入 PDF 资料',[E('p',{},'提取可读文本作为 Markdown 笔记，原始 PDF gzip 压缩归档（扫描版需先 OCR）。'),fileInput('.pdf,application/pdf'),field('标题（留空采用文件名）','title'),field('知识分类','collection',state.filter==='__none__'?'':state.filter),field('标签','tags')],async v=>{const data=await fileBase64(v.file);const r=await api('/api/pdf','POST',{filename:v.file.name,media:v.file.type||'application/pdf',data,title:v.title,collection:v.collection,tags:lists(v.tags)});state.selected=r.note.id;state.filter='';await refresh();notify('PDF 已提取并压缩归档');},'导入');}
function attachDialog(n){modal('上传压缩附件',[E('p',{},'文件以 gzip 保存，下载时恢复原始字节；已压缩格式可能不会进一步变小。'),fileInput('*/*')],async v=>{const data=await fileBase64(v.file);await api('/api/notes/'+n.id+'/attachments','POST',{filename:v.file.name,media:v.file.type||'application/octet-stream',data});await refresh();notify('资料已归档');});}
function ragDialog(){
 const result=E('div',{class:'rag-results'});const query=E('textarea',{name:'query',placeholder:'输入问题或关键词',rows:3,required:'required'});const scope=E('select',{},E('option',{value:''},'全部知识'),state.collections.map(c=>E('option',{value:c},c)));scope.value=state.filter==='__none__'?'':state.filter;
 const semantic=E('input',{type:'checkbox',disabled:state.config.embedding?undefined:'disabled'});const consent=E('input',{type:'checkbox'});
 const run=async mode=>{result.replaceChildren(E('p',{},'处理中…'));try{const d=await api('/api/knowledge/'+mode,'POST',{query:query.value,collection:scope.value,semantic:semantic.checked,consent:consent.checked});result.replaceChildren();if(d.answer)result.append(E('h3',{},'基于知识库的回答'),E('div',{class:'note-content'},d.answer));if(mode==='index')result.append(E('p',{},'已索引 '+d.indexed+' 块，剩余 '+d.remaining+' 块（可再次点击）'));if(d.sources)result.append(E('h3',{},'检索来源'),...(d.sources.length?d.sources.map((x,i)=>E('div',{class:'panel'},E('strong',{},'['+(i+1)+'] '+x.title),E('small',{},x.collection||'未分类'),E('div',{class:'desc'},x.excerpt),B('打开笔记',()=>{$('#editor').close();state.filter='';state.selected=x.note_id;render();}))):[E('p',{},'没有匹配结果')]));}catch(e){result.replaceChildren(E('p',{class:'error'},e.message));}};
 modal('知识检索与问答',[E('p',{},'关键词检索在本地数据库内进行。语义索引、问答需配置模型；仅在你确认后将相关文本及问题发送给配置的模型服务。'),E('label',{},'问题',query),E('label',{},'范围',scope),E('label',{class:'check-row'},semantic,'语义检索（需要已配置的向量模型）'),E('label',{class:'check-row'},consent,'我同意向部署配置的模型服务发送必要内容'),E('div',{class:'actions'},B('关键词 / 语义检索',()=>run('search')),state.config.embedding?B('构建语义索引',()=>run('index')):null,state.config.chat?B('RAG 问答',()=>run('ask'),'primary'):null),result],null);
}
function graphDialog(){
 const notes=state.notes.filter(folderMatch).slice(0,55);const map=new Map(notes.map(n=>['note:'+n.id,{id:'note:'+n.id,label:n.title,note:n}]));
 const edges=[];const ensureAgent=a=>{const id='asset:'+a.id;if(!map.has(id)&&map.size<70)map.set(id,{id,label:a.versions[0].manifest.name,asset:a});return id;};
 for(const n of notes){const from='note:'+n.id;for(const m of n.body.matchAll(/\[\[([^\]]+)\]\]/g)){const x=m[1].trim();if(x.toLowerCase().startsWith('agent:')){const a=findAgent(x.slice(6).trim());if(a)edges.push([from,ensureAgent(a)]);}else{const target=findTitle(x);if(target&&map.has('note:'+target.id))edges.push([from,'note:'+target.id]);}}for(const aid of n.asset_ids||[]){const a=state.assets.find(a=>a.id===aid);if(a)edges.push([from,ensureAgent(a)]);}}
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');svg.setAttribute('viewBox','0 0 600 440');svg.setAttribute('class','network-svg');svg.setAttribute('aria-label','知识关系网络');
 function el(tag,attrs,text){const x=document.createElementNS(ns,tag);for(const [k,v] of Object.entries(attrs))x.setAttribute(k,String(v));if(text)x.textContent=text;return x;}
 const nodes=[...map.values()];nodes.forEach((n,i)=>{const a=(i*2.39996323)-Math.PI/2,r=32+151*Math.sqrt(i/Math.max(1,nodes.length-1));n.x=300+Math.cos(a)*r*1.42;n.y=220+Math.sin(a)*r;});
 for(const [a,b] of edges){const x=map.get(a),y=map.get(b);if(x&&y&&a!==b)svg.append(el('line',{x1:x.x,y1:x.y,x2:y.x,y2:y.y,stroke:'#b5c5dc','stroke-width':1.25}));}
 for(const n of nodes){const g=el('g',{tabindex:0,role:'button','aria-label':n.label});g.append(el('circle',{cx:n.x,cy:n.y,r:n.asset?8:6,fill:n.asset?'#168b78':'#345fba'}),el('text',{x:n.x+10,y:n.y+3,'font-size':10,fill:'#34445c'},n.label.slice(0,19)),el('title',{},n.label));const open=()=>{if(n.note){$('#editor').close();state.filter='';state.selected=n.note.id;render();}else{ $('#editor').close();inspect(n.asset.versions[0].manifest);}};g.addEventListener('click',open);g.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' ')open();});svg.append(g);}
 modal('知识关系网络',[E('p',{},'蓝色：笔记；绿色：Bot / Agent。显示当前分类最多 55 篇笔记及关联资产。点击节点查看。'),nodes.length?svg:E('p',{},'尚无知识对象')],null);
}
