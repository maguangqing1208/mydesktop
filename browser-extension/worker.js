'use strict';
chrome.runtime.onInstalled.addListener(()=>{
  chrome.contextMenus.removeAll(()=>{
    chrome.contextMenus.create({id:'note',title:'保存选中文字到 MyDesktop',contexts:['selection']});
    chrome.contextMenus.create({id:'asset',title:'将此页面登记为 Bot / Agent',contexts:['page','link']});
  });
});
chrome.action.onClicked.addListener(()=>chrome.runtime.openOptionsPage());
chrome.contextMenus.onClicked.addListener(async(info,tab)=>{
  const {origin}=await chrome.storage.local.get('origin');
  if(!origin){chrome.runtime.openOptionsPage();return;}
  const source=info.linkUrl||info.pageUrl||tab?.url||'';
  let parsed; try{parsed=new URL(source);if(!['http:','https:'].includes(parsed.protocol))return;}catch{return;}
  const data=info.menuItemId==='note'
    ?{title:(tab?.title||parsed.hostname).slice(0,200),body:(info.selectionText||'').slice(0,12000),source_url:source.slice(0,2048),source_platform:parsed.hostname,collection:'Inbox'}
    :{name:(tab?.title||parsed.hostname).slice(0,120),source_url:source.slice(0,2048),source_platform:parsed.hostname,kind:'agent'};
  const prefix=info.menuItemId==='note'?'clip':'agent';
  chrome.tabs.create({url:origin+'/#'+prefix+'='+encodeURIComponent(JSON.stringify(data))});
});
