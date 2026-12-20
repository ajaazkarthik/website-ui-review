/* Protection Desk: one broker receipt and one selected instrument, never order execution. */
"use strict";
const StockProtection=(()=>{
 const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const symbols=["SMCI","NVDA","LRCX"], scope="MOOMOO_AU_REAL_CASH_US", provider="MOOMOO_AU_OPEND";
 const nc=Number.isFinite, safe=(x)=>nc(x)&&x>=0&&x<1e7, price=x=>safe(x)&&x>0, own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
 const instant=v=>typeof v==="string"&&/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(v)&&nc(Date.parse(v));
 const paneTime=new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
 const labelTime=v=>instant(v)?paneTime.format(new Date(v)).replace(","," · ")+" Sydney":"Time not verified";
 const timeTag=v=>instant(v)?'<time datetime="'+esc(v)+'">'+esc(labelTime(v))+'</time>':"Time not verified";
 const shortDay=v=>typeof v==="string"&&/^\d{4}-\d\d-\d\d$/.test(v)&&nc(Date.parse(v))?
  new Intl.DateTimeFormat("en-AU",{timeZone:"UTC",weekday:"short",day:"numeric",month:"short"}).format(new Date(v+"T12:00:00Z")).replace(",",""):"Date unavailable";
 const dollars=v=>price(v)?"US$"+v.toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:2}):"—";
 const qty=v=>safe(v)?v.toLocaleString("en-AU",{maximumFractionDigits:4}):"—";
 const pct=v=>price(v)?v.toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:2})+"%":"—";
 const states={
  WAITING_SUBMIT:["queued","Waiting to submit","The conditional stop is waiting to submit. This receipt does not verify working or trigger monitoring."],
  SUBMITTING:["queued","Submitting","Broker had not confirmed exchange submission."],
  SUBMITTED:["submitted","Submitted","Broker reported it submitted at this check."],
  FILLED_PART:["partial","Part-filled","See filled and unfilled quantities in this receipt."],
  FILLED_ALL:["terminal","Filled","Broker reported this order fully filled."],
  CANCELLED_ALL:["terminal","Cancelled","Broker reported this order cancelled."],
  CANCELLED_PART:["terminal","Part-cancelled","Broker reported a partial cancellation; working remainder not verified."],
  CANCELLING_PART:["pending","Cancelling part","Cancellation outcome not verified."],
  CANCELLING_ALL:["pending","Cancelling","Cancellation outcome not verified."],
  FAILED:["terminal","Failed","This record does not establish a working stop."],
  SUBMIT_FAILED:["terminal","Rejected / failed","Broker reported submission failed."],
  DELETED:["terminal","Deleted","This record does not establish a working stop."],
  FILL_CANCELLED:["terminal","Fill cancelled","This record does not establish a working stop."],
  DISABLED:["terminal","Disabled","This record does not establish a working stop."],
  TIMEOUT:["unknown","Broker timeout","Order state was not verified."],
  UNSUBMITTED:["unknown","Not submitted","Broker did not report a working order."]
 };
 const groupLabels={queued:"Waiting to submit",submitted:"Broker submitted",partial:"Part-filled",none:"No matching stop",pending:"Cancellation pending",terminal:"Closed / stopped",unknown:"Needs verification"};
 const groupOrder=["queued","submitted","partial","none","pending","terminal","unknown"];
 const cls=k=>k==="terminal"?"closed":k;
 const detailOrder={none:0,unknown:1,pending:2,partial:3,queued:4,terminal:5,submitted:6};
 const titles={STOP:"Fixed stop",STOP_LIMIT:"Stop limit",TRAILING_STOP:"Trailing stop",TRAILING_STOP_LIMIT:"Trailing stop limit"};
 const reasons={gateway_auth_unavailable:"The existing gateway did not verify account access.",account_scope_unverified:"The exact AU real cash account could not be verified.",data_unverified:"The broker reply did not prove the requested scope.",timeout:"The read timed out.",unavailable:"The broker read did not complete."};
 const icon=(kind)=>({
  queued:'<path d="M9 5v8m6-8v8M6 18h12"/>',submitted:'<path d="M5 12l4 4 10-10"/>',
  partial:'<path d="M12 4a8 8 0 1 0 8 8h-8z"/>',none:'<path d="M6 12h12"/>',
  pending:'<path d="M12 7v6m0 4v.2"/>',terminal:'<path d="m8 8 8 8m0-8-8 8"/>',
  unknown:'<path d="M12 7v6m0 4v.2"/>',reload:'<path d="M20 12a8 8 0 1 0-2.3 5.6M20 5v7h-7"/>'
 }[kind]||"");
 const glyph=(kind)=>'<svg class="pd-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+icon(kind)+'</svg>';
 let selected=null, context=null, mounted=null, ticket=0, pending=false, clockTimer;
 function read(d,now=Date.now()){
  const b=d||{}, verified=b.scope===scope&&b.provider===provider&&instant(b.checked_at)&&Date.parse(b.checked_at)<=now;
  const checked=verified?b.checked_at:null;
  const allowed=b.scope===scope&&b.provider===provider&&b.check_enabled===true;
  const attempt=instant(b.last_attempt_at)&&Date.parse(b.last_attempt_at)<=now?b.last_attempt_at:null;
  const orderRows=verified&&Array.isArray(b.rows)?b.rows:[];
  const maxAge=nc(b.freshness_seconds)&&b.freshness_seconds>0?Math.min(b.freshness_seconds,300):300;
  const checking=b.status==="checking"&&attempt&&now-Date.parse(attempt)<=15*1000;
  const failedLatest=own(reasons,b.last_attempt_status)&&(!checked||!attempt||Date.parse(attempt)>=Date.parse(checked));
  const fail=b.status==="unavailable"||failedLatest||(b.status==="checking"&&!checking);
  const good=!!checked&&now-Date.parse(checked)<=maxAge*1000&&b.status==="recent"&&!fail&&!checking;
  const pivots=symbols.map(s=>{
   const found=orderRows.filter(x=>x&&x.symbol===s),r=found.length===1?found[0]:null;
   const orders=Array.isArray(r?.orders)?r.orders.slice(0,8).filter(o=>o?.side==="SELL"&&own(titles,o.type)).map(o=>{
    const currency=o.currency==="USD"?"USD":null;
    const update=safeBrokerClock(o.updated_at,checked);
    const clockConflict=typeof o.updated_at==="string"&&o.updated_at!==""&&!update;
    const expires=knownDate(o.expires_at);
    const definitelyExpired=o.tif==="GTD"&&expires&&instant(checked)&&
     Date.parse(expires.replace(" ","T")+"Z")+14*3600000 < Date.parse(checked);
    return {...o,currency,updated_at:update,clockConflict,definitelyExpired,
     expires_at:expires,trigger_usd:currency&&price(o.trigger_usd)?o.trigger_usd:null,
     limit_usd:currency&&price(o.limit_usd)?o.limit_usd:null,
     trail_amount_usd:currency&&price(o.trail_amount_usd)?o.trail_amount_usd:null};
   }):[];
   const result={symbol:s,key:"unknown",name:"Not verified",description:verified?"This receipt does not establish the order status.":"No validated broker receipt for this pilot.",r,orders};
   if(!r||!Array.isArray(r.orders)||r.orders.length!==orders.length||r.match_status==="incomplete")return result;
   if(r.match_status==="no_matching_stop"&&!orders.length)
    return {...result,key:"none",name:"No matching stop",description:"No matching sell stop returned in this US account check."};
   if(r.match_status!=="matched"||orders.length!==1){
    if(orders.length>1)return {...result,name:"Multiple order records",description:"Review the individual records; the preview does not choose one."};
    return result;
   }
   const o=orders[0];
   if(!safe(o.qty)||!o.qty||!safe(o.filled)||o.filled>o.qty)return {...result,description:"Broker quantity could not be verified."};
   if((o.status==="WAITING_SUBMIT"||o.status==="SUBMITTING")&&o.filled!==0)return {...result,description:"Queued state and filled quantity do not agree."};
   if(o.status==="FILLED_PART"&&!(0<o.filled&&o.filled<o.qty))return {...result,description:"Part-fill state and quantities do not agree."};
   if(o.status==="SUBMITTED"&&!(o.filled<o.qty))return {...result,description:"Submitted state and remaining quantity do not agree."};
   const [key,name,description]=own(states,o.status)?states[o.status]:["unknown","Status unverified","The receipt does not establish an exchange status."];
   const terms=o.type==="STOP"?price(o.trigger_usd):o.type==="STOP_LIMIT"?price(o.trigger_usd)&&price(o.limit_usd):
    price(o.trail_amount_usd)||price(o.trail_pct);
   if(o.clockConflict||o.definitelyExpired||(key==="submitted"&&!terms))
    return {...result,name:key==="submitted"?"Submitted · details unverified":"Record details unverified",
     description:o.definitelyExpired?"The broker-listed expiry was already before this check. Submission does not verify a working stop.":
      o.clockConflict?"Broker time could not be verified. See the reported status separately.":
      "Broker reported submission, but the stop terms or currency are not verified."};
   return {...result,key,name,description};
  });
  const tallies=Object.fromEntries(groupOrder.map(k=>[k,pivots.filter(x=>x.key===k)]));
  const complete=!!checked&&pivots.every(x=>x.key!=="unknown");
  const cooldown=attempt&&safe(b.retry_after_seconds)&&b.retry_after_seconds>0
    ?Math.min(Math.ceil(b.retry_after_seconds),Math.max(0,Math.ceil(90-(now-Date.parse(attempt))/1000))):0;
  return {b,checked,attempt,checking,good,fail,pivots,tallies,complete,cooldown,maxAge,allowed};
 }
 function descriptions(t){
  const m=t.tallies;
  return [["waiting to submit",m.queued.length],["reported submitted",m.submitted.length],["part-filled",m.partial.length],
          ["with no matching sell stop",m.none.length],["unverified",m.unknown.length],["pending cancellation",m.pending.length],
          ["with a terminal record",m.terminal.length]].filter(x=>x[1]).map(([name,count])=>count+" "+name).join(" · ");
 }
 function headline(t){
  if(!t.checked)return ["Broker status not verified","No usable order receipt for the three pilot holdings."];
  if(!t.good)return [t.fail?"Broker status not verified":"No recent broker receipt","Earlier check: "+descriptions(t)+"."];
  if(t.tallies.unknown.length)return ["Broker check incomplete",descriptions(t)+". No working status inferred for unverified records."];
  const q=t.tallies.queued.length, o=t.tallies.none.length, sv=t.tallies.submitted.length, n=t.tallies.unknown.length;
  if(q!==0)return [q+" "+(q===1?"stop":"stops")+(t.tallies.queued.some(p=>p.name==="Submitting")?" awaiting submission":" queued"),
   "Working status not verified for stops waiting to submit."+(sv?" "+sv+" reported submitted.":"")+
   (o?" "+o+" "+(o===1?"pilot has":"pilots have")+" no matching sell stop.":"")+
   (n?" "+n+" "+(n===1?"pilot remains":"pilots remain")+" unverified.":"")];
  if(o===3&&t.complete)return ["No matching sell stops","This receipt returned no matching sell stop for any of the three US pilots."];
  if(sv!==0)return [sv+" "+(sv===1?"stop":"stops")+" submitted", "Broker-reported in this receipt. Not a guarantee of protection or execution."];
  if(n!==0)return ["Some order states unverified","The receipt does not establish every pilot’s status."];
  if(t.tallies.partial.length)return ["Partial fill reported","See filled and unfilled quantities in the broker record."];
  if(t.tallies.pending.length)return ["Cancellation pending","Current outcome is not verified."];
  return ["No working stop reported","Saved receipt only. See the individual order outcomes below."];
 }
 const knownDate=v=>{
  if(typeof v!=="string"||!/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(v))return null;
  const iso=v.replace(" ","T")+"Z",t=Date.parse(iso);
  return nc(t)&&new Date(t).toISOString().slice(0,19)===iso.slice(0,19)?v:null;
 };
 const safeBrokerClock=(v,receipt)=>{
  const text=knownDate(v);
  // Without a supplied offset, +/-14h is the broad plausible zone allowance, not a conversion.
  return text&&instant(receipt)&&Date.parse(text.replace(" ","T")+"Z")<=Date.parse(receipt)+14*3600000?text:null;
 };
 function orderDetail(o){
  const kind=titles[o.type], tag=own(states,o.status)?states[o.status][1]:"Status unverified";
  const fixed=o.type==="STOP"||o.type==="STOP_LIMIT";
  const nums=fixed?'<span><small>Broker trigger</small><b>'+(price(o.trigger_usd)?dollars(o.trigger_usd):'Not verified')+'</b></span>'+
    (o.type==="STOP_LIMIT"?'<span><small>Limit price</small><b>'+(price(o.limit_usd)?dollars(o.limit_usd):'Not verified')+'</b></span>':""):
    '<span><small>Broker trail</small><b>'+(price(o.trail_pct)?pct(o.trail_pct):dollars(o.trail_amount_usd))+'</b></span>';
  const partial=o.status==="FILLED_PART"&&safe(o.filled)&&safe(o.qty)&&o.qty>o.filled&&o.filled>0;
  const terms=(["DAY","GTC","GTD","IOC","FOK"].includes(o.tif)?o.tif:"")+(o.session==="RTH"?" · regular hours":o.session==="ETH"?" · extended hours":o.session==="ALL"?" · all sessions":"");
  return '<div class="pd-order"><div class="pd-order-meta"><strong>'+esc(kind)+'</strong><span>'+esc(tag)+'</span>'+(terms?'<span>'+esc(terms.replace(/^ · /,""))+'</span>':'')+'</div>'+
   '<div class="pd-order-data">'+nums+'<span><small>Order shares</small><b>'+qty(o.qty)+'</b></span>'+
   '<span><small>Filled</small><b>'+qty(o.filled)+'</b></span>'+(partial?'<span><small>Unfilled at check</small><b>'+qty(o.qty-o.filled)+'</b></span>':'')+'</div>'+
   (knownDate(o.updated_at)?'<p class="pd-order-clock">Order updated '+esc(o.updated_at)+' (broker clock)</p>':'')+
   (knownDate(o.expires_at)?'<p class="pd-order-clock">Broker expiry '+esc(o.expires_at)+' (broker clock)</p>':'')+'</div>';
 }
 function inspector(t,d,m,workers,k){
  const q=t.pivots.find(x=>x.symbol===k)||t.pivots[0], x=m?.vector?.[q.symbol], w=workers?.[q.symbol]||{};
  const open=w.at?(price(w.stop)?'<b>'+dollars(w.stop)+'</b> recorded fixed stop':'Saved heartbeat; price unverified'):"No individual worker receipt";
  const v=x?'<b>'+dollars(x.trail_usd)+' · '+pct(x.trail_pct)+'</b> distance':'No verified reference';
  const old=!!t.checked&&!t.good;
  return '<div class="pd-inspector-head"><span class="pd-selected">'+(old?"PILOT IN EARLIER CHECK":"SELECTED PILOT")+'</span><h3>'+esc(q.symbol)+' <span class="pd-tone pd-'+cls(q.key)+'">'+esc(q.name)+'</span></h3></div>'+
   '<div class="pd-broker-result"><p class="pd-label">'+(old?"Earlier broker receipt":"Broker receipt")+'</p><p>'+esc(old?
     (q.key==="none"?"The earlier list did not return a matching sell stop.":q.key==="queued"?"The earlier list showed it waiting to submit. Current status is not verified.":"This is historical order evidence only. Current status is not verified.") :q.description)+'</p>'+
   (t.checked&&q.orders.length?q.orders.map(orderDetail).join(""):'')+
   (safe(q.r?.held_at_read)?'<p class="pd-held">Position in this saved check: '+qty(q.r.held_at_read)+' shares. Not stop coverage.</p>':'')+'</div>'+
   '<div class="pd-evidence-grid"><section><p class="pd-label">Worker record</p><p>'+open+'</p>'+
    (w.at?'<small>'+(w.fresh?"Saved heartbeat ":"Older heartbeat ")+timeTag(w.at)+'</small>':'<small>Independent of broker result</small>')+'</section>'+
    '<section><p class="pd-label">ATR reference</p><p>'+v+'</p>'+
    (x?'<small>'+esc(shortDay(m.session))+' US close '+dollars(x.close_usd)+(m.match?"":" · latest session not verified")+'</small>':'<small>Saved price calculation, not an order</small>')+'</section></div>';
 }
 function rails(t,k){
  return groupOrder.filter(key=>t.tallies[key].length).map(key=>'<div class="pd-rail-group pd-'+cls(key)+'"><div class="pd-rail-name">'+glyph(key)+
   '<span>'+esc(groupLabels[key])+'</span></div><div class="pd-symbols">'+t.tallies[key].map(x=>'<button type="button" data-pd-symbol="'+esc(x.symbol)+'" aria-pressed="'+String(x.symbol===k)+'" aria-label="'+esc(x.symbol+" · "+x.name)+'">'+esc(x.symbol)+'</button>').join('')+'</div></div>').join('');
 }
 function escStatus(t){
  if(pending||t.checking)return "Checking the broker. The last receipt stays visible.";
  if(t.fail)return (reasons[t.b.last_attempt_status]||reasons.unavailable)+(t.attempt?" Attempted "+labelTime(t.attempt)+".":"")+(t.checked?" Last receipt kept.":"");
  if(t.b.status==="recent"&&t.good)return "Broker checked "+labelTime(t.checked)+".";
  if(t.checked)return "Earlier broker check "+labelTime(t.checked)+".";
  return "No validated broker receipt.";
 }
 function body(d,m,r,w,now){
  const t=read(d?.broker_orders,now);
  const k=selected&&symbols.includes(selected)?selected:t.pivots.slice().sort((a,b)=>detailOrder[a.key]-detailOrder[b.key])[0].symbol;
  const [title,desc]=headline(t);
  const mode=t.checked?(t.fail?"LAST KNOWN RECEIPT":t.good?"BROKER RECEIPT":"OLDER BROKER RECEIPT"):"AWAITING BROKER RECEIPT";
  const disabled=pending||t.checking||!t.allowed||t.cooldown>0;
  const shownAt=t.checked&&(pending||t.checking||t.fail)?'<p>Last successful read '+timeTag(t.checked)+'.</p>':"";
  const visibleStatus=escStatus(t);
  return '<section class="pd-terminal" aria-label="Moomoo AU Protection Desk"><header class="pd-lead">'+
   '<div class="pd-lead-title"><p class="pd-kicker">PROTECTION DESK <i></i> MOOMOO AU · 3 US PILOTS</p><h2>'+esc(title)+'</h2><p class="pd-deck">'+esc(desc)+'</p></div>'+
   '<div class="pd-checkline"><div class="pd-receipt-label" role="status" aria-live="polite"><b>'+esc(mode)+(t.checked?" · MOOMOO OPEND":"")+'</b><p>'+esc(visibleStatus)+'</p>'+shownAt+'</div>'+
   '<div class="pd-check-wrap"><button type="button" class="pd-check" data-pd-check aria-disabled="'+String(disabled)+'" aria-label="Check broker now, read only">'+glyph("reload")+
   '<span>'+(pending||t.checking?"Checking…":t.cooldown?"Checked recently":"Check broker now")+'</span></button>'+
   ((!t.allowed||t.cooldown)?'<small>'+(!t.allowed?"Read disabled in this preview":Math.ceil(t.cooldown)+"s before another check")+'</small>':"")+'</div></div></header>'+
   '<div class="pd-desk"><section class="pd-rails" aria-label="Broker outcomes for the three US pilot holdings"><h3>'+(t.checked&&!t.good?'Order status in earlier receipt':'Order status in this receipt')+'</h3><div data-pd-tickers>'+rails(t,k)+'</div></section>'+
   '<article class="pd-inspector" aria-label="Selected pilot evidence" data-pd-inspector>'+inspector(t,d,m,w,k)+'</article></div>'+
   '<footer class="pd-footer"><div><button type="button" class="pd-link" data-au-evidence>See receipt <span aria-hidden="true">↗</span></button>'+
   '<a class="pd-link" href="#holdings/moomoo_au">Moomoo AU holdings <span aria-hidden="true">›</span></a></div>'+
   '<p>One Moomoo AU real cash account · three US pilots. Read-only check, no order changes.</p></footer></section>';
 }
 function render(d,m,r,w,now=Date.now()){
  context={d,m,r,w};++ticket;
  return '<div data-pd-desk>'+body(d,m,r,w,now)+'</div>';
 }
 function bind(root){
  if(!root||root===mounted)return;
  mounted=root;
  const area=root.querySelector("[data-pd-desk]"); if(!area)return;
  const paint=focus=>{
   if(!root.isConnected||root!==mounted||!context)return;
   const {d,m,r,w}=context;
   const before=document.activeElement;
   let target=focus?"[data-pd-check]":"";
   if(!target&&area.contains(before)){
    if(symbols.includes(before.dataset.pdSymbol))target='[data-pd-symbol="'+before.dataset.pdSymbol+'"]';
    else if(before.hasAttribute("data-pd-check"))target="[data-pd-check]";
    else if(before.hasAttribute("data-au-evidence"))target="[data-au-evidence]";
    else if(before.getAttribute("href")==="#holdings/moomoo_au")target='a[href="#holdings/moomoo_au"]';
   }
   const now=Date.now();area.innerHTML=body(d,m,r,w,now);
   const evidence=root.querySelector("[data-pd-source]");
   if(evidence)evidence.innerHTML=source(d.broker_orders,now);
   if(target)area.querySelector(target)?.focus({preventScroll:true});
   arm();
  };
  function arm(){
   clearTimeout(clockTimer);
   const t=read(context?.d?.broker_orders), now=Date.now();const waits=[];
   if(t.good&&t.checked)waits.push(Date.parse(t.checked)+t.maxAge*1000-now+100);
   if(t.checking&&t.attempt)waits.push(Date.parse(t.attempt)+15150-now);
   if(t.cooldown&&t.attempt)waits.push(Date.parse(t.attempt)+90200-now);
   if(waits.some(x=>x>0))clockTimer=setTimeout(()=>paint(false),Math.max(200,Math.min(...waits.filter(x=>x>0))));
  }
  root.addEventListener("click",async ev=>{
   if(!context||root!==mounted)return;
   const pick=ev.target.closest?.("[data-pd-symbol]");
   if(pick&&symbols.includes(pick.dataset.pdSymbol)){
    selected=pick.dataset.pdSymbol;
    const {d,m,w}=context;
    area.querySelectorAll("[data-pd-symbol]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.pdSymbol===selected)));
    area.querySelector("[data-pd-inspector]").innerHTML=inspector(read(d?.broker_orders),d,m,w,selected);
    return;
   }
   const check=ev.target.closest?.("[data-pd-check]");
   if(!check||pending||check.getAttribute("aria-disabled")==="true")return;
   const t=read(context.d?.broker_orders);
   if(!t.allowed||t.checking||t.cooldown)return;
   const seq=ticket;pending=true;paint(true);
   const ac=new AbortController(),timer=setTimeout(()=>ac.abort(),14500);
   let updated=null;
   try{
    const res=await fetch("/api/moomoo-order-read",{method:"POST",cache:"no-store",credentials:"same-origin",
     headers:{"X-Stock-Read":"moomoo-au-pilot"},signal:ac.signal});
    if(!res.ok)throw Error("broker check unavailable");
    const b=await res.json();
    if(b?.scope!==scope||b.provider!==provider||typeof b.check_enabled!=="boolean")throw Error("unverified result");
    updated=b;
   }catch(e){
    updated={...t.b,status:"unavailable",last_attempt_status:e?.name==="AbortError"?"timeout":"unavailable",
     last_attempt_at:new Date().toISOString(),retry_after_seconds:90};
   }finally{
    clearTimeout(timer);pending=false;
    if(seq===ticket&&mounted===root&&root.isConnected){context.d={...context.d,broker_orders:updated};paint(true);}
   }
  });
  arm();
 }
 function source(d,now=Date.now()){
  const t=read(d,now);
  if(!t.checked)return '<p>No complete dated Moomoo AU pilot receipt made available to this preview.</p>';
  return '<p>Broker order list captured '+timeTag(t.checked)+' · one real Moomoo AU cash account · US-market sell stops for the three pilots only.</p>'+
   '<ul class="pd-saved-receipt">'+t.pivots.map(p=>'<li><b>'+esc(p.symbol)+'</b> · '+esc(p.name)+
    (p.orders.length?' · '+p.orders.map(o=>esc(own(states,o.status)?o.status:"UNVERIFIED")+'; '+qty(o.qty)+' order shares; '+qty(o.filled)+' filled').join(" / "):"")+'</li>').join("")+'</ul>'+
   '<p>Order update clocks are as returned by the broker, with no timezone conversion. The receipt time is when the app checked. A fixed stop can wait for its trigger before being submitted. This list does not tell us whether a waiting stop is monitoring its trigger. It can include recent filled or cancelled records. No order placement, change or cancellation is supported.</p>';
 }
 return {render,bind,source,_test:{read,headline,body}};
})();
