"""Builder 0 policy invariants (docs/DEVELOPMENT.md, "Containment of coding agents").

These are mechanical tripwires, not security boundaries. They fail CI when a change moves
personal content towards a new network path, bumps the storage schema without documenting it in
an ADR, changes the storage-trigger set silently, ships a findings file that is not
reviewer-shaped, or removes the founder from any path in CODEOWNERS. A failure means "this needs a
review and an ADR reference", never "unsafe".
"""
from __future__ import annotations

import json
import re
import sqlite3
import tempfile
from pathlib import Path

from sovereign import store

PROJECT = Path(__file__).resolve().parents[1]
SRC = PROJECT / "src" / "sovereign"
CODEOWNERS = PROJECT.parents[1] / ".github" / "CODEOWNERS"
NETWORK_IMPORTS = re.compile(r"^\s*(?:import|from)\s+(openai|httpx|requests|urllib|socket|http\.client|aiohttp|websockets)\b", re.M)

# Storage triggers are the ADR-0003 contract. Changing this number requires an ADR reference in the
# change (ADR-0003 migration section or a new ADR) and an independent review of the trigger text.
# 44 = the 36 of schema 4 + 8 of schema 5 (ADR-0006: three claim_evidence_sets_* write-once triggers and five
# *_no_nul triggers; claim_tombstones_forget is replaced, not added).
# 46 = 44 + 2 of schema 6 (ADR-0014): conversations_forget_record and conversations_forget_claim, which remove saved
# conversation turns that depend on a forgotten record or claim in the Forget transaction itself.
# 49 = 46 + 3 of schema 8 (ADR-0022): conversation_turn_vectors_forget, _new_turn and _new_text, which remove a saved
# exchange's recall vectors in the transaction that removes or replaces the exchange, whatever did it.
EXPECTED_TRIGGER_COUNT = 49


# Modules besides providers.py that may hold a network-capable import, each for one stated purpose, and each reachable
# only through providers.py (checked below), so `providers.generate` stays the single place content can leave from.
#   chatgpt.py       ADR-0018: OAuth sign-in, token refresh and the account's model list. It is never given a message.
#   subscription.py  ADR-0017: hands one approved request to Anthropic's runtime (claude_agent_sdk), called by providers.
#   grok.py          ADR-0030: hands one approved request to xAI's program (`grok`, a subprocess), called by providers.
NETWORK_HELPERS = {"chatgpt.py": "chatgpt", "subscription.py": "subscription", "grok.py": "grok"}
#   gate.py          ADR-0021: not a helper but a separate command that nothing imports. It asks 127.0.0.1 for one
#                    status code and proof without a token, and holds no content (checked below).
LOCAL_PROBE = {"gate.py": "gate"}
#   live.py          ADR-0033: sends typed lookups (codes, dates, one place name) to the services it names. It is given
#                    neither messages nor context, and cannot import what holds them (checked below).
LIVE_DATA = "live.py"
VENDOR_RUNTIME = re.compile(r"^\s*(?:import|from)\s+(claude_agent_sdk|jwt)\b", re.M)


def test_only_the_provider_adapter_imports_network_clients():
    offenders = {}
    for path in SRC.rglob("*.py"):
        if path.name == "providers.py" or path.name in NETWORK_HELPERS or path.name in LOCAL_PROBE or path.name == LIVE_DATA:
            continue
        text = path.read_text(encoding="utf-8")
        found = NETWORK_IMPORTS.findall(text) + VENDOR_RUNTIME.findall(text)
        if found:
            offenders[path.name] = found
    assert not offenders, f"personal content may leave the process only through providers.py: {offenders}"


def test_live_lookups_hold_no_context_and_are_reached_only_by_research_and_the_adapters():
    text = (SRC / LIVE_DATA).read_text(encoding="utf-8")
    assert set(re.findall(r"^\s*from \. import (\w+)", text, re.M)) == {"local", "web"} and not re.search(r"^\s*(?:from|import) (?:\.\w|sovereign)", text, re.M)
    assert {p.name for p in SRC.rglob("*.py") if re.search(r"^\s*from \.+ ?import .*\blive\b", p.read_text(encoding="utf-8"), re.M)} == {"providers.py", "research.py", "subscription.py"}


def test_network_helpers_are_reached_only_through_the_provider_adapter():
    for path in SRC.rglob("*.py"):
        if path.name == "providers.py":
            continue
        text = path.read_text(encoding="utf-8")
        for helper, module in NETWORK_HELPERS.items():
            if path.name != helper:
                assert not re.search(rf"^\s*(?:from \S+ )?import .*\b{module}\b", text, re.M), (path.name, module)
    # The sign-in module takes no conversation content: nothing in it accepts messages or a prompt.
    assert not re.search(r"\b(messages|prompt|question)\b", (SRC / "chatgpt.py").read_text(encoding="utf-8"))


