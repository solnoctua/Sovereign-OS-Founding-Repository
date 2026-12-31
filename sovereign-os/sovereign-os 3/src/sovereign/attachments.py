"""Files attached to a conversation (ADR-0025, PROPOSED): local text extraction and what of it one request carries.

A file becomes plain text on this computer, and each PDF page (or picture) also becomes one fresh JPEG, because text
extraction destroys equations, figures and scans. The original is never kept and never sent; only that text and those
page pictures can enter a request, as untrusted data under the file's label ([F1], [F2]...), shown in the exact preview
and bound into the token. A file is never memory, evidence or authority.

PDF and Office files are parsed in a separate short-lived process with no environment (so no provider key), a time
limit and size limits, because a parser reading a hostile file is the likeliest thing here to misbehave. This file is
also that process: run as a script it reads one file on stdin and imports nothing from Sovereign.
"""
from __future__ import annotations

from dataclasses import dataclass
import base64
import hashlib
import io
import json
import re
import subprocess
import sys
import threading

VERSION = "sovereign.files.v1"
MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_FILE_CHARS = 1_000_000          # code points kept from one file; the rest is cut and said so
MAX_FILES = 20                      # files one request may carry (this message's and earlier ones)
MAX_REQUEST_CHARS = 5_000_000       # code points of file text one request may hand to the compiler
MAX_NAME, MAX_NOTE = 200, 500
KINDS = ("text", "pdf", "docx", "xlsx", "pptx", "image")
MAX_PAGES = 40                      # pages of one PDF kept as pictures; further ones are text only
MAX_PAGE_BYTES = 1_500_000          # one page picture
MAX_REQUEST_PAGES = 200             # page pictures one request may hand to the compiler
PAGE_PIXELS = 1_568                 # longest side of a page picture, the size vision models read without shrinking
RENDER_SECONDS = 30                 # after this the remaining pages of a PDF stay text only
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
    max_pages: int = 20              # page pictures sent in one request, to routes that can see
    max_page_bytes: int = 20_000_000 # and their total size


POLICY = FilePolicy()
# Routes whose models read pictures. Elsewhere only the text is sent, and the preview and the model are told so.
VISION = frozenset({"anthropic", "openai", "claude-subscription", "chatgpt-subscription"})

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\x80-\x9f]")
_IMAGES = (b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"BM", b"II*\x00", b"MM\x00*")


