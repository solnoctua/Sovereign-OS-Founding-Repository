#!/usr/bin/env python3
"""Fail CI if a browser module was absent or skipped despite a green pytest exit."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

REQUIRED = frozenset({"test_chat_ui", "test_operational_ui", "test_generative_ui", "test_visual_workspace",
                      "test_files_and_web"})


def verify(path: Path) -> dict[str, int]:
    root = ET.parse(path).getroot()
    counts = dict.fromkeys(REQUIRED, 0)
    for case in root.iter("testcase"):
        parts = case.get("classname", "").split(".")
        module = next((part for part in parts if part in REQUIRED), None)
        # Pytest importorskip reports the file as name rather than classname.
        name = case.get("name", "")
        if module is None and name.endswith(".py"):
            stem = Path(name).stem
            module = stem if stem in REQUIRED else None
        if module is not None:
            if any(case.find(tag) is not None for tag in ("skipped", "failure", "error")):
                raise ValueError("Browser evidence contains skipped or unsuccessful tests.")
            counts[module] += 1
    if not all(counts.values()):
        raise ValueError("Browser evidence is missing a required executed module.")
    return counts


if __name__ == "__main__":
    try:
        counts = verify(Path(sys.argv[1]))
    except (IndexError, OSError, ET.ParseError, ValueError):
        raise SystemExit("Browser evidence incomplete: every required browser suite must execute without skips.") from None
    print(f"Browser evidence verified: {sum(counts.values())} executed tests across {len(counts)} modules.")
