'use strict';
const shortNames={site_dongerhuan:'东二环仓',site_jinshan:'金山仓',site_baolong:'宝龙仓',site_gaoxin:'高新区仓'};
const directors=['site_dongerhuan','site_jinshan','site_gaoxin','site_baolong'];
let preferredDataMode='auto';
let data,rows=[],risk=[],sid=directors[0],tab=0,story=-1,combo=null,health={},paramsOpen=false;
const site=id=>data.sites.find(p=>p.id===id);
const short=id=>shortNames[id]||site(id)?.name||'候选仓';
const scenario={max_riding_min:25,net_incremental:true,weather_stress_mode:false,overrides:{}};
const weights={demand:30,access:20,competition:20,economics:30};
const portfolio={k_stores:2,exact_k:true,max_monthly_rent_budget:60000,coverage_weight:1,profit_weight:.5,overlap_weight:.7};
const request=()=>({...scenario,site_id:sid,data_mode:data.data_mode});
const panel=(title,body,sub='',ico='chart')=>`<div class="box"><h3>${icon(ico)}${esc(title)}<small>${esc(sub)}</small></h3>${body}</div>`;
const grade=v=>v?`<span class="grade ${esc(v[0])}">${esc(v)}</span>`:'';
const micro=(fields)=>`<div class="micro">${fields.map(([k,v,c])=>`<div>${esc(k)}<b class="${c||''}">${esc(v)}</b></div>`).join('')}</div>`;
const pay=u=>valid(u.payback_months)?num(u.payback_months,1)+'月':'未回本';
function active(id,index){Array.from($(id).children).forEach((el,i)=>el.classList.toggle('on',i===index));}
function group(id,fn){Array.from($(id).children).forEach((el,i)=>el.onclick=()=>fn(i));}
function sliders(id,fields,current,change){
  $(id).innerHTML=fields.map(([key,name,min,max,step])=>{
    const v=current[key];
    return `<label class="slider">${name}<input aria-label="${name}" type="range" name="${key}" min="${Math.min(v,min)}" max="${Math.max(v,max)}" step="${step}" value="${v}"><output>${num(v,step<1?1:0)}</output></label>`;
  }).join('');
  $(id).oninput=e=>{
    const t=e.target;
    if(!change(t.name,+t.value))t.value=current[t.name];
    t.nextElementSibling.textContent=num(+t.value,+t.step<1?1:0);
  };
}
sliders('weightInputs',[['demand','需求',0,100,1],['access','履约',0,100,1],['competition','竞争',0,100,1],['economics','财务',0,100,1]],weights,(k,v)=>{
  if(!Object.values({...weights,[k]:v}).some(Boolean)){toast('至少保留一项正权重');return false;}
  weights[k]=v;recalc(175);return true;
});
sliders('constraints',[['max_monthly_rent_budget','月租总预算（元）',20000,120000,1000],['coverage_weight','覆盖权重',0,5,.1],['profit_weight','利润权重',0,5,.1],['overlap_weight','蚕食惩罚',0,5,.1]],portfolio,(k,v)=>{
  portfolio[k]=v;dirty();return true;
});
function setParams(u){
  sliders('params',[
    ['rent_per_sqm_month','月租（元/㎡）',0,200,1],['area_sqm','仓面积（㎡）',100,1000,10],
    ['daily_orders','目标日单量',0,3000,1],['avg_ticket_yuan','客单价（元）',10,150,1],
    ['gross_margin_pct','前端毛利率（%）',5,50,.1],['spoilage_rate_pct','生鲜损耗率（%）',0,20,.1],
    ['base_delivery_fee','基础配送（元/单）',0,12,.1],['fixed_staff_utilities_month','固定人工水电（元）',10000,150000,1000]
  ],u.inputs,(k,v)=>{scenario.overrides[k]=v;stopStory();recalc(180);return true;});
  paramsOpen=true;
}
function mapUpdate(which){
  if(data)Geo.update({data,rows,multi:tab===2&&!!combo,selected:site(sid),ids:tab===2&&combo?combo.site_ids:[sid],sla:scenario.max_riding_min,short,choose,add:openSite,openConfig},which);
}
function renderCards(){
  $('count').textContent=rows.length;
  $('list').innerHTML=rows.map(({site_id:id,ue:u,score},i)=>{
    const p=site(id),mc=risk.find(r=>r.site_id===id);
    return `<div class="candidate ${id===sid?'chosen':''}" data-id="${esc(id)}" tabindex="0" role="button" title="${esc(p.name)}">
      <div class="row"><span class="rank">${String(i+1).padStart(2,'0')}</span><strong>${esc(short(id))}</strong>${grade(mc?.risk_grade)}${id.startsWith('custom_')?'<button data-remove title="删除自定义仓">×</button>':''}</div>
      <div class="position">${esc(p.positioning)}</div>
      <div class="numbers"><div>月净利<b class="${tone(u.monthly_net_profit)}">${wan(u.monthly_net_profit)}</b></div><div>盈利概率<b>${mc?num(mc.profit_probability_pct,1)+'%':'—'}</b></div><div>静态回本<b>${pay(u)}</b></div></div>
      <div class="rating"><div><i style="width:${Math.min(100,score)}%"></i></div>${num(score,1)}</div>
    </div>`;
  }).join('');
}
function choose(id){
  if(!data||!site(id))return;
  invalidate('search');
  sid=id;stopStory();
  if(tab===2)setTab(0);
  recalc(0,'focus');
}
$('list').onclick=e=>{
  const id=e.target.closest('[data-id]')?.dataset.id;
  if(!id)return;
  if(e.target.closest('[data-remove]')){
    if(confirm('删除自定义仓“'+short(id)+'”及关联路径？'))mutate(()=>api('sites/custom/'+encodeURIComponent(id),undefined,'DELETE'),()=>reload());
  }else choose(id);
};
$('list').onkeydown=e=>{if(e.key==='Enter')e.target.click();};
function kpis(u,m){
  const be=scenario.net_incremental?u.incremental_breakeven_daily_orders:u.breakeven_daily_orders;
  const tile=(ico,title,value,unit,note,c='')=>`<div class="tile"><div>${icon(ico)}${title}</div><strong class="${c}">${value}</strong> ${unit}<footer>${note}</footer></div>`;
  $('kpi').innerHTML=tile('trend','月净利润',signed(u.monthly_net_profit),'元',`净利率 ${num(u.net_margin_pct,1)}% · 蚕食 ${num((u.monthly_book_profit-u.monthly_incremental_profit)/10000,2)}万`,tone(u.monthly_net_profit))+
    tile('target','盈亏平衡日单量',valid(be)?num(Math.ceil(be)):'不可达','单',`当前 ${num(u.daily_orders)} 单 · CM1 ¥${num(u.cm1,2)}`)+
    tile('clock','静态回本周期',valid(u.payback_months)?num(u.payback_months,1):'暂无法回本',valid(u.payback_months)?'个月':'',`18 月内回本概率 ${num(m.payback_18m_probability_pct,1)}%`,valid(u.payback_months)?'':'loss')+
    tile('shield','蒙特卡洛盈利概率',num(m.profit_probability_pct,1)+'%',grade(m.risk_grade),`P10 月净利 ${signed(m.p10_monthly_profit)} 元`,'accent');
  $('financial').innerHTML=(u.warning?`<p class="loss">${esc(u.warning)}</p>`:'')+
    panel('月度损益瀑布图',Charts.waterfall(u.waterfall),'P&L  /  万元')+
    panel('蒙特卡洛月净利分布',Charts.histogram(m)+`<div class="legend"><span class="loss">● 亏损</span><span class="gain">● 盈利</span>18 月回本 ${num(m.payback_18m_probability_pct,1)}%　24 月 ${num(m.payback_24m_probability_pct,1)}%</div>`,num(m.iterations)+' 次模拟','shield')+
    panel('日单量盈亏平衡敏感性',Charts.sensitivity(u,be),'万元  /  单·日⁻¹','trend');
  if(!paramsOpen)setParams(u);
}
function recalc(delay=0,view){
  active('sla',scenario.max_riding_min/5-3);active('basis',scenario.net_incremental?0:1);
  document.body.classList.toggle('stress',scenario.weather_stress_mode);
  $('storm').setAttribute('aria-checked',String(scenario.weather_stress_mode));
  if(!data)return;
  $('changes').textContent=Object.keys(scenario.overrides).length?'已调整 '+Object.keys(scenario.overrides).length+' 项':'';
  $('current').innerHTML=icon('warehouse')+esc(short(sid))+`<small>${scenario.net_incremental?'净增量':'账面'} · ${scenario.max_riding_min}m</small>`;
  $('current').title=site(sid).name;
  document.body.classList.add('pending');
  if(view||delay!==180)paramsOpen=false;
  combo=null;mapUpdate(view);
  if(tab===1)compare(delay);
  if(tab===2)solve(delay);
  latest('scenario',()=>{
    const q=request();
    return Promise.all([api('score',{...q,weights}),api('ue/simulate',q),api('ue/monte_carlo',{...q,iterations:1000,compare_all:true})]);
  },([sc,r,m])=>{
    rows=sc.ranking;risk=m.comparison;
    renderCards();if(view)$('list').querySelector('.chosen')?.scrollIntoView({block:'nearest'});kpis(r.ue,m);mapUpdate();insight(r,m);
    document.body.classList.remove('pending');
  },delay,msg=>{
    document.body.classList.remove('pending');$('kpi').textContent=msg;$('financial').replaceChildren();$('list').textContent='计算失败，请恢复参数重试';toast(msg);
  });
}
function stopStory(){story=-1;active('stories',-1);$('insight').hidden=true;}
function insight(r,m){
  if(story<0)return;
  const u=r.ue,met=r.metrics;
  let text=[
    `月净利 ${wan(u.monthly_net_profit)}，盈利概率 ${num(m.profit_probability_pct,1)}%，P10 ${wan(m.p10_monthly_profit)}。`,
    `账面月利 ${wan(u.monthly_book_profit)}，扣除蚕食 ${num((u.monthly_book_profit-u.monthly_incremental_profit)/1e4,2)} 万后，月利排名第 ${1+rows.filter(x=>x.ue.monthly_net_profit>u.monthly_net_profit).length}。`,
    `${scenario.max_riding_min}m 内有 ${met.blind_spots.length} 个伪覆盖盲区，月利 ${wan(u.monthly_net_profit)}。`,
    `暴雨配送每单加价 ¥${num(u.weather_premium,2)}，月利 ${wan(u.monthly_net_profit)}，查看高峰运力缺口。`
  ][story];
  if(story===1&&rows.every(x=>x.ue.monthly_book_profit<=u.monthly_book_profit&&x.ue.daily_orders<=u.daily_orders))text='账面日单、月利双第一。'+text;
  $('insight').innerHTML=`<button data-end>×</button>${esc(text)}${story===2?'<button class="on" data-more>切至 '+(scenario.max_riding_min===25?35:25)+'m</button>':''}`;
  if(story===2&&data.data_mode==='live_amap'&&scenario.max_riding_min===25&&!met.blind_spots.length)
    $('insight').insertAdjacentHTML('beforeend','<button class="on" data-baseline>切到压测基准看4处跨江盲区</button>');
  $('insight').hidden=false;
}
$('insight').onclick=e=>{
  if(e.target.hasAttribute('data-baseline'))selectMode('demo_snapshot',true);
  if(e.target.hasAttribute('data-end'))stopStory();
  if(e.target.hasAttribute('data-more')){scenario.max_riding_min=scenario.max_riding_min===25?35:25;recalc();}
};
group('stories',i=>{
  if(!data||!site(directors[i]))return;
  invalidate('search');sid=directors[i];story=i;active('stories',i);
  Object.assign(scenario,{net_incremental:true,max_riding_min:25,weather_stress_mode:i===3,overrides:{}});
  $('layers').open=false;Geo.story(i===1);$('parameters').open=false;$('a').value=directors[0];$('b').value=directors[1];
  setTab(i===1||i===3?1:0);recalc(0,'focus');
});
group('sla',i=>{stopStory();scenario.max_riding_min=15+i*5;recalc(80);});
group('basis',i=>{stopStory();scenario.net_incremental=i===0;recalc();});
$('storm').onclick=()=>{stopStory();scenario.weather_stress_mode=!scenario.weather_stress_mode;recalc();};
$('reset').onclick=()=>{paramsOpen=false;scenario.overrides={};recalc();};
$('wide').onclick=()=>{
  const wide=document.body.classList.toggle('wide');$('wide').innerHTML=icon('wide')+(wide?'收起深研':'宽屏深研');
};
$('theme').onclick=()=>{document.body.classList.toggle('light');Geo.theme();};
function setTab(i){
  tab=i;active('tabs',i);
  Array.from($('workspace').children).forEach((el,j)=>el.hidden=i!==j);
  $('workspace').scrollTop=0;
  if(i!==1)invalidate('compare');
  if(i!==2)invalidate('opt');
}
group('tabs',i=>{
  if(!data)return;
  stopStory();setTab(i);
  if(i===1)compare();
  if(i===2)solve();
  if(i===4)audit();
  mapUpdate();
});

