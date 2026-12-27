"""Files for translating: the llama.cpp program in runtime/, and the models in the shared Hugging
Face cache, where other programs can use them too.

They are downloaded at the first translation, or ahead of time in the settings (python
translator_files.py <model code>). Versions and SHA-256 are fixed, so an incomplete or replaced
download is never used, and as models are several GB, an interrupted one continues where it
stopped. Only the standard library is used, because the GUI imports this too.
"""
import hashlib
import os
import shutil
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, List, NamedTuple

import model_cache
from i18n import tr
from runtime_env import RUNTIME_DIR, console_python

LLAMA_TAG = "b13721"
LLAMA_URL = f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA_TAG}/"
LLAMA_ZIPS = {
    f"llama-{LLAMA_TAG}-bin-win-cuda-12.4-x64.zip":
        "c68e38aee54703a93b327d2bccf7b2ca6cb10218a5f003310459ff83c7f1fa45",
    "cudart-llama-bin-win-cuda-12.4-x64.zip":
        "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6",
}
TOOL_SIZE_GB = 0.8  # download size

LLAMA_DIR = RUNTIME_DIR / f"llama-{LLAMA_TAG}"
SERVER = LLAMA_DIR / "llama-server.exe"


class Model(NamedTuple):
    label: str
    size_gb: float
    repo: str
    revision: str
    filename: str
    sha256: str

    @property
    def cache_dir(self) -> Path:
        return model_cache.hub_dir() / f"models--{self.repo.replace('/', '--')}"

    @property
    def path(self) -> Path:
        return self.cache_dir / "snapshots" / self.revision / self.filename

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.filename}"


MODELS = {
    "plamo-8b": Model(
        "PLaMo 8B", 5.3, "pfnet/plamo-3-translate-8b-GGUF",
        "ac627e5679d01c716bddea731fa310a1b57f1d43", "plamo-3-translate-8b-Q4_K_M.gguf",
        "94e5d3f91b421f7c8900ddaac27b11a19f7441426c954bbb25a2fd60a1640187"),
    "gemma-12b": Model(
        "Gemma 4 12B", 7.1, "unsloth/gemma-4-12b-it-GGUF",
        "fc034cfff751157913579611efad8462ac1be606", "gemma-4-12b-it-Q4_K_M.gguf",
        "0a270ec9fe6b34f4a0d33992b6135117b484ebc4766ab76b51d4ae8c457e4c42"),
    "plamo-2b": Model(
        "PLaMo 2B", 1.8, "pfnet/plamo-3-translate-2b-GGUF",
        "784723518cc5a92bdca184a79b4b9934c9543b2d", "plamo-3-translate-2b-Q4_K_M.gguf",
        "1ffd9073afcc70e35ccc942428aa2b73d7aa2b9ea779bf504b775369e0276c13"),
}
DEFAULT_MODEL = "plamo-8b"


def model_from_env() -> str:
    model = os.getenv("TRANSLATE_MODEL", "").strip() or DEFAULT_MODEL
    if model not in MODELS:
        raise ValueError(tr("TRANSLATE_MODEL must be one of {choices}: {value}",
                            choices=", ".join(MODELS), value=model))
    return model


def is_installed(model: str) -> bool:
    return SERVER.is_file() and MODELS[model].path.is_file()


def missing_size_gb(model: str) -> float:
    """How many GB are left to download, not counting a part that is already there."""
    return ((0 if SERVER.is_file() else TOOL_SIZE_GB)
            + (0 if MODELS[model].path.is_file() else MODELS[model].size_gb))


def install_command(model: str) -> List[str]:
    return [console_python(), str(Path(__file__).resolve()), model]


def download_file(url: str, target: Path, sha256: str, label: str,
                  log: Callable[[str], None]) -> None:
    """Download to target through a .part file, renamed once its checksum is right, so target is
    always complete."""
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    digest = hashlib.sha256()
    done = 0
    if part.exists():
        with part.open("rb") as file:
            while chunk := file.read(1024 * 1024):
                digest.update(chunk)
                done += len(chunk)
    if digest.hexdigest() != sha256:
        request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
        try:
            response = urllib.request.urlopen(request, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code == 416:  # the .part is too long or wrong; start over next time
                part.unlink()
            raise
        with response:
            if done and response.status != 206:  # the server cannot resume, so start over
                digest, done = hashlib.sha256(), 0
            total = done + int(response.headers.get("Content-Length") or 0)
            reported = -5
            with part.open("ab" if done else "wb") as file:
                while chunk := response.read(1024 * 1024):
                    file.write(chunk)
                    digest.update(chunk)
                    done += len(chunk)
                    percent = min(100, done * 100 // total)
                    if percent >= reported + 5:
                        reported = percent - percent % 5
                        log(tr("Downloading the {label}: {percent}% of {total:.1f} GB",
                               label=label, percent=reported, total=total / 1e9))
        if done < total:
            raise OSError(tr("The {label} download was interrupted; trying again "
                             "continues from there", label=label))
    if digest.hexdigest() != sha256:
        part.unlink()
        raise RuntimeError(tr("The {label} has a wrong checksum and was deleted; "
                              "please try again", label=label))
    os.replace(part, target)


def download_missing(model: str, log: Callable[[str], None]) -> None:
    """Download whatever is missing."""
    if not SERVER.is_file():
        staging = RUNTIME_DIR / "llama.tmp"
        shutil.rmtree(staging, ignore_errors=True)
        archives = []
        for name, sha256 in LLAMA_ZIPS.items():
            archive = RUNTIME_DIR / name
            if not archive.is_file():
                download_file(LLAMA_URL + name, archive, sha256, tr("translation tool"), log)
            archives.append(archive)
        for archive in archives:
            with zipfile.ZipFile(archive) as bundle:
                bundle.extractall(staging)
        shutil.rmtree(LLAMA_DIR, ignore_errors=True)
        os.replace(staging, LLAMA_DIR)
        for archive in archives:
            archive.unlink()
    chosen = MODELS[model]
    if not chosen.path.is_file():
        download_file(chosen.url, chosen.path, chosen.sha256, tr("Translation model"), log)
    # Without refs/main, other programs cannot find the model offline. An existing one is theirs.
    main_ref = chosen.cache_dir / "refs" / "main"
    if not main_ref.exists():
        main_ref.parent.mkdir(parents=True, exist_ok=True)
        main_ref.write_text(chosen.revision, encoding="utf-8")


def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODEL
    if model not in MODELS:
        print(tr("Error: No such translation model: {model} (available: {choices})",
                 model=model, choices=", ".join(MODELS)))
        return 2
    try:
        download_missing(model, print)
    except (OSError, RuntimeError, zipfile.BadZipFile) as e:
        print(tr("Error: Download failed: {error}", error=e))
        return 1
    print(tr("Translation model download finished"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
