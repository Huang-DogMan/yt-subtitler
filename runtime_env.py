"""The runtime environment in runtime/: its own Python packages, CUDA libraries, Deno and ffmpeg.

The GUI imports this for paths and commands. Installing runs it as a script:
    python runtime_env.py install [--clean]
Only the standard library is used, because the system Python runs it before anything is installed.
"""
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional

import i18n
from i18n import tr

PROJECT_DIR = Path(__file__).resolve().parent
RUNTIME_DIR = PROJECT_DIR / "runtime"
VENV_DIR = RUNTIME_DIR / "venv"
BIN_DIR = RUNTIME_DIR / "bin"
SCRIPTS_DIR = VENV_DIR / ("Scripts" if os.name == "nt" else "bin")
PYTHON = SCRIPTS_DIR / ("python.exe" if os.name == "nt" else "python")
# Written last, so a half-finished install does not count
READY_FILE = VENV_DIR / "install-complete"

# The Python versions the packages can be installed on; the limit itself is not included.
# onnxruntime, which faster-whisper needs, has no 3.15 version for Windows yet. start_gui.bat
# checks the same.
MIN_PYTHON, PYTHON_LIMIT = (3, 11), (3, 15)

# av<19: faster-whisper does not limit the PyAV version, and av 19 removed the metadata_errors
# argument it passes, so reading audio raises TypeError. Can go once faster-whisper is fixed.
PACKAGES = ["faster-whisper", "av<19", "yt-dlp[default]", "deno"]
# faster-whisper (CTranslate2) needs cuBLAS from CUDA 12 and cuDNN 9 on a GPU.
CUDA_PACKAGES = ["nvidia-cublas-cu12", "nvidia-cudnn-cu12>=9,<10"]
FFMPEG_BASE = "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/"
FFMPEG_ZIP = "ffmpeg-master-latest-win64-gpl.zip"
FFMPEG_TOOLS = ("ffmpeg.exe", "ffprobe.exe")

# The variables the scripts read. The system may have some with the same name (such as LANGUAGE),
# so they are all cleared and only what the GUI sets is kept.
CONFIG_NAMES = (
    "BEAM_SIZE", "COMPUTE_TYPE", "COOKIES_FILE", "COOKIES_FROM_BROWSER", "DELETE_AFTER_TRANSCRIBE",
    "DEVICE", "DOWNLOAD_VIDEO", "HF_HUB_OFFLINE", "HOTWORDS", "LANGUAGE",
    "MODEL_NAME", "OUT_DIR", "TRANSLATE", "TRANSLATE_GLOSSARY",
    "TRANSLATE_MODEL", "VIDEO_QUALITY",
    "PYTHONHOME", "PYTHONPATH",
)


def has_gpu() -> bool:
    """Whether the NVIDIA driver (nvidia-smi) is there; decides what the device "auto" means."""
    return shutil.which("nvidia-smi") is not None


def console_python() -> str:
    """When started with pythonw.exe (no console), scripts need the python.exe next to it."""
    exe = Path(sys.executable)
    sibling = exe.with_name("python.exe")
    return str(sibling if exe.name.lower() == "pythonw.exe" and sibling.exists() else exe)


def is_installed() -> bool:
    return (PYTHON.is_file() and READY_FILE.is_file()
            and all((BIN_DIR / tool).is_file() for tool in FFMPEG_TOOLS))


def child_env(values: Optional[Dict[str, object]] = None) -> Dict[str, str]:
    """The environment for commands run in runtime/: tool and CUDA paths, UTF-8 output and
    values."""
    env = {k: v for k, v in os.environ.items() if k.upper() not in CONFIG_NAMES}
    nvidia = VENV_DIR / "Lib" / "site-packages" / "nvidia"
    paths = [SCRIPTS_DIR, BIN_DIR, nvidia / "cublas" / "bin", nvidia / "cudnn" / "bin"]
    env["PATH"] = os.pathsep.join([*map(str, paths), env.get("PATH", "")])
    env.update(PYTHONUTF8="1", PYTHONUNBUFFERED="1", PYTHONDONTWRITEBYTECODE="1",
               HF_HUB_DISABLE_SYMLINKS_WARNING="1", UI_LANGUAGE=i18n.language)
    env.update({name: str(value) for name, value in (values or {}).items()})
    return env


