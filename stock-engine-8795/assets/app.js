"use strict";
const PAGES={
 dashboard:["Portfolio dashboard","Account balances, daily history and unrealized profit or loss."],
 menu:["Engine menu","Open reports from verified local data, see dated archives, or check which options stay in the CLI."],
 analysis:["Menu report","Read-only report assembled from dated local evidence."],
 runs:["My reports","Each report keeps its inputs’ timestamp and the result you saw, even after the next engine run."],
 signals:["WIN19 & Stock Scoring","Actual archived WIN19 decisions, scored signals and L1–L4 details."],
 alerts:["Alerts & Delivery","Separate trade signals, source events and delivery receipts."],
 paper:["Stock paper trading","WIN19 paper positions, funded simulations and scanner exits."],
 benchmark:["VectorBT & benchmarks","Current fixed-horizon outcomes and dated independent validation."],
 protection:["IBKR protection","Three requested holdings · native trailing-stop drafts and verified connection status."],
 "moomoo-trail":["Moomoo Australia ATR","Moomoo AU broker-order receipts, saved ATR and coverage. Checks are read-only."],
 execution:["Auto Trader audit","Recorded order-engine evidence and automated strategy signals. No execution."],
 sell:["Sell & Risk Engine","Compare original sell-engine evidence and missing inputs across all five brokers; no orders."],
 holdings:["Portfolio Lens","Five broker balances and holdings, with like-for-like movement and independently dated risk evidence."],
 options:["Options Strategy Lab","Four separate paper strategies, P&L, outcomes and matching quality."],
 discovery:["US Options Discovery","Full-market stock option checks with explicit data failure reasons."],
 systems:["Engine & Service Health","Mac mini scheduling, run status, data freshness and blockers."],
 reports:["Reports & Research","Original reports and archived research. Source archives keep their original formatting."]
};
let page="dashboard",form={q:"",status:"",broker:"",arm:""},lastRequest=0,atlasDrill=false,optionDrill=false;
window.StockDeskAfterOptionsFilter=()=>{optionDrill=true;};
const $=id=>document.getElementById(id);
const esc=v=>String(v===null||v===undefined?"—":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const text=v=>v===null||v===undefined||v===""?"—":esc(v);
const fmt=(v,d=0)=>{if(v===null||v===undefined||v==="")return "—";const n=Number(v);return Number.isFinite(n)?n.toLocaleString("en-AU",{maximumFractionDigits:d,minimumFractionDigits:d}):esc(v)};
const wholeMoney=(n,unit="A$",signed=false,locale="en-AU")=>{
 if(!Number.isFinite(n))return "—";
 const sign=n<0?"−":n>0&&signed?"+":"", a=Math.abs(n);
 return sign+(0<a&&a<.5?"&lt;"+unit+"1":unit+a.toLocaleString(locale,{maximumFractionDigits:0}));
};
const usd=(v,signed=true)=>wholeMoney(v,"US$",signed,"en-US");
const day=v=>{if(!v)return "—";const d=new Date(v);return Number.isNaN(d.valueOf())?esc(v):d.toLocaleString("en-AU",{timeZone:"Australia/Sydney",day:"2-digit",month:"short",hour:"2-digit",minute:"2-digit"})};
const ago=v=>{if(!v)return "No timestamp";const d=new Date(v);if(Number.isNaN(d.valueOf()))return "Unknown age";let m=Math.round((Date.now()-d)/6e4);return m<0?"Future timestamp":m<60?m+" min ago":m<2880?(m/60).toFixed(1)+" hours ago":Math.floor(m/1440)+" days ago"};
const col=v=>v<0?"color-red":v>0?"color-green":"";
function tag(t){const s=String(t??"UNKNOWN").toUpperCase();let c=/FAIL|INCOMPLETE|DENIED|ERROR|LOSS|DATA_GAP|CANCELLED|STALLED|MISSING|UNAVAILABLE/.test(s)?"red":/PARTIAL|BLOCK|INTERRUPT|REVIEW|PENDING|WARNING|STALE|EXCLUDED|RETIRED|CLOSED|PAUSED|WATCH/.test(s)?"orange":/COMPLETE|RUNNING|SCHEDULED|SENT|OPEN|CANDIDATE|ADMITTED|ACTIONABLE/.test(s)?"green":"neutral";return '<span class="tag '+c+'">'+esc(t??"unknown")+"</span>"}
const metric=(label,value,detail="",color="")=>'<div class="metric"><div class="mini">'+esc(label)+'</div><div class="value '+color+'">'+value+'</div><div class="caption">'+esc(detail)+'</div></div>';
const sect=(title,content,right="")=>'<div class="section-header"><h2>'+esc(title)+'</h2><small>'+esc(right)+'</small></div>'+content;
const panel=(title,body,subtitle="")=>'<section class="panel"><div class="panel-head"><h3>'+esc(title)+'</h3><span class="panel-sub">'+esc(subtitle)+'</span></div>'+body+'</section>';
const empty=(title,message)=>'<div class="empty"><strong>'+esc(title)+'</strong>'+esc(message)+'</div>';
function table(columns,items,source=""){
 const heads=columns.map(c=>"<th>"+esc(c[0])+"</th>").join("");
 const body=items.length?items.map(r=>"<tr>"+columns.map(c=>'<td class="'+(c[2]||"")+'">'+c[1](r)+"</td>").join("")+"</tr>").join("")
  :'<tr><td colspan="'+columns.length+'">'+empty("No matching records","This source has no records matching your current filter.")+"</td></tr>";
 return '<div class="panel"><div class="table-wrap"><table class="data-table"><thead><tr>'+heads+"</tr></thead><tbody>"+body+'</tbody></table></div><div class="table-footer">'+fmt(items.length)+' rows shown'+(source?' · '+esc(source):"")+"</div></div>"
}
const row=(name,sub,right,more="")=>'<div class="panel-row"><div class="row-main"><div class="symbol-icon">'+esc(name.split(":").pop().slice(0,2).toUpperCase())+'</div><div><div class="row-title">'+esc(name)+'</div><div class="row-meta">'+esc(sub)+'</div></div></div><div class="row-right">'+right+(more?'<small>'+esc(more)+'</small>':"")+"</div></div>";
const stat=(key,value)=>'<div class="statrow"><span class="muted">'+esc(key)+'</span><b>'+value+"</b></div>";
const bar=(n,total)=>'<div class="progress"><span style="width:'+Math.max(0,Math.min(100,total?100*n/total:0))+'%"></span></div>';
function notice(message,level="normal"){return '<div class="status-line '+(level==="warning"?"warn":level==="error"?"error":"")+'"'+(level==="error"?' role="alert"':'')+'><span>●</span><span>'+esc(message)+'</span></div>'}
function summaryPill(textValue){return '<span class="tag neutral">'+esc(textValue)+'</span>'}
function toolbar(select=null){
 let s='<div class="toolbar"><input class="field search" type="search" placeholder="Search ticker (e.g. NVDA, GEAR)" id="q" value="'+esc(form.q)+'" aria-label="Search ticker">';
 if(select){
  s+='<select class="field" id="status" aria-label="Filter status"><option value="">All statuses</option>';
  for(const x of select){s+='<option value="'+esc(x)+'"'+(form.status===x?" selected":"")+'>'+esc(x)+'</option>'}
  s+='</select>'
 }
 s+='<button class="tiny-action" type="button" id="apply">Search</button><button class="tiny-action" type="button" id="clear">Clear</button></div>';
 return s
}
function bindToolbar(){
 const apply=$("apply");
 if(!apply)return;
 const loadSearch=()=>{form.q=$("q").value.trim();if($("status"))form.status=$("status").value;loadPage()};
 apply.addEventListener("click",loadSearch);
 $("q").addEventListener("keydown",e=>{if(e.key==="Enter")loadSearch()});
 $("clear").addEventListener("click",()=>{form={q:"",status:"",broker:"",arm:""};loadPage()});
 $("status")?.addEventListener("change",loadSearch);
}
const VIEW_READ_MS=8000,REPORT_RETRY_MS=[1500,3000,6000];
async function get(path){
 const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),VIEW_READ_MS);
 try{
  const r=await fetch(path,{cache:"no-store",signal:controller.signal});
  if(!r.ok)throw Object.assign(Error("Local source returned HTTP "+r.status),{status:r.status});
  const data=await r.json();if(data.error)throw Error(data.error);return data
 }catch(e){
  if(controller.signal.aborted)throw Object.assign(Error("Local source read timed out"),{status:408,readFailed:true});
  throw Object.assign(Error(e?.message||"Local source read failed"),{status:e?.status,readFailed:true})
 }finally{clearTimeout(timeout)}
}
async function readSources(paths,keep){
 const settled=await Promise.allSettled(paths.map(([url])=>get(url))),unavailable=settled.flatMap((s,i)=>s.status==="rejected"?[paths[i][1]]:[]);
 if(unavailable.length&&(keep||unavailable.length===settled.length)){
  throw Error("Could not read "+unavailable.join(", ")+".");
 }
 return {values:settled.map(s=>s.status==="fulfilled"?s.value:null),unavailable};
}
const qs=()=>"?limit=220&q="+encodeURIComponent(form.q||"");
/*ROPES*/
function signals(d){
 const cs=[["Symbol",r=>'<strong>'+text(r.symbol)+'</strong><span class="note">'+text(r.timeframe)+'m · '+day(r.fire_at)+'</span>'],
 ["Decision",r=>r.actionable?tag("ACTIONABLE"):tag("WATCH / REJECTED")],
 ["Decision score",r=>'<strong class="'+(r.actionable?"color-green":"")+'">'+fmt(r.score,1)+'</strong>','num'],
 ["Quality",r=>fmt(r.quality,1),'num'],["L1",r=>fmt(r.l1,1),'num'],["L2",r=>fmt(r.l2,1),'num'],
 ["L3",r=>fmt(r.l3,1),'num'],["L4",r=>fmt(r.l4,1),'num'],
 ["Observed",r=>day(r.scored_at)],["Reasons",r=>'<span class="note">'+text(Array.isArray(r.reasons)?r.reasons.slice(0,2).join("; "):r.reasons)+'</span>']];
 return notice("WIN19 and scoring results are historic recorded decisions, not new buy instructions.")+
 '<div class="hero-grid">'+metric("Loaded signals",fmt(d.items.length),"Latest available scored records","color-cyan")+
 metric("Qualified",fmt(d.items.filter(x=>x.actionable).length),"Among the records loaded","color-green")+
 metric("Rejected / Watch",fmt(d.items.filter(x=>!x.actionable).length),"Below thresholds or blocked","color-orange")+
 metric("Source clock",d.items.length?day(d.items[0].scored_at):"—","Last actual scoring receipt")+"</div>"+
 sect("Recent stock scoring evidence",toolbar()+table(cs,d.items,d.source),"Search ticker")
}
function alertsView(a,f,n){
 const aCols=[["Symbol",r=>'<strong>'+text(r.tv_symbol)+'</strong>'],["Signal",r=>tag(r.signal)],["Source",r=>text(r.source)],
 ["Fired",r=>day(r.fire_time)],["Score",r=>fmt(r.composite_score,1),'num'],
 ["Actionable",r=>r.actionable?tag("YES"):tag("NO")],["Resolution",r=>text(r.resolution)+"m"]];
 const fCols=[["Symbol",r=>'<strong>'+text(r.pro_symbol)+'</strong>'],["Source",r=>text(r.source)],
 ["Fire clock",r=>day(r.fire_time)],["Frame",r=>text(r.resolution)+"m"],["Scored at",r=>day(r.scored_at)]];
 const nCols=[["Symbol",r=>'<strong>'+text(r.symbol)+'</strong>'],["Market",r=>text(r.market)],
 ["Delivery",r=>tag(r.status)],["Source",r=>text(r.source)],["Created",r=>day(r.created_utc)]];
 return notice("Signal, scoring and Telegram delivery are separate stages. Delivered alerts do not mean brokerage orders.")+
 toolbar()+alertPanel("Recommendations / Alerts",aCols,a)+alertPanel("WIN19 original fire inputs",fCols,f)+
 alertPanel("WIN19 notification receipts",nCols,n)
}
function alertPanel(label,cols,source){
 return sect(label,source?table(cols,source.items,source.source):empty("Source unavailable","No records are assumed."),source?fmt(source.items.length)+" recent records":"Unable to read")
}
function nativeCash(v,c,signed=false){return wholeMoney(v,esc(c||"")+" ",signed);}
function fundedTable(f){
 if(f?.status!=="available")return empty("Funded paper snapshot unavailable","No NAV or return is inferred.");
 return table([["Market",r=>text(r.market)+" · "+text(r.currency)],["Starting capital",r=>nativeCash(r.initial_capital,r.currency),"num"],
 ["Current modeled NAV",r=>nativeCash(r.nav,r.currency),"num"],["Net return",r=>'<strong class="'+col(r.return_pct)+'">'+pct(r.return_pct)+'</strong>',"num"],
 ["Realized P&L",r=>'<strong class="'+col(r.realized)+'">'+nativeCash(r.realized,r.currency,true)+'</strong>',"num"],
 ["Mark coverage",r=>fmt(r.marked)+"/"+fmt(r.open_positions)+(r.missing?' · '+fmt(r.missing)+' missing':"")],
 ["Last fully marked return",r=>pct(r.last_full_return_pct)+'<span class="note">'+day(r.last_full_at)+'</span>']],f.accounts||[],"Separate cash-funded market simulations · "+day(f.generated_at));
}
function stockPaper(d,perf={}){
 const sm=d.summary||{},counts=sm.counts||{},closed=sm.closed||{},available=sm.status==="available";
 const full=perf.funded||{};
 const columns=[["Symbol",r=>'<strong>'+text(r.symbol)+'</strong><span class="note">'+day(r.decision_at)+'</span>'],
 ["Status",r=>tag(r.status)],["Entry",r=>day(r.entry_at)+(Number.isFinite(r.entry_price)?' · '+fmt(r.entry_price,4):"")],
 ["Exit",r=>day(r.exit_at)+(Number.isFinite(r.exit_price)?' · '+fmt(r.exit_price,4):"")],
 ["Net return",r=>'<span class="'+col(r.net_return_pct)+'">'+pct(r.net_return_pct)+'</span>',"num"],
 ["Exit / evidence",r=>'<span class="note">'+text(r.exit_reason||r.issue)+'</span>']];
 return '<div class="actions"><a class="btn '+(d.cohort!=="scanner"?"primary":"")+'" href="#paper">WIN19 paper</a><a class="btn '+(d.cohort==="scanner"?"primary":"")+'" href="#paper/scanner">Scanner paper</a>'+anchor("benchmark","Open VectorBT evidence")+'</div>'+
 '<div class="hero-grid">'+metric("Open",available?fmt(counts.OPEN||0):"—","Whole ledger")+metric("Pending",available?fmt(counts.PENDING||0):"—","Whole ledger")+
 metric("Closed",available?fmt(counts.CLOSED||0):"—","Whole ledger")+metric("Mean closed return",pct(closed.mean_net_pct),Number.isFinite(closed.measured)?fmt(closed.measured)+" measured · "+(closed.measured?fmt(100*closed.wins/closed.measured,1)+"%":"—")+" positive":"No measured returns",col(closed.mean_net_pct))+'</div>'+
 (d.cohort!=="scanner"?sect("Funded WIN19 paper accounts",fundedTable(full)+ '<p class="toolbar-meta">Independent accounts; never add currencies. Incomplete marks withhold NAV. These are simulations, not brokerage returns.</p>'):"")+
 sect(d.cohort==="scanner"?"Scanner alert paper ledger":"WIN19 paper trade ledger",toolbar()+table(columns,d.items||[],"Latest matching rows · full counts above"));
}
function benchmarkView(d){
 const c=d.current||{},a=d.archived_score||{},p=d.parity||{};
 const bucketRows=x=>table([["Score band",r=>text(r.bucket)],["Events",r=>fmt(r.n),"num"],["Mean 7-day return",r=>'<strong class="'+col(r.mean_pct)+'">'+pct(r.mean_pct,3)+'</strong>',"num"],["Reached +3%",r=>pct(r.hit_pct,1),"num"]],x||[]);
 return '<div class="actions">'+anchor("paper","Stock paper performance")+'</div>'+
 sect("Current score outcomes",c.status==="available"?'<div class="metrics-strip">'+metric("Matured outcomes",fmt(c.n),"Deduplicated saved observations")+metric("Fire period",text(c.first_fire_day)+" → "+text(c.last_fire_day),"Fixed 7-day horizon")+metric("Duplicates excluded",fmt(c.duplicate_rows),fmt(c.invalid_rows)+" invalid")+'</div>'+bucketRows(c.buckets)+'<p class="toolbar-meta">Calculated from stored outcomes when this page opens or refreshes. No new market data. This is the #35 score-band method without hypothetical portfolio compounding; no costed alpha claim.</p>':empty("No matured outcomes","No result substituted."))+
 sect("Original VectorBT score study",a.status==="available"?'<p class="toolbar-meta">Archived '+text(a.generated_at)+' · '+fmt(a.n)+' events. Not a new backtest.</p>'+bucketRows(a.buckets)+table([["Comparison",r=>text(r.label)],["Verdict",r=>text(r.verdict)],["95% bootstrap interval",r=>pct(r.ci_low,3)+" to "+pct(r.ci_high,3)]],a.significance||[]):empty("Original study unavailable","No archived values substituted."))+
 sect("Frozen VectorBT accounting check",p.status==="available"?'<div class="metrics-strip">'+metric("Parity",text(p.parity),"VectorBT "+text(p.version))+metric("Modeled lots",fmt(p.lots),fmt(p.closed)+" closed · "+fmt(p.open_marked)+" marked open")+metric("Mismatches",fmt(p.mismatches),"Frozen "+day(p.as_of))+'</div><p class="toolbar-meta">Historical numerical reconciliation, not proof of strategy edge or complete market data.</p>':empty("Parity receipt unavailable","No result inferred."));
}
function executionView(d){
 const l=d.ledger||{},h=d.historical_preview||{},c=d.core||{};
 return notice("Audit only. No real or paper orders are submitted from this page.")+
 sect("Recorded order engine",l.status==="available"?'<div class="metrics-strip">'+metric("Recorded latest signal states",fmt(l.count),"Order ledger · not a broker statement")+'</div>'+
 table([["Broker",r=>text(r.broker)],["State",r=>text(r.state)],["Count",r=>fmt(r.n)],["Latest receipt",r=>day(r.as_of)]],l.rows||[]):empty("Order ledger unavailable","No execution status inferred."))+
 sect("Saved Auto Trader preview",h.status==="available"?'<div class="panel"><div class="panel-body">'+Object.entries(h.actions||{}).map(([k,v])=>stat(k,fmt(v))).join("")+'<p class="toolbar-meta">Historical file modified '+day(h.file_modified_at)+'. Not evidence of orders or current recommendations.</p></div></div>':empty("No saved preview","No orders inferred."))+
 sect("Automated core paper strategy signals",c.status==="available"?table([["Market",r=>text(r.name)],["Instrument",r=>text(r.symbol)],["Last month-end state",r=>text(r.held_since_last_month_end)],["If month ended now",r=>text(r.if_month_ended_today)],["Source close",r=>text(c.asof_close?.[r.symbol])]],Object.entries(c.trend||{}).map(([name,v])=>({name,...v})),"Saved "+day(c.generated_at))+
 panel("Rotation & pullback",'<div class="panel-body">'+Object.entries(c.rotation?.weights||{}).map(([k,v])=>stat(k,pct(v*100,1))).join("")+Object.entries(c.pullback||{}).map(([k,v])=>stat(k,text(v.position))).join("")+'</div>'):empty("Core strategy report unavailable","No signal invented."));
}
function optionsView(d,tr){
 if(d.evidence_status==="unavailable"||tr.evidence_status==="unavailable")return notice("The saved options overview is unavailable.","warning")+empty("No verified options snapshot","A missing source is not a zero P&L or an empty strategy.");
 const arms=d.arms||[];let body=notice("Each strategy has its own paper account. Real brokerage P&L is not measured here; don’t add these returns together.");
 body+='<div class="cards-row">'+arms.map(a=>'<article class="strategy-card"><h3>'+esc(a.name)+'</h3><div class="profit '+col(a.realized_net)+'">'+(a.closed===0?"No closes":Number.isFinite(a.realized_net)&&a.closed>0?usd(a.realized_net):"Not verified")+'</div><div class="desc">'+fmt(a.closed||0)+' closed · '+fmt(a.wins||0)+' winners<br>'+fmt(a.status_counts?.OPEN||0)+' open · '+fmt(a.status_counts?.PENDING||0)+' pending<br>Current mark '+(a.missing_marks?"UNAVAILABLE":usd(a.current_mark_net))+'</div></article>').join("")+"</div>";
 const comparison=d.prospective_matched||{};
 body+=sect("Forward comparison controls",'<div class="columns equal">'+panel("Same-observation research",'<div class="panel-body">'+
 stat("State",tag(comparison.state||"NOT_REGISTERED"))+stat("New samples",fmt(comparison.observations||0))+
 stat("Registration",day(comparison.registered_at))+
 '<p class="inline-details">All three ETF variants are checked against the same prospective exact-quote observations. Not yet a matched P&L comparison.</p></div>')+
 panel("Source quality",'<div class="panel-body">'+
 stat("US stocks eligible",fmt(d.discovery?.ready_count))+
 stat("Successfully completed",fmt(d.discovery?.completed_today))+
 stat("Unavailable",fmt(d.discovery?.failed_today))+
 stat("Reference equity",'<span class="muted">Never combined between arms</span>')+
 '</div>')+'</div>');
 body+=sect("Individual options paper positions",'<div class="toolbar"><input id="q" class="field search" placeholder="Search contract underlying" value="'+esc(form.q)+'"><select id="arm" class="field"><option value="">All four arms</option>'+arms.map(a=>'<option value="'+esc(a.name.toLowerCase())+'"'+(form.arm===a.name.toLowerCase()?" selected":"")+'>'+esc(a.name)+'</option>').join("")+'</select><button class="tiny-action" id="apply">Search</button><button class="tiny-action" id="clear">Clear</button></div>'+
 table([["Strategy",r=>text(r.arm)],["Underlying",r=>'<strong>'+text(r.symbol)+'</strong><span class="note">'+text(r.strategy)+'</span>'],
 ["State",r=>tag(r.status)],["Spread",r=>'<span class="note">Width per share: '+usd(r.width,false)+'</span><details class="quote-evidence"><summary>Exact legs</summary>'+
 (r.legs||[]).map(x=>'<span class="note">'+(x.side===1?"BUY ":"SELL ")+text(x.key?.split('|').slice(-2).join(' '))+'</span>').join("")+'</details>'],
 ["Risk",r=>usd(r.risk,false),'num'],["Closed net",r=>'<span class="'+col(r.net_pnl||0)+'">'+(r.net_pnl==null?"—":usd(r.net_pnl))+'</span>','num'],
 ["Mark / age",r=>'<span class="note">'+text(r.mark_status)+' · '+day(r.last_quote_at)+'</span>'],
 ["Expiry / exit",r=>'<span class="note">'+text(r.expiry)+' · '+text(r.exit_reason||r.reason)+'</span>']],tr.items,"Options lifecycle ledgers"));
 if(d.comparisons?.length){
  body+=sect("Pairwise evidence readiness",table([["Comparison",r=>text(r.arms?.join(" vs "))],
   ["Matching observations",r=>fmt(r.same_observation_payloads||0),'num'],["Same dates",r=>fmt(r.overlapping_sessions||0),'num'],
   ["Matched closed clocks",r=>fmt(r.matched_closed_entries||0),'num'],
   ["Ready",r=>r.ready_for_matched_return_analysis?tag("YES"):tag("INSUFFICIENT")]],d.comparisons,"Matching dates are not matching trades"));
 }
 return body
}
function discovery(d){
 const counts=d.status_counts||{};
 const common=Object.keys(counts).sort();
 const defaults=['SOURCE_ACCESS_DENIED','QUOTE_STALE','SOURCE_UNAVAILABLE','QUOTE_DATA_UNAVAILABLE','LIQUIDITY_DATA_UNAVAILABLE','NO_LISTED_EXPIRY_IN_WINDOW','NO_ELIGIBLE_SPREAD','REFERENCE_CANDIDATE','NO_TREND'];
 const options=[...new Set([...defaults,...common,...d.items.map(x=>x.status)])].filter(x=>typeof x==="string"&&x).sort();
 const coverage=d.coverage_status!=="unavailable";
 const cs=[["Symbol",r=>'<strong>'+text(r.symbol)+'</strong>'],["State",r=>tag(r.status)],
 ["Last checked",r=>day(r.completed_at||r.attempted_at)],["Contracts",r=>fmt(r.contracts||0),'num'],
 ["Fresh quotes",r=>fmt(r.fresh_quotes||0),'num'],
 ["Provider response",r=>'<span class="note">'+text((r.codes||[]).join(", ")||Object.keys(r.rejects||{}).join(", "))+'</span>']];
 return notice("Data failures (403, stale quotes, missing expiries) are not actionable options trades.")+
 (coverage?"":notice("Coverage summary unavailable. Individual saved checks are shown below.","warning"))+
 '<div class="hero-grid">'+metric("Eligible stocks",fmt(d.ready),"Current US universe","color-cyan")+
 metric("Attempted",fmt(d.attempted),"Last completed US session")+
 metric("Provider unavailable",fmt(coverage?(counts.SOURCE_UNAVAILABLE||0)+(counts.SOURCE_ACCESS_DENIED||0):null),"No price substitutions","color-red")+
 metric("No listed expiry",fmt(coverage?counts.NO_LISTED_EXPIRY_IN_WINDOW||0:null),"Within frozen 30–60 DTE","color-orange")+'</div>'+
 sect("Outcome breakdown",'<div class="panel"><div class="panel-body"><div class="pilllist">'+common.map(s=>tag(s)+" <strong>"+fmt(counts[s])+"</strong>").join(" · ")+'</div></div></div>',ago(d.at))+
 sect("Find a stock or failure",toolbar(options)+table(cs,d.items,"Last status for each stock"),fmt(d.items.length)+" rows")
}
function systems(d){
 let services=d.services||[];
 const warns=services.filter(s=>s.status==="WARNING"||s.status==="NOT_LOADED");
 const cols=[["Component",s=>'<strong>'+text(s.name)+'</strong><span class="note">'+text(s.detail)+'</span>'],["Health",s=>tag(s.status)],
 ["LaunchAgent",s=>'<span class="note">'+text(s.label)+'</span>'],["Last exit",s=>text(s.last_exit)]];
 const jobs=d.recent_jobs||[];
 return notice("Service state reflects launchd registrations and last exits, not a claim that every market-data check succeeded.")+
 '<div class="hero-grid">'+metric("Scheduled / running",fmt(services.filter(x=>x.status==="SCHEDULED"||x.status==="RUNNING").length),"Loaded Mac engines","color-green")+
 metric("Warnings / not loaded",fmt(warns.length),"Investigate individual cases",warns.length?"color-orange":"color-green")+
 metric("Mac free disk",fmt(d.disk_free_gib,1)+" GB","Approximate GiB capacity","color-cyan")+
 metric("Zerodha",tag("EXCLUDED"),"OTP prompts disabled in this site","color-orange")+"</div>"+
 sect("Engine status registry",table(cols,services,"LaunchAgent + process status"))+
 sect("Latest report scheduler tasks",table([["Report",x=>'<strong>'+text(x.report_name)+'</strong>'],
 ["When",x=>text(x.generated_at)],["Result",x=>x.success?tag("SUCCESS"):tag("FAILED")],
 ["Notes",x=>'<span class="note">'+text(x.notes)+'</span>']],jobs,"Most recent report_runs"),"Last 40")+
 '<div class="info-box">WIN20 is retired; 0DTE paused; Zerodha excluded. Report buttons only create local analysis. Angel One can be refreshed separately through its approved read-only feed. No interactive broker login, startup or orders.</div>'
}
function reports(d){
 return notice("Original reports are viewable in your browser. Older files are explicitly historical; their contents do not become current recommendations.")+
 '<div class="report-grid">'+(d.items||[]).map(x=>'<a class="report-card" href="'+esc(x.url)+'" rel="noopener" target="_blank"><div class="report-icon">▤</div><h3>'+text(x.label)+'</h3><p>'+text(x.description)+'</p><div class="date">Updated '+day(x.updated_at)+'</div></a>').join("")+"</div>"
}

