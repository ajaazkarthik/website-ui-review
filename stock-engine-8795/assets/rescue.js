/* Rebuilt Glance from saved-read-only values. Currencies, valuations and clock scopes stay explicit. */
"use strict";
const StockRescue=(()=>{
const e=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const f=Number.isFinite, dayms=864e5;
const D=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)?Date.parse(s+"T00:00:00Z"):NaN;
const date=s=>f(D(s))?new Date(D(s)).toLocaleDateString("en-AU",{timeZone:"UTC",day:"numeric",month:"short"}):"Not recorded";
const receipt=s=>typeof s==="string"&&f(Date.parse(s))?new Date(s).toLocaleString("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"})+" Sydney":"No verified capture";
const n=(v,d=0)=>f(v)?Math.abs(v).toLocaleString("en-AU",{minimumFractionDigits:d,maximumFractionDigits:d}):"—";
const m=(v,unit="A$",signed=false,d=0)=>f(v)?(v<0?"−":signed&&v>0?"+":"")+unit+n(v,d):"—";
const pct=(v,d=1)=>f(v)?(v<0?"−":v>0?"+":"")+n(v,d)+"%":"—";
const compared=(v,b)=>f(v)&&f(b)&&b>0?(v/b-1)*100:null;
const tone=v=>v<0?"rescue-neg":v>0?"rescue-pos":"";
const spec=[
 ["ibkr","IBKR","Net liquidation","circle",""],
 ["moomoo_au","Moomoo AU","Net assets","diamond","8 4"],
 ["moomoo_sg","Moomoo SG","Net assets","square","13 6"],
 ["webull_au","Webull AU","Securities + cash estimate","triangle","3 4"],
 ["angelone","Angel One","Shares only · cash unverified","cross","10 4 2 4"]];
const titles=[["compare","All 5 accounts"],["five","Five-account total"],["four","Four-account subtotal"],...spec.map(([k,l])=>[k,l])];
const has=(r,k)=>r?.groups?.[k]!=null&&f(r.accounts?.[k]);
const aligned=r=>r?.groups?.five!=null&&f(r.five)&&spec.every(([k])=>has(r,k));
const same=(r,b)=>r?.groups?.five===b?.groups?.five&&spec.every(([k])=>r?.groups?.[k]===b?.groups?.[k]);

