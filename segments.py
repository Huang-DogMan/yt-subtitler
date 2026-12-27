"""Fix the times of subtitles.

split_long_subtitles: large-v3-turbo often joins several sentences (up to 28 s measured); large-v3
does not.
trim_to_voice: after a silence, Whisper often starts a subtitle at the end of the sentence before
it, many seconds early.
restore_missing: given a vocabulary, large-v3 sometimes drops whole stretches or prints only the
vocabulary; they are filled in from a run without it.
"""
import logging
from pathlib import Path
from types import SimpleNamespace
from typing import Iterable, Iterator, List

import hallucination
from i18n import tr

logger = logging.getLogger(__name__)

MAX_SECONDS = 8.0
MIN_SECONDS = 1.0  # each part is at least this long
TRIM_OVER_SECONDS = 5.0  # only subtitles longer than this are checked
_TAIL_SECONDS = 0.3  # a voice this short right at the start is the end of the previous sentence
_PAD_SECONDS = 0.2
_SENTENCE_END = tuple(".!?。！？…")
_CLAUSE_END = tuple(",;:，、；：")


def _split_words(words: List, spaced: bool) -> Iterator[List]:
    """Split words in two at the best place while they are too long, then check each half."""
    start, end = words[0].start, words[-1].end
    if end - start <= MAX_SECONDS:
        yield words
        return
    middle, half = (start + end) / 2, (end - start) / 2

    def score(index: int) -> float:
        before, after = words[index - 1], words[index]
        text = before.word.rstrip()
        value = min(after.start - before.end, 1.0)  # the longer the pause, the better
        if text.endswith(_SENTENCE_END):
            value += 2.0
        elif text.endswith(_CLAUSE_END) or (not spaced and after.word.startswith(" ")):
            value += 1.2  # Japanese and Chinese only have spaces between phrases
        return value - abs(before.end - middle) / half

    choices = [index for index in range(1, len(words))
               if words[index - 1].end - start >= MIN_SECONDS
               and end - words[index].start >= MIN_SECONDS]
    if not choices:
        yield words
        return
    best = max(choices, key=score)
    yield from _split_words(words[:best], spaced)
    yield from _split_words(words[best:], spaced)


def split_long_subtitles(segments: Iterable) -> Iterator:
    """The segments need word times (word_timestamps=True); one without them is left as it is."""
    for segment in segments:
        words = segment.words
        if not words or segment.end - segment.start <= MAX_SECONDS:
            yield segment
            continue
        # Most words start with a space in languages that separate words, such as English.
        spaced = sum(word.word.startswith(" ") for word in words) > len(words) / 2
        for part in _split_words(words, spaced):
            yield SimpleNamespace(start=part[0].start, end=part[-1].end,
                                  text="".join(word.word for word in part))


def trim_to_voice(segments: Iterable, wav: Path) -> Iterator:
    """Cut long subtitles down to where someone speaks; never longer, and unchanged without a
    voice."""
    for segment in segments:
        start, end = segment.start, segment.end
        if end - start > TRIM_OVER_SECONDS:
            try:
                parts = hallucination.voice_parts(wav, start, end)
            except Exception as e:
                logger.warning(tr("Could not check the subtitle times; left as they "
                                  "are: {error}", error=e))
                parts = []
            if len(parts) > 1 and parts[0][0] - start < _TAIL_SECONDS \
                    and parts[0][1] - start < _TAIL_SECONDS:
                parts = parts[1:]
            if parts:
                end = min(end, max(parts[-1][1] + _PAD_SECONDS, start + MIN_SECONDS))
                start = max(start, min(parts[0][0] - _PAD_SECONDS, end - MIN_SECONDS))
        yield SimpleNamespace(start=start, end=end, text=segment.text)


def _letter_count(text: str) -> int:
    return sum(char.isalnum() for char in text)


def _overlap_seconds(a, b) -> float:
    return max(0.0, min(a.end, b.end) - max(a.start, b.start))


def _is_only_vocabulary(text: str, words: List[str]) -> bool:
    for word in words:
        text = text.replace(word, "")
    return not _letter_count(text)


def restore_missing(segments: List, plain_segments: List, words: List[str]) -> List:
    """Fill in what segments (made with the vocabulary words) lost from plain_segments (without
    it).

    Both must have been through trim_to_voice.
    """
    kept_segments = []
    for segment in segments:
        if _is_only_vocabulary(segment.text, words) and not any(
                _overlap_seconds(segment, other) for other in plain_segments):
            continue  # the vocabulary printed where nobody speaks
        # Much more text in plain_segments for the same time means that most of this one was lost.
        size = sum(_letter_count(other.text) for other in plain_segments
                   if _overlap_seconds(segment, other) > (other.end - other.start) / 2)
        if size <= 10 + 2 * _letter_count(segment.text):
            kept_segments.append(segment)
    missing = []
    for other in plain_segments:
        covered = sum(_overlap_seconds(other, segment) for segment in kept_segments)
        if covered < (other.end - other.start) * 0.3:
            missing.append(other)
    result = sorted(kept_segments + missing, key=lambda segment: (segment.start, segment.end))
    for before, after in zip(result, result[1:]):
        before.end = min(before.end, max(after.start, before.start + 0.1))
    return result
