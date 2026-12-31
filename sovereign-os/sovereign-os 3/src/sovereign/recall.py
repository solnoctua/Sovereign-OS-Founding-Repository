"""Conversation recall (ADR-0015, PROPOSED): excerpts of earlier saved conversations for one new message.

retrieval ≠ authority ≠ disclosure ≠ inference still holds. A recalled excerpt is a record of what was discussed,
never approved memory and never evidence: it has its own role, its own labels ([C1], [C2]...) and its own policy
version. Nothing here is persisted and there is no index: every selection is computed from the saved turns that exist
now, so deleting a conversation or forgetting what a turn used removes it from recall with no second store to clean.

Pure and deterministic: `select` receives the turns the vault read in one snapshot and decides. Relevance is lexical
(the Context Compiler's own terms), weighted by how rare a term is across the saved turns, so a name such as a company
counts for more than a word every conversation uses.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Callable, Iterable

VERSION = "sovereign.recall.v0"


@dataclass(frozen=True)
class RecallPolicy:
    """Changing any value must change `version` (and so every token that binds a recall)."""
    version: str = VERSION
    max_excerpts: int = 6            # earlier exchanges quoted in one request
    max_chars: int = 6_000           # code points of quoted text in one request (messages and reply passages)
    max_excerpt_chars: int = 1_200   # code points of reply passages quoted from one exchange
    max_message_chars: int = 300     # code points of the person's earlier message quoted with it
    passage_chars: int = 600         # a reply is read as passages of about this size
    min_terms: int = 2               # distinct message terms an exchange must contain (1 when the message has only one)
    scan_limit: int = 2_000          # most recent saved exchanges read per request


POLICY = RecallPolicy()

# How many left-out exchanges a plan describes. Display only: the fingerprint still covers every match, so an approval
# binds them all, while a large history cannot make one plan too big for the reply stream to carry.
LISTED_EXCLUSIONS = 30

_BREAK = re.compile(r"\n\s*\n")
ELLIPSIS = " […] "


def clip(text: str, limit: int) -> str:
    """At most `limit` code points, cut at a word boundary where one exists, marked when shortened."""
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:max(limit - 1, 0)]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit // 2 else cut).rstrip() + "…"


def passages(reply: str, size: int) -> list[str]:
    """A reply as consecutive passages: paragraphs, with short ones (headings, list lines) joined to what follows."""
    out, current = [], ""
    for paragraph in (p.strip() for p in _BREAK.split(reply)):
        if not paragraph:
            continue
        if current and len(current) + len(paragraph) + 2 > size:
            out.append(current)
            current = ""
        current = f"{current}\n\n{paragraph}" if current else paragraph
    if current:
        out.append(current)
    return out


def _excerpt(reply: str, weight: Callable[[str], float], policy: RecallPolicy) -> str:
    """The best-matching passages of a reply, in their original order, within the per-exchange budget."""
    parts = passages(reply, policy.passage_chars)
    order = sorted(range(len(parts)), key=lambda n: (-weight(parts[n]), n))
    chosen, used = [], 0
    for n in order:
        if weight(parts[n]) <= 0:
            break
        room = policy.max_excerpt_chars - used
        if room < 120:
            break
        text = clip(parts[n], room)
        chosen.append((n, text))
        used += len(text) + len(ELLIPSIS)
    if not chosen and parts:
        # The person's earlier message matched and no passage of the reply shares its words: the opening of the reply
        # is still the answer to a relevant question, and an empty quotation would say nothing.
        return clip(parts[0], min(policy.passage_chars, policy.max_excerpt_chars))
    chosen.sort()
    out = ""
    for position, (n, text) in enumerate(chosen):
        if position:
            out += "\n\n" if n == chosen[position - 1][0] + 1 else ELLIPSIS
        out += text
    return out


def select(question_terms: Iterable[str], turns: list[dict], terms_of: Callable[[str], tuple[str, ...]],
           boundary: str, policy: RecallPolicy = POLICY) -> dict:
    """Choose the excerpts for one message.

    `turns` are saved exchanges from other conversations (see `Vault.recall_turns`), each with `restricted`: True
    when the exchange was compiled with a vault item that is now sensitive or cannot be verified, so its text may not
    leave the device. Returns included excerpts (ranked, labelled C1...), the matching exchanges left out with a
    reason (`sensitive_cloud` or `budget_exceeded`), the number of matches and a fingerprint of every match,
    including those below the cutoff, so an approval also binds what the budget hid."""
    wanted = frozenset(question_terms)
    empty = {"policy_version": policy.version, "included": [], "excluded": [], "excluded_omitted": 0, "matched": 0,
             "scanned": len(turns),
             "fingerprint": None, "budget": {"max_excerpts": policy.max_excerpts, "max_chars": policy.max_chars,
                                             "used_chars": 0}}
    if not wanted or not turns:
        return empty
    found = [(turn, wanted.intersection(terms_of(turn["message"] + "\n" + turn["reply"]))) for turn in turns]
    frequency = {term: sum(term in matched for _, matched in found) for term in wanted}
    idf = {term: math.log(1 + len(turns) / count) for term, count in frequency.items() if count}

    def weight(text: str) -> float:
        return sum(idf.get(term, 0.0) for term in wanted.intersection(terms_of(text)))

    need = min(policy.min_terms, len(wanted))
    matches = [{"turn": turn, "terms": tuple(sorted(matched)), "score": round(1000 * sum(idf[t] for t in matched))}
               for turn, matched in found if len(matched) >= need]
    if not matches:
        return empty
    matches.sort(key=lambda m: m["turn"]["id"])
    matches.sort(key=lambda m: m["turn"]["created_at"], reverse=True)
    matches.sort(key=lambda m: -m["score"])
    included, excluded, used = [], [], 0
    for match in matches:
        turn = match["turn"]
        about = {"turn_id": turn["id"], "conversation_id": turn["conversation_id"], "title": turn["title"],
                 "created_at": turn["created_at"], "provider": turn["provider"], "model": turn["model"],
                 "score": match["score"], "matched_terms": list(match["terms"]), "refs": list(turn["refs"])}
        if boundary == "cloud" and turn["restricted"]:
            excluded.append({**about, "reason": "sensitive_cloud"})
            continue
        message = clip(turn["message"], policy.max_message_chars)
        excerpt = _excerpt(turn["reply"], weight, policy)
        size = len(message) + len(excerpt)
        if len(included) >= policy.max_excerpts or used + size > policy.max_chars:
            excluded.append({**about, "reason": "budget_exceeded"})
            continue
        included.append({**about, "label": f"C{len(included) + 1}", "message": message, "excerpt": excerpt})
        used += size
    state = [[m["turn"]["id"], m["score"], m["turn"]["created_at"], bool(m["turn"]["restricted"])] for m in matches]
    fingerprint = hashlib.sha256(json.dumps(sorted(state), ensure_ascii=False,
                                            separators=(",", ":")).encode("utf-8")).hexdigest()
    return {**empty, "included": included, "excluded": excluded[:LISTED_EXCLUSIONS],
            "excluded_omitted": max(0, len(excluded) - LISTED_EXCLUSIONS), "matched": len(matches), "fingerprint": fingerprint,
            "budget": {**empty["budget"], "used_chars": used}}