function comparison(data,state){
 const end=data.pinned;if(!aligned(end)||!f(D(end.date)))return null;
 const range=state.range==="all"?366:Number(state.range)||30;
 const rows=(data.rows||[]).filter(x=>f(D(x.date))&&x.date<=end.date&&D(x.date)>=D(end.date)-(range-1)*dayms).sort((a,b)=>a.date.localeCompare(b.date));
 let bank=rows.filter(aligned),cut=-1;bank.forEach((r,i)=>{if(!same(r,end))cut=i;});bank=bank.slice(cut+1);
 const first=bank[0],usd=state.mode==="aud",shown=usd?rows:bank;
 if(!first||!shown.length)return null;
 const focus=shown.find(x=>x.date===state.selected)||shown.at(-1);
 const previous=rows.find(x=>D(focus.date)-D(x.date)===dayms);
 const series=spec.map(([key,name,basis,marker,dash])=>{
  const seg=[]; const v=r=>has(r,key)?(usd?r.accounts[key]:aligned(r)&&same(r,first)?compared(r.accounts[key],first.accounts[key]):null):null;
  for(const r of shown){
   const y=v(r);if(!f(y))continue;
   const last=seg.at(-1)?.at(-1)?.r;
   if(!last||r.groups[key]!==last.groups[key]||D(r.date)-D(last.date)!==dayms)seg.push([]);
   seg.at(-1).push({r,y});
  }
  const amount=has(focus,key)?focus.accounts[key]:null;
  const delta=f(amount)&&has(previous,key)&&previous.groups[key]===focus.groups[key]?amount-previous.accounts[key]:null;
  return {key,name,basis,marker,dash,amount,delta,change:aligned(focus)&&same(focus,first)?compared(amount,first.accounts[key]):null,seg};
 });
 const delta=aligned(previous)&&aligned(focus)&&same(previous,focus)?focus.five-previous.five:null;
 return {end,first,shown,focus,previous,series,usd,delta};
}
const select=s=>'<label class="px-series" for="tl-scope"><span>View</span><select id="tl-scope">'+titles.map(([k,v])=>'<option value="'+k+'"'+(k===s?' selected':'')+'>'+v+'</option>').join("")+'</select></label>';
const sw=(mode,txt,s)=>'<button type="button" data-px-mode="'+mode+'" aria-pressed="'+String((s.mode||"pct")===mode)+'">'+txt+'</button>';
const rangeButtons=s=>[["7","7D"],["30","30D"],["90","90D"],["all","1Y"]].map(([k,l])=>'<button type="button" data-tl-range="'+k+'" aria-pressed="'+String(s.range===k)+'">'+l+'</button>').join("");
function dot(marker,x,y,r=3.3){
 const fmt=v=>(Math.round(v*100)/100);
 x=fmt(x);y=fmt(y);
 if(marker==="circle")return '<circle class="px-point" cx="'+x+'" cy="'+y+'" r="'+r+'"/>';
 if(marker==="square")return '<rect class="px-point" x="'+fmt(x-r)+'" y="'+fmt(y-r)+'" width="'+(r*2)+'" height="'+(r*2)+'"/>';
 if(marker==="diamond")return '<path class="px-point" d="M'+x+' '+fmt(y-r*1.3)+'l'+r*1.3+' '+r*1.3+' -'+r*1.3+' '+r*1.3+' -'+r*1.3+' -'+r*1.3+'Z"/>';
 if(marker==="triangle")return '<path class="px-point" d="M'+x+' '+fmt(y-r*1.3)+'l'+r*1.4+' '+r*2.45+' -'+r*2.8+' 0Z"/>';
 return '<path class="px-cross" d="M'+fmt(x-r)+' '+y+'h'+r*2+'M'+x+' '+fmt(y-r)+'v'+r*2+'"/>';
}
function icon(q){return '<svg class="px-marker" width="23" height="12" viewBox="0 0 23 12" aria-hidden="true" data-series="'+q.key+'"><path class="px-l" d="M0 6H23" stroke-dasharray="'+q.dash+'"/>'+dot(q.marker,11.5,6,2.7)+'</svg>'}
function plot(model,state){
 const {series,shown,focus,usd}=model,vals=series.flatMap(q=>q.seg.flatMap(s=>s.map(x=>x.y)));
 if(!vals.length)return '<p class="rescue-empty">No comparable observations in this window.</p>';
 const any=vals.some(v=>v!==0),min=Math.min(0,...vals),max=Math.max(0,...vals);
 const span=any?max-min:(usd?1000:1),s0=span/4,power=10**Math.floor(Math.log10(s0)),q=s0/power;
 const step=power*(q<=1?1:q<=2?2:q<=2.5?2.5:q<=5?5:10),lo=any?Math.floor(min/step)*step:0,hi=any?Math.ceil(max/step)*step:span;
 const W=Math.max(250,Math.min(1170,Math.round(state.paintWidth||754)-12)),H=W<530?154:222,L=W<360?45:54,R=W-23,T=13,B=H-25;
 const a=D(shown[0].date),z=D(shown.at(-1).date);
 const x=r=>a===z?(L+R)/2:L+(D(r.date)-a)*(R-L)/(z-a);
 const y=v=>B-(v-lo)/(hi-lo)*(B-T);
 const label=(X,Y,v,anchor="start")=>'<text x="'+X+'" y="'+Y+'" text-anchor="'+anchor+'">'+e(v)+'</text>';
 const mark=v=>usd?(Math.abs(v)>=1000?(v<0?"−":"")+"A$"+n(v/1000,step<1000?1:0)+"k":m(v)):v===0?"0%":pct(v,step<.05?2:1);
 const grid=[];
 for(let g=0;g<9&&lo+g*step<=hi+step*.001;g++){
  const v=lo+g*step,p=y(v);grid.push('<line class="'+(Math.abs(v)<1e-8?"px-zero":"px-grid")+'" x1="'+L+'" x2="'+R+'" y1="'+p+'" y2="'+p+'"/>'+label(L-5,p+4,mark(v),"end"));
 }
 const cursor='<line class="px-cursor" x1="'+x(focus)+'" x2="'+x(focus)+'" y1="'+T+'" y2="'+B+'"/>';
 const dates=label(L,H-6,date(shown[0].date))+(a===z?"":label(R,H-6,date(shown.at(-1).date),"end"));
 const hit=shown.map((q,i)=>{
  const l=i===0?L:(x(shown[i-1])+x(q))/2,r=i===shown.length-1?R:(x(q)+x(shown[i+1]))/2;
  return '<rect aria-hidden="true" class="px-hit" x="'+l.toFixed(1)+'" y="'+T+'" width="'+(r-l).toFixed(1)+'" height="'+(B-T)+'" data-px-capture="'+q.date+'"><title>Inspect '+e(date(q.date))+'</title></rect>';
 }).join("");
 const lines=series.map(q=>'<g data-series="'+q.key+'"'+(state.highlight&&state.highlight!==q.key?' opacity=".62"':'')+'>'+q.seg.map(part=>
  (part.length>1?'<polyline class="px-l" stroke-dasharray="'+q.dash+'"'+(state.highlight===q.key?' style="stroke-width:3.8"':'')+' points="'+part.map(t=>x(t.r).toFixed(1)+","+y(t.y).toFixed(1)).join(" ")+'"/>':"")+part.map(t=>dot(q.marker,x(t.r),y(t.y),t.r===focus?4:3)).join("")).join("")+'</g>').join("");
 return '<svg class="px-svg" viewBox="0 0 '+W+' '+H+'" role="img" aria-label="Five account balances in '+(usd?"Australian dollars":"percentage change from a matched starting capture")+'; exact observations and dates below"><title>Broker balance comparison</title>'+grid.join("")+cursor+lines+dates+hit+'</svg>';
}
function chart(data,s){
 const model=comparison(data,s); const header='<header class="px-header"><div><p class="rescue-kicker">PORTFOLIO / COMPARISON</p><h2>Account comparison</h2></div>'+select("compare")+'</header>';
 if(!model)return '<section class="px-stage" aria-label="Broker comparison chart">'+header+'<p class="rescue-empty">'+e(data.pinNote||"No aligned five-account window. Choose a separate series above.")+'</p></section>';
 const {focus,previous,first,shown,series,usd,delta}=model,list=series.slice().sort((a,b)=>Math.abs(b.delta??0)-Math.abs(a.delta??0)),prev=shown.indexOf(focus),driver=f(delta)?list.find(x=>f(x.delta)):null;
 const insight=driver&&Math.abs(driver.delta)>0?'<b>'+e(driver.name)+' '+m(driver.delta,"A$",true)+'</b> was the largest observed move':f(delta)?"Five-account balance held steady":"No matched one-day five-account comparison";
 const maximum=Math.max(1,...list.map(x=>Math.abs(x.delta??0)));
 const ranked=series.filter(q=>f(q.change)).sort((a,b)=>b.change-a.change), good=ranked.length===5&&focus.date>first.date;
 const leader=ranked[0],laggard=ranked.at(-1);
 const lead=good&&leader.change-ranked[1].change>.005&&ranked.at(-2).change-laggard.change>.005
  ?'<p class="px-relative-read"><b>Since '+date(first.date)+':</b> '+e(leader.name)+' '+pct(leader.change,2)+' leads · '+e(laggard.name)+' '+pct(laggard.change,2)+' trails.</p>':"";
 return '<section class="px-stage" aria-label="Broker comparison chart">'+header+'<p class="px-insight">'+insight+
  (f(delta)?' <small>· '+date(previous.date)+' → '+date(focus.date)+' · total '+m(delta,"A$",true)+'</small>':"")+'</p>'+
  '<div class="px-workrow"><div class="px-canvas"><div class="px-toolbar"><div class="px-switch" aria-label="Chart units">'+sw("pct","Change %",s)+sw("aud","Value A$",s)+'</div><div class="px-period" aria-label="History period">'+rangeButtons(s)+'</div></div>'+
  '<div class="px-legend">'+series.map(q=>'<button type="button" data-px-highlight="'+q.key+'" aria-pressed="'+String(s.highlight===q.key)+'">'+icon(q)+'<span><b>'+e(q.name)+'</b><small>'+m(q.amount)+'</small></span></button>').join("")+'</div>'+
  '<p class="px-axis-title">'+(usd?"Account value · Australian dollars":"Balance change from "+date(first.date)+" · not investment return")+'</p>'+plot(model,s)+lead+'</div>'+
  '<aside class="px-drivers"><p class="rescue-kicker">ONE-DAY MOVES</p><h3>What moved the total?</h3><p>'+ (previous?date(previous.date)+" to "+date(focus.date):"No consecutive prior capture")+' · AUD</p>'+
  list.map(q=>'<div class="px-driver" data-series="'+q.key+'"><span>'+icon(q)+e(q.name)+'</span><strong class="'+tone(q.delta)+'">'+m(q.delta,"A$",true)+'</strong><i aria-hidden="true"><b style="width:'+Math.min(100,Math.abs(q.delta??0)/maximum*100).toFixed(2)+'%"></b></i></div>').join("")+'</aside></div>'+
  '<div class="px-reading"><label for="px-date">Inspect capture</label><button type="button" data-px-step="-1" aria-label="Previous capture" '+(prev===0?"disabled":"")+'>‹</button><select id="px-date">'+shown.map(r=>'<option value="'+r.date+'"'+(r===focus?' selected':'')+'>'+date(r.date)+'</option>').join("")+'</select><button type="button" data-px-step="1" aria-label="Next capture" '+(prev===shown.length-1?"disabled":"")+'>›</button><small>'+shown.length+' saved '+(shown.length===1?"capture":"captures")+'</small></div>'+
  '<details class="px-evidence"><summary>Account values, dates &amp; sources</summary><p>Five-account totals include Angel One shares only. Webull may be estimated. The lines break across missing dates or changes of basis. Balance changes may include FX and cash flows.</p>'+
  '<div class="scroll" tabindex="0" role="region" aria-label="Captured account values"><table><thead><tr><th>Account / basis</th><th>Value A$</th><th>Since '+date(first.date)+'</th><th>Daily move</th></tr></thead><tbody>'+series.map(q=>'<tr><th scope="row">'+e(q.name)+'<small>'+e(q.basis)+'</small></th><td>'+m(q.amount)+'</td><td>'+pct(q.change)+'</td><td>'+m(q.delta,"A$",true)+'</td></tr>').join("")+'</tbody></table></div></details></section>';
}
function statusSign(x){
 const labels={NEEDS_ENROLMENT:"Not enrolled",LEGACY_LIVE_MANAGED:"Separate worker",EXISTING_ORDER_REVIEW:"Order review",MULTIPLE_ORDERS_REVIEW:"Multiple orders",ATR_DATA_BLOCKED:"ATR data blocked",MARKET_DATA_BLOCKED:"Market data blocked",POSITION_QUANTITY_REVIEW:"Review quantity",RECENT_CANCEL_REVIEW:"Cancellation review"};
 return labels[x]||"Coverage unverified";
}
const isUs=(x,s)=>[x.code,x.symbol].some(v=>typeof v==="string"&&(v.toUpperCase()==="US."+s||v.toUpperCase()===s))&&(!x.currency||x.currency==="USD");
function moomoo(d){
 const gen=d.generic_accountwide||{},roster=gen.scope==="MOOMOO_AU_ONLY"&&Array.isArray(gen.positions)?gen.positions:[];
 const record=Array.isArray(d.rows)?d.rows:[];
 const watch=d.broker_orders||{},stamp=receipt(gen.checked_at);
 const topics=["NVDA","LRCX","SMCI"],money=v=>m(v,"US$",false,2);
 const workers={NVDA:d.nvda_live_executor||{},LRCX:d.lrcx_live_executor||{},SMCI:d.smci_live_executor||{}};
 const keyRows=topics.map(k=>{
  const worker=workers[k],matches=roster.filter(x=>isUs(x,k)),match=matches.length===1?matches[0]:null,ref=record.filter(x=>x.symbol===k&&x.status==="verified");
  const provider=match?.status==="RECENT_CANCEL_REVIEW"?(gen.fresh?"Cancellation reported":"Cancellation in older receipt"):
    match?.status==="MULTIPLE_ORDERS_REVIEW"?"Order ambiguity reported":"Working order not verified";
  const w=worker.checked_at?(worker.worker_fresh?"Saved worker heartbeat":"Older worker heartbeat"):(worker.phase&&worker.phase!=="UNAVAILABLE"?"Saved worker state; time unverified":"No saved worker receipt");
  const r=ref.length===1?ref[0]:null;
  return '<div class="rescue-status-row"><div><strong>'+k+'</strong><span class="rescue-chip attn">'+provider+'</span>'+
    (match?.status==="RECENT_CANCEL_REVIEW"?'<small>Replacement not verified · '+e(stamp)+'</small>':"")+'</div>'+
   '<div><b>'+e(w)+'</b><small>'+ (worker.checked_at?e(receipt(worker.checked_at)):"No broker check inferred")+'</small></div>'+
   '<div><details><summary>'+ (r?money(r.trail_usd)+" ATR distance":"ATR reference unavailable")+'</summary>'+
    (r?'<p>'+e(pct(r.trail_pct,2).replace(/^\+/,""))+' of close · close '+money(r.close_usd)+' · US '+e(d.session||"session not recorded")+'. Draft only.</p>':'<p>There is no verified saved value for this symbol.</p>')+'</details></div></div>';
 }).join("");
 const groups=Object.entries(roster.reduce((a,r)=>{const k=statusSign(r.status);(a[k]||=[]).push(r);return a;},{}));
 const rosterRows=roster.map(x=>'<tr><th scope="row">'+e(x.symbol||x.code)+'</th><td>'+e(x.account)+'</td><td>'+ (f(x.shares)?x.shares.toLocaleString("en-AU",{maximumFractionDigits:4}):"—")+'</td><td>'+money(x.reference_stop_usd)+'</td><td>'+e(statusSign(x.status))+'</td><td>'+e(f(D(x.session))?date(x.session):"No session")+'</td></tr>').join("");
 const shadow=d.fixed_stop_shadow||{}, table=(s,aria,html)=>'<details class="rescue-details" id="'+aria+'"><summary>'+s+'</summary>'+html+'</details>';
 return '<section class="rescue-section" aria-label="Moomoo AU protection evidence"><header class="rescue-head"><p class="rescue-kicker">MOOMOO AU / SAVED EVIDENCE</p><h2>Protection not verified here</h2><p>The preview did not query the broker. An ATR value or a worker heartbeat is not proof of a working order.</p></header>'+
  '<div class="rescue-status-head" aria-hidden="true"><span>Ticker / broker evidence</span><span>Saved worker receipt</span><span>Daily ATR reference</span></div>'+keyRows+
  '<div class="rescue-roster"><div><h3>AU holdings roster '+(roster.length?"· "+roster.length:"· not available")+'</h3><small>'+e(stamp)+(gen.fresh?' · Recent saved coverage':' · Older or unverified coverage')+'</small></div>'+
  (groups.length?'<ul class="rescue-buckets">'+groups.map(([k,v])=>'<li><b>'+v.length+'</b> '+e(k)+'</li>').join("")+'</ul>':"")+'</div>'+
  table("See AU holdings and saved coverage","rescue-au",roster.length?'<div class="scroll" role="region" aria-label="AU holdings evidence table" tabindex="0"><table><thead><tr><th>Holding</th><th>Scope</th><th>Shares</th><th>ATR candidate</th><th>Coverage</th><th>US session</th></tr></thead><tbody>'+rosterRows+'</tbody></table></div>':'<p>No verified Moomoo AU roster on disk. This does not mean zero holdings.</p>')+
  table("See last broker receipt","rescue-broker",'<p>'+(watch.checked_at?"Earlier watch receipt: "+e(receipt(watch.checked_at))+". ":"No dedicated broker-order receipt can be verified from this preview. ")+'The AU roster and worker files cannot establish that an order is currently working.</p>')+
  table("See worker and shadow history","rescue-worker",'<div class="scroll" role="region" aria-label="Fixed stop worker receipts" tabindex="0"><table><thead><tr><th>Stock</th><th>Saved phase</th><th>Worker-recorded stop</th><th>Last heartbeat</th></tr></thead><tbody>'+topics.map(k=>{const w=workers[k];return '<tr><th scope="row">'+k+'</th><td>'+e(w.phase||"Unavailable")+'</td><td>'+money(w.stop_usd)+'</td><td>'+e(receipt(w.checked_at))+'</td></tr>'}).join("")+'</tbody></table></div><p>Shadow receipts '+(Array.isArray(shadow.history)?shadow.history.length:"—")+'; references only, not orders.</p>')+
  table("ATR sources and dates","rescue-method",'<p>Stored source: '+e(d.source||"Not recorded")+'. '+e(d.method||"")+' The preview never fetches new candles.</p><p>Completed US session '+e(d.session||"unverified")+" · "+e(receipt(d.checked_at))+'</p>')+'</section>';
}
function ibkr(data,fallback){
 const known=f(data?.working_orders_at_capture)&&data?.captured_at;
 const rows=Array.isArray(data?.rows)?data.rows:[];
 return '<section class="rescue-section rescue-protection" aria-label="IBKR saved protection evidence"><header class="rescue-head"><p class="rescue-kicker">IBKR / SAVED EVIDENCE</p><h2>Current broker status not verified</h2><p>No Gateway probe or live/paper connection was made.</p></header><dl class="rescue-proof"><div><dt>Live orders now</dt><dd>Not verified</dd></div><div><dt>Working at saved capture</dt><dd>'+ (known?n(data.working_orders_at_capture):"Not recorded")+'</dd><small>'+e(receipt(data?.captured_at))+'</small></div><div><dt>Saved draft rows</dt><dd>'+(rows.length||"—")+'</dd><small>Drafts are not orders</small></div></dl>'+
  '<details class="rescue-details"><summary>Read saved drafts and limitations</summary>'+fallback+'</details></section>';
}
function menu(){
 return '<section class="rescue-section rescue-menu" aria-label="Open saved engine evidence"><header class="rescue-head"><p class="rescue-kicker">ENGINE / OPEN SAVED EVIDENCE</p><h2>Pick up where you left off</h2><p>Read latest local evidence or a dated output. Starting a new report is unavailable here.</p></header><div class="rescue-menu-links"><a href="#analysis/1"><b>#1 · Global portfolio</b><small>Five accounts, historical chart and P&amp;L</small></a><a href="#analysis/2"><b>#2 · India portfolio</b><small>Angel One shares and dated FX</small></a><a href="#signals"><b>#14 · WIN19 scoring</b><small>Actual saved scoring and thresholds</small></a><a href="#sell"><b>#15 · Sell review</b><small>Guarded evidence and gaps</small></a><a href="#runs"><b>My reports</b><small>Immutable dated results</small></a><a href="#reports"><b>Source archive</b><small>Older source files, not current marks</small></a></div></section>';
}
return {comparison,chart,select,moomoo,ibkr,menu};
})();
