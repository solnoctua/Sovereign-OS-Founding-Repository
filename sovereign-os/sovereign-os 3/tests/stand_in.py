"""The interpreter line of the small programs that tests put in the place of real ones. A kernel cuts such a line at the first
space and at about 127 bytes, and the documented install folder has spaces in its name, so those paths get a short link."""
import atexit
import os
from pathlib import Path
import shutil
import sys
import tempfile


def _python() -> str:
    if not any(c.isspace() for c in sys.executable) and len(os.fsencode(sys.executable)) < 120:
        return sys.executable
    folder = tempfile.mkdtemp(prefix="sov-")
    atexit.register(shutil.rmtree, folder, True)
    link = Path(folder) / "python"
    link.symlink_to(sys.executable)
    return str(link)


PYTHON = _python()
