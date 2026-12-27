<h1 align="center">yt-subtitler</h1>

<p align="center">
  <strong>From a YouTube link to translated subtitles, in one go.</strong><br>
  Free, and everything is transcribed and translated on your own Windows computer.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-informational" alt="Platform: Windows 10 and 11">
  <img src="https://img.shields.io/badge/python-3.11--3.14-informational" alt="Python 3.11 to 3.14">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-brightgreen" alt="License: MIT"></a>
</p>

<p align="center">
  <a href="#quick-start">Quick start</a> ·
  <a href="#features">Features</a> ·
  <a href="#requirements">Requirements</a> ·
  <a href="#where-files-are-kept">Files</a> ·
  <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <img src="docs/images/screenshot-en.png" width="720" alt="The main window after a Japanese video was downloaded, transcribed and translated into English">
</p>

## Quick start

1. **Install Python** 3.11 to 3.14 from its official website (3.15 does not work yet).
2. **Download this project**: Code → Download ZIP, then extract it.
3. **Double-click `start_gui.bat`**, click "Not installed yet" at the top right, then Install (about 2 GB).
4. **Paste a URL, select what you want and press Start.** The first run also downloads the models: about 3 GB for speech and 6 GB for translation.

## Features

| | What you get |
|---|---|
| **Download** | Videos, audio, playlists and live streams, which are recorded from their start |
| **Transcribe** | SRT subtitles with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), also for files on your computer |
| **Translate** | Into Traditional Chinese or English, alone or together with the original; existing `.srt` files too |
| **Vocabulary** | List names and special terms so they are misheard less often, and fix how they are translated |
| **Log in** | For videos that need a login: import a cookies.txt, or read from Firefox after you agree |

If downloads stop working, try updating yt-dlp in Settings → System.

If Microsoft Visual C++ is reported as missing or too old, search for "Visual C++ Redistributable", install the x64 version from Microsoft's website and restart Windows.

## Requirements

| | |
|---|---|
| **System** | Windows 10 or 11, Python 3.11 to 3.14 |
| **Graphics card** | NVIDIA recommended. Without one the CPU is used, which is much slower |
| **Disk space** | About 6 GB (3 GB environment, 3 GB speech model), plus 6.5 GB for translation |
| **Interface** | English and Traditional Chinese |

## Privacy

Audio, subtitles and translations stay on your computer; no account or API key is needed. The program goes online only to download videos, tools and models, and to check for updates. A cookies.txt is as good as your login, so do not share it.

## Notes

- Subtitles and translations contain mistakes, above all in names. Check anything important.
- This is a personal practice project. Feel free to use it, but updates and replies are not guaranteed.
- Only download videos you have the right to use, and follow YouTube's terms and copyright law.

## Where files are kept

| Content | Location | Size |
|---|---|---|
| Runtime environment (Whisper, yt-dlp, CUDA, ffmpeg) | `runtime` in the project | about 2.7 GB (with an NVIDIA card) |
| Translation tool, downloaded at the first translation | `runtime` in the project | about 1.4 GB |
| Translation model, downloaded at the first translation | `%USERPROFILE%\.cache\huggingface\hub` | PLaMo 8B about 5.3 GB, Gemma 4 12B about 7.1 GB, PLaMo 2B about 1.8 GB |
| Whisper model, downloaded at the first transcription | `%USERPROFILE%\.cache\huggingface\hub` | large-v3 about 3 GB, large-v3-turbo about 1.6 GB |
| Videos and subtitles | The folder chosen in the interface (`Downloads` by default) | - |
| Settings and logs | `.last_used.json` and `logs` in the project | tiny |

Whisper and translation models are kept in the shared Hugging Face folder (or where `HF_HOME` points, if you set it), so a Whisper model already downloaded by another faster-whisper program is not downloaded again.
The `.pt` models of OpenAI's original Whisper have a different format and cannot be shared.

## Removing everything

1. Delete the project folder.
2. In `%USERPROFILE%\.cache\huggingface\hub` (or where `HF_HOME` points, if you set it), delete the folders starting with `models--Systran--faster-whisper-` or `models--mobiuslabsgmbh--faster-whisper-`, and the translation models `models--pfnet--plamo-3-translate-*` and `models--unsloth--gemma-4-12b-it-GGUF`. Keep them if another program uses these models.

Downloaded videos and subtitles stay where you saved them. If that is inside the project folder, move them out first.

## License

The code is under the [MIT License](LICENSE) and was mostly written with the help of AI (Claude Code). The translation models are downloaded separately and keep their own licenses:

- Built with PLaMo: [PLaMo 3 Translate](https://huggingface.co/pfnet/plamo-3-translate-8b-GGUF) (default) is free for personal and non-commercial use; commercial use needs [registration or a license](https://plamo.preferredai.jp/info/plamo-community-license-en).
- [Gemma 4](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF) (optional) is under Apache 2.0.
