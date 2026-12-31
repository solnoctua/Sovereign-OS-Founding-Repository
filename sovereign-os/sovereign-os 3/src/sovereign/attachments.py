"""Files attached to a conversation (ADR-0025, PROPOSED): local text extraction and what of it one request carries.

A file becomes plain text on this computer. The original is never kept and never sent; only extracted text can enter a
request, as untrusted data in its own labelled block ([F1], [F2]...), shown in the exact preview and bound into the
token. It is never memory, evidence or authority.

PDF and Office files are parsed in a separate short-lived process with no environment (so no provider key), a time
limit and size limits, because a parser reading a hostile file is the likeliest thing here to misbehave. This file is
also that process: run as a script it reads one file on stdin and imports nothing from Sovereign.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
import re
import subprocess
import sys
import threading

VERSION = "sovereign.files.v0"
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILE_CHARS = 1_000_000          # code points kept from one file; the rest is cut and said so
MAX_FILES = 20                      # files one request may carry (this message's and earlier ones)
MAX_REQUEST_CHARS = 5_000_000       # code points of file text one request may hand to the compiler
MAX_NAME, MAX_NOTE = 200, 500
KINDS = ("text", "pdf", "docx", "xlsx", "pptx")
PARSE_SECONDS = 60
_MAX_UNZIPPED = 200 * 1024 * 1024
_MAX_ELEMENTS = 2_000_000           # XML elements held at once; markup weighs far more in memory than on disk
_PARSERS = threading.BoundedSemaphore(2)      # parser processes at once


class FileError(ValueError):
    """The file cannot be used. The message is fixed text and never quotes the file."""


@dataclass(frozen=True)
class FilePolicy:
    """How much file text one request sends. Changing any value must change `version`."""
    version: str = VERSION
    max_chars: int = 200_000         # code points of file text sent in one request
    max_chars_ollama: int = 40_000   # local models usually run with a small context window
    passage_chars: int = 2_000


POLICY = FilePolicy()

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f]")
_IMAGES = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"II*\x00", b"MM\x00*")


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL.sub("", text).encode("utf-8", "replace").decode("utf-8")


def clean_name(name: str) -> str:
    name = _CONTROL.sub("", name.replace("\\", "/").rsplit("/", 1)[-1].replace("\n", " ").replace("\t", " "))
    return name.encode("utf-8", "replace").decode("utf-8").strip()[:MAX_NAME] or "file"


def _plain(data: bytes) -> tuple[str, str]:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            return data.decode("utf-16"), ""
        except UnicodeDecodeError:
            raise FileError("This file is not readable text.") from None
    if b"\x00" in data:
        raise FileError("This file type cannot be read yet. Use PDF, Word, Excel, PowerPoint, text, CSV or code.")
    try:
        return data.decode("utf-8-sig"), ""
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace"), "Not UTF-8: read as Windows text, so some characters may be wrong."


def extract(name: str, data: bytes) -> dict:
    """One file as text, or FileError. Reads nothing but its arguments and writes nothing."""
    if not data:
        raise FileError("This file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise FileError(f"This file is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB.")
    if data.startswith(_IMAGES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or data[4:12] in (b"ftypheic", b"ftypheif", b"ftypavif"):
        raise FileError("Pictures cannot be read yet. Attach a document or text file.")
    if data.startswith(b"%PDF-") or data.startswith(b"PK\x03\x04"):
        kind, text, note = _parse_isolated(data)
    else:
        kind, (text, note) = "text", _plain(data)
    text = clean(text)
    if not text.strip():
        raise FileError("No text was found in this file. It may be a scan or contain only pictures.")
    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS]
        note = f"Only the first {MAX_FILE_CHARS:,} characters were kept. {note}".strip()
    return {"name": clean_name(name), "kind": kind, "text": text, "chars": len(text), "note": note[:MAX_NOTE]}


def _parse_isolated(data: bytes) -> tuple[str, str, str]:
    try:
        with _PARSERS:
            done = subprocess.run([sys.executable, "-I", __file__], input=data, capture_output=True, env={}, cwd="/",
                                  timeout=PARSE_SECONDS, check=False)
        out = json.loads(done.stdout) if done.returncode == 0 else {}
    except subprocess.TimeoutExpired:
        raise FileError("This file took too long to read.") from None
    except (OSError, ValueError):
        out = {}
    if isinstance(out.get("error"), str):
        raise FileError(out["error"])
    if out.get("kind") not in KINDS or not isinstance(out.get("text"), str):
        raise FileError("This file could not be read. It may be damaged.")
    return out["kind"], out["text"], out.get("note") or ""


# --- What one request sends ------------------------------------------------------------------------------------

def _cuts(text: str, size: int) -> list[tuple[int, int]]:
    """`text` as consecutive (start, end) passages of at most `size`, ending at a line or word break where one exists."""
    out, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for mark in ("\n", " "):
                at = text.rfind(mark, start + size // 2, end)
                if at > 0:
                    end = at + 1
                    break
        out.append((start, end))
        start = end
    return out


def _shares(lengths: list[int], budget: int) -> list[int]:
    """Split `budget` so short files travel whole and long ones share what is left equally."""
    shares, left = [0] * len(lengths), budget
    order = sorted(range(len(lengths)), key=lambda i: (lengths[i], i))
    for done, i in enumerate(order):
        shares[i] = min(lengths[i], left // (len(order) - done))
        left -= shares[i]
    return shares


def select(files: list[dict], score, quote, provider: str, policy: FilePolicy = POLICY) -> dict:
    """The part of each file this request carries. Deterministic and pure.

    Everything travels when it fits. Otherwise a long file sends its opening and the passages sharing most words with
    the message, in document order, with their positions; the preview and the model are both told it is partial.
    `score(text)` is the compiler's relevance and `quote` its marker quoting; the budget measures the quoted text."""
    budget = policy.max_chars_ollama if provider == "ollama" else policy.max_chars
    texts = [quote(f["text"]) for f in files]
    chosen = []
    for n, (file, text, share) in enumerate(zip(files, texts, _shares([len(t) for t in texts], budget)), 1):
        if len(text) <= share:
            ranges = [(0, len(text))]
        else:
            cuts = _cuts(text, policy.passage_chars)
            ranked = sorted(range(len(cuts)), key=lambda i: (i != 0, -score(text[cuts[i][0]:cuts[i][1]])[0], i))
            kept, used = [], 0
            for i in ranked:
                size = cuts[i][1] - cuts[i][0]
                if used + size <= share:
                    kept.append(i)
                    used += size
            ranges = []
            for i in sorted(kept):
                if ranges and ranges[-1][1] == cuts[i][0]:
                    ranges[-1] = (ranges[-1][0], cuts[i][1])
                else:
                    ranges.append(cuts[i])
        chosen.append({"label": f"F{file.get('number') or n}", "note": quote(file.get("note") or ""), "name": quote(file["name"]), "kind": file["kind"], "earlier": bool(file.get("earlier")),
                       "chars": len(text), "sent_chars": sum(b - a for a, b in ranges), "ranges": ranges,
                       "sha256": hashlib.sha256(file["text"].encode("utf-8")).hexdigest(),
                       "passages": [text[a:b] for a, b in ranges]})
    return {"policy_version": policy.version, "budget": budget, "files": chosen}