const goodId=s=>/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(String(s));
const safePage=s=>Object.hasOwn(PAGES,String(s))?String(s):"dashboard";
const runLabels={"1":"Global portfolio comparison","14":"WIN19 signal report","15":"Guarded sell review"};
const runButtons={"1":"Run #1 & save","14":"Run #14 signal report","15":"Run #15 sell review"};
const runLabel=o=>Object.hasOwn(runLabels,o)?runLabels[o]:"Saved report";
const button=o=>Object.hasOwn(runButtons,o)?'<button class="btn" data-preview-disabled disabled type="button">'+esc(runButtons[o])+' · Live only</button>':"";
const anchor=(id,label,cls="quiet")=>'<a class="'+cls+'" href="#'+safePage(id)+'">'+esc(label)+'</a>';

const when=v=>v?day(v)+" Sydney":"Not recorded";
const src=(label,v)=>'<small class="source-line">'+esc(label)+' · '+when(v)+((label.includes('evidence')||label==='Engine input')&&v&&Date.now()-Date.parse(v)>36*3600e3?' · archived evidence':'')+'</small>';
const trend=(key,val,detail,cls="")=>metric(key,val,detail,cls);
const optLive=(o,run)=>run?'<a class="quiet" href="#runs/'+esc(run.id)+'">Last saved result</a>':anchor(o==="14"?"signals":"sell","Browse evidence");
const runCard=r=>'<a class="run-row" href="#runs/'+esc(r.id)+'"><span class="option-number">#'+esc(r.option)+'</span><div><strong>'+esc(runLabel(r.option))+'</strong><small>'+when(r.finished_at||r.requested_at)+(r.option==="1"&&r.source_at?' · source '+when(r.source_at):"")+(r.summary?' · '+esc(r.summary):'')+'</small></div>'+tag(r.state)+'</a>';

let angelMessage="",angelBusy=false,lastAngelRoute="";
const refreshBtn=()=>'<button type="button" class="btn" data-preview-disabled disabled>Refresh Angel One · Live only</button>';
async function refreshAngel(){return undefined;}

const MENU_REPORT_KEYS=new Set(["1","2","3","4","4a","4c"]);
const PORT_KEYS=new Set(["ibkr","moomoo_au","moomoo_sg","webull_au","angelone"]);
const PAIR_LABELS={current:"Captured",stale:"Older evidence",last_aligned:"Last aligned",partial:"Partial evidence",incomplete:"Incomplete",
 misaligned:"Different capture times",unavailable:"Unavailable",review_only:"Guarded review",data_gap:"Evidence gap",
 not_covered:"No matched guard",guarded:"Guarded"};
const PAIR_BASIS={demat_holdings_estimate:"Demat holdings only",broker_reported_net_liquidation:"Broker net liquidation",
 broker_reported_total_assets:"Broker total assets",market_value_plus_cash_estimate:"Securities + cash estimate",
 mixed_reported_basis:"Mixed balance fields",mixed:"Mixed balance fields",multiple:"Multiple balance fields",unavailable:"Unknown basis"};
const AUD=n=>wholeMoney(n);
const AUDdiff=n=>wholeMoney(n,"A$",true);
const rawINR=n=>wholeMoney(n,"INR ",false,"en-IN");
const isoDay=s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
const terseDay=s=>isoDay(s)?new Intl.DateTimeFormat("en-AU",{timeZone:"UTC",day:"numeric",month:"short"}).format(new Date(s)):"";
const nsePeriod=m=>m&&m.status==="verified"&&isoDay(m.prior_date)&&isoDay(m.current_date)&&m.prior_date<m.current_date&&
 (Date.parse(m.current_date)-Date.parse(m.prior_date))<=7*864e5?terseDay(m.prior_date)+" to "+terseDay(m.current_date):"";
