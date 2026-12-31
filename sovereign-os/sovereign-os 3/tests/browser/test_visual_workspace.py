"""Unified conversation acceptance: mocks only; no live provider reliability claims."""
import json
import os
from pathlib import Path
import pytest
from test_chat_ui import browser, server, page, expect, say, approve
from test_operational_ui import streamed, stream_page

@pytest.mark.parametrize('name,component',[
    ('Financial analysis','.v-chart'),('Mathematics','.v-function'),
    ('Econometrics','.v-regression'),('Company research','.v-diagram'),('Sovereign resources','.v-table')])
def test_examples_use_one_workspace_without_egress(page,server,name,component):
    page.get_by_role('button',name='Example conversations',exact=True).click()
    page.get_by_role('button',name='Open '+name,exact=True).click()
    expect(page.locator('#messages '+component).first).to_be_visible()
    expect(page.locator('.fixture-origin')).to_have_text('Synthetic example · no model called')
    assert page.locator('#composer').count()==1
    assert page.locator('#provider').count()==1
    assert '/playground' not in page.url
    assert server['calls']==[]
    assert page.evaluate('historyBefore(activeChat(),{}).history')==[]
    page.get_by_role('button',name='Expand visual').click()
    expect(page.locator('.v-expanded')).to_have_count(1)
    page.emulate_media(color_scheme='dark')
    page.locator('#appearance').click()          # the button names the theme it switches to
    theme=page.locator('html').get_attribute('data-theme')
    expect(page.locator('#appearance')).to_have_text('Blue Hour appearance' if theme=='light' else 'Daylight appearance')
    assert page.evaluate("""SovereignAccess.fetch('/api/preferences', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({theme: 'system'})}).then(r => r.status)""")==200   # the choice is remembered by the server; restore the default
    if os.getenv('SOVEREIGN_UI_SCREENSHOTS'):
        out=Path(os.environ['SOVEREIGN_UI_SCREENSHOTS']);out.mkdir(parents=True,exist_ok=True)
        page.locator('.visual-surface').scroll_into_view_if_needed()
        page.screenshot(path=str(out/('unified-'+name.lower().replace(' ','-')+'.png')))
    page.get_by_role('button',name='Use this question').click()
    assert page.get_by_label('Message',exact=True).input_value()
    assert server['calls']==[]


def test_controls_survive_navigation_and_delete_with_conversation(page):
    page.get_by_role('button',name='Example conversations',exact=True).click()
    page.get_by_role('button',name='Open Mathematics',exact=True).click()
    slider=page.get_by_role('slider',name='Amplitude',exact=True)
    slider.focus();slider.press('ArrowRight')
    expect(slider).to_have_value('1.1')
    page.get_by_role('button',name='New conversation',exact=True).click()
    page.locator('.chat-open').filter(has_text='Help me understand').click()
    expect(slider).to_have_value('1.1')
    page.get_by_role('button',name='Expand visual').click()
    page.evaluate('clearAllConversations("restore")')
    assert page.locator('.visual-surface').count()==0
    assert 'sine wave' not in page.locator('#chat-list').inner_text()
    page.get_by_role('button',name='Example conversations',exact=True).click()
    page.get_by_role('button',name='Open Mathematics',exact=True).click()
    expect(slider).to_have_value('1')
    assert page.locator('.v-expanded').count()==0


def test_examples_never_overwrite_draft_or_select_a_model(page):
    page.get_by_label('Message',exact=True).fill('Keep this draft')
    selected=page.locator('#provider').input_value()
    page.get_by_role('button',name='Example conversations',exact=True).click()
    page.once('dialog',lambda dialog:dialog.dismiss())
    page.get_by_role('button',name='Ask about Mathematics',exact=True).click()
    expect(page.get_by_label('Message',exact=True)).to_have_value('Keep this draft')
    expect(page.locator('#provider')).to_have_value(selected)