def payload(selection: dict) -> list[dict]:
    """The files as the model sees them: every value is a JSON string, so a file cannot pose as another block."""
    out = []
    for f in selection["files"]:
        whole = f["sent_chars"] == f["chars"]
        out.append({"label": f["label"], "name": f["name"], "type": f["kind"],
                    "attached": "earlier in this conversation" if f["earlier"] else "with this message",
                    "all_extracted_text_sent": whole,
                    **({"extraction_note": f["note"]} if f["note"] else {}),
                    **({"text": f["passages"][0]} if whole else
                       {"length_in_characters": f["chars"],
                        "passages": [{"characters": f"{a + 1}-{b}", "text": t} for (a, b), t in zip(f["ranges"], f["passages"])]})})
    return out


def describe(selection: dict) -> dict:
    """What the preview lists about the files. Their text is in the exact payload, not repeated here."""
    return {**{k: selection[k] for k in ("policy_version", "budget")},
            "files": [{k: f[k] for k in ("label", "name", "kind", "note", "earlier", "chars", "sent_chars")} for f in selection["files"]]}


# --- The isolated parser (runs as a script; standard library and pypdf only) -------------------------------------

def _pdf(data: bytes) -> tuple[str, str]:
    try:
        import pypdf
    except ImportError:
        raise FileError("Reading PDFs needs the pypdf package, which is not installed.") from None
    import logging
    logging.disable(logging.CRITICAL)
    reader = pypdf.PdfReader(io.BytesIO(data), strict=False)
    if reader.is_encrypted and not reader.decrypt(""):
        raise FileError("This PDF is protected by a password.")
    pages, empty, size = [], 0, 0
    for n, page in enumerate(reader.pages, 1):
        text = (page.extract_text() or "").strip()
        if not text:
            empty += 1
            continue
        pages.append(f"[Page {n}]\n{text}")
        size += len(text)
        if size > 2 * MAX_FILE_CHARS:
            break
    note = f"{empty} page{'s' if empty != 1 else ''} had no readable text (scans or pictures)." if empty and pages else ""
    return "\n\n".join(pages), note


