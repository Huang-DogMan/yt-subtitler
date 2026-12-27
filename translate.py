"""Translate SRT subtitles into Traditional Chinese with a model run locally by llama.cpp.

transcribe.py calls this once everything is transcribed and Whisper is released. It can also
translate an existing file:
    python translate.py <subtitles.srt>
Settings are the environment variables TRANSLATE, TRANSLATE_MODEL, TRANSLATE_GLOSSARY, DEVICE and
OUT_DIR. The original is never changed; the result is <name>.zh-hant.srt (Chinese only) or
<name>.bilingual.srt (original and Chinese).
"""
import json
import logging
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

import translator_files
from i18n import tr

logger = logging.getLogger(__name__)

# TRANSLATE value → file name ending. The bilingual ones contain the original and the translation.
SUFFIXES = {"zh-hant": ".zh-hant.srt", "en": ".en.srt", "bilingual": ".bilingual.srt",
            "bilingual-en": ".bilingual-en.srt"}
HISTORY = 6  # earlier lines with their translations keep the tone and wording consistent
LOOKAHEAD = 2  # the next lines, as one sentence is often spread over several subtitles
START_TIMEOUT = 180
# In languages like English one sentence is often cut into several subtitles, which translate badly
# one by one, so whole sentences are translated and split again. Subtitles in Japanese and similar
# languages often have no full stops, and joining them would glue unrelated sentences together.
SEGMENT_ONLY_LANGUAGES = {"ja", "ko", "zh", "yue", "th", "lo", "km", "my"}
# At least this share must end with a full stop or similar to tell where sentences end
MIN_PUNCTUATED = 0.25
MAX_SENTENCE_SUBTITLES = 6
MAX_SENTENCE_GAP = 1.5  # seconds; a longer pause means another sentence
LONG_SUBTITLE = 12  # seconds; joined subtitles should not be longer than this
_SENTENCE_END = re.compile(r"[.!?。！？…][\"'”’」』)）]*$")
_TIMES = re.compile(r"(\d+):(\d+):(\d+)[,.](\d+) --> (\d+):(\d+):(\d+)[,.](\d+)")
# Codes that PLaMo supports and Whisper reports; for others the model finds out by itself.
SOURCE_LANGUAGES = set(
    "ar az be bg bn ca de en es et eu fa fr gu he hi hr hu hy id it ja ka kk km ko lt lv ml mr "
    "ms my ne nl pa pl ru si sk sl sr sw ta te th tl ur uz vi".split())


# PLaMo is made for translation, with fields for language, glossary and context; Gemma is a general
# model and is told in words.
GEMMA_INSTRUCTIONS = {
    "zh-hant":
        "你是字幕翻譯。把使用者給的字幕翻成自然口語的繁體中文，用詞以台灣的習慣為主。"
        "只輸出譯文，不要解釋。",
    "en":
        "You are a subtitle translator. Translate the subtitles the user gives you into natural "
        "spoken English. Output only the translation, without explanations.",
}
# Punctuation where a translated sentence may be cut, first the strict try, then the looser one
CUT_MARKS = {
    "zh-hant": (r"[，。；：！？][」』”’）)]*", r"[，。；：！？、][」』”’）)]*"),
    "en": (r"[,.;:!?][\"'”’)]*(?=\s)", r"(?:[,.;:!?][\"'”’)]*|\s[-–—])(?=\s)"),
}


class Subtitle(NamedTuple):
    timing: str
    text: str


class Job(NamedTuple):
    srt: Path
    language: Optional[str]
    title: str
    out_dir: Optional[Path] = None  # next to the original subtitles if not given


def parse_srt(content: str) -> List[Subtitle]:
    lines = content.splitlines()
    subtitles = []
    for i, line in enumerate(lines):
        if " --> " not in line:
            continue
        text = []
        for following in lines[i + 1:]:
            if not following.strip():
                break
            text.append(following.strip())
        subtitles.append(Subtitle(line.strip(), " ".join(text)))
    return subtitles