function compare(delay=0){
  const a=$('a').value,b=$('b').value;
  $('compare').textContent='计算双仓差额…';$('hourly').replaceChildren();
  latest('compare',()=>Promise.all([api('compare',{...request(),weights,site_a_id:a,site_b_id:b}),api('ops/hourly',request())]),([c,o])=>{
    const winner=c.winner_site_id?short(c.winner_site_id)+' 胜出':'两仓持平';
    const result=`<div class="verdict"><strong>${esc(winner)}　¥${num(Math.abs(c.profit_delta),2)}</strong><p>${esc(c.headline_verdict)}</p>${c.top_factors.map(t=>`<span class="${tone(t.value)}">${esc(t.label.split('（')[0])} ${signed(t.value,2)}</span>`).join(' ')}</div>`+
      panel('四维能力对比',Charts.radar(c.site_a,c.site_b),'A 青 / B 靛 · 百分制','pk')+
      panel('月利润差额归因',Charts.bridge(c.profit_bridge),'B → A  /  元');
    const metrics=micro([['UPH',num(o.rider_uph,2)],['峰时 / 单',o.peak_hour+'时 / '+num(o.peak_orders)],['峰值在岗',o.peak_riders_needed+' 人'],['众包缺口',o.max_crowdsourced_gap+' 人','loss']]);
    const mix=Object.entries(o.archetype_mix);
    const ops=panel(short(sid)+' · 24h 排班',(o.daily_orders===0?'<p class="gold">当前仓无有效订单，分时曲线仅作占位，不可据此排班。</p>':'')+metrics+
      `<div class="mix">${mix.map(([,v])=>`<i style="width:${100*v}%"></i>`).join('')}</div><div class="legend">${mix.map(([k,v])=>`<span>${esc(k)} ${num(v*100,1)}%</span>`).join('')}</div>`+
      Charts.hourly(o)+`<div class="legend"><span class="accent">订单</span><span class="gold">在岗需求</span>常驻 ${num(o.base_fulltime_riders)} 人<span class="loss">众包缺口</span></div><p>${esc(o.recommendation)}</p>`,'','clock');
    $('compare').innerHTML=result;$('hourly').innerHTML=ops;
    $('pkPane').classList.toggle('opsFirst',story===3);
  },delay,msg=>$('compare').textContent=msg);
}
function swap(){const a=$('a').value;$('a').value=$('b').value;$('b').value=a;compare();}
$('swap').onclick=swap;
for(const key of ['a','b'])$(key).onchange=()=>{
  const other=$(key==='a'?'b':'a');
  if(other.value===$(key).value)other.value=data.sites.find(s=>s.id!==other.value).id;
  compare();
};
function dirty(){
  invalidate('opt');combo=null;mapUpdate();$('solution').textContent='约束已修改，点击求解更新组合。';
}
$('stores').onchange=()=>{portfolio.k_stores=+$('stores').value;dirty();};
$('exact').onchange=()=>{portfolio.exact_k=!$('exact').selectedIndex;dirty();};
$('solve').onclick=()=>solve();
const combination=c=>c.site_ids.map(short).join(' + ')||'暂不开仓';
function solve(delay=0){
  $('solution').textContent='CP-SAT 求解中…';combo=null;mapUpdate();
  latest('opt',()=>api('optimize',{...request(),...portfolio}),s=>{
    const b=s.best;
    if(!b){$('solution').textContent=s.status+' · '+s.message;return;}
    $('solution').innerHTML=`<div class="verdict">${esc(s.status)} · ${num(s.elapsed_ms,2)} ms<h2>${esc(combination(b))}</h2>${micro([['去重日单',num(b.unique_daily_orders)],['重叠节点',b.overlap_ids.length],['合计月租',num(b.monthly_rent)],['月净增量',wan(b.monthly_incremental_profit),tone(b.monthly_incremental_profit)]])}</div>`+
    panel('可行组合 · 点击联动地图',`<table><thead><tr><th>组合</th><th>日单</th><th>重叠</th><th>月租</th><th>增量月利</th><th>目标分</th></tr></thead><tbody>${s.combinations.map((c,i)=>`<tr data-index="${i}" tabindex="0"><td>${esc(combination(c))}</td><td>${num(c.unique_daily_orders)}</td><td>${c.overlap_ids.length}</td><td>${num(c.monthly_rent)}</td><td class="${tone(c.monthly_incremental_profit)}">${signed(c.monthly_incremental_profit,2)}</td><td>${num(c.objective,2)}</td></tr>`).join('')}</tbody></table>`,s.combinations.length+' 组','grid')+'<p>目标分同时考虑去重需求、净增量利润和重叠惩罚。琥珀双环标出重复覆盖点，悬停线路查看时长。</p>';
    const select=i=>{
      combo=s.combinations[i];
      $('solution').querySelectorAll('tbody tr').forEach((tr,j)=>tr.classList.toggle('on',i===j));
      mapUpdate('portfolio');
    };
    $('solution').onclick=e=>{const tr=e.target.closest('tr[data-index]');if(tr)select(+tr.dataset.index);};
    $('solution').onkeydown=e=>{if(e.key==='Enter')e.target.click();};
    select(s.combinations.findIndex(c=>c.site_ids.join()===b.site_ids.join()));
  },delay,msg=>$('solution').textContent=msg);
}
function markdown(raw){
  const lines=esc(raw).replace(/\*\*([^\n]+?)\*\*/g,'<b>$1</b>').split(/\r?\n/);
  let result='';
  const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|');
  for(let i=0;i<lines.length;i++){
    const line=lines[i].trim();
    if(line.includes('|')&&/^[\s|:-]+$/.test(lines[i+1]||'')&&lines[i+1].includes('---')){
      result+='<table><tr><th>'+cells(line).join('</th><th>')+'</th></tr>';i++;
      while(lines[i+1]?.includes('|'))result+='<tr><td>'+cells(lines[++i]).join('</td><td>')+'</td></tr>';
      result+='</table>';
    }else if(/^#{1,6}\s/.test(line))result+='<h3>'+line.replace(/^#+ /,'')+'</h3>';
    else if(/^[-*]\s/.test(line))result+='<ul><li>'+line.slice(2)+'</li></ul>';
    else if(line)result+='<p>'+line+'</p>';
  }
  return result;
}
const questions=['当前仓盈利概率和 P10 风险如何？','东二环和金山 PK，拆解利润差额','高新区跨江盲区在哪里？','预算 6 万的双仓组合怎么选？','当前仓晚高峰骑手怎么排班？','本应用调用了哪些高德 MCP 与开放平台能力？'];
$('questions').innerHTML=questions.map(v=>`<button>${v}</button>`).join('');
group('questions',i=>ask(questions[i]));
async function ask(q){
  if(!q.trim())return;
  const card=document.createElement('div'),answer=document.createElement('div');
  card.className='box';
  const body={...request(),...portfolio,question:q};
  card.innerHTML=`<strong>${esc(q)}</strong><p>${esc(short(sid))} · ${body.max_riding_min}m · ${body.net_incremental?'净增量':'账面'} · ${body.weather_stress_mode?'暴雨':'常态'}</p>`;
  $('chat').append(card);card.append(answer);answer.textContent='正在分析…';
  $('question').value='';$('workspace').scrollTop=$('workspace').scrollHeight;
  try{
    const r=await api('assistant/ask',body);
    answer.innerHTML=`<small>${r.engine==='llm'?'Grounded LLM + 工具链':'离线确定性空间推理'}</small><details><summary>工具链执行轨迹 · ${r.tool_trace.length}</summary>${r.tool_trace.map(v=>`<span class="pill">${esc(v)}</span>`).join('')}</details>`+
      micro(r.highlights.map(h=>[h.label,String(h.value??'—')+(h.unit||'')]))+markdown(r.answer)+`<p class="gold">${esc(r.warnings.join(' '))}</p>`;
  }catch(e){answer.textContent=e.message;}
}
$('ask').onsubmit=e=>{e.preventDefault();ask($('question').value);};
$('question').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('ask').requestSubmit();}};
function matrix(){
  $('matrix').innerHTML=panel('高德开放平台能力矩阵',`<table><thead><tr><th>MCP 工具 / REST 端点</th><th>业务用途</th><th>输出</th></tr></thead><tbody>${Object.values(data.capabilities).map(c=>`<tr><td><b class="accent">${esc(c.tool_name)}</b><br>${c.endpoints.map(esc).join('<br>')}</td><td>${esc(c.purpose)}</td><td>${esc(c.metric)}</td></tr>`).join('')}</tbody></table>`,'','link');
}
function audit(){
  latest('audit',()=>api('amap/audit?format=json'),r=>{
    $('logTitle').textContent='实际请求审计 · '+r.logs.length+' 条';
    $('logs').innerHTML=r.logs.reverse().map(l=>`<details><summary><b class="${l.success?'gain':'loss'}">${l.success?'成功':'失败'}</b> ${esc(l.channel)} · ${esc(l.tool_name)} · ${num(l.latency_ms)} ms</summary>${esc(l.timestamp)}<p>${esc(l.result_summary||l.error)}</p></details>`).join('')||'暂未记录高德请求';
  });
}
$('refresh').onclick=audit;
async function auditFile(copy){
  try{
    const md=await api('amap/audit?format=markdown');
    if(copy){await navigator.clipboard.writeText(md);toast('第四章已复制');}
    else download(md,'第四章 高德能力清单.md','text/markdown');
  }catch(e){toast(e.message);}
}
$('copy').onclick=()=>auditFile(true);$('auditDownload').onclick=()=>auditFile(false);
function status(){
  $('configStatus').textContent=[['Web',health.amap_configured],['JS',health.has_js_key],['LLM',health.llm_configured]].map(([k,v])=>k+(v?' 已配置':' 未配置')).join('　');
  $('settings').elements.prefer_mcp.checked=health.prefer_mcp;
  const btn=document.querySelector('header [data-action="config"]');
  btn.classList.toggle('live',health.amap_configured);
  btn.title=$('configStatus').textContent+(health.prefer_mcp?' · MCP 优先':' · REST 优先');
}
async function readConfig(){
  await Promise.all([
    api('health').then(h=>{health=h;status();}),
    api('map/config').then(c=>Geo.config(c))
  ]);
}
let busy=false;
async function mutate(task,done){
  if(busy)return toast('上一项操作尚未结束');
  busy=true;
  try{await done(await task());}
  catch(e){toast(e.message);}
  finally{busy=false;}
}
function openConfig(){status();$('config').showModal();}
$('settings').onsubmit=e=>{
  e.preventDefault();
  const f=e.currentTarget,obj=Object.fromEntries([...new FormData(f)].filter(([,v])=>v.trim()));
  obj.prefer_mcp=f.elements.prefer_mcp.checked;
  mutate(()=>api('amap/config',obj),async()=>{
    f.reset();await readConfig();toast('运行时配置已保存');
  });
};
function runAction(action){
  if(action==='config')return openConfig();
  if(busy)return toast('上一项操作尚未结束');
  const sync=action==='sync';
  const report=v=>{$('probe').textContent=v;$('configStatus').textContent=v;};
  report(sync?'正在同步福州高德数据…':'MCP 握手与天气探活中…');
  mutate(async()=>{
    try{return await api('amap/'+action,{});}
    catch(e){report(e.message);throw e;}
    finally{audit();}
  },async r=>{
    if(sync){
      report(r.synced?'已更新高德快照':r.message);
      if(r.synced)await reload(null,'live_amap');
    }else{
      const w=r.weather;
      report([r.message,`${r.calls} 次调用 · ${num(r.latency_ms)} ms`,w?`福州 ${w.weather} ${w.temperature}℃ · 风力 ${w.windpower}`:'',r.tools.join(' · ')].filter(Boolean).join('\n'));
    }
  });
}
document.querySelectorAll('[data-action]').forEach(el=>el.onclick=()=>runAction(el.dataset.action));
document.querySelectorAll('[data-close]').forEach(el=>el.onclick=()=>el.closest('dialog').close());
$('config').onclose=()=>$('settings').reset();

