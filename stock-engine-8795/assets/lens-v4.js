"use strict";
const StockAtlas=(()=>{
 const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const fin=Number.isFinite, list=x=>Array.isArray(x)?x:[];
 const fmt=(x,max=0)=>x.toLocaleString("en-AU",{maximumFractionDigits:max});
 const money=x=>fin(x)?(x<0?"−":"")+"A$"+(x&&Math.abs(x)<.5?"<1":fmt(Math.abs(x))):"Unavailable";
 const pct=x=>fin(x)?(x>0&&x<.0005?"<0.05":fmt(x*100,1))+"%":"—";
 const brokerKeys=["ibkr","moomoo_au","moomoo_sg","webull_au","angelone"];
 const timestamp=x=>typeof x==="string"&&fin(Date.parse(x))?new Date(x).toLocaleString("en-AU",{timeZone:"Australia/Sydney",dateStyle:"medium",timeStyle:"short"})+" Sydney":"Capture time unavailable";
 const clean=x=>typeof x==="string"?x.trim().toUpperCase():"";
 const mark=r=>r.mark_status==="verified"&&fin(r.market_value_aud);
 const qty=r=>fin(r.shares)?r.shares:fin(r.units)?r.units:null;
 const symbol=r=>String(r.symbol||r.source_symbol||"Unlabelled lot");
 const cls=r=>brokerKeys.includes(r.broker_key)?r.broker_key:"other";
 function model(p,scope){
  const rows=list(p?.positions).filter(r=>r&&typeof r==="object"&&(!scope||r.broker_key===scope));
  const long=[],excluded={short:[],zero:[],missing:[]};
  rows.forEach((r,id)=>{
   const x={r,id,symbol:symbol(r),broker:String(r.broker||r.broker_key||"Unlabelled broker"),key:cls(r),value:r.market_value_aud};
   if(qty(r)<0||(mark(r)&&x.value<0))excluded.short.push(x);
   else if(qty(r)===0||(mark(r)&&x.value===0))excluded.zero.push(x);
   else if(qty(r)>0&&mark(r)&&x.value>0)long.push(x);
   else excluded.missing.push(x);
  });
  long.sort((a,b)=>b.value-a.value||a.id-b.id);
  const total=long.reduce((t,x)=>t+x.value,0);
  return {long,excluded,total,top:long.slice(0,3).reduce((t,x)=>t+x.value,0),scope:scope||""};
 }
 function layout(lots,w=1000,h=500,x=0,y=0){
  if(!lots.length)return [];
  if(lots.length===1)return [{...lots[0],x,y,w,h}];
  const sum=lots.reduce((n,k)=>n+k.value,0);
  let i=1,n=lots[0].value;
  while(i<lots.length-1&&n+lots[i].value/2<sum/2){n+=lots[i++].value;}
  const f=n/sum,a=lots.slice(0,i),b=lots.slice(i);
  return w>=h?[...layout(a,w*f,h,x,y),...layout(b,w*(1-f),h,x+w*f,y)]:[...layout(a,w,h*f,x,y),...layout(b,w,h*(1-f),x,y+h*f)];
 }
 function cohort(m,x){
  const r=x.r,t=clean(r.symbol),cc=clean(r.currency);
  const type=v=>clean(v.instrument_type||v.asset_class||v.security_type);
  const derivative=v=>/OPTION|FUTURE|SWAP|CFD|DERIVATIVE|WARRANT/.test(type(v))||/\d{6}[CP]\d{8}$/.test(clean(v.source_symbol||v.symbol));
  if(!/^[A-Z][A-Z0-9.:-]{0,15}$/.test(t)||!/^[A-Z]{3}$/.test(cc)||derivative(r))return [];
  const same=m.long.filter(y=>clean(y.r.symbol)===t&&clean(y.r.currency)===cc&&!derivative(y.r));
  const known=new Set(same.map(y=>type(y.r)).filter(Boolean));
  return new Set(same.map(y=>y.r.broker_key).filter(Boolean)).size>=2&&known.size<=1?same:[];
 }
 const state=new WeakMap(), scopes=new Map(), models=new Map();
 let currentModel;
 const keyIndex=new Map();
 function rows(xs){return xs.map(x=>"<li>"+esc(x.symbol)+" · "+esc(x.broker)+"</li>").join("");}
 function detail(m,x){
  if(!x)return "<p>No verified positive long AUD marks in this scope.</p>";
  const r=x.r,p=r.open_position_pnl||{},same=cohort(m,x),whole=same.reduce((s,k)=>s+k.value,0);
  const rates=fin(r.fx_per_aud)&&r.fx_per_aud>0&&fin(r.market_value)&&r.currency?
    esc(r.currency)+" "+esc(fmt(r.market_value,2))+" ÷ "+esc(fmt(r.fx_per_aud,6))+" "+esc(r.currency)+" per A$1":"Native conversion unavailable";
  const grouped=new Map();
  for(const k of same){const b=grouped.get(k.key)||{name:k.broker,value:0};b.value+=k.value;grouped.set(k.key,b);}
  return '<div class="at-lot"><div><strong>'+esc(x.symbol)+'</strong> <span>'+esc(x.broker)+'</span></div><div><b>'+esc(money(x.value))+'</b> <small>'+esc(pct(x.value/m.total))+' of marked longs</small></div></div>'+
   '<dl class="at-proof"><div><dt>Native conversion</dt><dd>'+rates+'<small>FX reference '+esc(r.fx_date||"unavailable")+'</small></dd></div>'+
   '<div><dt>Mark and source</dt><dd>'+esc(timestamp(r.as_of))+'<small>'+esc(r.source||"Source unavailable")+(r.mark_basis?' · '+esc(r.mark_basis):'')+'</small></dd></div>'+
   '<div><dt>Matched mark change</dt><dd>'+ (fin(r.mark_change_aud)&&r.prior_date?esc(money(r.mark_change_aud))+'<small>vs '+esc(r.prior_date)+'</small>':"Not comparable")+'</dd></div>'+
   '<div><dt>Open P&amp;L · matched cost</dt><dd>'+ (p.status==="verified"&&fin(p.gain_aud)?esc(money(p.gain_aud))+'<small>Cost evidence: '+esc(timestamp(p.cost_as_of))+'</small>':"Cost not verified")+'</dd></div></dl>'+
   (same.length?'<section class="at-repeat"><h3>'+esc(x.symbol)+' · same reported '+esc(r.currency)+' symbol</h3><strong>'+esc(money(whole))+' · '+esc(pct(whole/m.total))+' across '+grouped.size+' brokers</strong><ul>'+[...grouped.values()].sort((a,b)=>b.value-a.value).map(y=>'<li>'+esc(y.name)+' <b>'+esc(money(y.value))+'</b></li>').join("")+'</ul><p>Same reported symbol and currency, not confirmed instrument identity or look-through exposure.</p></section>':"")+
   '<button type="button" class="at-drill">Find this lot in holdings</button>';
 }
 function render(p,scope=""){
  const m=model(p,scope);
  currentModel=m;
  const selected=m.long.find(x=>x.id===scopes.get(m.scope))||m.long[0], bro=new Map();
  m.long.forEach(x=>{const a=bro.get(x.key)||{name:x.broker,v:0};a.v+=x.value;bro.set(x.key,a);});
  const tiles=layout(m.long).map(z=>{
   const style='--x:'+z.x/10+'%;--y:'+z.y/5+'%;--w:'+z.w/10+'%;--h:'+z.h/5+'%';
   return '<button class="at-tile at-'+z.key+'" style="'+style+'" type="button" data-at-id="'+z.id+'" tabindex="-1" aria-label="'+esc(z.symbol+' · '+z.broker+' · '+money(z.value))+'" aria-pressed="'+(selected?.id===z.id)+'">'+(z.w>70&&z.h>32?'<span>'+esc(z.symbol)+'</span>':'')+'</button>';
  }).join("");
  return '<section class="position-atlas" data-position-atlas aria-label="Marked long position atlas"><header><div><p class="at-eyebrow">PORTFOLIO LENS / POSITION ATLAS</p><h2>Where the marked value sits</h2><p>Tile area is each lot’s share of verified positive long marks in this scope. Not account NAV.</p></div><div class="at-total"><strong>'+esc(m.long.length?money(m.total):"—")+'</strong><span>'+m.long.length+' marked long lots'+(m.total>0?' · Top three '+esc(pct(m.top/m.total)):'')+'</span></div></header>'+
   (m.long.length?'<div class="at-grid"><div><div class="at-map" role="group" aria-label="Area-weighted marked lots; use the Position lot selector for keyboard navigation">'+tiles+'</div><ul class="at-key">'+[...bro.entries()].map(([k,a])=>'<li><i class="at-'+k+'"></i>'+esc(a.name)+' <b>'+esc(money(a.v))+' · '+esc(pct(a.v/m.total))+'</b></li>').join("")+'</ul></div><div class="at-inspect"><label for="at-lot-select">Position lot</label><select id="at-lot-select">'+m.long.map(x=>'<option value="'+x.id+'"'+(selected?.id===x.id?' selected':'')+'>'+esc(x.symbol+" · "+x.broker+" · "+money(x.value))+'</option>').join("")+'</select><div data-at-detail aria-live="polite">'+detail(m,selected)+'</div></div></div>':detail(m,null))+
   '<details class="at-excluded"><summary>Not in the area base · '+m.excluded.short.length+' short · '+m.excluded.zero.length+' zero · '+m.excluded.missing.length+' unverified</summary>'+Object.entries(m.excluded).filter(([,v])=>v.length).map(([k,v])=>'<h3>'+({short:"Short positions",zero:"Zero lots",missing:"Missing or unverified quantity/mark"}[k])+'</h3><ul>'+rows(v)+'</ul>').join("")+'</details></section>';
 }
 function bind(root,drill){
  if(!root||!currentModel||state.has(root))return;
  const m=currentModel,select=root.querySelector("#at-lot-select"), pane=root.querySelector("[data-at-detail]");
  if(!select||!pane)return;
  let active=m.long.find(x=>String(x.id)===select.value);
  const set=id=>{
   const x=m.long.find(o=>String(o.id)===String(id));if(!x)return;
   active=x;scopes.set(m.scope,x.id);select.value=String(x.id);
   root.querySelectorAll("[data-at-id]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.atId===String(x.id))));
   pane.innerHTML=detail(m,x);
  };
  select.addEventListener("change",()=>set(select.value));
  root.addEventListener("click",ev=>{
   const t=ev.target.closest("[data-at-id]");
   if(t)set(t.dataset.atId);
   else if(ev.target.closest(".at-drill")&&active)drill?.({symbol:active.symbol,broker:active.r.broker_key});
  });
  state.set(root,true);
 }
 return {model,layout,cohort,render,bind};
})();