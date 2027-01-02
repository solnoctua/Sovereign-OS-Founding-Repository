"use strict";
// Every request to the API goes through here (ADR-0019, PROPOSED). The session token exists only inside this closure:
// no browser storage (ADR-0008 §6), no address, no DOM. A reload therefore locks the page until a new one-time link is
// opened. While the page is locked, requests wait; the draft and the open conversation stay in the tab.

// HMAC-SHA-256 (FIPS 180-4, RFC 2104) as hex. Browsers may keep crypto.subtle from http:// pages, even on this computer,
// so the page does not depend on it. The browser tests compare this with Python's hmac.
const SHA256_K=new Uint32Array([
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]);
function sha256(bytes){
  const h=new Uint32Array([0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]),w=new Uint32Array(64);
  const padded=new Uint8Array((bytes.length+72>>6)*64),view=new DataView(padded.buffer),turn=(x,n)=>x>>>n|x<<32-n;
  padded.set(bytes);padded[bytes.length]=0x80;
  view.setUint32(padded.length-8,Math.floor(bytes.length/0x20000000));view.setUint32(padded.length-4,bytes.length<<3);
  for(let at=0;at<padded.length;at+=64){
    for(let i=0;i<16;i++)w[i]=view.getUint32(at+4*i);
    for(let i=16;i<64;i++){const a=w[i-15],b=w[i-2];w[i]=w[i-16]+(turn(a,7)^turn(a,18)^a>>>3)+w[i-7]+(turn(b,17)^turn(b,19)^b>>>10)}
    let [a,b,c,d,e,f,g,z]=h;
    for(let i=0;i<64;i++){
      const one=z+(turn(e,6)^turn(e,11)^turn(e,25))+(e&f^~e&g)+SHA256_K[i]+w[i]|0,two=(turn(a,2)^turn(a,13)^turn(a,22))+(a&b^a&c^b&c)|0;
      z=g;g=f;f=e;e=d+one|0;d=c;c=b;b=a;a=one+two|0;
    }
    [a,b,c,d,e,f,g,z].forEach((value,i)=>{h[i]+=value});
  }
  const out=new Uint8Array(32);h.forEach((value,i)=>new DataView(out.buffer).setUint32(4*i,value));return out;
}
function hmacSha256(key,text){
  const encoder=new TextEncoder(),block=new Uint8Array(64);let bytes=encoder.encode(key);
  if(bytes.length>64)bytes=sha256(bytes);
  block.set(bytes);
  const pass=(pad,data)=>{const all=new Uint8Array(64+data.length);all.set(block.map(b=>b^pad));all.set(data,64);return sha256(all)};
  return [...pass(0x5c,pass(0x36,encoder.encode(text)))].map(b=>b.toString(16).padStart(2,"0")).join("");
}

