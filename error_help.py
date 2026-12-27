"""Turn the errors of a failed job into a reason and a fix for the main window.

An error that is not recognised gives an empty string.
"""
import re
from typing import List, Tuple

import i18n
import vc_runtime
from i18n import tr

LOGIN = "Choose a cookie source in Settings → Download (read from Firefox, or import cookies.txt)"
LOGIN_EXPIRED = (
    "Your YouTube login has expired; log in again in the browser (and export cookies.txt again "
    "if you use it), then retry")
UPDATE = "Update yt-dlp in Settings → System and try again"

# (pattern, text), checked from top to bottom. {login} becomes the advice that fits the cookies.
Rules = List[Tuple[str, str]]
YTDLP_RULES: Rules = [
    (r"members-only|this channel's members|Join this channel",
     "This video is for channel members only. {login}"),
    (r"confirm your age|age-restricted",
     "This video is age-restricted and needs a login. {login}"),
    (r"not a bot", "YouTube wants a login to confirm you are not a bot. {login}; or try again "
                   "later"),
    (r"Private video",
     "This video is private; only an account with access can download it. {login}"),
    (r"live event will begin|Premieres in|live event has not started",
     "This stream or premiere has not started yet{when}; try again once it has"),
    (r"not made this video available in your country|blocked it in your country",
     "This video is not available in your region"),
    (r"HTTP Error 429|rate-limited",
     "YouTube is limiting downloads for now; try again in about an hour"),
    (r"HTTP Error 403", "YouTube refused the download. {update}"),
    (r"Requested format is not available",
     "No downloadable quality or format was found. {update}"),
    (r"could not find firefox cookies", "No Firefox login data was found. {login}"),
    (r"DRM", "This video is copy-protected (DRM) and cannot be downloaded"),
    (r"Unsupported URL|is not a valid URL",
     "This URL is not supported; check that it is a video or playlist"),
    (r"copyright", "This video was taken down for copyright reasons"),
    (r"[Vv]ideo (?:is )?(?:unavailable|not available|no longer available)|has been removed",
     "Video not found; it may be deleted or private, or the URL may be incomplete"),
]
GENERAL_RULES: Rules = [
    (r"No space left|Errno 28\b|WinError 112\b",
     "The disk is full; free some space or save somewhere else"),
    (r"PermissionError|Permission denied|WinError 5\b",
     "No permission to write the file. Save somewhere else, or close the program that uses it"),
    (i18n.both("The translation model failed to start:") + "|"
     + i18n.both("The translation model took too long to start"),
     "The translation model could not start, perhaps because graphics memory is full. Close "
     "games and similar programs, or switch to PLaMo 2B in Settings → Transcribe. The original "
     "subtitles were kept"),
    (r"out of memory",
     "Graphics memory is full. Close games and similar programs, or choose a smaller model "
     "under Quality"),
    (r"(?:cublas|cudnn)\S* is not found|cannot be loaded",
     "The GPU libraries are incomplete; reinstall in Settings → System"),
    # Without any Visual C++ runtime, installing already fails when the packages are checked.
    (r"DLL load failed|Could not find module .*one of its dependencies", vc_runtime.OUTDATED),
    (r"cached snapshot|LocalEntryNotFound|outgoing traffic has been disabled",
     "The speech model is incomplete; press Download model in Settings → Transcribe"),
    (r"does not contain any stream", "This file has no sound, so subtitles cannot be made"),
    (r"Invalid data found|moov atom not found", "The file is damaged, or is not video or audio"),
    (r"getaddrinfo failed|Failed to resolve|timed out|Connection (?:refused|reset|aborted)|"
     r"NewConnectionError|WinError 100(?:51|53|54|60|61)\b|"
     + i18n.both("The {label} download was interrupted; trying again continues from there"),
     "There is a network problem; check your connection and try again"),
]
_PARTIAL_PLAYLIST = re.compile(i18n.both("Some playlist items failed to download; the finished "
                                         "ones were still processed"))
# This one gives no reason; the real one is in the yt-dlp error before it.
_NO_REASON = re.compile(i18n.both("The video download failed") + "$")
_LOGIN_EXPIRED = "cookies are no longer valid"
_FAILURES = [
    "Processing failed: {error}", "Failed: {error}", "The translation did not finish: {error}",
    "Unexpected error: {error}", "Error: {error}",
]
_OWN_FAILURES = ["Error: Installation failed: {error}", "Error: Download failed: {error}"]
_ERROR_LINE = re.compile(
    r"^ERROR\b| - ERROR - |^Error |^" + i18n.both("Error: {error}")
    + r"|^\w+Error: |does not contain any stream")
_UNITS = {"minute": "min", "hour": "h", "day": "d"}


def is_relevant(line: str) -> bool:
    """Whether to keep this output line for finding the reason.

    Lines with a whole command are left out: the file names in them (video titles) could match a
    rule.
    """
    return "Command '[" not in line and bool(
        _ERROR_LINE.search(line) or _LOGIN_EXPIRED in line)


def _stream_start_text(line: str) -> str:
    match = re.search(r"in (\d+) (minute|hour|day)s?", line)
    return tr(" (in about {number} {unit})", number=match.group(1),
              unit=tr(_UNITS[match.group(2)])) if match else ""


def _explain_line(line: str, login: str) -> str:
    # Paths appear in quotes and after "Error opening ... file".
    text = re.sub(r"^(Error opening \w+ file) .*", r"\1", line)
    text = re.sub(r"'[A-Za-z]:\\.*?'", "", text)
    rules = (YTDLP_RULES if line.startswith("ERROR") else []) + GENERAL_RULES
    for pattern, message in rules:
        if re.search(pattern, text):
            return tr(message, login=login, when=_stream_start_text(line), update=tr(UPDATE))
    own = line.rpartition(" - ERROR - ")[2]
    message = next((values["error"] for values in (
        i18n.match(own, text) for text in _FAILURES) if values), "")
    if i18n.is_ours(message) or any(i18n.match(own, text) for text in _OWN_FAILURES):
        return message
    return ""


def explain(lines: List[str]) -> str:
    """lines: this job's output that is_relevant. Later errors are closer to the real reason."""
    login = tr(LOGIN_EXPIRED if any(_LOGIN_EXPIRED in line for line in lines) else LOGIN)
    errors = [line for line in lines if _LOGIN_EXPIRED not in line and not _NO_REASON.search(line)]
    partial = any(_PARTIAL_PLAYLIST.search(line) for line in errors)
    reason = next(filter(None, (
        _explain_line(line, login) for line in reversed(errors)
        if not _PARTIAL_PLAYLIST.search(line))), "")
    if partial:
        return tr("Some videos in the playlist failed; the others are done. ") + (
            tr("Last error: {reason}", reason=reason) if reason else "")
    return reason
