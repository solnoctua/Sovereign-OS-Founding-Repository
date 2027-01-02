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
   const fields={markdown:["text"],metric:["label","value","prefix","suffix","detail"],chart:["title","kind","series","categories","xLabel","yLabel"],function:["title","expression","xMin","xMax"],table:["title","columns","rows"],diagram:["title","nodes","edges"],group:["title","columns","children"],regression:["title","points"]};
   assert(Object.hasOwn(fields,type),"Unknown component");keys(b,["type",...fields[type]]);for(const k of ['title','label','prefix','suffix','detail','xLabel','yLabel'])if(b[k]!==undefined)assert(str(b[k]));
   const points=p=>{assert(Array.isArray(p)&&p.length>0&&p.length<=500);for(const pair of p){assert(Array.isArray(pair)&&pair.length===2&&finite(pair[0]));expression(pair[1],vars);}};
   if(type==="markdown")assert(str(b.text));
   if(type==="metric"){assert(str(b.label));val(b.value,vars);}
   if(type==="chart"){assert(['line','bar','scatter','distribution'].includes(b.kind));assert(Array.isArray(b.series)&&b.series.length>0&&b.series.length<=6);for(const s of b.series){keys(s,['name','points']);assert(str(s.name));points(s.points);}if(b.categories!==undefined){assert(['bar','line'].includes(b.kind)&&Array.isArray(b.categories)&&b.categories.length>0&&b.categories.length<=60&&b.categories.every(str));assert(new Set(b.series.flatMap(s=>s.points.map(p=>p[0]))).size===b.categories.length,'Each category needs its own x position');assert(b.series.every(s=>new Set(s.points.map(p=>p[0])).size===s.points.length),'A series has two values for one category');}}
   if(type==="function"){assert(finite(b.xMin)&&finite(b.xMax)&&b.xMax>b.xMin);expression(b.expression,new Set([...vars,'x']));}
   if(type==="table"){assert(Array.isArray(b.columns)&&b.columns.length>0&&b.columns.length<=12&&b.columns.every(str)&&Array.isArray(b.rows)&&b.rows.length<=100);for(const row of b.rows){assert(Array.isArray(row)&&row.length===b.columns.length);row.forEach(x=>val(x,vars));}}
   if(type==="diagram"){assert(Array.isArray(b.nodes)&&b.nodes.length>0&&b.nodes.length<=12&&Array.isArray(b.edges)&&b.edges.length<=24);const ids=new Set();for(const node of b.nodes){keys(node,['id','label']);assert(str(node.id)&&str(node.label)&&!ids.has(node.id));ids.add(node.id);}for(const edge of b.edges)assert(Array.isArray(edge)&&edge.length===2&&edge.every(id=>ids.has(id)));}
   if(type==="group"){assert([1,2,3].includes(b.columns)&&Array.isArray(b.children));b.children.forEach(x=>block(x,depth+1));}
   if(type==="regression")points(b.points);
  }
  assert(Array.isArray(spec.blocks));spec.blocks.forEach(b=>block(b));return spec;
 }
 function evaluate(x,state){if(typeof x==="number"||typeof x==="string")return x;let result=x[0]==="var"?state[x[1]]:OPS[x[0]](...x.slice(1).map(y=>evaluate(y,state)));return Number.isFinite(result)&&Math.abs(result)<=1e15?result:NaN;}
 const fmt=(v,d=2)=>typeof v==="string"?v:Number.isFinite(v)?new Intl.NumberFormat('en-US',v&&Math.abs(v)<1?{maximumSignificantDigits:d+1}:{maximumFractionDigits:d}).format(v):"Undefined";
 function regression(points){const count=points.length,mx=points.reduce((s,p)=>s+p[0],0)/count,my=points.reduce((s,p)=>s+p[1],0)/count;let xx=0,xy=0,yy=0;for(const [x,y]of points){xx+=(x-mx)**2;xy+=(x-mx)*(y-my);yy+=(y-my)**2;}const slope=xy/xx,intercept=my-slope*mx,res=points.map(([x,y])=>y-intercept-slope*x),sse=res.reduce((s,v)=>s+v*v,0);return {slope,intercept,r2:yy?1-sse/yy:NaN,se:count>2?Math.sqrt(sse/(count-2)/xx):NaN,res};}
 // Axis steps of 1, 2 or 5 times a power of ten, so a reader never has to decode 13.9 or 51.4.
 function ticks(lo,hi,count,whole){const raw=(hi-lo)/count,unit=10**Math.floor(Math.log10(raw)),step=Math.max(whole?1:0,[1,2,5,10].find(m=>m*unit>=raw*.999)*unit),first=Math.ceil(lo/step-1e-9),out=[];for(let i=first;i*step<=hi+step*1e-9&&out.length<20;i++)out.push(i*step);return {step,list:out};}
 // `top` is the largest magnitude on the axis: from 10,000 up it is written 20K or 1.5M, unless neighbouring steps would then read the same.
 function axisText(v,step,top){if(Math.abs(v)<step*1e-9)v=0;const places=u=>Math.max(0,Math.min(8,-Math.floor(Math.log10(step/u)+1e-9))),unit=top<1e4?1:10**(3*Math.min(4,Math.floor(Math.log10(top)/3)));if(unit>1&&places(unit)<=2)return new Intl.NumberFormat('en-US',{maximumFractionDigits:places(unit)}).format(v/unit)+(v?['','K','M','B','T'][Math.round(Math.log10(unit)/3)]:'');if(v&&step<1e-6)return v.toExponential(1);return new Intl.NumberFormat('en-US',{maximumFractionDigits:places(1)}).format(v);}
 const shortValue=v=>Math.abs(v)<1e4?fmt(v):new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:2}).format(v);
 const clipText=(s,room,size=6.6)=>s.length*size>room?s.slice(0,Math.max(1,Math.floor(room/size)-1)).trimEnd()+'…':s;
 const label=(text,attrs,cls='v-axis')=>{const t=svg('text',{class:cls,...attrs});t.textContent=text;return t;};
 // A bar is square where it stands on the baseline and rounded where the value ends.
 function bar(x,y,w,h,end,color){const r=Math.min(4,w/2,h/2),d={up:`M${x},${y+h}V${y+r}Q${x},${y} ${x+r},${y}H${x+w-r}Q${x+w},${y} ${x+w},${y+r}V${y+h}Z`,down:`M${x},${y}V${y+h-r}Q${x},${y+h} ${x+r},${y+h}H${x+w-r}Q${x+w},${y+h} ${x+w},${y+h-r}V${y}Z`,right:`M${x},${y}H${x+w-r}Q${x+w},${y} ${x+w},${y+r}V${y+h-r}Q${x+w},${y+h} ${x+w-r},${y+h}H${x}Z`,left:`M${x+w},${y}H${x+r}Q${x},${y} ${x},${y+r}V${y+h-r}Q${x},${y+h} ${x+r},${y+h}H${x+w}Z`}[end];return svg('path',{d,fill:color,class:'v-bar'});}
 function chart(block,state){
  const wrap=n('div','v-chart'),W=globalThis.innerWidth<700?380:720,color=i=>`var(--v-series-${i+1})`,hist=block.kind==='distribution',bars=block.kind==='bar',dots=block.kind==='scatter';
  let series=block.series.map(s=>({...s,points:s.points.map(([x,y])=>[x,evaluate(y,state)]).filter(p=>hist?Number.isFinite(p[1]):true)})),binWidth=0;
  if(!series.some(s=>s.points.some(p=>Number.isFinite(p[1])))){wrap.append(n('p','','No finite values in this range.'));return wrap;}
  if(hist){const values=series.flatMap(s=>s.points.map(p=>p[1])),lo=Math.min(...values),hi=Math.max(...values);binWidth=(hi-lo||1)/12;series=series.map(s=>{const bins=Array(12).fill(0);s.points.forEach(p=>bins[Math.min(11,Math.floor((p[1]-lo)/binWidth))]++);return {...s,points:bins.map((v,i)=>[lo+(i+.5)*binWidth,v])};});}
  const xs=[...new Set(series.flatMap(s=>s.points.map(p=>p[0])))].sort((a,b)=>a-b),finiteYs=series.flatMap(s=>s.points.map(p=>p[1])).filter(Number.isFinite),lookup=series.map(s=>{const m=new Map();for(const [x,y]of s.points)m.set(x,[...(m.get(x)||[]),y]);return m;}),read=(k,x)=>lookup[k].get(x).map(v=>fmt(v)).join(', ');
  const wholeX=xs.every(Number.isInteger),years=wholeX&&xs.every(x=>x>=1000&&x<3000),xText=x=>years?String(x):fmt(x),banded=bars||!!block.categories,name=i=>block.categories?block.categories[i]:xText(xs[i]);
  if(block.fit)finiteYs.push(...[xs[0],xs.at(-1)].map(x=>block.fit.intercept+block.fit.slope*x));let ymin=Math.min(...finiteYs),ymax=Math.max(...finiteYs);if(bars||hist){ymin=Math.min(0,ymin);ymax=Math.max(0,ymax);}if(ymin===ymax){ymin-=ymin?Math.abs(ymin)*.1:0;ymax+=ymax?Math.abs(ymax)*.1:1;}
  const longest=Math.max(...xs.map((_,i)=>name(i).length)),sideways=bars&&xs.length<=24&&longest*6.8>(W-70)/xs.length-8;
  const group=bars?series.length:1,yt=ticks(ymin,ymax,sideways?5:4,hist),peak=Math.max(Math.abs(ymin),Math.abs(ymax));
  ymin=Math.floor(ymin/yt.step+1e-9)*yt.step;ymax=Math.ceil(ymax/yt.step-1e-9)*yt.step;
  const values=ticks(ymin,ymax,(ymax-ymin)/yt.step,hist).list,vText=v=>axisText(v,yt.step,peak),marks=[],plot=svg('svg',{'aria-hidden':'true'});
  const gutter=sideways?Math.min(W*.38,longest*6.8+14):Math.max(...values.map(v=>vText(v).length))*7+14,thick=sideways?Math.min(20,Math.max(8,44/group)):0,row=thick*group+2*(group-1)+16;
  const top=block.yLabel&&!sideways?26:12,H=sideways?row*xs.length+top+(block.yLabel?44:28):W<500?250:300,bottom=H-(sideways?(block.yLabel?44:28):block.xLabel?46:28),right=W-(sideways?46:14);
  plot.setAttribute('viewBox',`0 0 ${W} ${H}`);
  const V=sideways?v=>gutter+(v-ymin)/(ymax-ymin)*(right-gutter):v=>bottom-(v-ymin)/(ymax-ymin)*(bottom-top);
  let xlo=xs[0],xhi=xs.at(-1);if(hist){xlo-=binWidth/2;xhi+=binWidth/2;}else if(xlo===xhi){xlo-=1;xhi+=1;}else if(dots){const pad=(xhi-xlo)*.03;xlo-=pad;xhi+=pad;}
  const band=(sideways?bottom-top:right-gutter)/xs.length,X=banded?x=>(sideways?top:gutter)+(xs.indexOf(x)+.5)*band:x=>gutter+(x-xlo)/(xhi-xlo)*(right-gutter);
  for(const v of values){const at=V(v),cls=v===0&&(bars||hist)?'v-baseline':'v-gridline';plot.append(sideways?svg('line',{x1:at,x2:at,y1:top,y2:bottom,class:cls}):svg('line',{x1:gutter,x2:right,y1:at,y2:at,class:cls}),sideways?label(vText(v),{x:at,y:bottom+18,'text-anchor':'middle'}):label(vText(v),{x:gutter-8,y:at+4,'text-anchor':'end'}));}
  if(banded){const every=sideways?1:Math.ceil((Math.min(longest,16)*6.8+10)/band);xs.forEach((x,i)=>{if(i%every)return;const text=clipText(name(i),sideways?gutter-14:Math.max(band*every-6,16)),node=sideways?label(text,{x:gutter-10,y:X(x)+4,'text-anchor':'end'}):label(text,{x:X(x),y:bottom+18,'text-anchor':'middle'});plot.append(node);});}
  else{const xt=ticks(xlo,xhi,W<500?4:6,wholeX&&!hist),peakX=Math.max(Math.abs(xlo),Math.abs(xhi));for(const v of xt.list)plot.append(label(years?String(v):axisText(v,xt.step,peakX<1e6?0:peakX),{x:X(v),y:bottom+18,'text-anchor':'middle'}));}
  const axisName=(text,attrs)=>{const t=label(clipText(text,W-20),attrs,'v-axis v-axis-name'),full=svg('title');full.textContent=text;t.append(full);return t;};
  if(block.yLabel)plot.append(sideways?axisName(block.yLabel,{x:right,y:H-6,'text-anchor':'end'}):axisName(block.yLabel,{x:0,y:12}));
  if(block.xLabel&&!sideways)plot.append(axisName(block.xLabel,{x:right,y:H-6,'text-anchor':'end'}));
  const cross=svg('line',{class:'v-cross',visibility:'hidden'});plot.append(cross);
  if(block.fit){const y=x=>block.fit.intercept+block.fit.slope*x,a=xs[0],b=xs.at(-1);plot.append(svg('line',{x1:X(a),y1:V(y(a)),x2:X(b),y2:V(y(b)),class:'v-line',stroke:color(1)}));}
  const barCount=xs.length*series.length,width=Math.min(24,(band*.72-2*(group-1))/group);
  series.forEach((s,i)=>{
   const pts=[...s.points].sort((a,b)=>block.kind==='line'?a[0]-b[0]:0);
   if(block.kind==='line'){let d='',pen=false;for(const [x,y]of pts){if(!Number.isFinite(y)){pen=false;continue;}d+=`${pen?'L':'M'}${X(x).toFixed(2)},${V(y).toFixed(2)} `;pen=true;}plot.append(svg('path',{d,stroke:color(i),class:'v-line'}));}
   const lastPoint=pts.filter(p=>Number.isFinite(p[1])).at(-1);
   for(const p of pts){const [x,y]=p;if(!Number.isFinite(y))continue;
    if(bars){
     const zero=V(0),end=V(y),t=sideways?thick:Math.max(1,width),from=X(x)-(t*group+2*(group-1))/2+i*(t+2),size=Math.abs(end-zero);
     if(size>.2)plot.append(sideways?bar(Math.min(zero,end),from,size,t,y<0?'left':'right',color(i)):bar(from,Math.min(zero,end),t,size,y<0?'down':'up',color(i)));
     const text=shortValue(y);
     if(sideways?barCount<=24&&y>=0:barCount<=12&&text.length*6.6<=(group>1?t+2:band))plot.append(sideways?label(text,{x:end+6,y:from+t/2+4},'v-axis v-value-label'):label(text,{x:from+t/2,y:y<0?end+14:end-6,'text-anchor':'middle'},'v-axis v-value-label'));
    }else if(hist){if(y){const a=X(x-binWidth/2),b=X(x+binWidth/2),node=bar(a+1,V(y),Math.max(1,b-a-2),V(0)-V(y),'up',color(i));if(series.length>1)node.setAttribute('opacity','.6');plot.append(node);}}
    else if(dots||pts.length<=12||p===lastPoint&&pts.length<=60)plot.append(svg('circle',{cx:X(x),cy:V(y),r:dots?4:4.5,fill:color(i),class:'v-dot'}));
    if(dots)marks.push({x:X(x),y:V(y),head:s.name,rows:[[i,block.xLabel||'x',xText(x)],[i,block.yLabel||'y',fmt(y)]]});
   }
  });
  if(!dots)for(const [i,x]of xs.entries()){const rows=series.map((s,k)=>[k,s.name]).filter(([k])=>lookup[k].has(x)).map(([k,name])=>[k,name,read(k,x)]);const at=X(x);marks.push({x:sideways?null:at,y:sideways?at:null,head:hist?`${fmt(x-binWidth/2)} to ${fmt(x+binWidth/2)}`:block.categories?name(i):`${block.xLabel||'x'} ${xText(x)}`,rows});}
  marks.sort((a,b)=>(a.x??a.y)-(b.x??b.y));
  // One keyboard stop for the whole chart: the arrow keys walk its values, and the pointer finds the nearest one.
  const stage=n('div','v-stage'),tip=n('div','v-tip'),said=n('output','sr-only');tip.hidden=true;stage.tabIndex=0;stage.setAttribute('role','group');stage.setAttribute('aria-label',`${block.title||'Chart'}: ${series.map(s=>s.name).join(', ')}. Use the arrow keys to read values.`);let index=-1;
  function show(i,speak){index=i;const m=marks[i];tip.replaceChildren(n('strong','',m.head));for(const [k,name,value]of m.rows){const line=n('span','v-tip-row'),key=n('i');key.style.background=color(k);line.append(key,n('span','',name),n('b','',value));tip.append(line);}
   tip.hidden=false;const scale=stage.clientWidth/W,left=(m.x??(gutter+right)/2)*scale,rightSide=left>stage.clientWidth/2;tip.style.left=`${left+(rightSide?-12:12)}px`;tip.style.top=`${(m.y??top+8)*scale}px`;tip.style.transform=rightSide?'translateX(-100%)':'';
   if(m.x!==null&&!dots){for(const [k,v]of Object.entries({x1:m.x,x2:m.x,y1:top,y2:bottom,visibility:bars||hist?'hidden':'visible'}))cross.setAttribute(k,v);}
   if(speak)said.textContent=`${m.head}: ${m.rows.map(r=>`${r[1]} ${r[2]}`).join(', ')}`;}
  function hide(){tip.hidden=true;cross.setAttribute('visibility','hidden');index=-1;}
  stage.addEventListener('pointermove',e=>{const box=plot.getBoundingClientRect();if(!box.width)return;const px=(e.clientX-box.left)*W/box.width,py=(e.clientY-box.top)*W/box.width;let best=0,near=Infinity;marks.forEach((m,i)=>{const d=Math.hypot(m.x===null?0:m.x-px,m.y===null?0:m.y-py);if(d<near){near=d;best=i;}});if(dots&&near>40)hide();else if(best!==index||tip.hidden)show(best);});
  stage.addEventListener('pointerleave',hide);stage.addEventListener('blur',hide);
  stage.addEventListener('keydown',e=>{const step={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[e.key];if(!step)return;e.preventDefault();show(Math.max(0,Math.min(marks.length-1,index+step)),true);});
  stage.append(plot,tip,said);
  const names=block.fit?[...series.map(s=>s.name),'Fitted line']:series.map(s=>s.name);
  if(names.length>1){const legend=n('div','v-legend');names.forEach((text,i)=>{const item=n('span'),key=n('i',block.kind==='line'||i>=series.length?'v-key-line':'');key.style.background=color(i);item.append(key,document.createTextNode(text));legend.append(item);});wrap.append(legend);}
  wrap.append(stage);
  if(!block.sampled){const data=n('details','v-data');data.append(n('summary','','View data'));data.addEventListener('toggle',()=>{if(!data.open||data.childElementCount>1)return;const head=[hist?'Range':block.categories?'':block.xLabel||'x',...series.map(s=>s.name)],rows=dots?series.flatMap(s=>s.points.map(([x,y])=>[xText(x),...series.map(o=>o===s?fmt(y):'')])):marks.map((m,i)=>[hist?m.head:name(i),...lookup.map((l,k)=>l.has(xs[i])?read(k,xs[i]):'')]);data.append(grid(head,rows.slice(0,200),undefined,true));if(rows.length>200)data.append(n('p','v-detail',`The first 200 of ${rows.length} rows are shown.`));});wrap.append(data);}
  return wrap;
 }
 function grid(columns,rows,cite,plain){const scroll=n('div','v-table-wrap'),table=n('table'),head=n('thead'),tr=n('tr'),cell=(tag,v)=>{const c=n(tag);if(plain)c.textContent=v;else c.append(renderCell(v,cite));return c;};columns.forEach(c=>{const th=cell('th',c);th.scope='col';tr.append(th);});head.append(tr);table.append(head);const body=n('tbody');rows.forEach(row=>{const tr=n('tr');row.forEach(v=>tr.append(cell('td',v)));body.append(tr);});table.append(body);finishTable(table);scroll.append(table);return scroll;}
 // Boxes in reading order, one row per step from the start, with an arrowhead on every link. A link never passes behind a
 // box: one that skips a row runs down the left side, one that goes back up runs up the right side, both between the rows.
 function diagram(b){
  const W=globalThis.innerWidth<700?380:720,perRow=W<500?2:4,ids=b.nodes.map(v=>v.id),next=new Map(ids.map(id=>[id,[]])),rank=new Map(),visiting=new Set(),order=[];
  for(const [a,z]of b.edges)if(a!==z)next.get(a).push(z);
  const forward=new Set();function walk(id){visiting.add(id);for(const z of next.get(id)){if(visiting.has(z))continue;forward.add(id+'\u0000'+z);if(!order.includes(z))walk(z);}visiting.delete(id);order.push(id);}
  const incoming=new Set(b.edges.filter(e=>e[0]!==e[1]).map(e=>e[1]));for(const id of [...ids.filter(id=>!incoming.has(id)),...ids])if(!order.includes(id))walk(id);
  for(const id of order.reverse()){if(!rank.has(id))rank.set(id,0);for(const z of next.get(id))if(forward.has(id+'\u0000'+z))rank.set(z,Math.max(rank.get(z)??0,rank.get(id)+1));}
  const rows=[];for(let r=0;r<=Math.max(...rank.values());r++){const line=b.nodes.filter(v=>rank.get(v.id)===r);for(let i=0;i<line.length;i+=perRow)rows.push(line.slice(i,i+perRow));}
  const rowOf=new Map(rows.flatMap((line,r)=>line.map(v=>[v.id,r]))),kind=([a,z])=>{const d=rowOf.get(z)-rowOf.get(a);return d===1?'near':d>1?'skip':'back';},count=k=>b.edges.filter(e=>kind(e)===k).length;
  const side=k=>count(k)?Math.min(W*.2,16+count(k)*9):0,left=side('skip'),rightSide=side('back'),room=W-left-rightSide,gap=20,h=54,step=h+50,topRow=count('back')?34:4,at=new Map();
  rows.forEach((line,r)=>{const w=Math.min(190,(room-gap*(line.length-1))/line.length),from=left+(room-w*line.length-gap*(line.length-1))/2;line.forEach((v,i)=>at.set(v.id,{x:from+i*(w+gap),y:topRow+r*step,w}));});
  const plot=svg('svg',{viewBox:`0 0 ${W} ${topRow+rows.length*step-50+(count('back')?34:4)}`,role:'img','aria-label':b.title||'Diagram'}),arrow=(x,y)=>svg('path',{d:`M${x},${y}l-4.5,-8h9z`,class:'v-arrow'}),lanes={skip:0,back:0};
  for(const e of b.edges){const [a,z]=e,s=at.get(a),t=at.get(z),k=kind(e),y1=s.y+h,y2=t.y;
   if(k==='near'){const x1=s.x+s.w/2,x2=t.x+t.w/2,m=(y1+y2)/2;plot.append(svg('path',{d:`M${x1},${y1}C${x1},${m} ${x2},${m} ${x2},${y2-7}`,class:'v-edge'}),arrow(x2,y2));continue;}
   const n=lanes[k]++,total=count(k),dir=k==='skip'?-1:1,spread=(n+1)/(total+1),lane=k==='skip'?left-8-spread*(left-12):W-rightSide+8+spread*(rightSide-12),x1=s.x+s.w/2+dir*s.w*(.18+.2*spread),x2=t.x+t.w/2+dir*t.w*(.18+.2*spread),out=y1+8+spread*14,into=y2-12-spread*14;
   plot.append(svg('path',{d:`M${x1},${y1}V${out}H${lane}V${into}H${x2}V${y2-7}`,class:'v-edge'}),arrow(x2,y2));}
  for(const v of b.nodes){const {x,y,w}=at.get(v.id),max=Math.floor((w-16)/7),lines=[''];for(const word of v.label.split(/\s+/)){const now=lines.at(-1);if(now&&(now+' '+word).length>max)lines.push(word);else lines[lines.length-1]=now?now+' '+word:word;}
   const shown=lines.slice(0,2).map((l,i)=>clipText(i===1&&lines.length>2?l+'……':l,w-10,7)),box=svg('g'),tip=svg('title');tip.textContent=v.label;box.append(tip,svg('rect',{x,y,width:w,height:h,rx:6,class:'v-node'}));shown.forEach((l,i)=>box.append(label(l,{x:x+w/2,y:y+h/2+5+(i-(shown.length-1)/2)*17,'text-anchor':'middle'},'v-node-label')));plot.append(box);}
  return plot;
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
  const detail=text=>{const d=n('div','v-detail');d.append(renderCell(text,cite));return d;};
  function block(b){const box=n('section','v-block v-'+b.type);if(b.title)box.append(n('h4','',b.title));
   if(b.type==='markdown')box.append(renderMarkdown(b.text,cite));
   if(b.type==='metric')box.append(n('div','v-label',b.label),n('div','v-value',(b.prefix||'')+fmt(evaluate(b.value,state))+(b.suffix||'')),b.detail?detail(b.detail):'');
   if(b.type==='group'){box.style.setProperty('--cols',b.columns);const grid=n('div','v-layout');b.children.forEach(c=>grid.append(block(c)));box.append(grid);}
   if(b.type==='chart')box.append(chart(b,state));
   if(b.type==='function'){const points=Array.from({length:241},(_,i)=>{const x=b.xMin+(b.xMax-b.xMin)*i/240;return [x,evaluate(b.expression,{...state,x})];});box.append(chart({title:b.title,kind:'line',series:[{name:'f(x)',points}],xLabel:'x',sampled:true},state));}
   if(b.type==='table')box.append(grid(b.columns,b.rows.map(row=>row.map(v=>fmt(evaluate(v,state)))),cite));
   if(b.type==='diagram'){const links=n('details','v-data'),named=id=>b.nodes.find(x=>x.id===id).label;links.append(n('summary','',`View links (${b.edges.length})`));for(const [a,z]of b.edges)links.append(n('p','v-detail',`${named(a)} → ${named(z)}`));box.append(diagram(b));if(b.edges.length)box.append(links);}
   if(b.type==='regression'){const points=b.points.map(([x,y])=>[x,evaluate(y,state)]).filter(p=>p.every(Number.isFinite)),r=regression(points);box.append(chart({title:b.title,kind:'scatter',series:[{name:'Observations',points}],...(Number.isFinite(r.slope)?{fit:r}:{})},state));box.append(block({type:'group',columns:3,children:[{type:'metric',label:'OLS slope',value:Number.isFinite(r.slope)?r.slope:'Undefined'},{type:'metric',label:'R²',value:Number.isFinite(r.r2)?r.r2:'Undefined'},{type:'metric',label:'Slope standard error',value:Number.isFinite(r.se)?r.se:'Undefined'}]}));box.append(n('p','v-detail',`n = ${points.length}. Intercept ${fmt(r.intercept)}. Conventional homoskedastic standard errors; association does not establish causality.`));}
   return box;
  }
  function paint(){body.replaceChildren(...spec.blocks.map(block));}paint();return root;
 }
 function mixed(text,cite,states=new Map()){
  const root=n('div','mixed-response'),re=/```sovereign-ui[^\S\n]*\n([\s\S]*?)\n```/g;let cursor=0,match,index=0;const used=new Set();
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
