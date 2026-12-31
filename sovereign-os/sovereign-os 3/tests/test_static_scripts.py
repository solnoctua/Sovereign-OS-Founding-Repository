"""The scripts of a page share one global scope: a name two of them declare stops the second from running at all."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

STATIC = Path(__file__).parents[1] / "src" / "sovereign" / "static"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to parse the scripts")
@pytest.mark.parametrize("page", ["index.html", "playground.html"])
def test_no_two_scripts_of_a_page_declare_the_same_name(page, tmp_path):
    names = [{"ui.js": "app.js"}.get(n, n) for n in re.findall(r'<script[^>]*src="/(?:assets/)?([\w.-]+)"', (STATIC / page).read_text("utf-8"))]
    assert len(names) > 1
    joined = tmp_path / "page.js"
    joined.write_text("\n;".join((STATIC / n).read_text("utf-8") for n in names), "utf-8")
    parsed = subprocess.run(["node", "--check", joined], capture_output=True, text=True)
    assert parsed.returncode == 0, parsed.stderr[-300:]


def test_every_style_block_and_comment_closes():
    for sheet in STATIC.glob("*.css"):
        text = re.sub(r"/\*.*?\*/", "", sheet.read_text("utf-8"), flags=re.S)
        assert text.count("{") == text.count("}") and "/*" not in text, sheet.name