def read_srt(path: Path) -> str:
    """Read a subtitle file made by another program: UTF-8 (with or without BOM) or UTF-16."""
    data = path.read_bytes()
    encoding = "utf-16" if data.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        return data.decode(encoding)
    except UnicodeDecodeError:
        raise ValueError(tr("The subtitle file is not UTF-8; save it as UTF-8 in "
                            "Notepad and try again")) from None


def guess_language(subtitles: List[Subtitle]) -> Optional[str]:
    """Recognise Japanese and Korean by their characters; the model works out the others."""
    text = "".join(subtitle.text for subtitle in subtitles)
    if re.search(r"[\u3041-\u30ff]", text):
        return "ja"
    if re.search(r"[\uac00-\ud7a3]", text):
        return "ko"
    return None


def target_language(mode: str) -> str:
    return "en" if mode in ("en", "bilingual-en") else "zh-hant"


def is_in_target(language: Optional[str], mode: str) -> bool:
    """Whether the speech is already in the language to translate into."""
    return (language or "")[:2] == target_language(mode)[:2]


def is_translated(path: Path, mode: str) -> bool:
    """Whether this is one of our own translations, which should not be translated again.

    Original English subtitles are often named .en.srt too, so those are only refused when the
    target is English.
    """
    endings = [ending for name, ending in SUFFIXES.items()
               if name != "en" or target_language(mode) == "en"]
    return path.name.lower().endswith(tuple(endings))


def render_srt(subtitles: List[Subtitle], translations: List[Optional[str]],
               bilingual: bool) -> str:
    """Lines that could not be translated (None) keep only the original."""
    blocks = []
    for i, (subtitle, translated) in enumerate(zip(subtitles, translations), 1):
        lines = [subtitle.text] if bilingual or translated is None else []
        if translated is not None:
            lines.append(translated)
        blocks.append("\n".join([str(i), subtitle.timing, *lines]) + "\n")
    return "\n".join(blocks)


def _parse_times(timing: str) -> Optional[Tuple[float, float]]:
    match = _TIMES.match(timing)
    if not match:
        return None
    h1, m1, s1, f1, h2, m2, s2, f2 = match.groups()
    return (int(h1) * 3600 + int(m1) * 60 + int(s1) + float(f"0.{f1}"),
            int(h2) * 3600 + int(m2) * 60 + int(s2) + float(f"0.{f2}"))


def _is_same_sentence(previous: Subtitle, current: Subtitle) -> bool:
    """Whether current continues the sentence that previous left unfinished."""
    if not previous.text or not current.text or _SENTENCE_END.search(previous.text):
        return False
    before, after = _parse_times(previous.timing), _parse_times(current.timing)
    return bool(before and after and after[0] - before[1] <= MAX_SENTENCE_GAP)


def group_sentences(subtitles: List[Subtitle], language: Optional[str]) -> List[List[Subtitle]]:
    """Group the subtitles of each sentence; one per group when sentences cannot be told apart."""
    ended = sum(bool(_SENTENCE_END.search(subtitle.text)) for subtitle in subtitles)
    if language in SEGMENT_ONLY_LANGUAGES or ended < len(subtitles) * MIN_PUNCTUATED:
        return [[subtitle] for subtitle in subtitles]
    groups: List[List[Subtitle]] = []
    for subtitle in subtitles:
        if (groups and len(groups[-1]) < MAX_SENTENCE_SUBTITLES
                and _is_same_sentence(groups[-1][-1], subtitle)):
            groups[-1].append(subtitle)
        else:
            groups.append([subtitle])
    return groups


def merge_subtitles(subtitles: List[Subtitle]) -> Subtitle:
    if len(subtitles) == 1:
        return subtitles[0]
    start, end = subtitles[0].timing.split(" --> ")[0], subtitles[-1].timing.split(" --> ")[1]
    return Subtitle(f"{start} --> {end}", " ".join(subtitle.text for subtitle in subtitles))


