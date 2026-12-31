"""Synthetic catalog/contract tests; no network accounts or generation."""
import asyncio
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from sovereign import providers, registry
from sovereign.app import create_app
REAL_CLIENT=httpx.AsyncClient

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.setattr(providers,"CATALOGS",{})
    monkeypatch.setattr(providers,"CATALOG_ERRORS",{})
    for config in providers.PROVIDERS.values():
        for field in ["api_key","model","models"]: monkeypatch.delenv(config[field],raising=False)

def mock(monkeypatch, handler):
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kwargs:REAL_CLIENT(transport=httpx.MockTransport(handler),**kwargs))

@pytest.mark.parametrize("provider",["openai","anthropic","kimi","openrouter","ollama"])
def test_dynamic_discovery_and_no_private_payload(monkeypatch,provider):
    key=providers.PROVIDERS[provider]["api_key"];monkeypatch.setenv(key,"1" if provider=="ollama" else "synthetic-key")
    calls=[]
    def handler(request):
        calls.append(request)
        assert request.method=="GET" and not request.content
        return httpx.Response(200,json={"models":[{"name":"unlisted-local:8b"}]} if provider=="ollama" else {"data":[{"id":"never-hardcoded-model","pricing":{"prompt":"0.000001","completion":"0.000002"}}]})
    mock(monkeypatch,handler)
    assert asyncio.run(providers.discover(provider))["count"]==1
    value=next(p for p in providers.available() if p["id"]==provider)
    assert value["ready"] and not value["verified"] and len(calls)==1
    model=value["models"][0]
    assert model["discovery_source"]=="provider_catalog"
    assert model["capabilities"]["text"] is None
    assert model["capabilities"]["visualization"]=="sovereign.ui.v1"
    assert "synthetic-key" not in json.dumps(value)
    if provider=="openrouter": assert model["pricing"]["output_usd_million"]==2


