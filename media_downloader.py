"""Download media: yt-dlp turns a URL into files (or a local file is used as it is).

Shared by downloader.py (download only) and transcribe.py (download and transcribe).
"""
import json
import logging
import os
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from i18n import tr
from ytdlp_common import (
    COMMON_FLAGS, OUTPUT_TEMPLATE, VIDEO_OUTPUT_TEMPLATE, cookies_args, env_bool,
)

logger = logging.getLogger(__name__)

MEDIA_SUFFIXES = {".mp4", ".mkv", ".webm", ".avi", ".m4a", ".mp3"}
THUMBNAIL_SUFFIXES = (".webp", ".jpg", ".jpeg", ".png")
QUALITIES = ("best", "1080p", "720p", "480p", "360p")


@dataclass(kw_only=True)
class MediaConfig:
    """Settings for downloading; TranscriptionConfig in transcribe.py adds the rest."""

    url_or_path: str
    out_dir: Path
    playlist_items: str = ""
    download_video: bool = False
    video_quality: str = "best"
    cookies_file: str = ""
    cookies_from_browser: str = ""

    @staticmethod
    def env_values(download_video: bool) -> Dict[str, Any]:
        """Settings from the environment; download_video is the default when DOWNLOAD_VIDEO is not
        set."""
        return {
            "out_dir": Path(os.getenv("OUT_DIR", str(Path.home() / "yt-subtitler/output"))),
            "download_video": env_bool("DOWNLOAD_VIDEO", download_video),
            "video_quality": os.getenv("VIDEO_QUALITY", "best"),
            "cookies_file": os.getenv("COOKIES_FILE", ""),
            "cookies_from_browser": os.getenv("COOKIES_FROM_BROWSER", ""),
        }

    def is_local_input(self) -> bool:
        return Path(self.url_or_path).exists()

    def log_media(self) -> None:
        logger.info(tr("  Input: {url_or_path}", url_or_path=self.url_or_path))
        logger.info(tr("  Output folder: {out_dir}", out_dir=self.out_dir))
        logger.info(tr("  Download video: {answer}",
                       answer=tr("yes") if self.download_video else tr("no")))
        logger.info(tr("  Video quality: {video_quality}", video_quality=self.video_quality))


def list_media_files(out_dir: Path) -> set:
    return {path for path in out_dir.glob("*") if path.suffix.lower() in MEDIA_SUFFIXES}


def delete_file(path: Path, label: str) -> None:
    try:
        path.unlink()
        logger.info(tr("Deleted {label}: {name}", label=label, name=path.name))
    except OSError as e:
        logger.warning(tr("Could not delete {label}: {error}", label=label, error=e))


class CommandRunner:

    @staticmethod
    def run_command(command: List[str], capture_output: bool = False,
                    check: bool = True) -> subprocess.CompletedProcess:
        logger.info(tr("Running: {command}", command=" ".join(command)))

        try:
            if capture_output:
                result = subprocess.run(command, capture_output=True, text=True, check=check)
            else:
                result = subprocess.run(command, check=check)
            return result
        except subprocess.CalledProcessError as e:
            logger.error(tr("Command failed: {error}", error=e))
            raise
        except Exception as e:
            logger.error(tr("Could not run the command: {error}", error=e))
            raise


class VideoInfoExtractor:

    @staticmethod
    def get_video_info(url: str, cookies_file: str = "", cookies_from_browser: str = "") -> dict:
        try:
            command = [
                "yt-dlp",
                "--dump-json",
                "--no-playlist",
            ]
            command.extend(cookies_args(cookies_from_browser, cookies_file))
            command.extend(["--", url])  # a video ID may start with "-", like an option
            result = CommandRunner.run_command(command, capture_output=True, check=False)

            if result.returncode == 0:
                return json.loads(result.stdout)
            else:
                logger.warning(tr("Could not get the video information"))
                return {}
        except Exception as e:
            logger.warning(tr("Error while getting the video information: {error}", error=e))
            return {}


class FormatSelector:

    @staticmethod
    def get_video_format_with_ext(quality: str) -> str:
        if quality == "best":
            return "bestvideo*+bestaudio/bestvideo+bestaudio/best[vcodec!=none]/bestvideo"
        else:
            height = quality.replace("p", "")
            return (
                f"bestvideo*[height<={height}]+bestaudio/"
                f"bestvideo[height<={height}]+bestaudio/"
                f"best[height<={height}][vcodec!=none]/"
                f"bestvideo[height<={height}]"
            )


