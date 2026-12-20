/* Read-only AU holdings and ATR. A roster, a broker order, a portfolio mark,
 * a candle proof and a worker heartbeat are not interchangeable sources. */
"use strict";
const StockAU=(()=>{
 const H=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const f=Number.isFinite, pos=x=>f(x)&&x>0, count=x=>Number.isSafeInteger(x)&&x>=0;
 const validDay=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&f(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
 const validInstant=s=>typeof s==="string"&&validDay(s.slice(0,10))&&/T(?:[01]\d|2[0-3]):[0-5]\d:[0-5]\d(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(s)&&f(Date.parse(s));
 const observed=(s,now=Date.now())=>validInstant(s)&&Date.parse(s)<=now;
 const D=(s,weekday=false,year=false)=>validDay(s)?new Date(s+"T12:00:00Z").toLocaleDateString("en-AU",{timeZone:"UTC",day:"numeric",month:"short",...(weekday?{weekday:"short"}:{}),...(year?{year:"numeric"}:{})}):"Date not verified";
 const dt=(s,tz="Australia/Sydney",date=true)=>validInstant(s)?new Intl.DateTimeFormat("en-AU",{timeZone:tz,...(date?{weekday:"short",day:"numeric",month:"short"}:{}),hour:"2-digit",minute:"2-digit",hourCycle:"h23"}).format(new Date(s)).replace(",",""):"Time not verified";
 const localDay=(s,zone="Australia/Sydney")=>validInstant(s)?new Intl.DateTimeFormat("sv-SE",{timeZone:zone,year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(s)):"";
 const days=(s,now=Date.now())=>observed(s,now)?dt(s)+" Sydney":"Time not verified";
 const money=(v,u="A$",signed=false,d=0)=>f(v)?(v<0?"−":signed&&v>0?"+":"")+u+
  (Math.abs(v)>0&&Math.abs(v)<.5&&!d?"&lt;1":Math.abs(v).toLocaleString("en-AU",{minimumFractionDigits:d,maximumFractionDigits:d})):"—";
 const pct=(v,d=2,signed=false)=>f(v)?money(v,"",signed,d)+"%":"—";
 const qty=v=>f(v)?v.toLocaleString("en-AU",{maximumFractionDigits:4}):"—";
 const native={USD:"US$",AUD:"A$",HKD:"HK$",JPY:"¥",INR:"₹",SGD:"S$"};
 const marker=v=>!f(v)?"":v>0?"rescue-pos":v<0?"rescue-neg":"";
 const rows=x=>Array.isArray(x)?x.filter(a=>a&&typeof a==="object"):[];
 const PILOTS=["SMCI","NVDA","LRCX"];
 const prefix=(r)=>String(r?.code||r?.symbol||"").trim().toUpperCase();
 const market=(r)=>/^[A-Z]{2}$/.test(r?.market||"")?r.market:(/^[A-Z]{2}\./.test(prefix(r))?prefix(r).slice(0,2):"");
 const symbol=(r)=>{const raw=prefix(r),m=market(r);return m&&raw.startsWith(m+".")?raw.slice(3):raw;};
 const labels={
  NEEDS_ENROLMENT:["not-enrolled","Not enrolled","A saved reference does not establish a working broker order."],
  LEGACY_LIVE_MANAGED:["separate-worker","Separate worker","Worker evidence is separate from a broker order."],
  MARKET_DATA_BLOCKED:["blocked","Market data blocked","No verified daily input for this market in the saved scope."],
  ATR_DATA_BLOCKED:["blocked","ATR inputs missing","The completed-session inputs could not be verified."],
  EXISTING_ORDER_REVIEW:["review","Order record to review","A saved order record is not confirmation it is working."],
  MULTIPLE_ORDERS_REVIEW:["review","Multiple records","The saved roster does not resolve which order applies."],
  POSITION_QUANTITY_REVIEW:["review","Quantity to review","The saved quantities do not establish complete coverage."],
  RECENT_CANCEL_REVIEW:["review","Cancellation recorded","Look at the dated AU receipt. A replacement is not verified."]
 };
 const category=r=>labels[r?.status]||["review","Coverage unverified","No supported saved outcome for this row."];
 function roster(d,now=Date.now()){
  const g=d?.generic_accountwide||{}, state=g.status;
  if(g.scope!=="MOOMOO_AU_ONLY"||!["verified","partial","stale"].includes(state)||!observed(g.checked_at,now)||!Array.isArray(g.positions))
   return {available:false,current:false,listed:[],at:null,size:null,groups:[]};
  const listed=rows(g.positions).filter(r=>symbol(r)&&/^[A-Z0-9.^/_-]{1,25}$/.test(symbol(r))&&market(r));
  const countMatches=count(g.holdings)&&g.holdings===listed.length&&listed.length===g.positions.length;
  if(!listed.length&&!(state==="verified"&&countMatches||state==="stale"&&countMatches))return {available:false,current:false,listed:[],at:null,size:null,groups:[]};
  const group=new Map();
  for(const r of listed){const k=category(r)[0];group.set(k,(group.get(k)||0)+1);}
  return {available:true,current:g.fresh===true&&state==="verified",partial:state==="partial",listed,at:g.checked_at,
          size:countMatches?g.holdings:null,groups:[...group.entries()]};
 }
 function atrModel(d,now=Date.now()){
  const c=d?.calendar_proof||{};
  const calendarTime=observed(c.evaluated_at,now)&&now-Date.parse(c.evaluated_at)<=5*60*1000;
  const plan=calendarTime&&validDay(c.expected_session)&&observed(c.expected_close_at,Date.parse(c.evaluated_at))&&
    localDay(c.expected_close_at,"America/New_York")===c.expected_session?c:null;
  const s=d?.session, close=d?.session_close_at, calc=d?.checked_at;
  const basis=d?.currency==="USD"&&d?.market==="NASDAQ"&&d?.broker==="Moomoo AU"&&
    d?.source==="Moomoo AU OpenD · US regular-session daily candles · QFQ (forward-adjusted)";
  const valid=basis&&validDay(s)&&observed(close,now)&&observed(calc,now)&&
    localDay(close,"America/New_York")===s&&Date.parse(calc)>=Date.parse(close)&&(!plan||s<=plan.expected_session);
  const vector={};
  if(valid)for(const k of PILOTS){
   const p=rows(d.rows).filter(x=>x.symbol===k);
   if(p.length===1&&p[0].status==="verified"&&pos(p[0].close_usd)&&pos(p[0].atr14_usd)&&pos(p[0].trail_usd)&&pos(p[0].trail_pct)
      &&Math.abs(p[0].trail_usd/p[0].close_usd*100-p[0].trail_pct)<=0.03)vector[k]=p[0];
  }
  const n=Object.keys(vector).length;
  const same=!!(valid&&plan&&s===plan.expected_session&&Date.parse(close)===Date.parse(plan.expected_close_at));
  const match=!!(same&&plan.inputs_ready===true&&plan.stored_state==="matched"&&n===3);
  const behind=!!(valid&&plan&&s<plan.expected_session);
  const waiting=!!(plan&&plan.inputs_ready===false);
  const when=d?.schedule?.next_check_at;
  return {plan,basis,valid,match,behind,waiting,n,vector,session:valid?s:null,close:valid?close:null,calc:valid?calc:null,
   next:validInstant(when)&&Date.parse(when)>now?when:null};
 }
 function worker(d,k,now){
  const x=d?.[k.toLowerCase()+"_live_executor"]||{}, at=observed(x.checked_at,now)?x.checked_at:null;
  const hasState=typeof x.phase==="string"&&/^[A-Z_]{1,40}$/.test(x.phase)&&x.phase!=="UNAVAILABLE";
  return {at,hasState,phase:hasState?x.phase:"",fresh:at!==null&&x.worker_fresh===true&&(now-Date.parse(at))/1000<1250,
          stop:hasState&&x.phase==="FIXED"&&at&&pos(x.stop_usd)?x.stop_usd:null,
          session:validDay(x.last_session)&&x.last_session<=localDay(new Date(now).toISOString(),"America/New_York")?x.last_session:null};
 }
 const time=(t,label)=>'<time datetime="'+H(t)+'">'+H(label)+'</time>';
 const scopeLink='<a class="au-action" href="#holdings/moomoo_au">Moomoo AU holdings <span aria-hidden="true">›</span></a>';
 let activeRoster=null,activeScope=null;
 const gName={"not-enrolled":"Not enrolled","separate-worker":"Separate workers","blocked":"Data blocked",review:"Needs review"};
 const groupOrder={"blocked":0,"review":1,"separate-worker":2,"not-enrolled":3};
 const checkedText=(t,now)=>observed(t,now)?time(t,days(t,now)):"No verified time";
 const rosterFilter={group:"",query:"",sort:"priority"}, holdingFilter={query:"",sort:"move"};
 function rosterRows(r, m, now){
  if(!r.available)return '<p class="au-empty">A verified Australian account roster is unavailable. That does not mean there are zero holdings.</p>';
  if(!r.listed.length)return '<p class="au-empty">'+(r.current?"Zero holdings in this verified AU roster.":"Zero holdings were recorded in this older AU roster.")+'</p>';
  const term=rosterFilter.query.trim().toUpperCase();
  const items=r.listed.filter(x=>(!rosterFilter.group||category(x)[0]===rosterFilter.group)&&(!term||[symbol(x),market(x),prefix(x),category(x)[1]].join(" ").toUpperCase().includes(term)));
  const order=rosterFilter.sort;
  items.sort((a,b)=>order==="ticker"?symbol(a).localeCompare(symbol(b)):(groupOrder[category(a)[0]]??9)-(groupOrder[category(b)[0]]??9)||symbol(a).localeCompare(symbol(b)));
  if(!items.length)return '<p class="au-empty">No holdings match this filter. The saved roster is unchanged.</p>';
  return '<p class="au-results" role="status">'+items.length+' shown of '+r.listed.length+' saved rows</p><div role="list" aria-label="AU coverage results">'+
   items.map((x,i)=>{
    const k=category(x), mk=market(x), tick=symbol(x);
    const safeRef=mk==="US"&&pos(x.reference_stop_usd)&&validDay(x.session)&&
       (m.plan?x.session<=m.plan.expected_session:m.valid&&x.session<=m.session);
    const state=k[0]==="review"&&x.status==="RECENT_CANCEL_REVIEW"&&!r.current?"Cancellation in older AU receipt":k[1];
    return '<div role="listitem"><details class="au-cover-row" data-au-roster-ticker="'+H(prefix(x))+'"><summary><span class="au-ticker"><b>'+H(tick)+'</b><small>'+H(mk)+'</small></span><span><b>'+qty(x.shares)+'</b><small>Shares</small></span><span><b>'+(safeRef?money(x.reference_stop_usd,"US$",false,2):"—")+'</b><small>ATR candidate</small></span><span class="au-row-state">'+H(state)+'</span></summary>'+
    '<div class="au-row-more"><p>'+H(k[2])+'</p><p>'+(safeRef?"Candidate based on "+H(D(x.session,true))+" US close. This is a calculation reference, not a broker order.":"No verified candidate for this holding in the shown scope.")+
    '</p>'+(count(x.order_count)?'<p>'+x.order_count+' '+(x.order_count===1?"order record":"order records")+' in this saved roster. Working status was not established.</p>':"")+'</div></details></div>';
   }).join("")+'</div>';
 }
 function groupButtons(r){
  if(!r.available||!r.listed.length)return "";
  const all=[["",r.size===null?r.listed.length:r.size],...r.groups.slice().sort((a,b)=>(groupOrder[a[0]]??9)-(groupOrder[b[0]]??9))];
  all.sort((a,b)=>a[0]===""?-1:b[0]===""?1:(["not-enrolled","separate-worker","blocked","review"].indexOf(a[0])-["not-enrolled","separate-worker","blocked","review"].indexOf(b[0])));
  return '<div class="au-chip-rail" role="group" aria-label="AU coverage filter">'+all.map(([g,n])=>
   '<button type="button" data-au-bucket="'+g+'" aria-pressed="'+String(rosterFilter.group===g)+'"><b>'+n+'</b> '+H(g?gName[g]||"Review":"All")+'</button>').join("")+'</div>';
 }
 function atr(d,now=Date.now()){
  const m=atrModel(d,now), r=roster(d,now);
  if(rosterFilter.group&&!r.groups.some(([k])=>k===rosterFilter.group))rosterFilter.group="";
  activeRoster={r,m,now};
  const workers=Object.fromEntries(PILOTS.map(k=>[k,worker(d,k,now)]));
  const dClock=m.valid?'<span><strong>Saved ATR</strong> '+H(D(m.session,true))+' US close · '+time(m.close,dt(m.close,"America/New_York",false)+" New York")+' / '+time(m.close,dt(m.close)+" Sydney")+'</span><span>Calculated '+checkedText(m.calc,now)+'</span>':"<span>Verified ATR session unavailable.</span>";
  const schedule=m.next?'<span>Next scheduled calculation check '+time(m.next,dt(m.next)+" Sydney")+'</span>':"<span>Next scheduled calculation check not verified.</span>";
  const recency=m.match?"Latest completed US session is saved.":m.waiting?"The newer US close is still in its publication buffer.":m.behind?"Earlier ATR; latest completed US close not in saved calculation.":m.valid&&!m.plan?"Saved calculation shown; latest US session not verified.":"Current ATR calculation not verified.";
  const history=rows(d.fixed_stop_shadow?.history);
  const evidence='<details class="au-evidence" id="au-source-evidence"><summary>Broker receipt and calculation evidence</summary>'+
   '<div class="au-evidence-body"><div data-pd-source>'+StockProtection.source(d.broker_orders,now)+'</div><dl class="au-source-dl"><div><dt>Completed US session</dt><dd>'+(m.plan?H(D(m.plan.expected_session,true))+" · local NASDAQ calendar":"Not verified")+'</dd></div>'+
   '<div><dt>Calculation inputs</dt><dd>'+(m.basis?"Saved US regular-session, forward-adjusted prices (QFQ) · Wilder ATR(14) × 1.5. A distance is not a stop price.":"Unsupported basis. This receipt does not establish an AU USD regular-session QFQ calculation.")+'</dd></div>'+
   '<div><dt>Worker evidence</dt><dd>Separate saved fixed-stop values and heartbeat times. These are not broker verification.</dd></div></dl>'+
   (m.valid?'<p>Verified source window: '+H(D(d.first_session,true,true))+' to '+H(D(m.session,true,true))+' · '+H(count(d.warmup_sessions)?d.warmup_sessions:"—")+' completed sessions. No comparison with unadjusted portfolio marks.</p>':"")+
   (history.length?'<details><summary>Recorded shadow history · '+history.length+'</summary><div class="au-local-scroll" tabindex="0" role="region" aria-label="Saved shadow history"><table><thead><tr><th>US session</th><th>Model candidate</th><th>Retained model level</th><th>Stored decision</th></tr></thead><tbody>'+
    history.slice().reverse().map(x=>'<tr><td>'+H(D(x.session))+'</td><td>'+money(x.candidate_usd,"US$",false,2)+'</td><td>'+money(x.stop_usd,"US$",false,2)+'</td><td>'+H(String(x.decision||"Not recorded").replaceAll("_"," "))+'</td></tr>').join("")+
    '</tbody></table></div></details>':"")+'</div></details>';
  const rTitle=r.available?(r.current?"AU coverage":"Saved AU coverage")+(r.size===null?"":" · "+r.size):"AU coverage unavailable";
  return '<div class="au-workstation" data-au-station="atr">'+StockProtection.render(d,m,r,workers,now)+
   '<div class="pd-atr-clock" aria-label="Independent ATR session and calculation clocks">'+dClock+schedule+'<span>'+H(recency)+'</span></div>'+evidence+
   '<section class="au-panel au-roster" aria-label="Moomoo Australia holdings roster"><header class="au-section-head"><div><p class="rescue-kicker">ACCOUNT-WIDE / AU ONLY</p><h2>'+H(rTitle)+'</h2></div>'+
    (r.available?'<p>Roster checked '+checkedText(r.at,now)+(r.current?" · saved coverage":r.partial?" · partial evidence":" · older capture")+'</p>':"")+'</header>'+
    groupButtons(r)+(r.listed.length?'<div class="au-controls"><label for="au-roster-query">Ticker or market <input id="au-roster-query" type="search" placeholder="e.g. NVDA or US" value="'+H(rosterFilter.query)+'"></label><label for="au-roster-sort">Order <select id="au-roster-sort"><option value="priority"'+(rosterFilter.sort==="priority"?" selected":"")+'>Issues first</option><option value="ticker"'+(rosterFilter.sort==="ticker"?" selected":"")+'>Ticker A–Z</option></select></label></div>':"")+
    '<div data-au-roster-results>'+rosterRows(r,m,now)+'</div></section></div>';
 }
 function lotMark(x,now){
  const metadata=observed(x.as_of,now)&&/^[A-Z]{3}$/.test(x.currency||"")&&
   (x.currency==="AUD"||pos(x.fx_per_aud)&&validDay(x.fx_date)&&x.fx_date<=localDay(x.as_of));
  return x.mark_status==="verified"&&x.mark_basis==="saved_broker_mark"&&metadata&&f(x.market_value_aud);
 }
 function comparable(x,now){
  return lotMark(x,now)&&x.match_status==="comparable"&&f(x.mark_change_aud)&&validDay(x.prior_date)&&x.prior_date<localDay(x.as_of);
 }
 function holdingModel(p,now=Date.now()){
  const lots=rows(p?.positions).filter(x=>x.broker_key==="moomoo_au");
  const b=rows(p?.brokers).find(x=>x.key==="moomoo_au");
  const seen=lots.filter(x=>lotMark(x,now)), overlap=seen.filter(x=>comparable(x,now)),longs=seen.filter(x=>x.market_value_aud>0&&pos(x.shares));
  const gain=overlap.filter(x=>x.mark_change_aud>0).sort((a,b)=>b.mark_change_aud-a.mark_change_aud)[0];
  const loss=overlap.filter(x=>x.mark_change_aud<0).sort((a,b)=>a.mark_change_aud-b.mark_change_aud)[0];
  const clocks=[...new Set(seen.map(x=>x.as_of))],starts=[...new Set(overlap.map(x=>x.prior_date))],ends=[...new Set(overlap.map(x=>localDay(x.as_of)))];
  const same=overlap.length>0&&starts.length===1&&ends.length===1;
  const expected=count(b?.holding_count)?b.holding_count:null;
  const brokerAt=observed(b?.as_of,now)?b.as_of:null;
  const today=localDay(new Date(now).toISOString());
  const older=b?.status==="stale"||clocks.some(x=>localDay(x)<today)||(!clocks.length&&brokerAt!==null&&localDay(brokerAt)<today);
  const declared=["current","stale"].includes(b?.status)&&brokerAt!==null;
  const scopeVerified=declared&&expected!==null;
  const complete=scopeVerified&&expected===lots.length&&seen.length===lots.length&&clocks.length<=1&&(!lots.length||Date.parse(clocks[0])===Date.parse(brokerAt));
  const empty=complete&&expected===0;
  const total=longs.length?longs.reduce((a,x)=>a+x.market_value_aud,0):complete?0:null;
  const matched=seen.filter(x=>x.open_position_pnl?.status==="verified"&&f(x.open_position_pnl.gain_aud));
  const unsupported=lots.filter(x=>x.mark_basis!=="saved_broker_mark").length;
  return {lots,seen,overlap,longs,total,matched,b,gain,loss,empty,same,clocks,expected,scopeVerified,complete,older,unsupported,brokerAt,
   change:same?overlap.reduce((a,x)=>a+x.mark_change_aud,0):null,
   prior:same?starts[0]:null,end:same?ends[0]:null,
   captured:clocks.length===1?clocks[0]:null};
 }
 const sk=x=>[String(x.market||""),String(x.source_symbol||x.symbol||""),String(x.currency||""),String(x.exchange||"")].join("|");
 const lp=(x,now)=>lotMark(x,now)&&f(x.current_price)&&x.current_price>=0?x.current_price:null;
 function holdingsRows(m,now){
  if(!m.lots.length)return '<p class="au-empty">'+(m.empty?(m.older?"Zero holdings in this older verified AU portfolio capture.":"Zero holdings in the verified AU portfolio capture."):"No verified AU position listing is available. The account is not assumed empty.")+'</p>';
  const q=holdingFilter.query.trim().toUpperCase();
  const out=m.lots.filter(x=>!q||[x.symbol,x.source_symbol,x.currency,x.market,x.exchange].join(" ").toUpperCase().includes(q));
  const metric=x=>holdingFilter.sort==="value"?lotMark(x,now)?x.market_value_aud:null:comparable(x,now)?x.mark_change_aud:null;
  const up=holdingFilter.sort==="down"?-1:1;
  out.sort((a,b)=>{
   if(holdingFilter.sort==="ticker")return sk(a).localeCompare(sk(b));
   const z=metric(a),v=metric(b);return f(z)&&f(v)?up*(v-z)||sk(a).localeCompare(sk(b)):f(z)?-1:f(v)?1:sk(a).localeCompare(sk(b));
  });
  if(!out.length)return '<p class="au-empty">No AU lot matches this search. Nothing was removed from the saved snapshot.</p>';
  return '<p class="au-results" role="status">'+out.length+' shown of '+m.lots.length+' received AU lots'+(m.expected!==null&&m.expected!==m.lots.length?' · '+m.expected+' expected in the saved account count':'')+'</p>'+
   '<div class="au-watch-head" aria-hidden="true"><span>Ticker</span><span>Saved mark</span><span>Price Δ</span><span>Position A$</span><span>Matched move A$</span></div>'+
   '<div role="list" aria-label="Moomoo Australia position watchlist">'+out.map(x=>{
    const has=lotMark(x,now), comp=comparable(x,now), price=lp(x,now),pctMove=comp&&f(x.price_change_pct)?x.price_change_pct:null;
    const move=comp?x.mark_change_aud:null, value=has?x.market_value_aud:null;
    const cc=native[x.currency]||(/^[A-Z]{3}$/.test(x.currency||"")?x.currency+" ":"");
    const open=has&&x.open_position_pnl?.status==="verified"&&f(x.open_position_pnl.gain_aud)?x.open_position_pnl.gain_aud:null;
    return '<div role="listitem"><details class="au-watch-row" data-au-lot="'+H(x.source_symbol||x.symbol)+'"><summary>'+
      '<span class="au-ticker"><b>'+H(x.symbol||"Ticker unverified")+'</b><small>'+H(x.market||"")+' · '+H(x.currency||"")+'</small></span>'+
      '<span class="au-watch-quote"><b>'+money(price,cc,false,price>0&&price<1?4:2)+'</b><small>'+(x.mark_basis!=="saved_broker_mark"?"Unsupported basis":has?"Saved mark":"Mark unverified")+'</small></span>'+
      '<span class="au-watch-pct '+marker(pctMove)+'"><b>'+pct(pctMove,2,true)+'</b><small>'+ (comp?"vs "+H(D(x.prior_date)):"Not comparable")+'</small></span>'+
      '<span class="au-watch-val"><b>'+money(value)+'</b><small>Position value</small></span>'+
      '<span class="au-watch-move '+marker(move)+'"><b>'+money(move,"A$",true)+'</b><small>Marked move</small></span></summary>'+
      '<div class="au-row-more"><dl class="au-lot-evidence"><div><dt>Market mark capture</dt><dd>'+checkedText(x.as_of,now)+'</dd></div><div><dt>Native mark and shares</dt><dd>'+money(price,cc,false,price>0&&price<1?4:2)+' · '+qty(x.shares)+' shares</dd></div>'+
      '<div><dt>FX for this mark</dt><dd>'+(x.currency==="AUD"?"AUD, no conversion":has?H(qty(x.fx_per_aud)+" "+x.currency+" per A$1 · "+D(x.fx_date,true)):"Not verified")+'</dd></div>'+
      '<div><dt>Open P&amp;L / matched cost</dt><dd>'+money(open,"A$",true)+'</dd></div><div><dt>Matched move window</dt><dd>'+(comp?H(D(x.prior_date)+" → "+D(localDay(x.as_of))):"No comparable window")+'</dd></div></dl>'+
      '<p>'+(x.mark_basis!=="saved_broker_mark"?"Unsupported mark basis; price, value and move are withheld. ":"")+'Market-mark evidence and matched cost do not establish cash, net assets, or a broker order.</p>'+
      '<button type="button" class="au-action" data-au-position="'+H(x.symbol||"")+'">Open position evidence <span aria-hidden="true">›</span></button></div></details></div>';
   }).join("")+'</div>';
 }
 function scope(b){
  const isAU=b==="moomoo_au";
  return '<nav class="au-scope-switch" aria-label="Holdings scope"><a href="#holdings" '+(!b?'aria-current="page"':"")+'>All brokers</a><a href="#holdings/moomoo_au" '+(isAU?'aria-current="page"':"")+'>Moomoo AU</a>'+
   (b&&!isAU?'<span class="au-scope-other">Selected broker scope</span>':"")+'</nav>';
 }
 function holdings(p,now=Date.now()){
  const m=holdingModel(p,now);activeScope={m,now};
  const coverage=m.expected===null?m.seen.length+" verified of "+m.lots.length+" received; expected count unverified":m.seen.length+" of "+m.expected+" holding marks verified";
  const cmpNote=m.same?
   H(D(m.prior)+" → "+D(m.end)+" · "+m.overlap.length+(m.complete?" matched":" matched in partial scope")):m.overlap.length?"Mixed capture windows; see individual rows.":"No comparable prior capture.";
  const drivers=m.same&& (m.gain||m.loss)?'<div class="au-drivers">'+((m.older||!m.complete)?'<small>'+(m.older?'Older capture':'Partial scope')+' only</small>':"")+'<span>Largest matched gain <b class="rescue-pos">'+(m.gain?H(m.gain.symbol)+' '+money(m.gain.mark_change_aud,"A$",true):"None recorded")+'</b></span><span>Largest matched decline <b class="rescue-neg">'+(m.loss?H(m.loss.symbol)+' '+money(m.loss.mark_change_aud,"A$",true):"None recorded")+'</b></span></div>':"";
  return '<section class="au-workstation au-panel au-watch" data-au-station="holdings" aria-label="Moomoo AU holdings and saved marks"><header class="au-section-head"><div><p class="rescue-kicker">MOOMOO AU / SAVED PORTFOLIO</p><h2>Moomoo AU holdings</h2></div>'+
   (m.captured?'<p>'+(m.older?"Older saved marks · ":"Marks captured ")+checkedText(m.captured,now)+'</p>':m.older&&m.brokerAt?'<p>Older saved account capture · '+checkedText(m.brokerAt,now)+'</p>':'<p>Mark times are shown by holding.</p>')+'</header>'+
   (!m.complete&&m.lots.length?'<p class="au-coverage-note"><b>'+(m.scopeVerified?'Partial saved marks':'AU account coverage unverified')+'</b> · '+H(coverage)+(m.unsupported?' · '+m.unsupported+' unsupported mark '+(m.unsupported===1?'basis':'bases'):'')+'.</p>':"")+
   '<dl class="au-glance-numbers"><div><dt>'+(m.complete?'Marked long holdings':'Marked long subtotal')+'</dt><dd>'+money(m.total)+'</dd><small>'+(m.longs.length?(m.complete?m.longs.length+" verified long marks":coverage)+" · not account NAV":m.empty?"Verified empty AU holding list":m.complete?"No verified positive long marks":"No verified long mark subtotal")+'</small></div>'+
    '<div><dt>Comparable marked move</dt><dd class="'+marker(m.change)+'">'+money(m.change,"A$",true)+'</dd><small>'+cmpNote+'</small></div>'+
    '<div><dt>Open P&amp;L coverage</dt><dd>'+(m.seen.length?m.matched.length+" / "+m.seen.length:"—")+'</dd><small>Matched cost · separate measure</small></div></dl>'+
   drivers+
   '<div class="au-controls au-hold-controls"><label for="au-watch-query">Search AU holdings <input id="au-watch-query" type="search" placeholder="Ticker or FX" value="'+H(holdingFilter.query)+'"></label><label for="au-watch-sort">Sort by <select id="au-watch-sort">'+
   [["move","Top gains"],["down","Top declines"],["value","Position A$"],["ticker","Ticker A–Z"]].map(([k,v])=>'<option value="'+k+'"'+(holdingFilter.sort===k?" selected":"")+'>'+v+'</option>').join("")+
   '</select></label></div><div data-au-watch-results>'+holdingsRows(m,now)+'</div><div class="au-road"><a class="au-action" href="#moomoo-trail">Open AU ATR coverage <span aria-hidden="true">›</span></a></div></section>';
 }
 function bind(root,goPosition){
  if(!root||root.dataset.auWired)return;root.dataset.auWired="1";
  function paintRoster(){
   const pane=root.querySelector("[data-au-roster-results]"),data=activeRoster;
   if(pane&&data)pane.innerHTML=rosterRows(data.r,data.m,data.now);
  }
  function paintHoldings(){
   const pane=root.querySelector("[data-au-watch-results]"),data=activeScope;
   if(pane&&data)pane.innerHTML=holdingsRows(data.m,data.now);
  }
  root.addEventListener("click",e=>{
   const el=e.target.closest?.("button");if(!el)return;
   if(el.hasAttribute("data-au-bucket")){
    const wanted=el.dataset.auBucket;rosterFilter.group=rosterFilter.group===wanted?"":wanted;
    root.querySelectorAll("[data-au-bucket]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.auBucket===rosterFilter.group)));
    paintRoster();
   }
   if(el.hasAttribute("data-au-evidence")){
    const d=root.querySelector("#au-source-evidence"); if(!d)return;
    d.open=true; const t=d.querySelector("summary");t.focus({preventScroll:true});t.scrollIntoView({block:"start"});
   }
   if(el.hasAttribute("data-au-position")&&typeof goPosition==="function")goPosition(el.dataset.auPosition);
  });
  root.addEventListener("input",e=>{
   if(e.target.id==="au-roster-query"){rosterFilter.query=e.target.value.slice(0,80);paintRoster();}
   if(e.target.id==="au-watch-query"){holdingFilter.query=e.target.value.slice(0,80);paintHoldings();}
  });
  root.addEventListener("change",e=>{
   if(e.target.id==="au-roster-sort"){rosterFilter.sort=e.target.value;paintRoster();}
   if(e.target.id==="au-watch-sort"){holdingFilter.sort=e.target.value;paintHoldings();}
  });
 }
 return {atr,holdings,scope,bind,_test:{roster,atrModel,holdingModel,observed,validDay,worker}};
})();
