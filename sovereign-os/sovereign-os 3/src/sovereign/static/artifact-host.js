"use strict";
let worker;
addEventListener('message', event => {
 if(event.source!==parent || worker) return;
 const {code,token}=event.data||{};
 if(typeof code!=="string"||code.length>16000||typeof token!=="string")return;
 const source=`"use strict";self.onmessage=async event=>{try{const code=event.data;const result=await new Function('"use strict";\\n'+code)();self.postMessage({result});}catch{self.postMessage({error:"Artifact execution failed"});}};`;
 worker=new Worker(URL.createObjectURL(new Blob([source],{type:'application/javascript'})));
 worker.onmessage=e=>{parent.postMessage({token,...e.data},'*');worker.terminate();};
 worker.onerror=()=>{parent.postMessage({token,error:'Worker failed'},'*');worker.terminate();};
 worker.postMessage(code);
});
parent.postMessage({type:'artifact-ready'},'*');