@pytest.mark.parametrize('provider',['openai','anthropic','kimi'])
def test_arbitrary_mock_response_uses_default_visual_contract(stream_page,streamed,monkeypatch,provider):
    from sovereign import providers
    # This generator derives its data from the submitted question. It is a protocol mock, not an LLM.
    monkeypatch.setenv('KIMI_MODEL','synthetic-kimi')
    available=providers.available()
    available.append({'id':'kimi','cloud':True,'ready':True,'models':[{'id':'synthetic-kimi','capabilities':{'streaming':True}}],'default_model':'synthetic-kimi'})
    monkeypatch.setattr(providers,'available',lambda:available)
    async def events(p,messages,profile):
        streamed['calls'].append({'provider':p,'messages':messages,'profile':profile})
        coefficient=int(messages[-1]['content'].split('coefficient ')[-1].split()[0])
        spec={'version':'sovereign.ui.v1','title':'Question-derived calculation',
              'controls':[{'id':'x0','label':'Input value','min':0,'max':10,'step':1,'value':2}],
              'blocks':[{'type':'metric','label':'Computed value','value':['mul',coefficient,['var','x0']]},
                        {'type':'function','expression':['mul',coefficient,['var','x']],'xMin':0,'xMax':10}]}
        response='A mock-derived answer.\n\n```sovereign-ui\n'+json.dumps(spec)+'\n```\n\nThe expression is computed locally.'
        for offset in range(0,len(response),23):yield {'type':'delta','text':response[offset:offset+23]}
        yield {'type':'done','complete':True,'provider':p,'model':profile['model'],'reported_model':'mock-snapshot','configuration':profile['options']}
    monkeypatch.setattr(providers,'generate',lambda p,m,*,profile,stream:events(p,m,profile))
    page=stream_page;page.reload()
    say(page,'Plot a linear function with coefficient 17 using a reactive input.',provider)
    assert streamed['calls']==[]
    assert page.locator('#visual-mode').count()==0
    expect(page.locator('.msg.review')).to_be_visible()
    assert page.evaluate('activeChat().turns[0].request.visuals') is True
    page.get_by_text('Exact provider body including visual instructions',exact=True).click()
    expect(page.locator('.request-profile').last).to_contain_text('sovereign.ui.v1')
    approve(page)
    expect(page.locator('.v-value')).to_have_text('34')
    assert streamed['calls'][0]['profile']['visuals'] is True
    slider=page.get_by_role('slider',name='Input value',exact=True);slider.focus();slider.press('ArrowRight')
    expect(page.locator('.v-value')).to_have_text('51')
    assert len(streamed['calls'])==1
    expect(page.locator('#messages')).to_contain_text('mock-snapshot')    # shown when the stream completes: wait for it
    assert '"value": 2' in page.evaluate('activeChat().turns[0].reply')
    page.evaluate('purgeForgotten(["record:mock-source"])')
    # Purge unrelated memory must not invent a dependency or mutate outbound representation.
    expect(page.locator('.v-value')).to_have_text('51')
    page.evaluate('activeChat().saved=false; activeChat().turns[0].used=["record:mock-source"]; purgeForgotten(["record:mock-source"])')
    assert page.locator('.visual-surface').count()==0
    assert page.evaluate('historyBefore(activeChat(),{}).history')==[]


def test_mobile_unified_theme_and_no_overflow(page):
    page.set_viewport_size({'width':390,'height':844})
    page.get_by_role('button',name='Explore example conversations',exact=True).click()
    page.get_by_role('button',name='Open Mathematics',exact=True).click()
    expect(page.locator('.v-function')).to_be_visible()
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    assert page.locator('.katex').count()>=3
    if os.getenv('SOVEREIGN_UI_SCREENSHOTS'):
        out=Path(os.environ['SOVEREIGN_UI_SCREENSHOTS']);out.mkdir(parents=True,exist_ok=True)
        page.screenshot(path=str(out/'unified-math-mobile.png'))


def test_visual_markdown_citations_and_invalid_components_stay_governed(stream_page,streamed,monkeypatch):
    from sovereign import providers
    spec={'version':'sovereign.ui.v1','blocks':[{'type':'markdown','text':'Source [E1]. <script>fetch("/api/memories")</script>'}]}
    bad={'version':'sovereign.ui.v1','blocks':[{'type':'iframe','src':'https://invalid.example'}]}
    response='```sovereign-ui\n'+json.dumps(spec)+'\n```\n\n```sovereign-ui\n'+json.dumps(bad)+'\n```'
    async def events(p,m,profile):
        streamed['calls'].append(m)
        yield {'type':'delta','text':response}
        yield {'type':'done','complete':True,'provider':p,'model':profile['model']}
    monkeypatch.setattr(providers,'generate',lambda p,m,*,profile,stream:events(p,m,profile))
    page=stream_page
    say(page,'What have I recorded about Lantern? Show its source in a structured explanation.')
    approve(page)
    expect(page.locator('.visual-surface .cite').first).to_be_visible()
    expect(page.locator('.visual-error')).to_have_count(1)
    assert page.locator('#messages iframe, #messages script').count()==0
    assert page.locator('.visual-surface').inner_text().find('<script>')>=0
    page.locator('.visual-surface .cite').first.click()
    expect(page.locator('#prov-dialog')).to_be_visible()
    assert len(streamed['calls'])==1
