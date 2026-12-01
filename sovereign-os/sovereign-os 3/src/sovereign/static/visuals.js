"use strict";
// Declarative render-only runtime. No eval, HTML injection, URL sinks, tool calls or persistence.
(() => {
 const V="sovereign.ui.v1",NS="http://www.w3.org/2000/svg",OPS={add:(a,b)=>a+b,sub:(a,b)=>a-b,mul:(a,b)=>a*b,div:(a,b)=>a/b,pow:Math.pow,sin:Math.sin,cos:Math.cos,exp:Math.exp,log:Math.log,sqrt:Math.sqrt,abs:Math.abs};
 const n=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!==undefined)e.textContent=text;return e};
 const svg=(tag,attrs={})=>{const e=document.createElementNS(NS,tag);for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));return e};
 const finite=x=>typeof x==="number"&&Number.isFinite(x)&&Math.abs(x)<=1e12;
 const str=x=>typeof x==="string"&&x.length<=12000;
 const obj=x=>x&&typeof x==="object"&&!Array.isArray(x)&&Object.getPrototypeOf(x)===Object.prototype;
 function keys(x,allowed){if(!obj(x)||Object.keys(x).some(k=>!allowed.includes(k)))throw Error("Unknown or invalid visual property");}
 function assert(ok,msg="Invalid visual data"){if(!ok)throw Error(msg)}
 function expression(x,vars,depth=0){assert(depth<=12,"Expression nesting limit");if(finite(x))return;if(!Array.isArray(x))throw Error("Invalid expression");if(x[0]==="var"){assert(x.length===2&&vars.has(x[1]),"Unknown variable");return;}assert(Object.hasOwn(OPS,x[0])&&x.length===(['add','sub','mul','div','pow'].includes(x[0])?3:2));x.slice(1).forEach(v=>expression(v,vars,depth+1));}
 function val(x,vars){if(typeof x==="string")assert(str(x));else expression(x,vars)}
 function validate(spec){
  assert(JSON.stringify(spec).length<=128000,"Visual exceeds size limit");keys(spec,["version","title","controls","blocks"]);assert(spec.version===V,"Unsupported visual version");if(spec.title!==undefined)assert(str(spec.title));
  const controls=spec.controls||[];assert(Array.isArray(controls)&&controls.length<=12);const vars=new Set();
  for(const c of controls){keys(c,["id","label","min","max","step","value","options"]);assert(/^[a-zA-Z][a-zA-Z0-9_]{0,30}$/.test(c.id)&&c.id!=="x"&&!vars.has(c.id)&&str(c.label));vars.add(c.id);assert(finite(c.value));if(c.options){assert(Array.isArray(c.options)&&c.options.length>0&&c.options.length<=20&&c.options.every(finite)&&c.options.includes(c.value));}else assert(finite(c.min)&&finite(c.max)&&c.max>c.min&&finite(c.step)&&c.step>0&&c.value>=c.min&&c.value<=c.max);}
  let count=0;
  function block(b,depth=0){assert(++count<=40&&depth<=4,"Component nesting/count limit");assert(obj(b));const type=b.type;
   const fields={markdown:["text"],metric:["label","value","prefix","suffix","detail"],chart:["title","kind","series","xLabel","yLabel"],function:["title","expression","xMin","xMax"],table:["title","columns","rows"],diagram:["title","nodes","edges"],group:["title","columns","children"],regression:["title","points"]};
   assert(Object.hasOwn(fields,type),"Unknown component");keys(b,["type",...fields[type]]);for(const k of ['title','label','prefix','suffix','detail','xLabel','yLabel'])if(b[k]!==undefined)assert(str(b[k]));
   const points=p=>{assert(Array.isArray(p)&&p.length>0&&p.length<=500);for(const pair of p){assert(Array.isArray(pair)&&pair.length===2&&finite(pair[0]));expression(pair[1],vars);}};
   if(type==="markdown")assert(str(b.text));
   if(type==="metric"){assert(str(b.label));val(b.value,vars);}
   if(type==="chart"){assert(['line','bar','scatter','distribution'].includes(b.kind));assert(Array.isArray(b.series)&&b.series.length>0&&b.series.length<=6);for(const s of b.series){keys(s,['name','points']);assert(str(s.name));points(s.points);}}
   if(type==="function"){assert(finite(b.xMin)&&finite(b.xMax)&&b.xMax>b.xMin);expression(b.expression,new Set([...vars,'x']));}
   if(type==="table"){assert(Array.isArray(b.columns)&&b.columns.length>0&&b.columns.length<=12&&b.columns.every(str)&&Array.isArray(b.rows)&&b.rows.length<=100);for(const row of b.rows){assert(Array.isArray(row)&&row.length===b.columns.length);row.forEach(x=>val(x,vars));}}
   if(type==="diagram"){assert(Array.isArray(b.nodes)&&b.nodes.length>0&&b.nodes.length<=12&&Array.isArray(b.edges)&&b.edges.length<=24);const ids=new Set();for(const node of b.nodes){keys(node,['id','label']);assert(str(node.id)&&str(node.label)&&!ids.has(node.id));ids.add(node.id);}for(const edge of b.edges)assert(Array.isArray(edge)&&edge.length===2&&edge.every(id=>ids.has(id)));}
   if(type==="group"){assert([1,2,3].includes(b.columns)&&Array.isArray(b.children));b.children.forEach(x=>block(x,depth+1));}
   if(type==="regression")points(b.points);
  }
  assert(Array.isArray(spec.blocks));spec.blocks.forEach(b=>block(b));return spec;
 }
 function evaluate(x,state){if(typeof x==="number"||typeof x==="string")return x;let result=x[0]==="var"?state[x[1]]:OPS[x[0]](...x.slice(1).map(y=>evaluate(y,state)));return Number.isFinite(result)&&Math.abs(result)<=1e15?result:NaN;}
 const fmt=(v,d=2)=>typeof v==="string"?v:Number.isFinite(v)?new Intl.NumberFormat('en-US',{maximumFractionDigits:d}).format(v):"Undefined";
 function regression(points){const count=points.length,mx=points.reduce((s,p)=>s+p[0],0)/count,my=points.reduce((s,p)=>s+p[1],0)/count;let xx=0,xy=0,yy=0;for(const [x,y]of points){xx+=(x-mx)**2;xy+=(x-mx)*(y-my);yy+=(y-my)**2;}const slope=xy/xx,intercept=my-slope*mx,res=points.map(([x,y])=>y-intercept-slope*x),sse=res.reduce((s,v)=>s+v*v,0);return {slope,intercept,r2:yy?1-sse/yy:NaN,se:count>2?Math.sqrt(sse/(count-2)/xx):NaN,res};}
 function chart(block,state){
  let series=block.series.map(s=>({...s,points:s.points.map(([x,y])=>[x,evaluate(y,state)])}));
  if(block.kind==="distribution")series=series.map(s=>{const values=s.points.map(p=>p[1]).filter(Number.isFinite);if(!values.length)return {...s,points:[]};const lo=Math.min(...values),hi=Math.max(...values),step=(hi-lo||1)/12,bins=Array(12).fill(0);values.forEach(v=>bins[Math.min(11,Math.floor((v-lo)/step))]++);return {...s,points:bins.map((v,i)=>[lo+(i+.5)*step,v])};});
  const wrap=n('div','v-chart'),plot=svg('svg',{viewBox:'0 0 720 300',role:'img','aria-label':block.title||'Interactive chart'});wrap.append(plot);
  const all=series.flatMap(s=>s.points).filter(p=>p.every(Number.isFinite));if(!all.length){wrap.append(n('p','','No finite values in this range.'));return wrap;}
  let xmin=Math.min(...all.map(p=>p[0])),xmax=Math.max(...all.map(p=>p[0])),ymin=Math.min(...all.map(p=>p[1])),ymax=Math.max(...all.map(p=>p[1]));
  if(['bar','distribution'].includes(block.kind))ymin=Math.min(0,ymin),ymax=Math.max(0,ymax);
  if(xmax===xmin)xmax=xmin+1;if(ymax===ymin)ymax=ymin+1;const pad=(ymax-ymin)*.08;ymin-=pad;ymax+=pad;
  const X=x=>62+(x-xmin)/(xmax-xmin)*630,Y=y=>258-(y-ymin)/(ymax-ymin)*234;
  for(let i=0;i<=4;i++){const y=ymin+(ymax-ymin)*i/4;plot.append(svg('line',{x1:62,x2:692,y1:Y(y),y2:Y(y),class:'v-gridline'}));const label=svg('text',{x:52,y:Y(y)+4,'text-anchor':'end',class:'v-axis'});label.textContent=fmt(y,1);plot.append(label);const x=xmin+(xmax-xmin)*i/4,xlabel=svg('text',{x:X(x),y:282,'text-anchor':'middle',class:'v-axis'});xlabel.textContent=fmt(x,1);plot.append(xlabel);}
  const tip=n('output','v-tooltip','Hover or focus a point to inspect values');
  series.forEach((s,index)=>{const color=`var(--v-series-${index+1})`;
   if(block.kind==='line'){let d='',pen=false;for(const [x,y]of s.points){if(!Number.isFinite(y)){pen=false;continue;}d+=`${pen?'L':'M'}${X(x)},${Y(y)} `;pen=true;}plot.append(svg('path',{d,stroke:color,fill:'none','stroke-width':2.8}));}
   for(const [x,y]of s.points){if(!Number.isFinite(y))continue;const point=['bar','distribution'].includes(block.kind)?svg('rect',{x:X(x)-Math.min(18,220/s.points.length)+index*4,y:Math.min(Y(y),Y(0)),width:Math.min(30,450/s.points.length),height:Math.abs(Y(y)-Y(0)),rx:3,fill:color}):svg('circle',{cx:X(x),cy:Y(y),r:block.kind==='scatter'?4:3,fill:block.kind==='line'&&s.points.length>60?'transparent':color});point.setAttribute('tabindex',s.points.length<=60?'0':'-1');point.setAttribute('aria-label',`${s.name}: ${fmt(x)}, ${fmt(y)}`);const show=()=>{tip.textContent=`${s.name} · ${block.xLabel||'x'} ${fmt(x)} · ${block.yLabel||'y'} ${fmt(y)}`;};point.addEventListener('pointerenter',show);point.addEventListener('focus',show);plot.append(point);}
  });
  const legend=n('div','v-legend');series.forEach((s,i)=>{const item=n('span','',s.name);item.style.color=`var(--v-series-${i+1})`;legend.append(item);});wrap.append(legend,tip);return wrap;
 }
 function render(spec,local={},cite){validate(spec);
  const state={};for(const c of spec.controls||[]){const saved=local.values?.[c.id];state[c.id]=finite(saved)&&(c.options?c.options.includes(saved):saved>=c.min&&saved<=c.max)?saved:c.value;}local.values=state;
  const root=n('section','visual-surface'),header=n('header','v-heading');
  if(spec.title)header.append(n('h3','v-title',spec.title));
  const expand=n('button','v-expand');expand.type='button';
  function size(){root.classList.toggle('v-expanded',!!local.expanded);expand.textContent=local.expanded?'Collapse visual':'Expand visual';expand.setAttribute('aria-expanded',String(!!local.expanded));}
  expand.addEventListener('click',()=>{local.expanded=!local.expanded;size();});size();header.append(expand);root.append(header);
  const controls=n('div','v-controls'),body=n('div','v-body');root.append(controls,body);
  if((spec.controls||[]).length)root.append(n('p','v-state-note','Interactive values stay in this conversation tab. They are not sent to a model or saved to memory.'));

  for(const c of spec.controls||[]){const label=n('label','v-control'),header=n('span','v-control-label',c.label),out=n('output','',fmt(state[c.id]));header.append(out);label.append(header);const input=n(c.options?'select':'input');input.setAttribute('aria-label',c.label);if(c.options){c.options.forEach(v=>{const o=n('option','',String(v));o.value=v;input.append(o);});}else{input.type='range';for(const k of ['min','max','step'])input[k]=c[k];}input.value=state[c.id];input.addEventListener('input',()=>{state[c.id]=Number(input.value);out.textContent=fmt(state[c.id]);paint();});label.append(input);if(!c.options){const numeric=n('input','v-numeric');numeric.type='number';numeric.setAttribute('aria-label',c.label+' numeric value');for(const k of ['min','max','step'])numeric[k]=c[k];numeric.value=state[c.id];numeric.addEventListener('change',()=>{const value=Number(numeric.value);if(!Number.isFinite(value)||value<c.min||value>c.max){numeric.value=state[c.id];return;}input.value=value;state[c.id]=value;out.textContent=fmt(value);paint();});input.addEventListener('input',()=>numeric.value=input.value);label.append(numeric);}controls.append(label);}
  function block(b){const box=n('section','v-block v-'+b.type);if(b.title)box.append(n('h4','',b.title));
   if(b.type==='markdown')box.append(renderMarkdown(b.text,cite));
   if(b.type==='metric')box.append(n('div','v-label',b.label),n('div','v-value',(b.prefix||'')+fmt(evaluate(b.value,state))+(b.suffix||'')),n('div','v-detail',b.detail||''));
   if(b.type==='group'){box.style.setProperty('--cols',b.columns);const grid=n('div','v-layout');b.children.forEach(c=>grid.append(block(c)));box.append(grid);}
   if(b.type==='chart')box.append(chart(b,state));
   if(b.type==='function'){const points=Array.from({length:241},(_,i)=>{const x=b.xMin+(b.xMax-b.xMin)*i/240;return [x,evaluate(b.expression,{...state,x})];});box.append(chart({title:b.title,kind:'line',series:[{name:'f(x)',points}]},state));}
   if(b.type==='table'){const scroll=n('div','v-table-wrap'),table=n('table'),head=n('thead'),tr=n('tr');b.columns.forEach(c=>{const th=n('th','',c);th.scope='col';tr.append(th);});head.append(tr);table.append(head);const tbody=n('tbody');b.rows.forEach(row=>{const tr=n('tr');row.forEach(v=>tr.append(n('td','',fmt(evaluate(v,state)))));tbody.append(tr);});table.append(tbody);scroll.append(table);box.append(scroll);}
   if(b.type==='diagram'){const plot=svg('svg',{viewBox:`0 0 720 ${Math.ceil(b.nodes.length/3)*108}`,role:'img','aria-label':b.title||'System diagram'}),positions=new Map(b.nodes.map((v,i)=>[v.id,[18+(i%3)*238,12+Math.floor(i/3)*108]]));for(const [a,z]of b.edges){const [x,y]=positions.get(a),[tx,ty]=positions.get(z);plot.append(svg('path',{d:`M${x+105},${y+54} L${tx+105},${ty+27}`,class:'v-edge'}));}for(const node of b.nodes){const [x,y]=positions.get(node.id);plot.append(svg('rect',{x,y,width:210,height:60,rx:8,class:'v-node'}));const text=svg('text',{x:x+105,y:y+35,'text-anchor':'middle',class:'v-node-label'});text.textContent=node.label;plot.append(text);}box.append(plot);const list=n('p','v-detail',b.edges.map(([a,z])=>`${b.nodes.find(x=>x.id===a).label} → ${b.nodes.find(x=>x.id===z).label}`).join(' · '));box.append(list);}
   if(b.type==='regression'){const points=b.points.map(([x,y])=>[x,evaluate(y,state)]).filter(p=>p.every(Number.isFinite)),r=regression(points);box.append(chart({title:b.title,kind:'scatter',series:[{name:'Observations',points}]},state));box.append(block({type:'group',columns:3,children:[{type:'metric',label:'OLS slope',value:Number.isFinite(r.slope)?r.slope:'Undefined'},{type:'metric',label:'R²',value:Number.isFinite(r.r2)?r.r2:'Undefined'},{type:'metric',label:'Slope standard error',value:Number.isFinite(r.se)?r.se:'Undefined'}]}));box.append(n('p','v-detail',`n = ${points.length}. Intercept ${fmt(r.intercept)}. Conventional homoskedastic standard errors; association does not establish causality.`));}
   return box;
  }
  function paint(){body.replaceChildren(...spec.blocks.map(block));}paint();return root;
 }
 function mixed(text,cite,states=new Map()){
  const root=n('div','mixed-response'),re=/```sovereign-ui\s*\n([\s\S]*?)\n```/g;let cursor=0,match,index=0;const used=new Set();
  while((match=re.exec(text))){
   const prose=text.slice(cursor,match.index);if(prose.trim())root.append(renderMarkdown(prose,cite));
   try{const key=index+':'+match[1];used.add(key);const local=states.get(key)||{};root.append(render(JSON.parse(match[1]),local,cite));states.set(key,local);}
   catch(e){const error=n('details','visual-error');error.append(n('summary','','Visual could not be rendered: '+e.message),n('pre','',match[1]));root.append(error);}
   cursor=re.lastIndex;index++;
  }
  const rest=text.slice(cursor);if(rest.trim())root.append(renderMarkdown(rest,cite));
  for(const key of states.keys())if(!used.has(key))states.delete(key);
  return root;
 }

 window.SovereignUI={version:V,validate,render,mixed,evaluate,regression};
})();
