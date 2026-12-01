"""End-to-end synthetic experiences, no live generation or account calls."""
import json
import os
from pathlib import Path
import pytest
from test_chat_ui import browser, server, page, expect

@pytest.fixture
def lab(page,server):
    page.goto(server['url']+'/playground')
    return page

@pytest.mark.parametrize('name,title,selector',[
 ('Financial analysis','Make assumptions tangible.','.v-chart'),
 ('Mathematics','See the equation move.','.v-function'),
 ('Econometrics','Interrogate the relationship.','.v-regression'),
 ('Company research','Understand the whole business.','.v-diagram'),
 ('Sovereign resources','Capability under your control.','.v-table')])
def test_five_experiences_are_interactive(lab,name,title,selector):
    lab.get_by_role('button',name=name,exact=False).click()
    expect(lab.locator('#title')).to_have_text(title)
    expect(lab.locator(selector).first).to_be_visible()
    assert lab.locator('.visual-error').count()==0
    assert lab.locator('#response svg').count()>0
    assert 'NO MODEL CALLED' in lab.locator('.fixture-badge').inner_text()
    if os.getenv('SOVEREIGN_UI_SCREENSHOTS'):
        out=Path(os.environ['SOVEREIGN_UI_SCREENSHOTS']);out.mkdir(parents=True,exist_ok=True)
        lab.locator('.visual-surface').scroll_into_view_if_needed()
        lab.screenshot(path=str(out/(name.lower().replace(' ','-')+'.png')))


def test_controls_recalculate_and_regression_changes(lab):
    before=lab.locator('.v-value').all_text_contents()
    slider=lab.get_by_role('slider',name='Annual return · %')
    slider.focus();slider.press('ArrowRight')
    assert lab.locator('.v-value').all_text_contents()!=before
    lab.get_by_role('button',name='Econometrics',exact=False).click()
    before=lab.locator('.v-value').all_text_contents()
    slider=lab.get_by_role('slider',name='Noise amplitude');slider.focus();slider.press('ArrowRight')
    assert lab.locator('.v-value').all_text_contents()!=before


def test_math_streaming_and_dark_mobile(lab):
    lab.get_by_role('button',name='Mathematics',exact=False).click()
    lab.get_by_role('button',name='Replay streaming response').click()
    expect(lab.get_by_role('button',name='Replay streaming response')).to_be_visible(timeout=10000)
    expect(lab.locator('.v-function')).to_be_visible()
    assert lab.locator('.katex').count()>=3
    lab.get_by_role('button',name='Dark appearance').click()
    assert lab.locator('html').get_attribute('data-theme')=='dark'
    lab.set_viewport_size({'width':390,'height':844})
    assert lab.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
    if os.getenv('SOVEREIGN_UI_SCREENSHOTS'):
        out=Path(os.environ['SOVEREIGN_UI_SCREENSHOTS']);out.mkdir(parents=True,exist_ok=True)
        lab.screenshot(path=str(out/'math-dark-mobile.png'),full_page=True)


def test_inert_hostile_visual_and_invalid_spec(lab):
    lab.get_by_role('button',name='Inspect specification').click()
    spec={'version':'sovereign.ui.v1','blocks':[{'type':'metric','label':'<img src=x onerror=alert(1)>','value':'<script>bad()</script>'}]}
    lab.get_by_label('Visual specification').fill(json.dumps(spec));lab.get_by_role('button',name='Validate & render').click()
    assert lab.locator('#response img, #response script').count()==0
    expect(lab.locator('#response')).to_contain_text('<script>bad()</script>')
    spec['blocks'][0]['onClick']='fetch("/api/status")'
    lab.get_by_label('Visual specification').fill(json.dumps(spec));lab.get_by_role('button',name='Validate & render').click()
    expect(lab.locator('#spec-status')).to_contain_text('Unknown')


def test_worker_valid_output_timeout_and_storage_denial(lab):
    lab.get_by_role('button',name='Run inspected code locally').click()
    expect(lab.locator('#artifact-status')).to_contain_text('Complete',timeout=10000)
    expect(lab.locator('#artifact-output')).to_contain_text('Damped oscillator')
    assert lab.locator('iframe').count()==0
    lab.get_by_label('Artifact source code').fill('while(true) {}')
    lab.get_by_role('button',name='Run inspected code locally').click()
    expect(lab.locator('#artifact-status')).to_contain_text('deadline',timeout=10000)
    assert lab.locator('iframe').count()==0
    lab.get_by_label('Artifact source code').fill("let denied=false; try {indexedDB.open('escape')}catch{denied=true} return {version:'sovereign.ui.v1',blocks:[{type:'metric',label:'Storage denied',value:denied?'yes':'NO'}]};")
    lab.get_by_role('button',name='Run inspected code locally').click()
    expect(lab.locator('#artifact-output')).to_contain_text('yes',timeout=10000)


