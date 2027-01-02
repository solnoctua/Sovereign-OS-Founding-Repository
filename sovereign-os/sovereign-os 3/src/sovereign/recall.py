"""Conversation recall (ADR-0015 and ADR-0022, PROPOSED): excerpts of earlier saved conversations for one new message.

retrieval ≠ authority ≠ disclosure ≠ inference still holds. A recalled excerpt is a record of what was discussed,
never approved memory and never evidence: it has its own role, its own labels ([C1], [C2]...) and its own policy
version. Every selection is computed from the saved turns that exist now, so deleting a conversation or forgetting what
a turn used removes it from recall.

Pure and deterministic: `select` receives the turns the vault read in one snapshot, and optionally how close in meaning
each part of them is to the message (computed on this device, `embedding.RecallIndex`), and decides. Relevance is two
signals: shared words (the Context Compiler's own terms, weighted by how rare a term is across the saved turns, so a
name counts for more than a word every conversation uses) and meaning (so a question that shares no word with the
earlier research can still find it). Without the second signal it is keyword recall, and the result says so.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import re
from typing import Callable, Iterable, Mapping, Sequence

VERSION = "sovereign.recall.v1"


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
    # Meaning: cosine similarity of the message to the closest part of an exchange, for the pinned model (ADR-0022 §4).
    # Calibrated on dev.json and tune2.json in evaluation/retrieval/conversations; another model needs its own values.
    min_similarity: float = 0.30     # an exchange that shares too few words is a match from here
    near_best: float = 0.7           # ...and only when at least this fraction as close as the closest exchange
    word_similarity: float = 0.15    # an exchange that shares words but is further than this is about something else
    min_word_share: float = 0.5      # ...and one that is not near needs this share of the message's words (by rarity)
    word_weight: float = 0.25        # what sharing every (rarity-weighted) word of the message adds to similarity


POLICY = RecallPolicy()

# How an exchange is cut for the meaning signal. Stored vectors are only valid for the cut that made them, so a change
# here must change CHUNKING, which is part of the index version.
CHUNKING = "c1"
CHUNK_CHARS = 800        # a longer paragraph or message is cut into windows of about this size
MAX_CHUNKS = 128         # parts of one exchange that have a vector; beyond that it is found by its words only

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


def windows(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """`text` in consecutive windows of at most `size` code points, cut at a space where one is near."""
    text, out = text.strip(), []
    while len(text) > size:
        space = text.rfind(" ", size // 2, size)
        cut = space if space > 0 else size
        out.append(text[:cut])
        text = text[cut:].strip()
    return out + [text] if text else out


def chunks(message: str, reply: str) -> list[tuple[int, str]]:
    """The parts of an exchange that get a vector: (-1, text) for the person's message, (n, text) for passage n."""
    out = [(-1, w) for w in windows(message)]
    out += [(n, w) for n, part in enumerate(passages(reply, POLICY.passage_chars)) for w in windows(part)]
    return out[:MAX_CHUNKS]


