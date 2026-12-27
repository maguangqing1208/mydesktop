'use strict';
const input=document.querySelector('#origin'), message=document.querySelector('#message');
chrome.storage.local.get('origin').then(({origin})=>{input.value=origin||'http://127.0.0.1:8000';});
document.querySelector('#settings').onsubmit=async e=>{
  e.preventDefault();
  try{
    const u=new URL(input.value);
    if(!['http:','https:'].includes(u.protocol)||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw Error('请输入完整站点地址，不含路径或凭据');
    if(u.protocol==='http:'&&!['127.0.0.1','localhost','[::1]'].includes(u.hostname))throw Error('远程站点需要 HTTPS');
    await chrome.storage.local.set({origin:u.origin});message.textContent='已保存';
  }catch(err){message.textContent=err.message;}
};
