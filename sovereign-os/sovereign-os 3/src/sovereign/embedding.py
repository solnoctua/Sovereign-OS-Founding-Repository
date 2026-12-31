"""Local text embeddings for conversation recall (ADR-0022, PROPOSED).

A small open model (all-MiniLM-L6-v2, Apache-2.0) turns a text into 384 numbers that place texts about related things
near each other. It runs inside this process on the CPU. Nothing here opens a connection, downloads anything or falls
back to a service: without the model files or the runtime, `load` returns None and recall stays keyword-only, and says so.
The files are installed by `scripts/recall_model.py` and are refused unless they are byte for byte the pinned ones.
"""
from __future__ import annotations

import atexit
import hashlib
import os
from pathlib import Path
import threading
import unicodedata

from . import recall

MODEL = "all-MiniLM-L6-v2"
DIMENSIONS = 384
MAX_TOKENS = 256        # the length the model was trained for; longer text is chunked before it gets here
FILES = {"model.onnx": "4f148ba8ae9c2c7fbee4af2b132db8d06c6a6545b47fc83bbb98c3d22b8393e6",
         "vocab.txt": "07eced375cec144d27c900241f3e339478dec958f92fddbc551f295c992038a3"}
ENV = "SOVEREIGN_RECALL_MODEL"      # another directory for the model files; set to nothing, it turns this off
# What a stored vector was made with: the exact model file and how the text was cut. Vectors of any other version are
# never compared with these; they are made again.
INDEX_VERSION = f"{MODEL}:{FILES['model.onnx'][:12]}:{recall.CHUNKING}"


def _punctuation(ch: str) -> bool:
    code = ord(ch)
    return (33 <= code <= 47 or 58 <= code <= 64 or 91 <= code <= 96 or 123 <= code <= 126
            or unicodedata.category(ch).startswith("P"))


def _cjk(ch: str) -> bool:
    code = ord(ch)
    return any(low <= code <= high for low, high in (
        (0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0x20000, 0x2A6DF), (0x2A700, 0x2B73F), (0x2B740, 0x2B81F),
        (0x2B920, 0x2CEAF), (0xF900, 0xFAFF), (0x2F800, 0x2FA1F)))


class WordPiece:
    """BERT's uncased tokenizer. Written out (about forty lines) rather than taken as a dependency, because the usual
    package brings a network client with it; `tests/test_recall_meaning.py` pins its output."""

    def __init__(self, vocabulary: list[str]):
        self._ids = {token: n for n, token in enumerate(vocabulary)}
        self._cls, self._sep, self._unk = (self._ids[t] for t in ("[CLS]", "[SEP]", "[UNK]"))

    @staticmethod
    def _words(text: str) -> list[str]:
        spaced = []
        for ch in text:
            if ch in "\t\n\r":
                spaced.append(" ")
            elif ch in "\0\ufffd" or unicodedata.category(ch).startswith("C"):
                continue
            else:
                spaced.append(f" {ch} " if _cjk(ch) else ch)
        out = []
        for ch in unicodedata.normalize("NFD", "".join(spaced)):
            if unicodedata.category(ch) != "Mn":
                out.append(ch.lower())
        return "".join(f" {ch} " if _punctuation(ch) else ch for ch in "".join(out)).split()

    def __call__(self, text: str) -> list[int]:
        ids = [self._cls]
        for word in self._words(text):
            pieces, start = [], 0
            while start < len(word) and len(word) <= 100:
                end = len(word)
                while end > start and ("##" if start else "") + word[start:end] not in self._ids:
                    end -= 1
                if end == start:
                    break
                pieces.append(self._ids[("##" if start else "") + word[start:end]])
                start = end
            ids += pieces if pieces and start == len(word) else [self._unk]
            if len(ids) >= MAX_TOKENS - 1:
                break
        return ids[:MAX_TOKENS - 1] + [self._sep]


class Embedder:
    """The loaded model. `embed` gives one unit-length vector per text, each computed alone, so a text's vector never
    depends on what it was computed with and a preview and its send always agree."""

    def __init__(self, model: bytes, vocabulary: str):
        import numpy
        import onnxruntime
        self._np = numpy
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = min(4, os.cpu_count() or 1)
        options.log_severity_level = 4      # never log about content
        self._session = onnxruntime.InferenceSession(model, options, providers=["CPUExecutionProvider"])
        self._tokens = WordPiece(vocabulary.split("\n"))

    def embed(self, texts: list[str]):
        np = self._np
        out = np.zeros((len(texts), DIMENSIONS), dtype="<f4")
        for n, text in enumerate(texts):
            ids = np.array([self._tokens(text)], dtype=np.int64)
            hidden = self._session.run(None, {"input_ids": ids, "attention_mask": np.ones_like(ids),
                                              "token_type_ids": np.zeros_like(ids)})[0][0]
            mean = hidden.mean(axis=0)
            out[n] = mean / max(float(np.linalg.norm(mean)), 1e-12)
        return out


