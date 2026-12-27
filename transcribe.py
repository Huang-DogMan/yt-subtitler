import gc
import json
import os
import sys
import logging
import re
import tempfile
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field
from pathlib import Path

import hallucination
import segments as segment_tools
import translate
import translator_files
import vc_runtime
from i18n import tr
from media_downloader import CommandRunner, MediaConfig, MediaDownloader, delete_file
from ytdlp_common import env_bool

# Child processes then use yt-dlp and ffmpeg from the same runtime environment.
_venv_bin = str(Path(sys.executable).parent)
if _venv_bin not in os.environ.get("PATH", ""):
    os.environ["PATH"] = _venv_bin + os.pathsep + os.environ.get("PATH", "")

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)
TURBO_MODELS = ("large-v3-turbo", "turbo")
# faster-whisper's default of 0.5 takes voices over music for silence and drops them. At 0.15
# Whisper started to repeat itself.
VAD_THRESHOLD = 0.2
TEMPORARY_WAV_SUFFIX = ".yt-subtitler.wav"


@dataclass(kw_only=True)
class TranscriptionConfig(MediaConfig):
    language: Optional[str]
    model_name: str
    compute_type: str
    device: str
    beam_size: int
    delete_after_transcribe: bool = False
    hotwords: str = ""
    translate: str = ""  # empty or a key of translate.SUFFIXES
    glossary: Dict[str, str] = field(default_factory=dict)
    translate_model: str = translator_files.DEFAULT_MODEL


class ConfigParser:

    @staticmethod
    def parse_args() -> Tuple[str, Optional[str], str, Optional[str]]:
        import argparse as _ap
        parser = _ap.ArgumentParser(description="yt-subtitler transcriber")
        parser.add_argument("url_or_path")
        parser.add_argument("--lang", default=None)
        parser.add_argument("--playlist-items", default="")
        parser.add_argument("--out-dir", default=None)
        args = parser.parse_args()
        return args.url_or_path, args.lang, args.playlist_items, args.out_dir

    @staticmethod
    def parse_env_config(url_or_path: str, language: Optional[str], playlist_items: str = "",
                         out_dir_override: Optional[str] = None) -> TranscriptionConfig:
        language = language or os.getenv("LANGUAGE", "") or None
        media = MediaConfig.env_values(download_video=False)
        if out_dir_override:
            media["out_dir"] = Path(out_dir_override)

        translate_mode = os.getenv("TRANSLATE", "").strip()
        if translate_mode and translate_mode not in translate.SUFFIXES:
            raise ValueError(tr("TRANSLATE must be one of {choices}: {value}",
                                choices=", ".join(translate.SUFFIXES), value=translate_mode))

        return TranscriptionConfig(
            url_or_path=url_or_path,
            language=language,
            **media,
            model_name=os.getenv("MODEL_NAME", "large-v3"),
            compute_type=os.getenv("COMPUTE_TYPE", "float16"),
            device=os.getenv("DEVICE", "cuda"),
            beam_size=int(os.getenv("BEAM_SIZE", "5")),
            playlist_items=playlist_items,
            delete_after_transcribe=env_bool("DELETE_AFTER_TRANSCRIBE", False),
            hotwords=os.getenv("HOTWORDS", "").strip(),
            translate=translate_mode,
            glossary=json.loads(os.getenv("TRANSLATE_GLOSSARY", "") or "{}"),
            translate_model=translator_files.model_from_env(),
        )


class AudioProcessor:

    @staticmethod
    def convert_to_wav(input_path: Path, output_path: Path):
        command = [
            "ffmpeg", "-y", "-i", str(input_path),
            "-ac", "1", "-ar", "16000", str(output_path)
        ]

        CommandRunner.run_command(command)
        logger.info(tr("Audio conversion finished: {output_path}", output_path=output_path))


