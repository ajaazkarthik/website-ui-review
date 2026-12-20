"use strict";
(() => {
  const svg=document.getElementById("suburb-map");
  if(!svg)return;
  const tip=document.getElementById("map-tooltip");
  const full=svg.dataset.full.split(" ").map(Number);
  const set=(v)=>svg.setAttribute("viewBox",v.join(" "));
  const view=()=>Array.from(svg.getAttribute("viewBox").split(/\s+/),Number);
  function zoom(f){
    let [x,y,w,h]=view(),nw=w*f,nh=h*f;
    if(nw<85||nw>2200)return;
    set([x+(w-nw)/2,y+(h-nh)/2,nw,nh]);
  }
  document.querySelectorAll("[data-map-action]").forEach(b=>b.addEventListener("click",()=>{
    const a=b.dataset.mapAction;
    if(a==="in")zoom(.7);else if(a==="out")zoom(1.4);else if(a==="reset")set(full);
    else if(a==="west")set([180,85,485,359]);
    else if(a==="south")set([330,370,485,359]);
  }));
  svg.querySelectorAll(".map-marker").forEach(a=>{
    const show=()=>{tip.textContent=a.dataset.summary;};
    a.addEventListener("pointerenter",show);a.addEventListener("focus",show);
  });
  let drag=null;
  svg.addEventListener("pointerdown",e=>{
    if(e.button!==0||e.target.closest("a"))return;
    const m=svg.getScreenCTM();if(!m)return;
    drag={x:e.clientX,y:e.clientY,v:view(),scale:m.a,id:e.pointerId};
    svg.setPointerCapture(e.pointerId);svg.classList.add("dragging");
  });
  svg.addEventListener("pointermove",e=>{
    if(!drag||drag.id!==e.pointerId)return;
    let [x,y,w,h]=drag.v;
    set([x-(e.clientX-drag.x)/drag.scale,y-(e.clientY-drag.y)/drag.scale,w,h]);
  });
  const stop=()=>{drag=null;svg.classList.remove("dragging");};
  svg.addEventListener("pointerup",stop);svg.addEventListener("pointercancel",stop);
})();
