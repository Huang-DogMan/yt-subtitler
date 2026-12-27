# CLAUDE.md

Guidance for Claude Code (claude.ai/code) in this repository. It covers rules and the reasons behind decisions that the code does not show; for the rest, read the code.

## Overview

yt-subtitler is a Windows app that downloads YouTube videos, transcribes them with Whisper and translates the subtitles locally. The tkinter GUI (`gui.py`) runs on the system Python and starts `downloader.py`, `transcribe.py` or `translate.py` as child processes, which use the project's own environment in `runtime/`.

```bat
python gui.py                                 & rem start the GUI
python runtime_env.py install [--clean]       & rem what Install / Reinstall runs
python -m unittest discover -s tests
pycodestyle *.py tests/                       & rem pip install pycodestyle; must report nothing
```

## Working Rules

- After changing code, run the full test suite and `pycodestyle` once at the end. Don't re-run passing checks.
- Don't reinstall `runtime/`, download models or run a real transcription unless the change needs it or I ask. If real downloading or transcribing was not tested, say so.
- Do what I asked. List other work worth doing at the end and leave it alone.
- For risky changes (deleting files, the model cache), check as much as needed.

## Style

- PEP 8, 99 columns. Comments, docstrings and commit messages in English.
- Never give the user a download link (interface, `start_gui.bat`, README); say what to search for and that it comes from the official website.
- Interface texts are short, without explanatory paragraphs. Nothing asks the user anything at startup.
- Texts shown to the user are English in `tr()`, with the Traditional Chinese in `locale_zh.py`. Use named placeholders, `tr("Download model {model}", model=model)`, never an f-string. Constants stay plain English and are translated where they are shown. A test finds missing and unused translations.
- `README.md` has a `.zh-TW.md` version; change both.

## Files

| File | Purpose |
|---|---|
| `gui.py`, `settings_window.py` | Main window, settings window |
| `widgets.py`, `theme.py` | Components and design tokens; use them for any new UI |
| `downloader.py` | Download only |
| `transcribe.py` | Download (or local file) → WAV → faster-whisper → SRT → translation |
| `media_downloader.py`, `ytdlp_common.py` | All yt-dlp use, shared by both scripts |
| `segments.py`, `hallucination.py` | Repair Whisper's subtitles |
| `translate.py`, `translator_files.py` | Translation with a local llama-server; its downloads |
| `live_merge.py` | Join the pieces of an unfinished live recording |
| `runtime_env.py`, `model_cache.py`, `process_group.py` | Environment, Whisper model cache, ending child processes |
| `error_help.py`, `i18n.py` | Plain-language failure reasons, interface language |
| `vc_runtime.py` | Whether the Microsoft Visual C++ runtime is new enough |

## GUI and Scripts

- `App._build_command` turns the interface into a command plus environment variables. The tests call it with a `SimpleNamespace` as `self`, so its helpers are module functions, not methods.
- `runtime_env.child_env()` builds the environment of every child process and drops same-named system variables. A new variable must be added to `CONFIG_NAMES`.
- The GUI reads progress and failures from log lines, in either language: use `i18n.match` or `i18n.both`, not `startswith`.
- tk variables hold the English source text; compare them with the constants, never with `tr()` results. `.last_used.json` holds codes.
- Changing theme or language rebuilds the page. Variables live in `_create_vars` and survive; never cache a `T.*` color at import or class level.
- Every background `subprocess` call in the GUI needs `**NO_WINDOW`, or a command window flashes when started with `pythonw`.
- Playlist items are deliberately not saved: they would silently apply to the next video.
- The accent color is blue because red read as "danger". A test enforces 4.5:1 text contrast in both themes.
- Child processes run in a Windows Job Object. Don't go back to `taskkill /T`: it ends yt-dlp first, and the parent then starts a fallback download that escapes.

## User Data

- Local input files and half-finished downloads are never deleted.
- After transcribing, only media in `MediaDownloader.created` is deleted: reported by yt-dlp and not there before the job. The output folder is often Downloads, where other programs save files too.
- Subtitles that would be overwritten with different ones are kept as `<name>.srt.bak`, `.bak2` and so on.
- Firefox cookies are read only after the user picks them in the settings and agrees; turning them off is saved at once. An imported cookies.txt is passed to yt-dlp as a temporary copy, because yt-dlp writes to the file it is given.
- Clear logs deletes only files with our exact name pattern. Updating a model deletes only older revisions of that model, after the download succeeded.

