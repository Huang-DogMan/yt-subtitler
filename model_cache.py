"""Whether a model in the Hugging Face cache can be used.

Only the standard library is used, so the GUI can call it before anything is installed.
"""
import os
from pathlib import Path

# models not published by Systran
OTHER_REPOS = {"large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}
REQUIRED_FILES = ("config.json", "model.bin", "tokenizer.json")


def hub_dir() -> Path:
    """The same rules as huggingface_hub, so a cache moved with an environment variable is
    found."""
    home = os.getenv("HF_HOME") or os.path.join(
        os.getenv("XDG_CACHE_HOME") or "~/.cache", "huggingface")
    hub = (os.getenv("HF_HUB_CACHE") or os.getenv("HUGGINGFACE_HUB_CACHE")
           or os.path.join(home, "hub"))
    return Path(os.path.expandvars(os.path.expanduser(hub)))


def repo_id(model: str) -> str:
    return OTHER_REPOS.get(model, f"Systran/faster-whisper-{model}")


def model_dir(model: str) -> Path:
    return hub_dir() / f"models--{repo_id(model).replace('/', '--')}"


def is_complete(repo: Path) -> bool:
    """Whether the version refs/main points to has all its files, readable on Windows."""
    try:
        revision = (repo / "refs" / "main").read_text(encoding="utf-8").strip()
        snapshot = repo / "snapshots" / revision
        return bool(revision) and all(
            (snapshot / name).is_file() and (snapshot / name).stat().st_size > 0
            for name in REQUIRED_FILES)
    except OSError:
        return False
