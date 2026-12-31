"use strict";
// Sovereign browser UI. Conversations (ADR-0008, PROPOSED) live only in this tab's memory: this file uses no
// browser storage and the server stores no conversation. Every model-bound byte is compiled by the server's
// Context Compiler, and a cloud message is sent only after its exact preview is approved (ADR-0004).
const $=id=>document.getElementById(id);
const state={records:[],claims:[],claimsCursor:null,selected:new Set(),providers:[],editId:null,
  chats:[],activeId:null,query:"",forgotten:new Set(),draftFiles:[],draftWeb:true,
  files:{max_file_bytes:25*1024*1024,max_files:20,max_request_chars:5000000},
  conversation:{max_message_chars:16000,max_request_messages:64,max_question_chars:16000,retrieval_question_chars:2000}};
const PROVIDER_NAME={local:"Local · your vault only",kimi:"Kimi",openai:"OpenAI",anthropic:"Claude",openrouter:"OpenRouter",ollama:"Ollama · local inference","claude-subscription":"Claude · your subscription","chatgpt-subscription":"ChatGPT · your subscription"};
const providerName=id=>PROVIDER_NAME[id]||id;
const s=n=>n===1?"":"s";
function setStatus(message, bad=false){const p=$("capture-status");p.textContent=message;p.style.color=bad?"#e6a9a2":"#9ebda7"}
async function api(url, options={}){
  const r=await fetch(url,{...options,headers:{...(options.body?{"Content-Type":"application/json"}:{}),...(options.headers||{})}});
  if(!r.ok){
    let data=null;try{data=await r.json()}catch{data=null}
    const err=new Error(typeof data?.detail==="string"?data.detail:typeof data?.detail?.message==="string"?data.detail.message:`HTTP ${r.status}`);err.status=r.status;throw err;
  }
  // A success whose body cannot be read is an error, never an empty result: the request may have changed the vault,
  // so a vault change treats it as an unknown outcome (vaultChange). The message names no response content.
  try{return await r.json()}
  catch{const err=new Error(`The server's response (HTTP ${r.status}) could not be read.`);err.status=r.status;throw err}
}
function displayDate(date){return (date||"").slice(0,16).replace("T"," ")}
// A stored timestamp is shown as a date only when it is a complete, valid one (F-8): ASCII digits, a real calendar
// date and time and an offset, as the vault writes it. Malformed metadata never gets the look of a date.
const STORED=/^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.[0-9]{1,6})?(?:Z|[+-]([0-9]{2}):([0-9]{2}))$/;
function storedDate(value){
  const m=typeof value==="string"&&STORED.exec(value);if(!m)return null;
  // Checked field by field, as the compiler does: Date.UTC would map years 0-99 to 1900-1999 (F-8).
  const [y,mo,d,h,mi,se]=m.slice(1,7).map(Number),leap=y%4===0&&(y%100!==0||y%400===0);
  const days=[31,leap?29:28,31,30,31,30,31,31,30,31,30,31][mo-1];
  if(y<1||!days||d<1||d>days||h>23||mi>59||se>59)return null;
  if(m[7]!==undefined&&(Number(m[7])>23||Number(m[8])>59))return null;
  return `${value.slice(0,10)} ${value.slice(11,16)}`;
}
function el(type,className,text){const node=document.createElement(type);if(className)node.className=className;if(text!==undefined)node.textContent=text;return node}
function button(label,onClick,className="text-button"){const b=el("button",className,label);b.type="button";b.addEventListener("click",onClick);return b}
function listJoin(parts){return parts.length<2?parts.join(""):parts.slice(0,-1).join(", ")+" and "+parts[parts.length-1]}
function uid(){return globalThis.crypto?.randomUUID?crypto.randomUUID():Date.now().toString(36)+Math.random().toString(36).slice(2)}

// --- Conversations: saved by the server once a turn completes (ADR-0014); the tab shows and sends them -----------
// The tab never writes a turn: /api/ask stores a completed one from the bundle the server compiled. The tab only asks
// for titles, archiving and deletion, and loads saved conversations at start and when one is opened.
const saveIds=(chat,turn)=>({conversation_id:chat.id,turn_id:turn.id,...(turn.replaces?{replaces:turn.replaces}:{})});
function sync(chat,path,options){
  if(chat.fixture)return Promise.resolve(null);
  return api(`/api/conversations/${encodeURIComponent(chat.id)}${path||""}`,options).catch(e=>{
    if(e.status!==404)$("composer-note").textContent=`This change was not saved on this computer: ${e.message}`;return null});
}
// Model usage board. A vendor's own statement about the plan and Sovereign's own count are shown as separate lines:
// a count from here is never presented as the account's number.
const USAGE_WINDOW={five_hour:"5-hour window",seven_day:"7-day window",seven_day_opus:"7-day Opus window",seven_day_sonnet:"7-day Sonnet window",overage:"Extra usage"};
const USAGE_STATE={allowed:"within the limit",allowed_warning:"close to the limit",rejected:"limit reached"};
const compact=n=>n>=1e6?`${(n/1e6).toFixed(1)}M`:n>=1e3?`${(n/1e3).toFixed(1)}k`:String(n);
const clock=iso=>{const d=new Date(iso);return Number.isNaN(d.getTime())?"":d.toLocaleString([], {weekday:"short",hour:"numeric",minute:"2-digit"})};
function usageAccount(a){
  const box=el("div","usage-account");box.dataset.account=a.id;box.append(el("strong","",providerName(a.id)));
  const vendor=a.id.startsWith("chatgpt")?"OpenAI":"Claude";
  for(const r of a.reported){
    const parts=[USAGE_WINDOW[r.window]||r.window];
    if(typeof r.utilization==="number")parts.push(`${Math.round(r.utilization*100)}% used`);
    parts.push(USAGE_STATE[r.status]||r.status);
    if(r.resets_at)parts.push(`resets ${clock(r.resets_at)}`);
    box.append(el("span","usage-vendor",`${vendor} reported at ${clock(r.at)}: ${parts.join(" · ")}`));
    if(typeof r.utilization==="number"){const m=el("div","usage-meter"+(r.status==="allowed"?"":" high"));const bar=el("i");bar.style.width=`${Math.round(r.utilization*100)}%`;m.append(bar);box.append(m)}
  }
  if(a.limit_reached_at)box.append(el("span","usage-limit",`${vendor} refused a request for a usage limit at ${clock(a.limit_reached_at)}. No reset time was given.`));
  if(!a.reported.length&&a.billing==="subscription")box.append(el("span","",a.vendor_figure==="runtime"
    ?"Claude has not reported a plan limit since Sovereign started. It reports when the state changes."
    :"OpenAI does not tell apps how much of your plan is left. Its usage page has the real figure."));
  const c=a.counted,five=c.five_hours,week=c.seven_days,month=c.thirty_days;
  const tokens=week.input_tokens+week.output_tokens;
  box.append(el("span","",`Sent from here: ${five.answers} answer${s(five.answers)} in 5 hours · ${week.answers} in 7 days · ${month.answers} in 30 days`));
  if(week.answers)box.append(el("span","",`${compact(tokens)} tokens in 7 days`+(week.answers_without_token_counts?` (${week.answers_without_token_counts} answer${s(week.answers_without_token_counts)} came without a count)`:"")));
  if(a.manage_url){const link=el("a","",`Open ${vendor==="OpenAI"?"ChatGPT":vendor} usage page ↗`);link.href=a.manage_url;link.target="_blank";link.rel="noopener noreferrer";box.append(link)}
  return box;
}
async function loadUsage(){
  const body=$("usage-body");if(!body)return;
  try{
    const data=await api("/api/usage");body.replaceChildren();
    if(!data.accounts.length)body.append(el("p","usage-note","No model account is connected yet."));
    for(const a of data.accounts)body.append(usageAccount(a));
    if(data.accounts.length)body.append(el("p","usage-note",data.counted_scope));
  }catch(e){body.replaceChildren(el("p","usage-note",`Usage could not be loaded: ${e.message}`))}
}
function saveTitle(chat){return sync(chat,"",{method:"PATCH",body:JSON.stringify({title:chat.customTitle||null})})}
// The first saved turn creates the conversation on the server; a title chosen before it is sent then.
function afterSave(chat,saved){
  if(!saved?.stored)return;
  if($("usage")?.open)loadUsage();
  const first=!chat.saved;chat.saved=true;
  if(first&&chat.customTitle)saveTitle(chat);
}
function storedTurn(t){
  const turn={id:t.id,message:t.message,reply:t.reply,provider:t.provider,model:t.model,reportedModel:t.reported_model,usage:t.usage,
    status:t.kind==="local"?"local":"done",context:{included:t.included,excluded:[],recall:{included:t.recalled||[],excluded:[]}},pins:[],files:t.files||[],webUsed:t.web||null,web:!!t.web,visuals:true,options:{},seq:0,stored:true,refs:t.refs||[]};
  remember(turn);return turn;
}
async function loadConversations(){
  const data=await api("/api/conversations");
  state.chats=data.conversations.map(c=>({id:c.id,turns:[],loaded:false,saved:true,customTitle:c.custom_title,
    archived:!!c.archived_at,cleared:c.cleared,first:c.first_message,updated:Date.parse(c.updated_at)}));
}
async function openChat(chat){
  if(!chat.loaded){
    try{
      const data=await api(`/api/conversations/${encodeURIComponent(chat.id)}`);
      chat.turns=data.turns.map(storedTurn);for(const t of chat.turns)numberFiles(chat,t);chat.customTitle=data.custom_title;
      if(data.cleared)chat.turns.push({id:uid(),status:"cleared",count:data.cleared,reason:"forget",seq:0});
      chat.loaded=true;
    }catch(e){$("composer-note").textContent=`This conversation could not be opened: ${e.message}`;return}
  }
  state.draftWeb=true;state.activeId=chat.id;showView("chat");drawChatList();drawChat();closeSidebar();
}
function archiveChat(chat,archived){
  chat.archived=archived;sync(chat,"",{method:"PATCH",body:JSON.stringify({archived})});
  if(archived&&state.activeId===chat.id)state.activeId=null;
  drawChatList();drawChat();
}
const PENDING=["preparing","review","blocked","sending"];
function activeChat(){return state.chats.find(c=>c.id===state.activeId)||null}
function pendingTurn(chat){return chat?.turns.find(t=>PENDING.includes(t.status))||null}
function titleOf(text){const line=text.replace(/\s+/g," ").trim();return line.length>60?line.slice(0,59)+"…":line}
// A conversation's title is derived, never stored: its first message still present. Clearing that message therefore
// clears the title in the header, the list and search, and no late completion can bring an old title back (F-6).
// A title the person typed (WP-01) is held in this tab like the conversation and is never sent to a model. Only an
// edited value is kept (opening and leaving the editor saves nothing), and clearing any message of the conversation
// clears it too, because a typed title can repeat that message (F-6).
const TITLE_MAX=120;
function chatTitle(chat){
  if(chat.customTitle)return chat.customTitle;
  if(!chat.loaded&&chat.first)return titleOf(chat.first);   // a saved conversation not opened yet
  const first=chat.turns.find(t=>t.status!=="cleared");
  return first?titleOf(first.message):chat.turns.length?"Conversation cleared":"New conversation";
}
function newChat(){
  const chat={id:uid(),turns:[],loaded:true,updated:Date.now(),provider:$("provider").value,model:$("model").value,web:state.draftWeb};
  state.draftWeb=true;
  state.chats.unshift(chat);state.activeId=chat.id;showView("chat");drawChatList();drawChat();$("message").focus();return chat;
}
function touch(chat){chat.updated=Date.now();state.chats.sort((a,b)=>b.updated-a.updated)}
function draw(chat){if(chat.id===state.activeId)drawChat();drawChatList()}

// Asynchronous results are fenced (ADR-0008 §6). Every preview, reply and local search a turn starts carries the
// turn's sequence number; it is accepted only while that conversation still exists, still holds that turn, and the
// number is unchanged. Clearing, cancelling, editing, deleting and any newer preparation move the number on, so a
// completion that arrives late (after a Forget, a deletion or a newer request) is dropped, never shown or reused.
function begin(turn){turn.seq=(turn.seq||0)+1;return turn.seq}
function current(chat,turn,seq){return state.chats.includes(chat)&&chat.turns.includes(turn)&&turn.seq===seq}
function retire(turn){turn.seq=(turn.seq||0)+1;turn.controller?.abort();turn.controller=null}

// Unicode-safe, bounded head-and-tail clipping (ADR-0008 §2, F-2): lengths are counted in code points as the server
// counts them, cuts fall on grapheme-cluster boundaries where the browser can segment text (never inside a surrogate
// pair), a visible marker says how much was left out, and text already within the bound is returned unchanged.
const GRAPHEMES=typeof Intl!=="undefined"&&Intl.Segmenter?new Intl.Segmenter(undefined,{granularity:"grapheme"}):null;
const omission=n=>`\n…[${n} characters omitted by Sovereign]…\n`;
function wellFormed(text){
  return typeof text.toWellFormed==="function"?text.toWellFormed():
    text.replace(/[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]/g,"�");
}
function clip(text,limit){
  text=wellFormed(text);
  const total=Array.from(text).length;
  if(total<=limit)return text;
  const pieces=GRAPHEMES?Array.from(GRAPHEMES.segment(text),g=>g.segment):Array.from(text);
  const budget=limit-Array.from(omission(total)).length,headBudget=Math.ceil(budget/2),tailBudget=budget-headBudget;
  let headEnd=0,head=0,tailStart=pieces.length,tail=0;
  while(headEnd<pieces.length){const n=Array.from(pieces[headEnd]).length;if(head+n>headBudget)break;head+=n;headEnd++}
  while(tailStart>headEnd){const n=Array.from(pieces[tailStart-1]).length;if(tail+n>tailBudget)break;tail+=n;tailStart--}
  return pieces.slice(0,headEnd).join("")+omission(total-head-tail)+pieces.slice(tailStart).join("");
}
// The earlier complete cloud exchanges a turn carries, oldest first, and how many eligible earlier messages this
// browser left out (its request limit) or shortened. Local, failed, pending and cleared turns never travel, and
// neither does any turn's compiled context: memory is compiled afresh for every message.
function historyBefore(chat,turn){
  const stop=chat.turns.findIndex(t=>t.id===(turn.replaces||turn.id));
  const limit=state.conversation.max_message_chars,cap=Math.floor(state.conversation.max_request_messages/2)*2;
  const eligible=chat.turns.slice(0,stop<0?chat.turns.length:stop).filter(t=>t.status==="done"&&t.provider!=="local"&&t.reply)
    .flatMap(t=>[{role:"user",content:t.message},{role:"assistant",content:t.reply,provider:t.provider}]);
  const kept=eligible.slice(-cap);let clipped=0;
  const history=kept.map(m=>{const content=clip(m.content,limit);if(content!==m.content)clipped++;return {...m,content}});
  return {history,trimmed:eligible.length-kept.length,clipped};
}
// The files a turn carries: those of the earlier cloud exchanges, then its own (ADR-0025). Each keeps the number it was
// first sent under, so [F2] stays the same file after an earlier exchange is removed. Files of a local search never travel.
function filesFor(chat,turn){
  const stop=chat.turns.findIndex(t=>t.id===(turn.replaces||turn.id));
  const earlier=chat.turns.slice(0,stop<0?chat.turns.length:stop).filter(t=>t.status==="done"&&t.provider!=="local").flatMap(t=>t.files||[]);
  return [...earlier.map(f=>({...f,earlier:true})),...(turn.files||[]).map(f=>({...f,earlier:false}))];
}
function numberFiles(chat,turn){
  if(!turn.files?.length)return;
  // Never a number another message's file holds or a remaining reply still cites, even if its file is gone.
  const others=chat.turns.filter(t=>t!==turn&&t.id!==turn.replaces),used=new Set(others.flatMap(t=>(t.files||[]).map(f=>f.number||0)));
  const cited=others.flatMap(t=>[...(t.reply||"").matchAll(/\[F(\d{1,3})\]/g)].map(m=>Number(m[1])));
  let n=Math.max(chat.fileTop||0,...used,...cited);
  turn.files=turn.files.map(f=>f.number&&!used.has(f.number)?f:{...f,number:++n});
  chat.fileTop=Math.max(n,...turn.files.map(f=>f.number));
}
const wireFiles=files=>files.map(({name,kind,text,note,earlier,number,pages})=>({name,kind,text,note:note||"",earlier:!!earlier,...(pages?.length?{pages}:{}),...(number?{number}:{})}));
const searchable=id=>!!state.providers.find(p=>p.id===id)?.web_search;
// The model may search unless the person switched it off for this conversation (ADR-0025). The switch lives in this tab:
// after a reload search is available again, and every approval is asked again too.
const webOn=chat=>chat.web!==false;
const webWanted=()=>activeChat()?webOn(activeChat()):state.draftWeb;
function cloudRequest(chat,turn){
  numberFiles(chat,turn);
  const files=wireFiles(filesFor(chat,turn));
  const {history,trimmed,clipped}=historyBefore(chat,turn);
  return {request:{question:turn.message,provider:turn.provider,...(turn.model?{model:turn.model}:{}),stream:!!turn.stream,options:turn.options||{},visuals:!!turn.visuals,source_ids:turn.pins,conversation:{history},conversation_id:chat.id,...(turn.recall===false?{recall:false}:{}),...(turn.web?{web:true}:{}),...(files.length?{files}:{})},trimmed,clipped};
}
// Which vault items a turn used (included) and listed (included or excluded), as kind-qualified keys kept apart
// from its displayed context: a record and a claim can share an id, and an earlier Forget may drop the display.
const itemKey=x=>`${x.type==="claim"?"claim":"record"}:${x.id}`;
function remember(turn){
  const ctx=turn.context||turn.plan;
  // An earlier conversation this turn quotes (ADR-0015) brings the vault items it depended on: Forget reaches both.
  const quoted=(ctx?.recall?.included||[]).flatMap(r=>r.refs||[]);
  // `refs`: a reopened turn's durable dependencies as the server holds them. They stand even when an item or a quoted
  // conversation can no longer be shown, so a later Forget still clears this turn in the tab as it does on the server.
  turn.used=[...new Set([...(ctx?.included||[]).map(itemKey),...quoted,...(turn.refs||[])])];turn.listed=[...turn.used,...(ctx?.excluded||[]).map(itemKey)];
}
const usesForgotten=turn=>(turn.used||[]).some(k=>state.forgotten.has(k));
const listsForgotten=turn=>(turn.listed||[]).some(k=>state.forgotten.has(k));
const REASONS={forget:"the first of them used memory you have since forgotten",
  claim:"the first of them used a claim you have since deleted",
  restore:"a trusted restore can change your vault, and this tab cannot tell which messages depended on what it changed",
  unknown:"a deletion or restore may have changed your vault, and this tab could not confirm whether it did"};
