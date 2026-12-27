"""Drop subtitles Whisper invents where nobody speaks, such as ご視聴ありがとうございました over music.

Both must hold: the whole subtitle is a known phrase, and almost no voice is found there. Someone
who really says "thanks for watching" at the end is kept. When unsure (the audio cannot be read),
it stays.
"""
import logging
import re
import unicodedata
import wave
from pathlib import Path
from typing import Iterable, Iterator, List, Tuple

from i18n import tr

logger = logging.getLogger(__name__)

# Seconds. Measured: invented lines have at most 0.13 s of voice, the same words really spoken at
# least 1.18 s. Whisper's no_speech_prob covers a whole 30-second window, so it cannot tell.
MIN_VOICE = 0.25
SAMPLE_RATE = 16000

# Written as they are compared: lower case, without punctuation or spaces.
PHRASES = {
    # Japanese
    "ご視聴ありがとうございました", "ご視聴ありがとうございます", "ご清聴ありがとうございました",
    "最後までご視聴ありがとうございました", "最後までご視聴いただきありがとうございます",
    "最後までご視聴いただきありがとうございました", "字幕視聴ありがとうございました",
    "チャンネル登録お願いします", "チャンネル登録よろしくお願いします",
    "チャンネル登録高評価お願いします", "チャンネル登録高評価よろしくお願いします",
    # English
    "you", "thankyou", "thankyouforwatching", "thanksforwatching", "thankyousomuchforwatching",
    "thankyouverymuchforwatching", "pleasesubscribe", "pleasesubscribetomychannel",
    "dontforgettosubscribe", "likeandsubscribe",
    # Chinese
    "謝謝觀看", "谢谢观看", "感謝觀看", "感谢观看", "謝謝收看", "谢谢收看", "感謝收看", "感谢收看",
    "謝謝大家", "谢谢大家", "謝謝大家觀看", "谢谢大家观看", "中文字幕提供",
    "請不吝點贊訂閱轉發打賞支持明鏡與點點欄目", "请不吝点赞订阅转发打赏支持明镜与点点栏目",
    # Korean
    "시청해주셔서감사합니다", "구독과좋아요부탁드립니다",
    # music
    "bgm", "zitherharp",
}
# Credits of subtitle groups and songwriters. The last one is our own prompt for Chinese
# (transcribe.py), which Whisper sometimes repeats.
CREDITS = re.compile(r"amaraorg|^作[詞词].*曲|^字幕(?:提供|製作|制作|由)|繁[體体]中文[輸输]出字幕")


def _normalize(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text).lower()
                   if unicodedata.category(char)[0] in "LMN")


def looks_like_hallucination(text: str) -> bool:
    text = _normalize(text)
    return text in PHRASES or bool(CREDITS.search(text))


def voice_parts(wav: Path, start: float, end: float) -> List[Tuple[float, float]]:
    """(start, end) in seconds of each stretch of voice between start and end of a 16 kHz mono
    wav."""
    import numpy as np
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    with wave.open(str(wav), "rb") as file:
        if (file.getframerate(), file.getnchannels(), file.getsampwidth()) != (SAMPLE_RATE, 1, 2):
            raise ValueError(tr("The audio is not 16 kHz mono"))
        file.setpos(min(file.getnframes(), int(start * SAMPLE_RATE)))
        data = file.readframes(int((end - start) * SAMPLE_RATE))
    audio = np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768
    if not len(audio):
        return []
    options = VadOptions(threshold=0.5, speech_pad_ms=0, min_silence_duration_ms=100)
    return [(start + chunk["start"] / SAMPLE_RATE, start + chunk["end"] / SAMPLE_RATE)
            for chunk in get_speech_timestamps(audio, options)]


def voice_seconds(wav: Path, start: float, end: float) -> float:
    return sum(stop - begin for begin, stop in voice_parts(wav, start, end))


def remove(segments: Iterable, wav: Path) -> Iterator:
    """Yield the segments one by one, without the invented ones."""
    for segment in segments:
        if looks_like_hallucination(segment.text):
            try:
                voice = voice_seconds(wav, segment.start, segment.end)
            except Exception as e:
                logger.warning(tr("Could not check for a voice; keeping the subtitle \"{text}\": "
                                  "{error}",
                                  text=segment.text.strip(), error=e))
            else:
                if voice < MIN_VOICE:
                    minutes, seconds = divmod(int(segment.start), 60)
                    logger.info(tr("Skipped an invented subtitle (no voice at "
                                   "{minutes:02d}:{seconds:02d}): {text}",
                                   minutes=minutes, seconds=seconds,
                                   text=segment.text.strip()))
                    continue
        yield segment
