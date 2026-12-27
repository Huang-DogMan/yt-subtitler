"""yt-dlp settings and environment reading shared by downloader.py and transcribe.py."""
import os
from pathlib import Path
from typing import List

# The ID comes before the title, so --trim-filenames never cuts it off.
OUTPUT_TEMPLATE = "%(upload_date>%Y-%m-%d)s [%(id)s] %(title)s.%(ext)s"
# Videos also get the real resolution (such as [1080p]), so choosing another quality downloads
# again instead of counting as done. Also before the title.
VIDEO_OUTPUT_TEMPLATE = OUTPUT_TEMPLATE.replace("%(title)s", "%(height&[{}p] |)s%(title)s")

# Gets past YouTube's bot detection: Deno runs its JS challenge.
JS_CHALLENGE_FLAGS = ["--remote-components", "ejs:github", "--js-runtimes", "deno"]

# 80 characters × 3 bytes (CJK in UTF-8) = 240 bytes, below the 255-byte limit on file names
COMMON_FLAGS = ["--trim-filenames", "80", *JS_CHALLENGE_FLAGS]


def env_bool(name: str, default: bool) -> bool:
    """Environment variables are text: only "true" (any case) is true; default if not set."""
    return os.getenv(name, "true" if default else "false").lower() == "true"


def cookies_args(from_browser: str, cookies_file: str) -> List[str]:
    """Browser cookies first, then a cookies file that exists, otherwise none."""
    if from_browser:
        return ["--cookies-from-browser", from_browser]
    if cookies_file and Path(cookies_file).exists():
        return ["--cookies", cookies_file]
    return []