def test_native_renderer_mixed_text_preserves_order(lab):
    assert lab.locator('#response > .mixed-response').count()==1
    assert lab.locator('#response .visual-surface').count()==1
    before=lab.locator('#response').inner_text()
    assert before.index('A scenario')<before.index('compounding horizon')<before.index('widening gap')

@pytest.fixture
def catalog(page,server,monkeypatch):
    from sovereign import providers, registry
    rows=[registry.model('openai',m) for m in ['model-a','model-b']]
    values=[{'id':'local','name':'Local evidence','cloud':False,'ready':True,'models':[]},
            {'id':'openai','name':'OpenAI','cloud':True,'ready':True,'default_model':'model-a','models':rows}]
    monkeypatch.setattr(providers,'available',lambda:values)
    monkeypatch.setenv('OPENAI_MODELS','model-a,model-b')
    page.reload()
    expect(page.get_by_role('button',name='Browse models')).to_be_visible()
    return values


def test_pin_survives_task_assignment_and_chat_change(page,catalog):
    page.get_by_role('button',name='Browse models').click()
    page.locator('.model-row').filter(has_text='model-a').get_by_role('button',name='Use model').click()
    expect(page.locator('#model')).to_have_value('model-a')
    page.get_by_role('button',name='Browse models').click()
    page.get_by_label('Agent or task assignment').select_option('research')
    page.locator('.model-row').filter(has_text='model-b').get_by_role('button',name='Use model').click()
    page.get_by_role('button',name='Pin current model',exact=True).click()
    expect(page.locator('.model-dialog .model-note').filter(has_text='Pinned openai')).to_contain_text('model-a')
    page.get_by_role('button',name='Close',exact=True).click()
    page.get_by_role('button',name='New conversation',exact=True).click()
    expect(page.locator('#model')).to_have_value('model-a')
    expect(page.locator('#provider')).to_be_disabled()
    assert page.evaluate("modelPicker.assignments.get('research').model")=='model-b'


def test_catalog_removal_does_not_substitute_selected_model(page,catalog):
    page.locator('#provider').select_option('openai')
    page.locator('#model').select_option('model-b')
    catalog[1]['models']=catalog[1]['models'][:1]
    page.get_by_role('button',name='Browse models').click()
    expect(page.locator('#model')).to_have_value('model-b')
    expect(page.locator('#model option:checked')).to_contain_text('unavailable')


def test_early_comparison_close_during_catalog_request_discards_history(page,catalog):
    pending=[]
    page.route('**/api/status',lambda route:pending.append(route))
    page.get_by_role('button',name='Compare models',exact=True).click()
    expect(page.get_by_role('heading',name='Compare exact models')).to_be_visible()
    page.get_by_label('Comparison question').fill('SYNTHETIC_PRIVATE_MARKER')
    page.get_by_role('button',name='Close',exact=True).click()
    expect(page.locator('dialog').filter(has_text='Compare exact models')).to_have_count(0)
    assert pending
    pending[0].fulfill(json={'providers':catalog})
    page.wait_for_timeout(100)
    assert page.get_by_role('button',name='Preview this target').count()==0
    assert 'SYNTHETIC_PRIVATE_MARKER' not in page.content()


def test_forget_disposes_comparison_and_suspends_new_previews(page,catalog):
    page.get_by_role('button',name='Compare models',exact=True).click()
    expect(page.get_by_role('button',name='Preview this target')).to_have_count(2)
    page.get_by_label('Comparison question').fill('SYNTHETIC_PRIVATE_MARKER')
    page.evaluate("purgeForgotten(['record:synthetic'])")
    expect(page.locator('dialog').filter(has_text='Compare exact models')).to_have_count(0)
    page.evaluate('SovereignModels.suspend()')
    page.get_by_role('button',name='Compare models',exact=True).click()
    assert page.get_by_role('heading',name='Compare exact models').count()==0
    page.evaluate('SovereignModels.resume()')
    page.get_by_role('button',name='Compare models',exact=True).click()
    expect(page.get_by_label('Comparison question')).to_have_value('')
    assert 'SYNTHETIC_PRIVATE_MARKER' not in page.content()

from test_operational_ui import streamed, stream_page