def clean(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return _CONTROL.sub("", text).encode("utf-8", "replace").decode("utf-8")


def clean_name(name: str) -> str:
    # Direction marks go too: one can make "invgnp.txt" read as another kind of file.
    name = re.sub("[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]", "", name)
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
    if data[4:8] == b"ftyp" and data[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"mif1", b"msf1", b"heif"):
        raise FileError("iPhone HEIC photos cannot be read yet. Save it as JPEG or PNG first.")
    if data.startswith(_IMAGES) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP") or data[4:12] == b"ftypavif":
        kind, text, note, pages = _parse_isolated(data)
    elif data.startswith(b"%PDF-") or data.startswith(b"PK\x03\x04"):
        kind, text, note, pages = _parse_isolated(data)
    else:
        kind, (text, note), pages = "text", _plain(data), []
    text = clean(text)
    if not text.strip() and pages:
        text = "[Picture only: no text was read from it.]"
    if not text.strip():
        raise FileError("No text was found in this file. It may be a scan or contain only pictures.")
    if len(text) > MAX_FILE_CHARS:
        text = text[:MAX_FILE_CHARS]
        note = f"Only the first {MAX_FILE_CHARS:,} characters were kept. {note}".strip()
    return {"name": clean_name(name), "kind": kind, "text": text, "chars": len(text), "note": note[:MAX_NOTE], "pages": pages}


def _run(data: bytes, task: str, seconds: int) -> tuple[bytes, bool]:
    """The parser process's output and whether it finished. What it wrote before a failure is kept for the caller."""
    try:
        with _PARSERS:
            done = subprocess.run([sys.executable, "-I", __file__, task], input=data, capture_output=True, env={}, cwd="/",
                                  timeout=seconds, check=False)
        return done.stdout, done.returncode == 0
    except subprocess.TimeoutExpired as exc:
        if task == "read":
            raise FileError("This file took too long to read.") from None
        return exc.stdout or b"", False
    except OSError:
        return b"", False


def _parse_isolated(data: bytes) -> tuple[str, str, str, list]:
    raw, finished = _run(data, "read", PARSE_SECONDS)
    try:
        out = json.loads(raw) if finished else {}
    except ValueError:
        out = {}
    if isinstance(out.get("error"), str):
        raise FileError(out["error"])
    if out.get("kind") not in KINDS or not isinstance(out.get("text"), str):
        raise FileError("This file could not be read. It may be damaged.")
    pages, notes = out.get("pages") or [], [out.get("note") or ""]
    if out["kind"] == "pdf":            # drawn separately, one line per page: a page that cannot be drawn costs no text
        raw, _ = _run(data, "draw", RENDER_SECONDS)
        pages = [json.loads(line) for line in raw.split(b"\n")[:-1]]
        if len(pages) < out["count"]:
            notes.append(f"Only the first {len(pages)} of {out['count']} pages were kept as pictures; the others are text only."
                         if pages else "Its pages could not be drawn as pictures, so it is text only.")
    return out["kind"], out["text"], " ".join(filter(None, notes)), pages


def picture(data: str) -> bytes | None:
    """The bytes of one page picture as the open tab holds it, or None when it is not a bounded base64 JPEG."""
    try:
        raw = base64.b64decode(data, validate=True)
    except ValueError:
        return None
    return raw if raw.startswith(b"\xff\xd8\xff") and len(raw) <= MAX_PAGE_BYTES else None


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


def _page_text(text: str) -> dict[int, str]:
    parts = re.split(r"(?m)^\[Page (\d{1,6})\]\n", text)
    out, last = {}, 0
    for n, body in zip(map(int, parts[1::2]), parts[2::2]):
        if n > last:                         # a page's own text can hold such a line too; real ones only rise
            out[n], last = body, n
    return out


def _pages(files: list[dict], score, policy: FilePolicy) -> list[list[dict]]:
    """The page pictures this request carries, per file: all when they fit, else each file's first page and those
    sharing most words with the message."""
    wanted, room = [], policy.max_page_bytes
    for file, share in zip(files, _shares([len(f.get("pages") or []) for f in files], policy.max_pages)):
        held, texts = file.get("pages") or [], _page_text(file["text"])
        wanted.append(sorted(range(len(held)), key=lambda i: (i != 0, -score(texts.get(held[i]["page"], ""))[0], i))[:share])
    kept = [set() for _ in files]
    for turn in range(policy.max_pages):     # each file's first choice, then each one's second...: none is starved
        for n, (file, order) in enumerate(zip(files, wanted)):
            if turn < len(order) and (size := len(file["pages"][order[turn]]["data"])) <= room:
                room -= size
                kept[n].add(order[turn])
    return [[file["pages"][i] for i in sorted(chosen)] for file, chosen in zip(files, kept)]


def select(files: list[dict], score, quote, provider: str, policy: FilePolicy = POLICY, vision: bool = False) -> dict:
    """The part of each file this request carries. Deterministic and pure.

    Everything travels when it fits. Otherwise a long file sends its opening and the passages sharing most words with
    the message, in document order, with their positions; the preview and the model are both told it is partial.
    `score(text)` is the compiler's relevance and `quote` its marker quoting; the budget measures the quoted text."""
    budget = policy.max_chars_ollama if provider == "ollama" else policy.max_chars
    texts = [quote(f["text"]) for f in files]
    chosen, pictures = [], _pages(files, score, policy) if vision else [[] for _ in files]
    for n, (file, text, share, seen) in enumerate(zip(files, texts, _shares([len(t) for t in texts], budget), pictures), 1):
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
                       "passages": [text[a:b] for a, b in ranges], "held_pages": len(file.get("pages") or []), "pictures": seen,
                       "pages": [{"page": p["page"], "bytes": len(p["data"]) * 3 // 4,
                                  "sha256": hashlib.sha256(p["data"].encode("ascii")).hexdigest()} for p in seen]})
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
                    **({"pages_sent_as_pictures": [p["page"] for p in f["pages"]], "pages_held_as_pictures": f["held_pages"]}
                       if f["held_pages"] else {}),
                    **({"text": f["passages"][0]} if whole else
                       {"length_in_characters": f["chars"],
                        "passages": [{"characters": f"{a + 1}-{b}", "text": t} for (a, b), t in zip(f["ranges"], f["passages"])]})})
    return out