function changeReading(value,prior,market,baseLabel="Balance change",allowMarket=true){
 if(Number.isFinite(value)&&isoDay(prior))return {value,basis:baseLabel,period:"vs "+terseDay(prior),kind:"balance"};
 const dates=allowMarket?nsePeriod(market):"";
 if(dates&&Number.isFinite(market.change_aud))return {value:market.change_aud,basis:"NSE price move",period:dates,kind:"nse"};
 return {value:null,basis:baseLabel.toLowerCase().includes("balance")?"No comparable balance":"No comparable mark",period:"",kind:"missing"};
}
function showChange(d,compact=false){
 return '<span class="market-change '+d.kind+'"><strong class="'+col(d.value)+'">'+AUDdiff(d.value)+'</strong><small>'+
 esc(d.basis)+(d.period?(compact?' · ':'<br>')+esc(d.period):"")+'</small></span>'
}
const pct=(n,d=2)=>Number.isFinite(n)?(n<0?"−":n>0?"+":"")+fmt(Math.abs(n),d)+"%":"—";
const basisLabel=b=>b?.basis==="broker_reported_total_assets"&&(b.key==="moomoo_au"||b.key==="moomoo_sg")?"Broker net assets":PAIR_BASIS[b?.basis]||(b?.basis?String(b.basis).replaceAll("_"," "):"Basis unavailable");
const brokerHref=k=>PORT_KEYS.has(k)?"#holdings/"+k:"#holdings";
const captureLabel=v=>v?when(v):"No receipt";
const riskLabel=r=>PAIR_LABELS[r?.status]||"No matched guard";
function deskWindow(a,b){
 const x=new Date(a||""),y=new Date(b||"");
 if(!Number.isFinite(x.valueOf())||!Number.isFinite(y.valueOf()))return "No verified capture window";
 const format=new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short"});
 const hour=new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",hour:"2-digit",minute:"2-digit",hourCycle:"h23"});
 const xl=format.format(x),yl=format.format(y);
 return xl===yl?xl+" · "+hour.format(x)+"–"+hour.format(y)+" Sydney":
               xl+" "+hour.format(x)+" to "+yl+" "+hour.format(y)+" Sydney";
}
const sydneyDay=value=>Number.isFinite(Date.parse(value))?new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short"}).format(new Date(value)):"";
function valuationFacts(p){
 const g=p.aggregate||{},start=g.as_of_start,end=g.as_of_end,a=(p.brokers||[]).find(x=>x.key==="angelone");
 const prior=Number.isFinite(g.estimate_change_aud)?g.estimate_prior_date:g.accounts_prior_date;
 return '<dl class="valuation-facts"><div><dt>Five-broker capture window</dt><dd>'+esc(deskWindow(start,end))+
 (g.estimate_status==="last_aligned"?' · Last aligned reading':'')+'</dd></div>'+
 '<div><dt>Four-account capture</dt><dd>'+captureLabel(p.as_of)+' · IBKR, Moomoo AU/SG and Webull. Webull can be estimated.</dd></div>'+
 '<div><dt>Latest Angel One capture</dt><dd>'+captureLabel(a?.as_of)+' · Holdings only; this may be newer than the five-broker reading.</dd></div>'+
 '<div><dt>Five-broker estimate</dt><dd>'+AUD(g.estimate_aud)+' · Four account values plus Angel One holdings; not net liquidation.'+
 (g.estimate_reason?' '+esc(g.estimate_reason):"")+'</dd></div>'+
 '<div><dt>Marked holdings</dt><dd>'+AUD(g.marked_aud)+' · '+esc(deskWindow(g.marked_as_of_start,g.marked_as_of_end))+
 (g.marked_status==="last_aligned"?' · Last aligned':'')+' · Excludes cash; not an additional amount.'+
 (g.marked_fx_date?' FX: '+text(g.marked_fx_date)+'.':'')+'</dd></div>'+
 '<div><dt>RBA FX reference</dt><dd>'+text(g.fx_date||p.fx_date)+'</dd></div>'+
 '<div><dt>Comparable movement</dt><dd>'+esc(isoDay(prior)?'Compared with '+terseDay(prior)+'. ':"")+
 esc(g.estimate_change_reason||"Account changes can include cash movements and FX.")+
 (Number.isFinite(g.accounts_fx_translation_aud)?' Four-account FX effect: '+AUDdiff(g.accounts_fx_translation_aud)+'.':"")+'</dd></div></dl>'
}
const valuationMeasures={
 broker_net_liquidation:"Broker net liquidation value",
 broker_net_assets:"Broker net assets",
 local_securities_plus_cash_estimate:"Securities + cash estimate",
 other_reported_account_value:"Saved account value; NAV not verified",
 demat_shares_only:"Shares only; cash and liabilities unverified"
};
const wholeAud=n=>n<0?-Math.round(Math.abs(n)):Math.round(n);
function alignedDisplay(p){
 const g=p.aggregate||{},e=g.estimate_evidence||{};
 const keys=["ibkr","moomoo_au","moomoo_sg","webull_au","angelone"];
 const parts=e.components||[],start=Date.parse(g.as_of_start),end=Date.parse(g.as_of_end);
 if(!Number.isFinite(g.estimate_aud)||!Number.isFinite(start)||!Number.isFinite(end)||end<start||end-start>7200000||
  e.as_of_start!==g.as_of_start||e.as_of_end!==g.as_of_end||parts.length!==5||
  !isoDay(e.fx_date)||new Set(parts.map(x=>x.key)).size!==5||!keys.every(k=>parts.some(x=>x.key===k)))return null;
 const rows=keys.map(key=>parts.find(x=>x.key===key)).map((x,i)=>({
  ...x,i,cents:Math.round(x.amount_aud*100),t:Date.parse(x.as_of)
 }));
 if(rows.some(x=>!Number.isFinite(x.amount_aud)||!Number.isSafeInteger(x.cents)||!Number.isFinite(x.t)||x.t<start||x.t>end))return null;
 const exact=Math.round(g.estimate_aud*100);
 if(!Number.isSafeInteger(exact)||Math.abs(rows.reduce((n,x)=>n+x.cents,0)-exact)>3)return null;
 // The headline adds the same naturally rounded figures shown in the rows.
 // Keep the independent cents-based estimate and every raw component in JSON.
 rows.forEach(x=>{x.shown=wholeAud(x.amount_aud);});
 const amount=rows.reduce((n,x)=>n+x.shown,0), roundedSumDiffers=amount!==wholeAud(g.estimate_aud);
 return {amount,roundedSumDiffers,rows,byKey:new Map(rows.map(x=>[x.key,x])),start:g.as_of_start,end:g.as_of_end,fx:e.fx_date};
}
function balanceReading(g){
 const retained=g.estimate_status==="last_aligned";
 const whole=Number.isFinite(g.estimate_change_aud)&&(!retained||!Number.isFinite(g.accounts_change_aud));
 return {whole,retained,value:whole?g.estimate_change_aud:g.accounts_change_aud,prior:whole?g.estimate_prior_date:g.accounts_prior_date};
}
function compactPortfolioSummary(p){
 const a=alignedDisplay(p),g=p.aggregate||{},b=balanceReading(g),o=p.performance?.open||{};
 const tile=(label,value,detail,kind="",tone="")=>'<div class="summary-tile '+kind+'"><span class="summary-name">'+esc(label)+'</span><strong class="summary-value '+tone+'">'+value+'</strong><small>'+esc(detail)+'</small></div>';
 return '<section class="summary-strip compact-portfolio-summary simple-summary" aria-label="Portfolio summary, rounded AUD">'+
  tile("Estimated total · 5 accounts",a?AUD(g.estimate_aud):"—",a?(g.estimate_status==="last_aligned"?"Last aligned ":"Captured ")+fullSydney(a.end):"No aligned estimate","summary-primary")+
  tile("Five-account change",AUDdiff(a?g.estimate_change_aud:null),a&&Number.isFinite(g.estimate_change_aud)&&isoDay(g.estimate_prior_date)?"vs "+terseDay(g.estimate_prior_date)+(Number.isFinite(g.estimate_change_pct)?" · "+pct(g.estimate_change_pct):""):"No comparable prior","summary-move",col(a?g.estimate_change_aud:null))+
  tile("Unrealized P&L",AUDdiff(o.gain_aud),coverageCount(o)+(Number.isFinite(o.gain_pct)?" · "+pct(o.gain_pct):""),"summary-extra",col(o.gain_aud))+'</section>';
}
function compactValuationDetails(p,a,assembled){
 const g=p.aggregate||{},e=g.estimate_evidence||{},sources=a?a.rows.map(x=>'<li><strong>'+text(x.name)+'</strong> '+AUD(x.amount_aud)+' · '+text(valuationMeasures[x.measure]||"Basis not verified")+' · '+captureLabel(x.as_of)+'</li>').join(""):"";
 return '<details class="evidence desk-sources" data-valuation-disclosure><summary>Valuation details</summary>'+
  (a?'<p>Values in the estimate: '+esc(deskWindow(a.start,a.end))+' · reference FX '+text(a.fx)+'.</p>':"")+
  (assembled?'<p>View assembled: '+esc(fullSydney(assembled))+'.</p>':"")+
  (Number.isFinite(e.broker_reported_net_values_aud)&&a?'<p>Broker-reported net values: '+AUD(e.broker_reported_net_values_aud)+'.</p>':"")+
  (sources?'<ul>'+sources+'</ul>':"")+
  (a?.roundedSumDiffers?'<p>The total uses unrounded balances. Independently rounded rows can differ by a dollar; the export keeps cents.</p>':"")+
  '<p>Tracked securities only: '+AUD(g.marked_aud)+(g.marked_as_of_end?' · '+esc(deskWindow(g.marked_as_of_start,g.marked_as_of_end)):"")+'. The difference is not verified cash.</p>'+
  '<p>Not household net worth or confirmed sale proceeds. Cash and margin coverage is incomplete. Selling prices, fees, FX and settlement can change the amount or availability of cash. Do not subtract open P&amp;L again.</p></details>';
}
function portfolioHero(p){
 const g=p.aggregate||{}, five=Number.isFinite(g.estimate_aud), fullMove=Number.isFinite(g.estimate_change_aud);
 const retained=g.estimate_status==="last_aligned", showFive=fullMove&&(!retained||!Number.isFinite(g.accounts_change_aud));
 const latestMove=showFive?g.estimate_change_aud:g.accounts_change_aud, previous=showFive?g.estimate_prior_date:g.accounts_prior_date;
 const movementPct=showFive?g.estimate_change_pct:g.accounts_change_pct;
 const estimateDay=sydneyDay(g.as_of_end),marksDay=sydneyDay(g.marked_as_of_end),fourDay=sydneyDay(p.as_of);
 const estimateNote=five?(retained?"Last aligned":"Captured")+(estimateDay?" "+estimateDay:"")+" · Not NAV":"Aligned value unavailable";
 const markNote=Number.isFinite(g.marked_aud)?(marksDay?marksDay+" · Not principal":"Not deposited principal"):"Aligned marks unavailable";
 const priorNote=isoDay(previous)?"vs "+terseDay(previous)+(Number.isFinite(movementPct)?" · "+pct(movementPct):""):"No verified prior";
 const card=(label,value,detail,kind="",tone="")=>'<div class="summary-tile '+kind+'"><span class="summary-name">'+esc(label)+'</span><strong class="summary-value '+tone+'">'+value+'</strong><small>'+esc(detail)+'</small></div>';
 return '<section class="summary-strip" aria-label="Portfolio summary, rounded AUD values">'+
 card("5-broker estimate",AUD(g.estimate_aud),estimateNote,"summary-primary")+
 card(showFive?(retained?"Last 5-broker change":"5-broker change"):"4-account change",AUDdiff(latestMove),priorNote,"summary-move",col(latestMove))+
 card("4-account subtotal",AUD(g.accounts_subtotal_aud),fourDay&&g.accounts_status==="stale"?"Last capture "+fourDay:"Excludes Angel One","summary-extra")+
 card("Marked holdings",AUD(g.marked_aud),markNote,"summary-extra")+'</section>'
}
function riskInline(b){
 const r=b.risk||{},c=r.analysed!=null&&r.coverage!=null&&r.analysed>0?fmt(r.analysed)+"/"+fmt(r.coverage)+" checked":r.status==="data_gap"?"No original exit/stop diagnosis":"";
 return '<strong>'+esc(riskLabel(r))+'</strong>'+(c?'<small>'+esc(c)+'</small>':"")
}
function brokerDiff(b,desk=false){
 const m=b.market_move,shares=b.basis==="demat_holdings_estimate",estimate=b.basis==="market_value_plus_cash_estimate",stale=b.status==="stale";
 const label=shares?(stale?"Last shares-only change":"Shares-only change"):estimate?(stale?"Last est. value change":"Est. value change"):(stale?"Last balance change":"Balance change");
 const change=changeReading(b.change_aud,b.prior_date,m,label,b.status==="current");
 if(change.kind==="missing"&&(shares||estimate))change.basis=shares?"No comparable shares value":"No comparable estimate";
 if(desk&&change.kind==="nse"&&m.prior_date.slice(0,7)===m.current_date.slice(0,7)){
  change.period=Number(m.prior_date.slice(-2))+"–"+terseDay(m.current_date);
 }
 return showChange(change,true)
}
function brokerValue(b){
 return '<strong>'+AUD(b.value_aud)+'</strong><span class="note">'+esc(basisLabel(b))+(Number.isFinite(b.value_inr)?' · '+rawINR(b.value_inr):"")+'</span>'
}