def test_model_stream_renders_mixed_visual_and_preserves_it_across_provider_switch(stream_page,streamed,monkeypatch):
    from sovereign import providers
    from test_chat_ui import say, approve
    spec={'version':'sovereign.ui.v1','controls':[{'id':'a','label':'Amplitude','min':1,'max':5,'step':1,'value':2}],
          'blocks':[{'type':'metric','label':'Reactive result','value':['mul',3,['var','a']]}]}
    response='Before the plot.\n\n```sovereign-ui\n'+json.dumps(spec)+'\n```\n\nAfter the plot with $x^2$.'
    async def events(provider,messages,profile):
        streamed['calls'].append({'provider':provider,'messages':messages,'profile':profile})
        for offset in range(0,len(response),19):
            yield {'type':'delta','text':response[offset:offset+19]}
        yield {'type':'done','provider':provider,'model':profile['model'],'reported_model':'actual-snapshot',
               'configuration':profile['options'],'complete':True,'usage':{'input_tokens':12,'output_tokens':24}}
    monkeypatch.setattr(providers,'generate',lambda p,m,*,profile,stream:events(p,m,profile))
    page=stream_page
    say(page,'A synthetic interactive metric')
    assert streamed['calls']==[]
    approve(page)
    expect(page.locator('.v-value')).to_have_text('6')
    page.get_by_role('slider',name='Amplitude').focus();page.get_by_role('slider',name='Amplitude').press('ArrowRight')
    expect(page.locator('.v-value')).to_have_text('9')
    expect(page.locator('#messages')).to_contain_text('actual-snapshot')
    assert page.evaluate('activeChat().turns[0].status')=='done'
    say(page,'Continue with another provider','anthropic')
    assert len(streamed['calls'])==1
    approve(page)
    expect(page.locator('.v-value')).to_have_count(2)
    expect(page.locator('.v-value').first).to_have_text('9')
    assert streamed['calls'][1]['provider']=='anthropic'
    assert any(m['role']=='assistant' and 'sovereign.ui.v1' in m['content'] for m in streamed['calls'][1]['messages'])


def test_comparison_requires_separate_approvals_and_keeps_results_separate(stream_page,streamed):
    page=stream_page
    page.get_by_role('button',name='Compare models',exact=True).click()
    page.get_by_label('Comparison question').fill('Synthetic comparison, no vault match')
    columns=page.locator('.comparison-grid > section')
    expect(columns).to_have_count(2)
    for column in columns.all():column.get_by_role('button',name='Preview this target').click()
    expect(columns.nth(0).get_by_role('button',name='Approve & send to openai')).to_be_visible()
    expect(columns.nth(1).get_by_role('button',name='Approve & send to anthropic')).to_be_visible()
    assert streamed['calls']==[]
    columns.nth(0).get_by_role('button',name='Approve & send to openai').click()
    expect(columns.nth(0).locator('.receipt')).to_contain_text('complete')
    assert len(streamed['calls'])==1
    columns.nth(1).get_by_role('button',name='Approve & send to anthropic').click()
    expect(columns.nth(1).locator('.receipt')).to_contain_text('complete')
    assert len(streamed['calls'])==2
    assert streamed['calls'][0]['messages']==streamed['calls'][1]['messages']
    assert page.evaluate('state.chats.every(c=>c.turns.length===0)')


def test_comparison_refusal_discards_partial_text(stream_page,streamed):
    page=stream_page
    page.get_by_role('button',name='Compare models',exact=True).click()
    page.get_by_label('Comparison question').fill('REFUSED-STREAM synthetic comparison')
    column=page.locator('.comparison-grid > section').first
    column.get_by_role('button',name='Preview this target').click()
    column.get_by_role('button',name='Approve & send to openai').click()
    expect(column).to_contain_text('Partial text was discarded')
    expect(column).not_to_contain_text('A synthetic reply')
    assert page.evaluate('state.chats.every(c=>c.turns.length===0)')


def test_artifact_cleanup_covers_stop_replacement_deadline_and_completion(lab):
    lab.evaluate('''() => {
      window.activeArtifactListeners=new Set();
      const add=window.addEventListener.bind(window),remove=window.removeEventListener.bind(window);
      window.addEventListener=(type,handler,...args)=>{if(type==='message')activeArtifactListeners.add(handler);return add(type,handler,...args)};
      window.removeEventListener=(type,handler,...args)=>{if(type==='message')activeArtifactListeners.delete(handler);return remove(type,handler,...args)};
    }''')
    code=lab.get_by_label('Artifact source code')
    run=lab.get_by_role('button',name='Run inspected code locally')
    code.fill('while(true){}')
    run.click();run.click()
    assert lab.evaluate('activeArtifactListeners.size')==1
    lab.get_by_role('button',name='Terminate',exact=True).click()
    assert lab.evaluate('activeArtifactListeners.size')==0
    assert lab.locator('iframe').count()==0
    run.click()
    expect(lab.locator('#artifact-status')).to_contain_text('deadline',timeout=10000)
    assert lab.evaluate('activeArtifactListeners.size')==0
    code.fill('return {version:"sovereign.ui.v1",blocks:[]}')
    run.click()
    expect(lab.locator('#artifact-status')).to_contain_text('Complete',timeout=10000)
    assert lab.evaluate('activeArtifactListeners.size')==0
    code.fill('return {invalid:true}')
    run.click()
    expect(lab.locator('#artifact-status')).to_contain_text('Invalid',timeout=10000)
    assert lab.evaluate('activeArtifactListeners.size')==0
    code.fill('while(true){}')
    run.click()
    lab.evaluate('window.dispatchEvent(new Event("pagehide"))')
    assert lab.evaluate('activeArtifactListeners.size')==0
    assert lab.locator('iframe').count()==0