def test_paginated_catalog_replaces_atomically_and_key_change_invalidates(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY","synthetic-key")
    pages=[]
    def handler(request):
        pages.append(str(request.url))
        return httpx.Response(200,json={"data":[{"id":"second" if request.url.params else "first"}],"has_more":not bool(request.url.params),"last_id":"first"})
    mock(monkeypatch,handler)
    assert asyncio.run(providers.discover("anthropic"))["count"]==2
    assert 'after_id=first' in pages[1]
    monkeypatch.setenv("ANTHROPIC_API_KEY","changed")
    assert not providers.cached("anthropic")


def test_discovery_refuses_redirect_and_does_not_expose_error(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY","synthetic-key")
    seen=[]
    def handler(request):
        seen.append(request)
        return httpx.Response(302,headers={"location":"https://attacker.invalid"},text="SECRET")
    mock(monkeypatch,handler)
    with pytest.raises(ValueError,match="Discovery failed"): asyncio.run(providers.discover("openai"))
    assert len(seen)==1 and not providers.CATALOGS
    assert "SECRET" not in str(providers.available())


def test_local_catalog_excludes_remote_models(monkeypatch):
    monkeypatch.setenv("SOVEREIGN_OLLAMA_ENABLED","1")
    mock(monkeypatch,lambda r:httpx.Response(200,json={"models":[{"name":"remote-cloud"},{"name":"remote:cloud"},{"name":"alias","remote_host":"example.com"},{"name":"local:8b"}]}))
    assert asyncio.run(providers.discover("ollama"))["count"]==1
    assert list(providers.cached("ollama")["models"])==["local:8b"]


def test_visuals_options_key_and_model_bound_to_preview(tmp_path,monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY","synthetic-key");monkeypatch.setenv("OPENAI_MODELS","gpt-6.2-sol,gpt-6.2-astra")
    client=TestClient(create_app(str(tmp_path/'test.db')))
    body={"question":"Synthetic sine plot","provider":"openai","model":"gpt-6.2-sol","stream":True,"visuals":True,"options":{"reasoning_effort":"low"}}
    plan=client.post('/api/context/compile',json=body).json()
    assert 'sovereign.ui.v1' in plan['outbound']['request']['input'][0]['content']
    assert plan['outbound']['request']['reasoning']=={"effort":"low"}
    for delta in [{"options":{"reasoning_effort":"high"}},{"visuals":False},{"model":"gpt-6.2-astra"}]:
        assert client.post('/api/ask',json={**body,**delta,"context_token":plan['context_token'],"approve_cloud_disclosure":True}).status_code==409
    monkeypatch.setenv("OPENAI_API_KEY","new-account-key")
    assert client.post('/api/ask',json={**body,"context_token":plan['context_token'],"approve_cloud_disclosure":True}).status_code==409


def test_unknown_reasoning_rejected_and_openrouter_pinned(monkeypatch):
    monkeypatch.setenv('OPENAI_MODEL','future-model');monkeypatch.setenv('OPENROUTER_MODEL','vendor/model')
    with pytest.raises(ValueError):providers.resolve_profile('openai',options={'reasoning_effort':'high'})
    with pytest.raises(ValueError):providers.resolve_profile('openrouter')
    profile=providers.resolve_profile('openrouter',options={'upstream':'Provider A'})
    wire=providers.payload(profile,[{'role':'system','content':'test'},{'role':'user','content':'hello'}])
    assert wire['provider']=={'only':['Provider A'],'allow_fallbacks':False,'require_parameters':True}
    assert wire['model']=='vendor/model' and 'models' not in wire


def test_schema_and_sandbox_headers(tmp_path):
    client=TestClient(create_app(str(tmp_path/'test.db')))
    schema=client.get('/api/ui/schema').json()
    assert schema['$schema'].endswith('2020-12/schema')
    assert schema['properties']['version']['const']=='sovereign.ui.v1'
    response=client.get('/artifact-sandbox');csp=response.headers['content-security-policy']
    assert "sandbox allow-scripts" in csp and "allow-same-origin" not in csp
    assert "connect-src 'none'" in csp and "worker-src blob:" in csp
    assert "script-src 'nonce-" in csp
    assert "unsafe-eval" not in client.get('/playground').headers['content-security-policy']


def test_reported_model_is_distinct_from_requested():
    class Response:
        async def aiter_bytes(self):
            yield b'data: {"model":"actual-snapshot","provider":"ActualUpstream","choices":[{"delta":{"content":"Hi"}}]}\n\n'
            yield b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
    async def collect():return [e async for e in providers._stream_events(Response(),'openrouter')]
    done=asyncio.run(collect())[-1]
    assert done['reported_model']=='actual-snapshot' and done['reported_upstream']=='ActualUpstream'


def test_discovered_anthropic_effort_and_catalog_change_invalidate_preview(tmp_path,monkeypatch):
    monkeypatch.setenv('ANTHROPIC_API_KEY','synthetic-key')
    levels=['low','high']
    def handler(request):
        assert request.headers['anthropic-version']=='2026-10-21'
        return httpx.Response(200,json={'data':[{'id':'new-claude-model','capabilities':{'effort':{'supported':True,**{v:{'supported':True} for v in levels}}}}]})
    mock(monkeypatch,handler)
    asyncio.run(providers.discover('anthropic'))
    metadata=providers.cached('anthropic')['models']['new-claude-model']
    assert metadata['capabilities']['reasoning_efforts']==['low','high']
    client=TestClient(create_app(str(tmp_path/'test.db')))
    body={'question':'Synthetic test','provider':'anthropic','model':'new-claude-model','options':{'reasoning_effort':'low'}}
    plan=client.post('/api/context/compile',json=body).json()
    assert plan['outbound']['request']['output_config']=={'effort':'low'}
    assert client.post('/api/context/compile',json={**body,'options':{'reasoning_effort':'max'}}).status_code==422
    levels.append('max');asyncio.run(providers.discover('anthropic'))
    assert client.post('/api/ask',json={**body,'context_token':plan['context_token'],'approve_cloud_disclosure':True}).status_code==409


def test_kimi_documented_efforts(monkeypatch):
    monkeypatch.setenv('KIMI_MODEL','kimi-k3.1-pro')
    assert registry.model('kimi','kimi-k3.1-pro')['capabilities']['reasoning_efforts']==['low','high','max']
    for value in ['low','high','max']:
        assert providers.resolve_profile('kimi',options={'reasoning_effort':value})['options']['reasoning_effort']==value
    with pytest.raises(ValueError): providers.resolve_profile('kimi',options={'reasoning_effort':'medium'})
