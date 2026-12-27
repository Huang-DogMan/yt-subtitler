"""Download without transcribing: what the GUI runs when only the media file is wanted."""
import argparse
import logging
import sys
from pathlib import Path

from i18n import tr
from media_downloader import QUALITIES, MediaConfig, MediaDownloader

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger(__name__)


def parse_config() -> MediaConfig:
    """Settings come from environment variables; command-line arguments override them."""
    env = MediaConfig.env_values(download_video=True)
    parser = argparse.ArgumentParser(description="yt-subtitler downloader")
    parser.add_argument("url_or_path", metavar="url")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--quality", dest="video_quality", choices=QUALITIES)
    parser.add_argument("--cookies-from-browser")
    parser.add_argument("--cookies", dest="cookies_file")
    parser.add_argument("--playlist-items", default="",
                        help=tr("Playlist items, such as 1-10 or 1,3,5-7 (empty = all)"))
    parser.add_argument("--audio-only", dest="download_video", action="store_false",
                        help=tr("Download audio only (m4a)"))
    parser.set_defaults(**env)
    return MediaConfig(**vars(parser.parse_args()))


def main() -> None:
    config = parse_config()
    config.out_dir.mkdir(parents=True, exist_ok=True)
    config.log_media()

    try:
        downloader = MediaDownloader(config)
        downloader.download_media()
        downloader.check_complete()
        logger.info(tr("Done"))
    except Exception as e:
        logger.error(tr("Failed: {error}", error=e))
        sys.exit(1)


if __name__ == "__main__":
    main()
