/* Pre-paint appearance bootstrap preserved from the original 18954 design. */
"use strict";
if(typeof document!=="undefined"&&document.documentElement.hasAttribute("data-theme")){
 (() => {
  const root=document.documentElement,key="stock-engine-appearance";
  const color={dark:"#0c1420",light:"#f3f6fa"};
  const normalize=mode=>mode==="light"?"light":"dark";
  let mode="dark",control;
  const render=value=>{
   mode=normalize(value);root.dataset.theme=mode;
   document.querySelector('meta[name="theme-color"]')?.setAttribute("content",color[mode]);
   control?.setAttribute("aria-checked",String(mode==="dark"));
  };
  try{mode=normalize(window.localStorage.getItem(key));}catch{}
  render(mode);
  window.addEventListener("storage",event=>{if(event.key===key||event.key===null)render(event.newValue);});
  document.addEventListener("DOMContentLoaded",()=>{
   control=document.getElementById("theme-toggle");if(!control)return;
   render(mode);control.hidden=false;
   control.addEventListener("click",()=>{
    render(mode==="dark"?"light":"dark");
    try{window.localStorage.setItem(key,mode);}catch{}
   });
  },{once:true});
 })();
}
