"use strict";
// ADR-0011. Commodity tokenization, inert DOM rendering. Never evaluate imported HTML or URLs.
const markdownParser=window.markdownit({html:false,linkify:false,typographer:false,maxNesting:20})
  .use(texmath,{engine:window.katex,delimiters:["dollars","brackets"]});
// "$35 or $129, and $\\sigma^2$": the math plugin would read one formula from the first price to the last dollar sign. A
// dollar sign before a digit opens a formula only if the next one can close it ($0.06$, $2x$); otherwise it is money.
function isMoney(text,at){
  if(text[at]!=="$"||!/\d/.test(text[at+1]||""))return false;
  let end=at+1;while(end<text.length&&text[end]!=="$")end+=text[end]==="\\"?2:1;
  return end>=text.length||/\s/.test(text[end-1])||/[\w\\$]/.test(text[end+1]||"");
}
markdownParser.inline.ruler.before("math_inline_double","money",(state,silent)=>{
  if(!isMoney(state.src,state.pos))return false;
  if(!silent)state.pending+="$";state.pos++;return true;
});
const MARKDOWN_TAGS=new Set(["p","blockquote","ul","ol","li","strong","em","s","h1","h2","h3","h4","h5","h6","table","thead","tbody","tr","th","td"]);
const mdNode=(tag,cls,text)=>{const n=document.createElement(tag);if(cls)n.className=cls;if(text!==undefined)n.textContent=text;return n};
function mathNode(text,display){
  const n=mdNode(display?"div":"span",display?"math-block":"math-inline");
  if(text.length>4000){n.textContent="[Formula exceeds rendering limit]";return n}
  try{window.katex.render(text,n,{displayMode:display,trust:false,strict:"ignore",throwOnError:true,
    maxExpand:200,maxSize:10,macros:{},output:"htmlAndMathml"})}
  catch{n.textContent=text;n.classList.add("math-fallback")}
  return n;
}
function citeText(parent,text,cite){
  const re=/\[[MECF]\d{1,3}(?:\s*[,;]\s*[MECF]\d{1,3})*\]/g;let end=0;
  for(const m of text.matchAll(re)){parent.append(document.createTextNode(text.slice(end,m.index)));
    for(const label of m[0].slice(1,-1).split(/[,;]/))parent.append(cite?cite(label.trim()):document.createTextNode(`[${label.trim()}]`));end=m.index+m[0].length}
  parent.append(document.createTextNode(text.slice(end)));
}
// Copies on click only. The label says what happened, so a refused clipboard is never mistaken for a copy.
function copyControl(text,what){
  const b=mdNode("button","md-copy","Copy");b.type="button";b.setAttribute("aria-label",`Copy ${what}`);
  b.addEventListener("click",async()=>{try{await navigator.clipboard.writeText(text);b.textContent="Copied"}catch{b.textContent="Copy failed"}setTimeout(()=>{b.textContent="Copy"},1500)});
  return b;
}
function codeBlock(t){
  const box=mdNode("div","md-codeblock"),head=mdNode("div","md-codehead"),pre=mdNode("pre","md-code"),code=mdNode("code","",t.content);
  const lang=t.info.trim().split(/\s+/)[0].toLowerCase(),named=/^[a-z0-9+#.-]{1,30}$/.test(lang);
  if(/^[a-z0-9+-]{1,30}$/.test(lang)&&window.hljs.getLanguage(lang)&&t.content.length<=32000){
    code.className=`language-${lang}`;try{window.hljs.highlightElement(code)}catch{code.textContent=t.content}
  }
  head.append(mdNode("span","md-lang",named?lang:"text"),copyControl(t.content,"code"));
  pre.append(code);box.append(head,pre);return box;
}
// Figures line up on the right even when the model did not ask for it; a column it did align is left as written.
const FIGURE=/^[~≈<>≤≥(]*[+\-−–]?\s?[$€£¥]?\s?[+\-−–]?\d[\d,.\s]*(?:%|[a-zA-Z×°]{1,3})?\)?$/,NO_FIGURE=/^(?:|[-–—]|n\/?a)$/i;
function finishTable(table){
  const heads=[...table.querySelectorAll("thead th")],rows=[...table.querySelectorAll("tbody tr")].map(r=>[...r.children]);
  heads.forEach((th,i)=>{
    const cells=rows.map(r=>r[i]).filter(Boolean),texts=cells.map(c=>c.textContent.trim());
    if(/^al-/.test(th.className)||!texts.some(x=>FIGURE.test(x))||!texts.every(x=>FIGURE.test(x)||NO_FIGURE.test(x)))return;
    for(const c of [th,...cells])c.classList.add("al-right");
  });
  if(heads.length>1&&!heads[0].textContent.trim())table.classList.add("row-heads");   // a comparison: its first column names the rows
}
// "- [x] done" items. The box is a drawing with a text equivalent, never a control: it changes nothing.
function taskBox(li,t){
  const first=t.children?.[0],m=first?.type==="text"&&/^\[([ xX])\]\s+/.exec(first.content);if(!m)return;
  first.content=first.content.slice(m[0].length);const done=m[1]!==" ";
  const box=mdNode("span","task-box"+(done?" done":""));box.setAttribute("role","img");box.setAttribute("aria-label",done?"Done:":"Not done:");
  li.classList.add("task");li.append(box);
}
function appendTokens(root,tokens,cite){
  const stack=[root];let count=0;
  for(const t of tokens){
    const parent=stack[stack.length-1];
    if(++count>20000){parent.append(document.createTextNode("[Rendering limit]"));break}
    if(t.type.startsWith("math_")){parent.append(mathNode(t.content,t.type!=="math_inline"));continue}
    if(t.type==="inline"){const li=parent.tagName==="P"?parent.parentElement:parent;if(li?.tagName==="LI"&&!li.textContent)taskBox(parent===li?li:parent,t);appendTokens(parent,t.children||[],cite);continue}
    if(t.type==="text"){citeText(parent,t.content,cite);continue}
    if(t.type==="code_inline"){parent.append(mdNode("code","md-inline",t.content));continue}
    if(t.type==="fence"||t.type==="code_block"){
      parent.append(codeBlock(t));
      continue;
    }
    if(t.type==="softbreak"||t.type==="hardbreak"){parent.append(document.createElement("br"));continue}
    if(t.type==="hr"){parent.append(document.createElement("hr"));continue}
    if(t.type==="image"){parent.append(mdNode("span","inert-image",`[Image: ${t.content}]`));continue}
    // Keep the label only, never a live destination, unless the caller vouches for the address: a page the provider's
    // web search returned for this reply (ADR-0025). A link the model made up stays inert.
    if(t.type==="link_open"){const link=cite?.link?.(t.attrGet("href"));if(link)parent.append(link);stack.push(link||parent);continue}
    if(t.type==="link_close"){if(stack.length>1)stack.pop();continue}
    if(t.nesting===-1){const done=stack.length>1?stack.pop():null;if(t.type==="table_close"&&done)finishTable(done);continue}
    if(t.hidden){stack.push(parent);continue}   // the paragraph of a tight list item: its text belongs to the item itself
    if(t.nesting===1&&MARKDOWN_TAGS.has(t.tag)){
      const tag=/^h[1-6]$/.test(t.tag)?`h${Math.min(Number(t.tag[1])+2,6)}`:t.tag;
      const node=mdNode(tag,t.tag==="table"?"md-table":t.tag==="blockquote"?"md-quote":"");
      const align=/^text-align:(left|right|center)$/.exec(t.attrGet("style")||"");if(align)node.classList.add("al-"+align[1]);
      if(t.tag==="ol"){const start=Number(t.attrGet("start"));if(Number.isSafeInteger(start)&&start>0&&start<1000000)node.start=start}
      if(t.tag==="table"){const scroll=mdNode("div","md-table-wrap");scroll.append(node);parent.append(scroll)}else parent.append(node);
      stack.push(node);continue;
    }
    if(t.content)parent.append(document.createTextNode(t.content));
  }
}
function renderMarkdown(text,cite){
  const root=mdNode("div","md"),value=String(text);
  if(value.length>128000){root.textContent=value.slice(0,128000)+"\n[Rendering limit]";return root}
  try{appendTokens(root,markdownParser.parse(value,{}),cite)}catch{root.textContent=value}
  return root;
}
// One line of Markdown inside a table cell or caption of a native visual: emphasis, formulas and citations, no blocks.
function renderInline(text,cite){
  const root=mdNode("span","md-line"),value=String(text);
  try{appendTokens(root,markdownParser.parseInline(value,{}),cite)}catch{root.textContent=value}
  return root;
}
// What an arriving reply may show now. Markup whose end has not arrived would flash as raw symbols and then jump into
// place, so it is held back (a formula, a link, the first lines of a table) or closed early (bold, inline code).
// Display only: the turn keeps every character, and a finished reply never passes through here.
function settleMarkdown(text){
  const start=text.lastIndexOf("\n")+1,last=text.slice(start);let fence=null,after=0,at=0;
  for(const line of text.slice(0,start).split("\n")){
    const m=/^\s*(?:[-*+>]\s+|\d+[.)]\s+)?(`{3,}|~{3,})(.*)$/.exec(line);at+=line.length+1;
    if(!m)continue;
    if(!fence)fence=m[1];else if(m[1][0]===fence[0]&&m[1].length>=fence.length&&!m[2].trim()){fence=null;after=Math.min(at,text.length)}
  }
  if(fence)return /^\s*(?:`+|~+)$/.test(last)?text.slice(0,start):text;
  if(/^\s*(?:`{2,}|~{2,})[^`\n]*$/.test(last)||/^\s*(?:[-*+>]|#{1,6}|\d{1,3}[.)]?|[-=]+|\|)\s*$/.test(last))text=text.slice(0,start);
  let head=text.slice(0,after),tail=text.slice(after);
  if((tail.match(/\$\$/g)||[]).length%2)tail=tail.slice(0,tail.lastIndexOf("$$"));
  if(tail.lastIndexOf("\\[")>tail.lastIndexOf("\\]"))tail=tail.slice(0,tail.lastIndexOf("\\["));
  const cut=tail.lastIndexOf("\n\n")+1;head+=tail.slice(0,cut);let part=tail.slice(cut);
  const rows=part.trim().split("\n");
  if(rows[0].startsWith("|")&&(rows.length<2||rows.length===2&&!part.endsWith("\n")||!/^[|\s:-]+$/.test(rows[1])))return head;
  if((part.match(/`/g)||[]).length%2)return head+(part.endsWith("`")?part.slice(0,-1):part+"`");
  part=part.replace(/!?\[[^\]\n]{0,60}$|!?\[[^\]\n]*\]\([^)\s]*$/,"");
  if(part.lastIndexOf("\\(")>part.lastIndexOf("\\)"))part=part.slice(0,part.lastIndexOf("\\("));
  let math=-1;for(const m of part.matchAll(/(?<![\\$])\$(?!\$)/g))math=math>=0?-1:isMoney(part,m.index)?-1:m.index;
  if(math>=0&&!/\s/.test(part[math+1]||"")&&part.length-math<400)part=part.slice(0,math);
  if((part.match(/\*\*/g)||[]).length%2){const open=part.trimEnd();part=open.endsWith("**")?open.slice(0,-2):open.replace(/\*$/,"")+"**"}
  return head+part;
}
