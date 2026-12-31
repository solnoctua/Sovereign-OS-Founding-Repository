"use strict";
// Every request to the API goes through here (ADR-0019, PROPOSED). The session token exists only inside this closure:
// no browser storage (ADR-0008 §6), no address, no DOM. A reload therefore locks the page until a new one-time link is
// opened. While the page is locked, requests wait; the draft and the open conversation stay in the tab.
const SovereignAccess=(()=>{
  const COMMAND="python -m sovereign open";
  let token=null,key=null,opening=0,dialog=null,note=null,release=null,unlocked=new Promise(done=>{release=done});
  const make=(tag,text)=>{const node=document.createElement(tag);if(text)node.textContent=text;return node};
  function show(message){
    if(!dialog){
      dialog=make("dialog");dialog.id="locked";dialog.setAttribute("aria-labelledby","locked-title");
      const title=make("h1","Locked"),command=make("code",COMMAND),form=make("form"),label=make("label","Or paste the link here"),input=make("input"),open=make("button","Unlock");
      title.id="locked-title";input.id="locked-link";label.htmlFor=input.id;input.autocomplete="off";input.spellcheck=false;open.type="submit";
      note=make("p");note.id="locked-note";note.setAttribute("role","status");
      form.append(label,input,open);
      form.addEventListener("submit",e=>{e.preventDefault();const code=codeIn(input.value);input.value="";
        if(code)exchange(code);else note.textContent="That is not a Sovereign link. It ends in #code=…"});
      dialog.append(title,make("p","This page keeps no key, so a reload or a restart locks it. Your saved conversations and memory are safe on this computer."),
        make("p","In the terminal where Sovereign is running, press Enter. Or run this in another terminal, in the project folder:"),command,
        make("p","It opens a fresh link that works once, for 60 seconds. Started with sovereign-dev.py? Use its own open command instead: python3.12 scripts/sovereign-dev.py open"),form,note);
      // Escape must not uncover the page behind it.
      dialog.addEventListener("cancel",e=>e.preventDefault());
      dialog.addEventListener("close",()=>{if(!token)dialog.showModal()});
      document.body.append(dialog);
    }
    if(message||!dialog.open)note.textContent=message||"";      // a waiting request does not wipe the reason
    if(!dialog.open)dialog.showModal();
  }
  function lock(message){
    if(token){token=key=null;unlocked=new Promise(done=>{release=done})}
    show(message);
  }
  const codeIn=text=>/#code=([A-Za-z0-9._-]{1,200})$/.exec(text.trim())?.[1];
  async function exchange(code){
    let message="Sovereign did not answer. Is it running?";opening++;
    try{
      const r=await fetch("/api/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code})});
      const data=await r.json();
      if(r.ok&&typeof data.token==="string"){
        key=await crypto.subtle.importKey("raw",encoder.encode(data.proof_key),{name:"HMAC",hash:"SHA-256"},false,["sign"]);
        token=data.token;release();dialog?.close();return;
      }
      message=typeof data.detail==="string"?data.detail:"This link could not be used.";
    }catch{}finally{opening--}
    if(!token)show(message);        // a stale link never locks a page that is open
  }
  function takeCode(){
    const code=codeIn(location.hash);if(!code)return;
    history.replaceState(null,"",location.pathname+location.search);
    exchange(code);
  }
  function waiting(signal){
    if(!signal)return unlocked;
    return new Promise((done,fail)=>{
      const stop=()=>fail(new DOMException("Aborted","AbortError"));
      if(signal.aborted){stop();return}
      signal.addEventListener("abort",stop,{once:true});
      unlocked.then(()=>{signal.removeEventListener("abort",stop);done()});
    });
  }
  // After Sovereign stops, another program, even another account's, can take its address. Before every request the server
  // must answer a fresh challenge with a key it gave this page once and that is never sent again.
  const encoder=new TextEncoder(),hex=bytes=>[...new Uint8Array(bytes)].map(b=>b.toString(16).padStart(2,"0")).join("");
  const unsent=message=>Object.assign(new Error(message),{status:401});   // a refusal: the vault is certainly unchanged
  async function prove(used,signal){
    const nonce=hex(crypto.getRandomValues(new Uint8Array(32))),expected=crypto.subtle.sign("HMAC",key,encoder.encode("sovereign.server-proof.v1:"+nonce));
    const response=await fetch("/api/session/proof",{headers:{Authorization:`Bearer ${used}`,"X-Sovereign-Nonce":nonce},signal,cache:"no-store"});
    if(response.status===401){await response.body?.cancel();return false}
    let data=null;try{data=await response.json()}catch(e){if(signal?.aborted)throw e}
    if(data?.proof===hex(await expected))return true;
    if(token===used)lock("Another program answered at Sovereign's address. Your text was not sent to it. Check that Sovereign is running before you unlock.");
    throw unsent("Sovereign itself did not answer. Nothing was sent.");
  }
  // The check delays a change by one round trip. A tab closed in that moment would drop it, so the browser asks first.
  let changing=0;
  window.addEventListener("beforeunload",e=>{if(changing)e.preventDefault()});
  async function proveFor(change,used,signal){
    changing+=change;
    try{return await prove(used,signal)}finally{changing-=change}
  }
  async function request(path,options={}){
    const change=Boolean(options.method&&options.method!=="GET");
    if(!path.startsWith("/api/"))throw new Error("Only this application's own API is called with the session.");
    for(;;){
      if(!token){if(!opening)show();await waiting(options.signal)}
      const used=token;
      if(!await proveFor(change,used,options.signal)){if(token===used)lock("This session ended.");if(!change)continue;throw unsent("Locked. Nothing was sent. Unlock the page, then try again.")}
      const response=await fetch(path,{...options,headers:{...(options.headers||{}),Authorization:`Bearer ${used}`}});
      if(response.status!==401)return response;
      if(token===used)lock("This session ended.");
      // A refused read is asked again after unlocking. A refused change is reported: the person decides to repeat it.
      if(change)return response;
      await response.body?.cancel();
    }
  }
  async function download(path,filename){
    const response=await request(path);
    if(!response.ok){let data=null;try{data=await response.json()}catch{}throw new Error(typeof data?.detail==="string"?data.detail:`HTTP ${response.status}`)}
    const url=URL.createObjectURL(await response.blob()),link=make("a");
    link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  window.addEventListener("hashchange",takeCode);   // the link pasted into this tab's address bar unlocks it in place
  takeCode();
  return Object.freeze({fetch:request,download});
})();