class WhisperTranscriber:

    def __init__(self, config: TranscriptionConfig):
        self.config = config
        self.model = None

    def _build_initial_prompt(self) -> Optional[str]:
        lang = (self.config.language or "").lower()
        if lang.startswith("zh"):
            return "請使用繁體中文輸出字幕，保留原句語意。"
        return None

    def transcribe(self, audio_path: Path, output_path: Path) -> str:
        """Transcribe, and return the language code of the video."""
        logger.info(tr("Transcribing..."))

        self._load_model()

        transcribe_kwargs = {
            "language": self.config.language,
            "vad_filter": True,  # skips silence, where Whisper tends to invent subtitles
            "vad_parameters": {"threshold": VAD_THRESHOLD},
            "beam_size": self.config.beam_size,
            # keeps a mistake from spreading to the parts after it
            "condition_on_previous_text": False,
        }

        initial_prompt = self._build_initial_prompt()
        if initial_prompt:
            transcribe_kwargs["initial_prompt"] = initial_prompt
        is_turbo = self.config.model_name in TURBO_MODELS
        if is_turbo:
            transcribe_kwargs["word_timestamps"] = True  # needed to split long subtitles

        segments, info = self.model.transcribe(
            str(audio_path),
            **transcribe_kwargs
        )

        logger.info(tr("Detected language: {language}, confidence: {confidence:.3f}",
                       language=info.language, confidence=info.language_probability))

        duration = getattr(info, "duration", None)
        segments = self._clean_up_segments(segments, audio_path, is_turbo)
        if self.config.hotwords:
            # Given a vocabulary, Whisper may drop whole stretches, so it also listens without it
            # to fill them in.
            plain_segments = list(self._report_progress(segments, duration, 0, 50))
            logger.info(tr("Vocabulary: {hotwords}", hotwords=self.config.hotwords))
            transcribe_kwargs.update(hotwords=self.config.hotwords, language=info.language)
            segments, _ = self.model.transcribe(str(audio_path), **transcribe_kwargs)
            segments = self._clean_up_segments(segments, audio_path, is_turbo)
            segments = segment_tools.restore_missing(
                list(self._report_progress(segments, duration, 50, 100)), plain_segments,
                self.config.hotwords.split())
        else:
            segments = self._report_progress(segments, duration, 0, 100)
        self._save_subtitles(segments, output_path)
        return info.language

    @staticmethod
    def _clean_up_segments(segments, audio_path: Path, is_turbo: bool):
        segments = hallucination.remove(segments, audio_path)
        if is_turbo:
            segments = segment_tools.split_long_subtitles(segments)
        return segment_tools.trim_to_voice(segments, audio_path)

    @staticmethod
    def _report_progress(segments, duration: Optional[float], first: int, last: int):
        """Log the progress for the GUI, estimated from the times, as segments are made while
        transcribing."""
        reported = 0
        for segment in segments:
            yield segment
            if duration:
                done = min(1.0, segment.end / duration)
                percent = min(99, int(first + done * (last - first)))
                if percent >= reported + 5:
                    reported = percent - percent % 5
                    logger.info(tr("Transcribed {percent}%", percent=reported))

    def release(self):
        """Free the model's graphics memory to make room for the translation model."""
        self.model = None
        gc.collect()

    def _load_model(self):
        if self.model is not None:  # every video of a playlist uses the same model
            return
        from faster_whisper import WhisperModel

        logger.info(tr("Loading model: {model_name}", model_name=self.config.model_name))
        logger.info(tr("Device: {device}, compute type: {compute_type}",
                       device=self.config.device, compute_type=self.config.compute_type))

        self.model = WhisperModel(
            self.config.model_name,
            device=self.config.device,
            compute_type=self.config.compute_type
        )

    def _save_subtitles(self, segments, output_path: Path):
        logger.info(tr("Saving the SRT subtitles..."))
        # Segments are made while transcribing, so write a temporary file and rename it once all
        # succeeded.
        handle, name = tempfile.mkstemp(
            prefix=output_path.name + ".", suffix=".tmp", dir=output_path.parent
        )
        temporary_path = Path(name)
        numeric_count = 0
        numeric_start = 0.0
        previous_end = None
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                for i, segment in enumerate(segments, 1):
                    start_time = self._format_timestamp(segment.start)
                    end_time = self._format_timestamp(segment.end)
                    text = segment.text.strip()
                    if re.fullmatch(r"\d+(?:[\s,，.．、]+\d+)*[.!！?？。]?", text):
                        if previous_end is None or segment.start - previous_end > 5:
                            numeric_count = 0
                        if numeric_count == 0:
                            numeric_start = segment.start
                        numeric_count += 1
                        previous_end = segment.end
                        # Short counting (such as a dance count) is fine; numbers that never end
                        # mean Whisper may be stuck.
                        if numeric_count >= 30 and segment.end - numeric_start >= 30:
                            raise RuntimeError(
                                tr("Whisper seems stuck repeating numbers: {count} number-only "
                                   "subtitles in a row from {start}. The subtitles were not "
                                   "updated, and the media and temporary audio were kept; check "
                                   "them and transcribe again.",
                                   start=self._format_timestamp(numeric_start),
                                   count=numeric_count))
                    else:
                        numeric_count = 0
                        previous_end = None
                    file.write(f"{i}\n{start_time} --> {end_time}\n{text}\n\n")
            translate.replace_subtitles(temporary_path, output_path)
        finally:
            temporary_path.unlink(missing_ok=True)

        logger.info(tr("Finished saving the SRT subtitles: "
                       "{output_path}", output_path=output_path))

    @staticmethod
    def _format_timestamp(timestamp: float) -> str:
        total_milliseconds = max(0, int(round(timestamp * 1000)))
        seconds, milliseconds = divmod(total_milliseconds, 1000)
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        seconds = seconds % 60

        return f"{hours:02d}:{minutes:02d}:{seconds:02d},{milliseconds:03d}"


