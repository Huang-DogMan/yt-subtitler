import glob
import json
import os
import re
import subprocess
import threading
import time
import traceback
import urllib.request
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox
import tkinter as tk
from typing import Iterable, List, Optional, Tuple

import cookies_file
import error_help
import i18n
import live_merge
import model_cache
import process_group
import runtime_env
import theme as T
import translate
import translator_files
from i18n import tr
from widgets import (
    Button, Checkbox, Disclosure, FixedLabel, LogPane, ModeSwitch, RadioGroup, SectionFrame,
    Select, StatusChip, StepProgress, Text, TextArea, TextInput,
)

PROJECT_DIR = Path(__file__).parent
SETTINGS_FILE = PROJECT_DIR / ".last_used.json"
LOG_DIR = PROJECT_DIR / "logs"
LOG_NAME = "transcription_log_%Y%m%d_%H%M%S.txt"
# Started with pythonw there is no console, and Windows would open a CMD
# window for every command, so everything run in the background needs this.
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
LANGUAGE_MAP = {"Auto-detect": "", "Chinese": "zh", "English": "en", "Japanese": "ja"}
MODEL_CHOICES = ["tiny", "base", "small", "medium", "large-v1", "large-v2", "large-v3-turbo",
                 "large-v3"]
MODEL_SIZES = {
    "tiny": "75 MB", "base": "145 MB", "small": "480 MB", "medium": "1.5 GB",
    "large-v1": "3 GB", "large-v2": "3 GB", "large-v3-turbo": "1.6 GB", "large-v3": "3 GB",
}
# "Quality" in the main window is a plain name for the two usual models. Other models are chosen in
# the settings and shown there as custom.
QUALITY_PRESETS = {"Most accurate": "large-v3", "Fast": "large-v3-turbo"}
# Only what each device supports; anything else fails when the model loads.
COMPUTE_CHOICES = {"cuda": ["float16", "int8_float16", "float32"],
                   "cpu": ["int8", "int16", "float32"]}
QUALITY_CHOICES = ["best", "1080p", "720p", "480p", "360p"]
COOKIE_LABELS = {"none": "None", "file": "Import cookies.txt", "firefox": "Read from Firefox"}
DEVICE_LABELS = {"auto": "Auto", "cuda": "GPU (CUDA)", "cpu": "CPU"}
TRANSLATE_LABELS = {
    "": "Off", "zh-hant": "Traditional Chinese", "en": "English",
    "bilingual": "Original + Chinese", "bilingual-en": "Original + English",
}
TRANSLATOR_LABELS = {
    "plamo-8b": "PLaMo 8B (default)", "gemma-12b": "Gemma 4 12B (natural)",
    "plamo-2b": "PLaMo 2B (light)",
}
SOURCES = [("url", "URL"), ("file", "Local file")]
DONE_TEXT = {
    "run": "Done", "model": "Model ready", "install": "Environment installed",
    "ytdlp": "yt-dlp updated", "translator": "Translation model ready", "merge": "Merged",
}
# float16 is more accurate than int8_float16 and just as fast; it only needs more memory.
DEFAULT_COMPUTE = {"cuda": "float16", "cpu": "int8"}
VOCABULARY_LIMIT = 120  # Characters. Given too many, Whisper hears words that were not said.
MEDIA_SUFFIXES = (
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4a", ".mp3", ".wav", ".flac", ".ogg", ".opus",
    ".aac",
)
SOURCE_FILETYPES = [
    ("Media or subtitles", " ".join(f"*{suffix}" for suffix in (*MEDIA_SUFFIXES, ".srt"))),
    ("All files", "*.*"),
]
# Updating a model: download_model asks Hugging Face for the newest version and downloads it to the
# cache. The cache keeps every version (about 3 GB each), so the older ones of the same model are
# then deleted: the revisions that no ref points to, as refs/main is already the new one. A failed
# download raises at the print step, before anything is deleted. Other models are never touched.
MODEL_UPDATE_SCRIPT = "; ".join([
    "import sys",
    "from faster_whisper.utils import download_model",
    "from huggingface_hub import scan_cache_dir",
    "m, repo, deleted, nothing = sys.argv[1:]",
    "print(download_model(m))",
    "info = scan_cache_dir()",
    "old = [r.commit_hash for c in info.repos if c.repo_id == repo"
    " for r in c.revisions if not r.refs]",
    "plan = info.delete_revisions(*old) if old else None",
    "print(deleted.format(size=plan.expected_freed_size_str) if plan else nothing)",
    "plan and plan.execute()",
])


def language_label(code: str) -> str:
    return next((label for label, value in LANGUAGE_MAP.items() if value == code), "Auto-detect")


