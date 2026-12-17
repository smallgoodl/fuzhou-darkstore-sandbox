'use strict';
const Geo=(()=>{
  const root=$('vector'),stage=$('stage');
  const layers={ring:true,area:true,blind:true,route:true,old:false,competitor:true,truck:true,river:true};
  const names=['3km 幻觉圈','骑行等时域','超时盲区','骑行路线','老仓蚕食圈','竞品点','南通补货干线','双江桥梁'];
  $('layerInputs').innerHTML=Object.keys(layers).map((k,i)=>`<label><input type="checkbox" value="${k}" ${layers[k]?'checked':''}>${names[i]}</label>`).join('');
  $('layerInputs').onchange=e=>{layers[e.target.value]=e.target.checked;draw();};
  const canvas=document.createElement('canvas'),svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  root.append(canvas,svg);
  let model,W=root.clientWidth,H=root.clientHeight,center=[119.297,26.062],zoom,mode='home',frame,drag,pin=false,picking=false;
  let config={},native,loading=false,entries=[],lastConfig,painted=false,attempted=false;
  const style=()=>document.body.classList.contains('light')?'amap://styles/normal':'amap://styles/darkblue';
  function autoMap(){
    if(painted&&config.has_js_key===true&&!attempted&&!native&&!loading){
      attempted=true;
      requestAnimationFrame(()=>{if(!native&&!loading&&config.has_js_key)switchMap();});
    }
  }
  const coords=p=>Array.isArray(p)?p:[p.lng,p.lat];
  const mx=100000,my=111195;
  function project(p){
    const [lng,lat]=coords(p);
    if(native){
      const pt=native.lngLatToContainer(new AMap.LngLat(lng,lat));
      return [pt.x,pt.y];
    }
    return [W/2+(lng-center[0])*mx*zoom,H/2-(lat-center[1])*my*zoom];
  }
  function inverse(x,y){
    if(native){
      const p=native.containerToLngLat(new AMap.Pixel(x,y));return [p.lng,p.lat];
    }
    return [center[0]+(x-W/2)/mx/zoom,center[1]-(y-H/2)/my/zoom];
  }
  function view(which){
    if(!model)return;
    mode=which;
    const {data,selected}=model;
    if(mode==='home'){
      center=[119.288,26.062];zoom=Math.min(W/16600,H/17200);
    }else if(mode==='focus'){
      center=coords(selected);zoom=Math.min(W/7400,H/9200);
     }else if(mode==='portfolio'){
      const pts=data.sites.filter(p=>model.ids.includes(p.id));
      if(!pts.length)return view('city');
      const xs=pts.map(p=>p.lng),ys=pts.map(p=>p.lat);
      const width=(Math.max(...xs)-Math.min(...xs))*mx+7200;
      const height=(Math.max(...ys)-Math.min(...ys))*my+7200;
      zoom=Math.min(W/width,Math.max(200,H-175)/height);
      center=[(Math.max(...xs)+Math.min(...xs))/2,(Math.max(...ys)+Math.min(...ys))/2+22/(zoom*my)];
    }else if(mode==='city'){
      const pts=[...data.sites,data.hub,...data.bridges,...data.communities];
      const xs=pts.map(p=>p.lng),ys=pts.map(p=>p.lat);
      center=[(Math.max(...xs)+Math.min(...xs))/2,(Math.max(...ys)+Math.min(...ys))/2];
      zoom=Math.min(W/((Math.max(...xs)-Math.min(...xs))*mx+3300),(H-170)/((Math.max(...ys)-Math.min(...ys))*my+3400));
    }
    if(native)native.setZoomAndCenter(Math.log2(140700*zoom),center,true);
    draw();
  }
  function zoomAt(k,x=W/2,y=H/2){
    if(!model)return;
    mode='free';
    if(native){native.setZoom(native.getZoom()+Math.log2(k));return;}
    const [lng,lat]=inverse(x,y);
    zoom=Math.min(.52,Math.max(.001,zoom*k));
    center=[lng-(x-W/2)/mx/zoom,lat+(y-H/2)/my/zoom];draw();
  }
  $('city').onclick=()=>view('city');$('focus').onclick=()=>view('focus');
  $('plus').onclick=()=>zoomAt(1.4);$('minus').onclick=()=>zoomAt(1/1.4);
  new ResizeObserver(()=>{
    W=root.clientWidth;H=root.clientHeight;
    if(native)native.resize?.();
    if(mode==='free')draw();else view(mode);
  }).observe(root);
  // Schematic neighborhood texture. It is never used for routing or distance.
  let baseKey='';
  function base(){
    const light=document.body.classList.contains('light');
    const key=[light,W,H,zoom,...center].join();
    if(key===baseKey)return;
    baseKey=key;
    const dpr=Math.min(devicePixelRatio,2);
    canvas.width=W*dpr;canvas.height=H*dpr;
    const ctx=canvas.getContext('2d');
    ctx.scale(dpr,dpr);
    const [ox,oy]=project([119.3,26.06]);
    ctx.translate(ox,oy);ctx.scale(zoom,zoom);
    const col=(a,b)=>light?b:a;
    const side=2200;
    // Local blocks with rotated street grids and larger avenues.
    const step=Math.max(1,Math.ceil(.011/zoom));
    for(let i=Math.floor(-ox/zoom/side/step)*step;i<(W-ox)/zoom/side;i+=step)
    for(let j=Math.floor(-oy/zoom/side/step)*step;j<(H-oy)/zoom/side;j+=step){
      let seed=(i*479+j*9143+8789)>>>0;
      const rnd=()=>((seed=(Math.imul(1664525,seed)+1013904223)>>>0)/4294967296);
      ctx.save();ctx.translate(i*side,j*side);ctx.scale(step,step);
      ctx.beginPath();ctx.rect(0,0,side,side);ctx.clip();
      ctx.translate(side/2,side/2);ctx.rotate((rnd()-.5)*1.35);
      for(let x=-1600;x<1600;x+=290){
        for(let y=-1600;y<1600;){
          const h=125+Math.floor(rnd()*220);
          ctx.fillStyle=rnd()<.065?col('#122d32','#d1e8df'):rnd()<.5?col('#111f32','#e4ebf4'):col('#142237','#eaf0f8');
          ctx.fillRect(x,y,265,h-19);
          if(zoom>.025){
            ctx.fillStyle=col('#1a2a40','#dae4ee');
            for(let k=0;k<3;k++)ctx.fillRect(x+16+84*k,y+22,64,h*.55);
          }
          y+=h;
        }
      }
      ctx.restore();
    }
    const roads=[
      [[-9500,3000],[-7200,4000],[-4000,3500],[-2100,1900],[-150,0],[850,-3300],[300,-8600]],
      [[-9900,-3600],[-5000,-1900],[-3200,-1600],[-2600,-3300],[-1300,-4900],[2550,-5100],[4950,-3850],[5400,-1100],[4900,1800],[3900,3500],[1300,5300],[-2650,4800],[-3900,2600],[-3850,-700],[-3200,-1600]],
      [[-8300,1000],[-3400,1900],[-1200,1200],[1700,750],[4100,-300],[5600,-1750],[9000,-1900]],
      [[-12500,-800],[-3600,-450],[450,-1350],[3400,-1450],[9600,-5200]],
      [[-5600,-6000],[-1900,-3900],[2900,-2800],[5850,-3100],[7900,-2300]],
      [[-4400,9400],[-3100,3500],[-450,1100],[2500,200],[3000,-2600],[3400,-6000],[5900,-11000]],
      [[-9000,-9000],[-6100,-5400],[-3300,-3100],[-800,-2000],[1300,-2200],[2400,-500],[2000,3900],[5900,7200]]
    ];
    ctx.lineJoin='round';
    roads.forEach(pts=>{
      ctx.beginPath();ctx.moveTo(...pts[0]);
      pts.slice(1,-1).forEach(([x,y],i)=>ctx.quadraticCurveTo(x,y,(x+pts[i+2][0])/2,(y+pts[i+2][1])/2));
      ctx.lineTo(...pts.at(-1));
      for(const [w,color] of [[96,col('#0d192b','#cfdae8')],[50,col('#344760','#fff')]]){
        ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke();
      }
    });
  }
  const hull=points=>{
    const cross=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
    const half=a=>{const out=[];for(const p of a){
      while(out.length>1&&cross(out.at(-2),out.at(-1),p)<=0)out.pop();
      out.push(p);
    }return out.slice(0,-1);};
    points.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
    return [...half(points),...half(points.reverse())];
  };
  const at=(p,content,info)=>{const [x,y]=project(p);return `<g transform="translate(${x} ${y})" ${info?meta(info):''}>${content}</g>`;};
  const meta=info=>`data-feature="${entries.push(info)-1}"`;
  const label=(v,x,y,cls='')=>`<text x="${x}" y="${y}" class="${cls}" text-anchor="middle">${esc(v)}</text>`;
  const badge=(v,x,y,w,cls='')=>`<g class="badge ${cls}" transform="translate(${x} ${y})"><rect x="${-w/2}" y="-12" width="${w}" height="24" rx="5"/>${label(v,0,4)}</g>`;
  const line=(points,cls,info)=>`<polyline points="${points.map(p=>project(p).join(',')).join(' ')}" class="${cls}" ${info?meta(info):''}/>`;
  const circle=(r,cls)=>`<circle r="${r}" class="${cls}"/>`;
  const info=(name,...body)=>({name,body:body.filter(Boolean)});
  const km=m=>num(m/1000,2)+' km';
  function draw(){
    cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{
      try{render();}
      catch(error){
        if(!native)throw error;
        fallback();toast('高德图层投影异常，已恢复矢量地图');
      }
    });
  }
  function render(){
    if(!model||!W||!H||!zoom)return;
    if(!native)base();
    const {data,selected,rows,ids,sla}=model;
    const unit=native?1/native.getResolution():zoom;
    if(!(unit>0&&Number.isFinite(unit)))throw Error('地图分辨率无效');
    const radius=p=>native?3000/native.getResolution(new AMap.LngLat(...coords(p))):3000*unit;
    const scale=[10,20,50,100,200,500,1000,2000,5000,10000,20000,50000].filter(m=>m*unit<100).at(-1)||10;
    $('scale').style.width=scale*unit+'px';
    $('scale').textContent=scale>=1000?scale/1000+' km':scale+' m';
    entries=[];
    let s='',markers='',tags='',duplicates='';
    if(layers.river){
      for(const river of data.rivers){
        const pts=river.polyline;
        const extend=(a,b)=>a.map((k,i)=>k+10*(k-b[i]));
        const path=[extend(pts[0],pts[1]),...pts,extend(pts.at(-1),pts.at(-2))];
        if(!native)s+=`<g style="stroke-width:${Math.max(6,unit*400)}">${line(path,'water')}</g>`;
        const p=river.id==='minjiang'?pts[8]:pts[6];
        s+=at(p,label(river.name,0,4,'riverName'));
      }
      for(const b of data.bridges)markers+=at(b,`<path class="bridge" d="M0 -8L8 0 0 8 -8 0Z"/><path stroke="currentColor" d="M-3 -3h6m-6 6h6M-2 -3v6m4-6v6"/>`+(b.name==='浦上大桥'||unit>.06?label(b.name,0,21,'bridgeText'):''),info(b.name,b.peak_note));
    }
    if(!native)for(const [name,x,y] of [['鼓楼区',119.292,26.085],['台江区',119.319,26.058],['晋安区',119.342,26.127],['仓山区',119.319,26.021],['大学城',119.217,26.073],['高新区',119.209,26.012],['南通镇',119.257,25.965],['马尾区',119.428,26.01],['金山',119.258,26.05],['鼓山',119.386,26.074]])s+=at([x,y],label(name,0,0,'district'));
    const active=data.sites.filter(p=>ids.includes(p.id));
    if(layers.old)for(const p of data.existing_brand_stores){
      s+=at(p,circle(radius(p),'legacy'));
      markers+=at(p,`<rect class="oldPoint" x="-5" y="-5" width="10" height="10"/>`+label(p.name,0,-10,'oldText'),info(p.name,'同品牌存量仓 · 3 km 蚕食区'));
    }
    if(layers.competitor)for(const p of data.competitors)markers+=at(p,'<path class="competitor" d="M0 -5L5 0 0 5 -5 0Z"/>',info(p.name,'竞品商超参考点'));
    const details=new Map(),placed=[];
    for(const p of active){
      const site=model.short(p.id),routes=data.routes.filter(a=>a.site_id===p.id);
      const area=[project(p)],r=radius(p);
      let paths='';
      if(layers.ring)s+=at(p,circle(r,'radius')+label('3 km',0,-r-7,'distance'));
      if(layers.truck){
        const f=p.replenishment,hub=data.hub;
        const msg=info(hub.name,hub.address,'4.2 m 冷链补货 · '+site,km(f.distance_m)+' / '+num(f.duration_min,1)+' 分钟',f.source.startsWith('live')?'普通驾车代理':'示意干线');
        const points=f.route_polyline?.length?f.route_polyline:[p,hub];
        s+=line(points,'truck',msg);
        if(active.length===1){
          const [x,y]=project(p);
          let anchor,best=Infinity,last;
          for(const point of points){
            const end=project(point);
            const [a,b]=last||end;
            const steps=Math.min(64,Math.ceil(Math.hypot(end[0]-a,end[1]-b)/20));
            for(let k=1;k<=steps;k++){
              const u=a+(end[0]-a)*k/steps,v=b+(end[1]-b)*k/steps;
              const d=Math.hypot(u-x,v-y),delta=Math.abs(d-r-22);
              if(u>58&&u<W-58&&v>106&&v<H-113&&delta<best&&d>55){
                anchor=[u,v];best=delta;
              }
            }
            last=end;
          }
          if(anchor)tags+=at(inverse(...anchor),badge(num(f.distance_m/1000,1)+' km · '+num(f.duration_min)+' min',0,0,114,'freight'),msg);
        }
      }
      for(const route of routes){
        const c=data.communities.find(a=>a.id===route.community_id);
        if(!c)continue;
        const ok=route.riding_duration_min<=sla,blind=!ok&&route.straight_distance_m<=3000;
        const ratio=num(route.detour_ratio,1)+'× · '+num(route.riding_duration_min,1)+'m';
        const msg=info(c.name,site+' · '+route.barrier_tag,'直线 '+km(route.straight_distance_m)+' → 骑行 '+km(route.riding_distance_m),ratio+' / '+(ok?'可达':blind?'伪覆盖盲区':'超时'),num(c.daily_orders)+' 单/日 · '+(route.source.startsWith('live')?'高德骑行':'示意估算'));
        msg.url=c.source_url;
        const prev=details.get(c.id);
        if(!prev||ok||(!prev.ok&&blind))details.set(c.id,{ok,blind,msg,count:(prev?.count||0)+Number(ok)});
        if(ok)area.push(project(c));
        if((ok&&layers.route)||(blind&&layers.blind)){
          const pts=route.route_polyline?.length?route.route_polyline:[p,c];
          paths+=line(pts,blind?'route late':'route',msg)+line(pts,blind?'flow late':'flow')+line(pts,'hit',msg);
        }
        if(blind&&layers.blind&&active.length===1){
          const [x,y]=project(c);
          if(x<0||x>W||y<0||y>H)continue;
          const dx=Math.max(56,Math.min(W-56,x+(x>W-122?-62:62)))-x;
          const top=98,bottom=Math.max(top,H-112);
          let offset=Math.min(bottom,Math.max(top,y-14))-y;
          for(let i=0;i<placed.length*2+1;i++){
            const v=y+offset+Math.ceil(i/2)*28*(i%2?1:-1);
            if(v>=top&&v<=bottom&&!placed.some(([a,b])=>Math.abs(a-x-dx)<110&&Math.abs(b-v)<27)){
              offset=v-y;break;
            }
          }
          placed.push([x+dx,y+offset]);
          tags+=at(c,`<path d="M0 0l${dx} ${offset}" stroke="var(--red)"/>`+badge(ratio,dx,offset,106,'danger'),msg);
        }
      }
      if(layers.area&&area.length>=3)s+=`<polygon class="coverage" points="${hull(area).join(' ')}"/>`;
      s+=paths;
    }
    for(const c of data.communities){
      const v=details.get(c.id),msg=v?.msg||{...info(c.name,num(c.daily_orders)+' 单/日','当前仓无关联路线'),url:c.source_url};
      if(v?.count>1)msg.body.push(v.count+' 仓重复覆盖');
      if(v?.count>1)duplicates+=at(c,circle(10,'duplicate')+circle(6,'duplicate'),msg);
      markers+=at(c,circle(v?.ok||v?.blind&&layers.blind?4:2.5,v?.ok?'reachable':v?.blind&&layers.blind?'timeout':'node')+circle(7,'hit'),msg);
    }
    if(layers.truck&&mode==='home'&&project(data.hub)[1]>H-35){
      const [hx]=project(data.hub);
      markers+=at(inverse(hx,H-53),badge('↓ 南通生鲜大仓',0,0,112,'freight'),info(data.hub.name,data.hub.address,'4.2 m 冷链干线 · 全城视野查看仓位'));
    }else if(layers.truck)markers+=at(data.hub,badge('南通生鲜大仓',0,0,104,'freight'),info(data.hub.name,data.hub.address,'4.2 m 厢货 · 冷链补货'));
    for(const p of [...data.sites].sort((a,b)=>Number(ids.includes(a.id))-Number(ids.includes(b.id)))){
      const [sx,sy]=project(p);if(sx<0||sx>W||sy<0||sy>H)continue;
      if(model.multi&&!ids.includes(p.id)){
        markers+=at(p,circle(6,'node'),{...info(p.name,'未入选当前组合'),id:p.id});
        continue;
      }
      const a=ids.includes(p.id),row=rows.find(q=>q.site_id===p.id),title=model.short(p.id);
      const msg=info(p.name,p.address,p.positioning,row&&`预计 ${num(row.ue.daily_orders)} 单/日 · 月利 ${wan(row.ue.monthly_net_profit)}`,row&&`可达 ${row.metrics.covered_count} 个 · 盲区 ${row.metrics.blind_spots.length} 个`,p.riding_source);
      msg.id=p.id;
      const w=Math.min(142,title.length*13+20);
      markers+=at(p,`<g class="depot ${a?'selected':''}">${a?circle(24,'halo'):''}${circle(a?15:12,'core')}<path transform="translate(-9 -9) scale(.75)" d="${icons.warehouse}"/>${badge(title.slice(0,9),0,a?-33:-29,w)}</g>`,msg);
    }
    svg.innerHTML=s+markers+tags+duplicates;
    if(!painted){painted=true;autoMap();}
  }

  const card=$('diagnose');
  function hide(){pin=false;card.hidden=true;}
  function inspect(e,lock=false){
    const item=entries[e.target.closest('[data-feature]')?.dataset.feature];
    if(!item||picking){hide();return;}
    pin=lock;
    card.classList.toggle('locked',lock);
    const link=/^https:\/\/(?:[\w-]+\.)*amap\.com\//i.test(item.url)?`<a href="${esc(item.url)}" target="_blank" rel="noopener">查看参考 POI ↗</a>`:'';
    card.innerHTML=`<strong>${esc(item.name)}</strong>${item.body.map(v=>`<div>${esc(v)}</div>`).join('')}${link}`;
    place(card,e.clientX,e.clientY);
    if(lock&&item.id){model.choose(item.id);pin=true;place(card,e.clientX,e.clientY);}
  }
  card.onclick=hide;
  root.addEventListener('wheel',e=>{
    if(native)return;
    e.preventDefault();hide();
    const b=root.getBoundingClientRect();zoomAt(e.deltaY<0?1.17:1/1.17,e.clientX-b.x,e.clientY-b.y);
  },{passive:false});
  root.onpointerdown=e=>{
    if(e.button!==0||native)return;
    drag={x:e.clientX,y:e.clientY,start:center};hide();
  };
  stage.onpointermove=e=>{
    if(!model)return;
    const b=root.getBoundingClientRect(),[lng,lat]=inverse(e.clientX-b.x,e.clientY-b.y);
    $('coords').textContent=`GCJ-02　${lng.toFixed(4)}° E　${lat.toFixed(4)}° N`;
    if(drag&&Math.hypot(e.clientX-drag.x,e.clientY-drag.y)>3){
      drag.moved=true;mode='free';root.setPointerCapture(e.pointerId);
      center=[drag.start[0]-(e.clientX-drag.x)/mx/zoom,drag.start[1]+(e.clientY-drag.y)/my/zoom];draw();
    }else if(!pin&&!drag)inspect(e);
  };
  stage.onpointerleave=()=>{if(!pin)hide();if(!drag?.moved)drag=null;};
  root.onpointercancel=()=>drag=null;
  function pick(x,y){
    const [lng,lat]=inverse(x,y);
    if(lng<118||lng>120.7||lat<25||lat>27)return toast('请在福州范围内点选');
    togglePick(false);model.add({lng,lat});
  }
  root.onpointerup=e=>{
    const moved=drag?.moved;drag=null;
    if(moved||e.button!==0||!model)return;
    if(picking){
      const b=root.getBoundingClientRect();pick(e.clientX-b.x,e.clientY-b.y);
    }else inspect(e,true);
  };
  function togglePick(v){
    picking=v;hide();
    stage.classList.toggle('picking',v);$('pick').classList.toggle('on',v);
    native?.setDefaultCursor?.(v?'crosshair':'grab');
    if(v)toast('点击地图选址，按 Esc 退出');
  }
  $('pick').onclick=()=>togglePick(!picking);
  document.addEventListener('keydown',e=>{if(e.key==='Escape'){togglePick(false);hide();}});
  function fallback(){
    hide();drag=null;
    if(native){
      const map=native;native=null;
      try{
        const c=map.getCenter(),unit=1/map.getResolution();
        if(Number.isFinite(c.lng+c.lat+unit)&&unit>0){center=[c.lng,c.lat];zoom=unit;}
      }catch{/* 保留上一次矢量视野 */}
      try{map.destroy();}catch{/* SDK 初始化中断 */}
    }
    $('amap').replaceChildren();$('amap').hidden=true;
    $('engine').title='切换至高德 JS API 2.0';
    root.classList.remove('overlay');$('engine').innerHTML=icon('map')+'内置矢量';draw();
  }
  async function switchMap(){
    if(native)return fallback();
    if(!model||loading)return;
    if(!config.has_js_key)return model.openConfig();
    
    attempted=true;loading=true;$('engine').textContent='加载高德…';
    const target=config;
    let map;
    try{
      if(lastConfig&&lastConfig!==config.js_key&&window.AMap)throw Error('JS Key 已更新，请刷新页面再切换');
      window._AMapSecurityConfig={securityJsCode:config.js_security_code};
      lastConfig=config.js_key;
      if(!window.AMap)await new Promise((resolve,reject)=>{
        const script=document.createElement('script');
        const timeout=setTimeout(()=>{script.remove();reject(Error('高德脚本加载超时'));},9000);
        script.onload=()=>{clearTimeout(timeout);resolve();};
        script.onerror=()=>{clearTimeout(timeout);reject(Error('高德脚本无法加载，请检查网络'));};
        script.src='https://webapi.amap.com/maps?v=2.0&key='+encodeURIComponent(config.js_key);
        document.head.append(script);
      });
      $('amap').hidden=false;
      const initialStyle=style();
      map=new AMap.Map('amap',{center,zoom:Math.log2(140700*zoom),viewMode:'2D',rotateEnable:false,pitchEnable:false,mapStyle:initialStyle});
      await new Promise((resolve,reject)=>{
        const timeout=setTimeout(()=>reject(Error('高德底图超时，请检查域名、Key 与安全密钥')),11000);
        map.on('complete',()=>{clearTimeout(timeout);resolve();});
        map.on('error',()=>{clearTimeout(timeout);reject(Error('高德底图加载异常'));});
      });
      if(target.js_key!==config.js_key||target.js_security_code!==config.js_security_code)throw Error('JS Key 已更新，请刷新页面');
      if(style()!==initialStyle)map.setMapStyle(style());
      map.setZoomAndCenter(Math.log2(140700*zoom),center,true);
      drag=null;hide();
      native=map;root.classList.add('overlay');$('engine').innerHTML=icon('map')+'高德 JS 2.0';
      $('engine').title='切换至内置矢量';
      for(const name of ['mapmove','zoomchange','moveend','zoomend','resize'])map.on(name,()=>{
        if(native!==map)return;
        if(name!=='resize')mode='free';
        hide();draw();
      });
      map.on('click',e=>{if(picking)pick(e.pixel.x,e.pixel.y);else hide();});
      render();
    }catch(e){
      if(map&&native!==map){try{map.destroy();}catch{/* 清理不完整的 SDK 实例 */}}
      fallback();toast((/^(高德|JS Key)/.test(e.message)?e.message:'高德初始化失败，请核对配置')+'，已恢复矢量地图');
    }
    finally{loading=false;}
  }
  $('engine').onclick=()=>switchMap();
  return {
    config(c){
      if(c.js_key!==config.js_key||c.js_security_code!==config.js_security_code){
        if(native)fallback();
        attempted=false;
      }
      config=c;autoMap();
    },
    update(m,which){
      if(mode==='portfolio'&&!m.multi&&!which)which='home';
      if(model&&model.sla!==m.sla)hide();
      model=m;if(which){hide();view(which);}else draw();},
    story(old){Object.keys(layers).forEach((key,i)=>{layers[key]=key!=='old'||old;$('layerInputs').children[i].firstChild.checked=layers[key];});},
    theme(){native?.setMapStyle(style());draw();},
    locate(p){center=coords(p);zoom=.073;view('free');}
  };
})();
