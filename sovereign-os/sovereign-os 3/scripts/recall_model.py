#!/usr/bin/env python3
"""Install the local model that lets conversation recall find related ideas (ADR-0022).

    python scripts/recall_model.py            install (about 90 MB, once)
    python scripts/recall_model.py --check    say whether it is installed; no network

This is the only place that downloads it, and only when a person runs it. The request names a fixed public file and
carries nothing about the person or the vault. The archive and both files kept from it must match the pinned hashes,
or nothing is installed. The application itself never downloads and never sends text anywhere to be embedded.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import os
from pathlib import Path
import ssl
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
from sovereign import embedding  # noqa: E402

# all-MiniLM-L6-v2 (sentence-transformers, Apache-2.0) in ONNX form, as published for the Chroma database, whose own
# source pins the same archive hash.
URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
ARCHIVE_SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
MAX_BYTES = 100_000_000


class InstallError(Exception):
    """A fixed message, safe for the terminal."""


def installed(directory: Path) -> bool:
    try:
        return all(hashlib.sha256((directory / name).read_bytes()).hexdigest() == digest
                   for name, digest in embedding.FILES.items())
    except OSError:
        return False


def fetch() -> bytes:
    trust = ssl.create_default_context()
    try:
        import certifi      # python.org builds for macOS ship without a usable certificate store
        trust.load_verify_locations(certifi.where())
    except ImportError:
        pass
    try:
        with urllib.request.urlopen(URL, timeout=60, context=trust) as response:
            return response.read(MAX_BYTES + 1)
    except (OSError, urllib.error.URLError):
        raise InstallError("The model could not be downloaded. Check the connection and run this again.") from None


def unpack(archive: bytes) -> dict[str, bytes]:
    """The two files recall needs, read in memory: no path from the archive is ever used on disk."""
    if hashlib.sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise InstallError("The downloaded file is not the expected one. Nothing was installed.")
    found = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        for name, digest in embedding.FILES.items():
            member = tar.extractfile(f"onnx/{name}")
            data = member.read() if member else b""
            if hashlib.sha256(data).hexdigest() != digest:
                raise InstallError("A model file is not the expected one. Nothing was installed.")
            found[name] = data
    return found


def install(directory: Path) -> None:
    files = unpack(fetch())
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    for name, data in files.items():
        fd, temporary = tempfile.mkstemp(dir=directory)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
            os.replace(temporary, directory / name)
        finally:
            Path(temporary).unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install the local model for conversation recall.")
    parser.add_argument("--check", action="store_true", help="only say whether it is installed")
    args = parser.parse_args(argv)
    directory = embedding.directory()
    if directory is None:
        print(f"{embedding.ENV} is set to nothing, which turns this off. Unset it first.", file=sys.stderr)
        return 1
    try:
        if installed(directory):
            print("The recall model is installed.")
        elif args.check:
            print("The recall model is not installed: recall finds earlier conversations by their words only.")
            return 1
        else:
            print("Downloading the recall model (about 80 MB)...")
            install(directory)
            print(f"Installed in {directory}. Restart Sovereign to use it.")
    except (InstallError, OSError) as exc:
        print(f"Sovereign: {exc if isinstance(exc, InstallError) else 'the model could not be written.'}", file=sys.stderr)
        return 1
    if embedding.load() is None:
        print("The model needs its runtime: python -m pip install 'onnxruntime>=1.20,<2' 'numpy>=2,<3'", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