def _translated(filetypes: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    return [(tr(label), pattern) for label, pattern in filetypes]


def is_model_cached(model: str) -> bool:
    """Whether the Hugging Face cache has the complete model."""
    return model in MODEL_CHOICES and model_cache.is_complete(model_cache.model_dir(model))


def preset_label(model: str) -> str:
    """Model name → the text shown in the Quality menu."""
    for label, name in QUALITY_PRESETS.items():
        if name == model:
            return label
    return tr("Custom ({model})", model=model)


def build_model_update_command(model: str) -> list:
    """Download or update a model. Offline mode is not set, so it does look for a new version."""
    return [str(runtime_env.PYTHON), "-c", MODEL_UPDATE_SCRIPT, model,
            model_cache.repo_id(model), tr("Deleted old model versions, freed {size}"),
            tr("No old model versions to delete")]


@dataclass
class Settings:
    url: str = ""
    file: str = ""
    source: str = "url"
    theme: str = "dark"
    ui_language: str = "auto"  # auto | zh | en
    out_dir: str = str(Path.home() / "Downloads")
    url_media: bool = True
    url_subtitles: bool = False
    language: str = ""  # empty = detect; otherwise a code from LANGUAGE_MAP
    model: str = "large-v3"
    device: str = "auto"
    compute_type: str = DEFAULT_COMPUTE["cuda"]
    beam_size: int = 5
    vocabulary: str = ""
    translate: str = ""
    translate_model: str = translator_files.DEFAULT_MODEL
    download_video: bool = False
    video_quality: str = "best"
    cookies: str = "none"  # none | file | firefox (only after the user agrees)
    cookies_file: str = ""
    window_width: int = 0  # The size the user dragged the window to; 0 = follow the content.
    window_height: int = 0

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
            valid = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
            return cls(**valid)
        except Exception:
            return cls()

    def save(self) -> None:
        SETTINGS_FILE.write_text(
            json.dumps(asdict(self), indent=2, ensure_ascii=False), encoding="utf-8")


@dataclass
class EnvStatus:
    state: str = "ok"  # ok | missing (not installed) | broken (installed, but does not run)
    gpu: bool = False
    ytdlp: str = ""
    python: str = ""  # Python in the runtime environment, such as "3.13"


ENV_PROBE = ("import sys; from importlib.metadata import version; "
             "print(version('yt-dlp'), '%d.%d' % sys.version_info[:2], version('faster-whisper'))")


def check_environment() -> EnvStatus:
    status = EnvStatus(gpu=runtime_env.has_gpu())
    if not runtime_env.is_installed():
        status.state = "missing"
        return status
    try:
        # Really run it: after the system Python is removed or upgraded, the files are all there
        # but the environment no longer works.
        result = subprocess.run(
            [str(runtime_env.PYTHON), "-c", ENV_PROBE], capture_output=True, text=True,
            timeout=30, env=runtime_env.child_env(), **NO_WINDOW)
        status.ytdlp, status.python, _ = result.stdout.split()
    except Exception:
        status.state = "broken"
    return status


@dataclass
class YtdlpStatus:
    current: Optional[str] = None  # installed in the runtime environment
    installable: Optional[str] = None  # the newest that its Python can install
    newest: Optional[str] = None  # the newest on PyPI, whatever Python it needs
    newest_requires: str = ""  # what the newest needs, such as ">=3.11"
    python: str = ""

    @property
    def updatable(self) -> bool:
        return bool(self.current and self.installable and self.installable != self.current)

    @property
    def blocked_by_python(self) -> bool:
        """There is a newer version, but the environment's Python is too old for it."""
        return bool(self.current and self.newest and self.newest != self.current
                    and self.installable == self.current)


def env_summary(env: Optional[EnvStatus], ytdlp: Optional[YtdlpStatus]) -> Tuple[str, str]:
    """(text, state) of the header chip; the states are StatusChip's idle/ok/warning/error."""
    if env is None:
        return tr("Checking the environment…"), "idle"
    if env.state == "missing":
        return tr("Not installed yet"), "warning"
    if env.state == "broken":
        return tr("Installation broken, please reinstall"), "error"
    if ytdlp is not None and ytdlp.updatable:
        return tr("yt-dlp update available"), "warning"
    if ytdlp is not None and ytdlp.blocked_by_python:
        return tr("Python is too old"), "warning"
    return tr("Ready"), "ok"


def _supports_python(requires: str, python_version: Tuple[int, int]) -> bool:
    """Only reads ">=X.Y", which is what yt-dlp uses; anything else counts as compatible."""
    for clause in (requires or "").split(","):
        match = re.fullmatch(r">=\s*(\d+)\.(\d+)(?:\.\d+)?", clause.strip())
        if match and python_version < (int(match.group(1)), int(match.group(2))):
            return False
    return True


def newest_installable_version(releases: dict, python_version: Tuple[int, int]) -> Optional[str]:
    """The newest version (by upload time) in the PyPI releases that this Python can install."""
    best = None
    for version, files in releases.items():
        if not re.fullmatch(r"\d+(\.\d+)*(\.post\d+)?", version):
            # Pre-releases such as nightly (.devN) and rc: pip skips them, so they are not updates.
            continue
        files = [file for file in files if not file.get("yanked")]
        if not files or not all(
            _supports_python(file.get("requires_python"), python_version) for file in files
        ):
            continue
        uploaded = max(file["upload_time"] for file in files)
        if best is None or uploaded > best[0]:
            best = (uploaded, version)
    return best[1] if best else None


def fetch_ytdlp_status(env: EnvStatus) -> YtdlpStatus:
    """Look up the newest version on PyPI; fields that cannot be found keep their defaults."""
    status = YtdlpStatus(current=env.ytdlp or None, python=env.python)
    python_version = tuple(int(number) for number in env.python.split(".")) if env.python else None
    try:
        with urllib.request.urlopen("https://pypi.org/pypi/yt-dlp/json", timeout=5) as response:
            data = json.loads(response.read())
        status.newest = data["info"]["version"]
        status.newest_requires = data["info"].get("requires_python") or ""
        status.installable = newest_installable_version(
            data["releases"], python_version) if python_version else status.newest
    except Exception:
        pass
    return status


def log_files() -> List[Path]:
    """Log files made by this program; anything the user put in the folder is left out."""
    return [path for path in LOG_DIR.glob("transcription_log_*.txt")
            if re.fullmatch(r"transcription_log_\d{8}_\d{6}\.txt", path.name)]


def find_firefox_profile() -> Optional[str]:
    appdata = os.environ.get("APPDATA", "")
    pattern = str(Path(appdata) / "Mozilla" / "Firefox" / "Profiles" / "*")
    matches = glob.glob(pattern)
    if matches:
        return matches[0]
    return None


def describe_url(text: str) -> str:
    """What the URL box contains: empty | file (on this computer) | playlist | video.

    Playlists are recognised as in media_downloader._is_playlist_url: from the URL alone, offline.
    """
    text = text.strip()
    if not text:
        return "empty"
    try:
        if Path(text).is_file():
            return "file"
    except (OSError, ValueError):
        pass
    if "list=" in text or "/playlist" in text:
        return "playlist"
    return "video"


def is_srt(path: str) -> bool:
    return Path(path.strip()).suffix.lower() == ".srt"


def start_button_text(media: bool, subtitles: bool) -> str:
    """The start button says what will actually be done."""
    return {(True, True): tr("Download and create subtitles"), (True, False): tr("Download"),
            (False, True): tr("Create subtitles")}.get((media, subtitles), tr("Start"))


_LOG_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})(?:[,.]\d+)? - (\w+) - (.*)$")
_YTDLP_PERCENT = re.compile(r"^\[download\]\s+(\d+(?:\.\d+)?)%")
# (text, step), recognised in both languages; those with {percent} also give the percentage.
_STEP_MESSAGES = [
    ("Transcribed {percent}%", "transcribe"),
    ("Translated {percent}%", "translate"),
    ("Downloading the {label}: {percent}% of {total:.1f} GB", "translate"),
    ("Preparing the audio for transcription...", "transcribe"),
    ("Transcribing...", "transcribe"),
    ("Translating the subtitles...", "translate"),
    ("Loading translation model: {label}", "translate"),
]
_FINISHED_MESSAGES = [
    "Audio conversion finished: {output_path}", "Finished saving the SRT subtitles: {output_path}",
    "Finished saving the translated subtitles: {output}",
    "Merge finished: %s", "Playlist download finished",
    "Installation finished", "Translation model download finished", "Processing finished!", "Done",
]


def parse_log_line(line: str) -> Tuple[str, str, str]:
    """Split an output line into (time, message, kind); kinds are LogPane's
    normal/ok/error/accent/dim."""
    match = _LOG_LINE.match(line)
    if match:
        timestamp, level, message = match.groups()
    else:
        timestamp, level, message = datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "", line
    if level in ("ERROR", "CRITICAL") or message.startswith("ERROR") or i18n.match(
            message, "Error: {error}"):
        kind = "error"
    elif level == "WARNING" or message.startswith("WARNING"):
        kind = "accent"
    elif any(i18n.match(message, text) is not None for text in _FINISHED_MESSAGES):
        kind = "ok"
    elif message.startswith("[download]"):
        kind = "dim"
    else:
        kind = "normal"
    return timestamp, message, kind


def progress_from_line(message: str) -> Tuple[Optional[str], Optional[float]]:
    """The (step, percent) a log line stands for; None where it does not say."""
    match = _YTDLP_PERCENT.match(message)
    if match:
        return "download", float(match.group(1))
    for text, step in _STEP_MESSAGES:
        values = i18n.match(message, text)
        if values is not None:
            return step, float(values["percent"]) if "percent" in values else None
    return None, None


def newest_file_since(out_dir: str, since: float, suffixes: Iterable[str]) -> Optional[Path]:
    """The newest file in out_dir with one of these suffixes, written after since (epoch
    seconds)."""
    suffixes = set(suffixes)
    try:
        files = [
            path for path in Path(out_dir).iterdir()
            if path.is_file() and path.suffix.lower() in suffixes
            and path.stat().st_mtime >= since - 2
        ]
    except OSError:
        return None
    return max(files, key=lambda path: path.stat().st_mtime, default=None)


def newest_media_since(out_dir: str, since: float) -> Optional[Path]:
    return newest_file_since(out_dir, since, MEDIA_SUFFIXES)


