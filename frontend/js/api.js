'use strict';
const $ = id => document.getElementById(id);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const valid = n => typeof n === 'number' && Number.isFinite(n);
const num = (v,d=0) => valid(v)?v.toLocaleString('zh-CN',{minimumFractionDigits:d,maximumFractionDigits:d}):'—';
const signed = (v,d=0) => (v>0?'+':'')+num(v,d);
const wan = v => valid(v)?signed(v/10000,2)+'万':'—';
const tone = v => v<0?'loss':'gain';
const icons = {
 warehouse:'M3 21V8l9-5 9 5v13H3M7 21V11h10v10M7 15h10M7 18h10',
 sort:'M4 6h12M4 11h9M4 16h6M18 10v11l-3-3m3 3 3-3',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
 pin:'M19 10q0 5-7 12Q5 15 5 10a7 7 0 1 1 14 0M14.4 10a2.4 2.4 0 1 1-4.8 0 2.4 2.4 0 0 1 4.8 0',
 sliders:'M3 7h4m4 0h10M7 4v6h4V4ZM3 17h10m4 0h4M13 14v6h4v-6Z',
 storm:'M6 14a5 5 0 0 1 0-10 6 6 0 0 1 11 3 4 4 0 0 1 1 8M13 10l-4 6h5l-4 6',
 sun:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
 download:'M12 3v12m-5-5 5 5 5-5M4 15v6h16v-6',
 map:'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2ZM9 3v16m6-14v16',
 layers:'M2 8l10-5 10 5-10 5ZM2 12l10 5 10-5M2 16l10 5 10-5',
 fit:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
 target:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 1v5m0 12v5M1 12h5m12 0h5M11 12h2',
 wide:'M9 5H3v14h6M15 5h6v14h-6M8 12h8m-6-2-2 2 2 2m4-4 2 2-2 2',
 chart:'M3 3v18h18M7 16v-5m5 5V5m5 11V8',
 pk:'M4 5h6v14H4zM14 8h6v11h-6z',
 grid:'M3 3h7v7H3ZM14 3h7v7h-7ZM3 14h7v7H3ZM14 14h7v7h-7Z',
 ai:'M10 3Q11 13 19 13 11 14 10 22 9 14 2 13 9 12 10 3ZM19 2v6m-3-3h6',
 link:'M9 15l6-6m-3-2 3-3a4 4 0 0 1 6 6l-3 3m-6 4-3 3a4 4 0 0 1-6-6l3-3',
 swap:'M3 8h17l-4-4M21 16H4l4 4',
 send:'M3 3l19 9-19 9 3-9zM6 12h16',
 refresh:'M20 11a8 8 0 1 0-2 7m2-13v6h-6',
 settings:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0',
 trend:'M3 17l6-6 4 4 8-10m-6 0h6v6',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 6v6l4 2',
 shield:'M12 2l8 3v7q0 6-8 10-8-4-8-10V5ZM8 12l3 3 5-6'
};
const icon = key => `<svg aria-hidden="true" class="ico" viewBox="0 0 24 24"><path d="${icons[key]}"/></svg>`;
document.querySelectorAll('[data-icon]').forEach(el=>el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon)));
let toastTimer;
function toast(msg){
  const el=$('toast');
  (document.querySelector('dialog[open]')||document.body).append(el);
  el.textContent=msg; el.hidden=false;
  clearTimeout(toastTimer); toastTimer=setTimeout(()=>el.hidden=true,4200);
}
const versions=new Map(), timers=new Map();
function invalidate(key){
  clearTimeout(timers.get(key));
  const n=(versions.get(key)||0)+1;
  versions.set(key,n); return n;
}
// Invalidate immediately, including the debounce window.
function latest(key,task,apply,delay=0,fail=toast){
  const n=invalidate(key);
  timers.set(key,setTimeout(async()=>{
    try{
      const data=await task();
      if(n===versions.get(key)) apply(data);
    }catch(e){if(n===versions.get(key)) fail(e.message);}
  },delay));
}
async function api(path,body,method=body?'POST':'GET'){
  let res;
  try{
    res=await fetch('/api/'+path,{method,cache:'no-store',headers:body?{'Content-Type':'application/json'}:{},body:body?JSON.stringify(body):undefined});
  }catch{throw Error('无法连接本地服务，请检查 FastAPI 进程');}
  const json=res.headers.get('content-type')?.includes('application/json');
  const data=json?await res.json():await res.text();
  if(!res.ok)throw Object.assign(Error(data.detail||'服务请求失败 '+res.status),{status:res.status});
  return data;
}
function download(content,name,type){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob([content],{type:type+';charset=utf-8'}));
  a.download=name; a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
}
function place(el,x,y){
  el.hidden=false;
  el.style.left=Math.max(5,Math.min(x+14,innerWidth-el.offsetWidth-8))+'px';
  el.style.top=Math.max(5,Math.min(y+14,innerHeight-el.offsetHeight-8))+'px';
}
document.addEventListener('pointermove',e=>{
  const t=e.target.closest('[data-tip]');
  if(!t){$('tip').hidden=true;return;}
  $('tip').textContent=t.dataset.tip;place($('tip'),e.clientX,e.clientY);
});
document.addEventListener('scroll',()=>$('tip').hidden=true,true);
