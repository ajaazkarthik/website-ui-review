"use strict";
(()=>{
 const svg=document.getElementById("listing-map"), panel=document.getElementById("listing-map-selection");
 if(!svg||!panel)return;
 const ns="http://www.w3.org/2000/svg",full=svg.dataset.full.split(" ").map(Number);
 const pins=[...svg.querySelectorAll(".listing-pin")].map(el=>({el,x:+el.dataset.x,y:+el.dataset.y,r:+el.dataset.radius,m:JSON.parse(el.dataset.meta)}));
 const layer=document.createElementNS(ns,"g");svg.append(layer);
 const view=()=>svg.getAttribute("viewBox").split(/\s+/).map(Number);
 function node(tag,t){const e=document.createElement(tag);if(t!==undefined)e.textContent=t;return e;}
 function select(ps){
  panel.replaceChildren(node("h3",ps.length===1?ps[0].m.address:ps.length+" nearby properties"));
  for(const p of ps){
   const m=p.m,box=node("div");box.className="pin-detail";
   if(ps.length>1)box.append(node("h4",m.address));
   box.append(node("p",m.kind+" · "+m.group+(m.rank?" · program’s rank "+m.rank:"")),node("strong",m.pct+" · "+m.delta),node("p",m.initial+" → "+m.current),node("p",m.cuts+" cuts · "+m.rises+" rises · "+m.other+" other events"),node("small",m.quality));
   const a=node("a","Open full property →");a.href=m.url;box.append(a);panel.append(box);
  }
 }
 function draw(){
  const mat=svg.getScreenCTM();if(!mat||!mat.a)return;
  const scale=Math.abs(mat.a),groups=new Map();layer.replaceChildren();
  for(const p of pins){p.el.removeAttribute("display");p.el.querySelector("circle").setAttribute("r",p.r/scale);
   const k=Math.floor(p.x*scale/29)+":"+Math.floor(p.y*scale/29);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(p);
  }
  for(const ps of groups.values()){
   if(ps.length===1)continue;
   for(const p of ps)p.el.setAttribute("display","none");
   const x=ps.reduce((s,p)=>s+p.x,0)/ps.length,y=ps.reduce((s,p)=>s+p.y,0)/ps.length;
   const g=document.createElementNS(ns,"g");g.setAttribute("class","listing-cluster");g.setAttribute("tabindex","0");g.setAttribute("role","button");g.setAttribute("aria-label",ps.length+" nearby properties");
   const c=document.createElementNS(ns,"circle");c.setAttribute("cx",x);c.setAttribute("cy",y);c.setAttribute("r",(12+Math.min(5,Math.sqrt(ps.length)))/scale);c.setAttribute("fill","#435e71");
   const t=document.createElementNS(ns,"text");t.setAttribute("x",x);t.setAttribute("y",y+4/scale);t.setAttribute("font-size",11/scale);t.setAttribute("text-anchor","middle");t.textContent=ps.length;
   g.append(c,t);layer.append(g);
   const click=()=>select(ps);g.addEventListener("click",click);g.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();click();}});
  }
 }
 function set(v){svg.setAttribute("viewBox",v.join(" "));draw();}
 function zoom(f){const [x,y,w,h]=view(),nw=w*f,nh=h*f;if(nw<2||nw>4000)return;set([x+(w-nw)/2,y+(h-nh)/2,nw,nh]);}
 for(const p of pins)p.el.addEventListener("click",e=>{if(e.ctrlKey||e.metaKey)return;e.preventDefault();select([p]);});
 document.querySelectorAll("[data-map-action]").forEach(b=>b.addEventListener("click",()=>{const a=b.dataset.mapAction;if(a==="in")zoom(.65);else if(a==="out")zoom(1.5);else set(full);}));
 let drag=null;
 svg.addEventListener("pointerdown",e=>{if(e.button!==0||e.target.closest(".listing-pin,.listing-cluster"))return;const m=svg.getScreenCTM();if(!m)return;drag={x:e.clientX,y:e.clientY,v:view(),s:m.a,id:e.pointerId};svg.setPointerCapture(e.pointerId);});
 svg.addEventListener("pointermove",e=>{if(!drag||e.pointerId!==drag.id)return;const [x,y,w,h]=drag.v;set([x-(e.clientX-drag.x)/drag.s,y-(e.clientY-drag.y)/drag.s,w,h]);});
 svg.addEventListener("pointerup",()=>drag=null);svg.addEventListener("pointercancel",()=>drag=null);
 window.addEventListener("resize",draw);draw();
})();
