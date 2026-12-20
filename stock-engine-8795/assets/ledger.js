/* Local, dependency-free and read-only. Render only validated captured observations. */
"use strict";
const StockLedger=(()=>{
 const E=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
 const F=(v,d=0)=>Number.isFinite(v)?v.toLocaleString("en-AU",{maximumFractionDigits:d,minimumFractionDigits:d}):"—";
 const M=v=>Number.isFinite(v)?(v<0?"−":"")+"A$"+F(Math.abs(v)):"—";
 const dayMs=86400000,D=s=>Date.parse(s+"T00:00:00Z"), day=s=>new Date(D(s)).toLocaleDateString("en-AU",{day:"numeric",month:"short",timeZone:"UTC"});
 const desc={compare:"All 5 accounts",five:"Five-account estimate",four:"Four-account subtotal",ibkr:"IBKR",moomoo_au:"Moomoo AU",moomoo_sg:"Moomoo SG",webull_au:"Webull AU",angelone:"Angel One"};
 const info={five:"Includes Angel One shares only. Webull uses its saved valuation basis.",four:"Excludes Angel One. This is a separate, longer history, not a five-account total.",ibkr:"Net liquidation in AUD.",moomoo_au:"Broker net assets, translated to AUD.",moomoo_sg:"Broker net assets, translated to AUD.",webull_au:"Account value or securities plus cash estimate, as captured.",angelone:"Demat shares only on verified aligned capture dates; cash not verified."};
 const currency={AUD:"A$",HKD:"HK$",INR:"₹",USD:"US$"};
 let state={scope:"compare",range:"30",selected:"",mode:"pct",highlight:""}, serial=0, observer=null, resizeFrame=0;
 const value=(r,k)=>r?(k==="five"||k==="four"?r[k]:r.accounts?.[k]):null;
 const fmtShort=v=>Math.abs(v)>=1e6?"A$"+F(v/1e6,2)+"m":Math.abs(v)>=1e3?"A$"+F(v/1e3,1)+"k":M(v);
 function validRow(r){return typeof r?.date==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(r.date)&&Number.isFinite(D(r.date))}
 function model(data,s){
    const all=(Array.isArray(data?.rows)?data.rows:[]).filter(validRow).sort((x,y)=>x.date.localeCompare(y.date));
    const stop=D(data.through);const start=s.range==="all"?-Infinity:stop-(Number(s.range)-1)*dayMs;
    const visible=all.filter(r=>D(r.date)>=start&&D(r.date)<=stop);
    const pts=visible.filter(r=>Number.isFinite(value(r,s.scope))&&r.groups?.[s.scope]!=null);
    const seg=[];
    for(const r of pts){const g=seg[seg.length-1],last=g?.[g.length-1];if(!last||D(r.date)-D(last.date)!==dayMs||r.groups[s.scope]!==last.groups[s.scope])seg.push([r]);else g.push(r)}
    // Only join consecutive calendar dates with the same validated measurement basis.
    const first=pts[0],last=pts[pts.length-1],end=data.through;
    const nMissing=first?Math.max(0,Math.round((D(end)-D(first.date))/dayMs)+1-pts.length):0;
    return {pts,seg,first,last,end,nMissing};
 }
 function trace(data,s){
    const {pts,seg,first,last,end,nMissing}=model(data,s);
    if(!pts.length)return '<div class="tl-empty"><strong>No verified observations in this period</strong><span>No balance is substituted. Try another period or series.</span></div>';
    const amt=r=>value(r,s.scope),values=pts.map(amt);const lo=Math.min(...values),hi=Math.max(...values),span=hi-lo;
    const padding=span>0?span*.13:Math.max(1,Math.abs(hi)*.012);
    const base=lo-padding,top=hi+padding,thru=D(end);
    const active=pts.find(p=>p.date===s.selected)||last; const activeI=pts.indexOf(active);
    const renderSvg=narrow=>{
      const w=Math.max(245,Math.min(1300,Number(s.paintWidth)||(narrow?320:520))),h=narrow?152:172,l=narrow?60:74,r=w-(narrow?18:22),u=14,b=h-23;
      const x=v=>thru>D(first.date)?l+(r-l)*(D(v)-D(first.date))/(thru-D(first.date)):(r+l)/2;
      const y=v=>b-(v-base)/(top-base)*(b-u);
      const svg=(t,attrs,content="")=>"<"+t+" "+attrs+">"+content+"</"+t+">";
      const line=(x1,y1,x2,y2,cls,extra="")=>svg("line",'class="'+cls+'" x1="'+x1+'" y1="'+y1+'" x2="'+x2+'" y2="'+y2+'" '+extra);
      const label=(px,py,t,anc="start")=>svg("text",'x="'+px+'" y="'+py+'" text-anchor="'+anc+'"',E(t));
      let content="";
      const levels=[base,(base+top)/2,top],shortLabels=levels.map(fmtShort);
      const labels=new Set(shortLabels).size===levels.length?shortLabels:levels.map(v=>M(Math.round(v)));
      const printed=new Set();
      levels.forEach((v,i)=>{content+=line(l,y(v),r,y(v),"tl-grid");if(!printed.has(labels[i])){content+=label(l-7,y(v)+4,labels[i],"end");printed.add(labels[i])}});
      for(const group of seg){if(group.length>1)content+=svg("polyline",'class="tl-line" points="'+group.map(p=>x(p.date)+","+y(amt(p))).join(" ")+'"');}
      content+=line(x(active.date),u,x(active.date),b,"tl-hair");
      for(const p of pts)content+=svg("circle",'class="tl-dot'+(p===active?' current':'')+'" cx="'+x(p.date)+'" cy="'+y(amt(p))+'" r="'+(p===active?5:3.3)+'"')+svg("circle",'class="tl-hit" data-tl-point="'+E(p.date)+'" cx="'+x(p.date)+'" cy="'+y(amt(p))+'" r="'+(narrow?14:12)+'"',svg("title","",E(day(p.date)+" · "+M(amt(p)))));
      content+=label(l,h-3,day(first.date))+ (first.date!==end?label(r,h-3,day(end),"end"):"");
      return svg("svg",'class="tl-svg '+(narrow?'tl-narrow':'tl-wide')+'" viewBox="0 0 '+w+" "+h+'" aria-hidden="true" focusable="false"',content);
    };
    const currentGroup=seg.find(g=>g.includes(active))||[active],prior=currentGroup[currentGroup.indexOf(active)-1];const delta=prior?amt(active)-amt(prior):null;
    const change=delta===null?"No comparable prior day":(delta>0?"+":"")+M(delta)+" vs "+day(prior.date);
    return '<div class="tl-plot" aria-label="Daily balance chart in Australian dollars"><div class="tl-key"><i></i>'+E(desc[s.scope])+' <span>· AUD</span></div>'+renderSvg(false)+renderSvg(true)+'</div>'+
    '<div class="tl-reading"><label for="tl-day">Capture <select id="tl-day" aria-label="Inspect a capture">'+pts.map(p=>'<option value="'+E(p.date)+'"'+(p===active?' selected':'')+'>'+E(day(p.date))+'</option>').join("")+'</select></label><output aria-live="polite"><b>'+M(amt(active))+'</b> <span>'+E(change)+'</span></output><div class="tl-arrows"><button type="button" data-tl-step="-1" aria-label="Previous capture"'+(activeI===0?' disabled':'')+'>‹</button><button type="button" data-tl-step="1" aria-label="Next capture"'+(activeI===pts.length-1?' disabled':'')+'>›</button></div></div>'+
    '<div class="tl-foot">'+pts.length+' verified '+(pts.length===1?'capture':'captures')+' · '+E(day(first.date))+(first.date!==last.date?'–'+E(day(last.date)):'')+
    (nMissing?' · '+nMissing+' '+(nMissing===1?'day':'days')+' without a verified value':'')+'<span>Balance change, not investment return.</span></div>';
 }
 const option=(v,name,def)=>'<option value="'+E(v)+'"'+(v===def?' selected':'')+'>'+E(name)+'</option>';
 function pin(data,stamp,amount){
    // Two GETs can straddle a replacement or a newer daily capture. Keep the five-
    // account chart anchored to the exact evidence used by the visible headline.
    if(!stamp||!Number.isFinite(amount))return {...data,pinNote:"Historical captures only; no aligned five-account estimate is available above.",pinned:null};
    const rows=data.rows||[],match=rows.find(r=>r.five_at===stamp&&r.five===amount);
    if(!match)return {...data,rows:rows.map(r=>({...r,five:null})),pinNote:"The history and headline captures differ. Refresh for a matched five-account chart.",pinned:null};
    const newer=rows.some(r=>r.date>match.date&&Number.isFinite(r.five));
    return {...data,rows:newer?rows.map(r=>r.date>match.date?{...r,five:null}:r):rows,
       pinNote:newer?"A newer capture arrived. Five-account history is pinned to "+day(match.date)+" to match the headline; refresh for the new reading.":"",pinned:match};
 }
 function section(data,s){
    if(s.scope==="compare")return StockRescue.chart(data,s);
    const opts=Object.entries(desc).map(([k,n])=>option(k,n,s.scope)).join("");
    return '<div class="tl-title"><div><p class="overline">BALANCE HISTORY</p><h2>Portfolio over time</h2></div><div class="tl-period" role="group" aria-label="History range">'+[["7","7D"],["30","30D"],["90","90D"],["all","1Y"]].map(([v,n])=>'<button type="button" data-tl-range="'+v+'" aria-pressed="'+String(s.range===v)+'">'+n+'</button>').join("")+'</div></div>'+
    '<div class="tl-select"><label for="tl-scope">Series</label><select id="tl-scope">'+opts+'</select></div>'+(s.scope==='five'&&data.pinNote?'<p class="tl-pin" role="status">'+E(data.pinNote)+'</p>':'')+trace(data,s)+
    '<details class="tl-evidence"><summary>Dates, values &amp; sources</summary><p>'+E(info[s.scope])+' Based on saved Sydney capture dates and dated RBA reference rates. No line spans missing dates or changes of basis. Up to 366 calendar days; this is not a return chart.</p>'+
    '<table><thead><tr><th>Date</th><th>Balance (AUD)</th><th>FX date</th></tr></thead><tbody>'+model(data,s).pts.slice().reverse().map(p=>'<tr><td>'+E(p.date)+'</td><td>'+M(value(p,s.scope))+'</td><td>'+E(p.fx)+'</td></tr>').join("")+'</tbody></table></details>';
 }
 function nativeRows(data,expected){
    const row=data.pinned;
    if(!expected||!row||row.five_at!==expected||!Number.isFinite(row.five))return;
    for(const tr of document.querySelectorAll(".desk-brokers tr[data-broker]")){
       const k=tr.getAttribute("data-broker");const parts=row.native[k]||[];if(!parts.length)continue;
       const cell=tr.querySelector(".glance-value");if(!cell||cell.querySelector(".tl-native"))continue;
       const n=document.createElement("small");n.className="tl-native";const label=parts.map(b=>(currency[b.currency]||b.currency+" ")+F(b.value)+(b.currency==='AUD'?' · AUD':' ÷ '+F(b.rate,b.rate<10?4:2))).join(" + ");n.textContent=label;
       n.title="Native balance (rounded) divided by foreign units per A$1 · "+row.fx;cell.appendChild(n);
    }
 }
 async function mount(){
    if(observer){observer.disconnect();observer=null;}if(resizeFrame){cancelAnimationFrame(resizeFrame);resizeFrame=0;}const node=document.getElementById("balance-timeline");if(!node)return;
    const gen=++serial;
    let data;try{data=await get("/api/portfolio/history");if(!data||data.schema!==1||!Array.isArray(data.rows))throw Error();}catch(e){if(document.getElementById("balance-timeline")===node)node.innerHTML='<div class="tl-empty"><strong>Balance history unavailable</strong><span>The current portfolio above is separate. Refresh to try again.</span></div>';return;}
    if(gen!==serial||document.getElementById("balance-timeline")!==node)return;
    data=pin(data,node.dataset.capture,node.dataset.amount===""?null:Number(node.dataset.amount));
    let width=node.clientWidth;
    const render=()=>{node.innerHTML=section(data,{...state,paintWidth:Math.max(245,node.clientWidth-44)})};
    if(typeof ResizeObserver!=="undefined"){
      observer=new ResizeObserver(entries=>{
        const measured=entries[0]?.contentRect?.width;
        if(!node.isConnected||!Number.isFinite(measured)||Math.abs(node.clientWidth-width)<2||resizeFrame)return;
        resizeFrame=requestAnimationFrame(()=>{
          resizeFrame=0;if(!node.isConnected||Math.abs(node.clientWidth-width)<2)return;width=node.clientWidth;
          const d=node.querySelector("details"),opened=d?.open,focus=node.contains(document.activeElement)?document.activeElement?.id:"";render();
          if(opened&&node.querySelector("details"))node.querySelector("details").open=true;
          if(focus)node.querySelector("#"+CSS.escape(focus))?.focus({preventScroll:true});
        });
      });observer.observe(node);
    }
    nativeRows(data,node.dataset.capture);StockDesk.native(data.pinned,node.dataset.capture);render();
    function update(k,v,focus){
       const opened=node.querySelector("details")?.open;if(k!=="selected")state.selected="";state[k]=v;render();
       if(opened&&node.querySelector("details"))node.querySelector("details").open=true;
       if(focus){const t=node.querySelector(focus);(t&&!t.disabled?t:node.querySelector("#tl-day,#px-date"))?.focus({preventScroll:true})}
    }
    node.addEventListener("change",e=>{if(e.target.id==="tl-scope")update("scope",e.target.value,"#tl-scope");if(e.target.id==="tl-day"||e.target.id==="px-date")update("selected",e.target.value,"#"+e.target.id)});
    node.addEventListener("click",e=>{
      const btn=e.target.closest("[data-tl-range],[data-tl-step],[data-tl-point],[data-px-mode],[data-px-highlight],[data-px-step],[data-px-capture]");
      if(!btn)return;
      if(btn.dataset.tlRange){const v=btn.dataset.tlRange;update("range",v,'[data-tl-range="'+v+'"]');}
      else if(btn.dataset.tlStep){const list=model(data,state).pts,sel=node.querySelector("#tl-day")?.value,idx=list.findIndex(r=>r.date===sel)+Number(btn.dataset.tlStep);if(list[idx])update("selected",list[idx].date,'[data-tl-step="'+btn.dataset.tlStep+'"]')}
      else if(btn.dataset.tlPoint)update("selected",btn.dataset.tlPoint,null);
      else if(btn.dataset.pxMode)update("mode",btn.dataset.pxMode,'[data-px-mode="'+btn.dataset.pxMode+'"]');
      else if(btn.dataset.pxHighlight){
       const k=btn.dataset.pxHighlight,current=state.selected;
       state.highlight=state.highlight===k?"":k;
       update("selected",current,'[data-px-highlight="'+k+'"]');
      }
      else if(btn.dataset.pxCapture)update("selected",btn.dataset.pxCapture,null);
      else if(btn.dataset.pxStep){
       const view=StockRescue.comparison(data,state),idx=(view?.shown.indexOf(view.focus)??-1)+Number(btn.dataset.pxStep);
       if(view?.shown[idx])update("selected",view.shown[idx].date,"#px-date");
      }
    });
 }
 return {mount,model,section,pin};
})();