class TranscriptionPipeline:

    def __init__(self, config: TranscriptionConfig):
        self.config = config
        self.downloader = MediaDownloader(config)
        self.transcriber = WhisperTranscriber(config)
        self.translate_jobs: List[translate.Job] = []

    def run(self):
        try:
            self.config.out_dir.mkdir(parents=True, exist_ok=True)

            self._log_config()
            # Checked before the download, so that it is not wasted.
            if vc_runtime.is_outdated():
                raise RuntimeError(tr(vc_runtime.OUTDATED))
            media_files = self.downloader.download_media()

            for index, (media_path, base_name) in enumerate(media_files, 1):
                if len(media_files) > 1:
                    logger.info(tr("Playlist item {index}/{count}: {name}",
                                   index=index, count=len(media_files), name=media_path.name))

                self._process_transcription(media_path, base_name)

            if self.translate_jobs:
                self._translate()

            self.downloader.check_complete()

            logger.info(tr("Processing finished!"))

        except Exception as e:
            logger.error(tr("Processing failed: {error}", error=e))
            sys.exit(1)

    def _translate(self):
        self.transcriber.release()
        try:
            translate.translate_files(self.translate_jobs, self.config.translate,
                                      self.config.glossary, self.config.device == "cuda",
                                      self.config.translate_model)
        except Exception as e:
            raise RuntimeError(tr("The translation did not finish; the original "
                                  "subtitles were kept. {error}", error=e)) from e

    def _log_config(self):
        logger.info("=" * 50)
        logger.info(tr("Settings:"))
        self.config.log_media()
        logger.info(tr("  Language: {language}",
                       language=self.config.language or tr("auto-detect")))
        logger.info(tr("  Model: {model_name}", model_name=self.config.model_name))
        logger.info(tr("  Device: {device}", device=self.config.device))
        logger.info(tr("  Translate: {translate}", translate=self.config.translate or tr("no")))
        logger.info("=" * 50)

    def _process_transcription(self, media_path: Path, base_name: str):
        logger.info(tr("Preparing the audio for transcription..."))

        # Overwritten and deleted below, so never plain <name>.wav: that may be the user's own.
        # The name is fixed, so running again replaces what a cancelled job left behind.
        wav_path = self.config.out_dir / f"{base_name}{TEMPORARY_WAV_SUFFIX}"
        AudioProcessor.convert_to_wav(media_path, wav_path)

        srt_path = self.config.out_dir / f"{base_name}.srt"
        language = self.transcriber.transcribe(wav_path, srt_path)
        if self.config.translate:
            self.translate_jobs.append(
                translate.Job(srt_path, language, translate.title_of(srt_path)))

        try:
            wav_path.unlink()
            logger.info(tr("Temporary audio removed"))
        except Exception as e:
            logger.warning(tr("Could not remove the temporary files: {error}", error=e))

        # Local inputs and files that were there before this job belong to the user.
        if self.config.delete_after_transcribe and media_path in self.downloader.created:
            delete_file(media_path, tr("Media files"))
            for thumbnail in self.downloader.new_thumbnails(media_path):
                delete_file(thumbnail, tr("thumbnail"))


def main():
    try:
        url_or_path, language, playlist_items, out_dir = ConfigParser.parse_args()
        config = ConfigParser.parse_env_config(url_or_path, language, playlist_items, out_dir)

        pipeline = TranscriptionPipeline(config)
        pipeline.run()

    except KeyboardInterrupt:
        logger.info(tr("Cancelled by the user"))
        sys.exit(130)
    except Exception as e:
        logger.error(tr("Unexpected error: {error}", error=e))
        sys.exit(1)


if __name__ == "__main__":
    main()
