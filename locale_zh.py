"""Traditional Chinese interface texts, keyed by the English source text. See i18n.py.

Placeholders ({name}, %s) must be the same on both sides; a test checks this, and that no text
in the program is missing here.
"""

TEXTS = {
    # Main window
    "Settings": "設定",
    "URL": "網址",
    "Local file": "本機檔案",
    "① Source": "① 來源",
    "Paste a YouTube video, playlist or live stream URL": "貼上 YouTube 影片、播放清單或直播網址",
    "Paste": "貼上",
    "Use as local file": "改用本機檔案",
    "Only items": "只下載第",
    "(empty = all)": "項（留空 = 全部）",
    "Choose a video, audio or subtitle file on this computer": "選擇電腦裡的影片、音訊或字幕檔",
    "Choose file": "選擇檔案",
    "Language": "語言",
    "Quality": "品質",
    "② Output": "② 要輸出什麼",
    "Media file": "媒體檔",
    "Audio (m4a)": "音訊（m4a）",
    "Video (mp4)": "影片（mp4）",
    "Resolution": "畫質",
    "Subtitles (SRT)": "字幕（SRT）",
    "Translate": "翻譯",
    "Vocabulary": "常聽錯的詞",
    "Names and special terms, one per line, such as:\n"
    "さくらもち\n"
    "野比のび太=野比大雄":
        "人名、專有名詞，一行一個，例如：\n"
        "さくらもち\n"
        "野比のび太=野比大雄",
    "Start": "開始",
    "Save to": "存到",
    "Change": "變更",
    "Open": "開啟",
    "Cancel": "取消",
    "Log": "詳細記錄",
    "YouTube videos, playlists and live streams": "支援 YouTube 影片、播放清單與直播",
    "Single video; a stream that is live now is recorded from its start": "單一影片；如果正在直播，會自動從頭開始錄",
    "Playlist": "播放清單",
    "This is a file on this computer; use the Local file tab": "這是電腦裡的檔案，請改用「本機檔案」分頁",
    "mp4, mkv, m4a, mp3 and other common formats; choose an .srt file to translate it":
        "支援 mp4、mkv、m4a、mp3 等常見格式；選 .srt 字幕檔可以直接翻譯",
    "{name} (subtitles, translation only)": "{name}（字幕檔，只做翻譯）",
    "File not found": "找不到這個檔案",
    "Not chosen": "尚未選擇",
    "Translate subtitles": "翻譯字幕",
    "Not translated: the speech is already in this language": "語音已經是這個語言，不會翻譯",
    "The first use downloads the translation model (about {size:.1f} GB)":
        "第一次使用會先下載翻譯模型（約 {size:.1f} GB）",
    "Slow without a graphics card": "沒有用顯示卡，翻譯會很慢",
    "The original subtitles are kept too": "原文字幕也會保留",
    "One per line; to fix a translation write source=translation, such as 野比のび太=野比大雄":
        "一行一個，要固定譯名就寫「原文=譯名」，例如 野比のび太=野比大雄",
    "Too many; only the first {used} of {total} are used": "太多了，只會用前 {used} 個詞（共 {total} 個）",
    "One per line, spelled correctly; only words in this video; update it for the next":
        "一行一個，照正確寫法填這支影片會出現的詞就好；換影片記得更新",
    "One per line; to fix a translation, write source=translation, such as 野比のび太=野比大雄":
        "一行一個；要固定譯名就寫「原文=譯名」，例如 野比のび太=野比大雄",
    "Download and create subtitles": "下載並產生字幕",
    "Download": "下載",
    "Create subtitles": "產生字幕",
    "Transcribe": "轉錄",

    # Menu choices
    "Auto-detect": "自動偵測",
    "Chinese": "中文",
    "English": "英文",
    "Japanese": "日文",
    "Most accurate": "最準確",
    "Fast": "快速",
    "Custom ({model})": "自訂（{model}）",
    "None": "不使用",
    "Import cookies.txt": "匯入 cookies.txt",
    "Read from Firefox": "自動讀取 Firefox",
    "Auto": "自動",
    "GPU (CUDA)": "GPU（CUDA）",
    "Off": "不翻譯",
    "Traditional Chinese": "繁體中文",
    "Original + Chinese": "雙語（原文＋中文）",
    "Original + English": "雙語（原文＋英文）",
    "PLaMo 8B (default)": "PLaMo 8B（預設）",
    "Gemma 4 12B (natural)": "Gemma 4 12B（較自然）",
    "PLaMo 2B (light)": "PLaMo 2B（輕量）",
    "Media files": "媒體檔案",
    "All files": "所有檔案",
    "Media or subtitles": "媒體檔案或字幕",

    # Environment status
    "Checking the environment…": "檢查環境中…",
    "Not installed yet": "尚未安裝執行環境",
    "Installation broken, please reinstall": "執行環境損壞，請重新安裝",
    "yt-dlp update available": "yt-dlp 可更新",
    "Python is too old": "環境的 Python 太舊",
    "Ready": "環境正常",

    # Cookies, model and maintenance
    "Read Firefox login data": "讀取 Firefox 的登入資料",
    "Downloads will read Firefox cookies, including your logins, and send them to the video "
    "site.\n"
    "Allow this?":
        "下載時會讀取 Firefox 的 cookies（包含登入狀態），傳給影片網站。\n"
        "要同意嗎？",
    "Choose cookies.txt": "選擇 cookies.txt",
    "No Firefox profile found; cookies will not be used": "找不到 Firefox 設定檔，Cookies 不會帶入",
    "Reading Firefox login data is allowed": "已同意讀取 Firefox 的登入資料",
    "Using {path}": "使用 {path}",
    "No login data is read": "不會讀取任何登入資料",
    "Model downloaded": "模型已下載",
    "The first use downloads the model (about {size})": "第一次使用會先下載模型（約 {size}）",
    "Reinstall the environment": "重新安裝執行環境",
    "This deletes the installed environment and downloads the Python packages, CUDA libraries "
    "and ffmpeg again.\n"
    "You cannot download or transcribe meanwhile. Models, videos and subtitles are kept;\n"
    "only the translation tool (about 0.8 GB) is downloaded again at the next translation.\n\n"
    "Reinstall?":
        "會刪除專案裡的執行環境，再重新下載 Python 套件、CUDA 函式庫與 ffmpeg，\n"
        "期間不能下載或轉錄。已下載的模型、影片和字幕不受影響，\n"
        "只有翻譯工具（約 0.8 GB）下次翻譯時要重新下載。\n\n"
        "確定要重新安裝嗎？",
    "Install the environment": "安裝執行環境",
    "Installing (downloads about 2 GB)…": "正在安裝執行環境（要下載約 2 GB）…",
    "Update yt-dlp": "更新 yt-dlp",
    "Updating yt-dlp…": "正在更新 yt-dlp…",
    "Download model {model}": "下載模型 {model}",
    "Downloading model {model}…": "正在下載模型 {model}…",
    "Deleted old model versions, freed {size}": "已刪除舊版模型，釋出 {size}",
    "No old model versions to delete": "沒有舊版模型要刪除",
    "Downloaded": "已下載",
    " (about {size:.1f} GB)": "（約 {size:.1f} GB）",
    "Translation tool missing{size}": "還缺翻譯工具{size}",
    "Not downloaded{size}": "尚未下載{size}",
    "Download translation model": "下載翻譯模型",
    "Downloading the translation tool and model…": "正在下載翻譯工具與模型…",
    "Choose a video, audio or subtitle file": "選擇影片、音訊或字幕檔",
    "Clear logs": "清除記錄",
    "Delete {count} log files? This cannot be undone.\n\n"
    "Only logs made by this program are deleted, not videos or subtitles.":
        "要刪除 {count} 個記錄檔嗎？刪掉就救不回來。\n\n"
        "只會刪這個程式產生的記錄，影片和字幕不受影響。",

    # Checks before starting
    "Not installed yet; click the status at the top right to install": "執行環境還沒準備好，請點右上角的狀態來安裝",
    "Paste a URL first": "請先貼上網址",
    "Cookies: {problem} (Settings → Download)": "Cookies：{problem}（設定 → 下載）",
    "Choose a file first": "請先選擇檔案",
    "Choose where to save": "請選擇存放位置",
    "These subtitles are already translated; choose the original ones": "這是翻譯過的字幕，請改選原文字幕",
    "Choose a language under Translate": "請在「翻譯」選擇要翻成什麼語言",
    "Select at least one output": "請至少勾選一項要輸出的東西",
    "Cannot read cookies.txt: {error}": "無法讀取 cookies.txt：{error}",
    "Cannot save there: {error}": "無法使用這個存放位置：{error}",

    # Running a job
    "Working…": "處理中…",
    "Elapsed {minutes:02d}:{seconds:02d}": "已執行 {minutes:02d}:{seconds:02d}",
    "Stopping…": "正在停止…",
    "Close yt-subtitler": "關閉 yt-subtitler",
    "A job is still running. Stop it and close?": "還有工作在執行，要停止並關閉嗎？",
    "Cancelled": "已取消",
    "Failed": "失敗了",
    "Failed; see the Log below": "失敗了，原因在下方「詳細記錄」",
    "Took {minutes:02d}:{seconds:02d}": "耗時 {minutes:02d}:{seconds:02d}",
    "Could not save the log: {error}": "Log 儲存失敗: {error}",
    "Merge": "合併",
    "Merging…": "合併中…",
    "Partly recorded stream: {name}": "直播錄到一半：{name}",
    "Merge into a video": "合併成影片",
    "Open folder": "開啟資料夾",
    "Open subtitles": "開啟字幕",
    "Transcribe this file": "轉錄這個檔案",
    "Done": "完成",
    "Model ready": "模型已就緒",
    "Environment installed": "執行環境已安裝",
    "yt-dlp updated": "yt-dlp 已更新",
    "Translation model ready": "翻譯模型已就緒",
    "Merged": "合併完成",
    "Nothing has run yet...": "等待任務開始...",
    "Idle": "就緒",
    "Error: {error}": "錯誤: {error}",

    # Settings window
    "General": "一般",
    "System": "系統",
    "Appearance": "外觀",
    "Theme": "主題",
    "Dark": "夜間",
    "Light": "日間",
    "Logs": "記錄檔",
    "Job logs": "執行記錄",
    "Open logs folder": "開啟 logs 資料夾",
    "{count} log files ({size:.1f} MB)": "目前有 {count} 個記錄檔（{size:.1f} MB）",
    "No log files": "目前沒有記錄檔",
    "Source": "來源",
    "Model": "模型",
    "Update model": "更新模型",
    "Download model": "下載模型",
    "Updating deletes the old version.": "更新模型後會自動刪除舊版。",
    "Translation model": "翻譯模型",
    "PLaMo 8B is reliable; Gemma is more natural but slower; PLaMo 2B is fastest.":
        "PLaMo 8B 穩定；Gemma 較自然但較慢；PLaMo 2B 最快。",
    "Processing": "運算",
    "Device": "裝置",
    "Compute type": "計算類型",
    "Keep the defaults if unsure.": "不確定就維持預設。",
    "The GPU will be used": "會使用 GPU",
    "No NVIDIA card found; the CPU will be used": "沒有偵測到 NVIDIA 顯示卡，會使用 CPU",
    "Environment": "執行環境",
    "Checking…": "檢查中…",
    "Not installed": "尚未安裝",
    "Install": "安裝",
    "Installed": "已安裝",
    "Does not run": "無法執行",
    " (NVIDIA card found)": "（偵測到 NVIDIA 顯示卡）",
    "Reinstall": "重新安裝",
    "The first installation downloads about 2 GB.": "第一次安裝約下載 2 GB。",
    "yt-dlp (downloader)": "yt-dlp（下載工具）",
    "Available after installation": "安裝執行環境後才能檢查",
    "Checking the version…": "檢查版本中…",
    "{current} → {installable} available": "{current} → {installable} 可更新",
    "Update": "更新",
    "{current}; version {newest} needs Python {need}, this one is {python}":
        "{current}；新版 {newest} 需要 Python {need}，目前環境是 {python}",
    "{current} (latest)": "{current}（最新）",
    "Unknown version": "無法取得版本",
    "Update to latest": "更新到最新版",
    "If downloads fail, try updating first.": "下載失敗時，先試試更新。",
    "Available when the current job ends": "正在執行工作，結束後才能進行維護",
    "Check again": "重新檢查",

    # Reasons for a failure (error_help.py)
    "Choose a cookie source in Settings → Download (read from Firefox, or import cookies.txt)":
        "請到「設定 → 下載」選擇 Cookies 來源（自動讀取 Firefox，或匯入 cookies.txt）",
    "Your YouTube login has expired; log in again in the browser (and export cookies.txt again "
    "if you use it), then retry":
        "YouTube 的登入已經失效，請在瀏覽器重新登入（用 cookies.txt 的話要重新匯出）再試",
    "Update yt-dlp in Settings → System and try again": "請到「設定 → 系統」更新 yt-dlp 再試",
    "This video is for channel members only. {login}": "這部影片只限頻道會員觀看。{login}",
    "This video is age-restricted and needs a login. {login}": "這部影片有年齡限制，需要登入。{login}",
    "YouTube wants a login to confirm you are not a bot. {login}; or try again later":
        "YouTube 要求登入來確認不是機器人。{login}；或過一陣子再試",
    "This video is private; only an account with access can download it. {login}":
        "這是私人影片，要有觀看權限的帳號才能下載。{login}",
    "This stream or premiere has not started yet{when}; try again once it has":
        "這場直播或首播還沒開始{when}，開始後再試",
    " (in about {number} {unit})": "（約 {number} {unit}後）",
    "min": "分鐘",
    "h": "小時",
    "d": "天",
    "This video is not available in your region": "這部影片在你所在的地區不能觀看",
    "YouTube is limiting downloads for now; try again in about an hour":
        "YouTube 暫時限制了下載次數，請過一小時左右再試",
    "YouTube refused the download. {update}": "YouTube 拒絕了下載。{update}",
    "No downloadable quality or format was found. {update}": "找不到可以下載的畫質或格式。{update}",
    "No Firefox login data was found. {login}": "找不到 Firefox 的登入資料。{login}",
    "This video is copy-protected (DRM) and cannot be downloaded": "這部影片有版權保護（DRM），無法下載",
    "This URL is not supported; check that it is a video or playlist": "不支援這個網址，請確認貼上的是影片或播放清單的網址",
    "This video was taken down for copyright reasons": "這部影片因為版權問題已經下架",
    "Video not found; it may be deleted or private, or the URL may be incomplete":
        "找不到這部影片，可能已被刪除、設為私人，或網址不完整",
    "The disk is full; free some space or save somewhere else": "磁碟空間不足，請清出空間或換一個存放位置",
    "No permission to write the file. Save somewhere else, or close the program that uses it":
        "沒有權限寫入檔案。請換一個存放位置，或關掉正在使用該檔案的程式",
    "The translation model could not start, perhaps because graphics memory is full. Close games "
    "and similar programs, or switch to PLaMo 2B in Settings → Transcribe. The original "
    "subtitles were kept":
        "翻譯模型無法啟動，可能是顯示記憶體不足。請關掉遊戲等占用顯示卡的程式，或到「設定 → 轉錄」改用 PLaMo 2B，原文字幕已保留",
    "Graphics memory is full. Close games and similar programs, or choose a smaller model under "
    "Quality":
        "顯示記憶體不足。請關掉遊戲等占用顯示卡的程式，或把「品質」改成較小的模型",
    "The GPU libraries are incomplete; reinstall in Settings → System":
        "GPU 需要的函式庫不完整，請到「設定 → 系統」重新安裝執行環境",
    "Microsoft Visual C++ is missing or too old. Search for Visual C++ Redistributable, install "
    "the x64 version from Microsoft's website, restart Windows and try again":
        "Microsoft Visual C++ 元件沒有安裝或太舊。請搜尋「Visual C++ 可轉散發套件」，"
        "從 Microsoft 官方網站安裝 x64 版，重新開機後再試",
    "The speech model is incomplete; press Download model in Settings → Transcribe":
        "語音模型不完整，請到「設定 → 轉錄」按「下載模型」",
    "This file has no sound, so subtitles cannot be made": "這個檔案沒有聲音，無法產生字幕",
    "The file is damaged, or is not video or audio": "檔案損壞，或不是影音檔",
    "There is a network problem; check your connection and try again": "網路連線有問題，請檢查網路後再試",
    "Some videos in the playlist failed; the others are done. ": "播放清單有些影片沒有成功，其他的已經完成。",
    "Last error: {reason}": "最後一個錯誤：{reason}",

    # cookies.txt
    "No cookies.txt chosen yet": "還沒選擇 cookies.txt",
    "The file is too large to be a cookies.txt": "檔案太大，不像 cookies.txt",
    "cookies.txt is missing or unreadable; choose it again": "找不到或讀不到 cookies.txt，請重新選擇",
    "Wrong format; export cookies.txt in Netscape format": "格式不對，請匯出成 Netscape 格式的 cookies.txt",

    # Downloading
    "Playlist items, such as 1-10 or 1,3,5-7 (empty = all)": "播放清單項目範圍，例如 1-10 或 1,3,5-7（留空=全部）",
    "Download audio only (m4a)": "只下載音訊（m4a）",
    "Failed: {error}": "失敗: {error}",
    "  Input: {url_or_path}": "  輸入: {url_or_path}",
    "  Output folder: {out_dir}": "  輸出目錄: {out_dir}",
    "  Download video: {answer}": "  下載影片: {answer}",
    "yes": "是",
    "no": "否",
    "  Video quality: {video_quality}": "  影片畫質: {video_quality}",
    "Deleted {label}: {name}": "已刪除{label}: {name}",
    "Could not delete {label}: {error}": "刪除{label}失敗: {error}",
    "Running: {command}": "執行命令: {command}",
    "Command failed: {error}": "命令執行失敗: {error}",
    "Could not run the command: {error}": "執行錯誤: {error}",
    "Could not get the video information": "無法獲取影片資訊",
    "Error while getting the video information: {error}": "獲取影片資訊時發生錯誤: {error}",
    "Some playlist items failed to download; the finished ones were still processed":
        "播放清單有項目下載失敗；已完成項目仍已處理",
    "Using local file: {media_path}": "使用本地檔案: {media_path}",
    "This stream is live; recording from its start": "檢測到正在進行的直播，從頭開始錄製",
    "Playlist download finished": "播放清單下載完成",
    "Attempt {attempt} downloaded nothing new; no more retries": "第 {attempt} 次嘗試沒有新的下載，停止重試",
    "Attempt {attempt} downloaded {count} items and some failed; retrying (reading cookies "
    "again)...":
        "第 {attempt} 次嘗試下載了 {count} 個項目，部分失敗，重新嘗試（重新讀取 cookies）...",
    "Reached the retry limit ({max_retries}); stopping": "已達最大重試次數 ({max_retries})，停止",
    "Downloading video ({video_quality})...": "下載 {video_quality} 畫質影片檔案...",
    "The video download failed: {error}": "影片下載失敗: {error}",
    "The video download failed": "影片下載失敗",
    "Downloading audio...": "下載音訊檔案...",
    "Recording without cookies failed; it may be for members only, so retrying with cookies":
        "不帶 cookie 錄製失敗，可能是會員限定直播，改帶 cookie 重試",
    "--live-from-start failed; using a normal download": "--live-from-start 失敗，改用一般下載模式",
    "No newly downloaded file was found (skipped by the archive, or the download failed)":
        "未找到新下載的檔案（可能已被 archive 跳過，或下載失敗）",
    "Found {count} files ({reused} of them downloaded earlier and reused)":
        "找到 {count} 個檔案（其中 {reused} 個先前已下載，沿用）",
    "Found {count} newly downloaded files": "找到 {count} 個新下載檔案",

    # Merging a partly recorded stream
    "The video or audio is still empty, so they cannot be merged": "影像或聲音還沒錄到內容，沒辦法合併",
    "Merging video: %s": "合併影像: %s",
    "Merging audio: %s": "合併聲音: %s",
    "Merging failed; the recorded files are still there": "合併失敗，錄到的檔案都還在",
    "Merge finished: %s": "合併完成: %s",

    # Installation
    "  {percent}% of {total:.0f} MB": "  {percent}%（共 {total:.0f} MB）",
    "This Python version ({version}) is not supported. Install Python {newest} from its official "
    "website and start the program again":
        "不支援目前的 Python 版本（{version}），請從官方網站安裝 Python {newest}，再重新開啟程式",
    "The checksum list has no {name}": "檢查碼清單裡沒有 {name}",
    "Downloading ffmpeg…": "下載 ffmpeg…",
    "The ffmpeg download is incomplete (wrong checksum); please try again":
        "ffmpeg 下載的檔案不完整（檢查碼不符），請再試一次",
    "Removing the old environment…": "移除舊的執行環境…",
    "Creating a separate Python environment…": "建立獨立的 Python 環境…",
    "Installing packages (about 2 GB with an NVIDIA card)…": "安裝套件（有 NVIDIA 顯示卡時約 2 GB）…",
    "Checking the installation…": "檢查安裝結果…",
    "Installation finished": "執行環境安裝完成",
    "Usage: python runtime_env.py install [--clean]": "用法：python runtime_env.py install [--clean]",
    "Error: Installation failed: {error}": "錯誤: 安裝失敗：{error}",

    # Transcribing
    "TRANSLATE must be one of {choices}: {value}": "TRANSLATE 只能是 {choices}: {value}",
    "Audio conversion finished: {output_path}": "音訊轉換完成: {output_path}",
    "Transcribing...": "開始語音轉錄...",
    "Detected language: {language}, confidence: {confidence:.3f}":
        "檢測語言: {language}, 信心度: {confidence:.3f}",
    "Vocabulary: {hotwords}": "詞彙: {hotwords}",
    "Transcribed {percent}%": "轉錄進度 {percent}%",
    "Loading model: {model_name}": "載入模型: {model_name}",
    "Device: {device}, compute type: {compute_type}": "設備: {device}, 計算類型: {compute_type}",
    "Saving the SRT subtitles...": "儲存 SRT 字幕檔案...",
    "Whisper seems stuck repeating numbers: {count} number-only subtitles in a row from {start}. "
    "The subtitles were not updated, and the media and temporary audio were kept; check them and "
    "transcribe again.":
        "疑似數字轉錄迴圈：{start} 起連續 {count} 段純數字。字幕未更新，媒體與暫存音訊已保留，請檢查後重新轉錄。",
    "Kept the earlier subtitles as {name}": "已保留原本的字幕: {name}",
    "Finished saving the SRT subtitles: {output_path}": "SRT 字幕檔案儲存完成: {output_path}",
    "Playlist item {index}/{count}: {name}": "處理播放清單項目 {index}/{count}: {name}",
    "Processing finished!": "處理完成!",
    "Processing failed: {error}": "處理失敗: {error}",
    "The translation did not finish; the original subtitles were kept. {error}":
        "翻譯沒有完成，原文字幕已保留。{error}",
    "Settings:": "配置資訊:",
    "  Language: {language}": "  語言: {language}",
    "auto-detect": "自動檢測",
    "  Model: {model_name}": "  模型: {model_name}",
    "  Device: {device}": "  設備: {device}",
    "  Translate: {translate}": "  翻譯: {translate}",
    "Preparing the audio for transcription...": "需要文字輸出，開始音訊處理和語音轉錄...",
    "Temporary audio removed": "已清理臨時音訊檔案",
    "Could not remove the temporary files: {error}": "清理臨時檔案失敗: {error}",
    "thumbnail": "封面",
    "Cancelled by the user": "用戶取消操作",
    "Unexpected error: {error}": "程式執行失敗: {error}",
    "The audio is not 16 kHz mono": "音訊格式不是 16 kHz 單聲道",
    "Could not check for a voice; keeping the subtitle \"{text}\": {error}":
        "無法確認有沒有人聲，保留字幕「{text}」: {error}",
    "Skipped an invented subtitle (no voice at {minutes:02d}:{seconds:02d}): {text}":
        "略過假字幕（{minutes:02d}:{seconds:02d} 沒有人聲）: {text}",
    "Could not check the subtitle times; left as they are: {error}": "無法檢查字幕時間，維持原樣: {error}",

    # Translating
    "The subtitle file is not UTF-8; save it as UTF-8 in Notepad and try again":
        "字幕檔不是 UTF-8 編碼，請用記事本另存成 UTF-8 再試",
    "The translation model failed to start:": "翻譯模型啟動失敗：",
    "The translation model took too long to start": "翻譯模型啟動逾時",
    "Line {index} could not be translated; kept as is: {text}": "第 {index} 句翻不出來，保留原文: {text}",
    "Already in the target language, no translation needed: {name}":
        "原文已經是要翻成的語言，不用翻譯: {name}",
    "Translating the subtitles...": "開始翻譯字幕...",
    "Translated {percent}%": "翻譯進度 {percent}%",
    "Loading translation model: {label}": "載入翻譯模型: {label}",
    "Finished saving the translated subtitles: {output}": "翻譯字幕儲存完成: {output}",
    "This file has no subtitles": "這個檔案裡沒有字幕",
    "Usage: python translate.py <subtitles.srt>": "用法：python translate.py <字幕.srt>",
    "The translation did not finish: {error}": "翻譯沒有完成: {error}",
    "TRANSLATE_MODEL must be one of {choices}: {value}": "TRANSLATE_MODEL 只能是 {choices}: {value}",
    "Downloading the {label}: {percent}% of {total:.1f} GB":
        "下載{label} {percent}%（共 {total:.1f} GB）",
    "The {label} download was interrupted; trying again continues from there":
        "{label}下載中斷，再試一次會從斷掉的地方繼續",
    "The {label} has a wrong checksum and was deleted; please try again":
        "{label}的檢查碼不符，已刪除，請再試一次",
    "translation tool": "翻譯工具",
    "Error: No such translation model: {model} (available: {choices})":
        "錯誤: 沒有這個翻譯模型：{model}（可用 {choices}）",
    "Error: Download failed: {error}": "錯誤: 下載失敗：{error}",
    "Translation model download finished": "翻譯模型下載完成",
    " [incomplete].mp4": " [未錄完].mp4",
}