def directory() -> Path | None:
    chosen = os.environ.get(ENV)
    if chosen is None:
        return Path.home() / ".sovereign" / "recall-model"
    return Path(chosen).expanduser() if chosen else None


_lock = threading.Lock()
_loaded: dict[str, Embedder | None] = {}


def load() -> Embedder | None:
    """The embedder, loaded once per process, or None when it is turned off, not installed, not the pinned model, or
    its runtime is missing. A failed attempt is remembered: installing the model needs a restart."""
    path = directory()
    if path is None:
        return None
    with _lock:
        if str(path) not in _loaded:
            _loaded[str(path)] = _open(path)
        return _loaded[str(path)]


def _open(path: Path) -> Embedder | None:
    try:
        found = {name: (path / name).read_bytes() for name in FILES}
        if any(hashlib.sha256(found[name]).hexdigest() != digest for name, digest in FILES.items()):
            return None
        return Embedder(found["model.onnx"], found["vocab.txt"].decode("utf-8"))
    except Exception:       # missing files, missing or unusable runtime: recall by keyword still works
        return None


class RecallIndex:
    """Keeps a vector for every saved exchange recall may read, and measures a message against them.

    The vectors live in the vault beside the exchange they were made from and leave in the same transaction (ADR-0022
    §3). The message itself is embedded for one comparison and never stored."""
    version = INDEX_VERSION
    INLINE = 8                  # exchanges embedded while the person waits, and
    INLINE_CHARS = 30_000       # their text at most (about a second); anything longer is done in the background

    def __init__(self, vault):
        self._vault = vault
        self._lock = threading.Lock()
        self._worker: threading.Thread | None = None
        self._start = threading.Lock()
        self._stopping = threading.Event()

    def _add(self, embedder: Embedder, limit: int) -> int:
        """Embed up to `limit` exchanges that have no current vector. Returns how many it found."""
        with self._lock:
            waiting = self._vault.unembedded_turns(INDEX_VERSION, limit)
            for turn in waiting:
                parts = [text for _, text in recall.chunks(turn["message"], turn["reply"])]
                # A blank exchange gets the zero vector, near nothing, so it cannot hold up the rest.
                vectors = embedder.embed(parts).tobytes() if parts else bytes(DIMENSIONS * 4)
                self._vault.save_vectors(turn["id"], INDEX_VERSION, turn["message"], turn["reply"], vectors)
            return len(waiting)

    def start(self) -> None:
        """Work off any backlog in the background: at startup, and after an exchange is saved."""
        path = directory()
        if path is None or not path.is_dir():
            return
        with self._start:
            if self._worker is None:
                atexit.register(self.stop)
            if not self._stopping.is_set() and (self._worker is None or not self._worker.is_alive()):
                self._worker = threading.Thread(target=self._work, name="recall-index", daemon=True)
                self._worker.start()

    def stop(self) -> None:
        """Let the exchange in hand finish: leaving while the model runs would abort the process."""
        self._stopping.set()
        if self._worker is not None:
            self._worker.join(10)

    def _work(self) -> None:
        try:
            embedder = load()
            # One at a time, so a waiting request is never held long.
            while embedder is not None and not self._stopping.is_set() and self._add(embedder, 1):
                pass
        except Exception:       # the vault is busy or refused: the next message or start tries again
            return

    def ready(self) -> bool:
        """True when every exchange recall could read has a vector. Finishes a short backlog now, so a conversation
        saved a moment ago is found; a long one continues in the background and recall uses words until it is done."""
        embedder = load()
        if embedder is None:
            return False
        try:
            waiting = self._vault.unembedded_turns(INDEX_VERSION, self.INLINE + 1)
            if (len(waiting) > self.INLINE
                    or sum(len(t["message"]) + len(t["reply"]) for t in waiting) > self.INLINE_CHARS):
                self.start()
                return False
            self._add(embedder, self.INLINE)
            return True
        except Exception:
            return False

    def measure(self, message: str, turns: list[dict]) -> dict[str, tuple[float, ...]] | None:
        """For every turn, how close the message is to each of its chunks; None if any turn has no usable vector, so one
        request is always ranked by one rule."""
        embedder = load()
        parts = recall.windows(message)
        if embedder is None or not parts or any(not t.get("vectors") for t in turns):
            return None
        try:
            import numpy
            wanted = embedder.embed(parts).T
            out = {}
            for turn in turns:
                stored = numpy.frombuffer(turn["vectors"], dtype="<f4").reshape(-1, DIMENSIONS)
                out[turn["id"]] = tuple(float(v) for v in (stored @ wanted).max(axis=1))
            return out
        except Exception:           # a model that fails here must not stop the message: recall uses words
            return None