def _excerpt(reply: str, weigh: Callable[[int, str], float], policy: RecallPolicy) -> str:
    """The best-matching passages of a reply, in their original order, within the per-exchange budget."""
    parts = passages(reply, policy.passage_chars)
    weights = [weigh(n, part) for n, part in enumerate(parts)]
    order = sorted(range(len(parts)), key=lambda n: (-weights[n], n))
    chosen, used = [], 0
    for n in order:
        if weights[n] <= 0:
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
           boundary: str, policy: RecallPolicy = POLICY,
           meaning: Mapping[str, Sequence[float]] | None = None) -> dict:
    """Choose the excerpts for one message.

    `turns` are saved exchanges from other conversations (see `Vault.recall_turns`), each with `restricted`: True
    when the exchange was compiled with a vault item that is now sensitive or cannot be verified, so its text may not
    leave the device. `meaning` gives, for every turn, the similarity of the message to each of its `chunks`; None means
    that signal is unavailable and only words count. Returns included excerpts (ranked, labelled C1...), the matching
    exchanges left out with a reason (`sensitive_cloud` or `budget_exceeded`), the number of matches and a fingerprint
    of every match, including those below the cutoff, so an approval also binds what the budget hid."""
    wanted = frozenset(question_terms)
    empty = {"policy_version": policy.version, "search": "words" if meaning is None else "words_and_meaning",
             "included": [], "excluded": [], "excluded_omitted": 0, "matched": 0, "scanned": len(turns), "fingerprint": None,
             "budget": {"max_excerpts": policy.max_excerpts, "max_chars": policy.max_chars, "used_chars": 0}}
    if not turns or not (wanted or meaning):
        return empty
    found = [(turn, wanted.intersection(terms_of(turn["message"] + "\n" + turn["reply"]))) for turn in turns]
    frequency = {term: sum(term in matched for _, matched in found) for term in wanted}
    idf = {term: math.log(1 + len(turns) / count) for term, count in frequency.items() if count}
    # A word no saved exchange contains still counts in what the message asks about: as rare as a word can be.
    total = sum(sorted(idf.get(term, math.log(1 + len(turns))) for term in wanted))

    def shared(terms: Iterable[str]) -> float:
        """The share, from 0 to 1, of the message's words (weighted by rarity) that `terms` holds."""
        return sum(sorted(idf.get(term, 0.0) for term in terms)) / total if total else 0.0

    closest = {} if meaning is None else {t["id"]: round(max(meaning[t["id"]], default=0.0), 3) for t in turns}
    # The closest exchange that may be quoted here: one that may not leave the device must not crowd out one that may.
    best = max((closest[t["id"]] for t in turns if boundary != "cloud" or not t["restricted"]), default=0.0) if closest else 0.0
    bar = max(policy.min_similarity, policy.near_best * best)
    need = max(1, min(policy.min_terms, len(wanted)))
    matches = []
    for turn, matched in found:
        near = closest.get(turn["id"])
        by_words = len(matched) >= need and (near is None or (near >= policy.word_similarity
                                                              and shared(matched) >= policy.min_word_share))
        by_meaning = near is not None and near >= bar
        if by_words or by_meaning:
            matches.append({"turn": turn, "terms": tuple(sorted(matched)), "similarity": near,
                            "via": "words_and_meaning" if by_words and by_meaning else "words" if by_words else "meaning",
                            "score": round(1000 * (policy.word_weight * shared(matched) + (near or 0.0)))})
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
                 "score": match["score"], "matched_terms": list(match["terms"]), "similarity": match["similarity"],
                 "via": match["via"], "outdated": bool(turn.get("outdated"))}
        if boundary == "cloud" and turn["restricted"]:
            excluded.append({**about, "reason": "sensitive_cloud"})
            continue
        near_passage: dict[int, float] = {}
        if meaning is not None:
            for (n, _), value in zip(chunks(turn["message"], turn["reply"]), meaning[turn["id"]]):
                near_passage[n] = max(near_passage.get(n, 0.0), value)

        def weigh(n: int, text: str) -> float:
            value = near_passage.get(n, 0.0)
            return (policy.word_weight * shared(wanted.intersection(terms_of(text)))
                    + (value if value >= policy.word_similarity else 0.0))
        message = clip(turn["message"], policy.max_message_chars)
        excerpt = _excerpt(turn["reply"], weigh, policy)
        size = len(message) + len(excerpt)
        if len(included) >= policy.max_excerpts or used + size > policy.max_chars:
            excluded.append({**about, "reason": "budget_exceeded"})
            continue
        included.append({**about, "label": f"C{len(included) + 1}", "message": message, "excerpt": excerpt})
        used += size
    state = [[m["turn"]["id"], m["score"], m["turn"]["created_at"], bool(m["turn"]["restricted"]), *([True] if m["turn"].get("outdated") else [])] for m in matches]
    fingerprint = hashlib.sha256(json.dumps(sorted(state), ensure_ascii=False,
                                            separators=(",", ":")).encode("utf-8")).hexdigest()
    return {**empty, "included": included, "excluded": excluded[:LISTED_EXCLUSIONS],
            "excluded_omitted": max(0, len(excluded) - LISTED_EXCLUSIONS), "matched": len(matches), "fingerprint": fingerprint,
            "budget": {**empty["budget"], "used_chars": used}}