let locationData;
function openSite(p){
  invalidate('search');locationData=p;
  const f=$('newSite');f.reset();f.elements.name.value=p.formatted_address?.slice(0,78)||'福州自选仓';
  $('location').textContent=`GCJ-02 · ${p.lng.toFixed(6)}, ${p.lat.toFixed(6)}　${p.warnings?.join(' ')||p.formatted_address||''}`;
  $('custom').showModal();
}
$('search').onsubmit=e=>{
  e.preventDefault();
  if(!data)return;
  let address=$('address').value.trim();
  if(!health.amap_configured&&address==='海峡奥体')address='奥体中心';
  latest('search',()=>api('amap/geocode',{address,city:'福州'}),p=>{Geo.locate(p);openSite(p);});
};
$('newSite').onsubmit=e=>{
  e.preventDefault();
  const f=new FormData(e.currentTarget),{lng,lat,formatted_address}=locationData;
  const body={name:f.get('name'),lng,lat,address:formatted_address||'',area_sqm:+f.get('area_sqm'),rent_per_sqm_month:+f.get('rent_per_sqm_month'),use_live_amap:f.has('use_live_amap'),data_mode:data.data_mode};
  mutate(()=>api('sites/custom',body),async r=>{
    $('custom').close();scenario.overrides={};setTab(0);
    await reload(r.site.id);
    toast(r.warnings.join(' ')||'候选仓已添加');
  });
};
let reportHTML='',reportBody;
$('export').onclick=()=>{
  if(!data)return;
  reportBody={...request(),...portfolio};
  $('report').showModal();
  $('preview').srcdoc='<p>正在生成 A4 研报…</p>';
  $('print').disabled=$('htmlFile').disabled=true;
  latest('report',()=>api('report/export',{...reportBody,format:'html'}),html=>{
    reportHTML=html;$('preview').srcdoc=html;
    $('htmlFile').disabled=false;
    $('preview').onload=()=>$('print').disabled=false;
  },0,msg=>$('preview').srcdoc='<p>'+esc(msg)+'</p>');
};
$('report').onclose=()=>{invalidate('report');$('preview').onload=null;$('preview').srcdoc='';};
$('print').onclick=()=>$('preview').contentWindow.print();
$('htmlFile').onclick=()=>download(reportHTML,'开仓立项经营评审报告.html','text/html');
$('mdFile').onclick=()=>latest('md',()=>api('report/export',{...reportBody,format:'markdown'}),md=>download(md,'开仓立项经营评审报告.md','text/markdown'));
async function selectMode(mode,blindStory=false){
  try{await reload(null,mode,blindStory);}
  catch(e){
    if(mode==='live_amap'&&e.status===422){
      openConfig();
      toast('尚未同步高德实时快照，请先在高德配置中一键同步');
    }else toast(e.message);
  }
}
for(const button of $('source').children){
  button.disabled=true;
  button.onclick=()=>selectMode(button.dataset.mode);
}
async function reload(id,mode=preferredDataMode,blindStory=false){
  const version=invalidate('overview');
  let d;
  try{d=await api('overview?data_mode='+mode);}
  catch(e){if(version===versions.get('overview'))throw e;return;}
  if(version!==versions.get('overview'))return;
  preferredDataMode=mode;
  for(const key of ['scenario','compare','opt','search','report','md'])invalidate(key);
  if(data&&data.data_mode!==d.data_mode)scenario.overrides={};
  for(const key of ['chat','compare','hourly','solution','financial','kpi','params'])$(key).replaceChildren();
  reportHTML='';reportBody=null;
  if($('report').open)$('report').close();
  data=d;rows=d.ranking;risk=rows.map(r=>({...r.monte_carlo_summary,site_id:r.site_id}));
  sid=site(id||sid)?.id||rows[0].site_id;
  const live=d.data_mode==='live_amap';
  for(const button of $('source').children){
    button.disabled=false;
    const selected=button.dataset.mode===d.data_mode;
    button.setAttribute('aria-pressed',String(selected));
    button.classList.toggle('live',live&&selected);
  }
  $('source').dataset.tip=typeof d.provenance==='string'?d.provenance:JSON.stringify(d.provenance);
  $('weather').textContent=[d.weather?.weather,d.weather?.temperature!=null?d.weather.temperature+'℃':''].join(' ');
  $('coords').textContent='GCJ-02　'+(live?'高德采集 · 街区示意':'示意路网 · 需求估算');
  const options=d.sites.map(p=>`<option value="${esc(p.id)}">${esc(short(p.id))}</option>`).join('');
  ['a','b'].forEach((k,i)=>{$(k).innerHTML=options;$(k).value=directors[i];});
  stopStory();matrix();renderCards();paramsOpen=false;
  if(blindStory)$('stories').children[2].click();
  else recalc(0,id?'focus':'home');
}
function start(){
  readConfig().catch(e=>toast(e.message));
  reload().catch(e=>{
    $('list').innerHTML=`<p>${esc(e.message)}</p><button class="primary">重新连接</button>`;
    $('list').querySelector('button').onclick=start;
  });
}
start();
