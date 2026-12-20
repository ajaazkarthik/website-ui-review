/* Cached-evidence views; controls only change this document. */
const StockFlows=(()=>{
const e=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const arr=v=>Array.isArray(v)?v:[];
const zoned=v=>typeof v==="string"&&/(?:Z|[+-]\d{2}:?\d{2})$/i.test(v)&&Number.isFinite(Date.parse(v));
const clock=v=>zoned(v)?new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit"}).format(new Date(v))+" Sydney":typeof v==="string"&&/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(v)?v.slice(0,16).replace("T"," ")+" · recorded clock; zone unknown":"Not recorded";
const date=v=>zoned(v)?new Intl.DateTimeFormat("en-CA",{timeZone:"Australia/Sydney",year:"numeric",month:"2-digit",day:"2-digit"}).format(new Date(v)):typeof v==="string"&&/^\d{4}-\d{2}-\d{2}/.test(v)?v.slice(0,10)+" · recorded":"Undated";
const sort=(rows,key)=>[...rows].sort((a,b)=>(Date.parse(b[key])||0)-(Date.parse(a[key])||0));
const row=(a,b,c)=>'<li><div><b>'+e(a)+'</b><small>'+e(b)+'</small></div><span>'+e(c)+'</span></li>';
const rows=r=>'<ul class="fv-rows">'+r.join("")+'</ul>';
const empty='<p class="fv-muted">No matching saved evidence in this window.</p>';
const box=(k,t,p,body)=>'<section class="fv" data-fv><header><small>'+e(k)+'</small><h2>'+e(t)+'</h2><p>'+e(p)+'</p></header>'+body+'</section>';
const detail=(title,body)=>'<details class="fv-detail"><summary>'+e(title)+'</summary>'+body+'</details>';
const money=(n,c)=>Number.isFinite(n)?c+" "+n.toLocaleString("en-AU",{maximumFractionDigits:4}):"Not verified";
function sell(p){
 const pos=arr(p?.positions),g=pos.filter(x=>["data_gap","not_covered"].includes(x.risk?.status));
 const review=pos.filter(x=>x.risk?.status==="review_only");
 const comparable=x=>x.mark_status==="verified"&&Number.isFinite(x.risk.stop)&&x.risk.stop>0&&Number.isFinite(x.current_price)&&x.current_price>0&&zoned(x.risk.as_of)&&zoned(x.as_of)&&Math.abs(Date.parse(x.risk.as_of)-Date.parse(x.as_of))<=7200000;
 const levels=review.filter(x=>comparable(x)&&x.risk.stop>=x.current_price), separated=review.filter(x=>!comparable(x));
 return box("SELL / REVIEW QUEUE",pos.length?g.length+" holdings missing guard evidence":"No saved holdings in this view","Review the missing input first. Diagnostic levels are not orders; the checks are separate and must not be added. Level comparisons require a verified mark and a diagnostic capture within two hours of that mark.",detail("Evidence gaps · "+g.length,rows(g.map(x=>row(x.symbol,x.broker+" · mark "+clock(x.as_of),x.risk?.cause||"No matched guard")) )+(g.length?"":empty))+detail("Levels to verify · "+levels.length,rows(levels.map(x=>row(x.symbol,x.broker+" · mark "+clock(x.as_of),money(x.risk.stop,x.currency)+" diagnostic vs "+money(x.current_price,x.currency)+" mark · diagnostic "+clock(x.risk.analysis_at||x.risk.as_of))))+(levels.length?"":empty))+detail("Stale or non-comparable diagnostics · "+separated.length,rows(separated.map(x=>row(x.symbol,x.broker+" · mark "+clock(x.as_of),money(x.risk.stop,x.currency)+" diagnostic at "+clock(x.risk.as_of)+" · comparison withheld")))+(separated.length?"":empty)));
}
const filt=(buttons,pane)=>'<div class="fv-tabs" aria-label="'+e(pane)+'">'+buttons.map(([id,title],i)=>'<button type="button" data-fv-tab="'+e(id)+'" aria-pressed="'+String(!i)+'">'+e(title)+'</button>').join("")+'</div>';
const panel=(id,html,hidden=true)=>'<div data-fv-panel="'+e(id)+'"'+(hidden?' hidden':'')+'>'+html+'</div>';
function alerts(a,f,n,legacy=""){
 const es=sort(arr(a?.items),"fire_time"),fs=sort(arr(f?.items),"fire_time"),ns=sort(arr(n?.items),"created_utc");
 const deliveryState=x=>{const k=String(x.status||"").toLowerCase();return k==="sent"?"sent":/^(?:fail(?:ed|ure)?|error|rejected|undelivered|not_delivered|delivery_failed|send_failed|permanent_failure)$/.test(k)?"failed":"unconfirmed";};
 const us=ns.filter(x=>deliveryState(x)==="unconfirmed"), bad=ns.filter(x=>deliveryState(x)==="failed");
 const list=(data,render)=>data.length?rows(data.slice(0,8).map(render))+(data.length>8?detail("Remaining saved rows · "+(data.length-8),rows(data.slice(8).map(render))):""):empty;
 const receipt=r=>row(r.symbol,(r.source||"Source not recorded")+" · "+clock(r.created_utc),deliveryState(r)==="sent"?"Sent":deliveryState(r)==="failed"?(r.status||"Failed")+" · recorded failure":(r.status||"Unknown")+" · unconfirmed");
 return box("ALERTS / DELIVERY",n?us.length+" delivery receipts not confirmed":"Delivery receipts unavailable",ns.length?"Latest saved receipt: "+clock(ns[0].created_utc)+". Delivery is not trade execution.":"No delivery result inferred.",
 filt([["events","Alerts · "+es.length],["inputs","WIN19 inputs · "+fs.length],["delivery","Delivery · "+ns.length],["unconfirmed","Unconfirmed · "+us.length],["failed","Failed · "+bad.length]],"Saved alert views")+
 panel("events",list(es,r=>row(r.tv_symbol,(r.source||"Unknown source")+" · "+clock(r.fire_time),r.signal||"Alert")),false)+
 panel("inputs",list(fs,r=>row(r.pro_symbol,(r.source||"WIN19 input")+" · "+clock(r.fire_time),r.resolution||"Resolution not recorded")))+
 panel("delivery",list(ns,receipt))+panel("unconfirmed",list(us,receipt))+panel("failed",list(bad,receipt))+detail("Open original filters and evidence",legacy));
}
function systems(d){
 const j=sort(arr(d?.recent_jobs),"generated_at").filter(x=>x.report_name);
 const m=new Map();for(const x of j)if(!m.has(x.report_name))m.set(x.report_name,x);
 const state=x=>x.success===1||x.success===true?"Successful":x.success===0||x.success===false?"Failed":"Outcome unverified";
 const bad=[...m.values()].filter(x=>state(x)==="Failed"),days=[...new Set(j.map(x=>date(x.generated_at)))];
 let body=bad.length?rows(bad.map(x=>row(x.report_name,clock(x.generated_at),"Latest receipt failed"))):"";
 if(days.length)body+=filt(days.map(k=>[k,k]),"Receipt dates")+days.map((k,i)=>panel(k,rows(j.filter(x=>date(x.generated_at)===k).map(x=>row(x.report_name,clock(x.generated_at),state(x)+(m.get(x.report_name)===x?" · latest":" · historical")))),i>0)).join("");
 return box("OPERATIONS / RECEIPTS",j.length?(bad.length?bad.length+" latest job receipts failed":"No failures in the latest loaded job receipts"):"No job receipts loaded","Saved receipts only. This preview does not probe services. Earlier failures stay in their date, not in today’s queue.",body||empty);
}
const idok=s=>/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(s);
function runs(h){
 const j=[...arr(h?.items)].sort((a,b)=>(Date.parse(b.finished_at||b.requested_at)||0)-(Date.parse(a.finished_at||a.requested_at)||0));
 const link=x=>idok(x.id)?'<a href="#runs/'+e(x.id)+'">'+e(x.state||"Unknown state")+'</a>':e(x.state);
 return box("MY REPORTS / SAVED RUNS","Latest saved results by option","From this loaded page. Generated and source dates are separate; partial results never replace the latest complete result in this summary.",'<div class="fv-run">'+[...new Set(j.map(x=>x.option))].map(k=>{
  const found=j.filter(x=>x.option===k),x=found[0],ok=found.find(x=>x.state==="complete");
  return '<article><b>Option #'+e(k)+'</b><p>Latest: '+link(x)+' · '+e(clock(x.finished_at||x.requested_at))+'</p><small>Source: '+e(clock(x.source_at))+'</small>'+(ok!==x?'<p>Latest complete: '+(ok?link(ok)+' · '+e(clock(ok.finished_at||ok.requested_at)):"not on this page")+'</p>'+"":"")+'</article>';
 }).join("")+'</div>'+(j.length?"":empty));
}
function archive(d){
 const list=sort(arr(d?.items),"updated_at");
 return box("SOURCE ARCHIVE / FILE INDEX","Find older evidence","File modification dates are not source observation dates.",'<label class="fv-search">Find a report <input type="search" data-fv-search placeholder="Try #14, WIN19 or Sell"></label><p class="fv-muted" data-fv-count>'+list.length+' files</p><ul class="fv-rows">'+list.map(x=>'<li data-fv-file="'+e([x.id,x.label,x.description,["win19","scores"].includes(x.id)?"#14":"",x.id==="sell"?"#15":""].join(" ").toLowerCase())+'"><div><b>'+(/^\/report\/[a-z0-9_.-]+$/i.test(x.url)?'<a href="'+e(x.url)+'" target="_blank" rel="noopener">'+e(x.label)+'</a>':e(x.label))+'</b><small>'+e(x.description)+'</small></div><span>'+e(clock(x.updated_at))+'</span></li>').join("")+'</ul>');
}
if(typeof document!=="undefined"){
 document.addEventListener("click",ev=>{
  const x=ev.target.closest("[data-fv-tab]"),root=x?.closest("[data-fv]");if(!root)return;
  root.querySelectorAll("[data-fv-tab]").forEach(b=>b.setAttribute("aria-pressed",String(b===x)));
  root.querySelectorAll("[data-fv-panel]").forEach(z=>{z.hidden=z.dataset.fvPanel!==x.dataset.fvTab;});
 });
 document.addEventListener("input",ev=>{
  const x=ev.target.closest("[data-fv-search]"),root=x?.closest("[data-fv]");if(!root)return;
  const q=x.value.trim().toLowerCase();let n=0;root.querySelectorAll("[data-fv-file]").forEach(r=>{r.hidden=!r.dataset.fvFile.includes(q);if(!r.hidden)n++;});root.querySelector("[data-fv-count]").textContent=n+" matching files";
 });
}
return {sell,alerts,systems,runs,archive};
})();