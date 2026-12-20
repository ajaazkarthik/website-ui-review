"use strict";
(()=>{
 const BASE="https://maps.six.nsw.gov.au/arcgis/rest/services/public/",credit="© State of New South Wales (Spatial Services)";
 const tiles=(n,max)=>L.tileLayer(BASE+n+"/MapServer/tile/{z}/{y}/{x}",{maxNativeZoom:max,maxZoom:20,attribution:credit});
 const el=(t,c,x)=>{const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e;};
 function info(ps,go){
  const box=el("div","mappop");if(ps.length>1)box.append(el("p","many",ps.length+" homes here"));
  for(const p of ps.slice(0,12)){
   const d=el("div","one"),h=el("a","name",(p.n?"Program’s rank "+p.n+" · ":"")+p.t);h.href=p.u;d.append(h,el("strong","",p.s));if(p.d)d.append(el("span","",p.d));
   if(p.sig&&ps.length===1){const w=el("div","sigs");for(const [n,l,v] of p.sig){const s=el("span","sig "+l);s.append(el("i"),document.createTextNode(" "+n+" "+v));w.append(s);}d.append(w);}
   for(const x of p.l||[])d.append(el("span","",x));
   if(p.q==="site")d.append(el("small","","Street number or development, not the exact unit"));
   const a=el("a","go",go);a.href=p.u;d.append(a);
   if(p.g){const g=el("a","go alt","Google Maps");g.href=p.g;g.target="_blank";g.rel="noopener noreferrer";d.append(g);}
   box.append(d);
  }
  return box;
 }
 for(const root of document.querySelectorAll(".realmap")){
  const pts=JSON.parse(root.dataset.points),mini=root.classList.contains("mini"),go=root.dataset.go||"Open home";
  const map=L.map(root,{scrollWheelZoom:!mini,minZoom:8});map.attributionControl.setPrefix(false);
  const street=tiles("NSW_Base_Map",19).addTo(map);
  L.control.layers({Street:street,Aerial:tiles("NSW_Imagery",20)},null,{collapsed:false}).addTo(map);L.control.scale({imperial:false}).addTo(map);
  const marks=pts.map(p=>{
   const big=p.r||0,ic=el("div","pin "+(p.c||(mini?"good":"none"))),b=el("b","",p.n||"");ic.append(b);
   const size=big?Math.round(big*2):26,m=L.marker([p.y,p.x],{icon:L.divIcon({html:ic,className:"pinwrap",iconSize:[size,size]}),title:p.t,alt:p.t,keyboard:true});
   m.p=p;m.ic=ic;m.addTo(map);
   if(!mini)m.on("click",()=>{const o=map.latLngToContainerPoint(m.getLatLng()),near=marks.filter(k=>map.latLngToContainerPoint(k.getLatLng()).distanceTo(o)<14).map(k=>k.p);near.sort((a,b)=>(b===p)-(a===p));const bb=L.latLngBounds(near.map(q=>[q.y,q.x]));if(near.length>3&&map.getZoom()<16&&bb.getNorthEast().distanceTo(bb.getSouthWest())>60){map.fitBounds(bb,{padding:[60,60],maxZoom:17});return;}L.popup({maxHeight:280,maxWidth:Math.min(280,root.clientWidth-110),autoPanPaddingTopLeft:[52,10],autoPanPaddingBottomRight:[10,10]}).setLatLng(m.getLatLng()).setContent(info(near,go)).openOn(map);});
   return m;
  });
  let routeLine=null;
  if(root.dataset.route){try{const rp=JSON.parse(root.dataset.route);if(Array.isArray(rp)&&rp.length>1)routeLine=L.polyline(rp,{color:"#0f4c45",weight:4,opacity:0.85,dashArray:"8 6"}).addTo(map);}catch(_){}}
  const fit=()=>{if(+root.dataset.zoom&&pts.length)map.setView([pts[0].y,pts[0].x],+root.dataset.zoom);else if(routeLine)map.fitBounds(routeLine.getBounds(),{padding:[32,32],maxZoom:15});else if(pts.length)map.fitBounds(pts.map(p=>[p.y,p.x]),{padding:[24,24],maxZoom:15});else map.setView([-33.81,151],10);};
  const near=()=>root.classList.toggle("near",map.getZoom()>=13);map.on("zoomend",near);fit();near();
  const box=root.previousElementSibling,bs=box&&box.classList.contains("maplayers")?[...box.querySelectorAll("button")]:[];
  const paint=n=>{for(const m of marks){const s=(m.p.sig||[]).find(x=>x[0]===n);m.ic.className="pin "+(s?s[1]:"none");}for(const b of bs)b.setAttribute("aria-pressed",String(b.dataset.layer===n));};
  for(const b of bs)b.addEventListener("click",()=>paint(b.dataset.layer));if(bs.length)paint(bs[0].dataset.layer);
 }
})();