def shorten_path(path: str, limit: int = 78) -> str:
    return path if len(path) <= limit else path[: limit // 2 - 1] + "…" + path[-(limit // 2):]


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


def parse_vocabulary(text: str) -> List[Tuple[str, str]]:
    """Vocabulary text → [(source, translation)].

    Terms are separated by 、, commas, semicolons or new lines; in source=translation the second
    part is optional.
    """
    terms = {}
    for part in re.split(r"[、,，;；\n]", text):
        term, _, translation = part.replace("＝", "=").partition("=")
        if term.strip():
            terms.setdefault(term.strip(), translation.strip())
    return list(terms.items())


def used_vocabulary(text: str) -> List[str]:
    """The words really given to Whisper: in the order written, up to VOCABULARY_LIMIT
    characters."""
    used, length = [], 0
    for term, _ in parse_vocabulary(text):
        length += len(term)
        if length > VOCABULARY_LIMIT:
            break
        used.append(term)
    return used


def _transcribe_env_vars(model: str, use_gpu: bool, compute_type: str, beam_size,
                         lang_code: str, delete_after: bool) -> dict:
    env = dict(MODEL_NAME=model, DEVICE="cuda" if use_gpu else "cpu",
               COMPUTE_TYPE=compute_type, BEAM_SIZE=beam_size)
    if delete_after:
        env["DELETE_AFTER_TRANSCRIBE"] = "true"
    # Offline whenever the model is cached; otherwise it is downloaded during the job. Updating is
    # done with the button in the settings.
    if is_model_cached(model):
        env["HF_HUB_OFFLINE"] = 1
    if lang_code:
        env["LANGUAGE"] = lang_code
    return env


class DownloadWorker(threading.Thread):
    """Run a command in the background and report its output line by line; env is added to the
    environment."""

    def __init__(self, command: list, env: dict, on_line, on_finished):
        super().__init__(daemon=True)
        self.command = command
        self.env = env
        self.on_line = on_line
        self.on_finished = on_finished
        self.group: Optional[process_group.ProcessGroup] = None
        self._killed = False
        # So that cancelling just as the program starts still stops it.
        self._lock = threading.Lock()

    def run(self):
        try:
            with self._lock:
                if self._killed:
                    self.on_finished(False)
                    return
                process = subprocess.Popen(
                    self.command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    bufsize=1,
                    cwd=str(PROJECT_DIR),
                    env=runtime_env.child_env(self.env),
                    **NO_WINDOW,
                )
                self.group = process_group.ProcessGroup(process)
            for line in process.stdout:
                self.on_line(line.rstrip())
            code = process.wait()
            with self._lock:
                self.group.close()
                self.group = None
            self.on_finished(code == 0)
        except Exception as e:
            self.on_line(tr("Error: {error}", error=e))
            self.on_finished(False)

    def kill(self):
        with self._lock:
            self._killed = True
            if self.group:
                self.group.kill()


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("yt-subtitler")
        self.settings = Settings.load()
        i18n.use(self.settings.ui_language)
        T.apply(self.settings.theme)
        self.root.configure(bg=T.BG_BASE)
        T.init(root)
        self.env: Optional[EnvStatus] = None
        self.ytdlp_status: Optional[YtdlpStatus] = None
        self._elapsed = 0
        self._timer_id = None
        self._started_at = 0.0
        self._cancelled = False
        self._job = "run"
        self._log_lines: List[str] = []
        self._result: Optional[Tuple[Optional[Path], Optional[Path]]] = None  # (media, subtitles)
        # A partly recorded stream that is not merged yet
        self._recording: Optional[live_merge.Recording] = None
        self._error = ""
        self._has_run = False  # the progress card stays hidden until the first job
        self._cookie_copy: Optional[Path] = None
        # The height set by the program, to tell it from one the user dragged
        self._fitted_height = 0
        self.root.resizable(True, True)
        self.worker: Optional[DownloadWorker] = None
        self.settings_window = None
        self.firefox_profile = find_firefox_profile()
        self.gpu_available = runtime_env.has_gpu()
        self._create_vars()
        self._load_settings()
        self._recording = live_merge.find_unmerged(self.out_dir_var.get().strip())
        self._build_ui()
        self._add_traces()
        self._refresh_ui()
        self._fit_window_to_content()
        # A new window first gets events with a size that is not applied yet, so wait before
        # recording the size the user drags it to.
        self.root.after(
            500, lambda: self.root.bind("<Configure>", self._on_window_resized))
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        cookies_file.remove_stale_copies()
        self.recheck_environment()

    # ── State variables ───────────────────────────────────────────

    def _create_vars(self):
        # Created only once: changing the theme rebuilds the whole page, but what the user filled
        # in must stay. _build_command and the tests use transcribe_var, delete_media_after_var and
        # use_gpu_var, which _sync_job_options works out from the tab and the outputs; no control
        # shows them directly.
        self.source_var = tk.StringVar(value="url")
        self.url_var = tk.StringVar()
        self.file_var = tk.StringVar()
        self.out_dir_var = tk.StringVar()
        self.playlist_items_var = tk.StringVar()
        self.url_media_var = tk.BooleanVar(value=True)
        self.url_subtitles_var = tk.BooleanVar(value=False)
        self.download_video_var = tk.BooleanVar(value=False)
        self.video_quality_var = tk.StringVar(value="best")
        self.cookies_var = tk.StringVar(value=COOKIE_LABELS["none"])
        self.cookies_file_var = tk.StringVar()
        self.language_var = tk.StringVar(value="Auto-detect")
        self.model_var = tk.StringVar(value="large-v3")
        self.quality_preset_var = tk.StringVar(value=preset_label("large-v3"))
        self.device_var = tk.StringVar(value=DEVICE_LABELS["auto"])
        self.compute_type_var = tk.StringVar(value=DEFAULT_COMPUTE["cuda"])
        self.beam_size_var = tk.IntVar(value=5)
        self.vocabulary_var = tk.StringVar()
        self.translate_var = tk.StringVar()
        self.translate_model_var = tk.StringVar()
        self.transcribe_var = tk.BooleanVar()
        self.delete_media_after_var = tk.BooleanVar()
        self.use_gpu_var = tk.BooleanVar()
        self.start_text_var = tk.StringVar(value="Download")
        self.out_dir_label_var = tk.StringVar()

    def _load_settings(self):
        settings = self.settings
        self.source_var.set(settings.source if settings.source in dict(SOURCES) else "url")
        self.url_var.set(settings.url)
        self.file_var.set(settings.file)
        self.out_dir_var.set(settings.out_dir)
        self.url_media_var.set(settings.url_media)
        self.url_subtitles_var.set(settings.url_subtitles)
        self.download_video_var.set(settings.download_video)
        self.video_quality_var.set(
            settings.video_quality if settings.video_quality in QUALITY_CHOICES else "best")
        self.cookies_var.set(COOKIE_LABELS.get(settings.cookies, COOKIE_LABELS["none"]))
        self.cookies_file_var.set(settings.cookies_file)
        self.language_var.set(language_label(settings.language))
        self.model_var.set(settings.model if settings.model in MODEL_CHOICES else "large-v3")
        self.quality_preset_var.set(preset_label(self.model_var.get()))
        self.device_var.set(DEVICE_LABELS.get(settings.device, DEVICE_LABELS["auto"]))
        self.compute_type_var.set(settings.compute_type)
        self._on_device_changed()  # replaces a compute type this device does not support
        self.beam_size_var.set(max(1, min(10, int(settings.beam_size))))
        self.vocabulary_var.set(settings.vocabulary)
        self.translate_var.set(TRANSLATE_LABELS.get(settings.translate, TRANSLATE_LABELS[""]))
        self.translate_model_var.set(TRANSLATOR_LABELS.get(
            settings.translate_model, TRANSLATOR_LABELS[translator_files.DEFAULT_MODEL]))

    def _save_settings(self):
        settings = self.settings
        settings.source = self.source_var.get()
        settings.url = self.url_var.get()
        settings.file = self.file_var.get()
        settings.out_dir = self.out_dir_var.get()
        settings.url_media = self.url_media_var.get()
        settings.url_subtitles = self.url_subtitles_var.get()
        settings.language = LANGUAGE_MAP[self.language_var.get()]
        settings.model = self.model_var.get()
        settings.device = self.device_code()
        settings.compute_type = self.compute_type_var.get()
        settings.beam_size = self.beam_size_var.get()
        settings.vocabulary = self.vocabulary_var.get().strip()
        settings.translate = self.translate_code()
        settings.translate_model = self.translator_code()
        settings.download_video = self.download_video_var.get()
        settings.video_quality = self.video_quality_var.get()
        settings.cookies = self.cookies_code()
        settings.cookies_file = self.cookies_file_var.get()
        settings.save()

    def _add_traces(self):
        traces = [  # tk variables cannot be dict keys
            (self.source_var, self._on_source_changed),
            (self.url_var, self._on_url_changed),
            (self.file_var, self._on_file_changed),
            (self.out_dir_var, self._on_out_changed),
            (self.url_media_var, self._on_outputs_changed),
            (self.url_subtitles_var, self._on_outputs_changed),
            (self.download_video_var, self._on_outputs_changed),
            (self.playlist_items_var, self._clear_error),
            (self.vocabulary_var, self._sync_vocabulary_hint),
            (self.translate_var, self._sync_translate_hint),
            (self.translate_model_var, self._on_translator_changed),
            (self.language_var, self._sync_translate_hint),
            (self.device_var, self._sync_translate_hint),
            (self.quality_preset_var, self._on_preset_changed),
            (self.model_var, self._on_model_changed),
            (self.device_var, self._on_device_changed),
            (self.cookies_var, self._on_cookies_changed),
        ]
        for var, callback in traces:
            var.trace_add("write", lambda *_, cb=callback: cb())

    def device_code(self) -> str:
        labels = {label: code for code, label in DEVICE_LABELS.items()}
        return labels.get(self.device_var.get(), "auto")

    def cookies_code(self) -> str:
        labels = {label: code for code, label in COOKIE_LABELS.items()}
        return labels.get(self.cookies_var.get(), "none")

    def translate_code(self) -> str:
        labels = {label: code for code, label in TRANSLATE_LABELS.items()}
        return labels.get(self.translate_var.get(), "")

    def _needs_translation(self) -> bool:
        mode, speech = self.translate_code(), LANGUAGE_MAP.get(self.language_var.get())
        return bool(mode) and not translate.is_in_target(speech, mode)

    def translator_code(self) -> str:
        labels = {label: code for code, label in TRANSLATOR_LABELS.items()}
        return labels.get(self.translate_model_var.get(), translator_files.DEFAULT_MODEL)

    def uses_gpu(self) -> bool:
        code = self.device_code()
        return code == "cuda" or (code == "auto" and self.gpu_available)

    def _is_translating_srt(self) -> bool:
        """The local file is a subtitle file: it can only be translated."""
        return self.source_var.get() == "file" and is_srt(self.file_var.get())

    def _wanted_outputs(self) -> Tuple[bool, bool]:
        """(media file wanted, subtitles wanted) on the current tab."""
        if self.source_var.get() == "url":
            return self.url_media_var.get(), self.url_subtitles_var.get()
        return False, True

    def _sync_job_options(self):
        """Turn the tab and the chosen outputs into the variables _build_command reads.

        Subtitles without the media file means deleting the media after transcribing
        (DELETE_AFTER_TRANSCRIBE). A local file is never deleted; transcribe.py checks this too.
        """
        keep, subtitles = self._wanted_outputs()
        self.transcribe_var.set(subtitles)
        self.delete_media_after_var.set(subtitles and not keep)
        self.use_gpu_var.set(self.uses_gpu())

    # ── Building the page ─────────────────────────────────────────

    def _build_ui(self):
        self._model_hints: List[tk.Label] = []
        page = tk.Frame(self.root, bg=T.BG_BASE)
        page.pack(fill="both", expand=True, padx=T.SPACE_6, pady=T.SPACE_5)
        self._page = page

        self._build_header(page)
        self.source_switch = ModeSwitch(page, self.source_var, SOURCES)
        self.source_switch.pack(anchor="w", pady=(0, T.SPACE_3))

        body = tk.Frame(page, bg=T.BG_BASE)
        body.pack(fill="both", expand=True)
        self.body = body
        self._build_source_card(body)
        self._build_output_card(body)
        self._build_action_row(body)
        self._build_progress(body)
        self._sections = [
            self.source_card, self.output_card, self.error_label, self.action_row,
            self.progress, self.result_row, self.log_section,
        ]

    def _build_header(self, page):
        header = tk.Frame(page, bg=T.BG_BASE)
        header.pack(fill="x", pady=(0, T.SPACE_4))
        Text(header, "yt-subtitler", "title").pack(side="left")
        Button(
            header, tr("Settings"), lambda: self.open_settings(), variant="secondary", size="sm",
        ).pack(side="right", padx=(T.SPACE_2, 0))
        self.env_chip = StatusChip(header, lambda: self.open_settings("system"))
        self.env_chip.pack(side="right")

    def _build_source_card(self, body):
        self.source_card = SectionFrame(body, tr("① Source"))
        card = self.source_card.body

        self.url_box = tk.Frame(card, bg=T.BG_ELEVATED)
        row = tk.Frame(self.url_box, bg=T.BG_ELEVATED)
        row.pack(fill="x")
        self.url_input = TextInput(row, self.url_var, tr(
            "Paste a YouTube video, playlist or live stream URL"))
        self.url_input.pack(side="left", fill="x", expand=True, padx=(0, T.SPACE_2))
        self.url_input.entry.bind("<Return>", lambda _: self._on_start_clicked())
        Button(row, tr("Paste"), self._paste_url, size="sm").pack(side="left")
        hint = tk.Frame(self.url_box, bg=T.BG_ELEVATED)
        hint.pack(fill="x", pady=(T.SPACE_2, 0))
        self.url_hint = Text(hint, "", "small")
        self.url_hint.pack(side="left", padx=(0, T.SPACE_3))
        self.to_file_btn = Button(hint, tr("Use as local file"), self._move_url_to_file, size="sm")
        self.playlist_field = tk.Frame(hint, bg=T.BG_ELEVATED)
        Text(self.playlist_field, tr("Only items"), "small").pack(side="left", padx=(0, 6))
        TextInput(self.playlist_field, self.playlist_items_var, "1-20,25", width_px=110).pack(
            side="left")
        Text(self.playlist_field, tr("(empty = all)"), "small").pack(side="left", padx=(6, 0))

        self.file_box = tk.Frame(card, bg=T.BG_ELEVATED)
        row = tk.Frame(self.file_box, bg=T.BG_ELEVATED)
        row.pack(fill="x")
        TextInput(row, self.file_var, tr(
            "Choose a video, audio or subtitle file on this computer")).pack(
            side="left", fill="x", expand=True, padx=(0, T.SPACE_2))
        Button(row, tr("Choose file"), self._choose_file, size="sm").pack(side="left")
        self.file_hint = Text(self.file_box, "", "small")
        self.file_hint.pack(fill="x", pady=(T.SPACE_2, 0))

    @staticmethod
    def _field(parent, label, make, gap=20):
        """A small label followed by a control; gap is the space to the next field."""
        field = tk.Frame(parent, bg=parent.cget("bg"))
        Text(field, label, "small").pack(side="left", padx=(0, 7))
        widget = make(field)
        widget.pack(side="left")
        field.pack(side="left", padx=(0, gap))
        return widget

    def _output_row(self, grid, row, text, variable):
        """One row of the output card: a checkbox in the fixed left column; returns the right one
        for its options."""
        Checkbox(grid, text, variable).grid(row=row, column=0, sticky="w", pady=(0, 10))
        options = tk.Frame(grid, bg=T.BG_ELEVATED)
        options.grid(row=row, column=1, sticky="w", pady=(0, 10))
        return options

    def _subtitle_options(self, parent):
        self._field(
            parent, tr("Language"),
            lambda p: Select(p, self.language_var, list(LANGUAGE_MAP), width_px=120), gap=16,
        )
        self._field(
            parent, tr("Quality"),
            lambda p: Select(p, self.quality_preset_var, list(QUALITY_PRESETS), width_px=140),
            gap=10,
        )
        hint = Text(parent, "", "small")
        hint.pack(side="left")
        self._model_hints.append(hint)

    def _build_output_card(self, body):
        self.output_card = SectionFrame(body, tr("② Output"))
        card = self.output_card.body

        self.url_outputs = tk.Frame(card, bg=T.BG_ELEVATED)
        self.url_outputs.grid_columnconfigure(0, minsize=128)
        media = self._output_row(self.url_outputs, 0, tr("Media file"), self.url_media_var)
        RadioGroup(
            media, self.download_video_var, [(False, tr("Audio (m4a)")), (True, tr("Video (mp4)"))]
        ).pack(side="left", padx=(0, 20))
        self.quality_field = tk.Frame(media, bg=T.BG_ELEVATED)
        self._field(
            self.quality_field, tr("Resolution"),
            lambda p: Select(p, self.video_quality_var, QUALITY_CHOICES, width_px=88), gap=0,
        )
        self._subtitle_options(self._output_row(self.url_outputs, 1, tr("Subtitles (SRT)"),
                                                self.url_subtitles_var))

        self.file_outputs = tk.Frame(card, bg=T.BG_ELEVATED)
        self.file_outputs.grid_columnconfigure(0, minsize=128)
        Text(self.file_outputs, tr("Subtitles (SRT)")).grid(
            row=0, column=0, sticky="w", pady=(0, 10))
        options = tk.Frame(self.file_outputs, bg=T.BG_ELEVATED)
        options.grid(row=0, column=1, sticky="w", pady=(0, 10))
        self._subtitle_options(options)

        self.translate_row = tk.Frame(card, bg=T.BG_ELEVATED)
        FixedLabel(self.translate_row, tr("Translate"), 128).pack(side="left")
        Select(self.translate_row, self.translate_var, list(TRANSLATE_LABELS.values()),
               width_px=180).pack(side="left", padx=(0, 10))
        self.translate_hint = Text(self.translate_row, "", "small")
        self.translate_hint.pack(side="left")

        self.vocabulary_row = tk.Frame(card, bg=T.BG_ELEVATED)
        FixedLabel(self.vocabulary_row, tr("Vocabulary"), 128).pack(
            side="left", anchor="n", pady=5)
        column = tk.Frame(self.vocabulary_row, bg=T.BG_ELEVATED)
        column.pack(side="left", fill="both", expand=True)
        # The hint is packed first, at the bottom, so a short window squeezes the input box
        # instead.
        self.vocabulary_hint = Text(column, "", "small")
        self.vocabulary_hint.pack(side="bottom", fill="x", pady=(T.SPACE_1, 0))
        TextArea(column, self.vocabulary_var, tr(
            "Names and special terms, one per line, such as:\n"
            "さくらもち\n"
            "野比のび太=野比大雄")).pack(fill="both", expand=True)

    def _build_action_row(self, body):
        self.error_label = Text(body, "", fg=T.DANGER)
        self.action_row = tk.Frame(body, bg=T.BG_BASE)
        left = tk.Frame(self.action_row, bg=T.BG_BASE)
        left.pack(side="left", fill="x", expand=True)
        Text(left, tr("Save to"), "small").pack(side="left", padx=(0, T.SPACE_2))
        Text(left, kind="code", textvariable=self.out_dir_label_var).pack(side="left")
        Button(left, tr("Change"), self._choose_dir, variant="ghost", size="sm").pack(
            side="left", padx=(T.SPACE_2, 0))
        Button(left, tr("Open"), self._open_dir, variant="ghost", size="sm").pack(side="left")
        self.start_btn = Button(
            self.action_row, command=self._on_start_clicked, variant="primary", size="lg",
            textvariable=self.start_text_var,
        )
        self.start_btn.pack(side="right")
        self.cancel_btn = Button(
            self.action_row, tr("Cancel"), self._on_cancel_clicked, variant="ghost", size="lg"
        )

    def _build_progress(self, body):
        self.progress = StepProgress(body)
        self.result_row = tk.Frame(body, bg=T.BG_BASE)
        self.log_section = Disclosure(body, tr("Log"), on_toggle=self._on_log_toggled)
        self.log_pane = LogPane(self.log_section.body, body_lines=8)
        self.log_pane.pack(fill="both", expand=True)

    # ── Layout ────────────────────────────────────────────────────

    def _layout(self):
        url_tab = self.source_var.get() == "url"
        for section in self._sections:
            section.pack_forget()
        for box in (self.url_box, self.file_box, self.url_outputs, self.file_outputs,
                    self.translate_row, self.vocabulary_row):
            box.pack_forget()
        gap = (0, T.SPACE_3)
        self.source_card.pack(fill="x", pady=gap)
        (self.url_box if url_tab else self.file_box).pack(fill="x")
        srt_mode = self._is_translating_srt()
        # Extra height goes to the vocabulary box and the opened log.
        self.output_card.pack(fill="both", expand=self._shows_vocabulary(), pady=gap)
        if not srt_mode:
            (self.url_outputs if url_tab else self.file_outputs).pack(fill="x")
        if self._shows_vocabulary():
            self.translate_row.pack(fill="x", pady=(0, 10))
            self.vocabulary_row.pack(fill="both", expand=True, pady=(0, 10))
        if self._error:
            self.error_label.pack(fill="x", pady=(0, T.SPACE_2))
        self.action_row.pack(fill="x", pady=gap)
        if self._has_run:
            self.progress.pack(fill="x", pady=(0, T.SPACE_2))
        if self._result or self._recording:
            self.result_row.pack(fill="x", pady=(0, T.SPACE_2))
        self.log_section.pack(fill="both", expand=self.log_section.opened)

    def _shows_vocabulary(self) -> bool:
        return self._is_translating_srt() or self._wanted_outputs()[1]

    def _on_log_toggled(self):
        self._layout()
        self._fit_window_to_content()

    def _on_window_resized(self, event):
        if event.widget is not self.root or self.root.state() != "normal":
            return
        self.settings.window_width = event.width
        if event.height == self._fitted_height:
            return
        self.settings.window_height = event.height
        # When nothing can grow, a taller window opens the log rather than show an empty area.
        spare = event.height - self.root.winfo_reqheight()
        if spare > 150 and not (self._shows_vocabulary() or self.log_section.opened):
            self.log_section.set_opened(True)

    def _fit_window_to_content(self):
        """Fit the height to the content, or keep the user's height when a section can fill it."""
        if self.root.state() == "zoomed":
            return
        self.root.update_idletasks()
        # The first winfo_width is what the content needs, not what the user wants, so use the last
        # width or 900.
        width = self.root.winfo_width() if self._fitted_height else (
            self.settings.window_width or 900)
        # When nothing can grow, ignore the user's height; it would leave a large empty area.
        stretches = self._shows_vocabulary() or self.log_section.opened
        height = max(self.root.winfo_reqheight(), 480,
                     self.settings.window_height if stretches else 0)
        height = min(height, self.root.winfo_screenheight() - 100)
        width = min(max(width, 760), self.root.winfo_screenwidth())
        self._fitted_height = height
        self.root.geometry(f"{width}x{height}")
        self.root.minsize(760, 480)

    def _refresh_ui(self):
        self._on_url_changed()
        self._on_file_changed()
        self._on_out_changed()
        self._on_outputs_changed()
        self._on_cookies_changed()
        self._sync_translate_hint()
        self._refresh_model_status()
        self._update_status_chip()
        self._render_result()
        self._layout()

    # ── Input changes ─────────────────────────────────────────────

    def _clear_error(self):
        if self._error:
            self._error = ""
            self._layout()

    def _show_error(self, message: str):
        self._error = message
        self.error_label.configure(text=message)
        self._layout()

    def _on_source_changed(self):
        self._error = ""
        self._result = None
        self._on_outputs_changed()
        self._layout()
        self._fit_window_to_content()

    def _on_url_changed(self):
        self._clear_error()
        kind = describe_url(self.url_var.get())
        self.to_file_btn.pack_forget()
        self.playlist_field.pack_forget()
        texts = {
            "empty": (tr("YouTube videos, playlists and live streams"), T.FG_MUTED),
            "video": (tr("Single video; a stream that is live now is recorded from "
                         "its start"), T.FG_MUTED),
            "playlist": (tr("Playlist"), T.FG_MUTED),
            "file": (tr("This is a file on this computer; use the Local file tab"), T.WARNING),
        }
        text, color = texts[kind]
        self.url_hint.configure(text=text, fg=color)
        if kind == "playlist":
            self.playlist_field.pack(side="left")
        elif kind == "file":
            self.to_file_btn.pack(side="left")

    def _on_file_changed(self):
        self._clear_error()
        path = self.file_var.get().strip()
        if not path:
            text, color = tr("mp4, mkv, m4a, mp3 and other common formats; choose an "
                             ".srt file to translate it"), T.FG_MUTED
        elif Path(path).is_file() and is_srt(path):
            text, color = tr("{name} (subtitles, translation "
                             "only)", name=Path(path).name), T.FG_MUTED
        elif Path(path).is_file():
            size = Path(path).stat().st_size / 1024 / 1024
            text, color = f"{Path(path).name} ({size:,.1f} MB)", T.FG_MUTED
        else:
            text, color = tr("File not found"), T.WARNING
        self.file_hint.configure(text=text, fg=color)
        self._on_outputs_changed()  # subtitle files and media files have different options
        self._sync_translate_hint()

    def _on_out_changed(self):
        out = self.out_dir_var.get().strip()
        self.out_dir_label_var.set(shorten_path(out, 56) if out else tr("Not chosen"))

    def _on_outputs_changed(self):
        self._clear_error()
        media, subtitles = self._wanted_outputs()
        self.start_text_var.set(
            tr("Translate subtitles") if self._is_translating_srt()
            else start_button_text(media, subtitles))
        if self.download_video_var.get():
            self.quality_field.pack(side="left")
        else:
            self.quality_field.pack_forget()
        self._layout()  # the vocabulary box is only shown for subtitles
        self._fit_window_to_content()

    def _sync_translate_hint(self):
        text, color = "", T.FG_MUTED
        if self.translate_code():
            if not self._needs_translation() and not self._is_translating_srt():
                text = tr("Not translated: the speech is already in this language")
            elif not translator_files.is_installed(self.translator_code()):
                size = translator_files.missing_size_gb(self.translator_code())
                text = tr("The first use downloads the translation model (about "
                          "{size:.1f} GB)", size=size)
            elif not self.uses_gpu():
                text, color = tr("Slow without a graphics card"), T.WARNING
            else:
                text = tr("The original subtitles are kept too")
        self.translate_hint.configure(text=text, fg=color)
        self._sync_vocabulary_hint()

    def _on_translator_changed(self):
        self._sync_translate_hint()
        self._refresh_settings_window()

    def _sync_vocabulary_hint(self):
        text = self.vocabulary_var.get()
        total, used = len(parse_vocabulary(text)), len(used_vocabulary(text))
        if self._is_translating_srt():
            self.vocabulary_hint.configure(
                text=tr("One per line; to fix a translation write source=translation, such as "
                        "野比のび太=野比大雄"),
                fg=T.FG_MUTED)
        elif used < total:
            self.vocabulary_hint.configure(
                text=tr("Too many; only the first {used} of {total} are used",
                        used=used, total=total), fg=T.WARNING)
        else:
            hint = tr("One per line, spelled correctly; only words in this video; update it for "
                      "the next")
            if self.translate_code():
                hint = tr("One per line; to fix a translation, write source=translation, such as "
                          "野比のび太=野比大雄")
            self.vocabulary_hint.configure(text=hint, fg=T.FG_MUTED)

    def _on_preset_changed(self):
        model = QUALITY_PRESETS.get(self.quality_preset_var.get())
        if model and model != self.model_var.get():
            self.model_var.set(model)

    def _on_model_changed(self):
        label = preset_label(self.model_var.get())
        if label != self.quality_preset_var.get():
            self.quality_preset_var.set(label)
        self._refresh_model_status()

    def compute_choices(self) -> List[str]:
        return COMPUTE_CHOICES["cuda" if self.uses_gpu() else "cpu"]

    def _on_device_changed(self):
        if self.compute_type_var.get() not in self.compute_choices():
            self.compute_type_var.set(DEFAULT_COMPUTE["cuda" if self.uses_gpu() else "cpu"])
        self._refresh_settings_window()

    def _on_cookies_changed(self):
        """Save at once: after choosing None, the next start must not read them, even if no job
        runs."""
        code = self.cookies_code()
        if code == self.settings.cookies:
            return
        if code == "firefox" and not self._confirm_firefox_cookies():
            self.cookies_var.set(COOKIE_LABELS[self.settings.cookies])
            return
        self.settings.cookies = code
        self.settings.save()
        if code == "file" and cookies_file.find_problem(self.cookies_file_var.get()):
            self.choose_cookies_file()
        self._refresh_settings_window()

    def _settings_parent(self):
        return self.settings_window.win if self.settings_window else self.root

    def _confirm_firefox_cookies(self) -> bool:
        return messagebox.askyesno(
            tr("Read Firefox login data"),
            tr("Downloads will read Firefox cookies, including your logins, and send them to "
               "the video site.\n"
               "Allow this?"),
            default="no", parent=self._settings_parent())

    def choose_cookies_file(self):
        path = filedialog.askopenfilename(
            title=tr("Choose cookies.txt"), parent=self._settings_parent(),
            filetypes=[("cookies.txt", "*.txt"), (tr("All files"), "*.*")])
        if path:
            self.cookies_file_var.set(str(Path(path)))
            self.settings.cookies_file = self.cookies_file_var.get()
            self.settings.save()
        self._refresh_settings_window()

    def cookie_status(self) -> Tuple[str, str]:
        """(text, color) for the cookie source in the settings."""
        code = self.cookies_code()
        if code == "firefox":
            if not self.firefox_profile:
                return tr("No Firefox profile found; cookies will not be used"), T.WARNING
            return tr("Reading Firefox login data is allowed"), T.SUCCESS
        if code == "file":
            path = self.cookies_file_var.get()
            problem = cookies_file.find_problem(path)
            return (problem, T.WARNING) if problem else (
                tr("Using {path}", path=shorten_path(path, 40)), T.SUCCESS)
        return tr("No login data is read"), T.FG_MUTED

    def model_status(self) -> Tuple[str, str]:
        """(text, color), shown next to Quality and in the settings."""
        model = self.model_var.get()
        if is_model_cached(model):
            return tr("Model downloaded"), T.SUCCESS
        return tr("The first use downloads the model (about {size})",
                  size=MODEL_SIZES.get(model, "?")), T.FG_MUTED

    def _refresh_model_status(self):
        text, color = self.model_status()
        for hint in self._model_hints:
            hint.configure(text=text, fg=color)
        self._refresh_settings_window()

    # ── Runtime environment ───────────────────────────────────────

    def recheck_environment(self):
        self.env = None
        self.ytdlp_status = None
        self._update_status_chip()
        threading.Thread(target=self._check_environment, daemon=True).start()

    def _check_environment(self):
        env = check_environment()
        self.root.after(0, self._on_environment_checked, env)
        if env.state == "ok":
            self.root.after(0, self._on_ytdlp_checked, fetch_ytdlp_status(env))

    def _on_environment_checked(self, env: EnvStatus):
        self.env = env
        self.gpu_available = env.gpu
        self._update_status_chip()

    def _on_ytdlp_checked(self, status: YtdlpStatus):
        self.ytdlp_status = status
        self._update_status_chip()

    def _update_status_chip(self):
        self.env_chip.set(*env_summary(self.env, self.ytdlp_status))
        self._refresh_settings_window()

    def install_environment(self, clean=False):
        if self.worker:
            return
        if clean and not messagebox.askyesno(
            tr("Reinstall the environment"),
            tr("This deletes the installed environment and downloads the Python packages, CUDA "
               "libraries and ffmpeg again.\n"
               "You cannot download or transcribe meanwhile. Models, videos and subtitles are "
               "kept;\n"
               "only the translation tool (about 0.8 GB) is downloaded again at the next "
               "translation.\n\n"
               "Reinstall?"),
            parent=self._settings_parent(),
        ):
            return
        self._run_job(runtime_env.install_command(clean), {}, "install",
                      [("install", tr("Install the environment"))],
                      tr("Installing (downloads about 2 GB)…"))

    def update_ytdlp(self):
        if self.worker:
            return
        version = self.ytdlp_status.installable if self.ytdlp_status else ""
        self._run_job(runtime_env.ytdlp_update_command(version or ""), {}, "ytdlp",
                      [("ytdlp", tr("Update yt-dlp"))], tr("Updating yt-dlp…"))

    def update_model(self):
        if self.worker:
            return
        model = self.model_var.get()
        self._run_job(build_model_update_command(model), {}, "model",
                      [("model", tr("Download model {model}", model=model))],
                      tr("Downloading model {model}…", model=model))

    def translator_status(self) -> Tuple[str, str]:
        """(text, color) for the translation model in the settings."""
        model = self.translator_code()
        if translator_files.is_installed(model):
            return tr("Downloaded"), T.SUCCESS
        size = tr(" (about {size:.1f} GB)", size=translator_files.missing_size_gb(model))
        if translator_files.MODELS[model].path.is_file():
            return tr("Translation tool missing{size}", size=size), T.WARNING
        return tr("Not downloaded{size}", size=size), T.FG_MUTED

    def download_translator(self):
        if self.worker:
            return
        self._run_job(translator_files.install_command(self.translator_code()), {}, "translator",
                      [("translate", tr("Download translation model"))], tr(
                          "Downloading the translation tool and model…"))

    def open_settings(self, tab: Optional[str] = None):
        import settings_window
        if self.settings_window:
            if tab:
                self.settings_window.tab_var.set(tab)
            self.settings_window.win.lift()
            return
        self.settings_window = settings_window.SettingsWindow(self, tab or "general")

    def _refresh_settings_window(self):
        if self.settings_window:
            self.settings_window.refresh()

    def set_theme(self, name: str):
        if name != T.name:
            self.settings.theme = name
            self._change_appearance()

    def set_language(self, choice: str):
        if choice != self.settings.ui_language:
            self.settings.ui_language = choice
            self._change_appearance()

    def _change_appearance(self):
        tab = self.settings_window.tab_var.get() if self.settings_window else None
        if self.settings_window:
            self.settings_window.close()
        self._save_settings()
        self._rebuild_ui()
        if tab:
            self.open_settings(tab)

    def _rebuild_ui(self):
        """Rebuild the page for a new theme or language, then restore its state.

        Widgets read their colors and texts when they are created.
        """
        log = self.log_pane.snapshot()
        progress = self.progress.snapshot()
        log_open = self.log_section.opened
        running = self.worker is not None
        self._page.destroy()
        T.apply(self.settings.theme)
        i18n.use(self.settings.ui_language)
        self._error = i18n.retranslate(self._error)
        self.quality_preset_var.set(preset_label(self.model_var.get()))
        self.root.configure(bg=T.BG_BASE)
        self._build_ui()
        self.log_section.set_opened(log_open)
        self.log_pane.restore(log)
        self.progress.restore(progress)
        self.error_label.configure(text=self._error)
        self._refresh_ui()
        if running:
            self._set_running(True)

    # ── Input and output ──────────────────────────────────────────

    def _paste_url(self):
        try:
            self.url_var.set(self.root.clipboard_get().strip())
        except Exception:
            pass

    def _move_url_to_file(self):
        self.file_var.set(self.url_var.get().strip())
        self.url_var.set("")
        self.source_var.set("file")

    def _choose_file(self):
        path = filedialog.askopenfilename(
            title=tr("Choose a video, audio or subtitle file"),
            filetypes=_translated(SOURCE_FILETYPES))
        if path:
            self.file_var.set(str(Path(path)))

    def _choose_dir(self):
        path = filedialog.askdirectory(initialdir=self.out_dir_var.get() or None)
        if path:
            self.out_dir_var.set(path)

    def _open_dir(self):
        path = self.out_dir_var.get()
        if path and Path(path).exists():
            os.startfile(path)

    def open_logs(self):
        LOG_DIR.mkdir(exist_ok=True)
        os.startfile(LOG_DIR)

    def clear_logs(self):
        files = log_files()
        if not files:
            return
        if messagebox.askyesno(
            tr("Clear logs"),
            tr("Delete {count} log files? This cannot be undone.\n\n"
               "Only logs made by this program are deleted, not videos or subtitles.",
               count=len(files)), default="no",
            parent=self._settings_parent(),
        ):
            for path in files:
                try:
                    path.unlink()
                except OSError:
                    continue  # open in another program; left for next time
        self._refresh_settings_window()

    # ── Running ───────────────────────────────────────────────────

    def _validate(self) -> str:
        """The error to show above the start button, or an empty string."""
        env = self.env
        if env is not None and env.state != "ok":
            return tr("Not installed yet; click the status at the top right to install")
        if self.source_var.get() == "url":
            kind = describe_url(self.url_var.get())
            if kind == "empty":
                return tr("Paste a URL first")
            if kind == "file":
                return tr("This is a file on this computer; use the Local file tab")
            if self.cookies_code() == "file":
                problem = cookies_file.find_problem(self.cookies_file_var.get())
                if problem:
                    return tr("Cookies: {problem} (Settings → Download)", problem=problem)
        else:
            path = self.file_var.get().strip()
            if not path:
                return tr("Choose a file first")
            if not Path(path).is_file():
                return tr("File not found")
        if not self.out_dir_var.get().strip():
            return tr("Choose where to save")
        if self._is_translating_srt():
            if translate.is_translated(Path(path), self.translate_code()):
                return tr("These subtitles are already translated; choose the original ones")
            return "" if self.translate_code() else tr("Choose a language under Translate")
        media, subtitles = self._wanted_outputs()
        if not (media or subtitles):
            return tr("Select at least one output")
        return ""

    def _steps_for_run(self) -> List[Tuple[str, str]]:
        if self._is_translating_srt():
            return [("translate", tr("Translate"))]
        steps = [("download", tr("Download"))] if self.source_var.get() == "url" else []
        if self.transcribe_var.get():
            steps.append(("transcribe", tr("Transcribe")))
            if self._needs_translation():
                steps.append(("translate", tr("Translate")))
        return steps

    def _on_start_clicked(self):
        if self.worker:
            return
        error = self._validate()
        if error:
            self._show_error(error)
            return
        self._clear_error()
        out_dir = self.out_dir_var.get().strip()
        try:
            Path(out_dir).mkdir(parents=True, exist_ok=True)
        except OSError as e:  # such as a USB drive that is no longer connected
            self._show_error(tr("Cannot save there: {error}", error=e.strerror))
            return
        self._sync_job_options()
        self._save_settings()
        url_tab = self.source_var.get() == "url"
        target = (self.url_var if url_tab else self.file_var).get().strip()
        command, env = self._build_command(target, out_dir)
        if "COOKIES_FILE" in env:
            try:
                self._cookie_copy = cookies_file.make_copy(env["COOKIES_FILE"])
            except OSError as e:
                self._show_error(tr("Cannot read cookies.txt: {error}", error=e.strerror))
                return
            env["COOKIES_FILE"] = str(self._cookie_copy)
        self._run_job(command, env, "run", self._steps_for_run(), tr("Working…"))

    def _run_job(self, command: list, env: dict, job: str, steps, message: str):
        """job: run (download, transcribe), model (download it), install (runtime environment),
        ytdlp (update it), translator (download its model) or merge (a partly recorded stream).
        """
        self._job = job
        self._log_lines = []
        self._error_lines: List[str] = []
        self.log_pane.clear()
        self._cancelled = False
        self._started_at = time.time()
        self._elapsed = 0
        self._result = None
        self._recording = None
        self._has_run = True
        self.worker = DownloadWorker(
            command, env, self._receive_log_line, self._receive_job_result)
        self.progress.set_steps(steps)
        self.progress.start_step(steps[0][0])
        self.progress.set_message(message, "running")
        self._set_running(True)
        self._layout()
        self._fit_window_to_content()
        self.worker.start()
        self._update_elapsed_time()

    def _set_running(self, running: bool):
        self.start_btn.set_disabled(running)
        self.source_switch.set_disabled(running)
        if running:
            self.cancel_btn.pack(side="right", padx=(0, T.SPACE_2))
        else:
            self.cancel_btn.pack_forget()
        self._refresh_settings_window()

    def _update_elapsed_time(self):
        if self.worker and self.worker.is_alive():
            minutes, seconds = divmod(self._elapsed, 60)
            self.progress.set_time(tr(
                "Elapsed {minutes:02d}:{seconds:02d}", minutes=minutes, seconds=seconds))
            self._elapsed += 1
            self._timer_id = self.root.after(1000, self._update_elapsed_time)

    def _on_cancel_clicked(self):
        if not self.worker:
            return
        self._cancelled = True
        self.cancel_btn.set_disabled(True)
        self.progress.set_message(tr("Stopping…"), "running")
        # Stopping all the child processes may take a while; in the background it does not block
        # the window.
        threading.Thread(target=self.worker.kill, daemon=True).start()

    def _remove_cookie_copy(self):
        if self._cookie_copy:
            try:
                self._cookie_copy.unlink(missing_ok=True)
            except OSError:
                pass  # remove_stale_copies tries again at the next start
            self._cookie_copy = None

    def _on_close(self):
        if self.worker:
            if not messagebox.askyesno(
                    tr("Close yt-subtitler"), tr("A job is still running. Stop it and close?")):
                return
            if self.worker:
                self.worker.kill()
        self._remove_cookie_copy()
        # The other fields still hold what was last saved, so this only adds the window size.
        try:
            self.settings.save()
        except OSError:
            pass
        self.root.destroy()

    def _build_command(self, url: str, out_dir: str) -> Tuple[list, dict]:
        """The (command, environment variables) for this job."""
        glossary = {term: translated for term, translated in parse_vocabulary(
            self.vocabulary_var.get()) if translated}
        translation = {"TRANSLATE": self.translate_code(),
                       "TRANSLATE_MODEL": self.translator_code(),
                       "TRANSLATE_GLOSSARY": json.dumps(glossary, ensure_ascii=False)}
        if is_srt(url) and Path(url).is_file():
            env = {"OUT_DIR": out_dir, "DEVICE": "cuda" if self.use_gpu_var.get() else "cpu"}
            return [str(runtime_env.PYTHON), str(PROJECT_DIR / "translate.py"),
                    str(Path(url).resolve())], {**env, **translation}
        playlist_items = self.playlist_items_var.get().strip()
        transcribe = self.transcribe_var.get()
        lang_code = LANGUAGE_MAP.get(self.language_var.get(), "")
        use_gpu = self.use_gpu_var.get()
        # Without transcribing there is no "after"
        delete_after = self.delete_media_after_var.get() and transcribe
        # If the media is deleted after transcribing, audio is enough.
        download_video = self.download_video_var.get() and not delete_after
        local_file = Path(url) if Path(url).is_file() else None
        if local_file:
            playlist_items = ""
            delete_after = False

        env = {"OUT_DIR": out_dir, "DOWNLOAD_VIDEO": _bool_text(download_video)}
        if not local_file:
            if self.cookies_code() == "firefox" and self.firefox_profile:
                env["COOKIES_FROM_BROWSER"] = "firefox"
            elif self.cookies_code() == "file":
                env["COOKIES_FILE"] = self.cookies_file_var.get()
        if download_video:
            env["VIDEO_QUALITY"] = self.video_quality_var.get()
        if transcribe:
            env.update(_transcribe_env_vars(
                self.model_var.get(), use_gpu, self.compute_type_var.get(),
                self.beam_size_var.get(), lang_code, delete_after))
            hotwords = used_vocabulary(self.vocabulary_var.get())
            if hotwords:
                env["HOTWORDS"] = " ".join(hotwords)
            if self.translate_code():
                env.update(translation)
        script = "transcribe.py" if transcribe else "downloader.py"
        command = [str(runtime_env.PYTHON), str(PROJECT_DIR / script)]
        if playlist_items:
            command += ["--playlist-items", playlist_items]
        return command + ["--", str(local_file.resolve()) if local_file else url], env

    # ── Log and results ───────────────────────────────────────────

    def _receive_log_line(self, line: str):
        self.root.after(0, self._show_log_line, line)

    def _show_log_line(self, line: str):
        timestamp, message, kind = parse_log_line(line)
        self.log_pane.append(message, kind, timestamp)
        self._log_lines.append(f"[{timestamp}] {message}")
        if error_help.is_relevant(line):
            self._error_lines.append(line)
        if self._job not in ("run", "translator") or not self.worker:
            return
        step, percent = progress_from_line(message)
        if step and percent is None:
            self.progress.start_step(step)
        elif step and self.progress.active() == step:
            self.progress.set_percent(percent)

    def _receive_job_result(self, success: bool):
        self.root.after(0, self._finish_job, success)

    def _finish_job(self, success: bool):
        self._remove_cookie_copy()
        if self._timer_id:
            self.root.after_cancel(self._timer_id)
            self._timer_id = None
        minutes, seconds = divmod(self._elapsed, 60)
        if self._cancelled:
            self.progress.finish("idle")
            self.progress.set_message(tr("Cancelled"), "idle")
        elif success:
            self.progress.finish("done")
            self.progress.set_message(tr(DONE_TEXT[self._job]), "done")
        else:
            self.progress.finish("error")
            reason = error_help.explain(self._error_lines)
            if reason:
                self.progress.set_message(tr("Failed"), "error")
                self._show_error(reason)
                self._fit_window_to_content()
            else:
                self.progress.set_message(tr("Failed; see the Log below"), "error")
                self.log_section.set_opened(True)
        summary = tr("Took {minutes:02d}:{seconds:02d}", minutes=minutes, seconds=seconds)
        self.log_pane.append(summary, "dim", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self._log_lines.append(summary)
        self.log_pane.set_footer(self._save_log())
        self.worker = None
        self._set_running(False)
        self.cancel_btn.set_disabled(False)
        self._refresh_model_status()
        self._sync_translate_hint()
        # Also after a failure or a cancel: it may be half installed
        if self._job in ("install", "ytdlp"):
            self.recheck_environment()
        elif self._job in ("run", "merge") and success and not self._cancelled:
            self._find_result()
        elif self._job in ("run", "merge"):
            # If merging failed or was cancelled, the pieces are older than this job.
            self._offer_merge(self._started_at if self._job == "run" else 0)

    def _save_log(self) -> str:
        name = datetime.now().strftime(LOG_NAME)
        try:
            LOG_DIR.mkdir(exist_ok=True)
            (LOG_DIR / name).write_text("\n".join(self._log_lines) + "\n", encoding="utf-8")
        except OSError as e:
            return tr("Could not save the log: {error}", error=e)
        return f"logs/{name}"

    def _find_result(self):
        out_dir = self.out_dir_var.get().strip()
        media = newest_media_since(out_dir, self._started_at)
        srt = newest_file_since(out_dir, self._started_at, {".srt"})
        if media or srt:
            self._result = (media, srt)
            self._render_result()
            self._layout()

    def _offer_merge(self, since: float):
        self._recording = live_merge.find_unmerged(self.out_dir_var.get().strip(), since)
        if self._recording:
            self._render_result()
            self._layout()
            self._fit_window_to_content()

    def _merge_recording(self):
        if self._recording and not self.worker:
            self._clear_error()
            self._run_job(live_merge.merge_command(self._recording), {}, "merge",
                          [("merge", tr("Merge"))], tr("Merging…"))

    def _render_result(self):
        for child in self.result_row.winfo_children():
            child.destroy()
        if self._recording and not self._result:
            name = self._recording.output.name.removesuffix(live_merge.output_suffix())
            Text(self.result_row, tr(
                "Partly recorded stream: {name}", name=shorten_path(name, 50))).pack(
                side="left", fill="x", expand=True)
            Button(self.result_row, tr("Merge into a video"), self._merge_recording,
                   variant="secondary", size="sm").pack(side="left", padx=(T.SPACE_2, 0))
        if not self._result:
            return
        media, srt = self._result
        shown = srt or media
        Text(self.result_row, f"✓ {shorten_path(shown.name, 60)}", fg=T.SUCCESS).pack(
            side="left", fill="x", expand=True)
        buttons = [(tr("Open folder"), self._show_result_in_folder, "ghost")]
        if srt:
            buttons.append((tr("Open subtitles"), lambda: os.startfile(srt), "secondary"))
        if media and not srt:
            buttons.append((tr("Transcribe this file"), self._use_result_as_input, "secondary"))
        for text, command, variant in buttons:
            Button(self.result_row, text, command, variant=variant, size="sm").pack(
                side="left", padx=(T.SPACE_2, 0))

    def _show_result_in_folder(self):
        path = next((shown for shown in self._result or () if shown and shown.exists()), None)
        if path:
            subprocess.Popen(f'explorer /select,"{path}"')

    def _use_result_as_input(self):
        media = self._result[0] if self._result else None
        if not media:
            return
        self.file_var.set(str(media))
        self.source_var.set("file")


def main():
    root = tk.Tk()
    try:
        App(root)
    except Exception:
        # With pythonw there is no console, so the error would otherwise be invisible.
        messagebox.showerror("yt-subtitler", traceback.format_exc())
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