def split_translation(subtitles: List[Subtitle], translated: str,
                      target: str = "zh-hant") -> List[Tuple[Subtitle, str]]:
    """Spread a translated sentence over the original times.

    It is only cut at punctuation near the same relative position as in the source. Where there is
    none, neighbouring subtitles are merged, so no word is ever cut. If one gets too long, a second
    try is less strict.
    """
    blocks: List[Tuple[Subtitle, str]] = []
    for marks, tolerance in zip(CUT_MARKS[target], (0.2, 0.35)):
        blocks = _split_at_marks(subtitles, translated, marks, tolerance)
        if not any(_is_long(block) for block, _ in blocks if block not in subtitles):
            break
    return blocks


def _is_long(subtitle: Subtitle) -> bool:
    times = _parse_times(subtitle.timing)
    return bool(times and times[1] - times[0] > LONG_SUBTITLE)


def _split_at_marks(subtitles: List[Subtitle], translated: str, marks: str,
                    tolerance: float) -> List[Tuple[Subtitle, str]]:
    cuts = [match.end() for match in re.finditer(marks, translated)
            if match.end() < len(translated)]
    total = sum(len(subtitle.text) for subtitle in subtitles)
    blocks, waiting, start, passed = [], [], 0, 0
    for subtitle in subtitles[:-1]:
        waiting.append(subtitle)
        passed += len(subtitle.text)
        target = passed / total * len(translated)
        nearby_cuts = [cut for cut in cuts
                       if cut > start and abs(cut - target) <= tolerance * len(translated)]
        if nearby_cuts:
            cut = min(nearby_cuts, key=lambda position: abs(position - target))
            blocks.append((merge_subtitles(waiting), translated[start:cut].strip()))
            waiting, start = [], cut
    blocks.append((merge_subtitles(waiting + [subtitles[-1]]), translated[start:].strip()))
    return blocks


def place_translations(groups: List[List[Subtitle]], translations: List[Optional[str]],
                       target: str = "zh-hant") -> Tuple[List[Subtitle], List[Optional[str]]]:
    """Sentence translations → the subtitles and texts to write; untranslated ones keep their
    parts."""
    subtitles: List[Subtitle] = []
    texts: List[Optional[str]] = []
    for group, translated in zip(groups, translations):
        blocks = (split_translation(group, translated, target) if translated is not None
                  else [(subtitle, None) for subtitle in group])
        for subtitle, text in blocks:
            subtitles.append(subtitle)
            texts.append(text)
    return subtitles, texts


def title_of(srt: Path) -> str:
    """The video title in a file name: without date, [video ID] and [quality]."""
    return re.sub(r"^\S+ \[[^\]]+\] (?:\[\d+p\] )?", "", srt.stem)