// Conservative suffix invalidation (ADR-0008 §6): Sovereign cannot trace every way later text repeats earlier text,
// so it clears the first affected turn and every turn after it: your messages, replies, previews and pending
// requests. Earlier turns stay. One content-free notice takes their place.
function invalidateFrom(chat,index,reason){
  const removed=chat.turns.slice(index);if(!removed.length)return;
  for(const t of removed)retire(t);
  const count=removed.reduce((n,t)=>n+(t.status==="cleared"?t.count:1),0);
  // A manual title can repeat any cleared message, and the tab cannot trace that, so clearing goes with it (F-6).
  if(chat.customTitle){chat.customTitle=null;saveTitle(chat)}
  chat.turns=[...chat.turns.slice(0,index),{id:uid(),status:"cleared",count,reason,seq:0}];
}
// A turn keeps for display only what is still in the vault: forgotten items are removed from its context and preview,
// whether it used them or only listed them, while the keys of what it used and listed stay, so a later Forget still
// finds it (F-5). In practice only listed items are removed here: a turn that used one is cleared with its suffix.
function scrub(turn,gone=state.forgotten){
  if(!(turn.listed||[]).some(k=>gone.has(k)))return;
  const keep=x=>!gone.has(itemKey(x));
  for(const key of ["context","plan"]){
    const ctx=turn[key];if(!ctx)continue;
    const included=ctx.included.filter(keep),excluded=ctx.excluded.filter(keep);
    turn[key]={...ctx,included,excluded,removed:(ctx.removed||0)+ctx.included.length-included.length+ctx.excluded.length-excluded.length};
  }
}
function finish(chat,turn){
  if(usesForgotten(turn))return invalidateFrom(chat,chat.turns.indexOf(turn),"forget");  // a Forget committed meanwhile
  scrub(turn);                                   // and an item it only listed that was forgotten meanwhile is not kept
  if(turn.status==="done"&&turn.model){const provider=state.providers.find(p=>p.id===turn.provider);if(provider){provider.completedModels??={};provider.completedModels[turn.model]=new Date().toISOString()}}
  if(turn.replaces){const old=chat.turns.find(t=>t.id===turn.replaces);if(old)handDown(chat,old);chat.turns=chat.turns.filter(t=>t.id!==turn.replaces);turn.replaces=null}
  touch(chat);
}
function overLimit(text){return [...text].length>state.conversation.max_question_chars}
function limitMessage(){
  const max=state.conversation.max_question_chars;
  return `This message is longer than ${max.toLocaleString()} characters, the limit for one message (count beside the box). Nothing was sent and your text is kept. Shorten or split it, or save the material as a text source in Memory (up to 10,000 characters per record) and pin it: eligible excerpts of pinned records are then offered in the usual context review, and sensitive records never leave this device.`;
}
async function send(){
  const text=$("message").value.trim();if(!text)return;
  if(overLimit(text)){updateComposer();$("message").focus();return}
  if(state.draftFiles.some(f=>f.status==="reading"))return;
  const files=state.draftFiles.filter(f=>f.status==="ready").map(f=>f.file);
  if(files.length&&$("provider").value==="local"){fileNotice("Local search reads your memory only. Choose a model to use these files, or remove them.");return}
  const chat=activeChat()||newChat();
  if(pendingTurn(chat)){updateComposer();return}
  // A failed regeneration can be retried only while it is the conversation's last exchange. Sending a new message
  // abandons it, so a later retry can never remove an exchange whose reply the new turns may repeat, together with
  // the record of what that exchange used (ADR-0008 §6.2).
  for(const t of chat.turns)if(t.replaces&&["error","interrupted"].includes(t.status))retire(t);
  chat.turns=chat.turns.filter(t=>!(t.replaces&&["error","interrupted"].includes(t.status)));
  const turn={id:uid(),message:text,provider:$("provider").value,model:$("model").value,options:modelSettings(),visuals:true,stream:selectedModel()?.capabilities?.streaming===true,pins:selectedRecords().map(r=>r.id),files,web:webOn(chat)&&searchable($("provider").value),status:"preparing"};
  chat.turns.push(turn);touch(chat);state.draftFiles=[];drawDraftFiles();
  $("message").value="";autosize();follow.on=true;draw(chat);
  await run(chat,turn);
}
function run(chat,turn,notice=null){return turn.provider==="local"?runLocal(chat,turn):prepare(chat,turn,notice)}
async function runLocal(chat,turn){
  // Local turns call no model and are never part of a cloud conversation (ADR-0008 §1).
  const seq=begin(turn);turn.status="sending";turn.error=null;draw(chat);const started=performance.now();
  try{
    const data=await api("/api/ask",{method:"POST",body:JSON.stringify({question:turn.message,provider:"local",source_ids:turn.pins,...(turn.files?.length?{conversation:{history:[]},files:wireFiles(turn.files)}:{}),...saveIds(chat,turn)})});
    if(!current(chat,turn,seq))return;
    Object.assign(turn,{context:data.context,receipt:data.receipt,ms:performance.now()-started,status:"local"});remember(turn);afterSave(chat,data.saved);finish(chat,turn);
  }catch(e){if(!current(chat,turn,seq))return;turn.status="error";turn.error=`Could not search your vault: ${e.message}`}
  draw(chat);
}
const STILL_HELD="Your vault still holds an item this tab treats as forgotten, after a deletion whose outcome it could not confirm. Nothing was sent, and nothing can be approved until it is resolved: delete it again in Memory and try again, or reload the page to start afresh.";
async function prepare(chat,turn,notice=null){
  // Compile and show exactly what this message would send; nothing leaves the device until it is approved.
  const seq=begin(turn);
  visualStates.delete(turn);
  Object.assign(turn,{status:"preparing",notice,error:null,plan:null,request:null,
    context:null,receipt:null,reply:"",usage:null,requestId:null,reportedModel:null,reportedUpstream:null,used:[],listed:[],webUsed:null,research:null});draw(chat);
  const {request,trimmed,clipped}=cloudRequest(chat,turn);
  try{
    const plan=await api("/api/context/compile",{method:"POST",body:JSON.stringify(request)});
    if(!current(chat,turn,seq))return;
    Object.assign(turn,{request,plan,trimmed,clipped,status:plan.disclosure.blocked?"blocked":"review"});remember(turn);
    // A plan that lists an item this tab treats as forgotten means the server still holds it: every compile that
    // was pending when a Forget was confirmed is started again, and its older result dropped by the fence, so only
    // a deletion whose outcome was unknown leaves this state (F-9). The turn stops in a content-free error, with
    // nothing to approve; it is never compiled again on its own.
    if(listsForgotten(turn))Object.assign(turn,{status:"error",error:STILL_HELD,plan:null,request:null,used:[],listed:[]});
  }catch(e){if(!current(chat,turn,seq))return;turn.status="error";turn.error=`Could not prepare this message: ${e.message}`}
  // ADR-0016: inside a conversation the person approved for this model, a covered plan is sent without another click.
  // The server still receives the exact token of the plan compiled just now; two automatic attempts at most.
  if(turn.status==="review"&&covered(chat,turn)&&(turn.autoTries=(turn.autoTries||0)+1)<=2){turn.auto=true;return approve(chat,turn)}
  turn.auto=false;
  draw(chat);
}
// A conversation approval (ADR-0016) lives only in this tab and names one provider and model. It covers the person's
// messages, the files they attach to it, its earlier turns, private memory items and passages of earlier conversations,
// and web search only when it was on in the approved review (ADR-0025). It never
// covers a blocked plan, a provider that is not configured, or a reply another provider wrote inside this conversation.
function covered(chat,turn){
  const g=chat.grant,plan=turn.plan;
  return !!g&&!!plan&&g.provider===turn.provider&&g.model===(turn.model||"")&&(!turn.web||g.web)&&!plan.disclosure.blocked
    &&!(plan.conversation?.carryover||[]).length&&!!state.providers.find(p=>p.id===turn.provider)?.ready;
}
function approveConversation(chat,turn){
  if(turn.status!=="review")return;
  chat.grant={provider:turn.provider,model:turn.model||"",web:!!turn.web};
  return approve(chat,turn);
}
function revokeGrant(chat){chat.grant=null;updateComposer()}
async function approve(chat,turn){
  if(turn.status!=="review")return;
  const seq=begin(turn);turn.status="sending";turn.reply="";turn.research=null;turn.controller=new AbortController();draw(chat);const started=performance.now();
  const body={...turn.request,approve_cloud_disclosure:true,context_token:turn.plan.context_token,...saveIds(chat,turn)};
  try{
    if(turn.stream){
      await streamReply(chat,turn,seq,body,started);
    }else{
      const data=await api("/api/ask",{method:"POST",body:JSON.stringify(body),signal:turn.controller.signal});
      if(!current(chat,turn,seq))return;
      Object.assign(turn,{reply:data.answer,webUsed:data.web||null,context:data.context,receipt:data.receipt,model:data.model||turn.model,usage:data.usage,options:data.configuration??turn.options,reportedModel:data.reported_model,reportedUpstream:data.reported_upstream,requestId:data.request_id,ms:performance.now()-started,status:"done",plan:null});afterSave(chat,data.saved);
      remember(turn);finish(chat,turn);
    }
  }catch(e){
    if(!current(chat,turn,seq))return;
    if(e.status===409)return prepare(chat,turn,"Your memory, model configuration or conversation changed since the preview. Review the updated context before sending.");
    turn.status=turn.reply?"interrupted":"error";
    turn.error=e.status===503?`${providerName(turn.provider)} is not configured on this computer. Open Connections for setup.`:`The request was refused or interrupted: ${e.message}`;
  }finally{if(current(chat,turn,seq))turn.controller=null}
  draw(chat);
}
async function streamReply(chat,turn,seq,body,started){
  const response=await fetch("/api/ask",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:turn.controller.signal});
  if(!response.ok){let data=null;try{data=await response.json()}catch{}const e=new Error(typeof data?.detail==="string"?data.detail:typeof data?.detail?.message==="string"?data.detail.message:`HTTP ${response.status}`);e.status=response.status;throw e}
  if(!response.headers.get("content-type")?.includes("application/x-ndjson")||!response.body)throw new Error("Unexpected streaming response.");
  const reader=response.body.getReader(),decoder=new TextDecoder("utf-8",{fatal:true});let buffer="",done=false,startedEvent=false,lastDraw=0;
  try{
    while(true){
      const next=await reader.read();if(next.done)break;
      buffer+=decoder.decode(next.value,{stream:true});if(buffer.length>16777216)throw new Error("Stream event exceeds the display limit.");
      let end;
      while((end=buffer.indexOf("\n"))>=0){
        const line=buffer.slice(0,end);buffer=buffer.slice(end+1);if(!line.trim())continue;
        const event=JSON.parse(line);if(!current(chat,turn,seq))return;
        if(done)throw new Error("Unexpected event after completion.");
        if(event.type==="start"){
          if(startedEvent||event.provider!==turn.provider||event.model!==turn.model)throw new Error("Streaming target mismatch.");
          startedEvent=true;Object.assign(turn,{context:event.context,receipt:event.receipt});remember(turn);
          if(usesForgotten(turn)){invalidateFrom(chat,chat.turns.indexOf(turn),"forget");draw(chat);return}
          scrub(turn);
        }else if(event.type==="delta"){
          if(!startedEvent||typeof event.text!=="string")throw new Error("Invalid streaming text.");
          if(turn.reply.length+event.text.length>128000)throw new Error("Reply exceeds the display limit.");
          turn.reply+=event.text;
          // Throttled redraw with a trailing draw, so text that arrives just before a pause is never left unshown.
          clearTimeout(turn.drawTimer);
          if(performance.now()-lastDraw>100){draw(chat);lastDraw=performance.now()}
          else turn.drawTimer=setTimeout(()=>{if(current(chat,turn,seq)&&turn.status==="sending"){draw(chat);lastDraw=performance.now()}},110);
        }else if(event.type==="research"){
          if(!startedEvent||!turn.web||!Array.isArray(event.tasks))throw new Error("Unexpected research event.");
          turn.research=event.tasks;draw(chat);lastDraw=performance.now();
        }else if(event.type==="done"){
          if(!startedEvent||event.complete!==true||event.provider!==turn.provider||event.model!==turn.model)throw new Error("Incomplete streaming response.");
          done=true;Object.assign(turn,{usage:event.usage,webUsed:event.web||null,options:event.configuration??turn.options,reportedModel:event.reported_model,reportedUpstream:event.reported_upstream,requestId:event.request_id,finishReason:event.finish_reason,receipt:event.receipt||turn.receipt});afterSave(chat,event.saved);
        }else if(event.type==="error"){
          if(event.code==="refusal")turn.reply="";
          throw new Error(typeof event.message==="string"?event.message:"Provider interrupted the response.");
        }
        else throw new Error("Unknown streaming event.");
      }
    }
    buffer+=decoder.decode();if(buffer.trim()||!done)throw new Error("Stream ended before confirmed completion.");
    if(!current(chat,turn,seq))return;
    Object.assign(turn,{status:"done",ms:performance.now()-started,plan:null});remember(turn);finish(chat,turn);
  }finally{await reader.cancel().catch(()=>{});reader.releaseLock()}
}
// A retry keeps "without web search" for this message and honours a switch turned off since (ADR-0025).
function retry(chat,turn){turn.web=turn.web&&webOn(chat);return run(chat,turn)}
function stopGeneration(chat,turn){
  if(turn.status!=="sending")return;
  retire(turn);turn.status="interrupted";turn.error="Stopped. This incomplete reply is excluded from future context. The provider may already have processed or billed the request.";draw(chat);
}
function cancel(chat,turn){
  retire(turn);chat.turns=chat.turns.filter(t=>t!==turn);
  if(!turn.replaces&&!$("message").value.trim()){$("message").value=turn.message;restoreFiles(turn);autosize()}
  draw(chat);$("message").focus();
}
function regenerate(chat,turn){
  if(pendingTurn(chat))return;
  const again={id:uid(),message:turn.message,provider:$("provider").value,model:$("model").value,options:modelSettings(),visuals:true,stream:selectedModel()?.capabilities?.streaming===true,pins:turn.pins,files:turn.files||[],web:webOn(chat)&&searchable($("provider").value),status:"preparing",replaces:turn.id};
  chat.turns.push(again);draw(chat);run(chat,again);
}
function editLast(chat,turn){
  if(["done","local"].includes(turn.status)&&!confirm("Edit this message? Its reply is removed from this conversation."))return;
  retire(turn);chat.turns=chat.turns.filter(t=>t!==turn);
  if(["done","local"].includes(turn.status))sync(chat,`/turns/${encodeURIComponent(turn.id)}`,{method:"DELETE"});   // or a reload brings it back
  $("message").value=turn.message;restoreFiles(turn);autosize();draw(chat);$("message").focus();
}
function restoreFiles(turn){
  // The message returns with its own files; ones attached to the draft meanwhile stay, visibly, after them.
  if(!turn.files?.length)return;
  state.draftFiles=[...turn.files.map(({number,...file})=>({id:uid(),name:file.name,status:"ready",file})),...state.draftFiles];drawDraftFiles();
}
// --- Files and web search (ADR-0025) ------------------------------------------------------------------------------
// The server reads a file into text on this computer and forgets it; the tab holds the text until its message is sent.
function fileNotice(text){const note=$("composer-note");note.textContent=text;note.classList.add("bad")}
function carriedFiles(){const chat=activeChat();return chat?filesFor(chat,{id:"next"}):[]}
async function attachFiles(list){
  for(const picked of list){
    const held=carriedFiles().length+state.draftFiles.filter(f=>f.status!=="error").length;
    const entry={id:uid(),name:picked.name||"file",status:"reading"},wanted=()=>state.draftFiles.includes(entry);state.draftFiles.push(entry);drawDraftFiles();
    try{
      if(held>=state.files.max_files)throw new Error(`one conversation carries at most ${state.files.max_files} files`);
      if(picked.size>state.files.max_file_bytes)throw new Error(`it is larger than ${Math.round(state.files.max_file_bytes/1048576)} MB`);
      if(!picked.size)throw new Error("it is empty");
      const data=await new Promise((done,fail)=>{const r=new FileReader();r.onload=()=>done(String(r.result).split(",",2)[1]||"");r.onerror=()=>fail(new Error("it could not be opened"));r.readAsDataURL(picked)});
      const file=await api("/api/files/read",{method:"POST",body:JSON.stringify({name:entry.name,data})});
      if(!wanted())continue;                                  // removed while it was being read
      const others=[...carriedFiles(),...state.draftFiles.filter(f=>f.file).map(f=>f.file)],total=others.reduce((n,f)=>n+f.text.length,file.text.length);
      if(others.reduce((n,f)=>n+(f.pages?.length||0),file.pages?.length||0)>state.files.max_request_pages){
        if(file.kind==="image"||!file.text.trim())throw new Error(`this conversation already holds its limit of ${state.files.max_request_pages} page pictures`);
        file.pages=[];file.note=("Read as text only, because this conversation holds its limit of page pictures: formulas and figures may be lost. "+(file.note||"")).slice(0,500);
      }
      if(total>state.files.max_request_chars)throw new Error("this conversation's files would hold too much text");
      Object.assign(entry,{status:"ready",file});
    }catch(e){if(!wanted())continue;Object.assign(entry,{status:"error",error:e.message})}
    drawDraftFiles();
  }
}
function drawDraftFiles(){
  const box=$("draft-files");box.replaceChildren();box.hidden=!state.draftFiles.length;
  for(const f of state.draftFiles){
    const chip=el("span","pin file-chip"+(f.status==="error"?" failed":""));
    if(f.status==="ready"){const open=button(f.name,()=>showFile(f.file),"file-open");open.title="Show the text a model would receive";chip.append(open,el("small","",fileSize(f.file)))}
    else chip.append(el("span","",f.status==="reading"?`Reading ${f.name}…`:`${f.name} was not attached: ${f.error}`));
    const x=button("×",()=>{const at=state.draftFiles.indexOf(f);state.draftFiles=state.draftFiles.filter(d=>d!==f);drawDraftFiles();
      const rest=box.querySelectorAll(".pin-remove");(rest[Math.min(at,rest.length-1)]||$("message")).focus()},"pin-remove");
    x.setAttribute("aria-label",`Remove ${f.name}`);chip.append(x);
    box.append(chip);
  }
  updateComposer();
}
const fileSize=f=>[f.pages?.length&&f.kind!=="image"?`${f.pages.length} page${s(f.pages.length)}`:"",f.kind==="image"?"picture":`${compact([...f.text].length)} characters`].filter(Boolean).join(" · ");
// A page picture is decoded in memory and drawn on a canvas: the page's policy loads no image from any address.
function pagePicture(f,p,height){
  const c=el("canvas","page-picture");c.setAttribute("role","img");c.setAttribute("aria-label",f.kind==="image"?f.name:`${f.name}, page ${p.page}`);
  const bytes=Uint8Array.from(atob(p.data),x=>x.charCodeAt(0));
  createImageBitmap(new Blob([bytes],{type:"image/jpeg"}),height?{resizeHeight:height,resizeQuality:"high"}:{}).then(b=>{c.width=b.width;c.height=b.height;c.getContext("2d").drawImage(b,0,0);b.close()},()=>c.replaceWith(el("p","micro","This picture cannot be shown.")));
  return c;
}
function fileChip(f){const b=button(f.name,()=>showFile(f),"file-sent");b.title=`${fileSize(f)}. Show the text read from this file.`;return b}
function showFile(f){
  const dialog=el("dialog","model-dialog file-dialog");dialog.setAttribute("aria-label",`Text of ${f.name}`);
  const header=el("header");header.append(el("h2","",f.name),button("Close",()=>dialog.close(),"secondary"));
  dialog.append(header,el("p","model-note",[`${fileSize(f)} read on this computer. ${f.pages?.length?"These pictures and this text are":"This text is"} what a model can receive; the original file is not kept.`,f.note].filter(Boolean).join(" ")));
  if(f.pages?.length){const strip=el("div","page-strip");for(const p of f.pages)strip.append(pagePicture(f,p));dialog.append(strip)}
  const shown=f.kind==="image"?"":f.text.slice(0,100000);if(shown)dialog.append(el("pre","file-text",shown));
  if(shown&&shown.length<f.text.length)dialog.append(el("p","model-note","The first 100,000 characters are shown here."));
  dialog.addEventListener("close",()=>dialog.remove(),{once:true});document.body.append(dialog);dialog.showModal();
}
function drawWeb(){
  const b=$("web-toggle"),can=searchable($("provider").value),on=can&&webWanted();
  const held=["preparing","review","blocked"].includes(pendingTurn(activeChat())?.status);   // its request is already fixed
  b.disabled=!can||held;b.setAttribute("aria-pressed",String(on));b.setAttribute("aria-label",`Web search ${on?"on":"off"}`);
  b.title=!can?"Web search is available with Claude and ChatGPT.":held?"Approve or cancel the message above first.":on?"The model searches the web when your message needs it. Press to turn this off for this conversation.":"Web search is off for this conversation. Press to let the model search when your message needs it.";
}
function toggleWeb(){
  const chat=activeChat();if(chat){chat.web=!webOn(chat);if(!chat.web&&chat.grant)chat.grant.web=false}else state.draftWeb=!state.draftWeb;
  updateComposer();
}
const pageKey=u=>{try{return new URL(u).href}catch{return null}};
function pageLink(url,text){const a=el("a","web-link",text);a.href=url;a.target="_blank";a.rel="noopener noreferrer";a.title=url;return a}
const pageHost=u=>{try{return new URL(u).hostname.replace(/^www\./,"")}catch{return ""}};
const SOURCES_SHOWN=4;
function sourceCards(pages,from=1){
  const list=el("ol","source-cards");list.start=from;
  for(const p of pages){const li=el("li"),card=pageLink(p.url,"");card.className="source-card";card.append(el("span","source-title",p.title),el("small","",pageHost(p.url)));li.append(card);list.append(li)}
  return list;
}
const TASK_STATE={waiting:"waiting",searching:"searching",done:"done",failed:"did not finish",held:"held back"};
// The tasks sent to the searchers (ADR-0031): each searcher received the words shown here and nothing else.
function researchView(tasks){
  const box=el("ul","research-tasks");
  for(const t of tasks){const li=el("li",t.state);li.append(el("span","research-title",t.title),el("small","",TASK_STATE[t.state]||t.state));
    li.append(el("p","",t.state==="held"?`Not searched, because ${t.reason}.`:t.state==="searching"&&t.queries.length?t.queries.at(-1):t.task));box.append(li)}
  return box;
}
const taskLines=turn=>(turn.research||[]).flatMap(t=>[t.state==="held"?`Held back, because ${t.reason}: ${t.task}`:`Task${t.state==="done"?"":t.state==="waiting"?" (not started)":" (did not finish)"}: ${t.task}`,...(t.queries||[]).map(q=>isQuery(q)?q:`\u201c${q}\u201d`)]);
const isQuery=q=>!/^(Task: |Task \(|Held back, because |Held back: |Not listed: )/.test(q);     // research.KINDS
// A task held back leaves only when the person writes it: this puts its words in the message box, to edit and send.
function heldLine(q){
  const line=el("p","web-query web-task",q),task=/^Held back(, because |: )/.test(q)&&q.slice(q.indexOf(": ")+2);
  if(task){const b=button("Search this anyway",()=>{const box=$("message");box.value=[box.value.trim(),`Search the web for this: ${task}`].filter(Boolean).join("\n\n");autosize();box.focus()});b.classList.add("held-allow");b.title="Puts the task in your message, so that you can change it before you send it.";line.append(" ",b)}
  return line;
}
function sourcesView(web){
  const box=el("div","web-sources");
  if(web.sources.length){
    box.append(el("div","source-label",web.cited===false?"PAGES FOUND (none cited in the reply)":"WEB SOURCES"));
    box.append(sourceCards(web.sources.slice(0,SOURCES_SHOWN)));const rest=web.sources.slice(SOURCES_SHOWN);
    if(rest.length){const more=el("details","items");more.append(el("summary","",`${rest.length} more source${s(rest.length)}`),sourceCards(rest,SOURCES_SHOWN+1));box.append(more)}
  }
  if(web.queries.length){
    const held=q=>q.startsWith("Held back")&&!isQuery(q),any=web.queries.some(held),d=el("details","items"),list=el("div","web-queries");d.open=any;
    d.append(el("summary","",web.queries.some(isQuery)?`Searched the web (${web.queries.filter(isQuery).length})`:"Research tasks"));
    // A long list scrolls in its own box; what was held back stands above it, where it cannot be scrolled out of sight.
    for(const q of web.queries)(held(q)?d:list).append(isQuery(q)?el("p","web-query",q):heldLine(q));
    if(list.childElementCount)d.append(list);
    box.append(d);
  }
  return box;
}
// Remove one exchange (your message and its reply) and keep the rest of the conversation. It leaves future context
// only; a copy already sent to a provider is outside VELA's control. Clearing any message clears a manual title, the
// same rule as Forget (founder decision 2026-12-04).
function removeButton(chat,turn){
  const b=button("Remove",()=>removeExchange(chat,turn));b.setAttribute("aria-label","Remove this message and its reply");
  if(pendingTurn(chat)){b.disabled=true;b.title="Available once the current reply finishes or is stopped."}
  return b;
}
// Before one exchange leaves the tab, the exchange after it takes over what it depended on, as the server does
// (ADR-0014 addendum): later replies were written with it as history, so a later Forget must still clear them.
function handDown(chat,turn){
  const next=chat.turns[chat.turns.indexOf(turn)+1];
  if(!next||next.status==="cleared"||next===turn)return;
  const join=(a,b)=>[...new Set([...(a||[]),...(b||[])])];
  next.refs=join(next.refs,turn.used);next.used=join(next.used,turn.used);next.listed=join(next.listed,turn.used);
}
// A saved conversation that is not open holds only its title and first message. Forget can clear either on the
// server, so both are dropped here at once and read again; if that fails they stay blank rather than stale.
function refreshUnopened(){
  const closed=state.chats.filter(c=>c.saved&&!c.loaded);if(!closed.length)return;
  for(const c of closed){c.first="";c.customTitle=null}
  drawChatList();
  api("/api/conversations").then(data=>{
    const now=new Map(data.conversations.map(c=>[c.id,c]));
    for(const c of closed){const m=now.get(c.id);if(m&&!c.loaded)Object.assign(c,{first:m.first_message||"",customTitle:m.custom_title,cleared:m.cleared})}
    drawChatList();
  }).catch(()=>{});
}
function removeExchange(chat,turn){
  if(pendingTurn(chat))return;
  if(!confirm("Remove this message and its reply from the conversation? The rest stays. Later replies that quoted it are kept and can still be sent as earlier messages. Copies already sent to a provider are outside VELA's control."))return;
  SovereignModels.clearTransient();
  handDown(chat,turn);
  retire(turn);chat.turns=chat.turns.filter(t=>t!==turn);chat.customTitle=null;
  sync(chat,`/turns/${encodeURIComponent(turn.id)}`,{method:"DELETE"});
  draw(chat);
}
function deleteChat(chat){
  if(!confirm("Delete this conversation permanently from this computer? To keep it out of the list instead, use Archive. Copies already sent to a provider are outside VELA's control."))return;
  SovereignModels.clearTransient();
  for(const t of chat.turns)retire(t);
  sync(chat,"",{method:"DELETE"});
  state.chats=state.chats.filter(c=>c!==chat);if(state.activeId===chat.id)state.activeId=state.chats[0]?.id||null;
  drawChatList();drawChat();
}
// A Forget or claim deletion through this tab (keys like "record:<id>") reaches every conversation it holds: the
// suffix from the earliest turn that used a forgotten item is cleared, a turn that only listed one keeps its message
// and reply but no longer shows the item, and every remaining pending review is compiled again.
function purgeForgotten(keys,reason="forget"){
  SovereignModels.clearTransient();
  for(const k of keys)state.forgotten.add(k);
  for(const chat of state.chats){
    const index=chat.turns.findIndex(t=>t.status!=="cleared"&&usesForgotten(t));
    if(index>=0)invalidateFrom(chat,index,reason);
    for(const turn of chat.turns)scrub(turn);
  }
  invalidateReviews("Your memory changed since this preview. Review the updated context before sending.");
  refreshUnopened();
}
function clearAllConversations(reason){
  SovereignModels.clearTransient();
  for(const chat of state.chats)if(chat.turns.some(t=>t.status!=="cleared"))invalidateFrom(chat,0,reason);
  drawChat();drawChatList();
}
function invalidateReviews(notice){
  for(const chat of state.chats)for(const turn of chat.turns)
    if(turn.provider!=="local"&&["review","blocked","preparing"].includes(turn.status))prepare(chat,turn,notice);
  drawChat();drawChatList();
}

// --- Conversation rendering ----------------------------------------------------------------------------------
function drawChatList(){
  const list=$("chat-list");list.replaceChildren();const q=state.query.toLowerCase();
  const matches=c=>!q||chatTitle(c).toLowerCase().includes(q)||(c.first||"").toLowerCase().includes(q)||c.turns.some(t=>(t.message||"").toLowerCase().includes(q)||(t.reply||"").toLowerCase().includes(q));
  const active=state.chats.filter(c=>!c.archived&&matches(c)),archived=state.chats.filter(c=>c.archived&&matches(c));
  const row=chat=>{
    const item=el("div","chat-item"+(chat.id===state.activeId?" active":""));
    const open=button("",()=>openChat(chat),"chat-open");
    const title=chatTitle(chat);open.append(el("span","chat-name",title));open.title=title;
    if(chat.id===state.activeId)open.setAttribute("aria-current","true");
    if(pendingTurn(chat)?.status==="review")open.append(el("span","chat-flag","review"));
    const arch=button(chat.archived?"↺":"⌄",()=>archiveChat(chat,!chat.archived),"chat-archive");
    arch.setAttribute("aria-label",`${chat.archived?"Unarchive":"Archive"} conversation: ${title}`);arch.title=chat.archived?"Unarchive":"Archive";
    if(pendingTurn(chat))arch.disabled=true;
    const del=button("×",()=>deleteChat(chat),"chat-delete");del.setAttribute("aria-label",`Delete conversation: ${title}`);del.title="Delete permanently";
    item.append(open,arch,del);return item;
  };
  if(!active.length)list.append(el("p","empty",state.chats.some(c=>!c.archived)?"No conversation matches.":"No conversations yet."));
  for(const chat of active)list.append(row(chat));
  if(state.chats.some(c=>c.archived)){
    const toggle=button(`${state.showArchived?"▾":"▸"} Archived (${state.chats.filter(c=>c.archived).length})`,()=>{state.showArchived=!state.showArchived;drawChatList()},"archived-toggle");
    toggle.setAttribute("aria-expanded",String(!!state.showArchived));list.append(toggle);
    if(state.showArchived)for(const chat of archived)list.append(row(chat));
  }
}
// Scroll follow (WP-01): new output is followed only while the reader is at the bottom. Scrolling up stops following
// without moving the view, so earlier messages can be read during generation; returning to the bottom, or the Latest
// button, resumes it. A redraw keeps the reader's position instead of jumping.
const follow={on:true,chat:null};
const atBottom=box=>box.scrollHeight-box.scrollTop-box.clientHeight<40;
function showJump(){const box=$("messages");$("jump-latest").hidden=follow.on||box.scrollHeight<=box.clientHeight}
function jumpToLatest(){follow.on=true;const box=$("messages");box.scrollTop=box.scrollHeight;showJump()}
function drawChat(){
  const chat=activeChat();const box=$("messages");
  if(follow.chat!==(chat?.id??null)){follow.chat=chat?.id??null;follow.on=true}
  const top=box.scrollTop;box.replaceChildren();
  if(renaming&&(renaming.chat!==chat||!state.chats.includes(renaming.chat)))renaming.close();   // never rename another chat
  if(!renaming)$("rename-chat").hidden=!chat;
  $("chat-title").textContent=chat?chatTitle(chat):"New conversation";
  if(chat?.provider&&!modelPicker?.pinned){$("provider").value=chat.provider;updateModels(chat.model)}
  if(!chat||!chat.turns.length)box.append(emptyState());
  else{const last=chat.turns[chat.turns.length-1];for(const turn of chat.turns)turn.status==="cleared"?box.append(clearedNotice(turn)):box.append(userMessage(chat,turn,turn===last),turnView(chat,turn,turn===last))}
  $("chat-view").classList.toggle("is-empty",!chat||!chat.turns.length);   // the atmosphere sits only behind an empty workspace
  updateComposer();
  if(follow.on)box.scrollTop=box.scrollHeight;else box.scrollTop=top;
  showJump();
}
function emptyState(){
  const box=el("div","empty-state");
  box.append(brandMark(),el("h2","","What are we thinking about?"),
    el("p","","VELA brings relevant approved memory and records from your vault into each message, and shows you exactly what would leave this device before anything is sent."));
  const ideas=el("div","suggestions");
  for(const [label,text] of [["What have I recorded about…","What have I recorded about "],["Stress-test an idea","Stress-test this idea: "],["Brainstorm directions","Brainstorm directions for "]])
    ideas.append(button(label,()=>{$("message").value=text;autosize();$("message").focus()},"suggestion"));
  box.append(ideas,button("Explore example conversations",showExamples,"text-button"),el("p","micro","Prototype: synthetic or non-sensitive data only. Conversations live only in this tab; reloading clears them."));
  return box;
}
function userMessage(chat,turn,isLast){
  const row=el("div","msg user");row.append(el("div","bubble",turn.message));
  const meta=el("div","msg-meta");
  for(const f of turn.files||[])meta.append(fileChip(f));
  if(turn.pins?.length)meta.append(el("span","",`${turn.pins.length} pinned record${s(turn.pins.length)}`));
  if(turn.replaces)meta.append(el("span","","Regenerating the reply above"));
  if(isLast&&["done","local","error"].includes(turn.status))meta.append(button("Edit",()=>editLast(chat,turn)));
  if(meta.childNodes.length)row.append(meta);
  return row;
}
function turnView(chat,turn,isLast){
  const local=turn.provider==="local";
  if(turn.status==="fixture")return fixtureView(turn);
  if(turn.status==="preparing")return pendingLine(local?"Searching your vault…":"Compiling the context for this message…",local?"searching":"compiling");
  if(turn.status==="sending"){
    if(local)return pendingLine("Searching your vault…","searching");
    const wrap=el("div","msg assistant streaming"),target=`${providerName(turn.provider)}${turn.model?" · "+turn.model:""}`;
    const working=turn.research?.some(t=>["waiting","searching"].includes(t.state));
    if(turn.research)wrap.append(researchView(turn.research));
    if(working)wrap.append(activity("orbit",`Researching: ${turn.research.filter(t=>["done","failed"].includes(t.state)).length} of ${turn.research.filter(t=>t.state!=="held").length} searches finished`,"researching"));
    else if(turn.research&&!turn.reply)wrap.append(activity("orbit","Writing the answer from what was found…","writing"));
    else if(!turn.reply)wrap.append(pendingLine(`Waiting for ${target}…`,"waiting"));
    else{
      const open=openVisualAt(turn.reply);                  // an unfinished visual specification is not shown as raw JSON
      wrap.append(renderTurn(turn,arrivingCite,open<0?settleMarkdown(turn.reply):turn.reply.slice(0,open)));
      if(!working)wrap.append(open>=0?activity("wave","Receiving a visual specification…","visual"):activity("orbit",`Streaming from ${target}`,"streaming"));
    }
    wrap.append(button("Stop generation",()=>stopGeneration(chat,turn),"secondary"));return wrap;
  }
  if(turn.status==="interrupted"){
    const wrap=el("div","msg assistant interrupted");if(turn.reply)wrap.append(renderTurn(turn));
    wrap.append(el("p","notice",turn.error||"Incomplete reply. Excluded from future context."));
    if(turn.research?.length)wrap.append(sourcesView({sources:[],queries:taskLines(turn)}));
    wrap.append(button("Retry with fresh approval",()=>retry(chat,turn),"secondary"),button("Remove",()=>cancel(chat,turn),"secondary"));return wrap;
  }
  if(turn.status==="review"||turn.status==="blocked")return reviewCard(chat,turn);
  if(turn.status==="done")return replyView(chat,turn,isLast);
  if(turn.status==="local")return localView(chat,turn,isLast);
  const wrap=el("div","msg assistant failed");wrap.append(el("p","",turn.error||"Something went wrong."));
  if(turn.research?.length)wrap.append(sourcesView({sources:[],queries:taskLines(turn)}));
  const actions=el("div","review-actions");actions.append(button("Try again",()=>retry(chat,turn),"secondary"),button("Remove",()=>cancel(chat,turn),"secondary"));
  wrap.append(actions);return wrap;
}
function clearedNotice(turn){
  const box=el("div","msg cleared");box.setAttribute("role","status");
  box.append(el("p","",`${turn.count} message${s(turn.count)} from here on ${turn.count===1?"was":"were"} cleared from this conversation, with ${turn.count===1?"its reply and preview":"their replies and previews"}, because ${REASONS[turn.reason]||REASONS.forget}.`),
    el("p","micro","Earlier messages are kept. VELA cannot trace every way later text repeats earlier text, so it clears everything after the first message that used it, and none of it is sent again. Copies already sent to a provider are outside VELA's control."));
  return box;
}
// --- Motion (WP-03). Orbit marks ordinary intelligence activity, Wave analytical or visual work. Each indicator states
// only what this application observes (context compilation, a pending request, arriving text, an arriving visual
// specification) and always carries that text; it never depicts or invents a model's internal reasoning. Redraws
// rebuild the node, so every animation is phase-locked to page time and continues without restarting.
const MOTION={orbit:[2800,4200],wave:[2400,3100,1900]};
function phaseLock(node,ms){node.style.animationDuration=ms+"ms";node.style.animationDelay=`-${Math.round(performance.now()%ms)}ms`}
function orbitMark(){
  const svg=svgEl("svg",{viewBox:"-16 -16 32 32",class:"motion orbit","aria-hidden":"true"});
  const ring=(angle,ry,cls,ms,reverse)=>{
    const g=svgEl("g",{transform:`rotate(${angle}) scale(1 ${ry})`});
    g.append(svgEl("ellipse",{rx:12,ry:12,class:"orbit-path "+cls}));
    const spin=svgEl("g",{class:"orbit-spin"+(reverse?" rev":"")}),at=svgEl("g",{transform:"translate(12 0)"});
    const counter=svgEl("g",{class:"orbit-spin"+(reverse?"":" rev")}),unscale=svgEl("g",{transform:`scale(1 ${(1/ry).toFixed(4)})`});
    unscale.append(svgEl("circle",{r:1.8,class:"orbit-node "+cls}));counter.append(unscale);at.append(counter);spin.append(at);g.append(spin);
    phaseLock(spin,ms);phaseLock(counter,ms);return g;
  };
  svg.append(ring(-28,.42,"primary",MOTION.orbit[0],false),ring(34,.5,"secondary",MOTION.orbit[1],true),svgEl("circle",{r:1.7,class:"orbit-center"}));
  return svg;
}
function wavePath(amplitude,period,offset){
  let d="";for(let x=-period;x<=48+period;x+=1){const y=8+amplitude*Math.sin(2*Math.PI*(x/period)+offset);d+=`${d?"L":"M"}${x} ${y.toFixed(2)} `}
  return d;
}
function waveMark(){
  const svg=svgEl("svg",{viewBox:"0 0 48 16",class:"motion wave","aria-hidden":"true"});
  svg.append(svgEl("line",{x1:0,y1:8,x2:48,y2:8,class:"wave-axis"}));
  [[5.2,16,0,"primary"],[3.4,12,1.1,"secondary"],[2.2,24,2.3,"tertiary"]].forEach(([a,p,o,cls],i)=>{
    const path=svgEl("path",{d:wavePath(a,p,o),class:"wave-line "+cls});path.style.setProperty("--period",p);phaseLock(path,MOTION.wave[i]);svg.append(path);
  });
  return svg;
}
function activity(kind,text,state){
  const line=el("div","msg assistant pending activity");line.dataset.activity=kind;line.dataset.state=state;
  line.append(kind==="wave"?waveMark():orbitMark(),el("span","activity-text",text));return line;
}
function pendingLine(text,state="pending"){return activity("orbit",text,state)}
// True while the arriving reply holds a native visual specification that has opened but not yet closed.
function openVisualAt(reply){const i=reply.lastIndexOf("```sovereign-ui");return i>=0&&(i===0||reply[i-1]==="\n")&&reply.indexOf("\n```",i+15)<0?i:-1}
// Retrieval reads only the start of a long message (ADR-0004 A1), so the card says so rather than implying the whole
// message was matched against memory.
function searchedPart(message){
  const n=state.conversation.retrieval_question_chars;
  const h=(n/2).toLocaleString("en-US");
  return [...(message||"")].length>n?`Memory was searched using the first ${h} and last ${h} characters of this message; the middle is sent but does not select memory. To include a specific record, pin it in Memory.`:"";
}
function reviewCard(chat,turn){
  const plan=turn.plan,provider=providerName(turn.provider),ready=!!state.providers.find(p=>p.id===turn.provider)?.ready;
  const card=el("div","msg review");card.setAttribute("role","group");card.setAttribute("aria-label",`Review before sending to ${provider}`);
  card.append(el("div","review-title",`Review what leaves this device → ${provider}${turn.model?" / "+turn.model:""}`));
  const profile=plan.target||plan.outbound?.profile||plan.profile;
  if(profile){const details=el("details","request-profile");details.append(el("summary","","Request configuration"),el("pre","",JSON.stringify(profile,null,2)));card.append(details)}
  if(turn.notice)card.append(el("p","notice",turn.notice));
  if(plan.disclosure.blocked)card.append(el("p","blocked",`Blocked: ${plan.disclosure.blocked.detail}`));
  else{
    const conv=plan.conversation||{sent_messages:0,omitted_messages:0,carryover:[]};
    const memory=plan.included.filter(x=>x.role==="approved_memory").length,evidence=plan.included.length-memory;
    const parts=["your message"];
    if(conv.sent_messages)parts.push(`${conv.sent_messages} earlier message${s(conv.sent_messages)} of this conversation`);
    parts.push(plan.included.length?`${plan.included.length} item${s(plan.included.length)} from your memory (${memory} approved memory, ${evidence} evidence; all ${plan.disclosure.outbound_sensitivities.join(", ")})`:"no item from your memory for this message");
    const files=plan.files?.files||[],partial=files.filter(f=>f.sent_chars<f.chars);
    const pictures=files.reduce((n,f)=>n+f.pages.length,0),unseen=files.filter(f=>f.pages.length<f.held_pages);
    if(files.length)parts.push(`text from ${files.length} attached file${s(files.length)}${pictures?` with ${pictures} page${s(pictures)} as picture${s(pictures)}`:""}`);
    const quoted=plan.recall?.included||[],writers=[...new Set(quoted.map(r=>r.provider).filter(p=>p!==turn.provider))];
    if(quoted.length)parts.push(`passages from ${quoted.length} earlier exchange${s(quoted.length)} in your other conversations`);
    card.append(el("p","review-summary",`Leaves this device: ${listJoin(parts)}.`));
    const exposed=[plan.included.length&&"your memory",quoted.length&&"your other conversations",files.length&&"your files",conv.sent_messages&&"earlier messages here"].filter(Boolean);
    if(turn.web)card.append(el("p","warn web-warning",`The web is searched if this message needs it. ${provider} writes short search tasks, and each goes to a separate ${provider} searcher that sees only its task, not ${exposed.length?listJoin(exposed).replace(/ and ([^,]*)$/," or $1"):"your memory, files or conversations"}. A task that copies a sentence, an amount, a long number or an address from private material is held back. VELA cannot recognise a private detail put into other words, a name or a short phrase${pictures?", or words copied from a picture":""}. Every task and query is listed with the reply.`));
    if(partial.length)card.append(el("p","micro",`Only part of ${partial.length===1?`"${partial[0].name}"`:`${partial.length} files`} fits: the opening and the passages closest to your message are sent, and the model is told so.`));
    if(unseen.length)card.append(el("p","micro",pictures?`Some pages of ${listJoin(unseen.map(f=>`"${f.name}"`))} are sent as text only: their formulas and figures may be lost, and the model is told so.`:`${provider} receives the text of ${listJoin(unseen.map(f=>`"${f.name}"`))} but not the pages as pictures, so formulas and figures may be lost. Claude and ChatGPT can see them.`));
    if(writers.length)card.append(el("p","warn",`The earlier passages include replies written by ${listJoin(writers.map(providerName))}: approving sends them to ${provider}.`));
    if(searchedPart(turn.message))card.append(el("p","micro search-scope",searchedPart(turn.message)));
    // Admission is not redisclosure: earlier messages can repeat what memory said in an earlier turn (ADR-0008 §6.4).
    if(conv.sent_messages)card.append(el("p","micro","Earlier messages are sent as written and can repeat what your memory said in an earlier turn; the exact payload below shows them."));
    for(const c of conv.carryover)card.append(el("p","warn",`Includes ${c.replies} earlier ${c.replies===1?"reply":"replies"} written by ${providerName(c.from)}: approving sends ${c.replies===1?"it":"them"} to ${provider}.`));
    // Omissions in full (F-3): this browser's request limit, counted here, plus Sovereign's budget, reported by the
    // server. The exact payload below stays the authority on what is sent.
    const byBrowser=turn.trimmed||0,byServer=conv.omitted_messages||0,total=byBrowser+byServer,notes=[];
    if(total)notes.push(`${total} older message${s(total)} of this conversation ${total===1?"is":"are"} not sent: ${byBrowser} left out by this browser before the request (counted here, not verified by VELA) and ${byServer} by VELA's conversation budget.`);
    if(turn.clipped)notes.push(`${turn.clipped} earlier message${s(turn.clipped)} ${turn.clipped===1?"was":"were"} shortened to the per-message limit; the payload marks where.`);
    if(notes.length)card.append(el("p","micro omitted",notes.join(" ")));
    if(!ready)card.append(el("p","warn",`${provider} is not configured on this computer: set its API key and model in the environment and restart VELA. You can still inspect what would be sent.`));
  }
  card.append(itemsDetails(`Memory and evidence to send (${plan.included.length})`,plan.included,plan.included.length>0&&plan.included.length<=3));
  if(plan.excluded.length)card.append(itemsDetails(`Considered but not used (${plan.excluded.length})`,plan.excluded,false));
  if(plan.recall?.matched){
    card.append(recallDetails(`Earlier conversations to send (${plan.recall.included.length})`,plan.recall.included,plan.recall.included.length>0&&plan.recall.included.length<=3));
    if(plan.recall.excluded.length){const more=plan.recall.excluded_omitted||0;card.append(recallDetails(`Earlier conversations found but not sent (${plan.recall.excluded.length+more})`+(more?` · first ${plan.recall.excluded.length} listed`:""),plan.recall.excluded,false))}
  }
  if(plan.files){
    const d=el("details","items");d.open=true;d.append(el("summary","",`Files to send (${plan.files.files.length})`));
    const held=filesFor(chat,turn);
    plan.files.files.forEach((f,i)=>{const node=el("div","context-item");node.append(el("small","",[`▢ file [${f.label}]`,f.earlier?"attached earlier in this conversation":"attached to this message",f.sent_chars===f.chars?`${compact(f.chars)} characters, all sent`:`${compact(f.sent_chars)} of ${compact(f.chars)} characters sent`].join(" · ")),held[i]?fileChip(held[i]):document.createTextNode(f.name));if(f.note)node.append(el("small","file-note",f.note));
      if(f.pages.length&&held[i]){const sent=new Set(f.pages.map(p=>p.page)),strip=el("div","page-strip small");for(const p of held[i].pages.filter(p=>sent.has(p.page)))strip.append(pagePicture(f,p,240));node.append(strip)}
      d.append(node)});
    card.append(d);
  }
  if(plan.outbound){const d=el("details","payload");d.append(el("summary","","Exact payload"),el("pre","",plan.outbound.messages.map(m=>`[${m.role}]\n${m.content}`).join("\n\n")));card.append(d)}
  if(plan.outbound?.request){const wire=el("details","request-profile");wire.append(el("summary","","Exact provider body including visual instructions"),el("pre","",JSON.stringify(plan.outbound.request,null,2)));card.append(wire)}
  const actions=el("div","review-actions");const go=button("Approve & send",()=>approve(chat,turn),"primary");go.disabled=!!plan.disclosure.blocked||!ready;
  const standing=button("Approve for this conversation",()=>approveConversation(chat,turn),"primary");
  standing.disabled=go.disabled||!!(plan.conversation?.carryover||[]).length;go.className="secondary";
  actions.append(standing,go,button("Cancel",()=>cancel(chat,turn),"secondary"));
  if(plan.recall?.included.length)actions.append(button("Send without earlier conversations",()=>{turn.recall=false;prepare(chat,turn)},"secondary"));
  else if(turn.recall===false)actions.append(button("Search earlier conversations",()=>{turn.recall=true;prepare(chat,turn)},"secondary"));
  if(turn.web)actions.append(button("Send without web search",()=>{turn.web=false;prepare(chat,turn)},"secondary"));
  card.append(actions);
  card.append(el("p","micro",`"Approve & send" sends exactly this payload, for this message only${turn.web?"; if it needs the web, the search tasks, and then this payload again with what was found":""}. "Approve for this conversation" also sends your later messages here to ${provider}${turn.model?" / "+turn.model:""} without this review, each with this conversation's earlier turns, the files you attach here, matching private memory and passages of your earlier conversations (which can include replies other models wrote); every reply lists what was sent.${turn.web?" It includes web search when a message needs it. Searchers see only the tasks written for them, but a task could still carry a private detail in other words, or a name.":" It does not include web search."} You are asked again if the model changes, web search is newly turned on, a plan is blocked or the page is reloaded. Sensitive items never leave this device. The provider's retention policy applies.`));
  return card;
}
// ADR-0015: passages of other saved conversations. Shown as discussion, never as memory or evidence.
function openConversation(id){const chat=state.chats.find(c=>c.id===id);if(chat)openChat(chat)}
function recallNode(r){
  const node=el("div","context-item recalled"+(r.reason?" excluded":""));
  const kind=r.reason?`✕ ${RECALL_REASON[r.reason]||r.reason}`:`❝ earlier conversation${r.label?` [${r.label}]`:""}`;
  node.append(el("small","",[kind,storedDate(r.created_at)||"date not available",[providerName(r.provider),r.model].filter(Boolean).join(" / ")].join(" · ")));
  node.append(el("strong","recalled-title",r.title?titleOf(r.title):"Untitled conversation"));
  if(r.excerpt!==undefined){node.append(el("p","recalled-asked",`You asked: ${r.message}`),el("p","recalled-excerpt",r.excerpt))}
  else if(r.message)node.append(el("p","recalled-asked",`You asked: ${r.message}`));
  if(state.chats.some(c=>c.id===r.conversation_id))node.append(button("Open conversation ↗",()=>openConversation(r.conversation_id)));
  return node;
}
const RECALL_REASON={sensitive_cloud:"used memory that may not leave this device",budget_exceeded:"left out by the size limit"};
function recallDetails(title,items,open){
  const d=el("details","items");d.open=open;d.append(el("summary","",title));
  for(const r of items)d.append(recallNode(r));
  return d;
}
function itemsDetails(title,items,open){
  const d=el("details","items");d.open=open;d.append(el("summary","",title));
  if(!items.length)d.append(el("p","empty","None."));
  for(const x of items)d.append(itemNode(x));
  return d;
}
// While a reply arrives its labels already look like citations, so nothing shifts at the end; they open once it is complete.
const arrivingCite=label=>el("span","cite",label);
const ICON={copy:["M5.5 5.5h7v7h-7z","M3.5 10.5v-7h7"],redo:["M12.8 8a4.8 4.8 0 1 1-1.5-3.5","M12.8 2.2v2.9H9.9"],remove:["M3 4.5h10","M6 4.5v-1.5h4v1.5","M4.5 4.5l.6 8.5h5.8l.6-8.5"]};
function withIcon(b,name){
  const mark=svgEl("svg",{viewBox:"0 0 16 16","aria-hidden":"true",class:"action-icon"});for(const d of ICON[name])mark.append(svgEl("path",{d}));
  b.replaceChildren(mark,el("span","",b.textContent));return b;
}
// Under a reply: what you can do with it and who wrote it, then one line that says what was sent. Everything else
// (reported model, tokens, the memory and conversations used) is one click away and stays open once opened.
function replyFooter(chat,turn,isLast,quoted,sentFiles){
  const foot=el("div","reply-foot"),bar=el("div","msg-meta reply-actions");
  bar.append(withIcon(button("Copy",e=>copy(turn.reply,e.currentTarget)),"copy"));
  if(isLast){const target=$("provider").value;bar.append(withIcon(button(target===turn.provider?"Regenerate":`Regenerate with ${providerName(target)}`,()=>regenerate(chat,turn)),"redo"))}
  bar.append(withIcon(removeButton(chat,turn),"remove"));
  // A dated or prefixed name of the same model is a detail; a different model is said at once.
  const said=turn.reportedModel,other=said&&turn.model&&!said.includes(turn.model)&&!turn.model.includes(said)?said:"";
  bar.append(el("span","reply-model",[providerName(turn.provider),turn.model||"",other?`answered by ${other}`:"",turn.ms?`${(turn.ms/1000).toFixed(1)} s`:""].filter(Boolean).join(" · ")));
  const used=turn.context?.included.length,earlier=turn.receipt?.conversation?.sent_messages||0;
  const sent=used===undefined?"":`${turn.auto?"Sent under this conversation's approval: ":"Sent "}${used} memory item${s(used)}${earlier?` and ${earlier} earlier message${s(earlier)}`:""}${quoted.length?` · quoted ${quoted.length} earlier exchange${s(quoted.length)}`:""}${sentFiles.length?` · ${sentFiles.length} file${s(sentFiles.length)}`:""}`;
  const more=el("details","reply-details");more.open=!!turn.detailsOpen;more.addEventListener("toggle",()=>{turn.detailsOpen=more.open});
  more.append(el("summary","",sent||(turn.auto?"Sent under this conversation's approval":"Reply details")));
  const facts=el("p","reply-facts");
  facts.append(el("span","",`Reported model: ${turn.reportedModel||"not supplied"}${turn.reportedUpstream?" · upstream: "+turn.reportedUpstream:""}`));
  if(turn.web&&!turn.webUsed?.queries.length)facts.append(el("span","","No web search was needed"));
  if(turn.usage)facts.append(el("span","tokens",`Tokens: ${turn.usage.input_tokens?.toLocaleString("en-US")??"?"} in / ${turn.usage.output_tokens?.toLocaleString("en-US")??"?"} out · cost unavailable`));
  more.append(facts);
  const few=list=>list.length>0&&list.length<=3;
  if(quoted.length)more.append(recallDetails(`Earlier conversations used (${quoted.length})`,quoted,few(quoted)));
  if(turn.context){more.append(itemsDetails(`Memory used (${turn.context.included.length})`,turn.context.included,few(turn.context.included)));}
  foot.append(bar,more);
  // What a Forget took away is said in view, never only inside the closed details.
  const removed=turn.context?removedNote(turn.context):el("p","micro","Memory details for this reply were removed from this tab after a Forget.");
  if(removed)foot.append(removed);
  return foot;
}
function replyView(chat,turn,isLast){
  const wrap=el("div","msg assistant");const labels=new Map((turn.context?.included||[]).map(x=>[x.label,x]));
  const quoted=turn.context?.recall?.included||[],earlierLabels=new Map(quoted.map(r=>[r.label,r]));
  const sentFiles=filesFor(chat,turn);
  const cite=label=>{
    if(label[0]==="F"){const f=sentFiles.find(x=>x.number===Number(label.slice(1)));if(!f)return el("span","cite unknown",`[${label}]`);const chip=button(label,()=>showFile(f),"cite");chip.title=`File: ${f.name}`;return chip}
    const r=earlierLabels.get(label);
    if(r){const chip=button(label,()=>openConversation(r.conversation_id),"cite");chip.title=`Earlier conversation: ${r.title||"Untitled"}`;return chip}
    const x=labels.get(label);if(!x)return el("span","cite unknown",`[${label}]`);
    const chip=button(label,()=>openProvenance(x.type==="claim"?"claim":"record",x.id),"cite");
    chip.title=`${x.role==="approved_memory"?"Approved memory":"Evidence"}: ${x.content.length>200?x.content.slice(0,200)+"…":x.content}`;return chip;
  };
  const pages=new Set((turn.webUsed?.sources||[]).map(p=>pageKey(p.url)));
  cite.link=href=>{const key=pageKey(href);return key&&pages.has(key)?pageLink(href):null};
  wrap.append(renderTurn(turn,cite));
  if(turn.webUsed)wrap.append(sourcesView(turn.webUsed));
  wrap.append(replyFooter(chat,turn,isLast,quoted,sentFiles));
  return wrap;
}
const removedNote=ctx=>ctx?.removed?el("p","micro",`${ctx.removed} item${s(ctx.removed)} considered for this message ${ctx.removed===1?"was":"were"} removed from this tab after you forgot or deleted ${ctx.removed===1?"it":"them"}.`):null;
function localView(chat,turn,isLast){
  const wrap=el("div","msg assistant local");const ctx=turn.context;
  wrap.append(el("p","local-head","From your vault: no model was called and nothing left this device."));
  if(!ctx){wrap.append(el("p","micro","The details of this search were removed from this tab."));return wrap}
  if(searchedPart(turn.message))wrap.append(el("p","micro search-scope",searchedPart(turn.message)));
  const memory=ctx.included.filter(x=>x.role==="approved_memory"),evidence=ctx.included.filter(x=>x.role==="evidence");
  if(!ctx.included.length)wrap.append(el("p","empty","No eligible record matched this message's words. A record phrased differently, or one that cannot be used here, can still exist: try other words, or pin records in Memory."));
  if(memory.length){wrap.append(el("div","source-label",`APPROVED MEMORY (${memory.length})`));for(const x of memory)wrap.append(itemNode(x))}
  if(evidence.length){wrap.append(el("div","source-label",`EVIDENCE (${evidence.length})`));for(const x of evidence)wrap.append(itemNode(x))}
  if(ctx.excluded.length)wrap.append(itemsDetails(`Considered but not used (${ctx.excluded.length})`,ctx.excluded,false));
  const removed=removedNote(ctx);if(removed)wrap.append(removed);
  const meta=el("div","msg-meta");meta.append(el("span","",[providerName("local"),turn.ms?`${(turn.ms/1000).toFixed(1)} s`:""].filter(Boolean).join(" · ")));
  if(isLast){const target=$("provider").value;meta.append(button(target==="local"?"Search again":`Ask ${providerName(target)}`,()=>regenerate(chat,turn)))}
  meta.append(removeButton(chat,turn));
  wrap.append(meta);return wrap;
}
async function copy(text,btn){const label=btn.querySelector("span")||btn;try{await navigator.clipboard.writeText(text);label.textContent="Copied"}catch{label.textContent="Copy failed"}setTimeout(()=>{label.textContent="Copy"},1500)}

// --- Composer, pins and views ----------------------------------------------------------------------------------
// Starters are editable user text, not a persistent mode or a hidden system instruction. They use the ordinary
// message/preview path. Do not overwrite a draft, submit, select a provider, or change a pending approval here.
const STUDY_STARTERS=[
  ["Explain a concept","Help me understand [topic]. Explain the intuition, define the key terms, and work through one example. State any assumptions or uncertainty."],
  ["Ask me questions","Help me explore [topic] through Socratic questions. Start by asking what I already understand, then ask one question at a time. Let me try before offering an answer."],
  ["Guide a solution","Help me work through [problem]. Ask about my attempt first, then offer one hint at a time. Let me do the next step; give a full solution if I ask for it."],
  ["Practice independently","Give me one practice problem about [topic], without the solution. Wait for my attempt, then give feedback on my reasoning. If I ask, offer a hint or the full answer."],
  ["Challenge my reasoning","Stress-test [idea or argument]. Identify assumptions, look for counterexamples, and distinguish a demonstrated error from an alternative interpretation. Ask me to defend the weakest step."],
  ["Synthesize sources","Help me synthesize [sources or question]. Compare the evidence available in this conversation and its approved context, separate evidence from inference, and identify gaps. Do not imply that you browsed or read sources you cannot access."]
];
function useStudyStarter(text){
  const input=$("message"),status=$("study-status");
  if(pendingTurn(activeChat())){status.textContent="Approve or cancel the pending message before choosing a starter.";return}
  if(input.value.length){status.textContent="Your draft is unchanged. Send or clear it before choosing a starter.";input.focus();return}
  input.value=text;autosize();input.focus();
  const start=text.indexOf("["),end=text.indexOf("]",start);
  input.setSelectionRange(start,end+1);
  status.textContent="Starter added. Replace the selected topic, then review or edit the whole message. No request was sent.";
}
function updateLimit(){
  const n=[...$("message").value.trim()].length,max=state.conversation.max_question_chars,out=$("composer-limit"),over=n>max;
  out.textContent=n>=max*0.8?`${n.toLocaleString()} / ${max.toLocaleString()}`:"";
  out.classList.toggle("bad",over);$("message").setAttribute("aria-invalid",over?"true":"false");
  return over;
}
function updateComposer(){
  const pending=pendingTurn(activeChat()),id=$("provider").value,p=state.providers.find(x=>x.id===id);
  const grant=activeChat()?.grant,granted=!pending&&!!grant&&(!webWanted()||!searchable(id)||grant.web)&&grant.provider===id&&grant.model===($("model").value||"")&&!!p?.ready;

  $("send").disabled=!!pending||state.draftFiles.some(f=>f.status==="reading");
  drawWeb();
  for(const b of $("study-options").querySelectorAll("button"))b.disabled=!!pending;
  $("study-status").textContent=pending?"Approve or cancel the pending message before choosing a starter.":"";
  const sending=pending?.status==="sending"&&pending.provider!=="local";
  const stopHadFocus=document.activeElement===$("stop");
  $("send").hidden=sending;$("stop").hidden=!sending;
  if(stopHadFocus&&!sending)$("message").focus();
  $("composer-note").textContent=sending?(pending.reply?"A reply is arriving. You can scroll and read freely; Stop or Esc ends it.":`Waiting for ${providerName(pending.provider)}. You can scroll and read freely; Stop or Esc cancels.`):pending?"Approve or cancel the message above first.":
    id==="local"?"Local: searches your vault. No model is called and nothing leaves this device.":
    granted?`${providerName(id)}: messages in this conversation are sent without a review. Each reply lists what was sent.`:
    p?.ready?`${providerName(id)}: before each message is sent you review exactly what leaves this device.`:
    `${providerName(id)} is not configured: set its API key and model, then restart VELA. You can still preview what would be sent.`;
  const over=updateLimit(),note=$("composer-note");note.classList.toggle("bad",over&&!pending);note.dataset.limit=over&&!pending?"1":"";
  if(over&&!pending)note.textContent=limitMessage();
  else if(granted)note.append(" ",button("Review each message again",()=>revokeGrant(activeChat())));
}
function autosize(){const t=$("message");t.style.height="auto";t.style.height=Math.min(t.scrollHeight,Math.max(220,Math.round(window.innerHeight*0.4)))+"px"}
function showView(view){
  $("chat-view").hidden=view!=="chat";$("memory-view").hidden=view!=="memory";$("builder-view").hidden=view!=="builder";
  for(const n of document.querySelectorAll("[data-view]"))n.classList.toggle("active",n.dataset.view===view);
  closeSidebar();
  if(view==="memory")refresh().catch(e=>setStatus(e.message,true));   // always show the vault as it is now
  if(view==="builder")drawBuilder();
}
// --- Builder: a read-only view of the Builder ledger (founder decision 2026-12-04) ---------------------------------
// Everything shown comes from /api/builder, which reads the ledger the server is configured with. Nothing here acts.
function when(seconds){return seconds?new Date(seconds*1000).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short"}):"—"}
async function drawBuilder(){
  const body=$("builder-body");body.replaceChildren(el("p","micro","Reading the Builder ledger…"));
  let data;try{data=await api("/api/builder")}catch(e){body.replaceChildren(el("p","warn",`The Builder view could not be loaded: ${e.message}`));return}
  if(!data.available){
    const panel=el("div","panel builder-empty");
    panel.append(el("h2","",data.configured?"No ledger to show":"Not configured"),el("p","",data.reason),
      el("p","micro","Builder runs from its own reviewed command-line tooling. When the operator creates a ledger at builder/ledger.sqlite3 in VELA's state folder, its tasks and evidence appear here. Nothing is shown until then; VELA never invents Builder activity."));
    body.replaceChildren(panel);return;
  }
  const out=[];
  const head=el("p","micro builder-summary",`${data.tasks.length} task${s(data.tasks.length)} · ${data.event_count} evidence event${s(data.event_count)} · read-only · merge never authorized here`);
  out.push(head);
  if(!data.tasks.length)out.push(el("p","empty","The ledger holds no tasks yet."));
  else{
    const table=el("table","builder-table"),thead=el("thead"),hr=el("tr");
    for(const h of ["Task","Objective","Phase","Attempts","Waiting on","Candidate"])hr.append(el("th","",h));
    thead.append(hr);const tbody=el("tbody");
    for(const t of data.tasks){
      const row=el("tr");
      const waits=[...(t.hold?[`founder decision: ${t.hold}`]:[]),...t.waiting_on];
      row.append(el("td","mono",t.id),el("td","",t.objective||"—"),el("td","mono phase",t.phase),
        el("td","mono",`${t.attempts} / ${t.max_attempts??"—"}`),el("td","",waits.length?waits.join(", "):"—"),
        el("td","mono",t.candidate?String(t.candidate).slice(0,12):"—"));
      tbody.append(row);
    }
    table.append(thead,tbody);const wrap=el("div","table-wrap");wrap.append(table);out.push(wrap);
  }
  if(data.events.length){
    out.push(el("h2","builder-events-title",`Latest evidence events (${Math.min(data.events.length,data.event_count)} of ${data.event_count})`));
    const list=el("ol","builder-events");
    for(const e of data.events){const li=el("li");li.append(el("span","mono",when(e.at)),el("span","mono",e.task||"—"),el("span","",e.kind.replaceAll("_"," ")));list.append(li)}
    out.push(list);
  }
  body.replaceChildren(...out);
}
function closeSidebar(){$("shell").classList.remove("sidebar-open")}

// --- Memory: records, claims, revalidation and provenance --------------------------------------------------------
// A request that changes the vault (ADR-0008 §6.2). A 4xx answer is a refusal and the vault is unchanged: invalid
// deletions and restores are refused, never partly applied (ADR-0006 D-B). Any other failure, including no answer at
// all, leaves the outcome unknown, so the tab acts as if the change happened (fail closed) before the error is shown.
async function vaultChange(url,options,ifUnknown,validResult=()=>true){
  SovereignModels.suspend();
  try{
    const result=await api(url,options);
    if(!validResult(result))throw new Error("The server's response could not be verified.");
    return result;
  }
  catch(e){e.unknown=!(e.status>=400&&e.status<500);if(e.unknown)ifUnknown();throw e}
  finally{SovereignModels.resume();}
}
// Forget is bound to the preview's impact token. A successful reply must name exactly that plan's identities,
// once each, with consistent counts. Syntactically valid but incomplete JSON is still an unknown outcome.
function validForgetResult(plan,result){
  const sameIds=(actual,expected)=>{
    if(!Array.isArray(actual)||actual.length!==expected.length||!actual.every(id=>typeof id==="string"))return false;
    const ids=new Set(actual);
    return ids.size===expected.length&&expected.every(item=>ids.has(item.id));
  };
  return result?.removed===true&&sameIds(result.record_ids,plan.records)&&sameIds(result.claim_ids,plan.claims)&&
    result.records_forgotten===plan.records.length&&result.claims_forgotten===plan.claims.length;
}
async function refresh(){
  const q=$("search").value.trim();
  const data=await api("/api/memories"+(q?"?q="+encodeURIComponent(q):""));
  state.records=data.records;
  const available=new Set(data.records.map(x=>x.id));
  // A pinned record that is no longer listed is unpinned, so a pin is always visible where it was chosen.
  state.selected=new Set([...state.selected].filter(x=>available.has(x)));
  drawRecords();drawContext();await refreshClaims();
}
const SUPPORT_LABEL={supported:"EVIDENCE INTACT",stale:"EVIDENCE CORRECTED — RE-CHECK",orphaned:"EVIDENCE MISSING OR UNVERIFIED — UNSUPPORTED"};
// Evidence-set integrity (ADR-0006, D-A): shown only when the complete evidence set is not committed.
const INTEGRITY_LABEL={unconfirmed:"MADE BEFORE SCHEMA 5 — REVALIDATION REQUIRED",mismatch:"EVIDENCE LINKS CHANGED — NOT AUTHORITATIVE"};
const CLAIM_ACTIONS={proposed:["approve","reject","contest","correct"],approved:["contest","reject","correct"],contested:["approve","reject","correct"],rejected:[],superseded:[]};
const claimsPage=cursor=>api("/api/claims"+(cursor?`?cursor=${encodeURIComponent(cursor)}`:""));
async function refreshClaims(){
  // Reload as many pages as were already shown, so older claims stay visible after a decision.
  const want=Math.max(state.claims.length,1);let claims=[],cursor=null;
  do{const page=await claimsPage(cursor);claims=claims.concat(page.claims);cursor=page.next_cursor}while(cursor&&claims.length<want);
  state.claims=claims;state.claimsCursor=cursor;drawClaims();
}
async function loadOlderClaims(){
  const page=await claimsPage(state.claimsCursor);const seen=new Set(state.claims.map(c=>c.id));
  state.claims=state.claims.concat(page.claims.filter(c=>!seen.has(c.id)));state.claimsCursor=page.next_cursor;drawClaims();
}
async function claimAction(c,action){
  const body={confirm:true,expected_status:c.status};
  if(action==="approve"&&!confirm("Approve this claim as an accurate interpretation of its evidence?"))return;
  if(action==="reject"&&!confirm(c.status==="approved"?"Revoke your approval and reject this claim? Rejection is final.":"Reject this claim? Rejection is final."))return;
  if(action==="contest"){const note=prompt("Why is this claim contested?");if(note===null)return;body.note=note.slice(0,500)||null}
  if(action==="correct"){
    const text=prompt("Corrected claim (the old claim is kept as superseded history):",c.text);if(text===null||!text.trim())return;
    body.text=text;body.source_ids=selectedRecords().length?selectedRecords().map(x=>x.id):c.source_ids;action="supersede";
  }
  try{await api(`/api/claims/${encodeURIComponent(c.id)}/${action}`,{method:"POST",body:JSON.stringify(body)});await refreshClaims()}catch(e){alert(e.message)}
}
function drawClaims(){
  $("claim-count").textContent=`${state.claims.length}${state.claimsCursor?"+":""} claims`;$("more-claims").hidden=!state.claimsCursor;
  const container=$("claims-list");container.replaceChildren();
  if(!state.claims.length){container.append(el("p","empty","No claims yet. Select evidence above and propose an interpretation."));return}
  for(const c of state.claims){
    const wrapper=el("div","record claim "+(c.authoritative?"authoritative":"not-authoritative"));
    const statusLabel=c.authoritative?"APPROVED MEMORY":c.status==="approved"?"APPROVED · NO LONGER AUTHORITATIVE":c.status.toUpperCase()+" · NOT AUTHORITATIVE";
    const tags=el("div","record-actions");
    tags.append(el("span","tag claim-"+(c.authoritative?"approved":c.status==="approved"?"stale":c.status),statusLabel),el("span","tag claim-"+c.support,SUPPORT_LABEL[c.support]),el("span","tag",{model:"MODEL-PROPOSED",human:"HUMAN-WRITTEN",imported:"IMPORTED · UNVERIFIED"}[c.origin]));
    if(c.integrity!=="committed")tags.append(el("span","tag claim-"+(c.integrity==="unconfirmed"?"stale":"orphaned"),INTEGRITY_LABEL[c.integrity]||"EVIDENCE SET UNKNOWN"));
    wrapper.append(tags,el("div","record-main",c.text));
    const evidence=el("div","claim-sources");
    for(const src of c.sources)evidence.append(el("div","",`Evidence ${src.id.slice(0,8)} [${src.state}]: ${src.content??"(not in this vault)"}`));
    const history=c.history.map(e=>`${e.to_status} by ${e.actor} ${displayDate(e.at)}${e.note?` (“${e.note}”)`:""}`).join(" → ");
    evidence.append(el("div","",`History: ${history}`+(c.supersedes_id?` · replaces ${c.supersedes_id.slice(0,8)}`:"")+(c.superseded_by?` · replaced by ${c.superseded_by.slice(0,8)}`:"")));
    wrapper.append(evidence);
    const foot=el("div","record-foot");const actions=el("div","record-actions");
    for(const action of CLAIM_ACTIONS[c.status]){const btn=el("button","",action[0].toUpperCase()+action.slice(1));btn.addEventListener("click",()=>claimAction(c,action));actions.append(btn)}
    if(c.integrity==="unconfirmed"&&CLAIM_ACTIONS[c.status].length){const btn=el("button","","Revalidate");btn.addEventListener("click",()=>openRevalidation(c));actions.append(btn)}
    const del=el("button","","Delete");del.addEventListener("click",async()=>{if(!confirm("Delete this claim and its history? Its evidence is not affected."))return;try{await vaultChange(`/api/claims/${encodeURIComponent(c.id)}`,{method:"DELETE"},()=>purgeForgotten(["claim:"+c.id],"unknown"));purgeForgotten(["claim:"+c.id],"claim");await refreshClaims()}catch(e){alert(e.unknown?`The deletion's outcome is unknown (${e.message}): conversations in this tab that used this claim were cleared.`:e.message)}});
    const why=el("button","","Provenance");why.addEventListener("click",()=>openProvenance("claim",c.id));
    actions.append(why,del);foot.append(el("span","",displayDate(c.created_at)),actions);wrapper.append(foot);container.append(wrapper)
  }
}
// Governed revalidation of a claim made before schema 5 (ADR-0006, D-A): every surviving source is shown in full and
// must be ticked before confirming; the request names exactly the links shown, so it never covers unseen evidence.
function openRevalidation(c){
 state.reval=c;$("reval-claim").replaceChildren(el("small","",`claim · ${c.status.toUpperCase()} · ${SUPPORT_LABEL[c.support]}`),document.createTextNode(c.text));
 const list=$("reval-evidence");list.replaceChildren();const boxes=[];
 for(const src of c.sources){
  const row=el("label","reval-source");const box=document.createElement("input");box.type="checkbox";box.disabled=src.state!=="active";
  const body=el("div","record-main");body.append(el("small","",`source ${src.id.slice(0,8)} · ${src.state}${src.sensitivity?" · "+src.sensitivity.toUpperCase():""}`),document.createTextNode(src.content??"(not in this vault)"));
  row.append(box,body);boxes.push(box);list.append(row);
 }
 const ok=c.support==="supported";
 $("reval-blocked").hidden=ok;$("reval-blocked").textContent=ok?"":`Its surviving evidence is ${c.support}, so it cannot be confirmed as it stands. Reconstruct it with evidence you choose.`;
 const sync=()=>{$("reval-confirm").disabled=!ok||!boxes.every(b=>b.checked)};for(const b of boxes)b.addEventListener("change",sync);sync();
 $("reval-note").value="";$("reval-dialog").showModal();
}
async function confirmRevalidation(){
 const c=state.reval;
 const body={confirm:true,expected_status:c.status,note:$("reval-note").value.trim().slice(0,500)||null,
  evidence:c.sources.map(src=>({id:src.id,evidence_sha256:c.source_hashes[src.id]}))};
 try{await api(`/api/claims/${encodeURIComponent(c.id)}/revalidate`,{method:"POST",body:JSON.stringify(body)});$("reval-dialog").close();await refreshClaims()}catch(e){alert(e.message)}
}
function drawRecords(){
  $("count").textContent=`${state.records.length} shown`;
  const container=$("records");container.replaceChildren();
  if(!state.records.length){container.append(el("p","empty","No records found. Capture a thought, or search a different phrase."));return}
  for(const record of state.records){
    const wrapper=el("div","record");const top=el("div","record-top");
    const ck=el("input");ck.type="checkbox";ck.checked=state.selected.has(record.id);
    ck.setAttribute("aria-label","Pin record for conversations");ck.addEventListener("change",()=>{if(ck.checked){if(state.selected.size>=8){ck.checked=false;alert("Pin up to eight sources.");return}state.selected.add(record.id)}else state.selected.delete(record.id);drawContext()});
    const txt=el("div","record-main",record.content);top.append(ck,txt);wrapper.append(top);
    const foot=el("div","record-foot");const t=el("span","tag"+(record.sensitivity==="sensitive"?" sensitive":""),record.sensitivity.toUpperCase());
    const created=el("span","",displayDate(record.created_at));const actions=el("div","record-actions");
    const edit=el("button","","Correct");edit.addEventListener("click",()=>{$("edit-text").value=record.content;state.editId=record.id;$("edit-dialog").showModal()});
    const remove=el("button","","Forget");remove.addEventListener("click",async()=>{
      try{
        // The server computes exactly what Forget will remove (same plan it executes); never estimate it here.
        const plan=await api(`/api/memories/${encodeURIComponent(record.id)}/forget-preview`);
        const older=plan.records_forgotten-1;
        const shown=plan.claims.slice(0,5).map(c=>`  • [${c.status}] ${c.text}`).join("\n");
        const rest=plan.claims_forgotten>5?`\n  …and ${plan.claims_forgotten-5} more`:"";
        if(!confirm(`Forget this record${older?` and its ${older} earlier revision(s)`:""}, and ${plan.claims_forgotten} claim(s) derived from them?${plan.claims_forgotten?"\n\n"+shown+rest:""}\n\nThey are removed from the active vault and will not return on import or restore. In this tab's conversations, everything from the first message that used them onward is cleared. Backups and copies already sent to a provider may retain them.`))return;
        const planned=[...plan.records.map(x=>"record:"+x.id),...plan.claims.map(c=>"claim:"+c.id)];
        const r=await vaultChange(`/api/memories/${encodeURIComponent(record.id)}?expected_impact=${plan.impact_token}`,{method:"DELETE"},()=>purgeForgotten(planned,"unknown"),result=>validForgetResult(plan,result));
        state.selected.delete(record.id);purgeForgotten([...r.record_ids.map(i=>"record:"+i),...r.claim_ids.map(i=>"claim:"+i)]);
        const done=`Forgot ${r.records_forgotten} record revision(s) and ${r.claims_forgotten} derived claim(s); conversations in this tab no longer show them. Backups and provider copies are not covered.`;
        try{await refresh()}catch(e){setStatus(`${done} The library could not be refreshed (${e.message}).`,true);return}
        setStatus(done);
      }catch(e){setStatus(e.unknown?`The Forget's outcome is unknown (${e.message}): conversations in this tab that used these items were cleared.`:e.message,true)}
    });
    const why=el("button","","Provenance");why.addEventListener("click",()=>openProvenance("record",record.id));
    actions.append(why,edit,remove);foot.append(t,created,actions);wrapper.append(foot);container.append(wrapper)
  }
}
function selectedRecords(){return state.records.filter(r=>state.selected.has(r.id))}
function drawContext(){
  // Pinned records are considered first for the next messages, but still pass every authority and disclosure rule.
  const chosen=selectedRecords();$("selected-count").textContent=`${chosen.length} pinned for conversations`;$("claim-source-count").textContent=String(chosen.length);
  const pins=$("pins");pins.replaceChildren();pins.hidden=!chosen.length;if(!chosen.length)return;
  pins.append(el("span","pins-label","Pinned for your next messages:"));
  for(const r of chosen){
    const chip=el("span","pin"+(r.sensitivity==="sensitive"?" sensitive":""),r.content.length>40?r.content.slice(0,40)+"…":r.content);chip.title=r.content;
    const x=button("×",()=>{state.selected.delete(r.id);drawRecords();drawContext()},"pin-remove");x.setAttribute("aria-label","Unpin");chip.append(x);pins.append(chip);
  }
  pins.append(button("Clear",()=>{state.selected.clear();drawRecords();drawContext()}));
}
const REASON_LABEL={invalid_state:"record in an unrecognized state — never used",superseded:"superseded",rejected:"rejected",contested:"contested",not_authoritative:"not approved memory",stale:"evidence corrected",orphaned:"evidence missing or unverified",revalidation_required:"made before schema 5 — awaits your revalidation",evidence_set_mismatch:"evidence links differ from their commitment — never used",sensitive_cloud:"sensitive — stays on this device",not_relevant:"not relevant to the message",duplicate:"duplicate content",budget_exceeded:"context budget exceeded"};
function itemNode(x){
 const node=el("div","context-item"+(x.role?"":" excluded"));
 const kind=x.role==="approved_memory"?"◆ approved memory":x.role==="evidence"?"▤ evidence":`✕ ${REASON_LABEL[x.reason]||x.reason}`;
 const meta=[x.label?`${kind} [${x.label}]`:kind,x.type==="claim"?`claim ${x.id.slice(0,8)} · ${x.status} · ${storedDate(x.created_at)?`recorded ${storedDate(x.created_at)}`:"recorded date not available"} · evidence ${x.source_ids.map(i=>i.slice(0,8)).join(", ")}`:`source ${x.id.slice(0,8)} · ${storedDate(x.created_at)||"date not available"}`,x.sensitivity.toUpperCase()];
 if(x.relevance.pinned)meta.push("PINNED");
 node.append(el("small","",meta.join(" · ")),document.createTextNode(x.content.length>280?x.content.slice(0,280)+"…":x.content));
 const why=el("button","text-button","Provenance ↗");why.type="button";why.addEventListener("click",()=>openProvenance(x.type==="claim"?"claim":"record",x.id));node.append(why);return node;
}
// --- SB-2a provenance navigation (read-only; never changes what a model may see) ---
// Identity is (kind, id): a record and a claim may share an id, so nodes and edge endpoints are keyed by both.
const EDGE_STATE={active:"evidence intact",superseded:"evidence since corrected"};
const provKey=x=>`${x.kind}:${x.id}`;
function claimStatusLabel(c){return c.authoritative?"APPROVED MEMORY":c.status==="approved"?"APPROVED · NO LONGER AUTHORITATIVE":c.status.toUpperCase()+" · NOT AUTHORITATIVE"}
function provItem(graph,node,note){
 const row=el("div","prov-item");const body=el("div","prov-text");
 const kind=node.kind==="claim"?[`claim · ${claimStatusLabel(node)} · ${SUPPORT_LABEL[node.support]}`,node.integrity!=="committed"?INTEGRITY_LABEL[node.integrity]||"EVIDENCE SET UNKNOWN":""].filter(Boolean).join(" · "):`source record · ${node.status.toUpperCase()} · ${node.sensitivity.toUpperCase()}`;
 body.append(el("small","",[kind,displayDate(node.created_at),note].filter(Boolean).join(" · ")),document.createTextNode(node.text_truncated?node.text+"…":node.text));
 const actions=el("div","record-actions");
 if(provKey(node)!==provKey(graph.focus)){const go=el("button","","Open");go.type="button";go.addEventListener("click",()=>openProvenance(node.kind,node.id));actions.append(go)}
 if(node.kind==="record"&&node.status==="active"){const pin=el("button","",state.selected.has(node.id)?"Pinned":"Pin for conversations");pin.type="button";pin.addEventListener("click",()=>pinFromProvenance(node.id,pin));actions.append(pin)}
 row.append(body,actions);return row;
}
function provSection(container,title,items,empty="None stored."){container.append(el("div","source-label",title));if(!items.length){container.append(el("p","empty",empty));return}for(const i of items)container.append(i)}
function renderProvenance(graph){
 const body=$("prov-body");body.replaceChildren();
 const byKey=new Map(graph.nodes.map(n=>[provKey(n),n]));const focusKey=provKey(graph.focus);const focus=byKey.get(focusKey);
 const out=type=>graph.edges.filter(e=>e.type===type&&provKey(e.from)===focusKey);const into=type=>graph.edges.filter(e=>e.type===type&&provKey(e.to)===focusKey);
 const near=new Set([focusKey]);const item=(end,note)=>{near.add(provKey(end));return provItem(graph,byKey.get(provKey(end)),note)};
 const head=el("div","prov-focus");head.append(provItem(graph,focus,"selected"));body.append(head);
 if(focus.kind==="claim"){
  const why=focus.authoritative?"Approved by you, and every piece of evidence it cites is present and unchanged.":focus.status!=="approved"?`Not approved memory: its status is ${focus.status}.`:focus.support!=="supported"?{stale:"You approved it, but evidence it cites has since been corrected; it no longer counts as approved memory.",orphaned:"You approved it, but evidence it cites is missing or has changed; it no longer counts as approved memory."}[focus.support]:{unconfirmed:"You approved it before schema 5, and VELA cannot prove its evidence set is complete; it counts as approved memory again once you revalidate it in the claims list.",mismatch:"You approved it, but its evidence links no longer match the set committed when it was made; it no longer counts as approved memory."}[focus.integrity]||"It does not count as approved memory.";
  body.append(el("p","micro",why));
  provSection(body,"SUPPORTED BY (evidence this claim cites)",out("SUPPORTED_BY").map(e=>item(e.to,EDGE_STATE[e.evidence_state])),focus.support==="orphaned"?"No verified evidence: what it cited is missing or has changed since the claim was made.":"None stored.");
  provSection(body,"SUPERSEDES (the earlier claim it replaced)",out("SUPERSEDES").map(e=>item(e.to)));
  provSection(body,"SUPERSEDED BY (the claim that replaced it)",into("SUPERSEDES").map(e=>item(e.from)));
  provSection(body,"DECISION HISTORY",focus.history.map(h=>el("p","",`${displayDate(h.at)} · ${h.from_status?h.from_status+" → ":""}${h.to_status} · by ${h.actor}${h.note?` · “${h.note}”`:""}`)));
  if(!focus.history_complete)body.append(el("p","micro",`Showing the ${focus.history.length} most recent decisions. The full history is kept in your vault and in exports.`));
 }else{
  provSection(body,"CITED BY (claims resting on this record)",into("SUPPORTED_BY").map(e=>item(e.from,EDGE_STATE[e.evidence_state])));
  provSection(body,"CORRECTS (the earlier revision)",out("CORRECTS").map(e=>item(e.to)));
  provSection(body,"CORRECTED BY (the newer revision)",into("CORRECTS").map(e=>item(e.from)));
 }
 const further=graph.nodes.filter(n=>!near.has(provKey(n)));
 if(graph.hops>1)provSection(body,"FURTHER LINKS (two steps away)",further.map(n=>provItem(graph,n,"")));
 if(graph.truncated)body.append(el("p","micro","More linked items exist than this view shows; open one of them to continue."));
}
async function openProvenance(kind,id){
 state.provFocus={kind,id};const dialog=$("prov-dialog");
 try{const graph=await api(`/api/provenance/${encodeURIComponent(kind)}/${encodeURIComponent(id)}?hops=${$("prov-hops").value}`);renderProvenance(graph)}
 catch(e){$("prov-body").replaceChildren(el("p","empty",e.status===404?"This item is no longer in your vault.":`Could not load provenance: ${e.message}`))}
 if(!dialog.open)dialog.showModal();
}
function pinFromProvenance(id,button){
 if(!state.records.some(r=>r.id===id)){button.textContent="Not in the current library view";return}
 if(!state.selected.has(id)&&state.selected.size>=8){button.textContent="Up to eight sources";return}
 state.selected.add(id);drawRecords();drawContext();button.textContent="Pinned";
}

// --- Start ------------------------------------------------------------------------------------------------------
// --- VELA identity and appearance (WP-02) -------------------------------------------------------------------------
const SVG_NS="http://www.w3.org/2000/svg";
function svgEl(tag,attrs){const n=document.createElementNS(SVG_NS,tag);for(const [k,v] of Object.entries(attrs||{}))n.setAttribute(k,v);return n}
function brandMark(){
  const svg=svgEl("svg",{viewBox:"0 0 24 24",class:"brand-mark big","aria-hidden":"true"});
  svg.append(svgEl("path",{d:"M4 6 L12 19 L20 6"}),svgEl("circle",{cx:4,cy:6,r:1.6}),svgEl("circle",{cx:20,cy:6,r:1.6}),svgEl("circle",{class:"vertex",cx:12,cy:19,r:2}));
  return svg;
}
// The button names the appearance it switches to; Daylight and Blue Hour are the two VELA themes.
function themeLabel(){const root=document.documentElement,dark=root.dataset.theme!=="light",b=$("appearance");b.textContent=dark?"Daylight appearance":"Blue Hour appearance";b.title=`Current: ${dark?"Blue Hour":"Daylight"}. ${root.dataset.themeChosen?"Remembered on this computer.":"Follows your system appearance until you choose."}`}
// The chosen theme is kept by the local server beside the vault (founder decision 2026-12-04), never in browser storage.
function applyPreferences(prefs){
  const root=document.documentElement,theme=prefs?.theme;
  if(theme==="light"||theme==="dark"){root.dataset.theme=theme;root.dataset.themeChosen="1"}
  themeLabel();
}

// --- Conversation title editing (WP-01) ---------------------------------------------------------------------------
let renaming=null;   // {chat, close}: the single open title editor
function startRename(){
  const chat=activeChat();if(!chat||renaming)return;
  const slot=$("title-slot"),h=$("chat-title"),input=el("input","title-input");
  const initial=chatTitle(chat);
  Object.assign(input,{id:"title-input",type:"text",value:initial});
  input.setAttribute("aria-label","Conversation title");input.setAttribute("aria-describedby","title-help");
  const help=el("span","title-help","Enter to save · Esc to cancel · empty restores the automatic title");help.id="title-help";
  h.hidden=true;$("rename-chat").hidden=true;slot.prepend(input);slot.append(help);input.focus();input.select();
  let closed=false;
  const close=()=>{closed=true;renaming=null;input.remove();help.remove();h.hidden=false;$("rename-chat").hidden=!activeChat()};
  renaming={chat,close};
  const save=(inPlace=false)=>{
    if(closed)return true;
    const value=input.value.replace(/\s+/g," ").trim();
    if([...value].length>TITLE_MAX){help.textContent=`A title can be at most ${TITLE_MAX} characters (this one has ${[...value].length}).`;help.classList.add("bad");input.setAttribute("aria-invalid","true");return false}
    if(value!==initial){chat.customTitle=value||null;saveTitle(chat)}   // unchanged: nothing is stored
    close();
    if(inPlace){   // blur: update text without rebuilding, so the click that caused the blur still lands
      $("chat-title").textContent=chatTitle(chat);
      for(const n of document.querySelectorAll(".chat-item.active .chat-name"))n.textContent=chatTitle(chat);
      return true;
    }
    draw(chat);$("rename-chat").focus();return true;
  };
  input.addEventListener("keydown",e=>{
    if(e.key==="Enter"&&!e.isComposing){e.preventDefault();save()}
    else if(e.key==="Escape"){e.preventDefault();e.stopPropagation();close();$("rename-chat").focus()}
  });
  input.addEventListener("blur",()=>{save(true)});   // an invalid title stays open with its error; nothing is cut
}
async function init(){
 document.title=VELA_IDENTITY.name;$("brand-name").textContent=VELA_IDENTITY.name;$("brand-tagline").textContent=VELA_IDENTITY.tagline;
 const status=await api("/api/status");state.providers=status.providers;
 if(status.files)state.files={...state.files,...status.files};
 if(status.conversation)state.conversation={...state.conversation,...status.conversation};
 applyPreferences(status.preferences);
 const select=$("provider");select.replaceChildren();
 for(const p of status.providers){const opt=el("option","",providerName(p.id)+(p.cloud&&!p.ready?" (not configured)":""));opt.value=p.id;select.append(opt)}
 select.value=(status.providers.find(p=>p.cloud&&p.ready)||{id:"local"}).id;
 updateModels();
 select.addEventListener("change",()=>{updateModels();const chat=activeChat();if(chat){chat.provider=select.value;chat.model=$("model").value}updateComposer();drawChat()});
 $("model").addEventListener("change",()=>{const chat=activeChat();if(chat)chat.model=$("model").value;updateComposer()});
 $("connections").addEventListener("click",showConnections);
 $("usage").addEventListener("toggle",()=>{if($("usage").open)loadUsage()});
 $("visual-examples").addEventListener("click",showExamples);
 $("appearance").addEventListener("click",()=>{const root=document.documentElement,light=root.dataset.theme!=="light";root.dataset.theme=light?"light":"dark";root.dataset.themeChosen="1";themeLabel();
   api("/api/preferences",{method:"PUT",body:JSON.stringify({theme:root.dataset.theme})}).catch(()=>{$("appearance").title+=" Not saved: the server could not store it."})});
 themeLabel();
 window.matchMedia?.("(prefers-color-scheme: dark)")?.addEventListener?.("change",()=>queueMicrotask(themeLabel));   // brand.js follows the system
 $("connections-close").addEventListener("click",()=>$("connections-dialog").close());
 $("export-chat").addEventListener("click",exportConversation);
 $("text-file").addEventListener("change",loadTextAttachment);
 $("chat-files").addEventListener("change",()=>{const picked=[...$("chat-files").files];$("chat-files").value="";attachFiles(picked);$("message").focus()});
 $("web-toggle").addEventListener("click",toggleWeb);
 const dropsFiles=e=>[...(e.dataTransfer?.types||[])].includes("Files");
 $("chat-view").addEventListener("dragover",e=>{if(dropsFiles(e)){e.preventDefault();$("composer").classList.add("dropping")}});
 $("chat-view").addEventListener("dragleave",e=>{if(!$("chat-view").contains(e.relatedTarget))$("composer").classList.remove("dropping")});
 $("chat-view").addEventListener("drop",e=>{if(!dropsFiles(e))return;e.preventDefault();$("composer").classList.remove("dropping");attachFiles([...e.dataTransfer.files])});
 $("message").addEventListener("paste",e=>{const pasted=[...(e.clipboardData?.files||[])];if(pasted.length&&!e.clipboardData.getData("text/plain")){e.preventDefault();attachFiles(pasted)}});
 $("composer").addEventListener("submit",e=>{e.preventDefault();send()});
 $("message").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();send()}});
 $("message").addEventListener("input",()=>{autosize();if(updateLimit()||$("composer-note").dataset.limit)updateComposer()});
 $("messages").addEventListener("scroll",()=>{follow.on=atBottom($("messages"));showJump()},{passive:true});
 $("jump-latest").addEventListener("click",jumpToLatest);
 const stopActive=()=>{const chat=activeChat(),turn=pendingTurn(chat);if(turn?.status==="sending"&&turn.provider!=="local"){stopGeneration(chat,turn);$("message").focus()}};
 $("stop").addEventListener("click",stopActive);
 document.addEventListener("keydown",e=>{if(e.key==="Escape"&&!$("stop").hidden&&!renaming&&!document.querySelector("dialog[open]")){e.preventDefault();stopActive()}});
 $("rename-chat").addEventListener("click",startRename);
 $("chat-title").addEventListener("dblclick",startRename);
 document.addEventListener("keydown",e=>{if(e.key==="F2"&&!$("chat-view").hidden&&!document.querySelector("dialog[open]")){e.preventDefault();startRename()}});
 for(const [label,text] of STUDY_STARTERS)$("study-options").append(button(label,()=>useStudyStarter(text),"suggestion"));
 $("new-chat").addEventListener("click",()=>{const chat=activeChat();if(chat&&!chat.turns.length){showView("chat");$("message").focus();return}newChat()});
 $("chat-search").addEventListener("input",e=>{state.query=e.target.value.trim();drawChatList()});
 $("toggle-sidebar").addEventListener("click",e=>{e.stopPropagation();$("shell").classList.toggle("sidebar-open")});
 document.querySelector("main").addEventListener("click",closeSidebar);   // tapping outside the drawer closes it
 for(const nav of document.querySelectorAll("[data-view]"))nav.addEventListener("click",()=>showView(nav.dataset.view));
 $("save").addEventListener("click",async()=>{const content=$("note").value.trim();if(!content){setStatus("Write a note first.",true);return}
   if(recordTooLong(content)){setStatus(recordTooLong(content),true);return}$("save").disabled=true;try{await api("/api/memories",{method:"POST",body:JSON.stringify({content,sensitivity:$("sensitivity").value})});$("note").value="";$("search").value="";await refresh();setStatus("Source record saved locally. No model was contacted.")}catch(e){setStatus(e.message,true)}finally{$("save").disabled=false}});
 $("more-claims").addEventListener("click",()=>loadOlderClaims().catch(e=>alert(e.message)));
 $("add-claim").addEventListener("click",async()=>{const text=$("claim-text").value.trim();const source_ids=selectedRecords().map(x=>x.id);if(!text||!source_ids.length){alert("Select at least one source record and write the claim.");return}try{await api("/api/claims",{method:"POST",body:JSON.stringify({text,source_ids})});$("claim-text").value="";await refreshClaims()}catch(e){alert(e.message)}});
 $("refresh").addEventListener("click",()=>refresh().catch(e=>alert(e.message)));
 $("search").addEventListener("keydown",e=>{if(e.key==="Enter")refresh().catch(err=>alert(err.message))});
 $("edit-form").addEventListener("submit",async e=>{e.preventDefault();if(recordTooLong($("edit-text").value)){alert(recordTooLong($("edit-text").value));return}try{const original=state.records.find(r=>r.id===state.editId);await api(`/api/memories/${encodeURIComponent(state.editId)}/correct`,{method:"POST",body:JSON.stringify({content:$("edit-text").value,sensitivity:original.sensitivity})});state.selected.delete(state.editId);$("edit-dialog").close();$("search").value="";await refresh();setStatus("Correction saved as new active revision.")}catch(err){alert(err.message)}});
 $("cancel-edit").addEventListener("click",()=>$("edit-dialog").close());
 $("prov-close").addEventListener("click",()=>$("prov-dialog").close());
 $("prov-hops").addEventListener("change",()=>{if(state.provFocus)openProvenance(state.provFocus.kind,state.provFocus.id)});
 $("reval-cancel").addEventListener("click",()=>$("reval-dialog").close());
 $("reval-confirm").addEventListener("click",confirmRevalidation);
 $("reval-reconstruct").addEventListener("click",()=>{const c=state.reval;$("reval-dialog").close();claimAction(c,"correct")});
 $("export").addEventListener("click",()=>{window.location.href="/api/export"});
 const loadFile=async(trusted)=>{const file=$("import-file").files[0];if(!file){alert("Choose an export file first.");return}
  let payload,r;
  try{payload=JSON.parse(await file.text())}catch(e){setStatus(e.message,true);return}
  if(trusted&&!confirm("Trusted restore: only for your own Sovereign backup. It restores prior approvals and applies its deletions to this vault. Every conversation in this tab is cleared. Continue?"))return;
  try{r=trusted?await vaultChange("/api/restore",{method:"POST",body:JSON.stringify({confirm_trusted_restore:true,backup:payload})},()=>clearAllConversations("unknown"))
               :await api("/api/import",{method:"POST",body:JSON.stringify(payload)})}
  catch(e){setStatus(e.unknown?`The restore's outcome is unknown (${e.message}): your vault may have changed, so every conversation in this tab was cleared.`:e.message,true);return}
  // A committed restore is a vault-state boundary (F-4): it can change canonical state in ways this tab cannot trace,
  // so every conversation is cleared now, synchronously, before the refresh or any other request can fail or wait.
  if(trusted)clearAllConversations("restore");
  invalidateReviews("Your vault changed since this preview. Review the updated context before sending.");
  const skipped=r.records_skipped?` ${r.records_skipped} records were skipped because they would replace, resurrect or re-support existing evidence.`:"";
  const done=(trusted?`Restored ${r.imported} records and ${r.claims_restored} claims (${r.approved_claims_restored} approved). Every saved conversation was cleared.`:`Imported ${r.imported} records; ${r.claims_imported_as_proposed} claims arrived as unverified proposals.`)+skipped;
  try{await refresh()}catch(e){setStatus(`${done} The library could not be refreshed (${e.message}); reload the page to see it.`,true);return}
  setStatus(done)};
 $("import").addEventListener("click",()=>loadFile(false));$("restore").addEventListener("click",()=>loadFile(true));
 try{await loadConversations()}catch(e){$("composer-note").textContent=`Saved conversations could not be loaded: ${e.message}`}
 drawChatList();drawChat();autosize();
 if($("usage").open)loadUsage();   // opened before the listeners were attached
 await refresh();
}
init().catch(err=>{$("composer-note").textContent="Initialization failed: "+err.message});

