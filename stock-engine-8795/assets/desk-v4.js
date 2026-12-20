/* Glance proof-first presentation; exact saved evidence only, no trading handlers. */
"use strict";
const StockDesk=(()=>{
const e=x=>String(x??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const f=Number.isFinite, count=x=>Number.isSafeInteger(x)&&x>=0, arr=x=>Array.isArray(x)?x.filter(r=>r&&typeof r==="object"):[];
const nf=(v,d=0)=>f(v)?Math.abs(v).toLocaleString("en-AU",{minimumFractionDigits:d,maximumFractionDigits:d}):"—";
const cash=(v,s="A$",sig=false,d=0)=>f(v)?(v<0?"−":sig&&v>0?"+":"")+s+(Math.abs(v)>0&&Math.abs(v)<.5&&!d?"&lt;1":nf(v,d)):"—";
const pct=(v,d=2,sig=true)=>f(v)?(v<0?"−":sig&&v>0?"+":"")+nf(v,d)+"%":"—";
const pp=(v,d=2)=>f(v)?(v<0?"−":v>0?"+":"")+nf(v,d)+" pp":"—";
const clock=v=>typeof v==="string"&&/[T ].*(Z|[+-]\d{2}:\d{2})$/.test(v)&&f(Date.parse(v))?new Date(v).toLocaleString("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23"})+" Sydney":typeof v==="string"&&/^\d{4}-\d{2}-\d{2} /.test(v)?date(v.slice(0,10),true)+" · stored clock":"No verified source time";
function date(v,year=false){
 if(typeof v!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(v)||!f(Date.parse(v))||new Date(v).toISOString().slice(0,10)!==v)return "Not recorded";
 return new Date(v+"T12:00:00Z").toLocaleDateString("en-AU",{timeZone:"UTC",day:"numeric",month:"short",...(year?{year:"numeric"}:{})});
}
const shade=x=>x<0?"rescue-neg":x>0?"rescue-pos":"";
const brokerSpec={ibkr:["IBKR","Net liquidation","#holdings/ibkr"],moomoo_au:["Moomoo AU","Net assets","#holdings/moomoo_au"],
moomoo_sg:["Moomoo SG","Net assets","#holdings/moomoo_sg"],webull_au:["Webull AU","Securities + cash estimate","#holdings/webull_au"],
angelone:["Angel One","Shares only · cash unverified","#holdings/angelone"]};
const bmk=["LOW","MED","HIGH","APEX"];
const nb=v=>count(v)?nf(v):"—";
const asTime=(v,day=false)=>e(day?date(v,true):clock(v));
const card=(k,h,sub,right="")=>'<header class="desk-proof-head"><div><p class="rescue-kicker">'+e(k)+'</p><h2>'+e(h)+'</h2>'+(sub?'<p>'+e(sub)+'</p>':"")+'</div>'+right+'</header>';
const details=(caption,inner,extra="")=>'<details class="desk-fold '+extra+'"><summary>'+e(caption)+'</summary>'+inner+'</details>';
const stat=(term,value,caption="")=>'<div><dt>'+e(term)+'</dt><dd>'+value+'</dd>'+(caption?'<small>'+e(caption)+'</small>':"")+'</div>';
const no=msg=>'<p class="desk-notice">'+e(msg)+'</p>';
function bounds(vals,rate=false){
 const a=[0,...vals.filter(f)],min=Math.min(...a),max=Math.max(...a),span=max-min||1;
 if(rate)return {lo:0,hi:Math.max(10,Math.min(100,Math.ceil(max/10)*10)),pos(x){return x/this.hi*100}};
 const p=10**Math.floor(Math.log10(span/4)),u=span/4/p,unit=p*(u<=1?1:u<=2?2:u<=5?5:10);
 const lo=Math.floor(min/unit)*unit,hi=Math.ceil(max/unit)*unit;
 return {lo,hi:hi>lo?hi:lo+unit,pos(x){return (x-lo)/(this.hi-lo)*100}};
}
const position=(s,v)=>Math.min(100,Math.max(0,s.pos(v))).toFixed(3)+"%";
const left=s=>'--zero:'+position(s,0);
const ruler=(s,formatter)=>'<div class="desk-scale"><span>'+formatter(s.lo)+'</span><span>'+formatter((s.lo+s.hi)/2)+'</span><span>'+formatter(s.hi)+'</span></div>';
const bucket=(source,k)=>source?.status==="available"?arr(source.buckets).find(v=>v.bucket===k&&count(v.n)&&v.n>0):null;
const dist=b=>b?.dist?.n===b?.n&&[b?.dist?.q1,b?.dist?.median,b?.dist?.q3].every(f)&&b.dist.q1<=b.dist.median&&b.dist.median<=b.dist.q3?b.dist:null;
const labState={measure:"mean",distSource:"current"};
let benchData=null, optsData=null, armChosen="", fromOptions="";
function labCompare(d){
 const now=d.current||{},old=d.archived_score||{}, r=bmk.map(k=>[k,bucket(now,k),bucket(old,k)]);
 const rate=labState.measure==="hit",key=rate?"hit_pct":"mean_pct",ff=x=>pct(x,rate?1:2,!rate);
 const some=r.some(([,a,b])=>f(a?.[key])||f(b?.[key]));
 if(!some)return no("No verified numbers for this measure. Missing values have not been drawn as zero.");
 const scale=bounds(r.flatMap(([,a,b])=>[a?.[key],b?.[key]]),rate);
 return '<div class="desk-plot" aria-label="'+(rate?"Share at or above three percent after seven days":"Mean observed seven-day outcome")+'" style="'+left(scale)+'">'+
 '<div class="desk-plot-head"><span>Score band</span>'+ruler(scale,ff)+'<span>Saved results</span></div>'+
 r.map(([k,a,b])=>{
  const x=a?.[key],y=b?.[key],pair=f(x)&&f(y);
  const draw='<div class="desk-pair-track" aria-hidden="true"><i class="desk-zero"></i>'+
   (pair?'<i class="desk-connector" style="left:'+position(scale,Math.min(x,y))+';width:'+Math.abs(scale.pos(x)-scale.pos(y)).toFixed(3)+'%"></i>':"")+
   (f(x)?'<i class="desk-dot current" style="left:'+position(scale,x)+'"></i>':"")+
   (f(y)?'<i class="desk-dot archived" style="left:'+position(scale,y)+'"></i>':"")+'</div>';
  return '<div class="desk-plot-row"><strong>'+k+'</strong>'+draw+'<div class="desk-readings"><span><b>'+ff(x)+'</b><small>Current · n '+nb(a?.n)+'</small></span><span><b>'+ff(y)+'</b><small>Archive · n '+nb(b?.n)+'</small></span></div></div>';
 }).join("")+'</div>';
}
function labDist(d){
 const archive=labState.distSource==="archive",source=archive?d.archived_score:d.current;
 const records=bmk.map(k=>[k,dist(bucket(source,k))]);
 if(!records.some(([,q])=>q))return no("An exact matching return sample is not verified for this source.");
 const use=bounds(records.flatMap(([,z])=>z?[z.q1,z.q3]:[]));
 return '<div class="desk-plot desk-spread" style="'+left(use)+'" aria-label="Middle half of fixed seven-day observations by score band">'+
 '<div class="desk-plot-head"><span>Score band</span>'+ruler(use,v=>pct(v,1))+'<span>Median · exact sample</span></div>'+
 records.map(([k,z])=>'<div class="desk-plot-row"><strong>'+k+'</strong>'+(!z?'<span>No validated sample</span><span>—</span>':
  '<div class="desk-pair-track" aria-hidden="true"><i class="desk-zero"></i><i class="desk-iqr" style="left:'+position(use,z.q1)+';width:'+Math.abs(use.pos(z.q3)-use.pos(z.q1)).toFixed(3)+'%"></i><i class="desk-median" style="left:'+position(use,z.median)+'"></i></div>'+
  '<span><b>'+pct(z.median)+'</b><small>'+pct(z.q1)+' to '+pct(z.q3)+' · n '+nb(z.n)+'</small></span>')+'</div>').join("")+'</div>';
}
function confidence(a){
 const rows=arr(a?.significance).filter(x=>f(x.ci_low)&&f(x.ci_high)&&x.ci_low<=x.ci_high);
 if(!rows.length)return no("No archived bootstrap interval is verified.");
 const sc=bounds(rows.flatMap(v=>[v.ci_low,v.ci_high]));
 return '<p class="desk-note">Archived bootstrap intervals only · zero means no difference in the study. These are not intervals for the current ledger.</p>'+
 '<div class="desk-plot desk-ci" style="'+left(sc)+'"><div class="desk-plot-head"><span>Archive contrast</span>'+ruler(sc,v=>pp(v,1))+'<span>95% interval</span></div>'+
 rows.map(v=>'<div class="desk-plot-row"><strong>'+e(v.label||"Archived contrast")+'</strong><div class="desk-pair-track" aria-hidden="true"><i class="desk-zero"></i><i class="desk-ci-line" style="left:'+position(sc,v.ci_low)+';width:'+Math.abs(sc.pos(v.ci_high)-sc.pos(v.ci_low)).toFixed(3)+'%"></i></div><span><b>'+pp(v.ci_low)+' to '+pp(v.ci_high)+'</b><small>'+e(v.ci_low<=0&&v.ci_high>=0?'Includes zero':v.verdict||"Archived evidence only")+'</small></span></div>').join("")+'</div>';
}
function scatter(a){
 const rows=arr(a?.points).filter(v=>f(v.score)&&v.score>=0&&v.score<=100&&f(v.ret)&&bmk.includes(v.bucket));
 if(!count(a?.n)||!rows.length||rows.length!==a.n)return no("No complete archived point set is verified.");
 const s=bounds(rows.map(v=>v.ret)),x=v=>35+v*4.7,y=v=>140-s.pos(v)*1.22;
 return '<p class="desk-note">'+rows.length+' archived score/outcome points from '+e(clock(a.generated_at))+'. No current ticks or active signals. Three percent is a 7-day endpoint, not an intraday high.</p>'+
 '<svg class="desk-scatter" role="img" viewBox="0 0 530 165" aria-label="Archived score versus 7-day observed outcomes; no current signals"><line x1="35" x2="510" y1="'+y(0)+'" y2="'+y(0)+'" class="desk-s-zero"/><text x="25" y="'+(y(0)+3)+'" text-anchor="end">0%</text>'+
 rows.map(v=>'<circle class="desk-point '+v.bucket.toLowerCase()+'" cx="'+x(v.score).toFixed(2)+'" cy="'+y(v.ret).toFixed(2)+'" r="1.7"/>').join("")+
 '<text x="35" y="158">0 score</text><text x="505" y="158" text-anchor="end">100</text></svg>';
}
const toggle=(attr,value,label,on)=>'<button type="button" '+attr+'="'+value+'" aria-pressed="'+String(on)+'">'+e(label)+'</button>';
function bench(d,legacy=""){
 benchData=d;
 const now=d.current||{},a=d.archived_score||{},p=d.parity||{},top=bucket(now,"APEX"),low=bucket(now,"LOW"),gap=f(top?.mean_pct)&&f(low?.mean_pct)?top.mean_pct-low.mean_pct:null;
 const head=f(gap)?gap<-.005?"Top scores trailed the lowest band":gap>.005?"Top scores outpaced the lowest band":"Top and low score means were equal":"The top-vs-low gap is not verified";
 const period=now.first_fire_day&&now.last_fire_day?date(now.first_fire_day)+" → "+date(now.last_fire_day,true):"No verified observation dates";
 return '<section class="desk-workbench desk-lab" aria-label="VectorBT research benchmark" data-desk-lookup="bench">'+
 card("VECTORBT / OBSERVED RESEARCH",head,count(now.n)?nb(now.n)+" matured current observations · "+period+" · 7-day outcomes":"No verified current cohort",
 '<div class="desk-edge"><small>APEX − LOW · current mean</small><strong class="'+shade(gap)+'">'+pp(gap)+'</strong><small>'+(top&&low?"APEX "+pct(top.mean_pct)+" n "+nb(top.n)+" · LOW "+pct(low.mean_pct)+" n "+nb(low.n):"Both samples required")+'</small></div>')+
 '<div class="desk-narrative">Descriptive sample, not a strategy return, costed edge or forecast. Compare current and archive as separate cohorts.</div>'+
 '<section class="desk-module"><div class="desk-module-head"><div><p class="rescue-kicker">01 / SCORE BANDS</p><h3>Compare the two cohorts</h3></div><div class="desk-switch" aria-label="Benchmark measure">'+
 toggle('data-px-lab-measure','mean','Mean outcome',labState.measure==="mean")+toggle('data-px-lab-measure','hit','≥+3% at day 7',labState.measure==="hit")+'</div></div>'+
 '<p class="desk-note"><b class="desk-key current">● Current ledger</b> · '+e(period)+' <b class="desk-key archived">○ Archive</b> · '+asTime(a.generated_at)+'</p><div data-desk-lab-chart>'+labCompare(d)+'</div></section>'+
 '<section class="desk-module"><div class="desk-module-head"><div><p class="rescue-kicker">02 / DISTRIBUTION</p><h3>Median and middle half</h3></div><div class="desk-switch" aria-label="Benchmark distribution source">'+
 toggle('data-px-lab-source','current','Current ledger',labState.distSource==="current")+toggle('data-px-lab-source','archive','Archive',labState.distSource==="archive")+'</div></div><div data-desk-lab-dist>'+labDist(d)+'</div>'+
 '<p class="desk-note">Box = 25th to 75th percentiles; marker = median. Percentiles use only the matching, validated observed outcome rows.</p></section>'+
 '<section class="desk-module"><div class="desk-module-head"><div><p class="rescue-kicker">03 / ARCHIVED CONFIDENCE</p><h3>What the older study could establish</h3></div></div>'+confidence(a)+details("Open archived score/outcome scatter",scatter(a))+'</section>'+
 '<section class="desk-module desk-accounting"><div class="desk-module-head"><div><p class="rescue-kicker">04 / FROZEN ACCOUNTING</p><h3>Parity is not performance</h3></div><small>'+asTime(p.as_of)+'</small></div>'+
 (p.status==="available"?'<dl class="desk-proof-grid">'+stat("Frozen receipt",e(p.parity||"Not recorded"),"Version "+(p.version||"not recorded"))+stat("Modeled lots",nb(p.lots),nb(p.closed)+" closed · "+nb(p.open_marked)+" marked open")+stat("Recorded mismatches",nb(p.mismatches),"Independent numerical reconciliation")+'</dl>':no("No verifiable frozen accounting receipt."))+'</section>'+
 (legacy?details("Full original benchmark evidence and exact tables",legacy):"")+'</section>';
}
function optsArms(d){
 return arr(d?.arms).filter(a=>typeof a.name==="string"&&a.name.trim().length&&a.name.length<70);
}
const armNet=a=>count(a?.closed)&&a.closed>0&&f(a.realized_net)?a.realized_net:null;
const armKey=a=>String(a?.name||"").toLowerCase();
function optionInspector(a){
 if(!a)return no("No saved strategy selected.");
 const closed=count(a.closed)?a.closed:null;
 const net=armNet(a);
 const knownWins=count(a.wins)&&f(closed)&&a.wins<=closed;
 return '<p class="rescue-kicker">SELECTED PAPER ARM</p><h3>'+e(a.name)+'</h3>'+
  '<p class="desk-note">'+e(closed===0?"No closes at this capture. Open and pending quotes are not realized results.":closed===null?"Count not verified. No result established.":net===null?"Closed results are incomplete.":"Measured closed cash result uses this arm only.")+'</p>'+
  '<dl class="desk-proof-grid">'+stat("Closed P&L",f(net)?cash(net,"US$",true):closed===0?"No closes":"Not verified",knownWins?nb(a.wins)+" winners of "+nb(closed):"Sample absent")+
   stat("Matched risk basis",cash(a.closed_risk,"US$"),"Closed trades' risk, not account equity")+
   stat("Open / pending",nb(a.status_counts?.OPEN)+" / "+nb(a.status_counts?.PENDING),a.missing_marks?"Marks missing":"Paper states only")+'</dl>'+
   '<button class="btn desk-option-drill" type="button" data-desk-option-drill="'+e(armKey(a))+'">Filter paper position ledger</button>';
}
function options(d,tr,legacy,selected=""){
 optsData={d,tr}; const arms=optsArms(d);
 if(d.evidence_status!=="available"||!arms.length)return '<section class="desk-workbench">'+card("OPTIONS / PAPER RESEARCH","No verified options overview","Missing evidence is not zero P&L.")+'</section>'+legacy;
 if(arms.some(a=>armKey(a)===selected)&&fromOptions!==selected){armChosen=selected;fromOptions=selected}
 const active=arms.find(a=>armKey(a)===armChosen)||arms.find(a=>f(armNet(a)))||arms[0];
 armChosen=armKey(active);
 const magnitude=Math.max(1,...arms.map(a=>Math.abs(armNet(a)??0)));
 const pairs=arr(d.comparisons),ready=pairs.filter(q=>q.ready_for_matched_return_analysis===true&&count(q.matched_closed_entries)&&q.matched_closed_entries>0).length;
 const forward=d.prospective_matched||{};
 const right='<div class="desk-edge"><small>Pairwise matched closed evidence</small><strong>'+(pairs.length?ready+" / "+pairs.length:"Not verified")+'</strong><small>Not the prospective observation count</small></div>';
 return '<section class="desk-workbench desk-options" data-desk-lookup="options" aria-label="Paper option strategy comparison">'+
 card("OPTIONS / PAPER RESEARCH","Closed results by strategy","Four independent simulation accounts, not pooled and not brokerage P&L. "+clock(d.generated_at),right)+
 '<div class="desk-options-layout"><div class="desk-module"><div class="desk-module-head"><div><p class="rescue-kicker">OBSERVED / CLOSED NET</p><h3>Same scale, US dollars</h3></div><small>Negative ← zero → positive</small></div>'+
 '<div class="desk-option-scale"><span>'+cash(-magnitude,"US$")+'</span><span>US$0</span><span>'+cash(magnitude,"US$",true)+'</span></div>'+
 arms.map(a=>{const v=armNet(a),finite=f(v),shown=finite?cash(v,"US$",true):a.closed===0?"No closes":"Not verified";
 const w=finite?Math.abs(v)/magnitude*50:0;return '<button type="button" class="desk-option-arm" data-desk-option="'+e(armKey(a))+'" aria-pressed="'+String(a===active)+'"><span><b>'+e(a.name)+'</b><small>'+nb(a.closed)+' closed</small></span><span class="desk-option-bar" aria-hidden="true"><i class="desk-zero"></i>'+
 (finite?'<i class="desk-option-mark '+(v<0?'cost':v>0?'gain':'even')+'" style="width:'+w.toFixed(3)+'%;'+(v<0?"right:50%":"left:50%")+'"></i>':"")+'</span><strong class="'+shade(v)+'">'+shown+'</strong></button>'}).join("")+'</div>'+
 '<div class="desk-module desk-option-inspector" data-desk-option-inspector>'+optionInspector(active)+'</div></div>'+
 '<div class="desk-narrative"><b>Prospective observations:</b> '+nb(forward.observations)+' · '+asTime(forward.last_collection)+' · not matched closed P&amp;L. Availability does not establish comparable execution cost.</div>'+
 '</section>'+legacy;
}
function portfolioGlobal(p,a){
 const pf=p.performance||{}, bro=arr(p.brokers),agg=p.aggregate||{};
 const costMap=new Map(arr(pf.brokers).map(x=>[x.broker_key,x]));
 const rows=Object.keys(brokerSpec).map(k=>{
  const spec=brokerSpec[k],b=bro.find(x=>x.key===k)||{},part=a?.byKey?.get(k),c=costMap.get(k),open=c?.gain_aud;
  const val=part?.amount_aud,move=b.change_aud,prior=b.prior_date;
  return '<details class="desk-broker-row" data-series="'+k+'"><summary><span class="desk-broker-name"><i aria-hidden="true"></i><b>'+e(spec[0])+'</b><small>'+e(spec[1])+'</small></span>'+
  '<span><strong>'+cash(val)+'</strong><small>In aligned total</small></span><span><strong class="'+shade(move)+'">'+cash(move,"A$",true)+'</strong><small>'+ (f(move)?"vs "+e(date(prior)):"Not comparable")+'</small></span>'+
  '<span><strong class="'+shade(open)+'">'+cash(open,"A$",true)+'</strong><small>'+ (f(open)?nb(c.covered_positions)+"/"+nb(c.total_positions)+" matched":"Open P&amp;L unverified")+'</small></span></summary>'+
  '<div class="desk-native" data-native-broker="'+k+'"><span>Native &amp; FX verification pending.</span></div><p class="desk-note">Broker capture '+asTime(part?.as_of)+'. '+(f(open)?"P&amp;L cost evidence "+asTime(c?.as_of)+". ":"")+'<a href="'+spec[2]+'">Open holdings for '+e(spec[0])+'</a></p></details>';
 }).join("");
 return '<section class="desk-workbench desk-global" aria-label="Five-account values and conversion">'+
 card("GLOBAL PORTFOLIO / FIVE ACCOUNTS","Account reconciliation",
  a?"Values share one saved capture. Open any row for its native balance and FX.":"No aligned total at this time; do not add unmatched readings.",
  '<div class="desk-edge"><small>Estimate · not sale proceeds</small><strong>'+cash(a?agg.estimate_aud:null)+'</strong><small>'+asTime(a?.end)+'</small></div>')+
 '<div class="desk-broker-head" aria-hidden="true"><span>Account / basis</span><span>Value A$</span><span>Move A$</span><span>Matched open P&amp;L</span></div>'+rows+
 '<p class="desk-note">Moves can include FX and cash flows; open P&amp;L is against matched cost. Holdings are not added again. Zerodha excluded.</p></section>';
}
function native(row,stamp){
 if(!row||row.five_at!==stamp)return;
 for(const el of document.querySelectorAll(".desk-native[data-native-broker]")){
  const k=el.dataset.nativeBroker, set=arr(row?.native?.[k]).filter(x=>typeof x.currency==="string"&&/^[A-Z]{3}$/.test(x.currency)&&f(x.value)&&f(x.rate)&&x.rate>0);
  if(!set.length){el.textContent="No verified native and FX details at this captured time.";continue;}
  const titles={AUD:"A$",HKD:"HK$",INR:"₹",USD:"US$",JPY:"JP¥"};
  el.innerHTML=set.map(x=>'<span><b>'+cash(x.value,titles[x.currency]||x.currency+" ",false,0)+'</b> '+
   (x.currency==="AUD"?'· no currency conversion':'÷ '+nf(x.rate,x.rate<10?4:2)+' '+e(x.currency)+'/A$1 → <b>'+cash(x.value/x.rate)+'</b>')+'</span>').join("")+
   '<small>RBA reference '+e(date(row.fx,true))+'. Values rounded for display.</small>';
 }
}
function lane(p){
 const r=p?.risk||{},g=p?.aggregate||{};
 if(!count(r.original_guarded_gap_count)&&!g?.as_of_end)return "";
 const gaps=count(r.original_guarded_gap_count)?r.original_guarded_gap_count:null;
 return '<aside class="desk-lane" aria-label="Portfolio evidence follow-up"><div><strong>'+
  (gaps!==null?nb(gaps)+" original guard gaps":"Review guard evidence")+'</strong><small>'+
  asTime(r.source_at)+' · stored results, not an order or a new stop recommendation</small></div><a class="btn" href="#sell">Open sell evidence</a></aside>';
}
function execution(d,legacy){
 const l=d?.ledger||{}, h=d?.historical_preview||{},c=d?.core||{};
 return '<section class="desk-workbench desk-execution">'+card("AUTO TRADER / READ-ONLY AUDIT","Broker execution is not verified here","The order-engine ledger and paper model are distinct. An empty saved ledger does not prove no actual orders.")+
 '<dl class="desk-proof-grid">'+stat("Stored latest states",l.status==="available"?nb(l.count):"Not available","Engine ledger, not broker open orders")+
 stat("Saved model",c.status==="available"?"Available":"Not verified",clock(c.generated_at))+
 stat("Historical preview",h.status==="available"?"Saved file":"Not available",h.file_modified_at?"File modified "+clock(h.file_modified_at):"No evidence timestamp")+'</dl>'+
 details("Inspect saved ledger, model and dates",legacy)+'</section>';
}
function discovery(d,legacy){
 const s=d?.status_counts||{},pairs=Object.entries(s).filter(([k,v])=>count(v)&&!/^(?:total|all)$/i.test(k));
 const n=count(d?.attempted)?d.attempted:null,known=n!==null&&n>0&&pairs.length&&pairs.reduce((sum,[,v])=>sum+v,0)===n;
 const type=k=>/SOURCE|DENIED|MISSING|STALE|LIQUIDITY|QUOTE|RATE_LIMIT|COVERAGE|PROVIDER/i.test(k);
 const bad=known?pairs.reduce((sum,[k,v])=>sum+(type(k)?v:0),0):null;
 const good=known?n-bad:null;
 return '<section class="desk-workbench desk-discovery">'+card("DISCOVERY / SAVED SCREEN","Separate screened outcomes from data barriers","A data barrier is not a failed stock thesis; a screened candidate is not a trade.")+
 '<dl class="desk-proof-grid">'+stat("Attempted in saved session",nb(n),"No fresh market data fetched")+stat("Screen outcomes",nb(good),"Valid class totals")+stat("Data barriers",nb(bad),"Quotes, access or other required data")+'</dl>'+
 (known?'<div class="desk-coverage-bar" aria-label="'+nb(good)+' screened outcomes and '+nb(bad)+' data barriers"><i style="width:'+(good/n*100).toFixed(2)+'%"></i><i class="barrier" style="width:'+(bad/n*100).toFixed(2)+'%"></i></div>':no("Coverage totals did not reconcile or no complete saved session is available; not graphing unsupported counts."))+
 '</section>'+legacy;
}
function setPressed(root,sel,btn){root.querySelectorAll(sel).forEach(x=>x.setAttribute("aria-pressed",String(x===btn)))}
function bind(){
 if(bind.started)return;bind.started=true;
 document.addEventListener("click",ev=>{
  const b=ev.target.closest("button");if(!b)return;
  const lab=b.closest('[data-desk-lookup="bench"]'),op=b.closest('[data-desk-lookup="options"]');
  if(lab&&benchData){
   if(b.dataset.pxLabMeasure){labState.measure=b.dataset.pxLabMeasure;setPressed(lab,"[data-px-lab-measure]",b);lab.querySelector("[data-desk-lab-chart]").innerHTML=labCompare(benchData);}
   if(b.dataset.pxLabSource){labState.distSource=b.dataset.pxLabSource;setPressed(lab,"[data-px-lab-source]",b);lab.querySelector("[data-desk-lab-dist]").innerHTML=labDist(benchData);}
  }
  if(op&&optsData){
   if(b.dataset.deskOption){const a=optsArms(optsData.d).find(a=>armKey(a)===b.dataset.deskOption);if(!a)return;
    armChosen=armKey(a);setPressed(op,"[data-desk-option]",b);op.querySelector("[data-desk-option-inspector]").innerHTML=optionInspector(a);
   }
   if(b.dataset.deskOptionDrill){const arm=document.getElementById("arm"),val=b.dataset.deskOptionDrill;if(!arm||![...arm.options].some(o=>o.value===val))return;
    arm.value=val;
    if(typeof window.StockDeskAfterOptionsFilter==="function")window.StockDeskAfterOptionsFilter();
    arm.dispatchEvent(new Event("change",{bubbles:true}));}
  }
 });
}
return {bench,options,armNet,portfolioGlobal,native,lane,execution,discovery,bind,_test:{bounds,dist,date,clock,bucket}};
})();