class MediaDownloader:

    def __init__(self, config: MediaConfig):
        self.config = config
        self.command_runner = CommandRunner()
        self.download_incomplete = False
        # Files this job made itself, the only ones that may be deleted afterwards
        self.created: Set[Path] = set()
        self._images_before: Set[Path] = set()
        self._reported_files_path: Optional[Path] = None

    def _report_files_args(self) -> List[str]:
        """Ask yt-dlp to write the final path of every file it handled to a temporary file.

        Comparing the folder before and after is not enough: for a URL downloaded earlier, yt-dlp
        skips the existing file, which would look like a failed download. Its own report lists
        both.
        """
        if self._reported_files_path is None:
            fd, name = tempfile.mkstemp(prefix="yt-subtitler-files-", suffix=".txt")
            os.close(fd)
            self._reported_files_path = Path(name)
        return ["--print-to-file", "after_move:filepath", str(self._reported_files_path)]

    def _read_reported_files(self) -> List[Path]:
        """Read the files yt-dlp reported and delete the report; empty if it cannot be read."""
        path, self._reported_files_path = self._reported_files_path, None
        if path is None:
            return []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            return []
        finally:
            path.unlink(missing_ok=True)
        return [Path(line.strip()) for line in lines if line.strip()]

    def _cookies_args(self) -> List[str]:
        return cookies_args(self.config.cookies_from_browser, self.config.cookies_file)

    def check_complete(self) -> None:
        """Called after the downloaded files are processed: missing playlist items make the job
        fail."""
        if self.download_incomplete:
            raise RuntimeError(tr("Some playlist items failed to download; the finished ones "
                                  "were still processed"))

    def download_media(self) -> List[Tuple[Path, str]]:
        if self.config.is_local_input():
            return [self._handle_local_file()]
        else:
            return self._download_from_url()

    def _handle_local_file(self) -> Tuple[Path, str]:
        media_path = Path(self.config.url_or_path).resolve()
        base_name = media_path.stem
        logger.info(tr("Using local file: {media_path}", media_path=media_path))
        return media_path, base_name

    def _is_playlist(self) -> bool:
        return bool(self.config.playlist_items) or self._is_playlist_url()

    def _is_playlist_url(self) -> bool:
        url = self.config.url_or_path
        return 'list=' in url or '/playlist' in url

    def _archive_args(self) -> List[str]:
        archive_file = str(self.config.out_dir / "downloaded.txt")
        return ["--download-archive", archive_file]

    def new_thumbnails(self, media_path: Path) -> List[Path]:
        """The thumbnails of media_path, without images that were there before the job."""
        thumbnails = [media_path.with_suffix(suffix) for suffix in THUMBNAIL_SUFFIXES]
        return [path for path in thumbnails
                if path.exists() and path.resolve() not in self._images_before]

    def _download_from_url(self) -> List[Tuple[Path, str]]:
        self._images_before = {path.resolve() for path in self.config.out_dir.glob("*")
                               if path.suffix.lower() in THUMBNAIL_SUFFIXES}
        # A stream that is live is recorded from its start, always as video, as it has no audio-
        # only format. Without any information it is treated as a normal video.
        if not self._is_playlist():
            info = VideoInfoExtractor.get_video_info(
                self.config.url_or_path, self.config.cookies_file,
                self.config.cookies_from_browser
            )
            if info.get('is_live'):
                logger.info(tr("This stream is live; recording from its start"))
                before = list_media_files(self.config.out_dir)
                self._record_live()
                return self._find_downloaded_files(before)

        if self.config.download_video:
            return self._download_video()
        return self._download_audio()

    def _run_playlist_with_retry(self, command: List[str], max_retries: int = 5) -> None:
        archive_file = self.config.out_dir / "downloaded.txt"

        for attempt in range(1, max_retries + 1):
            count_before = 0
            if archive_file.exists():
                count_before = len(archive_file.read_text().strip().splitlines())

            result = subprocess.run(command, check=False)

            count_after = 0
            if archive_file.exists():
                count_after = len(archive_file.read_text().strip().splitlines())

            new_downloads = count_after - count_before

            if result.returncode == 0:
                logger.info(tr("Playlist download finished"))
                return

            if new_downloads == 0 and attempt > 1:
                logger.warning(tr("Attempt {attempt} downloaded nothing new; "
                                  "no more retries", attempt=attempt))
                self.download_incomplete = True
                return

            logger.info(tr(
                    "Attempt {attempt} downloaded {count} items and some failed; retrying "
                    "(reading cookies again)...",
                    attempt=attempt, count=new_downloads))

        logger.warning(tr("Reached the retry limit ({max_retries}); "
                          "stopping", max_retries=max_retries))
        self.download_incomplete = True

    def _download_video(self) -> List[Tuple[Path, str]]:
        logger.info(tr("Downloading video ({video_quality})...",
                       video_quality=self.config.video_quality))
        before = list_media_files(self.config.out_dir)

        try:
            command = self._build_video_download_command()
            if self._is_playlist():
                self._run_playlist_with_retry(command)
            else:
                self.command_runner.run_command(command)
            return self._find_downloaded_files(before)
        except Exception as e:
            logger.warning(tr("The video download failed: {error}", error=e))
            raise RuntimeError(tr("The video download failed")) from e

    def _append_common_args(self, command: List[str], out_template: str,
                            with_cookies: bool = True) -> None:
        # The folder goes in -P: --trim-filenames counts the whole -o path, and a long Windows path
        # would leave only a few characters for the name.
        command.extend(["-P", str(self.config.out_dir), "-o", out_template])
        command.extend(self._report_files_args())
        if with_cookies:
            command.extend(self._cookies_args())
        if self._is_playlist():
            command.extend(self._archive_args())
        if self.config.playlist_items:
            command.extend(["--playlist-items", self.config.playlist_items])
        elif not self._is_playlist_url():
            command.append("--no-playlist")
        command.extend(["--", self.config.url_or_path])

    def _download_audio(self) -> List[Tuple[Path, str]]:
        logger.info(tr("Downloading audio..."))
        before = list_media_files(self.config.out_dir)

        command = [
            "yt-dlp",
            "-f", "bestaudio/best",
            "-x",
            "--audio-format", "m4a",
            "--write-thumbnail",
            "--embed-metadata",
            *COMMON_FLAGS,
            "--ignore-errors" if self._is_playlist() else "--abort-on-error",
        ]
        self._append_common_args(command, OUTPUT_TEMPLATE)

        if self._is_playlist():
            self._run_playlist_with_retry(command)
        else:
            self.command_runner.run_command(command)
        return self._find_downloaded_files(before)

    def _build_live_download_command(self, with_cookies: bool = True) -> List[str]:
        # --no-part: write straight to the final file; avoids problems with .part files
        command = [
            "yt-dlp",
            "--live-from-start",
            "--no-part",
            "--fragment-retries", "infinite",
            "--retry-sleep", "5",
            "--write-thumbnail",
            *COMMON_FLAGS,
            "--abort-on-error",
        ]
        self._append_common_args(command, OUTPUT_TEMPLATE, with_cookies)
        return command

    def _run_succeeded(self, command: List[str]) -> bool:
        return self.command_runner.run_command(command, check=False).returncode == 0

    def _record_live(self) -> None:
        """Record a stream that is live. Each step runs only if the one before it failed:

        1. --live-from-start without cookies: public streams need no login, and a stale cookie can
        break them
        2. --live-from-start with cookies: for members-only streams (skipped without a cookie
        source)
        3. a normal download, with cookies
        """
        command = self._build_live_download_command(with_cookies=False)
        if self._run_succeeded(command):
            return

        if self._cookies_args():
            logger.warning(tr("Recording without cookies failed; it may be for members only, so "
                              "retrying with cookies"))
            if self._run_succeeded(self._build_live_download_command()):
                return

        logger.warning(tr("--live-from-start failed; using a normal download"))
        self.command_runner.run_command(self._build_video_download_command())

    def _build_video_download_command(self) -> List[str]:
        format_selector = FormatSelector.get_video_format_with_ext(self.config.video_quality)

        command = [
            "yt-dlp",
            "-f", format_selector,
            "--merge-output-format", "mp4",
            "--write-thumbnail",
            "--embed-metadata",
            *COMMON_FLAGS,
            "--ignore-errors" if self._is_playlist() else "--abort-on-error",
        ]
        self._append_common_args(command, VIDEO_OUTPUT_TEMPLATE)
        return command

    def _find_downloaded_files(self, before: set) -> List[Tuple[Path, str]]:
        """The files of this download; before holds the ones that already existed."""
        reported = [path for path in self._read_reported_files()
                    if path.suffix.lower() in MEDIA_SUFFIXES and path.exists()]
        # Files yt-dlp handled but that already existed (the same URL again) are results too. Items
        # skipped by --download-archive are not reported, so they are not processed twice.
        found = list(dict.fromkeys(reported))
        existed = {path.resolve() for path in before}
        reused = [path for path in found if path.resolve() in existed]
        self.created = set(found) - set(reused)
        if not found:
            # Without a report, use whatever is new. That may include a file another program just
            # saved here, so these are not in created.
            found = [path for path in list_media_files(self.config.out_dir) if path not in before]
        if not found:
            raise FileNotFoundError(tr(
                "No newly downloaded file was found (skipped by the archive, or the "
                "download failed)"))
        found.sort(key=lambda path: (path.stat().st_mtime, path.name))
        if reused:
            logger.info(tr("Found {count} files ({reused} of them downloaded earlier and reused)",
                           count=len(found), reused=len(reused)))
        else:
            logger.info(tr("Found {count} newly downloaded files", count=len(found)))
        return [(path, path.stem) for path in found]