class LlamaServer:
    """A llama-server that only listens on this computer; leaving the with block stops it."""

    def __init__(self, use_gpu: bool, model: str = translator_files.DEFAULT_MODEL):
        self.model = model
        self.use_gpu = use_gpu
        self.process: Optional[subprocess.Popen] = None
        # It is on this computer, so skip the system proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def __enter__(self) -> "LlamaServer":
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        command = [str(translator_files.SERVER),
                   "-m", str(translator_files.MODELS[self.model].path),
                   "-c", "8192", "-np", "1", "--host", "127.0.0.1", "--port", str(port), "--jinja",
                   "--no-prefill-assistant",
                   # By default it keeps up to 8 GB of old prompts, which fills the memory on a
                   # long video. The context differs for every sentence, so they are useless here.
                   "--cache-ram", "0"]
        if not self.use_gpu:
            command += ["-ngl", "0"]
        self._log = tempfile.TemporaryFile()
        try:
            self.process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=self._log, stderr=self._log)
            self._wait_until_ready()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(15)
        self._log.close()

    def _wait_until_ready(self):
        deadline = time.monotonic() + START_TIMEOUT
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self._log.seek(0)
                tail = self._log.read().decode("utf-8", "replace").splitlines()[-8:]
                raise RuntimeError(tr(
                    "The translation model failed to start:") + "\n" + "\n".join(tail))
            try:
                self._request("/health")
                return
            except OSError:
                time.sleep(0.3)
        raise RuntimeError(tr("The translation model took too long to start"))

    def _request(self, path: str, body: Optional[dict] = None) -> dict:
        request = urllib.request.Request(
            self.url + path, json.dumps(body).encode() if body else None,
            {"Content-Type": "application/json"})
        with self._opener.open(request, timeout=300) as response:
            return json.load(response)

    def translate(self, text: str, options: dict, history: List[Tuple[str, str]]) -> str:
        """An empty string if it fails (nothing comes out, or it never stops)."""
        messages = []
        for source, translated in history:
            messages += [{"role": "user", "content": source},
                         {"role": "assistant", "content": translated}]
        if self.model.startswith("gemma"):
            messages.insert(0, {"role": "system", "content": gemma_system(options)})
            options = {"enable_thinking": False}
        choice = self._request("/v1/chat/completions", {
            "messages": messages + [{"role": "user", "content": text}],
            "chat_template_kwargs": options,
            "temperature": 0,
            "max_tokens": 100 + 2 * len(text),
            "stop": ["<|plamo:tag|>", "<|plamo:bos|>"],
        })["choices"][0]
        if choice.get("finish_reason") == "length":
            return ""
        return " ".join((choice["message"]["content"] or "").split())


def gemma_system(options: dict) -> str:
    target = options["target_lang"]
    label, note = (("Fixed translation: ", "For reference only, do not translate:")
                   if target == "en" else ("譯名：", "以下只供參考，不要翻譯："))
    terms = "".join(
        f"\n{label}{term['source']}={term['target']}" for term in options.get("glossary", []))
    return f"{GEMMA_INSTRUCTIONS[target]}\n\n{note}\n{options['context']}{terms}"


def _prompt_options(subtitles: List[Subtitle], index: int, job: Job,
                    glossary: Dict[str, str], target: str) -> dict:
    options = {"target_lang": target}
    if job.language in SOURCE_LANGUAGES:
        options["source_lang"] = job.language
    following = " ".join(subtitle.text for subtitle in subtitles[index + 1:index + 1 + LOOKAHEAD])
    options["context"] = (
        f"Video title: {job.title}\nNext lines: {following}" if target == "en"
        else f"影片標題：{job.title}\n接下來的台詞：{following}")
    # Only the terms in this line; others disturb the translation.
    terms = [{"source": source, "target": target} for source, target in glossary.items()
             if source in subtitles[index].text]
    if terms:
        options["glossary"] = terms
    return options


def translate_subtitles(server, subtitles: List[Subtitle], job: Job, glossary: Dict[str, str],
                        on_subtitle_done=lambda: None, target: str = "zh-hant"
                        ) -> List[Optional[str]]:
    """Translate line by line; None where it fails. If the server breaks down, it raises."""
    results: List[Optional[str]] = []
    history: List[Tuple[str, str]] = []
    for index, subtitle in enumerate(subtitles):
        translated = ""
        if subtitle.text:
            options = _prompt_options(subtitles, index, job, glossary, target)
            # On failure, try again without history: that is often what makes it repeat itself.
            translated = (server.translate(subtitle.text, options, history[-HISTORY:])
                          or server.translate(subtitle.text, options, []))
            if translated:
                history.append((subtitle.text, translated))
            else:
                logger.warning(tr("Line {index} could not be translated; kept as is: {text}",
                                  index=index + 1, text=subtitle.text))
        results.append(translated or None)
        on_subtitle_done()
    return results


