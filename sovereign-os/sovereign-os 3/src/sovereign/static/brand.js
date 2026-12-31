"use strict";
// VELA display identity (WP-02). This is the one place the product's visible name lives. It is display metadata
// only: Sovereign remains the engineering codename, and the identity a model receives is the reviewed, versioned
// prompt in identity.py, which this file never changes. The acronym expansion is provisional (founder supplement §1)
// and is shown only where the identity is described, never hard-coded through the interface.
const VELA_IDENTITY=Object.freeze({
  name:"VELA",
  codename:"Sovereign",
  expansion:Object.freeze({
    status:"provisional",
    fixed:Object.freeze({E:"Ecosystem"}),
    candidates:Object.freeze(["Verifiable Ecosystem for Learning and Agency","Vertex Ecosystem for Learning and Agency"])
  }),
  tagline:"Personal intelligence environment"
});

// Theme before first paint, from the system appearance. A saved choice is applied once /api/status loads: the interface keeps
// no browser storage (ADR-0008 §6, tests/test_policy_invariants.py); the choice is kept by the server.
(function(){
  const root=document.documentElement,query=window.matchMedia?.("(prefers-color-scheme: dark)");
  root.dataset.theme=query?.matches?"dark":"light";
  query?.addEventListener?.("change",e=>{if(!root.dataset.themeChosen)root.dataset.theme=e.matches?"dark":"light"});
  // The bar above the page on an iPhone (ADR-0032) follows whichever theme is shown: --surface-canvas in style.css.
  const bar=()=>{document.querySelector("meta[name=theme-color]").content=root.dataset.theme==="light"?"#FAF9F6":"#19252D"};
  bar();new MutationObserver(bar).observe(root,{attributeFilter:["data-theme"]});
})();