def test_the_local_probe_can_only_reach_this_machine_and_nothing_imports_it():
    text = (SRC / "gate.py").read_text(encoding="utf-8")
    assert NETWORK_IMPORTS.findall(text) + VENDOR_RUNTIME.findall(text) == ["http.client"]
    assert re.findall(r"http\.client\.\w+\([^)]*\)", text) == ['http.client.HTTPConnection("127.0.0.1", port, timeout=5)']
    assert re.findall(r"\.request\([^)]*\)", text) == ['.request("GET", "/api/memories", headers={access.NONCE_HEADER: nonce})']
    assert re.findall(r"^[ \t]*(?:from|import)\s+(?:sovereign|\.).*", text, re.M) == ["from . import access"]   # no vault, no content
    assert not re.search(r"^\s*(?:from|import)\s+(?:sovereign|\.)", (SRC / "access.py").read_text(encoding="utf-8"), re.M)
    for path in SRC.rglob("*.py"):
        assert not re.search(r"^\s*(?:from \S+ )?import .*\bgate\b", path.read_text(encoding="utf-8"), re.M), path.name


def test_app_calls_the_provider_at_exactly_one_site():
    text = (SRC / "app.py").read_text(encoding="utf-8")
    assert text.count("providers.generate(") == 1


def test_schema_version_in_code_is_documented_in_an_adr():
    adrs = (PROJECT / "docs" / "adr").glob("*.md")
    pattern = re.compile(rf"\b{store.SCHEMA_VERSION}\s*=\s*this schema")
    assert any(pattern.search(p.read_text(encoding="utf-8")) for p in adrs), (
        f"store.SCHEMA_VERSION={store.SCHEMA_VERSION} must be documented as '<n> = this schema' in an ADR")


def test_storage_trigger_set_changes_only_with_an_adr_reference():
    with tempfile.TemporaryDirectory() as d:
        store.Vault(str(Path(d) / "v.db"))
        db = sqlite3.connect(str(Path(d) / "v.db"))
        count = db.execute("SELECT count(*) FROM sqlite_master WHERE type='trigger'").fetchone()[0]
        db.close()
    assert count == EXPECTED_TRIGGER_COUNT, (
        "the storage trigger set changed; update EXPECTED_TRIGGER_COUNT together with the ADR that justifies it")


def test_findings_example_matches_the_reviewer_owned_shape():
    schema = json.loads((PROJECT / "docs" / "engineering" / "findings.schema.json").read_text(encoding="utf-8"))
    example = json.loads((PROJECT / "docs" / "engineering" / "findings-example.json").read_text(encoding="utf-8"))
    for key in schema["required"]:
        assert key in example, key
    finding_schema = schema["properties"]["findings"]["items"]
    for finding in example["findings"]:
        for key in finding_schema["required"]:
            assert key in finding, (finding.get("id"), key)
        assert finding["confidence"] in finding_schema["properties"]["confidence"]["enum"]
        assert finding["severity"] in finding_schema["properties"]["severity"]["enum"]
        assert finding["evidence"], "a finding without evidence cannot be confirmed"


BROWSER_STORAGE = re.compile(r"\b(localStorage|sessionStorage|indexedDB)\b|document\.cookie|\bcaches\.|serviceWorker")
HTML_SINKS = re.compile(r"\.(innerHTML|outerHTML)\b|insertAdjacentHTML|document\.write")


def test_the_ui_keeps_conversations_out_of_browser_storage_and_renders_text_only():
    # ADR-0008 §6: conversations live only in the open tab's memory, never in storage Forget cannot reach. Vault text
    # and model output are untrusted and become text nodes, never parsed HTML; the page loads no inline script.
    for path in (SRC / "static").glob("*.js"):
        text = path.read_text(encoding="utf-8")
        assert not BROWSER_STORAGE.search(text), f"{path.name} uses browser storage"
        assert not HTML_SINKS.search(text), f"{path.name} parses strings as HTML"
    html = (SRC / "static" / "index.html").read_text(encoding="utf-8")
    assert "<script" in html and not re.search(r"<script(?![^>]*\bsrc=)", html), "inline scripts are not allowed"


def test_codeowners_keeps_the_founder_catch_all_first():
    # GitHub applies the last matching pattern, so a later rule without the founder would remove the
    # founder from those paths, and a catch-all after the explicit entries would replace them.
    rules = [line.split() for line in CODEOWNERS.read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.lstrip().startswith("#")]
    assert rules and rules[0] == ["*", "@solnoctua"], "the first CODEOWNERS rule must be '* @solnoctua'"
    assert all("@solnoctua" in rule[1:] for rule in rules), "every CODEOWNERS rule must keep @solnoctua"
    assert all(rule[0] != "*" for rule in rules[1:]), "only the first CODEOWNERS rule may be the catch-all"