const SovereignAccess=(()=>{
  const COMMAND="python -m sovereign open",NOT_A_LINK="That is not a complete Sovereign link. It ends in #code=…&key=…";
  const IMPOSTOR="Another program answered at Sovereign's address. Your text was not sent to it. Check that Sovereign is running before you unlock.";
  let token=null,key=null,opening=0,dialog=null,note=null,release=null,unlocked=new Promise(done=>{release=done});
  // A paired phone (ADR-0032). Sovereign has an HTTPS address only there. The passkey stays in the phone; this page
  // keeps nothing, so a reload asks for Face ID again.
  const PHONE=location.protocol==="https:";
  const b64=buffer=>btoa(String.fromCharCode(...new Uint8Array(buffer))).replace(/\+/g,"-").replace(/\//g,"_").replace(/=+$/,"");
  const bytes=text=>Uint8Array.from(atob(text.replace(/-/g,"+").replace(/_/g,"/")),c=>c.charCodeAt(0));
  const post=(path,body)=>fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),cache:"no-store"});
  const detail=async r=>{let data=null;try{data=await r.json()}catch{}return typeof data?.detail==="string"?data.detail:"Sovereign did not answer. Is your computer awake and online?"};
  let pairing=null;
  async function withPhone(work){
    const button=dialog.querySelector("#phone-unlock");button.disabled=true;note.textContent="";
    let message="Sovereign did not answer. Is your computer awake, and is Tailscale connected on this phone?";
    try{message=await work()}
    catch(e){if(e instanceof DOMException)message=e.name==="InvalidStateError"?"This phone is already paired. Unlock it instead.":"Face ID was cancelled or is not available. Try again."}
    button.disabled=false;
    if(message)note.textContent=message;else{pairing=null;release();dialog.close()}
  }
  const pair=([,code,linkKey])=>withPhone(async()=>{
    const made=await navigator.credentials.create({publicKey:{challenge:new TextEncoder().encode(code),rp:{id:location.hostname,name:"VELA"},
      user:{id:crypto.getRandomValues(new Uint8Array(16)),name:"VELA on "+location.hostname.split(".")[0],displayName:"VELA"},
      pubKeyCredParams:[{type:"public-key",alg:-7}],attestation:"none",timeout:60000,
      authenticatorSelection:{authenticatorAttachment:"platform",residentKey:"required",userVerification:"required"}}});
    const r=await post("/api/session/pair",{code,name:/iPad/.test(navigator.userAgent)?"iPad":/iPhone/.test(navigator.userAgent)?"iPhone":"Phone",
      client_data:b64(made.response.clientDataJSON),authenticator_data:b64(made.response.getAuthenticatorData())});
    if(!r.ok){pairing=null;offer();return detail(r)}
    const data=await r.json();
    if(data?.proof!==proofOf(linkKey,`${data?.token}:${data?.proof_key}`))return IMPOSTOR;
    key=data.proof_key;token=data.token;
  });
  const unlock=()=>withPhone(async()=>{
    const asked=await post("/api/session/challenge",{});
    if(!asked.ok)return detail(asked);
    const {challenge,credentials}=await asked.json();
    if(!credentials.length)return "No phone is paired. On your computer, run: python -m sovereign phone pair";
    const got=await navigator.credentials.get({publicKey:{challenge:new TextEncoder().encode(challenge),rpId:location.hostname,userVerification:"required",timeout:60000,
      allowCredentials:credentials.map(id=>({type:"public-key",id:bytes(id)}))}});
    const r=await post("/api/session/phone",{code:challenge,credential:b64(got.rawId),client_data:b64(got.response.clientDataJSON),
      authenticator_data:b64(got.response.authenticatorData),signature:b64(got.response.signature)});
    if(!r.ok)return detail(r);
    const data=await r.json();key=data.proof_key;token=data.token;
  });
  function offer(){
    dialog.querySelector("h1").textContent=pairing?"Pair this phone":"Locked";
    dialog.querySelector("#phone-unlock").textContent=pairing?"Pair with Face ID":"Unlock with Face ID";
    dialog.querySelector("#phone-help").textContent=pairing?"This phone will be able to open VELA on your computer. You can remove it there at any time."
      :"Your conversations and memory stay on your computer. New phone? On the computer, run: python -m sovereign phone pair";
  }
  function phoneDialog(){
    dialog=make("dialog");dialog.id="locked";dialog.className="phone";dialog.setAttribute("aria-labelledby","locked-title");
    const title=make("h1"),help=make("p"),open=make("button");
    title.id="locked-title";help.id="phone-help";open.id="phone-unlock";open.type="button";
    note=make("p");note.id="locked-note";note.setAttribute("role","status");
    open.addEventListener("click",()=>pairing?pair(pairing):unlock());     // a tap: iPhones ask for one before Face ID
    dialog.append(title,help,open,note);
  }
  const make=(tag,text)=>{const node=document.createElement(tag);if(text)node.textContent=text;return node};
  function stay(){
    // Escape must not uncover the page behind it.
    dialog.addEventListener("cancel",e=>e.preventDefault());
    dialog.addEventListener("close",()=>{if(!token)dialog.showModal()});
    document.body.append(dialog);
  }
  function show(message){
    if(!dialog&&PHONE){phoneDialog();stay()}
    if(!dialog){
      dialog=make("dialog");dialog.id="locked";dialog.setAttribute("aria-labelledby","locked-title");
      const title=make("h1","Locked"),command=make("code",COMMAND),form=make("form"),label=make("label","Or paste the link here"),input=make("input"),open=make("button","Unlock");
      title.id="locked-title";input.id="locked-link";label.htmlFor=input.id;input.autocomplete="off";input.spellcheck=false;open.type="submit";
      note=make("p");note.id="locked-note";note.setAttribute("role","status");
      form.append(label,input,open);
      form.addEventListener("submit",e=>{e.preventDefault();const link=parts(input.value);input.value="";
        if(link)exchange(link);else note.textContent=NOT_A_LINK});
      dialog.append(title,make("p","This page keeps no key, so a reload or a restart locks it. Your saved conversations and memory are safe on this computer."),
        make("p","In the terminal where Sovereign is running, press Enter. Or run this in another terminal, in the project folder:"),command,
        make("p","It opens a fresh link that works once, for 60 seconds. Started with sovereign-dev.py? Use its own open command instead: python3.12 scripts/sovereign-dev.py open"),form,note);
      stay();
    }
    if(PHONE)offer();
    if(message||!dialog.open)note.textContent=message||"";      // a waiting request does not wipe the reason
    if(!dialog.open)dialog.showModal();
  }
  function lock(message){
    if(token){token=key=null;unlocked=new Promise(done=>{release=done})}
    show(message);
  }
  const parts=text=>/#code=([A-Za-z0-9._-]{1,200})&key=([0-9a-f]{64})$/.exec(text.trim());
  const proofOf=(secret,value)=>hmacSha256(secret,"sovereign.server-proof.v1:"+value);
  // The link's key is never sent. Only the Sovereign that the link was made for can sign the token and key it returns.
  async function exchange([,code,linkKey]){
    let message="Sovereign did not answer. Is it running?";opening++;
    try{
      const r=await fetch("/api/session",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({code})});
      const data=await r.json();
      if(r.ok&&data?.proof===proofOf(linkKey,`${data?.token}:${data?.proof_key}`)){
        key=data.proof_key;token=data.token;release();dialog?.close();return;
      }
      message=r.ok?IMPOSTOR:typeof data.detail==="string"?data.detail:"This link could not be used.";
    }catch{}finally{opening--}
    if(!token)show(message);        // a stale link never locks a page that is open
  }
  function takeCode(){
    if(PHONE){
      if(!location.hash.startsWith("#pair="))return;
      pairing=/#pair=([A-Za-z0-9._-]{1,200})&key=([0-9a-f]{64})$/.exec(location.hash);
      history.replaceState(null,"",location.pathname+location.search);
      if(token&&pairing){pairing=null;return}                  // already open here
      show(pairing?"":"That is not a complete pairing code. Scan it again.");return;
    }
    if(!location.hash.startsWith("#code="))return;
    const link=parts(location.hash);
    history.replaceState(null,"",location.pathname+location.search);
    if(link)exchange(link);else if(!token)show(NOT_A_LINK);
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
  const unsent=message=>Object.assign(new Error(message),{status:401});   // a refusal: the vault is certainly unchanged
  async function prove(used,signal){
    const nonce=[...crypto.getRandomValues(new Uint8Array(32))].map(b=>b.toString(16).padStart(2,"0")).join(""),expected=proofOf(key,nonce);
    const response=await fetch("/api/session/proof",{headers:{Authorization:`Bearer ${used}`,"X-Sovereign-Nonce":nonce},signal,cache:"no-store"});
    if(response.status===401){await response.body?.cancel();return false}
    let data=null;try{data=await response.json()}catch(e){if(signal?.aborted)throw e}
    if(data?.proof===expected)return true;
    if(token===used)lock(IMPOSTOR);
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
  // The number that grows with every removal in the vault, or null. The page asks for it every second, so
  // it goes without the proof: the request carries nothing but the session, as the proof itself does, and the answer
  // is only a reason to ask again in the usual way. The server does not count it as use of the session.
  async function changes(){
    if(!token)return null;
    const used=token,response=await fetch("/api/changes",{headers:{Authorization:`Bearer ${used}`},cache:"no-store"});
    if(response.status===401){await response.body?.cancel();if(token===used)lock("This session ended.");return null}
    const found=response.ok?(await response.json())?.changes:null;
    return Number.isSafeInteger(found)?found:null;
  }
  async function download(path,filename){
    const response=await request(path);
    if(!response.ok){let data=null;try{data=await response.json()}catch{}throw new Error(typeof data?.detail==="string"?data.detail:`HTTP ${response.status}`)}
    const url=URL.createObjectURL(await response.blob()),link=make("a");
    link.href=url;link.download=filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  window.addEventListener("hashchange",takeCode);   // the link pasted into this tab's address bar unlocks it in place
  takeCode();
  return Object.freeze({fetch:request,download,changes,phone:PHONE});
})();