/* One searchable doorway into existing views; never starts a report. */
(()=>{
 const pages=[
  ["dashboard","Portfolio dashboard","Portfolio","Account values, daily balance history, FX, open P&L"],
  ["holdings","Portfolio Lens","Portfolio","Broker, holding, cost, market price, unrealized profit and loss"],
  ["analysis/1","Global portfolio dashboard · #1","Portfolio","Latest report and five-account history"],
  ["analysis/2","India portfolio dashboard · #2","Portfolio","Angel One Demat positions and scope"],
  ["analysis/3","Portfolio analytics · #3","Portfolio","Longer four-account archive and daily dates"],
  ["analysis/4a","Comparable holdings movement · #4a","Portfolio","Price change attribution"],
  ["analysis/4c","Holdings analysis · #4c","Portfolio","Per holding and broker"],
  ["menu","Engine menu","Engine","Search all CLI options, reports and actions"],
  ["signals","WIN19 scoring","Engine","Stock signals, thresholds and signal history · #14"],
  ["sell","Sell review","Engine","Latest guarded diagnostics · #15"],
  ["alerts","Alerts & delivery","Engine","Saved triggers and delivery receipts"],
  ["protection","IBKR protection","Engine","Saved risk coverage, draft"],
  ["moomoo-trail","Moomoo Australia ATR","Engine","Account-wide observed status and stop references"],
  ["paper","Stock paper trading","Research","Simulated stock portfolio and exits"],
  ["benchmark","VectorBT & benchmarks","Research","Compare dated backtest outcomes"],
  ["execution","Auto Trader audit","Research","Read recorded execution evidence"],
  ["options","Options lab","Research","Paper strategy comparison"],
  ["discovery","US discovery","Research","Stock options coverage"],
  ["runs","My reports","Reports","Immutable dated outputs"],
  ["reports","Source archive","Reports","Open original files"],
  ["systems","Engine health","Operations","Service status, data freshness"],
  ["analysis/4","Report analytics · #4","Operations","Job history and recent successes"]
 ];
 if(typeof document==="undefined")return;const btn=document.getElementById("jump-open"),dialog=document.getElementById("jump-dialog"),input=document.getElementById("jump-query"),list=document.getElementById("jump-list");if(!btn||!dialog||!input||!list)return;
 const close=()=>dialog.close(),reset=()=>{input.value="";paint()};
 function paint(){const q=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean),matches=pages.filter(row=>q.every(t=>row.join(" ").toLowerCase().includes(t)));list.replaceChildren();
  if(!matches.length){const p=document.createElement("p");p.textContent="No matching view. Try a broker, report number or task.";list.append(p);return}
  for(const [slug,name,group,detail] of matches){const a=document.createElement("a");a.href="#"+slug;a.className="jump-result";
   const title=document.createElement("strong"),tag=document.createElement("small"),hint=document.createElement("span");title.textContent=name;tag.textContent=group;hint.textContent=detail;a.append(title,tag,hint);list.append(a)}
 }
 function open(){if(!dialog.open){reset();dialog.showModal();input.focus()}}
 btn.addEventListener("click",open);document.getElementById("jump-close").addEventListener("click",close);input.addEventListener("input",paint);
 list.addEventListener("click",e=>{if(e.target.closest("a"))close()});dialog.addEventListener("click",e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close()}});
 document.addEventListener("keydown",e=>{if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==="k"){e.preventDefault();if(dialog.open)close();else open();return}
 if(!dialog.open)return;const links=Array.from(list.querySelectorAll("a"));if(e.key==="Enter"&&e.target===input&&links[0]){e.preventDefault();links[0].click()}
 if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();let i=links.indexOf(document.activeElement)+(e.key==="ArrowDown"?1:-1);if(i<0){input.focus();return}links[Math.min(i,links.length-1)]?.focus()}});
})();

