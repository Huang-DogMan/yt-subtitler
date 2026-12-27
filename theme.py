"""Colors, fonts and spacing of the interface, with a dark and a light palette.

apply() swaps the color constants, so widgets must read `T.BG_BASE` when they are created, never
keep it from import time; after a change of theme the whole page is rebuilt.

When changing colors:
- Text needs a contrast of at least 4.5:1 with its background; a test checks this.
- Red is only for errors (DANGER); a red primary button looks dangerous to press.
- Consolas comes before Courier New, whose strokes are too thin to read at small sizes.
"""
from tkinter import font as tkfont

PALETTES = {
    "dark": {
        "BG_BASE": "#0d1117", "BG_ELEVATED": "#161b22", "BG_OVERLAY": "#21262d",
        "BG_SUBTLE": "#2d333b", "BG_INSET": "#1c2128",
        "BORDER_DEFAULT": "#30363d",
        "FG_DEFAULT": "#cdd9e5", "FG_MUTED": "#9aa7b4", "FG_SUBTLE": "#8491a0",
        "FG_ON_ACCENT": "#ffffff",
        "ACCENT": "#316dca", "ACCENT_HOVER": "#4184e4", "ACCENT_ACTIVE": "#255ab2",
        "ACCENT_BG": "#1b2b44",
        "SUCCESS": "#46954a", "SUCCESS_BG": "#1b3a1c", "SUCCESS_BORDER": "#2e6b30",
        "WARNING": "#d29922", "WARNING_BG": "#342a05", "WARNING_BORDER": "#5a4a06",
        "DANGER": "#e5534b", "DANGER_BG": "#3d1f1e", "DANGER_BORDER": "#5c2220",
    },
    "light": {
        "BG_BASE": "#f6f8fa", "BG_ELEVATED": "#ffffff", "BG_OVERLAY": "#ffffff",
        "BG_SUBTLE": "#eaeef2", "BG_INSET": "#f6f8fa",
        "BORDER_DEFAULT": "#d0d7de",
        "FG_DEFAULT": "#1f2328", "FG_MUTED": "#59636e", "FG_SUBTLE": "#6a737d",
        "FG_ON_ACCENT": "#ffffff",
        "ACCENT": "#0969da", "ACCENT_HOVER": "#0860ca", "ACCENT_ACTIVE": "#0757ba",
        "ACCENT_BG": "#ddf4ff",
        "SUCCESS": "#1a7f37", "SUCCESS_BG": "#dafbe1", "SUCCESS_BORDER": "#4ac26b",
        "WARNING": "#7d4e00", "WARNING_BG": "#fff8c5", "WARNING_BORDER": "#d4a72c",
        "DANGER": "#cf222e", "DANGER_BG": "#ffebe9", "DANGER_BORDER": "#ff8182",
    },
}

# ── The same in every theme ───────────────────────────────────
SPACE_1 = 4
SPACE_2 = 8
SPACE_3 = 12
SPACE_4 = 16
SPACE_5 = 20
SPACE_6 = 24

TEXT_XS = 11
TEXT_SM = 12
TEXT_BASE = 13
TEXT_MD = 14
TEXT_2XL = 22

UI_FAMILIES = ["Noto Sans TC", "Microsoft JhengHei"]
MONO_FAMILIES = ["JetBrains Mono", "Consolas", "Courier New"]

name = "dark"


def apply(theme: str) -> str:
    """Switch the palette; unknown names mean dark. Call it before creating any widget."""
    global name
    name = theme if theme in PALETTES else "dark"
    globals().update(PALETTES[name])
    return name


apply("dark")

# ── Fonts: the first installed one of each family list ────────
_resolved = {}
_cache = {}


def _pick(root, candidates, fallback):
    installed = set(tkfont.families(root))
    return next((family for family in candidates if family in installed), fallback)


def init(root):
    """Choose the fonts to use. Call it once before creating any widget."""
    default_family = tkfont.nametofont("TkDefaultFont").actual("family")
    fixed_family = tkfont.nametofont("TkFixedFont").actual("family")
    _resolved["ui"] = _pick(root, UI_FAMILIES, default_family)
    _resolved["mono"] = _pick(root, MONO_FAMILIES, fixed_family)
    _cache.clear()


def ui(size=TEXT_BASE, bold=False):
    """The interface font. Tk only has normal and bold: 500 is normal, 600 and up bold. A negative
    size means px."""
    key = ("ui", size, bold)
    if key not in _cache:
        _cache[key] = tkfont.Font(
            family=_resolved["ui"], size=-size, weight="bold" if bold else "normal"
        )
    return _cache[key]


def mono(size=TEXT_SM):
    key = ("mono", size)
    if key not in _cache:
        _cache[key] = tkfont.Font(family=_resolved["mono"], size=-size)
    return _cache[key]