function selectedModel(){return state.providers.find(p=>p.id===$("provider").value)?.models?.find(m=>m.id===$("model").value)}
function updateModels(preferred){
  const provider=state.providers.find(p=>p.id===$("provider").value),select=$("model");
  const before=preferred??select.value;select.replaceChildren();
  for(const model of provider?.models||[]){const option=el("option","",model.id);option.value=model.id;select.append(option)}
  if(!select.options.length){const option=el("option","",provider?.cloud?"Set a model in Connections":"Evidence search");option.value="";select.append(option)}
  if(preferred && ![...select.options].some(o=>o.value===preferred)){const missing=el("option","",preferred+" (unavailable — refresh or explicitly choose another)");missing.value=preferred;select.append(missing)}
  select.value=[...select.options].some(o=>o.value===before)?before:provider?.default_model||select.options[0].value;
  select.disabled=!provider?.cloud||!!modelPicker?.pinned;
  updateEffort();
}
// Reasoning effort for the selected model, where its route documents levels. The empty choice sends none.
function updateEffort(preferred=$("effort").value){   // a redraw keeps the chosen level while the model still offers it
  const select=$("effort"),levels=selectedModel()?.capabilities?.reasoning_efforts||[];
  select.replaceChildren();const none=el("option","","Default effort");none.value="";select.append(none);
  for(const level of levels){const option=el("option","",`Effort · ${level}`);option.value=level;select.append(option)}
  select.value=levels.includes(preferred)?preferred:"";select.hidden=!levels.length;
}
function showConnections(){
  const box=$("connections-body");box.replaceChildren();
  for(const p of state.providers){
    const section=el("section","connection-row");section.append(el("h3","",providerName(p.id)),el("p","",p.cloud?(p.ready?"Configured — live connection not verified by this interface.":"Awaiting API key and model configuration."):"Local evidence retrieval. No generative model."));
    if(p.error)section.append(el("p","notice",p.error));
    for(const m of p.models||[]){section.append(el("p","micro",`${m.id} · ${m.capabilities?.streaming?"streaming":"non-streaming"}${m.capabilities?.history===false?" · new conversations only (reasoning replay unsupported)":""}${p.completedModels?.[m.id]?` · successful response in this tab at ${p.completedModels[m.id]}`:" · no successful response observed in this tab"}`))}
    box.append(section);
  }
  box.append(el("p","micro","Set OPENAI_API_KEY, ANTHROPIC_API_KEY or KIMI_API_KEY with the local launcher's secure prompt. Configure each provider's MODEL (and optional MODELS allowlist). Keys remain in the backend, never this browser. Separate API access/billing is required; subscriptions do not imply unlimited API usage. No connection test runs automatically."));
  $("connections-dialog").showModal();
}
function exportConversation(){
  const chat=activeChat();if(!chat||!chat.turns.length){alert("There is no conversation to export.");return}
  if(!confirm("Export a user-held copy? Future deletion and Forget cannot erase downloaded copies. This file is not a vault backup."))return;
  const data={format:"sovereign.transcript.v0",scope:"user-held copy; not canonical memory or restorable backup",title:chatTitle(chat),exported_at:new Date().toISOString(),messages:chat.turns.filter(t=>t.status!=="cleared").map(t=>({id:t.id,status:t.status,user:t.message,assistant:t.reply||null,files:(t.files||[]).map(f=>f.name),web:t.webUsed||null,provider:t.provider,model:t.model||null,usage:t.usage||null,configuration:t.options||{},reported_model:t.reportedModel||null,reported_upstream:t.reportedUpstream||null,visualization_version:t.visuals?SovereignUI.version:null,origin:t.status==="fixture"?"synthetic_fixture":"conversation"}))};
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const a=el("a");a.href=url;a.download="sovereign-conversation.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
// One source record holds at most 10,000 characters (store.MAX_CONTENT). The boxes never cut a paste: an over-long
// text is refused with a reason and kept, as in the composer.
const RECORD_MAX=10000;
function recordTooLong(text){const n=[...text].length;return n>RECORD_MAX?`This text is ${n.toLocaleString("en-US")} characters; one record holds at most ${RECORD_MAX.toLocaleString("en-US")}. Nothing was saved and your text is kept. Split it into several records.`:""}
async function loadTextAttachment(){
  const input=$("text-file"),file=input.files[0];if(!file)return;
  try{
    if(!/\.(txt|md|markdown)$/i.test(file.name)||file.size>48000)throw new Error("Choose a UTF-8 .txt or .md file of at most 48 KB.");
    const bytes=await file.arrayBuffer(),text=new TextDecoder("utf-8",{fatal:true}).decode(bytes);
    if(text.includes("\0"))throw new Error("NUL characters are not supported.");
    const digest=await crypto.subtle.digest("SHA-256",bytes),hash=[...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,"0")).join("");
    const content=`User-selected text source: ${file.name.slice(0,180)}\nSHA-256: ${hash}\n\n${text}`;
    if(content.length>10000)throw new Error("This source exceeds the 10,000-character record limit. Select a shorter excerpt; nothing was saved.");
    if($("note").value.length&&!confirm("Replace the unsaved source draft with this file preview?"))return;
    $("note").value=content;showView("memory");$("note").focus();
    setStatus("File preview only. Review the text and classification, then Save to vault. Pin it to include eligible excerpts in a separately approved request. No model was contacted.");
  }catch(e){alert(`Attachment not loaded: ${e.message}`)}finally{input.value=""}
}

