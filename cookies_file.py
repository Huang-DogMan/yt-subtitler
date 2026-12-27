"""The user's imported cookies.txt: check its format, and give yt-dlp a temporary copy.

The file is as good as a login, so only its location is remembered; the contents never go into the
settings or the log. yt-dlp writes cookies back to the file it is given, so it gets a copy and the
original stays untouched. The copy is deleted when the job ends, is cancelled or the window closes.
"""
import os
import shutil
import tempfile
import time
from pathlib import Path

from i18n import tr
from runtime_env import RUNTIME_DIR

PREFIX = "cookies-"
MAX_SIZE = 10 * 1024 * 1024


def find_problem(path: str) -> str:
    """Why this file cannot be used, or an empty string if it can."""
    if not path:
        return tr("No cookies.txt chosen yet")
    file = Path(path)
    try:
        if file.stat().st_size > MAX_SIZE:
            return tr("The file is too large to be a cookies.txt")
        text = file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return tr("cookies.txt is missing or unreadable; choose it again")
    # Netscape format: 7 tab-separated fields per line. Lines starting with #HttpOnly_ are data
    # too, not comments.
    rows = [line for line in text.splitlines()
            if not line.startswith("#") or line.startswith("#HttpOnly_")]
    if not any(len(row.split("\t")) == 7 for row in rows):
        return tr("Wrong format; export cookies.txt in Netscape format")
    return ""


def make_copy(path: str) -> Path:
    RUNTIME_DIR.mkdir(exist_ok=True)
    handle, name = tempfile.mkstemp(prefix=PREFIX, suffix=".txt", dir=RUNTIME_DIR)
    os.close(handle)
    try:
        shutil.copyfile(path, name)
    except OSError:
        Path(name).unlink(missing_ok=True)
        raise
    return Path(name)


def remove_stale_copies() -> None:
    """Delete copies left behind by a crash. Those under a day old may belong to another window."""
    for copy in RUNTIME_DIR.glob(f"{PREFIX}*.txt"):
        try:
            if time.time() - copy.stat().st_mtime > 24 * 3600:
                copy.unlink()
        except OSError:
            continue
