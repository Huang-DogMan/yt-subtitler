"""Interface language: English (the source text) or Traditional Chinese.

Every text shown to the user goes through tr(). The English text is the key, and locale_zh.py
holds the Chinese. The GUI passes its language to the scripts it runs in UI_LANGUAGE, so their
log lines and errors follow it. Only the standard library is used, because runtime_env.py runs
before anything is installed.
"""
import functools
import os
import re
from typing import Dict, Optional, Tuple

from locale_zh import TEXTS

LANGUAGES = ("zh", "en")
_CHINESE = 0x04  # primary language id shared by every Chinese variant
_PLACEHOLDER = re.compile(r"\{(\w+)[^}]*\}|%s")


def system_language() -> str:
    """zh when Windows is displayed in Chinese, otherwise en."""
    try:
        import ctypes
        code = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except (AttributeError, OSError):  # not Windows
        return "zh" if os.getenv("LANG", "").startswith("zh") else "en"
    return "zh" if code & 0x3FF == _CHINESE else "en"


def use(choice: str) -> None:
    """Switch language; anything other than zh or en (such as auto) follows the system."""
    global language
    language = choice if choice in LANGUAGES else system_language()


def tr(text: str, /, **values) -> str:
    """The text in the current language, with {name} placeholders filled in from values."""
    if language == "zh":
        text = TEXTS.get(text, text)
    return text.format(**values) if values else text


def variants(text: str) -> Tuple[str, str]:
    """The text in both languages, without filling in placeholders."""
    return text, TEXTS.get(text, text)


def both(text: str) -> str:
    """A regular expression for the text in either language, whatever its placeholders hold."""
    return "(?:" + "|".join(
        ".*".join(map(re.escape, _PLACEHOLDER.sub("\0", variant).split("\0")))
        for variant in variants(text)) + ")"


@functools.lru_cache(maxsize=None)
def _pattern(template: str) -> "re.Pattern[str]":
    parts, position = [], 0
    for found in _PLACEHOLDER.finditer(template):
        parts.append(re.escape(template[position:found.start()]))
        parts.append(f"(?P<{found.group(1)}>.*)" if found.group(1) else ".*")
        position = found.end()
    return re.compile("".join(parts) + re.escape(template[position:]), re.DOTALL)


def match(message: str, text: str) -> Optional[Dict[str, str]]:
    """The placeholder values if message is this text in either language, otherwise None.

    A script may still be running in the previous language after the user switches.
    """
    for template in variants(text):
        found = _pattern(template).fullmatch(message)
        if found:
            return found.groupdict()
    return None


def is_ours(message: str) -> bool:
    """Whether message is one of our own texts, rather than one from a library."""
    return any(match(message, text) is not None for text in TEXTS)


def retranslate(message: str) -> str:
    """A text that is already on screen, in the current language."""
    for text in sorted(TEXTS, key=lambda text: "{" in text):  # exact texts first
        values = match(message, text)
        if values is not None:
            # the values are already formatted, so {size:.1f} is filled in as plain text
            return _PLACEHOLDER.sub(lambda found: values.get(found.group(1), "%s"), tr(text))
    return message


language = "en"
use(os.getenv("UI_LANGUAGE", ""))
