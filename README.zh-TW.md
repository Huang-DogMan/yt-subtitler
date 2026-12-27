<h1 align="center">yt-subtitler</h1>

<p align="center">
  <strong>貼上 YouTube 網址，一次拿到翻譯好的字幕。</strong><br>
  免費，語音辨識和翻譯都在自己的 Windows 電腦上執行。
</p>

<p align="center">
  <img src="https://img.shields.io/badge/platform-Windows%2010%20%7C%2011-informational" alt="平台：Windows 10 與 11">
  <img src="https://img.shields.io/badge/python-3.11--3.14-informational" alt="Python 3.11 到 3.14">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-brightgreen" alt="授權：MIT"></a>
</p>

<p align="center">
  <a href="#快速開始">快速開始</a> ·
  <a href="#功能">功能</a> ·
  <a href="#系統需求">系統需求</a> ·
  <a href="#檔案放在哪裡">檔案位置</a> ·
  <a href="README.md">English</a>
</p>

<p align="center">
  <img src="docs/images/screenshot-zh.png" width="720" alt="主畫面：一支日文影片已下載、轉錄並翻成中文">
</p>

## 快速開始

1. **安裝 Python** 3.11 到 3.14，請從官方網站下載（還不支援 3.15）。
2. **下載這個專案**：按 Code → Download ZIP，解壓縮。
3. **雙擊 `start_gui.bat`**，點右上角的「尚未安裝執行環境」，再按「安裝」（約 2 GB）。
4. **貼上網址，勾選要的東西，按下開始。** 第一次使用會另外下載模型：語音約 3 GB，翻譯約 6 GB。

## 功能

| | 可以做什麼 |
|---|---|
| **下載** | 影片、音訊、播放清單，直播會從頭開始錄 |
| **轉錄** | 用 [faster-whisper](https://github.com/SYSTRAN/faster-whisper) 產生 SRT 字幕，電腦裡的檔案也可以 |
| **翻譯** | 翻成繁體中文或英文，也能輸出雙語字幕；現成的 `.srt` 也能翻 |
| **自訂詞彙** | 填入人名或專有名詞，減少聽錯，也能固定譯名 |
| **登入** | 要登入才能看的影片，可以匯入 cookies.txt，或在你同意後讀取 Firefox |

突然不能下載時，到「設定 → 系統」更新 yt-dlp 試試看。

出現 Microsoft Visual C++ 沒有安裝或太舊的訊息時，請搜尋「Visual C++ 可轉散發套件」，從 Microsoft 官方網站安裝 x64 版，再重新開機。

## 系統需求

| | |
|---|---|
| **系統** | Windows 10 或 11、Python 3.11 到 3.14 |
| **顯示卡** | 建議使用 NVIDIA。沒有的話會用 CPU，慢很多 |
| **硬碟空間** | 約 6 GB（執行環境 3 GB、語音模型 3 GB），要翻譯的話再加 6.5 GB |
| **介面語言** | 繁體中文、英文 |

## 隱私

聲音、字幕和譯文都留在你的電腦，不需要帳號或 API 金鑰。程式只會為了下載影片、工具和模型，以及檢查更新而連線。cookies.txt 等同登入憑證，不要給別人。

## 注意事項

- 字幕和翻譯會有錯，人名尤其常見，重要內容請自己核對。
- 這是個人的練習專案，歡迎自由使用，但不保證會持續更新或回覆問題。
- 請只下載你有權使用的影片，並遵守 YouTube 的服務條款和著作權規定。

## 檔案放在哪裡

| 內容 | 位置 | 大小 |
|---|---|---|
| 執行環境（Whisper、yt-dlp、CUDA、ffmpeg） | 專案的 `runtime` | 約 2.7 GB（有 NVIDIA 顯示卡） |
| 翻譯工具，第一次翻譯時才下載 | 專案的 `runtime` | 約 1.4 GB |
| 翻譯模型，第一次翻譯時才下載 | `%USERPROFILE%\.cache\huggingface\hub` | PLaMo 8B 約 5.3 GB、Gemma 4 12B 約 7.1 GB、PLaMo 2B 約 1.8 GB |
| Whisper 模型，第一次轉錄時才下載 | `%USERPROFILE%\.cache\huggingface\hub` | large-v3 約 3 GB、large-v3-turbo 約 1.6 GB |
| 影片和字幕 | 介面上選的存放位置（預設是「下載」資料夾） | - |
| 設定與記錄 | 專案的 `.last_used.json`、`logs` | 很小 |

Whisper 和翻譯模型都放在 Hugging Face 的共用位置（設定過 `HF_HOME` 的話就在那裡）：其他使用 faster-whisper 的程式下載過同一個 Whisper 模型，就不用重新下載。
OpenAI 原版 Whisper 的 `.pt` 模型格式不同，不能共用。

## 完整移除

1. 刪掉整個專案資料夾。
2. 刪掉 `%USERPROFILE%\.cache\huggingface\hub`（設定過 `HF_HOME` 的話就在那裡）裡
   `models--Systran--faster-whisper-` 或
   `models--mobiuslabsgmbh--faster-whisper-` 開頭的資料夾，以及翻譯模型
   `models--pfnet--plamo-3-translate-*` 和 `models--unsloth--gemma-4-12b-it-GGUF`。其他程式也在用這些模型的話就留著。

下載的影片和字幕在你選的存放位置，不會跟著刪除；如果放在專案資料夾裡，記得先搬走。

## 授權

程式碼採用 [MIT 授權](LICENSE)，大部分是在 AI（Claude Code）協助下寫的。翻譯模型另外下載，各有自己的授權：

- Built with PLaMo：[PLaMo 3 Translate](https://huggingface.co/pfnet/plamo-3-translate-8b-GGUF)（預設）個人與非商業使用免費，商業使用需要[登記或取得授權](https://plamo.preferredai.jp/info/plamo-community-license-en)。
- [Gemma 4](https://huggingface.co/unsloth/gemma-4-12b-it-GGUF)（選用）採用 Apache 2.0。