// Shared registry controls; all preferences are transient and never grant egress.
let modelPicker=null,chosenOptions={},chosenKey="";
function modelSettings(){
  const {reasoning_effort,...rest}=chosenKey===$("provider").value+"/"+$("model").value?chosenOptions:{};
  return $("effort").value?{...rest,reasoning_effort:$("effort").value}:rest;
}
function initModelRegistry(){
 const toolbar=el('div','model-toolbar');const pick=button('Browse models',()=>modelPicker.open()),compare=button('Compare models',()=>{if(overLimit($('message').value.trim())){updateComposer();$('message').focus();return;}const chat=activeChat(),turn={id:'comparison-end'};const history=chat?historyBefore(chat,turn).history:[];modelPicker.compare({question:$('message').value,conversation:{history},source_ids:selectedRecords().map(r=>r.id),visuals:true});});
 toolbar.append(pick,compare);document.querySelector('.chat-header').append(toolbar);
 modelPicker=SovereignModels.create({getSelection:()=>$("provider").value!=="local"&&$("model").value?{provider:$("provider").value,model:$("model").value,options:modelSettings()}:null,onPin:pin=>{$("provider").disabled=pin;$("model").disabled=pin||$("provider").value==="local";},onCatalog:providers=>{state.providers=providers;const selected=$('provider').value;const before=$('model').value;$('provider').replaceChildren(...providers.map(p=>{const o=el('option','',providerName(p.id));o.value=p.id;return o;}));$('provider').value=selected;updateModels(before);},onSelect:value=>{chosenOptions=value.options;chosenKey=value.provider+"/"+value.model;$('provider').value=value.provider;updateModels(value.model);updateEffort(value.options?.reasoning_effort);const chat=activeChat();if(chat){chat.provider=value.provider;chat.model=value.model;}updateComposer();$('provider').disabled=modelPicker.pinned;}});
 $('provider').addEventListener('change',()=>{chosenOptions={};});$('model').addEventListener('change',()=>{chosenOptions={};updateEffort();});
}
window.addEventListener('DOMContentLoaded',initModelRegistry);