def images(selection: dict) -> list[dict]:
    """The page pictures that follow the text of the latest message, in order."""
    return [{"label": f["label"], "page": p["page"], "data": p["data"]} for f in selection["files"] for p in f["pictures"]]


def describe(selection: dict) -> dict:
    """What the preview lists about the files. Their text is in the exact payload, not repeated here."""
    return {**{k: selection[k] for k in ("policy_version", "budget")},
            "files": [{k: f[k] for k in ("label", "name", "kind", "note", "earlier", "chars", "sent_chars", "held_pages", "pages")} for f in selection["files"]]}


# --- The isolated parser (runs as a script; standard library, pypdfium2 and Pillow only) -------------------------------------

def _open_pdf(data: bytes):
    try:
        import PIL  # noqa: F401
        import pypdfium2 as pdfium
    except ImportError:
        raise FileError("Reading PDFs needs the pypdfium2 and Pillow packages, which are not installed.") from None
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        if "password" in str(exc).lower():
            raise FileError("This PDF is protected by a password.") from None
        raise
    document.init_forms()                    # without this, what was filled into a form is not drawn
    return document


def _pdf(data: bytes) -> tuple[str, str, int]:
    document = _open_pdf(data)
    texts, empty, size = [], 0, 0
    for n in range(1, len(document) + 1):
        page = document[n - 1]
        text = (page.get_textpage().get_text_range() or "").strip()
        page.close()
        if text:
            texts.append(f"[Page {n}]\n{text}")
            size += len(text)
            if size > 2 * MAX_FILE_CHARS:
                break
        else:
            empty += 1
    note = f"{empty} page{'s' if empty != 1 else ''} had no readable text (scans or pictures)." if empty else ""
    return "\n\n".join(texts), note, len(document)


def _draw(data: bytes) -> None:
    document = _open_pdf(data)
    for n in range(1, min(len(document), MAX_PAGES) + 1):
        page = document[n - 1]
        image = page.render(scale=PAGE_PIXELS / max(*page.get_size(), 1)).to_pil()
        page.close()
        sys.stdout.write(json.dumps({"page": n, "data": _jpeg(image)}) + "\n")
        sys.stdout.flush()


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
    if slides and {"ppt/presentation.xml", "ppt/_rels/presentation.xml.rels"} <= set(names):
        # File numbers say when a slide was made; the presentation says where it is shown.
        targets = {r.get("Id"): r.get("Target", "") for r in xml("ppt/_rels/presentation.xml.rels")}
        shown = [targets.get(next((v for k, v in s.attrib.items() if k.endswith("}id")), None), "")
                 for s in xml("ppt/presentation.xml").iter() if local(s) == "sldId"]
        shown = [t.lstrip("/") if t.startswith("/") else posixpath.normpath("ppt/" + t) for t in shown]
        slides = [n for n in dict.fromkeys(shown) if n in slides] or slides
    if slides:
        out = []
        for n, name in enumerate(slides, 1):
            out.append(f"[Slide {n}]\n" + "\n".join(words(p) for p in paragraphs(xml(name))))
        return "pptx", "\n\n".join(out), "Slide text only: pictures, charts and speaker notes are not read."
    raise FileError("This file type cannot be read yet. Use PDF, Word, Excel, PowerPoint, text, CSV or code.")