def replace_subtitles(temporary: Path, output: Path) -> None:
    """Move finished subtitles into place. Different ones already there may be the user's own, so
    they are kept as <name>.bak, .bak2 and so on."""
    if output.exists() and output.read_bytes() != temporary.read_bytes():
        number = 1
        while (backup := output.with_name(
                f"{output.name}.bak{number if number > 1 else ''}")).exists():
            number += 1
        output.rename(backup)
        logger.info(tr("Kept the earlier subtitles as {name}", name=backup.name))
    temporary.replace(output)


def translate_files(jobs: List[Job], mode: str, glossary: Dict[str, str], use_gpu: bool,
                    model: str = translator_files.DEFAULT_MODEL) -> None:
    target = target_language(mode)
    pending = []
    for job in jobs:
        if is_in_target(job.language, mode):
            logger.info(tr("Already in the target language, no translation needed: {name}",
                           name=job.srt.name))
            continue
        subtitles = parse_srt(read_srt(job.srt))
        if subtitles:
            pending.append((job, group_sentences(subtitles, job.language)))
    if not pending:
        return

    logger.info(tr("Translating the subtitles..."))
    translator_files.download_missing(model, logger.info)
    total = sum(len(groups) for _, groups in pending)
    done, reported = 0, 0

    def on_subtitle_done():
        nonlocal done, reported
        done += 1
        percent = min(99, done * 100 // total)
        if percent >= reported + 5:
            reported = percent - percent % 5
            # The GUI reads this for its progress bar
            logger.info(tr("Translated {percent}%", percent=reported))

    logger.info(tr("Loading translation model: {label}",
                   label=translator_files.MODELS[model].label))
    with LlamaServer(use_gpu, model) as server:
        for job, groups in pending:
            sentences = [merge_subtitles(group) for group in groups]
            results = translate_subtitles(server, sentences, job, glossary, on_subtitle_done,
                                          target)
            subtitles, translations = place_translations(groups, results, target)
            output = (job.out_dir or job.srt.parent) / (job.srt.stem + SUFFIXES[mode])
            temporary = output.with_name(output.name + ".tmp")
            try:
                temporary.write_text(
                    render_srt(subtitles, translations, mode.startswith("bilingual")),
                    encoding="utf-8")
                replace_subtitles(temporary, output)
            finally:
                temporary.unlink(missing_ok=True)
            logger.info(tr("Finished saving the translated subtitles: {output}", output=output))


def translate_existing(srt: Path) -> None:
    """Translate an existing subtitle file."""
    mode = os.getenv("TRANSLATE", "").strip() or "zh-hant"
    if mode not in SUFFIXES:
        raise ValueError(tr("TRANSLATE must be one of {choices}: "
                            "{value}", choices=", ".join(SUFFIXES),
                            value=mode))
    if is_translated(srt, mode):
        raise ValueError(tr("These subtitles are already translated; choose the original ones"))
    subtitles = parse_srt(read_srt(srt))
    if not subtitles:
        raise ValueError(tr("This file has no subtitles"))
    out_dir = Path(os.getenv("OUT_DIR", "") or srt.parent)
    out_dir.mkdir(parents=True, exist_ok=True)
    glossary = json.loads(os.getenv("TRANSLATE_GLOSSARY", "") or "{}")
    job = Job(srt, guess_language(subtitles), title_of(srt), out_dir)
    translate_files([job], mode, glossary, os.getenv("DEVICE", "cuda") == "cuda",
                    translator_files.model_from_env())


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stdout,
                        format="%(asctime)s - %(levelname)s - %(message)s")
    if len(sys.argv) != 2:
        print(tr("Usage: python translate.py <subtitles.srt>"))
        return 2
    try:
        translate_existing(Path(sys.argv[1]))
    except Exception as e:
        logger.error(tr("The translation did not finish: {error}", error=e))
        return 1
    logger.info(tr("Done"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
