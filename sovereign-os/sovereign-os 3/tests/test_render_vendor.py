"""Reviewed local dependency set: changes require an intentional manifest update and review."""
import hashlib
import json
from pathlib import Path


def test_vendored_assets_match_complete_manifest():
    vendor = Path(__file__).parents[1] / "src/sovereign/static/vendor"
    manifest = json.loads((vendor / "manifest.json").read_text())
    hashes = manifest["files"]
    actual = {str(p.relative_to(vendor)) for p in vendor.rglob("*") if p.is_file() and p.name != "manifest.json"}
    assert set(hashes) == actual
    for path, digest in hashes.items():
        assert hashlib.sha256((vendor / path).read_bytes()).hexdigest() == digest, path
    assert {p["name"] for p in manifest["packages"]} == {
        "markdown-it", "markdown-it-texmath", "katex", "@highlightjs/cdn-assets"}