def install_command(clean: bool = False) -> List[str]:
    command = [console_python(), str(Path(__file__).resolve()), "install"]
    return command + (["--clean"] if clean else [])


def ytdlp_update_command(version: str = "") -> List[str]:
    package = "yt-dlp[default]" + (f"=={version}" if version else "")
    return [str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "--upgrade",
            package]


# ── Installation ──────────────────────────────────────────────


def _run(command: List[str]) -> None:
    subprocess.run(command, check=True, env=child_env())


def _download(url: str, target: Path) -> str:
    """Download to target and return its SHA-256, printing the progress every 10%."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, target.open("wb") as file:
        total = int(response.headers.get("Content-Length") or 0)
        done, reported = 0, 0
        while chunk := response.read(1024 * 1024):
            file.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            percent = done * 100 // total if total else 0
            if percent >= reported + 10:
                reported = percent - percent % 10
                print(tr("  {percent}% of {total:.0f} MB", percent=reported, total=total / 1e6))
    return digest.hexdigest()


def _expected_sha256(checksums: str, name: str) -> str:
    for line in checksums.splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1].lstrip("*") == name:
            return parts[0].lower()
    raise RuntimeError(tr("The checksum list has no {name}", name=name))


def install_ffmpeg() -> None:
    print(tr("Downloading ffmpeg…"))
    BIN_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME_DIR) as folder:
        archive = Path(folder) / FFMPEG_ZIP
        actual = _download(FFMPEG_BASE + FFMPEG_ZIP, archive)
        with urllib.request.urlopen(FFMPEG_BASE + "checksums.sha256", timeout=60) as response:
            expected = _expected_sha256(response.read().decode("utf-8"), FFMPEG_ZIP)
        if actual != expected:
            raise RuntimeError(tr("The ffmpeg download is incomplete (wrong checksum); please "
                                  "try again"))
        with zipfile.ZipFile(archive) as bundle:
            for tool in FFMPEG_TOOLS:
                member = next(n for n in bundle.namelist() if n.endswith(f"/bin/{tool}"))
                temporary = Path(folder) / tool
                with bundle.open(member) as source, temporary.open("wb") as target:
                    shutil.copyfileobj(source, target)
                os.replace(temporary, BIN_DIR / tool)


def install(clean: bool = False) -> None:
    # Checked first, so that a working environment is not deleted for nothing.
    if not MIN_PYTHON <= sys.version_info[:2] < PYTHON_LIMIT:
        raise RuntimeError(tr(
            "This Python version ({version}) is not supported. Install Python {newest} from its "
            "official website and start the program again",
            version="%d.%d" % sys.version_info[:2],
            newest="%d.%d" % (PYTHON_LIMIT[0], PYTHON_LIMIT[1] - 1)))
    READY_FILE.unlink(missing_ok=True)
    if clean and VENV_DIR.exists():
        print(tr("Removing the old environment…"))
        shutil.rmtree(VENV_DIR)
        # The translation tool; downloaded again when needed
        for folder in RUNTIME_DIR.glob("llama-*"):
            if folder.is_dir():
                shutil.rmtree(folder)
    RUNTIME_DIR.mkdir(exist_ok=True)
    print(tr("Creating a separate Python environment…"))
    subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
    packages = PACKAGES + (CUDA_PACKAGES if has_gpu() else [])
    print(tr("Installing packages (about 2 GB with an NVIDIA card)…"))
    _run([str(PYTHON), "-m", "pip", "install", "--disable-pip-version-check", "--upgrade",
          *packages])
    if clean or not all((BIN_DIR / tool).is_file() for tool in FFMPEG_TOOLS):
        install_ffmpeg()
    print(tr("Checking the installation…"))
    _run([str(PYTHON), "-c", "import faster_whisper, yt_dlp"])
    for tool in ("ffmpeg", "ffprobe"):
        subprocess.run([str(BIN_DIR / f"{tool}.exe"), "-version"], check=True,
                       stdout=subprocess.DEVNULL)
    READY_FILE.write_text("ok\n", encoding="utf-8")
    print(tr("Installation finished"))


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] != "install":
        print(tr("Usage: python runtime_env.py install [--clean]"))
        return 2
    try:
        install(clean="--clean" in sys.argv[2:])
    except (OSError, RuntimeError, subprocess.CalledProcessError, StopIteration) as e:
        print(tr("Error: Installation failed: {error}", error=e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
