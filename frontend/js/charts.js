'use strict';
const Charts=(()=>{
  const cyan='var(--cyan)',red='var(--red)',green='var(--green)',gold='var(--gold)',blue='var(--blue)';
  const wrap=(s,h=158)=>`<svg class="plot" viewBox="0 0 416 ${h}" role="img">${s}</svg>`;
  const text=(x,y,v,c='var(--muted)',a='middle')=>`<text x="${x}" y="${y}" fill="${c}" text-anchor="${a}">${esc(v)}</text>`;
  const line=(a,b,c,d,color='var(--line)',dash='')=>`<path d="M${a} ${b}L${c} ${d}" stroke="${color}" stroke-dasharray="${dash}"/>`;
  const bar=(x,y,w,h,c,opacity=1)=>`<rect x="${x}" y="${y}" width="${w}" height="${Math.max(0,h)}" fill="${c}" opacity="${opacity}" rx="2"/>`;
  const hit=(label,s)=>`<g data-tip="${esc(label)}">${s}</g>`;
  const point=(x,y,c,r=4)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}" stroke="var(--panel)" stroke-width="1.5"/>`;
  const path=(pts,c,fill='none')=>`<path d="M${pts.join(' L')}" stroke="${c}" stroke-width="2" fill="${fill}" fill-opacity=".14" stroke-linejoin="round"/>`;
  const range=n=>Array.from({length:n},(_,i)=>i);
  function waterfall(rows){
    let sum=0;
    const data=rows.map(({value,label},i)=>{
      const start=i===7?0:sum;
      sum=start+value;return {start,end:sum,value,label};
    });
    const low=Math.min(0,...data.map(r=>r.end)),high=Math.max(1,...data.map(r=>r.end));
    const y=v=>122-(v-low)/(high-low)*100;
    let s=line(0,y(0),416,y(0),'var(--muted)','3 3');
    data.forEach(({start,end,value,label},i)=>{
      const x=26+i*52,c=value<0?red:i===0?cyan:green;
      const top=Math.min(y(start),y(end));
      if(i<7)s+=line(x+15,y(end),x+37,y(end),'var(--muted)','2 2');
      s+=hit(label+'　'+signed(value,2)+' 元',
        bar(x-16,top,32,Math.max(2,Math.abs(y(end)-y(start))),c,.9)+
        text(x,top-6,signed(value/1e4,1),c)+text(x,147,['毛利','损耗','拣货','配送','租金','人工水电','补货','净利'][i])+bar(x-24,2,48,150,'transparent'));
    });
    return wrap(s);
  }
  function histogram(mc){
    const a=mc.histogram,min=a[0].bin_start,max=a.at(-1).bin_end;
    const x=v=>12+(v-min)*392/(max-min||1),peak=Math.max(...a.map(r=>r.count),1);
    let s='';
    for(let i=0;i<4;i++)s+=line(12,130-i*30,404,130-i*30);
    a.forEach((r,i)=>{
      const h=r.count*92/peak;
      s+=hit(`${num(r.bin_start)} 至 ${num(r.bin_end)} 元\n${r.count} 次 · ${num(r.count*100/mc.iterations,1)}%`,
        bar(13+i*24.5,130-h,22,h,r.is_profit?green:red,.86)+bar(12+i*24.5,24,24.5,109,'transparent'));
    });
    const marks=[min,(min+max)/2,max];
    if(min<0&&max>0){
      s+=line(x(0),20,x(0),132,'var(--text)','4 3');
      for(let j=marks.length-1;j>=0;j--)if(Math.abs(x(marks[j])-x(0))<35)marks.splice(j,1);
      marks.push(0);
    }
    marks.forEach(v=>s+=text(Math.max(23,Math.min(x(v),393)),147,v?num(v/1e4,1)+'万':'0'));
    [10,50,90].forEach((p,i)=>{
      const v=mc['p'+p+'_monthly_profit'],pos=x(v),c=[gold,cyan,'var(--text)'][i];
      s+=hit('P'+p+'　'+signed(v,2)+' 元',line(pos,19,pos,130,c,'3 3')+text(pos,13,'P'+p,c));
    });
    return wrap(s);
  }
  function sensitivity(u,be){
    const a=u.sensitivity_curve,lo=Math.min(400,u.daily_orders),hi=Math.max(2200,u.daily_orders);
    const x=v=>41+(v-lo)*347/(hi-lo);
    const vals=[0,u.monthly_net_profit,...a.map(r=>r.monthly_net_profit)],min=Math.min(...vals),max=Math.max(...vals);
    const y=v=>126-(v-min)*102/(max-min||1);
    let s='';
    for(const k of [0,.25,.5,.75,1]){
      const v=min+(max-min)*k;
      s+=line(40,y(v),394,y(v))+text(36,y(v)+4,num(v/1e4,1),'var(--muted)','end');
    }
    s+=line(41,y(0),395,y(0),gold,'4 3')+path(a.map(r=>[x(r.daily_orders),y(r.monthly_net_profit)]),cyan);
    a.forEach((r,i)=>{
      const px=x(r.daily_orders);
      s+=hit(r.daily_orders+' 单/日　'+signed(r.monthly_net_profit,2)+' 元',point(px,y(r.monthly_net_profit),cyan,3)+bar(px-9,17,18,115,'transparent'));
      if(i%3===0)s+=text(px,146,r.daily_orders);
    });
    if(valid(be)&&be>=lo&&be<=hi)s+=hit('保本 '+num(be,1)+' 单/日',point(x(be),y(0),gold,5)+text(x(be),y(0)+ (y(0)>104?-9:15),'保本',gold));
    const px=x(u.daily_orders),py=y(u.monthly_net_profit);
    return wrap(s+hit('当前 '+num(u.daily_orders)+' 单/日　'+signed(u.monthly_net_profit,2)+' 元',line(px,py,px,129,cyan,'2 3')+point(px,py,green,6)+text(px,py-10,'当前',green)));
  }
  function radar(a,b){
    const keys=['demand','access','competition','economics'];
    const pts=values=>keys.map((k,i)=>[208+Math.sin(i*Math.PI/2)*values[i]*.69,94-Math.cos(i*Math.PI/2)*values[i]*.69]);
    let s=line(208,25,208,163)+line(139,94,277,94);
    for(const v of [25,50,75,100])s+=`<polygon points="${pts([v,v,v,v]).join(' ')}" stroke="var(--line)" fill="none"/>`;
    [a,b].forEach(({components},i)=>{
      const c=i?blue:cyan,p=pts(keys.map(k=>components[k]));
      s+=path([...p,p[0]],c,c)+p.map(([x,y],j)=>hit((i?'B ':'A ')+num(components[keys[j]],2),point(x,y,c))).join('');
    });
    ['需求','履约','竞争','财务'].forEach((v,i)=>{
      const k=keys[i];
      s+=text([208,346,208,70][i],[13,98,184,98][i],v+' '+num(a.components[k])+' / '+num(b.components[k]),'var(--text)');
    });
    return wrap(s,192);
  }
  function bridge(rows){
    const max=Math.max(1,...rows.map(r=>Math.abs(r.value)));
    let s=line(211,0,211,200,'var(--muted)');
    rows.forEach(({label,value},i)=>{
      const w=100*Math.abs(value)/max,y=6+25*i,c=value<0?red:green;
      s+=hit(label+'　'+signed(value,2)+' 元',text(2,y+11,['毛利规模','生鲜损耗','拣货包材','骑手履约','月租金','仓内运营','干线补货','蚕食调整'][i],'var(--text)','start')+
        bar(value<0?211-w:211,y,w,14,c)+text(414,y+11,signed(value,2),c,'end')+bar(0,y,416,18,'transparent'));
    });
    return wrap(s,205);
  }
  function hourly(o){
    const x=i=>30+15.4*i,y=v=>132-105*v/Math.max(o.peak_riders_needed,1);
    const base=y(o.base_fulltime_riders);
    let s=line(22,132,393,132)+text(4,14,'单 '+num(o.peak_orders),cyan,'start')+text(412,14,'人 '+num(o.peak_riders_needed),gold,'end');
    const pts=[];
    o.hourly.forEach((r,i)=>{
      const h=102*r.orders/Math.max(o.peak_orders,1);
      s+=bar(x(i)-6,132-h,12,h,cyan,r.is_peak?.9:.48);
      if(r.crowdsourced_gap)s+=bar(x(i)-5,y(r.riders_needed),10,base-y(r.riders_needed),red,.75);
      if(i%3===0)s+=text(x(i),147,i+'时');
      pts.push([x(i),y(r.riders_needed)]);
    });
    s+=line(22,base,394,base,'var(--text)','4 3')+path(pts,gold);
    o.hourly.forEach((r,i)=>s+=hit(`${r.label} · ${num(r.orders,1)} 单（${num(r.order_share_pct,1)}%）\n在岗 ${r.riders_needed} 人 · 众包缺口 ${r.crowdsourced_gap} 人`,point(...pts[i],gold,3)+bar(x(i)-7,20,15,115,'transparent')));
    return wrap(s);
  }
  return {waterfall,histogram,sensitivity,radar,bridge,hourly};
})();