function coverageCount(item){
 const total=item?.total_positions,done=item?.covered_positions;
 if(item?.status==="empty_verified")return "No open holdings";
 return Number.isInteger(total)&&Number.isInteger(done)?fmt(done)+"/"+fmt(total)+" matched":Number.isInteger(done)&&done>0?fmt(done)+" matched · total unknown":"Coverage unavailable";
}
function openPnlLabel(item){
 const n=item?.gain_aud;
 return '<span class="open-pnl"><strong class="'+col(n)+'">'+AUDdiff(n)+'</strong><small>'+esc(item?.capture_is_older?"Older · "+coverageCount(item):coverageCount(item))+'</small></span>';
}
function openCohortWindow(item){
 return item?.as_of_start&&item?.as_of_end?deskWindow(item.as_of_start,item.as_of_end):"No matched capture";
}
function performanceGlance(p,compact=false){
 const perf=p.performance||{},o=perf.open||{},earlier=perf.earlier_broader_open;
 const seen=Number.isFinite(o.gain_aud),timing=seen?openCohortWindow(o):"Unavailable for the aligned scope";
 const lead='<div class="performance-lead"><div class="performance-main"><span>Open-position P&amp;L (AUD)</span><strong class="'+col(o.gain_aud)+'">'+AUDdiff(o.gain_aud)+'</strong><small>'+esc(coverageCount(o))+(o.as_of_end?' · '+esc(sydneyDay(o.as_of_end)):"")+(o.cohort_status==="last_aligned"?" last aligned":"")+'</small></div>'+
 '<div class="performance-principal"><span>Deposited principal &amp; lifetime P&amp;L</span><strong>Not reconciled</strong><small>Complete funding and transfers not verified</small></div></div>';
 const truth='<p class="performance-explainer"><strong>Marked holdings are not your principal.</strong> The difference from the account estimate is not a loss or a verified cash balance.</p>';
 const earlierRow=earlier?'<p class="performance-earlier">Earlier wider coverage: <strong class="'+col(earlier.gain_aud)+'">'+AUDdiff(earlier.gain_aud)+'</strong> · '+esc(coverageCount(earlier))+' · '+esc(openCohortWindow(earlier))+' (not the latest).</p>':"";
 const facts=seen?'<dl class="performance-matched"><div><dt>Matched open cost</dt><dd>'+AUD(o.cost_aud)+'</dd></div><div><dt>Market value of same holdings</dt><dd>'+AUD(o.mark_aud)+'</dd></div><div><dt>Matched mark period</dt><dd>'+esc(timing)+'</dd></div><div><dt>Reference FX date</dt><dd>'+text(o.fx_date)+'</dd></div></dl>':
 '<p class="toolbar-meta">No verified aligned marks and cost receipts matched. Individual brokers may still have usable figures below.</p>';
 return '<section class="performance-panel'+(compact?" performance-compact":"")+'" aria-label="Open-position profit and loss and principal">'+lead+truth+
 (compact?'<details class="evidence"><summary>Matched cost, values &amp; sources</summary>'+facts+earlierRow+'<p class="toolbar-meta">Open P&amp;L uses the same captured FX on marks and average costs. It is not lifetime or year-to-date profit.</p><a class="quiet" href="#analysis/1">Open full portfolio performance report</a></details>':
 facts+earlierRow+'<p class="toolbar-meta">Average cost is not net deposits. This is open-position mark versus cost, at the same snapshot FX; it excludes FX movement since purchase and is not a total investment return.</p>')+'</section>'
}
function performanceBrokerBasis(v){
 const notes=(v.missing||[]).map(a=>'<li>'+fmt(a.count)+' · '+text(a.reason)+'</li>').join("");
 const receipts=(v.cost_receipts||[]).map(a=>'<li>Cost: '+esc(fullSydney(a))+'</li>').join("");
 return '<details class="quote-evidence"><summary>Dates and coverage</summary><p>Holding reads: '+esc(fullSydney(v.as_of))+' · FX '+text(v.fx_date)+'</p>'+
 (receipts||notes?'<ul>'+receipts+notes+'</ul>':"")+'</details>'
}
function compactPerformanceDetails(p){
 return p.performance?'<details class="evidence compact-performance-details"><summary>Open P&amp;L details</summary>'+performanceGlance(p)+'</details>':"";
}
function brokerPerformance(p, selection=""){
 const rows=(p.performance?.brokers||[]).filter(v=>!selection||selection===v.broker_key);
 if(!rows.length)return "";
 const cols=[["Broker",r=>'<a class="quiet" href="'+brokerHref(r.broker_key)+'"><strong>'+text(r.name)+'</strong></a>'],
 ["Open P&L (AUD)",openPnlLabel,"num"],["Matched cost",r=>AUD(r.cost_aud),"num"],["Matched market value",r=>AUD(r.mark_aud),"num"],["Source and gaps",performanceBrokerBasis]];
 const cards=rows.map(v=>'<article class="broker-card"><header><a href="'+brokerHref(v.broker_key)+'"><strong>'+text(v.name)+'</strong></a><small>'+esc(coverageCount(v))+'</small></header>'+
 '<div class="broker-numbers"><div><span class="mobile-metric-label">Open P&amp;L (AUD)</span><strong class="'+col(v.gain_aud)+'">'+AUDdiff(v.gain_aud)+'</strong></div>'+
 '<div><span class="mobile-metric-label">Matched cost → value</span><strong>'+AUD(v.cost_aud)+' → '+AUD(v.mark_aud)+'</strong></div></div>'+
 performanceBrokerBasis(v)+'</article>').join("");
 return sect(selection?"Open-position performance for this broker":"Unrealized P&L by broker",
 '<div class="portfolio-table">'+table(cols,rows,"Same covered holdings, translated at their dated snapshot FX")+'</div><div class="broker-cards">'+cards+'</div>'+
 '<p class="toolbar-meta">Latest independently verified broker captures. Dates can differ from the aligned portfolio above. A missing cost is not a zero gain.</p>')
}
function realizedLines(h,broker="",fy=""){
 const rows=(h.rows||[]).filter(x=>(!broker||x.broker_key===broker)&&(!fy||x.fy===fy));
 const native=r=>wholeMoney(r.amount,String(r.currency)+" ",true,r.currency==="INR"?"en-IN":"en-AU");
 const period=r=>r.period_start&&r.period_end?text(r.period_start)+' to '+text(r.period_end):"Exact statement dates not verified";
 const cols=[["Broker",r=>'<strong>'+text(r.name)+'</strong>'],["FY label",r=>text(r.fy)+'<span class="note">'+text(r.fiscal_calendar)+'</span>'],
 ["Source period",period],["Measure",r=>text(r.measure)+'<span class="note">'+text(r.completeness)+'</span>'],
 ["Original currency",r=>'<strong class="'+col(r.amount)+'">'+native(r)+'</strong>',"num"]];
 const cards=rows.map(r=>'<article class="broker-card"><header><strong>'+text(r.name)+'</strong><small>'+text(r.fy)+' · '+text(r.fiscal_calendar)+'</small></header>'+
 '<div class="broker-numbers"><div><span class="mobile-metric-label">'+text(r.measure)+'</span><strong class="'+col(r.amount)+'">'+native(r)+'</strong></div></div><footer>'+period(r)+'</footer></article>').join("");
 return rows.length?'<div class="portfolio-table">'+table(cols,rows,"Historical only. Different measures and currencies are not combined.")+'</div><div class="broker-cards">'+cards+'</div>':
 empty("No matching historical evidence","There is no verified aggregate for this selection. This does not mean zero realized profit.");
}
let performanceHistory=null, performanceFilter={broker:"",fy:""};
function performanceHistoryView(p){
 const perf=p.performance||{},h=perf.history||{},rows=h.rows||[],funding=perf.funding||{};
 performanceHistory=rows.length?h:null;
 const brokers=[...new Map(rows.map(r=>[r.broker_key,r.name]))],fys=[...new Set(rows.map(r=>r.fy))].sort().reverse();
 const options=(pairs,selected)=>pairs.map(([k,v])=>'<option value="'+esc(k)+'"'+(selected===k?' selected':'')+'>'+esc(v)+'</option>').join("");
 const filters=rows.length?'<div class="toolbar"><label class="lab">Broker<select id="pnl-history-broker" class="field">'+options([["","All brokers"],...brokers],performanceFilter.broker)+'</select></label>'+
 '<label class="lab">Financial year<select id="pnl-history-fy" class="field">'+options([["","All financial years"],...fys.map(v=>[v,v])],performanceFilter.fy)+'</select></label></div>':"";
 const notes=(h.notes||[]).map(v=>'<li>'+text(v)+'</li>').join("");
 const list=(funding.brokers||[]).map(b=>'<li><strong>'+text(b.name)+'</strong> · '+text(b.reason)+'</li>').join("");
 return sect("Historical realized and tax evidence",
 '<p class="toolbar-meta">Archived statement periods or modeled tax lots, not current-year portfolio performance. Original currencies and year conventions stay separate.</p>'+
 filters+'<div id="pnl-history-rows">'+realizedLines(h,performanceFilter.broker,performanceFilter.fy)+'</div>'+
 '<details class="evidence"><summary>Historical source and limits</summary><p>Archive file modified: '+esc(fullSydney(h.cache_file_modified_at))+'. This is not the coverage date or a new broker statement.</p><ul>'+notes+'</ul></details>')+
 sect("Principal and overall performance",
 '<div class="panel"><div class="panel-body">'+stat("Net deposited principal","Not reconciled")+stat("Lifetime portfolio profit/loss","Not reconciled")+stat("Financial year-to-date portfolio profit/loss","Not reconciled")+
 '<details class="evidence"><summary>Missing funding evidence by broker</summary><ul>'+list+'</ul></details></div></div>');
}
function bindPerformanceHistory(){
 const broker=$("pnl-history-broker"),fy=$("pnl-history-fy"),dest=$("pnl-history-rows");
 if(!broker||!fy||!dest||!performanceHistory)return;
 const show=()=>{performanceFilter={broker:broker.value,fy:fy.value};dest.innerHTML=realizedLines(performanceHistory,broker.value,fy.value)};
 broker.addEventListener("change",show);fy.addEventListener("change",show);
}
function positionOpen(r){
 const a=r.open_position_pnl||{};return Number.isFinite(a.gain_aud)?'<strong class="'+col(a.gain_aud)+'">'+AUDdiff(a.gain_aud)+'</strong><span class="note">'+pct(a.gain_pct)+' · matched cost</span>':
 '<span class="note">'+text(a.reason||"No verified open-position P&L")+'</span>';
}
function compactAccounts(p,showOpen=false,alignValues=false,assembled=null){
 const latest=(p.brokers||[]).filter(b=>PORT_KEYS.has(b.key)),g=p.aggregate||{};
 const aligned=alignValues?alignedDisplay(p):null;
 const byKey=new Map(latest.map(b=>[b.key,b]));
 const acc=aligned?aligned.rows.map(a=>byKey.get(a.key)||{key:a.key,name:a.name}):latest;
 if(!acc.length)return empty("Portfolio coverage unavailable","No saved broker values could be verified.");
 const short={demat_holdings_estimate:"Holdings only",broker_reported_net_liquidation:"Net liquidation",
              broker_reported_total_assets:"Account value",market_value_plus_cash_estimate:"Cash + securities est."};
 const openByKey=new Map((p.performance?.brokers||[]).map(b=>[b.broker_key,b]));
 const show=showOpen&&openByKey.size>0;
 const rows=acc.map(b=>{
  const captured=b.status==="current",isMoomoo=b.basis==="broker_reported_total_assets"&&(b.key==="moomoo_au"||b.key==="moomoo_sg");
  const a=aligned?.byKey.get(b.key);
  const basisShort={broker_net_liquidation:"Net liquidation",broker_net_assets:"Net assets",local_securities_plus_cash_estimate:"Securities + cash est.",demat_shares_only:"Shares only",other_reported_account_value:"Saved estimate"};
  const sub=a?(basisShort[a.measure]||"Unverified basis"):captured?(isMoomoo?"Net assets":short[b.basis]||basisLabel(b)):(PAIR_LABELS[b.status]||"Unavailable");
  return '<tr data-account="'+esc(b.key)+'" data-broker="'+esc(b.key)+'"'+(b.key==="angelone"?' class="angel-row"':'')+'><td><a class="quiet" href="'+brokerHref(b.key)+'"><strong>'+text(b.name)+'</strong></a><small>'+esc(sub)+'</small></td>'+
    '<td class="glance-value"><strong>'+AUD(a?a.shown:b.value_aud)+'</strong></td><td class="move-cell">'+brokerDiff(b,true)+'</td>'+(show?'<td class="open-cell">'+openPnlLabel(openByKey.get(b.key))+(Number.isFinite(openByKey.get(b.key)?.cost_aud)?'<small class="cost-note">Cost '+AUD(openByKey.get(b.key).cost_aud)+'</small>':"")+'</td>':"")+'</tr>'
 }).join("");
 const accounts=acc.map(b=>'<li><strong>'+text(b.name)+'</strong>: '+esc(basisLabel(b))+' · '+captureLabel(b.as_of)+(Number.isFinite(b.value_inr)?' · '+rawINR(b.value_inr):"")+'</li>').join("");
 const signal=g.estimate_status==="last_aligned"?"Showing last aligned five-broker totals.":Number.isFinite(g.estimate_change_aud)?"Balance changes may include cash flows and FX.":"Five-broker change not yet comparable.";
 return '<section class="desk-brokers" aria-label="Broker values and changes"><div class="portfolio-section-head"><h2>Broker values</h2><div class="actions">'+anchor("holdings","View holdings")+'<a class="quiet desk-export" href="/portfolio/export" download>Export</a></div></div>'+
 '<div class="panel glance-table'+(show?" with-open-pnl":"")+'"><table class="data-table"><thead><tr><th>Broker</th><th>'+(aligned?"In total (AUD)":alignValues?"Latest value":"Value (AUD)")+'</th><th>'+(show?"Latest move":"Latest change (AUD)")+'</th>'+(show?'<th>Open P&amp;L</th>':"")+'</tr></thead><tbody>'+rows+'</tbody>'+(aligned?'<tfoot><tr><th scope="row">5-account total</th><td><strong>'+AUD(g.estimate_aud)+'</strong></td><td colspan="'+(show?2:1)+'">AUD estimate</td></tr></tfoot>':"")+'</table></div>'+
 (alignValues?'<div class="desk-foot"><p class="toolbar-meta desk-method">'+esc(aligned?deskWindow(aligned.start,aligned.end):"No aligned total")+' · Moves and P&amp;L use latest broker reads.</p>'+
 compactValuationDetails(p,aligned,assembled)+'</div>':'<div class="desk-foot"><p class="toolbar-meta desk-method">'+esc(signal)+'</p><details class="evidence desk-sources"><summary>Capture times &amp; valuation</summary>'+
 (show?'<p>Open P&amp;L is the matched holding mark versus cost at dated FX, independently by broker. The move column uses balance changes or the separately labeled NSE price move.</p>':"")+
 valuationFacts(p)+(g.estimate_status==="last_aligned"&&Number.isFinite(g.estimate_change_aud)?'<p>Last aligned five-broker balance change: '+AUDdiff(g.estimate_change_aud)+' vs '+text(terseDay(g.estimate_prior_date))+'.</p>':"")+'<ul>'+accounts+'</ul><p>NSE price moves are not included in the balance-change total. Amounts are rounded on screen; exports keep exact data. Zerodha excluded.</p></details></div>')+'</section>'
}
function accountGrid(p,selection="",showRefresh=true){
 const all=(p.brokers||[]).filter(b=>PORT_KEYS.has(b.key)),rows=all.filter(b=>!selection||b.key===selection);
 if(!all.length)return empty("Portfolio coverage unavailable","Check the saved broker sources. No empty or missing balance is counted as zero.");
 const safe=rows.map(b=>'<tr data-account="'+esc(b.key)+'"><td><a class="quiet" href="'+brokerHref(b.key)+'"><strong>'+text(b.name)+'</strong></a><span class="note">'+esc(PAIR_LABELS[b.status]||b.status||"Unknown")+' · '+captureLabel(b.as_of)+'</span></td><td>'+brokerValue(b)+'</td><td class="move-cell">'+brokerDiff(b)+'</td><td>'+fmt(b.holding_count)+' <span class="note">'+(b.marked_count==null?"Marks unavailable":fmt(b.marked_count)+" priced")+'</span></td><td>'+riskInline(b)+'</td></tr>').join("");
 const cards=rows.map(b=>'<article class="broker-card" data-broker="'+esc(b.key)+'"><header><a href="'+brokerHref(b.key)+'"><strong>'+text(b.name)+'</strong></a><small>'+esc(PAIR_LABELS[b.status]||b.status||"Unknown")+'</small></header><div class="broker-numbers"><div><span class="mobile-metric-label">Value (AUD)</span>'+brokerValue(b)+'</div><div><span class="mobile-metric-label">Latest change (AUD)</span>'+brokerDiff(b)+'</div></div><footer>'+captureLabel(b.as_of)+' · '+fmt(b.holding_count)+' holdings · '+esc(riskLabel(b.risk))+'</footer></article>').join("");
 const hasAng=rows.some(b=>b.key==="angelone"),info=p.refresh||{},rd=Date.parse(info.next_capture_at),cool=Number.isFinite(rd)&&rd>Date.now();
 let right='<div class="actions">'+(showRefresh&&hasAng?refreshBtn():"")+'<a class="quiet" href="/portfolio/export" download>Export evidence</a></div>';
 return '<div class="portfolio-section-head"><h2>Broker values &amp; movement</h2>'+right+'</div>'+
 '<div class="portfolio-table panel"><div class="table-wrap"><table class="data-table" aria-label="Broker values and latest changes"><thead><tr><th>Broker / observation</th><th>Value (AUD)</th><th>Latest change (AUD)</th><th>Holdings</th><th>Sell evidence</th></tr></thead><tbody>'+safe+'</tbody></table></div></div>'+
 '<div class="broker-cards">'+cards+'</div><p class="toolbar-meta">Capture times differ by broker. Angel One is Demat only; Webull can be market value plus cash. NSE price moves are separate from balance changes and never included in the balance-change total. Whole amounts shown; exports keep cents. Zerodha excluded.</p>'+
 (angelMessage&&hasAng?notice(angelMessage,angelMessage.startsWith('Saved')?'normal':'warning'):"")+
 (hasAng&&info.last_attempt_status&&!["saved","saved_partial","running"].includes(info.last_attempt_status)?notice("Last Angel One refresh did not replace the dated receipt. "+(info.last_attempt_message||""),"warning"):"")+
 (hasAng&&cool?'<p class="toolbar-meta">Next Angel One refresh: '+when(info.next_capture_at)+'. Browsing only reads saved data.</p>':"")
}
function movers(p){
 const m=p.top_up||[],d=p.top_down||[],series=[...m,...d];
 const scope=(p.comparison_brokers||[]).length?(p.comparison_brokers||[]).map(k=>(p.brokers||[]).find(b=>b.key===k)?.name||k).join(", "):"No verified comparable portfolio snapshots";
 const body=series.length?'<div class="cards-row">'+series.map(r=>'<article class="strategy-card"><p class="kicker">'+text(r.currency)+' / '+text(r.market||"MARK")+'</p><h3>'+text(r.symbol)+'</h3><div class="profit '+col(r.change_aud)+'">'+AUDdiff(r.change_aud)+'</div><p class="desc">'+text((r.brokers||[]).join(", ")||r.broker)+'</p></article>').join("")+'</div>':empty("No comparable position changes","Need earlier matching securities, quantities and marks to attribute a holding move.");
 return sect("Biggest matched holding moves",body+
 '<p class="toolbar-meta">'+fmt(p.comparable_positions)+' matched · '+fmt(p.excluded_positions)+' unmatched or without prior marks. Scope: '+esc(scope)+'. Original broker marks, revalued using latest reference FX. NSE price-only context stays out of these rankings.</p>',"Fixed-quantity stored marks")
}
function riskOverview(p){
 const r=p.risk||{},angel=r.angel||{};
 return '<div class="panel"><div class="panel-body">'+
 stat("Original guarded positions",fmt(r.original_guarded_positions)+(r.source_at?' · '+captureLabel(r.source_at):""))+
 stat("Guarded evidence gaps",fmt(r.original_guarded_gap_count))+
 stat("Angel One holdings / original stop analysis",fmt(angel.holdings_checked)+" / "+fmt(angel.engine_positions))+
 (angel.reason?'<p class="inline-details">'+text(angel.reason)+'</p>':"")+
 '<p class="inline-details">A saved engine level is a diagnostic, not an armed stop or an execution instruction.</p></div></div>'
}
function positionFilters(p,sell){
 const opts=(p.brokers||[]).filter(b=>PORT_KEYS.has(b.key)).map(b=>'<option value="'+esc(b.key)+'"'+(form.broker===b.key?' selected':'')+'>'+text(b.name)+'</option>').join("");
 return '<div class="toolbar"><label class="lab">Search symbol or broker<input class="field search" id="q" type="search" value="'+esc(form.q)+'" placeholder="e.g. METU, HKD, Angel One"></label>'+
 '<label class="lab">Broker<select class="field" id="broker"><option value="">All five</option>'+opts+'</select></label>'+
 (sell?'<label class="lab">Risk evidence<select class="field" id="status">'+[["","All states"],["review_only","Guarded review"],["data_gap","Evidence gap"],["not_covered","No matched guard"]].map(([k,v])=>'<option value="'+k+'"'+(form.status===k?' selected':'')+'>'+v+'</option>').join("")+'</select></label>':"")+
 '<label class="lab">Sort by<select class="field" id="hold-sort">'+[["value","Largest AUD holding"],["move","Biggest matched AUD move"],["open","Biggest open P&L"],["name","Ticker"]].map(([k,v])=>'<option value="'+k+'"'+((form.sort||"value")===k?' selected':'')+'>'+v+'</option>').join("")+'</select></label>'+
 '<div class="actions"><button id="apply" class="tiny-action">Search</button><button id="clear" class="tiny-action">Clear</button></div></div>'
}
function positionChange(r){
 return showChange(changeReading(r.mark_change_aud,r.prior_date,r.market_move,"Stored mark change"),true)
}
function markValue(r,value=r.current_price,exact=false){
 if(!Number.isFinite(value))return "—";
 const unit=String(r.currency||"").replace(/[^A-Z]/g,"");
 return exact?esc(unit+" "+value.toLocaleString(unit==="INR"?"en-IN":"en-AU",{maximumFractionDigits:20})):wholeMoney(value,esc(unit+" "));
}
function quoteEvidence(r){
 const x=[["Exact broker mark (per unit)",r.current_price],["Exact broker cost (per unit)",r.entry_price],
          ["Exact diagnostic level (not armed)",r.risk?.stop]].filter(([_,v])=>Number.isFinite(v));
 return x.length?'<details class="quote-evidence"><summary>Exact unit quotes</summary><dl>'+x.map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+markValue(r,v,true)+'</dd></div>').join("")+'</dl></details>':""
}
function unitQuote(r,v){return Number.isFinite(v)?esc((r.currency||"")+" "+v.toLocaleString("en-AU",{minimumFractionDigits:2,maximumFractionDigits:4})):"—";}
function openQuote(r){return r.open_position_pnl?.status==="verified"?unitQuote(r,r.entry_price):"—";}
function positionMetrics(r,sell){
 const review=r.risk||{};
 return '<details class="stock-sheet"><summary class="position-summary"><span><b>'+text(r.symbol)+'</b><small>'+text(r.broker)+' · '+text(r.currency)+'</small></span><span class="position-value"><small>Value (AUD)</small><b>'+AUD(r.market_value_aud)+'</b></span><span class="position-latest"><small>Latest change</small>'+positionChange(r)+'</span><span class="position-inline-cost"><span>Open '+openQuote(r)+'</span><span>Now '+unitQuote(r,r.current_price)+'</span><span>Unrealized '+positionOpen(r)+'</span></span></summary>'+
 '<dl>'+[ ["Units",fmt(r.shares,Number.isInteger(r.shares)?0:4)],["Current price",unitQuote(r,r.current_price)],["Open / average cost price",openQuote(r)],
 ["Open P&L (AUD)",positionOpen(r)],["Cost receipt",captureLabel(r.open_position_pnl?.cost_as_of)],
 ["Source time",captureLabel(r.as_of)],["Risk coverage",text(riskLabel(review))],
 ["Guard input time",captureLabel(review.as_of)],["Diagnostic level (not armed)",markValue(r,review.stop ?? null)],
 ["Historical 14-day ATR",review.historical_atr_inr!=null?rawINR(review.historical_atr_inr)+' · '+text(review.research_at):"—"] ].map(([k,v])=>'<div><dt>'+k+'</dt><dd>'+v+'</dd></div>').join("")+'</dl>'+
 '<p>'+text(review.cause)+'</p>'+quoteEvidence(r)+'</details>'
}
function positionsBlock(p,sell){
 const query=(form.q||"").toLowerCase(),test=r=>[r.symbol,r.source_symbol,r.broker,r.currency,r.exchange,r.risk?.cause].some(v=>String(v||"").toLowerCase().includes(query));
 const all=p.positions||[],rows=all.filter(r=>(!form.broker||r.broker_key===form.broker)&&(!query||test(r))&&(!sell||!form.status||r.risk?.status===form.status));
 const sk=form.sort||"value",mag=n=>Number.isFinite(n)?Math.abs(n):-Infinity,
 by=r=>mag(sk==="move"?r.mark_change_aud:sk==="open"?r.open_position_pnl?.gain_aud:r.market_value_aud);
 rows.sort((a,b)=>sk==="name"?String(a.symbol).localeCompare(String(b.symbol)):((by(b)-by(a))||String(a.symbol).localeCompare(String(b.symbol))));
 const cols=[["Holding",r=>'<strong>'+text(r.symbol)+'</strong><span class="note">'+text(r.broker)+' · '+text(r.currency)+'</span>'],
 ["Units",r=>fmt(r.shares,Number.isInteger(r.shares)?0:4),"num"],["Market value",r=>'<strong>'+AUD(r.market_value_aud)+'</strong>',"num"],["Open price",r=>openQuote(r),"num"],["Current price",r=>unitQuote(r,r.current_price),"num"],
 ["Latest change (AUD)",positionChange,"move-cell"],["Open P&L (AUD)",positionOpen,"num"],
 ["Risk evidence",r=>'<strong>'+esc(riskLabel(r.risk))+'</strong><span class="note">'+text(r.risk?.cause)+'</span>'+(r.risk?.historical_atr_inr!=null?'<span class="note">Historical ATR '+rawINR(r.risk.historical_atr_inr)+' · '+text(r.risk.research_at)+'</span>':"")],
 ["Observation",r=>captureLabel(r.as_of)+quoteEvidence(r)]];
 if(sell)cols.splice(8,0,["Guard level",r=>r.risk?.stop!=null?markValue(r,r.risk.stop)+'<span class="note">Rounded diagnostic · '+captureLabel(r.risk.as_of)+'</span>':"—"]);
 return sect(sell?"Position evidence & risk":"Position evidence",positionFilters(p,sell)+
 '<div class="positions-table">'+table(cols,rows,"Whole values shown. Open Exact unit quotes or export evidence for unrounded prices and diagnostics.")+'</div>'+
 '<div class="broker-cards">'+(rows.length?rows.map(r=>positionMetrics(r,sell)).join(""):empty("No matching holdings","Clear the filters or check the available capture dates."))+'</div>',
 fmt(rows.length)+" of "+fmt(all.length)+" captured rows")
}
function marketEvidence(p){
 const a=(p.brokers||[]).find(x=>x.key==="angelone"), m=a?.market_move||{};
 if(!nsePeriod(m)||!Number.isFinite(m.change_aud))return "";
 const urls=(m.source_urls||[]).filter(x=>typeof x==="string"&&/^https:\/\/archives\.nseindia\.com\/content\/cm\/BhavCopy_NSE_CM_[A-Za-z0-9_.]+\.zip$/.test(x));
 return '<details class="evidence"><summary>Angel One’s NSE price-only evidence</summary><p>'+esc(m.note||"Official closes applied to current quantities only; there is no earlier broker capture.")+'</p>'+
 '<p>'+text(m.prior_date)+' → '+text(m.current_date)+' · '+AUDdiff(m.change_aud)+' · '+text(m.fx_date||a.fx_date)+' reference FX.</p>'+
 (m.holdings_as_of&&m.holdings_as_of!==m.as_of?'<p>The original receipt is unchanged. Latest matching Angel One holdings: '+captureLabel(m.holdings_as_of)+'.</p>':"")+
 (urls.length?'<div class="actions">'+urls.map((u,i)=>'<a class="quiet" href="'+esc(u)+'" rel="noopener noreferrer" target="_blank">Official NSE receipt '+(i+1)+'</a>').join("")+'</div>':"")+'</details>'
}
function portfolioLens(p,sell){
 const notes=(p.notes||[]).map(x=>'<li>'+text(x)+'</li>').join("");
 return (sell?'<div class="actions">'+button("15")+anchor("runs","My saved reports")+'</div>':'')+
 compactPortfolioSummary(p)+(!form.broker?compactAccounts(p,true,true)+compactPerformanceDetails(p):"")+ (form.broker||sell?accountGrid(p,form.broker):'<details class="evidence"><summary>Broker refresh &amp; source details</summary>'+accountGrid(p,form.broker)+'</details>')+ (form.broker?brokerPerformance(p,form.broker):"")+positionsBlock(p,sell)+
 (sell?sect("Guarded engine coverage",riskOverview(p),"No order activity"):"")+
 ((!form.broker||form.broker==="angelone")?marketEvidence(p):"")+
 '<details class="evidence"><summary>Capture times &amp; valuation</summary>'+valuationFacts(p)+(notes?'<ul>'+notes+'</ul>':'')+'</details>' 
}
function savedMove(v){
 if(typeof v!=="string"||!v.includes(" · "))return text(v);
 const i=v.indexOf(" · "), amount=v.slice(0,i), basis=v.slice(i+3);
 return '<span class="market-change '+(basis.startsWith("NSE")?"nse":"balance")+'"><strong class="'+(amount.startsWith("−")?"color-red":amount.startsWith("+")?"color-green":"")+'">'+text(amount)+'</strong><small>'+text(basis)+'</small></span>';
}
function savedPortfolioEvidence(part){
 const cr=part.columns||[],rr=part.rows||[],ci=cr.indexOf("Latest change (AUD)"),vi=cr.findIndex(k=>k==="AUD value"||k==="Marked AUD");
 const lines=(r)=>cr.map((k,i)=>[k,i]).filter(([_,i])=>![0,vi,ci].includes(i));
 const body=(ci>=0&&vi>=0)?'<div class="positions-table">'+table(cr.map((k,i)=>[k,r=>i===ci?savedMove(r[i]):text(r[i])]),rr,part.source_kind||"Saved portfolio evidence")+'</div>'+
 '<div class="broker-cards">'+rr.map(r=>'<article class="broker-card saved-broker-card"><header><strong>'+text(r[0])+'</strong></header><div class="broker-numbers"><div><span class="mobile-metric-label">Value (AUD)</span><strong>'+text(r[vi])+'</strong></div><div><span class="mobile-metric-label">Latest change (AUD)</span>'+savedMove(r[ci])+'</div></div>'+
 '<details class="quote-evidence appendix-details"><summary>Details</summary><dl>'+lines(r).map(([k,i])=>'<div><dt>'+text(k)+'</dt><dd>'+text(r[i])+'</dd></div>').join("")+'</dl></details></article>').join("")+'</div>':table(cr.map((k,i)=>[k,r=>text(r[i])]),rr,part.source_kind||"Saved portfolio evidence");
 return '<section class="angel-appendix"><div class="section-header"><h2>'+text(part.title)+'</h2>'+tag(PAIR_LABELS[part.status]||part.status)+'</div><p class="result-intro">'+text(part.summary)+'</p>'+
 src("Captured evidence",part.source_at)+'<div class="metrics-strip">'+(part.metrics||[]).map(x=>metric(x.label,x.label==="Latest change (AUD)"?savedMove(x.value):text(x.value))).join("")+'</div>'+
 (rr.length?body:"")+
 '<details class="evidence"><summary>Source and limitations</summary><ul>'+(part.notes||[]).map(x=>'<li>'+text(x)+'</li>').join("")+'</ul></details></section>'
}

