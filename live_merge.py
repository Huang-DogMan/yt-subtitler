"""Merge a partly recorded live stream into a playable video.

While recording, yt-dlp keeps video and audio apart (<name>.f248.mkv, <name>.f140.mkv) and merges
them at the end, so cancelling leaves the two pieces. They are joined here without re-encoding, and
kept, so recording can continue later from the same URL.
"""
import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

import i18n
from i18n import tr
from runtime_env import PYTHON

logger = logging.getLogger(__name__)

# Never plain <name>.mkv: yt-dlp would take a resumed recording for finished.
_SUFFIX = " [incomplete].mp4"
_PIECE = re.compile(r"(.+)\.f[\w-]+\.(?:mp4|mkv|webm|m4a)")


def output_suffix() -> str:
    return tr(_SUFFIX)


class Recording(NamedTuple):
    output: Path
    pieces: List[Path]


def find_unmerged(out_dir: str, since: float = 0) -> Optional[Recording]:
    """The newest unmerged recording in the folder; those last written before since (epoch seconds)
    do not count."""
    groups: Dict[str, List[Path]] = {}
    try:
        for path in Path(out_dir).iterdir():
            match = _PIECE.fullmatch(path.name)
            if match and path.is_file() and path.stat().st_size:
                groups.setdefault(match.group(1), []).append(path)
        found = []
        for stem, pieces in groups.items():
            written = max(piece.stat().st_mtime for piece in pieces)
            # If recording continued after a merge, the old merged file no longer counts.
            outputs = [Path(out_dir) / f"{stem}{suffix}" for suffix in i18n.variants(_SUFFIX)]
            merged = any(output.exists() and output.stat().st_mtime >= written
                         for output in outputs)
            if len(pieces) > 1 and not merged and written >= since:
                found.append((written, Recording(
                    Path(out_dir) / f"{stem}{output_suffix()}", sorted(pieces))))
    except OSError:
        return None
    return max(found, key=lambda item: item[0])[1] if found else None


def merge_command(recording: Recording) -> List[str]:
    return [str(PYTHON), str(Path(__file__).resolve()), str(recording.output),
            *map(str, recording.pieces)]


def _stream_types(path: Path) -> set:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    streams = json.loads(result.stdout or "{}").get("streams", [])
    return {stream.get("codec_type") for stream in streams}


def merge(output: Path, pieces: List[Path]) -> None:
    # Recording again in another quality leaves several video files; use the largest, which has the
    # most.
    pieces = sorted(pieces, key=lambda piece: piece.stat().st_size, reverse=True)
    types = {piece: _stream_types(piece) for piece in pieces}
    video = next((piece for piece in pieces if "video" in types[piece]), None)
    audio = next((piece for piece in pieces if types[piece] == {"audio"}), None)
    if not video or not audio:
        raise RuntimeError(tr("The video or audio is still empty, so they cannot be merged"))
    logger.info(tr("Merging video: %s"), video.name)
    logger.info(tr("Merging audio: %s"), audio.name)
    temporary = output.with_name(output.name + ".part")
    try:
        # -copyts: the two may start seconds apart, and their own times keep them in sync.
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-copyts", "-i", str(video), "-i", str(audio),
             "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", "-avoid_negative_ts", "make_zero",
             "-f", "mp4", str(temporary)], check=True)
        temporary.replace(output)
    except subprocess.CalledProcessError as e:
        raise RuntimeError(tr("Merging failed; the recorded files are still there")) from e
    finally:
        temporary.unlink(missing_ok=True)
    logger.info(tr("Merge finished: %s"), output.name)


def main() -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s - %(levelname)s - %(message)s")
    try:
        merge(Path(sys.argv[1]), [Path(arg) for arg in sys.argv[2:]])
    except Exception as e:
        logger.error(tr("Failed: {error}", error=e))
        sys.exit(1)


if __name__ == "__main__":
    main()
