"""Versioned, provider-neutral visual request contract (render-only, no authority)."""
def object_schema(properties, required):
    return {"type":"object","properties":properties,"required":required,"additionalProperties":False}

TEXT={"type":"string","maxLength":12000}
NUMBER={"type":"number","minimum":-1e12,"maximum":1e12}
EXPR={"$ref":"#/$defs/expression"}
VALUE={"anyOf":[TEXT,EXPR]}
POINTS={"type":"array","minItems":1,"maxItems":500,"items":{"type":"array","prefixItems":[NUMBER,EXPR],"minItems":2,"maxItems":2}}
BLOCK={"$ref":"#/$defs/block"}
blocks=[]
def block(kind, fields, required):
    blocks.append(object_schema({"type":{"const":kind},**fields},["type",*required]))
block("markdown",{"text":TEXT},["text"])
block("metric",{"label":TEXT,"value":VALUE,"prefix":TEXT,"suffix":TEXT,"detail":TEXT},["label","value"])
block("chart",{"title":TEXT,"kind":{"enum":["line","bar","scatter","distribution"]},"series":{"type":"array","minItems":1,"maxItems":6,"items":object_schema({"name":TEXT,"points":POINTS},["name","points"])},"categories":{"type":"array","minItems":1,"maxItems":60,"items":TEXT},"xLabel":TEXT,"yLabel":TEXT},["kind","series"])
block("function",{"title":TEXT,"expression":EXPR,"xMin":NUMBER,"xMax":NUMBER},["expression","xMin","xMax"])
block("table",{"title":TEXT,"columns":{"type":"array","minItems":1,"maxItems":12,"items":TEXT},"rows":{"type":"array","maxItems":100,"items":{"type":"array","maxItems":12,"items":VALUE}}},["columns","rows"])
block("diagram",{"title":TEXT,"nodes":{"type":"array","minItems":1,"maxItems":12,"items":object_schema({"id":TEXT,"label":TEXT},["id","label"])},"edges":{"type":"array","maxItems":24,"items":{"type":"array","items":TEXT,"minItems":2,"maxItems":2}}},["nodes","edges"])
block("group",{"title":TEXT,"columns":{"enum":[1,2,3]},"children":{"type":"array","maxItems":40,"items":BLOCK}},["columns","children"])
block("regression",{"title":TEXT,"points":POINTS},["points"])
SCHEMA={"$schema":"https://json-schema.org/draft/2020-12/schema","$id":"urn:sovereign:ui:v1",
 **object_schema({"version":{"const":"sovereign.ui.v1"},"title":TEXT,"controls":{"type":"array","maxItems":12,"items":object_schema({"id":{"type":"string","pattern":"^[A-Za-z][A-Za-z0-9_]{0,30}$"},"label":TEXT,"value":NUMBER,"min":NUMBER,"max":NUMBER,"step":{"type":"number","exclusiveMinimum":0,"maximum":1e12},"options":{"type":"array","items":NUMBER,"minItems":1,"maxItems":20}},["id","label","value"])},"blocks":{"type":"array","items":BLOCK,"maxItems":40}},["version","blocks"]),
 "$defs":{"block":{"oneOf":blocks},"expression":{"anyOf":[NUMBER,
 {"type":"array","prefixItems":[{"const":"var"},{"type":"string","maxLength":31}],"minItems":2,"maxItems":2},
 {"type":"array","prefixItems":[{"enum":["add","sub","mul","div","pow"]},EXPR,EXPR],"minItems":3,"maxItems":3},
 {"type":"array","prefixItems":[{"enum":["sin","cos","exp","log","sqrt","abs"]},EXPR],"minItems":2,"maxItems":2}]}},
 "$comment":"Runtime additionally enforces 128000 serialized characters, expression depth 12, total block count 40/depth4, unique control/node ids, declared variables, ordered numeric ranges, control defaults in range, row widths, one category per distinct x position, no x repeated within a series that has categories (bar and line charts only) and existing edge endpoints. No URL/action/code properties permitted."}

PROMPT = """Write replies to be read, not logged. Open with the answer or the main point, then develop it. In a longer reply use short descriptive headings, lists for parallel points, a Markdown table when several things are compared on the same attributes, and bold for the few terms that carry the meaning; a short answer needs none of this. Keep paragraphs to a few sentences, table cells to a few words, and headings to a short phrase. Explain and connect: do not hand back a bare list of facts or numbers. Write every formula, symbol and equation in LaTeX, inline as $...$ and important ones on their own as $$...$$, never as plain text or in code blocks; define the symbols and show the steps that matter. When working from a document, follow its structure, restate its key definitions, results and equations exactly in LaTeX with their page, and then say what they mean.
You may interleave Markdown and LaTeX with fenced sovereign-ui JSON blocks. Each fence must contain one complete object:
{"version":"sovereign.ui.v1","title":"Title","controls":[],"blocks":[]}.
Use a visual only when it helps answer the question; ordinary prose is sufficient otherwise. Choose components yourself, without asking the user to enter a visual mode. Prefer a small, coherent visual with surrounding explanation over a dashboard of decorative metrics. Never emit executable HTML/JS. Explain uncertainty in text. Do not claim to have executed code, browsed, fetched data or measured real resources. Native expressions, function samples and OLS are computed by the browser; model-supplied data is not independently verified. Keep source citations in the surrounding prose or markdown blocks. Interactive changes stay local; never claim you can see them in a later message.
A minimal reactive function example (adapt it to the actual question):
{"version":"sovereign.ui.v1","title":"Explore a slope","controls":[{"id":"slope","label":"Slope","min":-5,"max":5,"step":0.5,"value":1}],"blocks":[{"type":"function","expression":["mul",["var","slope"],["var","x"]],"xMin":-5,"xMax":5}]}
Controls: {id,label,min,max,step,value} numeric sliders, or {id,label,options:[1,2,3],value:1} numeric selectors. At most 12.
Blocks: markdown {text}; metric {label,value,prefix?,suffix?,detail?}; chart {title,kind:"line"|"bar"|"scatter"|"distribution",series:[{name,points:[[x,y],...]}],categories?:[string],xLabel?,yLabel?}; function {title,expression,xMin,xMax}; table {title,columns:[string],rows:[[value]]}; diagram {title,nodes:[{id,label}],edges:[[from,to]]}; group {title?,columns:1|2|3,children:[blocks]}; regression {title,points:[[x,y]]}.
Each block has a type from the names above. Values and plot y coordinates can be numbers or bounded expression arrays: ["var","control_id"], ["add",a,b], ["sub",a,b], ["mul",a,b], ["div",a,b], ["pow",a,b], ["sin",x], ["cos",x], ["exp",x], ["log",x], ["sqrt",x], ["abs",x]. Function expressions additionally have variable x. No arbitrary strings as formulas. A bar or line chart over named things (companies, options, months) needs categories: one name for each distinct x, in ascending order of x, with x numbered 1,2,3. Put the unit in yLabel. Strings render as text exactly as written; only a table cell or metric detail also shows $...$ formulas, **bold** and source labels. At most 40 blocks, 500 points per series, 6 series, 100 table rows, 12 diagram nodes. All numbers finite. No URLs, actions or resource access. State whether data is synthetic, sourced, or estimated. Complete each JSON fence before resuming prose.
"""