function moomooOrderWatchView(w){
 const states={WORKING:"Working",QUEUED:"Queued — not working",SUBMITTING:"Submitting",MISSING:"Not returned — check broker",ORDER_CHANGED_OR_DUPLICATE:"Order changed / duplicate",TERMS_CHANGED:"Terms changed",POSITION_OR_FILL_CHANGED:"Position / fill changed",FILLED:"Filled",NOT_WORKING:"Not working",EXPIRY_REVIEW:"Expiry review",STATUS_UNVERIFIED:"Unverified",POSITION_AMBIGUOUS:"Position ambiguous",MIGRATED_TO_FIXED:"Replaced by fixed STOP"};
 const labels={WAIT_FOR_FRESH_ATR:"Waiting for current ATR",WAIT_FOR_WORKING_ORDER:"Wait for working order",KEEP_EXISTING:"Keep current trail",TIGHTEN_REVIEW_ONLY:"Tighter candidate — review only"};
 if(!w||w.status!=="verified")return '<section class="panel"><h3>Broker order status</h3><p>'+text(w?.status==="stale"?"Status stale — protection not verified":"Awaiting a fresh broker order check")+'</p></section>';
 const rows=Array.isArray(w.rows)?w.rows:[],proposals=Array.isArray(w.adjustments)?w.adjustments:[];
 const pct=x=>Number.isFinite(x)?fmt(x,2)+"%":"—";
 return '<section class="panel"><div class="section-header"><h2>Native Moomoo protection</h2>'+tag("Read-only monitor")+'</div>'+
 '<p class="toolbar-meta">Broker check: '+text(fullSydney(w.checked_at))+' · every '+fmt(w.interval_minutes)+' min · Native trailing-percent auto amendments disabled · NVDA/LRCX fixed-price workers shown below</p>'+
 '<div class="scroll" tabindex="0" role="region" aria-label="Native Moomoo status table"><table><thead><tr><th>Stock</th><th>Shares</th><th>Current trail</th><th>Broker status</th><th>Expiry</th><th>ATR review</th></tr></thead><tbody>'+
 ["NVDA","SMCI","LRCX"].map(s=>{
 const r=rows.filter(x=>x.symbol===s),a=proposals.filter(x=>x.symbol===s);if(r.length!==1)return '<tr><td>'+s+'</td><td colspan="5">Unverified</td></tr>';
 const x=r[0],p=a.length===1?a[0]:{},expiry=x.expiry_date?text(x.expiry_date)+(Number.isFinite(x.days_to_expiry)?" · "+fmt(x.days_to_expiry)+"d":""):"—";
 return '<tr><td><b>'+s+'</b></td><td>'+text(x.held??"—")+' / '+text(x.approved_qty??"—")+'</td><td>'+pct(x.broker_pct)+'</td><td>'+tag(states[x.status]||"Unverified")+'</td><td>'+expiry+'<small class="move-basis">'+text(x.expiry_basis||"")+'</small></td><td>'+pct(p.candidate_pct)+'<small class="move-basis">'+text(labels[p.decision]||"No review")+'</small></td></tr>'
 }).join("")+'</tbody></table></div><p class="toolbar-meta">A tighter native trailing percentage is review-only. Separate NVDA/LRCX fixed-stop workers are able to update real orders.</p></section>';
}

function fixedStopAutoView(d){
 const broker=d?.broker_orders||{},verified=broker.status==="verified",seen=verified?broker.fixed_observations||{}:{};
 const usd=v=>Number.isFinite(v)?"US$"+fmt(v,2):"—";
 const liveMap={NVDA:d?.nvda_live_executor,LRCX:d?.lrcx_live_executor,SMCI:d?.smci_live_executor};
 const brokerLabel={FIXED_STOP_QUEUED:"Broker queued — not working",FIXED_STOP_SUBMITTED:"Broker submitted",NATIVE_TRAIL_RETAINED:"Native trailing still retained",NO_OPEN_ORDER:"No open order",MULTIPLE_OPEN_ORDERS:"Multiple orders — review",FIXED_STOP_TERMS_REVIEW:"Terms mismatch — review"};
 return '<section class="panel"><div class="section-header"><h2>Automatic live fixed stops</h2>'+tag("Broker-verified health")+'</div>'+
 '<p class="toolbar-meta">Completed-session ATR × 1.5. Update every 15 minutes only for a higher valid stop. Trading status comes from the broker; queued does not mean working.</p>'+
 '<div class="scroll" tabindex="0" role="region" aria-label="Fixed-stop status table"><table><thead><tr><th>Stock</th><th>Shares</th><th>Fixed stop</th><th>Broker status</th><th>Automatic updates</th><th>Last check</th></tr></thead><tbody>'+
 ["NVDA","LRCX","SMCI"].map(symbol=>{
  const w=liveMap[symbol],o=seen[symbol],running=Boolean(w?.live_enabled),brokerValid=o?.status==="FIXED_STOP_QUEUED"||o?.status==="FIXED_STOP_SUBMITTED";
  const updateStatus=running&&!brokerValid?"Review: broker not verified":running?"Running":w?.phase==="FIXED"?"Updater needs attention":"Not enabled";
  return '<tr><td><b>'+symbol+'</b></td><td>'+text(brokerValid?o.qty:"—")+'</td><td>'+usd(brokerValid?o.stop_usd:null)+'</td><td>'+text(verified?(brokerLabel[o?.status]||o?.status||"Unverified"):"Fresh broker status unavailable")+'</td><td>'+tag(updateStatus)+'</td><td>'+text(w?.checked_at?fullSydney(w.checked_at):"—")+'</td></tr>'
 }).join("")+'</tbody></table></div>'+
 '<p class="toolbar-meta">SMCI: '+text(verified?(seen.SMCI?.status==="NATIVE_TRAIL_RETAINED"?"Original native trailing order retained; automatic fixed-price execution not enabled":(seen.SMCI?.status||"Broker status unverified")):"Broker status awaiting fresh check")+'.</p></section>';
}

function fixedStopShadowView(d,broker,live){
 const x=d?.latest, usd=v=>Number.isFinite(v)?"US$"+fmt(v,2):"—";
 const actual=broker?.status==="verified"?broker.fixed_live_observation:null;
 const liveStates={NATIVE_TRAIL_RETAINED:"Native trailing order still present",FIXED_STOP_QUEUED:"Fixed stop registered / queued",FIXED_STOP_SUBMITTED:"Fixed stop submitted",FIXED_STOP_STATUS_REVIEW:"Fixed stop status requires review",FIXED_STOP_TERMS_REVIEW:"Fixed stop terms require review",NO_OPEN_ORDER:"No open order returned",MULTIPLE_OPEN_ORDERS:"Multiple open orders — review",OTHER_ORDER_REVIEW:"Other order type — review",POSITION_UNVERIFIED:"Position not verified",UNVERIFIED:"Not verified"};
 const execution=live?.live_enabled?"Automatic live LRCX amendments running":live?.phase==="FIXED"?"Live LRCX order installed; updater status needs attention":"Live LRCX execution not enabled";
 const observed='<p><b>'+text(execution)+'</b> · '+text(live?.last_cycle_status||"No worker heartbeat")+(live?.checked_at?' · '+text(fullSydney(live.checked_at)):'')+'</p><div class="metrics-strip">' +metric("Live broker stop",usd(actual?.stop_usd),text(liveStates[actual?.status]||"Awaiting verified broker check"))+metric("Live order status",text(actual?.broker_status||"—"),"Read-only · no order amendment")+'</div>';
 const states={waiting:"Waiting for current completed US session",current:"Current",waiting_next_session:"Awaiting fresh US session",review:"Review required",unavailable:"Unavailable"};
 const decisions={INITIALIZED:"Initialized",TIGHTENED:"Raised stop",RETAINED:"Retained stop",CLOSE_BREACH_REVIEW:"Daily close breached prior stop — review",DATA_GAP_REVIEW:"Missing session — review"};
 return '<section class="panel"><div class="section-header"><h2>LRCX · fixed-price ATR trial</h2>'+tag("Shadow only")+'</div>'+
 '<p class="toolbar-meta">'+text(states[d?.status]||"Waiting")+' · No simulated fills</p>'+observed+
 (x?'<div class="metrics-strip">'+metric("Retained stop",usd(x.stop_usd),"US session "+text(x.session))+metric("New candidate",usd(x.candidate_usd),text(decisions[x.decision]||"Review"))+metric("ATR × 1.5",usd(x.distance_usd),"Close "+usd(x.close_usd))+'</div>':'')+
 '<p>Daily close − 1.5 × ATR(14); never lower the simulated stop. Uses adjusted daily candles. Daily-close breach check only, not intraday execution. Shadow-only calculation does not change any broker order.</p>'+
 (Array.isArray(d?.history)&&d.history.length?'<div class="scroll" tabindex="0" role="region" aria-label="Fixed-price calculation history table"><table><thead><tr><th>US session</th><th>Close</th><th>Candidate</th><th>Retained stop</th><th>Decision</th></tr></thead><tbody>'+d.history.slice().reverse().map(r=>'<tr><td>'+text(r.session)+'</td><td>'+usd(r.close_usd)+'</td><td>'+usd(r.candidate_usd)+'</td><td>'+usd(r.stop_usd)+'</td><td>'+text(decisions[r.decision]||"Review")+'</td></tr>').join("")+'</tbody></table></div>':'')+'</section>';
}

