"""How a reply looks: lists, tables, code, arriving text, charts and the line under it. Synthetic text only."""
import json
import re

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect

from test_chat_ui import browser, page, server   # noqa: E402,F401  (shared fixtures)

REPLY = r"""**The answer comes first.** It costs $35 or $129, and $\tfrac12\sigma^2$ is small [E1].

## A heading

- **One**
  - nested
- [x] done
- [ ] not done with `code`

1. Step

   $$a^2 + b^2 = c^2$$

| | Fare | Share |
|:--|---|---|
| Northline | $1,241 | 7.5% |
| Aerova | $129 | n/a |

```python
total = 1
```

See [a page](https://example.com/x) and \(x\).
"""


def render(page, text, call="renderMarkdown"):
    page.evaluate("([t,f])=>document.getElementById('messages').replaceChildren(f==='mixed'?SovereignUI.mixed(t):renderMarkdown(t))", [text, call])
    return page.locator("#messages")


def visual(*blocks):
    return "```sovereign-ui\n" + json.dumps({"version": "sovereign.ui.v1", "blocks": list(blocks)}) + "\n```"


def test_lists_tables_tasks_and_code_are_laid_out(page):
    box = render(page, REPLY)
    assert box.locator("ul > li > p").count() == 0            # a tight list has no paragraph gaps
    assert box.locator("ol > li > p").count() == 1            # a loose one keeps them
    expect(box.locator(".task-box")).to_have_count(2)
    expect(box.locator(".task-box.done")).to_have_attribute("aria-label", "Done:")
    expect(box).not_to_contain_text("[x]")
    expect(box.locator("td.al-right")).to_have_count(4)       # figures line up without being asked to
    expect(box.locator("td.al-left")).to_have_count(2)        # an alignment the model chose is kept
    expect(box.locator(".row-heads")).to_have_count(1)
    expect(box.locator(".md-lang")).to_have_text("python")
    page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{window.copied=t}}})")
    box.get_by_role("button", name="Copy code").click()
    expect(box.locator(".md-copy")).to_have_text("Copied")
    assert page.evaluate("window.copied") == "total = 1\n"
    page.evaluate("Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw Error('no')}}})")
    box.locator(".md-copy").click()
    expect(box.locator(".md-copy")).to_have_text("Copy failed")


def test_text_that_is_still_arriving_never_shows_raw_markup(page):
    seen = page.evaluate("""text=>{const out=[];for(let i=1;i<=text.length;i++){const n=renderMarkdown(settleMarkdown(text.slice(0,i)));
        for(const k of n.querySelectorAll('.katex,code'))k.remove();out.push(n.textContent)}return out}""", REPLY)
    for shown in seen:
        assert not re.search(r"\*\*|\$\$|\\\(|\\tfrac|\|:?--|^#|\]\(", shown), shown[-120:]
    assert "It costs $35 or $129" in seen[-1]
    # Nothing is lost: the finished text passes through whole, and an open code block shows what has arrived.
    assert page.evaluate("t=>settleMarkdown(t)", REPLY) == REPLY
    assert page.evaluate("t=>settleMarkdown(t)", "Run:\n\n```bash\necho **x") == "Run:\n\n```bash\necho **x"
    assert page.evaluate("t=>settleMarkdown(t)", "It costs $5 and rises") == "It costs $5 and rises"


def test_prices_and_formulas_can_share_a_sentence(page):
    for text, formulas, shown in [
        (r"It costs $35 or $129, and $\sigma^2$ is small.", 1, "It costs $35 or $129, and "),
        ("**$1,241** beats **$129** and US$5 for $x$", 1, "$1,241 beats $129 and US$5 for "),
        ("from $5/$6 to $7B", 0, "from $5/$6 to $7B"),
        ("exactly $0.06$, $2x$ and $3 + 4 = 7$.", 3, "exactly "),
    ]:
        box = render(page, text)
        assert box.locator(".katex").count() == formulas, text
        assert box.locator(".math-fallback").count() == 0
        expect(box).to_contain_text(shown)


