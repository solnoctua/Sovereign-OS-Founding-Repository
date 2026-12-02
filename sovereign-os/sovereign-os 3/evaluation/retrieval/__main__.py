"""Run Benchmark 0003 on its built-in corpus, or explicit external synthetic evaluation inputs."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sqlite3
import sys

from .harness import HERE, Inputs, evaluate, number, report, to_json


def output_directory(path: Path, check: bool) -> Path:
    """External reports never overwrite a destination or write inside a Git checkout.

    This prevents accidental output reuse, not a malicious same-user filesystem race or sync discovery.
    No input-derived path is used. --check only reads an existing, non-symlink destination.
    """
    path = Path(os.path.abspath(path))
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("Output path must not contain symlinks.")
    parent = path.parent.resolve(strict=True)
    if any((p / ".git").exists() for p in (path, parent, *parent.parents)):
        raise ValueError("External output must be outside a Git working tree.")
    if check:
        if not path.is_dir():
            raise ValueError("--check requires an existing output directory.")
        for name in ("results.json", "report.md"):
            if (path / name).is_symlink() or not (path / name).is_file():
                raise ValueError("--check requires regular, non-symlink artifacts.")
    elif path.exists():
        raise ValueError("External output must be a new directory; no overwrite is allowed.")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.retrieval", description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="verify artifacts without writing; default checks the committed results")
    parser.add_argument("--corpus", type=Path, help="explicit external corpus JSON (synthetic evaluation only)")
    parser.add_argument("--queries", type=Path, help="explicit frozen query/oracle JSON; never ingested as records")
    parser.add_argument("--aliases", type=Path, help="explicit frozen alias JSON; use groups: [] for no aliases")
    parser.add_argument("--output-dir", type=Path,
                        help="new directory outside Git for external results.json/report.md; may contain question text")
    args = parser.parse_args(argv)
    paths = (args.corpus, args.queries, args.aliases, args.output_dir)
    external = any(p is not None for p in paths)
    if external and not all(p is not None for p in paths):
        parser.error("External runs require --corpus, --queries, --aliases and --output-dir together.")
    try:
        destination = output_directory(args.output_dir, args.check) if external else HERE
        inputs = Inputs.read(args.corpus, args.queries, args.aliases) if external else None
        results = evaluate(inputs)
        outputs = {destination / "results.json": to_json(results), destination / "report.md": report(results)}
        if args.check:
            stale = [path.name for path, text in outputs.items()
                     if not path.exists() or path.read_text("utf-8") != text]
            if stale:
                print(f"Stale: {', '.join(stale)}.", file=sys.stderr)
                return 1
        else:
            if external:
                # Exclusive creation: existing destinations (including dangling symlinks) are never reused.
                destination.mkdir(mode=0o700)
                for path, text in outputs.items():
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as stream:
                        stream.write(text)
            else:
                for path, text in outputs.items():
                    path.write_text(text, "utf-8")
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError, sqlite3.Error, RuntimeError) as exc:
        if not external:
            raise
        # Ground-truth IDs and parser errors can carry user content. Do not echo them into terminal logs.
        print(f"External evaluation failed ({type(exc).__name__}). Check input schema, bounds and output location; "
              "no input was changed. A failed write may leave a partial output directory.", file=sys.stderr)
        return 2
    for name, r in results["retrievers"].items():
        s = r["summary"]
        print(f"{name:30} R@10 {number(s['recall_at']['10'])}  MRR {number(s['mrr'])}  "
              f"governed local {s['local']['governed_recall_items']:>7}  cloud {s['cloud']['governed_recall_items']:>7}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