function genericMoomooView(g){
 const rows=Array.isArray(g?.positions)?g.positions:[],accounts=Array.isArray(g?.accounts)?g.accounts:[],counts=g?.counts||{};
 const money=v=>Number.isFinite(v)?"US$"+fmt(v,2):"—";
 const labels={NEEDS_ENROLMENT:"Reference ready · not enrolled",LEGACY_LIVE_MANAGED:"Separate live service",EXISTING_ORDER_REVIEW:"Existing order · review",MULTIPLE_ORDERS_REVIEW:"Multiple orders · review",ATR_DATA_BLOCKED:"US candle proof unavailable",MARKET_DATA_BLOCKED:"Market-data permission missing",POSITION_QUANTITY_REVIEW:"Sellable quantity review",RECENT_CANCEL_REVIEW:"Recently cancelled stop · review",UNSUPPORTED_POSITION:"Unsupported position"};
 const tally=rows.filter(r=>r.status==="NEEDS_ENROLMENT").length;
 const verified=rows.filter(r=>Number.isFinite(r.reference_stop_usd)).length;
 const urgent=rows.filter(r=>["RECENT_CANCEL_REVIEW","MULTIPLE_ORDERS_REVIEW"].includes(r.status));
 const group=account=>{
  const found=rows.filter(r=>r.account===account.key),ready=found.filter(r=>r.session&&Number.isFinite(r.reference_stop_usd)).length;
  return '<details class="panel" open><summary><b>'+text(account.key.replace(":"," · "))+'</b> · '+fmt(found.length)+' holdings · '+fmt(ready)+' US ATR references</summary>'+
   '<div class="scroll" tabindex="0" role="region" aria-label="Account holdings and coverage table"><table><thead><tr><th>Stock</th><th>Shares</th><th>Verified session</th><th>ATR(14)</th><th>ATR candidate</th><th>Retained shadow stop</th><th>Current broker stop</th><th>Coverage</th></tr></thead><tbody>'+
   found.map(r=>'<tr><td><b>'+text(r.symbol)+'</b></td><td>'+fmt(r.shares,2)+'</td><td>'+text(r.session||"—")+'</td><td>'+money(r.atr14_usd)+'</td><td>'+money(r.reference_stop_usd)+'</td><td>'+money(r.shadow_stop_usd)+'<small class="move-basis">'+text(r.shadow_decision||"")+'</small></td><td>'+money(r.broker_stop_usd)+'</td><td>'+text(labels[r.status]||r.status||"Unverified")+(r.order_count?' <small class="move-basis">'+fmt(r.order_count)+' broker order(s)</small>':"")+'</td></tr>').join('')+
   '</tbody></table></div></details>';
 };
 return '<section class="panel"><div class="section-header"><h2>Moomoo Australia · automatic discovery</h2>'+tag(g?.status==="verified"?"Broker scan current":g?.status==="partial"?"Partially verified":"Read-only snapshot unavailable")+'</div>'+
 '<p class="toolbar-meta">Moomoo AU OpenD only · every 15 minutes · one verified ATR calculation per completed US session. References are not sell orders.</p>'+
 (urgent.length?'<p><strong>Broker order review:</strong> '+urgent.map(r=>text(r.account+" "+r.symbol+" — "+(labels[r.status]||r.status))).join("; ")+'. Verify the actual open order in Moomoo; no new order was placed.</p>':"")+
 '<div class="metrics-strip">'+metric("Discovered holdings",fmt(g?.holdings||0),"Moomoo AU only")+metric("Verified US ATR",fmt(verified),"Calculated reference only")+metric("Need enrolment",fmt(tally),"No first live orders created")+metric("Existing separate workers",fmt(rows.filter(r=>r.status==="LEGACY_LIVE_MANAGED").length),"NVDA/LRCX remain separate")+metric("Non-US data blocked",fmt(counts.MARKET_DATA_BLOCKED||0),"AU-listed quote limitations")+'</div>'+
 (g?.checked_at?'<p class="toolbar-meta">Broker snapshot: '+text(fullSydney(g.checked_at))+'</p>':'')+
 (g?.errors?.length?'<p class="toolbar-meta">Connector verification issue: '+text(g.errors.join("; "))+'</p>':'')+
 accounts.map(group).join('')+
 '<p class="toolbar-meta">No generic trading writes are enabled. New holdings are detected but require validated instrument rules and enrollment before live protection. Broker STOP orders may be queued and are not guaranteed fills.</p></section>';
}

function moomooTrailView(d){return StockAU.atr(d);}

function protectionView(d){
 const rows=d.rows||[],ready=d.paper_status==="PAPER_READ_ONLY_VERIFIED",live=d.live_status==="LIVE_READ_ONLY_VERIFIED";
 const dollars=n=>Number.isFinite(n)?"US$"+fmt(n,2):"—";
 const status=d.gateway_socket_reachable?"Socket reachable; authentication needs verification":d.gateway_installed?"Installed · waiting for login":"Installation not found";
 const top='<div class="metrics-strip">'+metric("Requested positions",fmt(rows.length),"PLTR · IBKR · AVGO")+metric("Live order submission","Disabled","Drafts only; no automatic sells")+metric("Gateway",live?"Live read verified":ready?"Paper connected":d.gateway_installed?"Installed":"Unavailable",live?"Account verified · no trading writes":ready?"Read-only verified":status)+metric("Working orders",""+(d.working_orders_at_capture===null?"—":fmt(d.working_orders_at_capture)),"At saved connector capture")+'</div>';
 return notice(d.execution_gate==="BROKER_READ_ONLY"?"IBKR blocked order preview (321): Gateway API is read-only. No protective orders were placed.":live?"Live account matched; no current executable quote is verified. Trailing stops remain drafts.":ready?"Paper account read-only connection verified. Real orders are not enabled.":"Paper login/API verification required. No protective orders submitted by the site.","warning")+top+src("IBKR account order/position snapshot",d.captured_at)+
 sect("Trailing stop drafts (not orders)",'<div class="quick-grid">'+rows.map(r=>{
  const a=r.draft||{},gap=r.status!=="DRAFT_ONLY";
  return '<article class="brief-card"><div class="section-header"><h2>'+text(r.symbol)+'</h2>'+tag(r.status)+'</div>'+
   '<div class="metrics-strip">'+metric("Shares",fmt(a.quantity),"Long holding at capture")+metric("Account mark",dollars(r.mark),"Captured USD")+metric("Trailing amount",dollars(a.trailing_amount),"Fixed distance · 1.5 × ATR14")+metric("Initial trigger reference",dollars(a.initial_stop_reference),"Not submitted")+'</div>'+
   '<p class="brief-caption">'+text(r.reason)+'</p><div class="actions">'+tag(r.broker_protection)+'<span class="tag neutral">SELL · TRAIL · GTC · RTH</span></div>'+
   (Number.isFinite(r.paper_shares)?'<p class="brief-caption">Paper account shares: '+fmt(r.paper_shares,0)+' (separate from live account)</p>':"")+'</article>';
 }).join("")+'</div>')+
 sect("Connection and safety",'<div class="panel"><div class="panel-head"><h3>IB Gateway · localhost:'+fmt(live?d.live_gateway_port:d.gateway_port)+'</h3>'+tag(live?d.live_status:d.paper_status)+'</div><div class="panel-row"><p>'+text(d.note)+'</p></div><div class="panel-row"><p>The Gateway uses the stock engine’s existing TWS adapter. The dashboard cannot transmit, cancel or modify orders. Verify the approved ticket and broker preview; the native trailing stop can calculate its initial trigger. The current dashboard cannot submit orders.</p></div></div>',d.paper_checked_at?day(d.paper_checked_at):"No paper connection receipt");
}

