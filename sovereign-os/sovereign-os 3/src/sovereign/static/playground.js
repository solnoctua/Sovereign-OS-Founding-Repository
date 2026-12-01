"use strict";
const $=id=>document.getElementById(id),node=(t,c,text)=>{const e=document.createElement(t);if(c)e.className=c;if(text!==undefined)e.textContent=text;return e;};
const examples=window.SovereignExamples;
let selected=null,replay=0,worker=null,workerTimer=null,workerListener=null;
const picker=SovereignModels.create({onSelect:value=>{selected=value;$('target').textContent=`${value.provider} / ${value.model}${value.options.reasoning_effort?' · '+value.options.reasoning_effort:''}`;}});
function show(ex){replay++;for(const b of $('examples').children)b.classList.toggle('active',b.dataset.id===ex.id);$('title').textContent=ex.title;$('description').textContent=ex.description;$('question').textContent=ex.question;$('spec-editor').value=JSON.stringify(ex.spec,null,2);$('spec').open=false;$('spec-status').textContent='';const text=ex.intro+'\n\n```sovereign-ui\n'+JSON.stringify(ex.spec)+'\n```\n\n'+ex.end;$('response').replaceChildren(SovereignUI.mixed(text));$('stream').onclick=async()=>{const id=++replay;$('stream').textContent='Streaming…';for(let i=0;i<text.length;i+=220){if(id!==replay)return;$('response').replaceChildren(SovereignUI.mixed(text.slice(0,i+220)));await new Promise(r=>setTimeout(r,20));}if(id===replay)$('stream').textContent='Replay streaming response';};history.replaceState(null,'','#'+ex.id);}
for(const ex of examples){const b=node('button');b.dataset.id=ex.id;b.append(node('span','',ex.icon),document.createTextNode(ex.name));b.onclick=()=>show(ex);$('examples').append(b);}show(examples.find(x=>x.id===location.hash.slice(1))||examples[0]);
$('theme').onclick=()=>{const dark=document.documentElement.dataset.theme!=='dark';document.documentElement.dataset.theme=dark?'dark':'light';$('theme').textContent=dark?'Light appearance':'Dark appearance';};
$('source').onclick=()=>{$('spec').open=!$('spec').open;if($('spec').open)$('spec').scrollIntoView({behavior:'smooth',block:'center'});};
$('apply-spec').onclick=()=>{try{const spec=JSON.parse($('spec-editor').value);$('response').replaceChildren(SovereignUI.render(spec));$('spec-status').textContent='Valid sovereign.ui.v1. Rendered locally.';}catch(e){$('spec-status').textContent=e.message;}};
$('models').onclick=()=>picker.open();
$('prepare').onclick=()=>{if(!selected){picker.open();return;}picker.preview({...selected,question:$('prompt').value,visuals:true,stream:true,source_ids:[]},$('live'));};
$('compare').onclick=()=>picker.compare({question:$('prompt').value,visuals:true,source_ids:[]});
$('artifact-code').value=`// Synthetic damped oscillation; returns validated data, never HTML.\nconst points = Array.from({length: 150}, (_, i) => {\n  const t = i / 12;\n  return [t, Math.exp(-0.2 * t) * Math.cos(3 * t)];\n});\nreturn {\n  version: "sovereign.ui.v1", title: "Damped oscillator",\n  blocks: [{ type: "chart", kind: "line", title: "Displacement over time",\n    series: [{ name: "Displacement", points }] }]\n};`;
function stopWorker(message){worker?.remove();worker=null;clearTimeout(workerTimer);workerTimer=null;if(workerListener)window.removeEventListener('message',workerListener);workerListener=null;$('artifact-stop').disabled=true;$('artifact-status').textContent=message;}
$('artifact-stop').onclick=()=>stopWorker('Terminated by user.');
$('artifact-run').onclick=()=>{
 stopWorker('');$('artifact-output').replaceChildren();const code=$('artifact-code').value;
 if(code.length>16000){$('artifact-status').textContent='Code exceeds 16,000 characters.';return;}
 const frame=document.createElement('iframe');frame.hidden=true;frame.sandbox='allow-scripts';frame.src='/artifact-sandbox';frame.title='Isolated artifact sandbox';worker=frame;const token=crypto.randomUUID();
 $('artifact-stop').disabled=false;$('artifact-status').textContent='Starting isolated sandbox…';
 const listener=e=>{if(worker!==frame||e.source!==frame.contentWindow||e.origin!=='null')return;
  if(e.data?.type==='artifact-ready'){clearTimeout(workerTimer);workerTimer=setTimeout(()=>{stopWorker('Execution deadline exceeded. Sandbox terminated.');},750);frame.contentWindow.postMessage({token,code},'*');return;}
  if(e.data?.token!==token)return;
  try{if(e.data.error)throw Error(e.data.error);SovereignUI.validate(e.data.result);$('artifact-output').replaceChildren(SovereignUI.render(e.data.result));stopWorker('Complete · validated output · sandbox terminated.');}catch{stopWorker('Invalid artifact output refused.');}
 };
 workerListener=listener;window.addEventListener('message',listener);workerTimer=setTimeout(()=>{stopWorker('Sandbox startup failed.');},5000);document.body.append(frame);
};
window.addEventListener('pagehide',()=>stopWorker('Stopped'));