def _jpeg(image) -> str:
    """One bounded picture without the original's metadata (a photo's can hold where it was taken)."""
    from PIL import Image
    if image.mode in ("I;16", "I;16L", "I;16B", "I", "F"):      # more than 8 bits: scale to the range used, never clip
        image = image.convert("F")
        low, high = image.getextrema()
        image = image.point(lambda v: v * (255 / (high - low or 1)) - low * (255 / (high - low or 1))).convert("L")
    elif image.mode in ("RGBA", "LA", "P", "PA", "RGBa", "La"):
        image = image.convert("RGBA")
        image = Image.alpha_composite(Image.new("RGBA", image.size, "white"), image).convert("RGB")
    elif image.mode in ("1", "L"):
        image = image.convert("L")
    else:
        image = image.convert("RGB")
    image.thumbnail((PAGE_PIXELS, PAGE_PIXELS))                 # after the conversion, so thin lines are blended, not dropped
    image.info = {}                                             # a comment here would be written into the new file
    for quality in (82, 60, 35):
        out = io.BytesIO()
        image.save(out, "JPEG", quality=quality, optimize=True)
        if out.tell() <= MAX_PAGE_BYTES:
            return base64.b64encode(out.getvalue()).decode("ascii")
    raise FileError("This picture is too detailed to attach.")


def _image(data: bytes) -> tuple[str, str, list]:
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise FileError("Reading pictures needs the Pillow package, which is not installed.") from None
    pages, note = [], ""
    with Image.open(io.BytesIO(data), formats=("PNG", "JPEG", "GIF", "BMP", "TIFF", "WEBP", "AVIF")) as image:
        frames = getattr(image, "n_frames", 1)
        kept = min(frames, MAX_PAGES) if image.format == "TIFF" else 1       # a scan's pages; an animation's first picture
        for n in range(kept):
            if n:
                image.seek(n)
            if image.width * image.height > 80_000_000:
                raise FileError("This picture has too many pixels.")
            pages.append({"page": n + 1, "data": _jpeg(ImageOps.exif_transpose(image))})
        if kept < frames:
            note = f"Only the first {kept} of {frames} pictures in this file {'was' if kept == 1 else 'were'} read."
    return "", note, pages


def _main() -> None:
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (PARSE_SECONDS, PARSE_SECONDS))
        if sys.platform == "linux":          # macOS does not enforce an address-space limit
            resource.setrlimit(resource.RLIMIT_AS, (2 * 1024 ** 3, 2 * 1024 ** 3))
    except (ImportError, ValueError, OSError):
        pass
    data = sys.stdin.buffer.read()
    if sys.argv[1:] == ["draw"]:
        try:
            _draw(data)
        except Exception:                    # the pages already written are kept
            sys.exit(1)
        return
    try:
        pages, count = [], 0
        if data.startswith(b"%PDF-"):
            kind, (text, note, count) = "pdf", _pdf(data)
        elif data.startswith(b"PK\x03\x04"):
            kind, text, note = _office(data)
        else:
            kind, (text, note, pages) = "image", _image(data)
        out = {"kind": kind, "text": clean(text)[:2 * MAX_FILE_CHARS], "note": note, "pages": pages, "count": count}
    except FileError as exc:
        out = {"error": str(exc)}
    except Exception:                        # any parser failure: one fixed message, never the parser's own words
        out = {"error": "This file could not be read. It may be damaged."}
    sys.stdout.write(json.dumps(out))


if __name__ == "__main__":
    _main()
