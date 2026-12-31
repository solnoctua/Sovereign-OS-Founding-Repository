"""Score conversation recall with words only, and with words and meaning, on a frozen set of made-up conversations.

    SOVEREIGN_RECALL_MODEL=/path/to/recall-model python -m evaluation.retrieval.conversations [set.json ...] [-v]

It runs the production decision (`recall.select`, its budgets included) over every exchange of the set. An exchange the
set marks `acceptable` counts neither as found nor as noise. `dev.json` and `tune2.json` are what the thresholds were tuned on, so only
`heldout.json`, written by an independent author and not read before the thresholds were frozen, says how recall does.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

from sovereign import context, embedding, recall

HERE = Path(__file__).resolve().parent


def turns_of(data: dict) -> list[dict]:
    return [{**x, "provider": "anthropic", "model": "m", "created_at": f"2026-12-01T{n // 60:02}:{n % 60:02}:00+00:00",
             "restricted": False, "refs": []} for n, x in enumerate(data["exchanges"])]


def with_vectors(turns: list[dict], embedder) -> list[dict]:
    return [{**t, "vectors": embedder.embed([c for _, c in recall.chunks(t["message"], t["reply"])]).tobytes()}
            for t in turns]


def score(data: dict, measure=None, policy: recall.RecallPolicy = recall.POLICY) -> dict:
    """Per kind of question: expected exchanges quoted, exchanges quoted that are noise, and questions with any noise."""
    turns = data.get("turns") or turns_of(data)
    kinds: dict[str, dict] = {}
    details = []
    for q in data["queries"]:
        meaning = measure(q["question"], turns) if measure else None
        found = recall.select(context.terms_of(q["question"]), turns, context.terms_of, "cloud", policy, meaning)
        got = [r["turn_id"] for r in found["included"]]
        noise = [i for i in got if i not in q["expected"] and i not in q["acceptable"]]
        k = kinds.setdefault(q["kind"], {"questions": 0, "expected": 0, "found": 0, "quoted": 0, "noise": 0,
                                         "questions_with_noise": 0, "best_first": 0})
        k["questions"] += 1
        k["expected"] += len(q["expected"])
        k["found"] += sum(i in got for i in q["expected"])
        k["quoted"] += len(got)
        k["noise"] += len(noise)
        k["questions_with_noise"] += bool(noise)
        k["best_first"] += bool(got and got[0] in q["expected"])
        details.append({"id": q["id"], "kind": q["kind"], "missed": [i for i in q["expected"] if i not in got],
                        "noise": noise})
    return {"kinds": kinds, "details": details}


def main(argv: list[str]) -> int:
    embedder = embedding.load()
    if embedder is None:
        print("The recall model is not installed: set SOVEREIGN_RECALL_MODEL (scripts/recall_model.py installs it).")
        return 1
    index = embedding.RecallIndex(None)
    paths = [Path(a) for a in argv if a != "-v"] or [HERE / f"{name}.json" for name in ("dev", "tune2", "heldout")]
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["turns"] = with_vectors(turns_of(data), embedder)
        for name, measure in (("words only", None), ("words and meaning", index.measure)):
            result = score(data, measure)
            print(f"\n{path.name}: {name}")
            for kind, k in result["kinds"].items():
                hit = (f"found {k['found']:2}/{k['expected']:2}   right one first {k['best_first']:2}/{k['questions']:2}"
                       if k["expected"] else f"nothing to find in {k['questions']} questions")
                print(f"  {kind:12} {hit:42} noise {k['noise']:2} in {k['questions_with_noise']} questions")
            if "-v" in argv:
                for d in result["details"]:
                    if d["missed"] or d["noise"]:
                        print("   ", d)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
