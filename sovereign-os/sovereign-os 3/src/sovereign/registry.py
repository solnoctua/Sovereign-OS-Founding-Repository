"""Shared content-free model metadata. Unknown is not unsupported or verified."""
from __future__ import annotations
import math
import re

VERSION = "sovereign.models.v1"
MODEL_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}\Z")
# Documentation metadata augments discovery; it never manufactures account access.
DOCUMENTED = {
 "openai": {m: {"reasoning_efforts": efforts, "input_usd_million": inp, "output_usd_million": out,
               "source": "https://developers.openai.com/api/docs/models", "as_of": "2026-12-01"}
 for m, efforts, inp, out in [
 ("gpt-6.2-astra", ["low","medium","high","xhigh","max"],8,40),
 ("gpt-6.2-sol", ["low","medium","high","xhigh","max"],2,10),
 ("gpt-6.1-terra", ["none","low","medium","high","xhigh","max"],1,5),
 ("gpt-6-luna", ["none","low","medium","high","xhigh","max"],.1,.5)]},
 "kimi": {m:{"reasoning_efforts":["low","high","max"],"source":"https://platform.kimi.ai/docs/guide/use-reasoning-effort","as_of":"2026-12-01"}
          for m in ["kimi-k3","kimi-k3.1-pro","kimi-k3.1-pro-highspeed"]},
 "grok-subscription": {m:{"reasoning_efforts":efforts,"source":"https://docs.grok.com/developers/model-capabilities/text/reasoning","as_of":"2026-12-31"}
          for m, efforts in [("grok-4.7",["low","medium","high","xhigh"]),("grok-4.6",["low","medium","high","xhigh"]),("grok-4.5",["low","medium","high"])]}
}

def number(v):
    try:
        n=float(v)
        return n if math.isfinite(n) and 0 <= n <= 10**12 else None
    except (TypeError,ValueError): return None

def model(provider, identifier, raw=None, source="configured"):
    if not isinstance(identifier,str) or not MODEL_ID.fullmatch(identifier):
        raise ValueError("Invalid model identifier")
    raw=raw or {}; doc=DOCUMENTED.get(provider,{}).get(identifier,{})
    price=raw.get("pricing") if provider=="openrouter" and isinstance(raw.get("pricing"),dict) else {}
    inp,out=number(price.get("prompt")),number(price.get("completion"))
    efforts=doc.get("reasoning_efforts",[])
    capability_source=doc.get("source")
    if provider=="anthropic" and isinstance(raw.get("capabilities"),dict):
        effort=raw["capabilities"].get("effort")
        if isinstance(effort,dict) and effort.get("supported") is True:
            efforts=[level for level in ["low","medium","high","xhigh","max"]
                     if isinstance(effort.get(level),dict) and effort[level].get("supported") is True]
            capability_source="https://platform.claude.com/docs/en/api/models/list"

    # Subscription routes (ADR-0017, ADR-0018): the effort levels their runtimes accept. Not verified per model: a
    # level a model does not support is refused by the provider with a fixed message.
    if provider=="claude-subscription":
        efforts=["low","medium","high","xhigh","max"]; capability_source="claude-agent-sdk EffortLevel"
    if provider=="chatgpt-subscription":
        efforts=DOCUMENTED["openai"].get(identifier,{}).get("reasoning_efforts") or ["low","medium","high"]
        capability_source="https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference"

    # Ollama (ADR-0028): the model's own thinking controls. `false` is shown as "none" and a plain `true` as "on".
    if provider=="ollama" and isinstance(raw.get("thinking"),dict) and isinstance(raw["thinking"].get("values"),list):
        named=[v for v in raw["thinking"]["values"] if isinstance(v,str) and re.fullmatch(r"[a-z]{1,20}",v) and v not in {"none","on"}]
        efforts=(["none"] if False in raw["thinking"]["values"] else [])+(named or (["on"] if True in raw["thinking"]["values"] else []))
        capability_source="ollama /api/show"

    found={"id":identifier,"name":str(raw.get("display_name") or raw.get("name") or identifier)[:200],
      "registry_version":VERSION,"discovery_source":source,"verified":False,
      "capabilities":{"text":None,"streaming":True,"history":provider!="kimi", "tools":False,"attachments":False,
                      "visualization":"sovereign.ui.v1", "reasoning_efforts":efforts},
      "context_window":number(raw.get("context_length") or raw.get("max_input_tokens")),
      "pricing":{"input_usd_million":inp*1e6 if inp is not None else doc.get("input_usd_million"),
                 "output_usd_million":out*1e6 if out is not None else doc.get("output_usd_million"),
                 "source":"provider_catalog" if price else doc.get("source"),"as_of":doc.get("as_of")},
      "metadata_source":capability_source,"supported_parameters":raw.get("supported_parameters",[])[:40] if isinstance(raw.get("supported_parameters"),list) else []}
    # The exact weights are part of the approved plan: replacing a local model under the same name needs a new approval.
    if provider=="ollama" and isinstance(raw.get("digest"),str) and re.fullmatch(r"[a-f0-9]{64}",raw["digest"]):
        found["digest"]=raw["digest"]
    return found

def options(provider, identifier, value, metadata=None):
    value=value or {}
    if not isinstance(value,dict) or set(value)-{"reasoning_effort","upstream"}:
        raise ValueError("Unsupported model configuration")
    result={"reasoning_effort":"low"} if provider=="kimi" else {}
    if "reasoning_effort" in value:
        if value["reasoning_effort"] not in (metadata or model(provider, identifier))["capabilities"]["reasoning_efforts"]:
            raise ValueError("Reasoning setting is not documented for this exact model")
        result["reasoning_effort"]=value["reasoning_effort"]
    if provider=="openrouter":
        upstream=value.get("upstream","")
        if not isinstance(upstream,str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _./:-]{0,99}",upstream):
            raise ValueError("OpenRouter requires an explicit upstream provider")
        result["upstream"]=upstream
    elif "upstream" in value: raise ValueError("Upstream only applies to OpenRouter")
    return result