@pytest.mark.parametrize("block", [
    {"type": "chart", "kind": "bar", "categories": ["A", "B"], "series": [{"name": "s", "points": [[1, 3], [2, -4]]}, {"name": "t", "points": [[1, 0]]}]},
    {"type": "chart", "kind": "bar", "categories": ["A name far too long for its slot"] * 1, "series": [{"name": "s", "points": [[7, 31800]]}]},
    {"type": "chart", "kind": "bar", "series": [{"name": "s", "points": [[1, 0], [2, 0]]}]},
    {"type": "chart", "kind": "line", "series": [{"name": "s", "points": [[2024, 5]]}]},
    {"type": "chart", "kind": "line", "series": [{"name": "s", "points": [[0, 1e-9], [1, ["div", 1, 0]], [2, 3e-9]]}]},
    {"type": "chart", "kind": "scatter", "series": [{"name": "s", "points": [[-1e12, -1e12], [1e12, 1e12]]}]},
    {"type": "chart", "kind": "distribution", "series": [{"name": "s", "points": [[0, 4], [1, 4]]}, {"name": "t", "points": [[0, 9]]}]},
    {"type": "function", "expression": ["log", ["var", "x"]], "xMin": -1, "xMax": 1},
    {"type": "regression", "points": [[1, 1]]},
    {"type": "diagram", "nodes": [{"id": c, "label": c} for c in "abcdef"], "edges": [["a", "b"], ["b", "a"], ["c", "c"], ["a", "d"], ["d", "e"], ["a", "e"], ["f", "e"]]},
], ids=lambda b: b.get("kind", b["type"]))
def test_every_chart_shape_draws_finite_marks_inside_the_plot(page, block):
    box = render(page, visual(block), "mixed")
    expect(box.locator(".visual-error")).to_have_count(0)
    expect(box.locator("svg")).to_have_count(1)
    assert not re.search(r"NaN|Infinity|undefined", box.evaluate("n=>n.innerHTML"))
    outside = box.locator("svg").evaluate("""s=>{const v=s.viewBox.baseVal;return [...s.querySelectorAll('.v-bar,.v-dot,.v-node,text')]
        .filter(n=>{const b=n.getBBox();return b.x<-6||b.y<-6||b.x+b.width>v.width+8||b.y+b.height>v.height+6}).map(n=>n.outerHTML)}""")
    assert outside == []


def test_bars_stand_side_by_side_on_named_groups_and_can_be_read_without_a_pointer(page):
    box = render(page, visual({"type": "chart", "kind": "bar", "title": "Revenue", "categories": ["Alpha", "Beta"], "yLabel": "$B",
                               "series": [{"name": "2025", "points": [[1, 48], [2, 32]]}, {"name": "2026", "points": [[1, 20], [2, 28]]}]}), "mixed")
    spans = box.locator(".v-bar").evaluate_all("ns=>ns.map(n=>{const b=n.getBBox();return [b.x,b.x+b.width]})")
    spans.sort()
    assert len(spans) == 4 and all(a[1] <= b[0] for a, b in zip(spans, spans[1:]))
    expect(box.locator("svg")).to_contain_text("Alpha")
    expect(box.locator(".v-legend span")).to_have_text(["2025", "2026"])
    stage = box.locator(".v-stage")
    stage.focus()
    stage.press("ArrowRight")
    expect(box.locator(".v-tip")).to_be_visible()
    expect(box.locator("output")).to_have_text("Alpha: 2025 48, 2026 20")
    stage.press("ArrowRight")
    expect(box.locator("output")).to_have_text("Beta: 2025 32, 2026 28")
    box.locator(".v-data summary").click()
    expect(box.locator(".v-data td")).to_have_text(["Alpha", "48", "20", "Beta", "32", "28"])
    wrong = render(page, visual({"type": "chart", "kind": "bar", "categories": ["Alpha"], "series": [{"name": "s", "points": [[1, 1], [2, 2]]}]}), "mixed")
    expect(wrong.locator(".visual-error")).to_contain_text("own x position")   # never a wrong name on a bar


def test_many_web_sources_stay_short_and_details_stay_open_across_redraws(page):
    page.evaluate("""()=>{const t={id:'t',status:'done',message:'q',reply:'Answer.',provider:'ollama',model:'m',pins:[],files:[],
        web:true,webUsed:{queries:['a'],sources:Array.from({length:9},(_,i)=>({url:'https://example.com/'+i,title:'Page '+i}))},
        context:{included:[],excluded:[]},usage:{input_tokens:8412,output_tokens:3},seq:0};
        const c={id:'c',turns:[t],loaded:true,fixture:true,updated:1};state.chats=[c];state.activeId='c';drawChat()}""")
    reply = page.locator(".msg.assistant")
    assert reply.locator(".source-card:visible").count() == 4
    reply.get_by_text("5 more sources").click()
    expect(reply.locator(".source-card:visible")).to_have_count(9)
    summary = reply.locator(".reply-details > summary")
    expect(summary).to_contain_text("Sent 0 memory items")          # what was sent is always in view
    expect(reply.locator(".tokens")).to_be_hidden()
    summary.click()
    expect(reply.locator(".tokens")).to_contain_text("8,412 in / 3 out")
    page.wait_for_function("()=>activeChat().turns[0].detailsOpen===true")
    page.evaluate("drawChat()")
    expect(reply.locator(".tokens")).to_be_visible()