def _office(data: bytes) -> tuple[str, str, str]:
    import posixpath
    import zipfile
    from xml.etree import ElementTree as ET
    archive = zipfile.ZipFile(io.BytesIO(data))
    names, budget = set(archive.namelist()), [_MAX_UNZIPPED]

    local = lambda node: node.tag.rsplit("}", 1)[-1]                       # noqa: E731

    class Enough(Exception):
        pass

    class Builder(ET.TreeBuilder):
        """Refuses declarations and too much markup, drops the second copy Word keeps of a text box, and hands each
        finished spreadsheet row to `row` and forgets it, so a sheet is never held whole."""
        def __init__(self, row=None):
            super().__init__()
            self.row, self.held = row, 0

        def doctype(self, *_):
            raise FileError("This file contains markup that is not allowed in Office files.")

        def start(self, tag, attrs):
            self.held += 1
            if self.held > _MAX_ELEMENTS:
                raise FileError("This file is too large once unpacked.")
            return super().start(tag, attrs)

        def end(self, tag):
            node, name = super().end(tag), tag.rsplit("}", 1)[-1]
            if name == "Fallback":
                node.clear()
            elif name == "row" and self.row:
                self.row(node)
                node.clear()
                self.held = 0
            return node

    def xml(name: str, row=None):
        with archive.open(name) as member:
            raw = member.read(budget[0] + 1)
        budget[0] -= len(raw)
        if budget[0] < 0:
            raise FileError("This file is too large once unpacked.")
        return ET.fromstring(raw, ET.XMLParser(target=Builder(row)))

    number = lambda name: int(re.search(r"(\d+)\.xml$", name).group(1))     # noqa: E731

    def words(node) -> str:                   # the visible text of one paragraph
        out = []
        for part in node.iter():
            tag = local(part)
            if tag == "t":
                out.append(part.text or "")
            elif tag == "tab":
                out.append("\t")
            elif tag in ("br", "cr"):
                out.append("\n")
        return "".join(out)

    def paragraphs(node):                     # not the ones inside another: `words` already reads those
        for child in node:
            if local(child) == "p":
                yield child
            else:
                yield from paragraphs(child)

    if "word/document.xml" in names:
        lines = []

        def walk(node):
            for child in node:
                tag = local(child)
                if tag == "p":
                    lines.append(words(child))
                elif tag == "tr":
                    lines.append("\t".join(" ".join(words(p) for p in paragraphs(cell))
                                           for cell in child if local(cell) == "tc"))
                else:
                    walk(child)
        walk(xml("word/document.xml"))
        for extra in ("word/footnotes.xml", "word/endnotes.xml"):
            if extra in names:
                lines.append("")
                walk(xml(extra))
        return "docx", "\n".join(lines), "Text and tables only: pictures, comments and formatting are not read."
    if "xl/workbook.xml" in names:
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(t.text or "" for t in item.iter() if local(t) == "t") for item in xml("xl/sharedStrings.xml")]
        targets = {r.get("Id"): r.get("Target", "") for r in xml("xl/_rels/workbook.xml.rels")}
        sheets, size = [], 0
        note = cells_only = "Cell values only: dates can appear as Excel day numbers; charts are not read."
        for sheet in (s for s in xml("xl/workbook.xml").iter() if local(s) == "sheet"):
            rel = next((v for k, v in sheet.attrib.items() if k.endswith("}id")), None)
            target = targets.get(rel, "")
            path = target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/" + target)
            if path not in names or size > 2 * MAX_FILE_CHARS:
                continue
            rows = [f"[Sheet: {sheet.get('name', '')}]"]

            def read(row):
                nonlocal size, note
                cells, at, held = [], 0, 0
                for cell in row:
                    ref, column = re.match(r"[A-Z]{1,3}", cell.get("r", "")), 0
                    for letter in ref.group(0) if ref else "":
                        column = column * 26 + ord(letter) - 64
                    at = min(column or at + 1, 16_384)
                    value = next((v.text or "" for v in cell if local(v) == "v"), "")
                    kind = cell.get("t")
                    if kind == "s":
                        value = shared[int(value)] if value.isdigit() and int(value) < len(shared) else ""
                    elif kind == "inlineStr":
                        value = "".join(t.text or "" for t in cell.iter() if local(t) == "t")
                    elif kind == "b":
                        value = "TRUE" if value == "1" else "FALSE"
                    if not value:                           # a blank cell takes room only when a value follows it
                        continue
                    cells += [""] * (at - 1 - len(cells))
                    cells.append(value.replace("\n", " ").replace("\t", " "))
                    held += len(value)                      # per cell: many cells can repeat one long shared text
                    if size + held > 2 * MAX_FILE_CHARS:
                        break
                rows.append("\t".join(cells))
                size += len(rows[-1]) + 1
                if size > 2 * MAX_FILE_CHARS:
                    note = "Only the first part of this workbook was read. " + cells_only
                    raise Enough

            try:
                xml(path, read)
            except Enough:
                pass
            sheets.append("\n".join(rows))
        return "xlsx", "\n\n".join(sheets), note
    slides = sorted((n for n in names if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=number)
    if slides:
        out = []
        for n, name in enumerate(slides, 1):
            out.append(f"[Slide {n}]\n" + "\n".join(words(p) for p in paragraphs(xml(name))))
        return "pptx", "\n\n".join(out), "Slide text only: pictures, charts and speaker notes are not read."
    raise FileError("This file type cannot be read yet. Use PDF, Word, Excel, PowerPoint, text, CSV or code.")


def _main() -> None:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (PARSE_SECONDS, PARSE_SECONDS))
        if sys.platform == "linux":          # macOS does not enforce an address-space limit
            resource.setrlimit(resource.RLIMIT_AS, (2 * 1024 ** 3, 2 * 1024 ** 3))
    except (ImportError, ValueError, OSError):
        pass
    data = sys.stdin.buffer.read()
    try:
        if data.startswith(b"%PDF-"):
            kind, (text, note) = "pdf", _pdf(data)
        else:
            kind, text, note = _office(data)
        out = {"kind": kind, "text": clean(text)[:2 * MAX_FILE_CHARS], "note": note}
    except FileError as exc:
        out = {"error": str(exc)}
    except Exception:                        # any parser failure: one fixed message, never the parser's own words
        out = {"error": "This file could not be read. It may be damaged."}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    _main()
