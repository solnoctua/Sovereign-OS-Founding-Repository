"use strict";
// ADR-0011. Commodity tokenization, inert DOM rendering. Never evaluate imported HTML or URLs.
const markdownParser=window.markdownit({html:false,linkify:false,typographer:false,maxNesting:20})
  .use(texmath,{engine:window.katex,delimiters:["dollars","brackets"]});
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
function appendTokens(root,tokens,cite){
  const stack=[root];let count=0;
  for(const t of tokens){
    const parent=stack[stack.length-1];
    if(++count>20000){parent.append(document.createTextNode("[Rendering limit]"));break}
    if(t.type.startsWith("math_")){parent.append(mathNode(t.content,t.type!=="math_inline"));continue}
    if(t.type==="inline"){appendTokens(parent,t.children||[],cite);continue}
    if(t.type==="text"){citeText(parent,t.content,cite);continue}
    if(t.type==="code_inline"){parent.append(mdNode("code","md-inline",t.content));continue}
    if(t.type==="fence"||t.type==="code_block"){
      const pre=mdNode("pre","md-code"),code=mdNode("code","",t.content);pre.append(code);parent.append(pre);
      const lang=t.info.trim().split(/\s+/)[0].toLowerCase();
      if(/^[a-z0-9+-]{1,30}$/.test(lang)&&window.hljs.getLanguage(lang)&&t.content.length<=32000){
        code.className=`language-${lang}`;try{window.hljs.highlightElement(code)}catch{code.textContent=t.content}
      }
      continue;
    }
    if(t.type==="softbreak"||t.type==="hardbreak"){parent.append(document.createElement("br"));continue}
    if(t.type==="hr"){parent.append(document.createElement("hr"));continue}
    if(t.type==="image"){parent.append(mdNode("span","inert-image",`[Image: ${t.content}]`));continue}
    // Keep the label only, never a live destination, unless the caller vouches for the address: a page the provider's
    // web search returned for this reply (ADR-0025). A link the model made up stays inert.
    if(t.type==="link_open"){const link=cite?.link?.(t.attrGet("href"));if(link)parent.append(link);stack.push(link||parent);continue}
    if(t.type==="link_close"){if(stack.length>1)stack.pop();continue}
    if(t.nesting===-1){if(stack.length>1)stack.pop();continue}
    if(t.nesting===1&&MARKDOWN_TAGS.has(t.tag)){
      const tag=/^h[1-6]$/.test(t.tag)?`h${Math.min(Number(t.tag[1])+2,6)}`:t.tag;
      const node=mdNode(tag,t.tag==="table"?"md-table":t.tag==="blockquote"?"md-quote":"");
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