// Visual state belongs to an existing transient turn, never to a second store or outbound context.
// Weak keys release controls when Forget, restore or conversation deletion removes the turn.
const visualStates=new WeakMap();
function renderTurn(turn,cite,text=turn.reply){
 let states=visualStates.get(turn);if(!states){states=new Map();visualStates.set(turn,states);}
 return SovereignUI.mixed(text,cite,states);
}
function fixtureView(turn){
 const wrap=el('div','msg assistant fixture');
 wrap.append(el('p','fixture-origin','Synthetic example · no model called'),renderTurn(turn),
  el('p','micro','The specification is a fixture. Calculations run in your browser; controls stay local. This example is excluded from model history and does not read or write your vault.'),
  button('Use this question',()=>draftExample(turn.message),'secondary'));
 return wrap;
}
function draftExample(question){
 if(pendingTurn(activeChat())||$('message').value.trim()){alert('Your draft and pending request are unchanged. Send or clear them before using an example question.');return;}
 $('message').value=question;autosize();$('message').focus();
}
function showExamples(){
 const dialog=el('dialog','model-dialog examples-dialog');dialog.setAttribute('aria-label','Example conversations');
 const header=el('header');header.append(el('h2','','Explore an example'),button('Close',()=>dialog.close(),'secondary'));
 dialog.append(header,el('p','model-note','Five synthetic examples of what a response can contain. Open a fixture here, or use its question with your selected model through the usual context review. No model runs when you open an example.'));
 const list=el('div','example-list');
 for(const ex of SovereignExamples){
  const item=el('section','example-choice');item.append(el('h3','',ex.name),el('p','',ex.description));
  const actions=el('div','example-actions');actions.append(button('Open '+ex.name,()=>{
   const chat=newChat();chat.turns.push({id:uid(),status:'fixture',provider:null,model:null,visuals:true,message:ex.question,
    reply:ex.intro+'\n\n```sovereign-ui\n'+JSON.stringify(ex.spec)+'\n```\n\n'+ex.end});
   touch(chat);draw(chat);dialog.close();
  },'secondary'),button('Ask about '+ex.name,()=>{dialog.close();showView('chat');draftExample(ex.question);},'text-button'));
  item.append(actions);list.append(item);
 }
 dialog.append(list);dialog.addEventListener('close',()=>dialog.remove(),{once:true});document.body.append(dialog);dialog.showModal();
}