## Downloading

- The output folder goes in `-P`, never in `-o`: `--trim-filenames` counts the whole `-o` path. 80 characters × 3 bytes (CJK) stays under the 255-byte limit, and the ID comes before the title so that it survives trimming.
- Video names contain the height (`[1080p]`), so another quality is downloaded again instead of reusing the file.
- yt-dlp reports the final paths through `--print-to-file`, so running the same URL again finds the existing file.
- `downloaded.txt` is used only for playlists, which also retry up to 5 times while there is progress.
- Live streams are detected and recorded from the start, first without cookies (a stale cookie can break public streams), then with them.
- A cancelled recording leaves separate video and audio files, which `live_merge.py` joins into `<stem> [incomplete].mp4`. Never name the output `<stem>.mkv`: yt-dlp would treat a resumed recording as finished.

## Transcription

- `float16` is the GPU default: as fast as `int8_float16`, whose text differed by about 2%. `COMPUTE_CHOICES` lists only what each device can load.
- The VAD threshold is 0.2, not the default 0.5, which dropped 83 of 102 s of a clip with talk over music. At 0.15 Whisper repeated one word for 10 s (measured on that clip only).
- `hallucination.py` drops known phrases such as "Thank you for watching" only when Silero VAD hears under 0.25 s of voice (measured: invented at most 0.13 s, spoken at least 1.18 s). `no_speech_prob` cannot tell them apart.
- `large-v3-turbo` returns several sentences as one segment, so for turbo only, subtitles over 8 s are split using word times.
- After a silence, subtitles can start up to 20 s early; `segments.trim_to_voice` shortens those over 5 s to where a voice is heard.
- With a vocabulary, `large-v3` sometimes drops whole stretches, so the audio is transcribed a second time without it and the lost sentences are filled in (`segments.restore_missing`). The vocabulary is capped, because too many words make Whisper hear them where they were not said.
- When the model is complete in the Hugging Face cache, `HF_HUB_OFFLINE=1` is set.

## Translation

- Sentences spread over several subtitles are joined, translated and split again at punctuation. Japanese, Korean and similar languages are translated line by line: joining them glued unrelated sentences together.
- `--cache-ram 0` is required; otherwise llama-server uses up to 8 GB of memory for old prompts.
- Glossary terms are sent only for lines that contain them. Lines that fail stay in the source language, and the original subtitles are never changed.
- PLaMo 8B is the default: 2B is faster but makes more meaning errors. TranslateGemma was not chosen because, when tried for this project, it added explanations and Simplified characters.
- An `.en.srt` counts as already translated only when the target is English, because original subtitles are often named that way.
- llama.cpp and the models are downloaded on first use, with pinned versions and SHA-256. The PLaMo models have their own license (free for personal and non-commercial use); don't bundle any model.

## Environment

- `runtime_env.py`, `i18n.py` and `locale_zh.py` use only the standard library, because the system Python runs them before anything is installed.
- `install-complete` in the venv is written last, so a half-finished install counts as missing.
- `av<19`: version 19 removed the `metadata_errors` argument that faster-whisper 1.2.1 passes to `av.open`, so reading audio raises `TypeError` (checked 2026-11-14). Drop the pin once faster-whisper is fixed.
- Python 3.15 is not supported yet, because onnxruntime (needed by faster-whisper) has no Windows version for it (checked 2026-12-30). Once it does, raise `PYTHON_LIMIT` and change `start_gui.bat` and both READMEs.
- faster-whisper needs Visual C++ 14.40 or newer: with 14.36, loading the model ended the process with 0xC0000005 and no message; 14.44 works (versions between were not tested). The user installs it, because it is shared by the whole system and needs administrator rights.
- yt-dlp and faster-whisper are not pinned, because YouTube changes often. yt-dlp needs a JavaScript runtime; Deno is installed for that, as it rejected Node 20.17.
- The environment uses the Python that runs the GUI. If a new yt-dlp needs a newer Python, the fix is a newer system Python and Reinstall.