function chartAndBrokers(p,assembled,withTable=true,afterChart=""){
 const a=alignedDisplay(p);
 return '<div class="tl-layout"><section id="balance-timeline" class="tl-box" aria-label="Portfolio balance history" data-capture="'+esc(a?.end||"")+'" data-amount="'+esc(a?p.aggregate.estimate_aud:"")+'"><h2>Portfolio over time</h2><p class="toolbar-meta">Reading saved daily captures…</p></section>'+afterChart+(withTable?compactAccounts(p,true,true,assembled):'')+'</div>';
}
function dashboard(d,h,p){
 const a=d.stock||{}, s=d.sell||{}, o=d.options||{}, all=h.items||[];
 const open=d.services||[],w=open.filter(x=>["WARNING","NOT_LOADED","NOT_CONFIRMED"].includes(x.status));
 const t=(a.top||[])[0], confirmed=a.status==="complete"&&Number.isFinite(a.actionable)&&Number.isFinite(a.total);
 const lead=confirmed?fmt(a.actionable)+" of "+fmt(a.total)+" signals qualified":"No verified signal count";
 const g=p.risk||{}, angst=g.angel||{};
 let out=Array.isArray(p.brokers)?compactPortfolioSummary(p)+'<p class="rescue-portfolio-basis">Five-account estimate includes Angel One shares only. Holdings are not added again. Open P&amp;L compares marks with matched cost.</p>'+chartAndBrokers(p,null,true,StockDesk.lane(p))+compactPerformanceDetails(p)+marketEvidence(p):
          empty("Portfolio values could not be loaded","This view does not substitute zeros for missing balances or holdings.");
 out+='<div class="quick-grid"><article class="brief-card feature"><p class="kicker">REPORT 14 / BUY SIGNALS</p><h2 class="brief-title">'+esc(lead)+'</h2><p class="brief-caption">'+(t?'<strong>'+text(t.symbol)+'</strong> scored '+fmt(t.decision_score,2)+' vs '+fmt(a.threshold,1)+'. ':confirmed?(a.actionable>0?'Top signal detail unavailable. ':'No qualifying signal in this batch. '):'')+'Recheck the saved inputs without sending an alert.</p>'+src("Signal evidence",a.report_at)+'<div class="actions">'+button("14")+optLive("14",all.find(x=>x.option==="14"))+'</div></article>'+
 '<article class="brief-card"><p class="kicker">REPORT 15 / PORTFOLIO RISK</p><h2 class="brief-title">'+(g.original_guarded_positions!=null?fmt(g.original_guarded_positions)+' original guard rows':"Original guard not current")+'</h2><p class="brief-caption">'+(g.original_guarded_gap_count!=null?fmt(g.original_guarded_gap_count)+' existing guard gaps. ':'')+(angst.holdings_checked!=null?fmt(angst.holdings_checked)+' Angel One holdings have marks but no verified original stop analysis.':'Angel One risk coverage is shown alongside other brokers.')+'</p>'+src("Guarded evidence",s.generated_at)+'<div class="actions">'+button("15")+optLive("15",all.find(x=>x.option==="15"))+'</div></article></div>';
 const pp=a.win19_paper||{},pc=pp.counts||{},options=o.arms||[];
 out+=sect("Engines",'<div class="engine-shortcuts">'+
  '<a class="engine-link" href="#menu"><strong>Engine menu</strong><small>Original CLI options · read saved evidence</small></a>'+
  '<a class="engine-link" href="#signals"><strong>WIN19 signal engine</strong><small>'+esc(confirmed?lead:"Saved scoring evidence")+'</small></a>'+
  '<a class="engine-link" href="#paper"><strong>Stock paper trading</strong><small>'+ (pp.status==="available"?fmt(pc.CLOSED||0)+' closed · '+fmt(pc.OPEN||0)+' open':'Read paper ledger')+'</small></a>'+
  '<a class="engine-link" href="#options"><strong>Options engine</strong><small>'+fmt(options.length)+' separate paper strategies</small></a>'+
  '<a class="engine-link" href="#benchmark"><strong>VectorBT &amp; benchmarks</strong><small>7-day score outcomes · model accounting checks</small></a>'+
  '<a class="engine-link" href="#protection"><strong>IBKR protection</strong><small>PLTR · IBKR · AVGO · draft trailing orders</small></a>'+
  '<a class="engine-link" href="#execution"><strong>Auto Trader audit</strong><small>Recorded execution evidence · no orders</small></a>'+
  '<a class="engine-link" href="#systems"><strong>Engine health</strong><small>'+esc(w.length?w.length+' warnings / not confirmed':open.length?'No warnings reported':'Service status unavailable')+'</small></a>'+
  '<a class="engine-link" href="#runs"><strong>My reports</strong><small>Saved results and dates</small></a></div>');
 out+=sect("Options paper P&L",o.evidence_status==="unavailable"?empty("Options snapshot unavailable","Check Options Lab for saved sources."):'<div class="cards-row">'+options.map(x=>'<a href="#options" class="report-card"><h3>'+text(x.name)+'</h3><div class="profit '+col(x.realized_net)+'">'+usd(x.realized_net)+'</div><div class="desc">'+fmt(x.closed)+' closed · '+fmt(x.wins)+' wins</div></a>').join("")+'</div>',o.generated_at?'USD · '+day(o.generated_at):"Simulation, not account P&L");
 if(Array.isArray(p.brokers))out+='<details class="evidence"><summary>Biggest matched holding moves</summary>'+movers(p)+'</details>';
 return out
}
let catalogueCache=null,catFilter={q:"",group:"",mode:""},pageArg="",pageOffset=0,poll=null,posting=false,drawerOpener=null,renderedRoute=null,renderedComplete=false,renderedArtifact=false,reportWatch=null;
const routeKey=(p,arg)=>JSON.stringify([p,arg]);
function schedulePoll(p,arg,id,delay){
 poll=setTimeout(()=>{if(id===lastRequest&&page===p&&pageArg===arg)loadPage()},delay);
}
function retryReport(key,p,arg,id,error){
 if(!reportWatch||reportWatch.key!==key)return false;
 const n=reportWatch.failures;
 const transient=error.readFailed&&(!error.status||error.status===408||error.status===429||error.status>=500);
 if(!transient||n>=REPORT_RETRY_MS.length){reportWatch=null;return false;}
 reportWatch.failures++;
 schedulePoll(p,arg,id,REPORT_RETRY_MS[n]);return true;
}
function webMenu(m){
 const items=(m.items||[]).filter(x=>x.key!=="21").map(x=>({...x,...(x.key==="5"?{description:"Angel One protective-order controls are CLI-only.",reason:"No GTT reads or orders are started from the website."}:{}),children:(x.children||[]).filter(c=>!["5.1","5.2","5.3","5.4"].includes(c.key))}));
 return {...m,items,count:items.length,child_count:items.reduce((n,x)=>n+x.children.length,0)};
}
function catalogueBox(m){
 if(m.status==="unavailable")return notice("The actual engine menu could not be verified.","warning")+empty("No menu actions enabled",m.reason||"Check the local source and use Refresh.");
 m=webMenu(m);
 const choices=[["","All access types"],["derived","Latest local reports"],["run","Runnable saved reports"],["lens","Related evidence"],["archive","Archived files only"],["missing_archive","Archive unavailable"],["terminal","CLI only"]];
 const count=k=>(m.items||[]).filter(x=>k==="run"?x.can_run:x.access_kind===k).length;
 return '<div class="metrics-strip menu-metrics">'+metric("Engine choices",fmt(m.count),fmt(m.child_count)+" submenu entries")+
 metric("Latest local reports",fmt(count("derived")),"Read saved evidence on demand")+metric("Runnable reports",fmt(count("run")),"Live only; open existing results")+
 metric("Archive only",fmt(count("archive")),"Never presented as current")+'</div>'+
 '<div class="toolbar"><label class="lab">Find an option<input id="menu-search" type="search" class="field search" placeholder="e.g. 1, #15, India, tax, GTT" value="'+esc(catFilter.q)+'"></label>'+
 '<label class="lab">Section<select id="menu-group" class="field"><option value="">All sections</option>'+(m.groups||[]).map(g=>'<option value="'+esc(g)+'"'+(catFilter.group===g?' selected':'')+'>'+esc(g)+'</option>').join("")+'</select></label>'+
 '<label class="lab">Access<select id="menu-mode" class="field">'+choices.map(([k,v])=>'<option value="'+k+'"'+(catFilter.mode===k?' selected':'')+'>'+v+'</option>').join("")+'</select></label><button class="tiny-action" type="button" id="clear-menu">Reset</button></div>'+
 '<div id="catalogue-results">'+catalogueItems(m)+'</div>'
}
function catHit(x,q){
 if(!q)return true;const t=q.trim().replace(/^#/,"").toLowerCase();
 if(/^\d+[a-z]*(?:\.[a-z]*\d*)?$/.test(t))return x.key.toLowerCase()===t||(x.children||[]).some(c=>c.key.toLowerCase()===t);
 return [x.key,x.label,x.description,x.group,x.reason,...(x.children||[]).map(y=>y.key+" "+y.label)].join(" ").toLowerCase().includes(t)
}
const menuAccess={derived:"LATEST LOCAL REPORT",run:"LIVE ONLY · RUN & SAVE",lens:"RELATED EVIDENCE",archive:"ARCHIVE ONLY",missing_archive:"ARCHIVE UNAVAILABLE",terminal:"CLI ONLY"};
function archiveLabel(a){
 const source=a.archive_observation_label?'Archived data label: '+text(a.archive_observation_label)+'. ':"";
 const embedded=a.archive_generated_label?'Report says generated '+text(a.archive_generated_label)+'. ':"";
 return '<small class="source-line">'+source+embedded+(a.modified_at?'File modified '+day(a.modified_at)+' Sydney. ':"")+text(a.note||"Historical source only.")+'</small>'
}
function catalogueItems(m){
 m=webMenu(m);
 const items=(m.items||[]).filter(x=>(!catFilter.group||x.group===catFilter.group)&&(!catFilter.mode||(catFilter.mode==="run"?x.can_run:x.access_kind===catFilter.mode))&&catHit(x,catFilter.q));
 function card(x){
  const ar=(x.archives||[]).filter(y=>y.available&&/^\/report\/[a-zA-Z0-9_.-]+$/.test(y.url)),p=x.primary||{},kind=x.access_kind||"terminal";
  const primaryHref=kind==="derived"&&MENU_REPORT_KEYS.has(x.key)&&p.href==="#analysis/"+x.key?p.href:
    kind==="lens"&&typeof p.href==="string"&&p.href.startsWith("#")&&Object.hasOwn(PAGES,p.href.slice(1))?p.href:"";
  const link=primaryHref?'<a class="btn '+(kind==="derived"?"primary":"")+'" data-menu-primary href="'+esc(primaryHref)+'">'+esc(p.label)+'</a>':"";
  const archivalLinks=ar.map(y=>'<div class="menu-archive-row"><a class="quiet" rel="noopener" target="_blank" href="'+esc(y.url)+'">'+
    esc(y.status==="no_result"?"Open archived no-result report":y.label==="Archived output"?"Open archived report":"Open "+y.label)+' ↗</a>'+archiveLabel(y)+'</div>').join("");
  const archive=kind==="archive"?archivalLinks:archivalLinks?'<details class="evidence menu-archive"><summary>Archived output · not current</summary>'+archivalLinks+'</details>':"";
  const children=x.children||[],title=primaryHref?'<a href="'+esc(primaryHref)+'">'+text(x.label)+'</a>':text(x.label);
  return '<article class="cmd-card" data-option="'+esc(x.key)+'"><div class="cmd-head"><span class="option-number">'+esc(x.key)+'</span><h3>'+title+'</h3></div>'+
    '<div class="menu-access">'+tag(menuAccess[kind]||"CLI ONLY")+'</div><p class="detail">'+text(x.description)+'</p>'+
    '<div class="actions">'+link+(x.can_run?button(x.key):"")+'</div>'+
    (x.key==="1"&&x.can_run?'<small class="source-line">Starting a new run is unavailable in the preview.</small>':
     kind==="derived"?'<small class="source-line">Built on demand from saved evidence. No broker refresh.</small>':'<p class="detail">'+text(x.reason)+'</p>')+
    (kind==="missing_archive"?'<p class="toolbar-meta">'+((x.archives||[]).some(a=>a.status==="oversized")?"The saved output is too large for this web view.":"No verified report file is available for this choice.")+'</p>':"")+archive+
    (children.length?'<details'+(catFilter.q.includes(".")?' open':'')+'><summary>'+children.length+' CLI-only choices</summary><ul class="nested-jobs">'+children.map(k=>'<li><b>'+text(k.key)+'</b> '+text(k.label)+(k.reason?' · '+text(k.reason):'')+'</li>').join("")+'</ul></details>':'')+'</article>'
 }
 if(!items.length)return empty("No matching option","Try the exact option number, a shorter search, or reset the filters.");
 return '<p class="toolbar-meta">'+items.length+' of '+fmt(m.count)+' menu options</p>'+(m.groups||[]).map(g=>{const list=items.filter(x=>x.group===g);return list.length?'<section class="cmd-group"><h2>'+esc(g)+'</h2><div class="catalogue-grid">'+list.map(card).join("")+'</div></section>':""}).join("")
}
function bindMenu(){
 if(!$("menu-search"))return;
 function f(){catFilter={q:$("menu-search").value,group:$("menu-group").value,mode:$("menu-mode").value};$("catalogue-results").innerHTML=catalogueItems(catalogueCache)}
 $("menu-search").addEventListener("input",f);$("menu-group").addEventListener("change",f);$("menu-mode").addEventListener("change",f);$("clear-menu").addEventListener("click",()=>{$("menu-search").value=$("menu-group").value=$("menu-mode").value="";f();$("menu-search").focus()})
}
const menuStatus={current:"Source dated today",last_aligned:"Last aligned source",stale:"Older source",unavailable:"No verified source",incomplete:"Latest source incomplete",partial:"Partial evidence"};
function fullSydney(v){
 const d=new Date(v||"");
 return Number.isFinite(d.valueOf())?d.toLocaleString("en-AU",{timeZone:"Australia/Sydney",day:"numeric",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",hourCycle:"h23"})+" Sydney":"Not verified";
}
function portfolioRunActions(z){
 return '<div class="actions menu-report-actions compact-portfolio-actions"><a class="quiet" href="#menu/1">← Engine menu</a>'+
 button("1")+'<span class="toolbar-meta">Saves a comparison from the latest stored broker data.</span>'+
 '<a class="quiet" href="/menu/reports/1/json" download>Latest JSON</a></div>';
}
function menuReportHead(z){
 const status=menuStatus[z.status]||"Dated evidence";
 const clockLabel={"1":"Aligned total / verified source","2":"Angel One capture","3":"Latest complete balance receipt","4":"Most recent job receipt","4a":"Latest matched broker capture","4c":"Latest holdings capture"}[z.option]||"Verified source";
 return '<div class="actions menu-report-actions"><a class="quiet" href="#menu/'+esc(z.option)+'">← Engine menu</a><a class="btn" href="/menu/reports/'+esc(z.option)+'/json" download>Download latest evidence (JSON)</a></div>'+
 '<div class="menu-proof"><div>'+tag(status)+'<strong>'+text(z.source_kind)+'</strong></div><dl><div><dt>'+esc(clockLabel)+'</dt><dd>'+esc(fullSydney(z.source_at))+'</dd></div>'+
 '<div><dt>Assembled for this view</dt><dd>'+esc(fullSydney(z.generated_at))+'</dd></div></dl></div>'
}
function reportExposure(z){
 const e=z.exposures||{};
 const cs=[["Group",r=>text(r.name)],["Marked AUD",r=>AUD(r.amount_aud),"num"],["Verified marks",r=>fmt(r.holdings),"num"]];
 return sect("Recorded holdings exposure",'<div class="columns equal">'+panel("By holding currency",table(cs,e.currency||[]))+
 panel("By known market",table(cs,e.market||[]))+'</div><p class="toolbar-meta">Only verified marked rows. Broker receipt times can differ; this is not another account total.</p>');
}
function indiaMenuReport(z){
 const p=z.portfolio||{},b=(p.brokers||[])[0]||{},rows=p.positions||[];
 const cols=[["Ticker",r=>'<strong>'+text(r.symbol)+'</strong>'],["Units",r=>fmt(r.shares,Number.isInteger(r.shares)?0:2),"num"],
  ["Holding value (INR)",r=>rawINR(r.market_value),"num"],["Reference AUD",r=>AUD(r.market_value_aud),"num"],
  ["Weight",r=>Number.isFinite(r.weight_pct)?fmt(r.weight_pct,1)+"%":"—","num"]];
 const native=metric("Angel One demat value",rawINR(b.value_inr),"Marked equities only")+metric("AUD reference estimate",AUD(b.value_aud),b.fx_date?"Reference FX "+b.fx_date:"Verified FX unavailable")+
  metric("Holdings",fmt(b.holding_count),"Zerodha excluded")+metric("Comparable or NSE move",brokerDiff(b),"Separate valuation bases");
 const cards=rows.map(x=>'<article class="broker-card"><header><strong>'+text(x.symbol)+'</strong><small>'+fmt(x.shares,Number.isInteger(x.shares)?0:2)+' units</small></header><div class="broker-numbers"><div><span class="mobile-metric-label">Holding value (INR)</span><strong>'+rawINR(x.market_value)+'</strong></div><div><span class="mobile-metric-label">Reference AUD / weight</span><strong>'+AUD(x.market_value_aud)+'</strong><small>'+text(Number.isFinite(x.weight_pct)?fmt(x.weight_pct,1)+"%":null)+'</small></div></div></article>').join("");
 return '<div class="metrics-strip">'+native+'</div><p class="toolbar-meta">Demat stocks only. Cash, account NAV and active GTTs are not verified.</p>'+sect("Angel One holdings",rows.length?'<div class="portfolio-table">'+table(cols,rows,"Authenticated demat marks")+'</div><div class="broker-cards">'+cards+'</div>':
 empty(b.holding_count===0?"No demat holdings in this verified receipt":"No verified holdings shown",b.holding_count===0?"This does not show cash or other positions.":"Latest saved coverage may be missing or incomplete."))+
 marketEvidence(p)+'<p><a class="quiet" href="#holdings/angelone">Open Angel One evidence and refresh controls</a></p>';
}
function menuObservedRange(h){
 const group=h.same_basis_range||{},high=group.high,low=group.low,samples=group.samples||[];
 if(!high||!low||samples.length<2)return "";
 const start=Date.parse(h.period_start),end=Date.parse(h.period_end),days=end-start,max=high.total_aud,min=low.total_aud;
 if(!(days>0)||!Number.isFinite(min)||!Number.isFinite(max))return "";
 const dots=samples.map(p=>{
  const x=100*(Date.parse(p.day)-start)/days,y=max===min?50:100*(max-p.total_aud)/(max-min);
  return Number.isFinite(x)&&x>=0&&x<=100&&Number.isFinite(y)&&y>=0&&y<=100?
   '<i aria-hidden="true" style="--x:'+x.toFixed(2)+'%;--y:'+y.toFixed(2)+'%" title="'+esc(p.day+" · "+AUD(p.total_aud))+'"></i>':"";
 }).join("");
 return '<section class="panel menu-observed-range"><div class="panel-head"><h3>Observed balance range · matching account bases</h3><span class="panel-sub">'+fmt(samples.length)+' receipts</span></div>'+
 '<div class="panel-body"><div class="menu-range-key"><span>High <b>'+AUD(max)+'</b> · '+text(high.day)+'</span><span>Low <b>'+AUD(min)+'</b> · '+text(low.day)+'</span></div>'+
 '<div class="menu-balance-plot" role="img" aria-label="Individual verified balance observations. Dates without matching evidence are left blank.">'+dots+'</div>'+
 '<div class="menu-range-key menu-range-dates"><span>'+text(h.period_start)+'</span><span>'+text(h.period_end)+'</span></div></div></section>'
}
function trendMenuReport(z){
 const h=z.history||{},rows=h.rows||[],v=h.last_verified||{},g=z.aggregate||{},latest=h.latest||{};
 const label=r=>r.status==="basis_changed"?"Basis changed":r.status==="verified"?"Verified":r.status==="unverified"?"Unverified":"Incomplete";
 const cs=[["Sydney date",r=>'<strong>'+text(r.day)+'</strong><small class="note">'+esc(label(r))+'</small>'],
  ["4-account value",r=>AUD(r.total_aud),"num"],["Comparable change",r=>AUDdiff(r.change_aud)+(r.prior_date?'<small class="note">vs '+text(r.prior_date)+'</small>':""),"num"],
  ...(h.accounts||[]).map(a=>[a.name,r=>AUD(r.accounts?.[a.key]),"num"]),["FX reference",r=>text(r.fx_date)]];
 const cards=rows.map(r=>'<article class="broker-card"><header><strong>'+text(r.day)+'</strong><small>'+esc(label(r))+'</small></header>'+
   '<div class="broker-numbers"><div><span class="mobile-metric-label">4-account value</span><strong>'+AUD(r.total_aud)+'</strong></div><div><span class="mobile-metric-label">Comparable change</span><strong class="'+col(r.change_aud)+'">'+AUDdiff(r.change_aud)+'</strong>'+
   (r.prior_date?'<small>vs '+text(r.prior_date)+'</small>':"")+'</div></div><details class="quote-evidence"><summary>Broker values and FX</summary><dl class="valuation-facts">'+(h.accounts||[]).map(a=>'<div><dt>'+text(a.name)+'</dt><dd>'+AUD(r.accounts?.[a.key])+'</dd></div>').join("")+'<div><dt>Reference FX</dt><dd>'+text(r.fx_date)+'</dd></div></dl></details></article>').join("");
 return '<div class="metrics-strip">'+metric("Latest verified 4-account balance",AUD(v.total_aud),v.day||"No verified date")+
  metric("Comparable balance change",AUDdiff(v.change_aud),v.prior_date?"vs "+v.prior_date:"No same-basis prior capture",col(v.change_aud))+
  metric("Verified balance dates",fmt(h.verified_days),fmt(h.observed_days)+" dated files")+
  metric("5-broker estimate, separate",AUD(g.estimate_aud),g.as_of_end?"Aligned "+sydneyDay(g.as_of_end):"No aligned value")+'</div>'+
  (latest.day&&latest.day!==v.day?notice("Latest saved file is not a verified four-account total. The older verified balance is dated above.","warning"):"")+
  menuObservedRange(h)+
  sect("30-day balance observations",rows.length?'<div class="portfolio-table">'+table(cs,rows,"AUD amounts, rounded for display")+'</div><div class="broker-cards">'+cards+'</div>':
  empty("No dated balance observations","No missing date is filled with a zero or a synthetic value."),(h.period_start||"")+" to "+(h.period_end||""))+
  '<p class="toolbar-meta">'+(h.missing_days_since_first!=null?fmt(h.missing_days_since_first)+" dates without a file since the first observation in this window. ":"")+
    ((h.missing_ranges||[]).length?'Missing: '+h.missing_ranges.map(g=>text(g.first)+(g.last!==g.first?' to '+text(g.last):"")).join(", ")+'. ':"")+
    'These are balances, not gains on principal. Dates with no saved snapshots are not joined into a return series.</p>'
}
function menuReportView(z){
 const p=z.portfolio||{},state=z.status==="unavailable"?notice("No verified data is available for this report.","warning"):"";
 let body="";
 if(z.option==="1")body=StockDesk.portfolioGlobal(p,alignedDisplay(p))+
  '<details class="desk-fold desk-fy"><summary>Financial years &amp; funding evidence</summary>'+performanceHistoryView(p)+'</details>'+
  chartAndBrokers(p,z.generated_at,false)+compactPerformanceDetails(p)+brokerPerformance(p)+movers(p)+marketEvidence(p)+reportExposure(z);
 if(z.option==="2")body=indiaMenuReport(z);
 if(z.option==="3")body=trendMenuReport(z);
 if(z.option==="4"){const jobs=z.jobs||[];body='<div class="metrics-strip">'+metric("Receipts shown",fmt(jobs.length),"Up to 100 saved local records")+
   metric("Succeeded",jobs.length?fmt(jobs.filter(x=>x.success).length):"—","Job status only")+metric("Failed",jobs.length?fmt(jobs.filter(x=>!x.success).length):"—","Review saved evidence")+'</div>'+
   sect("Latest job receipts",table([["Report",j=>text(j.name)],["Recorded",j=>esc(fullSydney(j.as_of))],["Outcome",j=>tag(j.success?"Succeeded":"Failed")]],jobs))}
 if(z.option==="4a")body=movers(p)+sect("Matched marks by broker",table([["Broker",g=>text(g.broker)],["Compared with",g=>text(g.prior_date)],
    ["Holdings",g=>fmt(g.positions),"num"],["Net mark movement (AUD)",g=>AUDdiff(g.change_aud),"num"]],z.attribution||[],"Verified fixed-quantity records only"));
 if(z.option==="4c")body=compactPortfolioSummary(p)+reportExposure(z)+positionsBlock(p,false);
 return (z.option==="1"?compactPortfolioSummary(p)+portfolioRunActions(z):menuReportHead(z))+state+body+'<details class="evidence menu-report-notes"><summary>What this report does and does not verify</summary><ul>'+
    (z.notes||[]).map(v=>'<li>'+text(v)+'</li>').join("")+'</ul></details>'
}
function historyBox(h){
 let cards=(h.items||[]).map(runCard).join("");
 return '<div class="actions"><a class="quiet" href="#analysis/1">Open latest portfolio</a>'+button("14")+button("15")+anchor("reports","Open original engine archives")+'<a class="btn" href="/portfolio/export" download>Export portfolio evidence</a>'+'</div>'+
 sect("Report history",cards?'<div class="queue">'+cards+'</div>':empty("No reports on this dashboard yet","Run a reviewed report. The result will be stored here with its source time. Older engine outputs are in Source archive."),fmt(h.total)+' saved runs')+
 '<div class="actions">'+(h.offset>0?'<a class="btn" href="#runs/page-'+Math.max(0,h.offset-25)+'">← Newer</a>':'')+(h.total>h.offset+h.items.length?'<a class="btn" href="#runs/page-'+(h.offset+25)+'">Older →</a>':'')+'</div>'
}
let resultSource=null,resultFilter={s:"",g:""};
function resultRows(z,option,search="",group=""){
 const cs=z.columns||[],needle=search.trim().toLowerCase(),rs=(z.rows||[]).filter(r=>(!needle||r.some(v=>String(v??"").toLowerCase().includes(needle)))&&(!group||String(r[1])===group));
 const grid=rs.map(r=>{const a=option==="1"?2:option==="14"?2:4,b=option==="1"?3:option==="14"?7:2,c=option==="1"?1:option==="14"?9:11;
 return '<details class="stock-sheet"><summary><span><b>'+text(r[0])+'</b> <small>'+text(r[1])+'</small></span><i>'+text(r[a])+'</i></summary><p>'+esc(cs[b]||"Details")+': '+text(r[b])+'</p><p>'+text(r[c]??"")+'</p><dl>'+cs.map((name,i)=>'<div><dt>'+esc(name)+'</dt><dd>'+text(r[i])+'</dd></div>').join("")+'</dl></details>'}).join("");
 return '<small class="toolbar-meta">'+rs.length+' of '+(z.rows||[]).length+' matching rows</small><div class="mobile-result">'+(grid||empty("No rows match","Clear the filters to see all holdings or signals."))+'</div><div class="result-table">'+table(cs.map((k,i)=>[k,r=>text(r[i])]),rs,z.source_kind||"Saved engine evidence")+'</div>'
}
function bindResult(){
 if(!$("result-filter")||!resultSource)return;
 const f=()=>{resultFilter={s:$("result-filter").value,g:$("result-group").value};$("report-rows").innerHTML=resultRows(resultSource.z,resultSource.o,resultFilter.s,resultFilter.g)};
 $("result-filter").addEventListener("input",f);$("result-group").addEventListener("change",f);
}
function resultBox(r,z,artifactFailure,retrying=false){
 const progress=['running','queued'].includes(r.state);
 let out='<a class="result-breadcrumb" href="#runs">← My reports</a><div class="result-hero"><p class="kicker">SAVED RUN / OPTION '+esc(r.option)+'</p>'+tag(r.state)+'<h2 class="result-title">'+esc(z?.title||runLabel(r.option))+'</h2><p class="result-intro">'+esc(z?.summary||r.summary||(progress?'The local worker is preparing your report. You can leave this view and return from My reports.':'No summary available.'))+'</p>'+
 src("Requested",r.requested_at)+'<br>'+src(r.option==="1"?"Saved":"Report generated",r.finished_at)+'<br>'+src(r.option==="1"?"Broker capture":"Engine input",z?.source_at||r.source_at)+'</div>';
 if(progress)return out+notice(r.option==="1"?"Saving a comparison from stored reads. No broker is being refreshed.":"This page updates as the report runs. No alert or order will be sent.");
 if(!z){
  const note=artifactFailure===409?"The saved result could not be verified. The run record is unchanged.":artifactFailure?
    (retrying?"The result file could not be loaded yet. Retrying automatically.":"The result file could not be loaded. Use Refresh to retry. The run record is unchanged.") :
    "There’s no verified result for this run. Its history entry is preserved.";
  return out+notice(note,"warning")+(artifactFailure?"":'<p>'+button(r.option)+'</p>');
 }
 const cols=Array.isArray(z.columns)?z.columns:[],rows=Array.isArray(z.rows)?z.rows:[];
 out+='<div class="metrics-strip">'+(z.metrics||[]).map(k=>metric(k.label,text(k.value))).join("")+'</div>';
 if(cols.length){
  resultSource={z,o:r.option};const choices=[...new Set(rows.map(x=>String(x[1]??"")).filter(Boolean))];
  out+=sect(r.option==="1"?"Broker values in the saved estimate":"Stock-level results",'<div class="toolbar"><label class="lab">Find a stock or broker<input type="search" class="field search" id="result-filter" value="'+esc(resultFilter.s)+'" placeholder="Ticker, broker or reason"></label><label class="lab">'+(r.option==="1"?"Valuation basis":"Outcome")+'<select class="field" id="result-group"><option value="">'+(r.option==="1"?"All bases":"All outcomes")+'</option>'+choices.map(c=>'<option value="'+esc(c)+'"'+(c===resultFilter.g?' selected':'')+'>'+esc(c)+'</option>').join("")+'</select></label></div><div id="report-rows">'+resultRows(z,r.option,resultFilter.s,resultFilter.g)+'</div>',fmt(rows.length)+' rows');
 }
 for(const appendix of z.appendices||[])out+=savedPortfolioEvidence(appendix);
 out+='<details class="evidence" open><summary>Method and limitations</summary><ul>'+[z.source_kind,z.mode,...(z.notes||[])].filter(Boolean).map(k=>'<li>'+text(k)+'</li>').join("")+'</ul></details>'+
 '<div class="actions" style="margin-top:15px"><a class="btn" href="/saved/'+esc(r.id)+'" target="_blank" rel="noopener">Print-friendly report ↗</a><a class="btn" href="/saved/'+esc(r.id)+'/json" download>Download exact data</a>'+anchor("menu","Back to engine menu")+'</div>';return out
}
function say(v){if($("announcer"))$("announcer").textContent=v}
async function launch(o){return undefined;}
function updated(v){
 if(page==="moomoo-trail"||(page==="holdings"&&form.broker==="moomoo_au")){$("updated").textContent="";return;}
 if(page==="benchmark"){
  $("updated").textContent=v?(isoDay(v)?"Observed through "+terseDay(v):"Archive · "+fullSydney(v)):"No verified source date";
  return;
 }
 const general=["dashboard","systems","reports","menu","runs"].includes(page);
 $("updated").textContent=v?(general?"View refreshed ":"Latest evidence ")+ago(v):"No source timestamp"
}
function showDrawer(display){
 const a=$("sidebar");if(display){drawerOpener=document.activeElement;a.classList.add("open");$("drawer-close").focus()}else{a.classList.remove("open");if(drawerOpener?.isConnected)drawerOpener.focus();drawerOpener=null}
 $("drawer-open").setAttribute("aria-expanded",String(display));$("mobile-more").setAttribute("aria-expanded",String(display))
}
function route(){
 if(angelMessage&&lastAngelRoute!==location.hash)angelMessage="";lastAngelRoute=location.hash;
 const [raw,arg=""]=location.hash.slice(1).split("/");if(raw==="main"){return}
 const next=safePage(raw),different=page!==next||pageArg!==arg;page=next;pageArg=arg;if(document.body?.dataset)document.body.dataset.page=page;
 if(different){resultFilter={s:"",g:""};resultSource=null;performanceHistory=null;performanceFilter={broker:"",fy:""};form={q:"",status:"",broker:"",arm:""};if((next==="holdings"||next==="sell")&&PORT_KEYS.has(arg))form.broker=arg;if(next==="menu"&&arg)catFilter={q:arg.slice(0,18),group:"",mode:""};window.scrollTo(0,0)}
 if($("sidebar").classList.contains("open"))showDrawer(false);
 const reload=$("refresh"),au=next==="moomoo-trail"||(next==="holdings"&&arg==="moomoo_au");
 if(reload){
  const name=reload.querySelector("span");
  if(name)name.textContent=au?"Reload":"Refresh";
  if(au){reload.setAttribute("aria-label","Reload saved data");reload.title="Reload saved data without checking a broker or starting a report";}
  else{reload.removeAttribute("aria-label");reload.title="Reload saved evidence only";}
 }
 document.querySelectorAll("#nav [data-page], .mobilebar a").forEach(b=>{const sel=(b.dataset.page||b.getAttribute("href").slice(1))===(next==="analysis"?"menu":next);b.classList.toggle("active",sel);if(sel)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
 $("breadcrumb").textContent=PAGES[next][0];$("page-title").textContent=next==="runs"&&goodId(arg)?"Report result":PAGES[next][0];$("subtitle").textContent=PAGES[next][1];$("eyebrow").textContent='STOCK ENGINE / '+(next==="dashboard"?"OVERVIEW":next==="runs"?"WORKSPACE":next.toUpperCase());document.title=PAGES[next][0]+" · Stock Engine";loadPage()
}
async function loadPage(){
 clearTimeout(poll);const id=++lastRequest,p=page,arg=pageArg,pageKey=routeKey(p,arg),view=$("page");
 if(reportWatch&&reportWatch.key!==pageKey)reportWatch=null;
 if(renderedRoute!==pageKey){view.innerHTML='<p class="toolbar-meta">Reading saved evidence…</p>';renderedRoute=null;renderedComplete=false;renderedArtifact=false;updated(null)}
 view.setAttribute("aria-busy","true");
 try{
  let out,ts,date=new Date().toISOString(),active=false,artifact=false,gaps=[],trailDelay=60000;
  const keep=renderedRoute===pageKey&&renderedComplete;
  if(p==="dashboard"){
   const {values:[d,h,pulse],unavailable}=await readSources([["/api/overview","engine overview"],["/api/runs?offset=0","recent reports"],["/api/portfolio","portfolio"]],keep);
   out=dashboard(d||{options:{evidence_status:"unavailable"}},h||{},pulse||{});gaps=unavailable;ts=date
  }
  if(p==="menu"){const menu=await get("/api/menu");if(id!==lastRequest)return;catalogueCache=menu;out=StockRescue.menu()+catalogueBox(menu);ts=date}
  if(p==="analysis"){
   if(!MENU_REPORT_KEYS.has(arg)){out=empty("No local report for this option","Return to the Engine menu to see the available action.")+'<p><a class="quiet" href="#menu">Open Engine menu</a></p>'}
   else{const z=await get("/api/menu/reports/"+arg);if(id!==lastRequest)return;
    if(z.option!==arg)throw Error("The server returned a different menu report.");
    out=menuReportView(z);ts=z.source_at;$("page-title").textContent=z.title;document.title=z.title+" · Stock Engine"}
  }
  if(p==="runs"){
   if(goodId(arg)){
    const {run}=await get("/api/runs/"+arg);
    if(id!==lastRequest)return;
    if(run?.id!==arg)throw Error("The server returned a different report record.");
    let z=null,artifactError=null;active=["running","queued"].includes(run.state);
    if(active)reportWatch={key:pageKey,failures:0};
    if(["complete","blocked","partial"].includes(run.state)){
     try{z=await get("/api/runs/"+arg+"/result?view=screen")}catch(e){if(keep&&renderedArtifact)throw e;artifactError=e;}
    }
    if(id!==lastRequest)return;
    const retrying=artifactError&&retryReport(pageKey,p,arg,id,artifactError);
    if(!active&&!artifactError)reportWatch=null;
    out=resultBox(run,z,artifactError&&(artifactError.status||true),retrying);
    artifact=Boolean(z);if(artifactError)gaps=["saved result"];
   }
   else{const n=/^page-(\d{1,7})$/.exec(arg);const h=await get("/api/runs?offset="+(n?Number(n[1]):0));out=StockFlows.runs(h)+historyBox(h);active=h.items.some(x=>["queued","running"].includes(x.state))}
   ts=goodId(arg)?null:date
  }
  if(p==="signals"){const d=await get("/api/signals"+qs());out=signals(d);ts=d.items[0]?.scored_at}
  if(p==="alerts"){
   const {values:[a,f,n],unavailable}=await readSources([["/api/alerts"+qs(),"alerts"],["/api/fires"+qs(),"WIN19 inputs"],["/api/notifications"+qs(),"delivery receipts"]],keep);
   out=StockFlows.alerts(a,f,n,alertsView(a,f,n));gaps=unavailable;ts=a?.items[0]?.fire_time||f?.items[0]?.fire_time||n?.items[0]?.created_utc
  }
  if(p==="paper"){const {values:[d,perf],unavailable}=await readSources([["/api/paper"+qs()+"&cohort="+(arg==="scanner"?"scanner":"win19"),"paper ledger"],["/api/paper-performance","funded paper accounts"]],keep);out=d?stockPaper(d,perf||{}):empty("Paper ledger unavailable","No trades inferred.");gaps=unavailable;ts=d?.summary?.as_of||d?.items?.[0]?.updated_at}
  if(p==="benchmark"){const d=await get("/api/benchmark");out=StockDesk.bench(d,benchmarkView(d));ts=d.current?.last_fire_day||d.archived_score?.generated_at||null}
  if(p==="execution"){const d=await get("/api/execution");out=StockDesk.execution(d,executionView(d));ts=d.core?.generated_at||null}
  if(p==="protection"){const d=await get("/api/ibkr-protection");out=StockRescue.ibkr(d,protectionView(d));ts=d.captured_at}
  if(p==="moomoo-trail"){const d=await get("/api/moomoo-trail");out=moomooTrailView(d);ts=d.session_close_at;trailDelay=d.schedule?.status==="checking"?3000:60000}
  if(p==="sell"||p==="holdings"){
   const d=await get("/api/portfolio?detail=1");const auScope=p==="holdings"&&form.broker==="moomoo_au";
   const atlas=p==="holdings"?StockAtlas.render(d,form.broker):"";
   const proof=p==="sell"?StockFlows.sell(d):StockAU.scope(form.broker)+(auScope
     ?StockAU.holdings(d)+'<details class="au-atlas-drawer"><summary>Moomoo AU position atlas</summary><div>'+atlas+'</div></details>'
     :atlas);
   out=proof+'<details class="desk-fold desk-workbench" id="positions-ledger" '+(atlasDrill||form.q||form.broker&&!auScope||p==="sell"?"open":"")+'><summary>'+
  (p==="sell"?"Positions and original guarded analysis":"Position ledger &amp; full reconciliation")+'</summary>'+portfolioLens(d,p==="sell")+'</details>';ts=d.aggregate?.as_of_end||d.as_of;
  }
  if(p==="options"){const [d,tr]=await Promise.all([get("/api/options"),get("/api/options/trades"+qs()+"&arm="+encodeURIComponent(form.arm))]);out=StockDesk.options(d,tr,optionsView(d,tr),form.arm);ts=d.generated_at}
  if(p==="discovery"){const d=await get("/api/options/discovery"+qs()+"&status="+encodeURIComponent(form.status));out=StockDesk.discovery(d,discovery(d));ts=d.at}
  if(p==="systems"){
   const {values:[d,pv],unavailable}=await readSources([["/api/systems","engine health"],["/api/portfolio","portfolio"]],keep);
   out=(d?StockFlows.systems(d)+'<details class="desk-fold desk-workbench"><summary>Full service and saved receipt detail</summary>'+systems(d)+'</details>':empty("Engine health unavailable","No current service status was inferred."))+(pv?accountGrid(pv,"",false):empty("Broker views unavailable","Other system checks may still be available."));gaps=unavailable;ts=date
  }
  if(p==="reports"){const d=await get("/api/reports");out='<div class="actions">'+anchor("runs","← My saved runs")+'<a class="btn" href="/portfolio/export" download>Export latest portfolio evidence</a>'+anchor("holdings","Open Portfolio Lens")+'</div>'+StockFlows.archive(d);ts=date}
  if(p==="signals")out='<div class="actions">'+button("14")+anchor("runs","Open saved reports")+'</div>'+out;
  if(id!==lastRequest)return;view.innerHTML=(gaps.length&&p!=="runs"?notice("Could not load "+gaps.join(", ")+". Other saved sources are shown.","warning"):"")+
       (out||empty("Unavailable","No view renderer"));renderedRoute=pageKey;renderedComplete=!gaps.length;renderedArtifact=artifact;updated(ts);bindToolbar();bindMenu();bindResult();bindPerformanceHistory();
  if(typeof StockLedger!=="undefined")StockLedger.mount();
  StockDesk.bind();
  if(p==="moomoo-trail"){const au=document.querySelector('[data-au-station="atr"]');StockAU.bind(au);StockProtection.bind(au);}
  if(p==="holdings"){
   const auView=document.querySelector('[data-au-station="holdings"]');
   if(auView)StockAU.bind(auView,symbol=>{
    if(!symbol||!/^[-A-Za-z0-9.:/_^]{1,32}$/.test(symbol))return;
    form.q=symbol;form.broker="moomoo_au";form.status="";atlasDrill=true;loadPage();
   });
   const atlas=document.querySelector("[data-position-atlas]");
   if(atlas)StockAtlas.bind(atlas,({symbol,broker})=>{
    if(!symbol||!PORT_KEYS.has(broker))return;
    form.q=String(symbol).slice(0,50);form.broker=broker;form.status="";atlasDrill=true;loadPage();
   });
   if(atlasDrill){atlasDrill=false;const input=$("q");if(input){input.scrollIntoView({block:"center"});input.focus({preventScroll:true});}}
  }
  if(p==="options"&&optionDrill){optionDrill=false;const control=$("arm");if(control){control.scrollIntoView({block:"center"});control.focus({preventScroll:true});}}
  $("broker")?.addEventListener("change",e=>{form.broker=e.target.value;form.status="";loadPage()});$("hold-sort")?.addEventListener("change",e=>{form.sort=e.target.value;loadPage()});$("arm")?.addEventListener("change",e=>{form.arm=e.target.value;loadPage()});
  // Preview shows the written states only; no automatic report polling.
  // The header reloads only existing evidence; never poll the broker.
 }catch(e){
  if(id!==lastRequest)return;
  if(p==="moomoo-trail"){
   view.innerHTML=notice("The current ATR preview could not be checked. Earlier figures are not shown.","error");updated(null);
   // No active reload loop in this preview.
   return;
  }
  const watched=reportWatch?.key===pageKey,retrying=watched&&retryReport(pageKey,p,arg,id,e);
  const recovery=retrying?" Retrying the saved report status automatically.":watched?" Automatic updates paused. Use Refresh to check again.":"";
  if(renderedRoute===pageKey){
   view.querySelector(".view-load-error")?.remove();
   const n=document.createElement("div");n.className="status-line warn view-load-error";n.setAttribute("role","alert");n.textContent="Updated data could not be loaded. Showing the last successful view."+recovery;view.prepend(n);say(n.textContent);
  }else{view.innerHTML=notice("Unable to load this view: "+e.message+recovery,"error")+empty("Source unavailable","Open another module or refresh. Missing evidence is not a zero result.");updated(null)}
 }finally{if(id===lastRequest)view.setAttribute("aria-busy","false")}
}
$("page").addEventListener("click",e=>{const b=e.target.closest?.("[data-run]");if(b)launch(b.dataset.run);if(e.target.closest?.("[data-angel-refresh]"))refreshAngel()});
$("refresh").addEventListener("click",loadPage);$("drawer-open").addEventListener("click",()=>showDrawer(true));$("mobile-more").addEventListener("click",()=>showDrawer(true));$("drawer-close").addEventListener("click",()=>showDrawer(false));
document.addEventListener("keydown",e=>{if(e.key==="Escape"&&$("sidebar").classList.contains("open"))showDrawer(false)});
document.addEventListener("click",e=>{if(window.matchMedia("(max-width:760px)").matches&&$("sidebar").classList.contains("open")&&!e.target.closest("#sidebar,#drawer-open,#mobile-more"))showDrawer(false)});
const clockFmt=new Intl.DateTimeFormat("en-AU",{timeZone:"Australia/Sydney",hour:"2-digit",minute:"2-digit",timeZoneName:"short"});const tickClock=()=>{$("clock").textContent=clockFmt.format(new Date())+" · Sydney"};tickClock();setInterval(tickClock,60000);
document.addEventListener("visibilitychange",()=>{if(page==="moomoo-trail"&&!document.hidden)loadPage()});
window.addEventListener("hashchange",route);document.querySelector(".skip").addEventListener("click",e=>{e.preventDefault();$("main").focus();$("main").scrollIntoView()});route();
