import ast
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

import cookies_file
import error_help
import downloader
import gui
import hallucination
import i18n
import live_merge
import locale_zh
import model_cache
import runtime_env
import segments
import settings_window
import theme
import translate
import translator_files
import vc_runtime
import widgets
import ytdlp_common
from media_downloader import VideoInfoExtractor
from transcribe import (
    MediaDownloader, TranscriptionConfig, WhisperTranscriber, TranscriptionPipeline,
)

i18n.use("en")  # the tests check the English texts, whatever the system language


def config(out_dir: Path) -> TranscriptionConfig:
    return TranscriptionConfig(
        url_or_path="https://example.test/playlist?list=1",
        language=None,
        out_dir=out_dir,
        download_video=False,
        video_quality="best",
        model_name="tiny",
        compute_type="int8",
        device="cpu",
        beam_size=5,
        playlist_items="1-2",
        cookies_file="",
        cookies_from_browser="",
    )


class CoreTests(unittest.TestCase):
    @staticmethod
    def segments(texts):
        return (SimpleNamespace(start=i, end=i + 1, text=text)
                for i, text in enumerate(texts))

    def test_transcription_does_not_condition_on_previous_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            transcriber = WhisperTranscriber(config(Path(tmp)))
            transcriber.model = Mock()
            transcriber.model.transcribe.return_value = (
                self.segments(["こんにちは"]),
                SimpleNamespace(language="ja", language_probability=1.0),
            )
            with patch.object(transcriber, "_load_model"):
                transcriber.transcribe(Path(tmp) / "audio.wav", Path(tmp) / "audio.srt")
            kwargs = transcriber.model.transcribe.call_args.kwargs
            self.assertFalse(kwargs["condition_on_previous_text"])

    def test_voices_over_music_are_not_skipped_as_silence(self):
        for words in ("", "さくらもち"):  # with a vocabulary the audio is transcribed twice
            with self.subTest(words=words), tempfile.TemporaryDirectory() as tmp:
                cfg = config(Path(tmp))
                cfg.hotwords = words
                transcriber = WhisperTranscriber(cfg)
                transcriber.model = Mock()
                transcriber.model.transcribe.side_effect = lambda *a, **k: (
                    iter([]), SimpleNamespace(language="ja", language_probability=1.0))
                with patch.object(transcriber, "_load_model"):
                    transcriber.transcribe(Path(tmp) / "a.wav", Path(tmp) / "a.srt")
                calls = transcriber.model.transcribe.call_args_list
                self.assertEqual(len(calls), 2 if words else 1)
                for call in calls:
                    self.assertTrue(call.kwargs["vad_filter"])
                    self.assertEqual(call.kwargs["vad_parameters"], {"threshold": 0.2})

    def test_numeric_loop_preserves_subtitle_and_media(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            cfg = config(out_dir)
            cfg.delete_after_transcribe = True
            pipeline = TranscriptionPipeline(cfg)
            media = out_dir / "audio.m4a"
            media.write_bytes(b"media")
            subtitle = out_dir / "audio.srt"
            subtitle.write_text("previous subtitle", encoding="utf-8")
            pipeline.transcriber.model = Mock()
            pipeline.transcriber.model.transcribe.return_value = (
                self.segments([str(i) for i in range(1, 100)]),
                SimpleNamespace(language="ja", language_probability=1.0),
            )

            def convert(_input, output):
                output.write_bytes(b"wav")

            with patch("transcribe.AudioProcessor.convert_to_wav", side_effect=convert), \
                    patch.object(pipeline.transcriber, "_load_model"):
                with self.assertRaisesRegex(RuntimeError, "repeating numbers"):
                    pipeline._process_transcription(media, "audio")
            self.assertEqual(subtitle.read_text(encoding="utf-8"), "previous subtitle")
            self.assertTrue(media.exists())
            self.assertTrue((out_dir / "audio.yt-subtitler.wav").exists())
            self.assertEqual(list(out_dir.glob("*.tmp")), [])

    def test_wav_files_of_the_user_are_never_overwritten_or_deleted(self):
        for source in ("song.mp4", "song.wav"):
            with self.subTest(source=source), tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp)
                (out_dir / "song.mp4").write_bytes(b"video")
                (out_dir / "song.wav").write_bytes(b"the user's own")
                cfg = config(out_dir)
                cfg.url_or_path = str(out_dir / source)
                pipeline = TranscriptionPipeline(cfg)
                with patch("transcribe.AudioProcessor.convert_to_wav",
                           side_effect=lambda _i, o: o.write_bytes(b"wav")), patch.object(
                               pipeline.transcriber, "transcribe", return_value="ja"):
                    pipeline._process_transcription(out_dir / source, "song")
                self.assertEqual((out_dir / "song.wav").read_bytes(), b"the user's own")
                self.assertEqual({path.name for path in out_dir.iterdir()},
                                 {"song.mp4", "song.wav"})

    def test_short_dance_counts_are_saved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audio.srt"
            texts = [str(i) for i in range(1, 9)] + ["もう一回"]
            texts = texts * 5
            WhisperTranscriber(config(Path(tmp)))._save_subtitles(self.segments(texts), path)
            self.assertIn("もう一回", path.read_text(encoding="utf-8"))

    def test_failed_segment_iterator_preserves_existing_subtitle(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "audio.srt"
            path.write_text("previous subtitle", encoding="utf-8")

            def failing_segments():
                yield SimpleNamespace(start=0, end=1, text="こんにちは")
                raise RuntimeError("decoding failed")

            transcriber = WhisperTranscriber(config(Path(tmp)))
            with self.assertRaisesRegex(RuntimeError, "decoding failed"):
                transcriber._save_subtitles(failing_segments(), path)
            self.assertEqual(path.read_text(encoding="utf-8"), "previous subtitle")
            self.assertEqual(list(Path(tmp).glob("*.tmp")), [])

    def test_srt_timestamp_carries_rounded_milliseconds(self):
        self.assertEqual(WhisperTranscriber._format_timestamp(1.9996), "00:00:02,000")
        self.assertEqual(WhisperTranscriber._format_timestamp(-1), "00:00:00,000")

    def test_all_new_playlist_files_are_returned(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            old = out_dir / "old.m4a"
            old.touch()
            first = out_dir / "first.m4a"
            second = out_dir / "second.mp4"
            first.touch()
            second.touch()

            found = MediaDownloader(config(out_dir))._find_downloaded_files({old})

            self.assertEqual({path for path, _ in found}, {first, second})

    def test_stalled_playlist_is_marked_incomplete(self):
        with tempfile.TemporaryDirectory() as tmp:
            media_downloader = MediaDownloader(config(Path(tmp)))
            result = SimpleNamespace(returncode=1)
            with patch("media_downloader.subprocess.run", return_value=result) as run:
                media_downloader._run_playlist_with_retry(["yt-dlp", "url"])

            self.assertTrue(media_downloader.download_incomplete)
            self.assertEqual(run.call_count, 2)

    @staticmethod
    def fake_app(**values):
        defaults = dict(playlist="1-3", transcribe=True, language="Auto-detect",
                        model="tiny", gpu=False, video=False, delete=True,
                        cookies="firefox", compute="int8", beam=5, quality="best",
                        vocabulary="", translate="", translator="plamo-8b")
        defaults.update(values)

        def var(v):
            return SimpleNamespace(get=lambda: v)

        return SimpleNamespace(
            cookies_code=lambda: defaults["cookies"], cookies_file_var=var("D:/c.txt"),
            compute_type_var=var(defaults["compute"]),
            beam_size_var=var(defaults["beam"]), video_quality_var=var(defaults["quality"]),
            playlist_items_var=var(defaults["playlist"]),
            transcribe_var=var(defaults["transcribe"]), language_var=var(defaults["language"]),
            model_var=var(defaults["model"]), use_gpu_var=var(defaults["gpu"]),
            download_video_var=var(defaults["video"]),
            delete_media_after_var=var(defaults["delete"]),
            firefox_profile="C:/ff", vocabulary_var=var(defaults["vocabulary"]),
            translate_code=lambda: defaults["translate"],
            translator_code=lambda: defaults["translator"],
        )

    def test_local_file_ignores_playlist_and_cookies_and_is_never_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "talk.mp4"
            media.write_bytes(b"media")
            command, env = gui.App._build_command(self.fake_app(), str(media), "D:/out")

        self.assertEqual(command[-1], str(media.resolve()))
        self.assertEqual(env["OUT_DIR"], "D:/out")
        self.assertNotIn("DELETE_AFTER_TRANSCRIBE", env)
        self.assertNotIn("--playlist-items", command)
        self.assertNotIn("COOKIES_FROM_BROWSER", env)

    def test_an_output_folder_that_cannot_be_made_is_explained(self):
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "file"
            blocker.write_bytes(b"")
            app = Mock(worker=None, **{"_validate.return_value": "",
                                       "out_dir_var.get.return_value": str(blocker / "videos")})
            gui.App._on_start_clicked(app)
        self.assertIn("Cannot save there: ", app._show_error.call_args.args[0])
        app._run_job.assert_not_called()

    def test_a_url_like_an_option_is_not_read_as_one(self):
        cfg = config(Path("out"))
        cfg.url_or_path, cfg.playlist_items = "-abcdefghij", ""
        downloader_ = MediaDownloader(cfg)
        commands = [downloader_._build_video_download_command(),
                    downloader_._build_live_download_command()]
        result = SimpleNamespace(returncode=0, stdout="{}")
        with patch("media_downloader.CommandRunner.run_command", return_value=result) as run:
            VideoInfoExtractor.get_video_info("-abcdefghij")
            with patch.object(downloader_, "_find_downloaded_files"):
                downloader_._download_audio()
        commands += [call.args[0] for call in run.call_args_list]
        downloader_._read_reported_files()  # deletes the temporary report
        self.assertEqual(len(commands), 4)
        for command in commands:
            self.assertEqual(command[-2:], ["--", "-abcdefghij"])

    def test_delete_after_transcribe_keeps_local_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            media = out_dir / "audio.m4a"
            media.write_bytes(b"media")
            cfg = config(out_dir)
            cfg.url_or_path = str(media)
            cfg.delete_after_transcribe = True
            pipeline = TranscriptionPipeline(cfg)
            with patch("transcribe.AudioProcessor.convert_to_wav",
                       side_effect=lambda _i, o: o.write_bytes(b"wav")), patch.object(
                pipeline.transcriber, "transcribe"
            ):
                pipeline._process_transcription(media, "audio")
            self.assertTrue(media.exists())

    def test_cancel_stops_the_child_processes_too(self):
        # Stopping only the parent would leave yt-dlp and ffmpeg running; nor may the parent start
        # another one meanwhile.
        child = "import time; print('up', flush=True); time.sleep(60)"
        parent = ("import subprocess, sys; "
                  f"p = subprocess.Popen([sys.executable, '-c', {child!r}]); "
                  "print('pid', p.pid, flush=True); p.wait(); print('restarted', flush=True)")
        lines, results = [], []
        worker = gui.DownloadWorker([sys.executable, "-c", parent], {}, lines.append,
                                    results.append)
        worker.start()
        deadline = time.time() + 15
        while len(lines) < 2 and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(lines), 2, lines)
        worker.kill()
        # The child holds the same output pipe, so while it lives the worker never reaches the end.
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results, [False])
        self.assertNotIn("restarted", lines)

    def test_log_pane_restore_scrolls_once_and_keeps_entries(self):
        import tkinter as tk
        import widgets

        theme.apply("dark")
        root = tk.Tk()
        try:
            theme.init(root)
            old = widgets.LogPane(root)
            for i in range(50):
                old.append(f"line {i}", "ok" if i % 2 else "normal", f"10:00:{i:02d}")
            snap = old.snapshot()

            new = widgets.LogPane(root)
            scrolls = []
            real_see = new.text.see
            new.text.see = lambda *a: (scrolls.append(a), real_see(*a))[1]
            new.restore(snap)

            self.assertEqual(new.entries, old.entries)
            # One see() per line would make changing the theme slower as the log grows
            self.assertEqual(len(scrolls), 1)
            self.assertIn("line 49", new.text.get("1.0", "end"))
        finally:
            root.destroy()

    def _record_live(self, return_codes, browser="firefox:/p"):
        """Run MediaDownloader._record_live and return each yt-dlp command in order.

        return_codes also fixes the number of calls: one too many fails, because the codes run out.
        """
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(Path(tmp))
            cfg.url_or_path = "https://example.test/watch?v=live1"
            cfg.cookies_from_browser = browser
            media_downloader = MediaDownloader(cfg)
            results = [SimpleNamespace(returncode=code) for code in return_codes]
            with patch.object(media_downloader.command_runner, "run_command",
                              side_effect=results) as run:
                media_downloader._record_live()
            media_downloader._read_reported_files()
        return [call.args[0] for call in run.call_args_list]

    def test_live_public_stream_never_touches_cookies(self):
        (command,) = self._record_live([0])
        self.assertIn("--live-from-start", command)
        self.assertNotIn("--cookies", command)
        self.assertNotIn("--cookies-from-browser", command)

    def test_live_retries_with_browser_cookies_when_first_attempt_fails(self):
        first, second = self._record_live([1, 0])
        self.assertNotIn("--cookies-from-browser", first)
        self.assertIn("--live-from-start", second)
        self.assertIn("--cookies-from-browser", second)

    def test_live_falls_back_to_regular_when_both_attempts_fail(self):
        _, _, regular = self._record_live([1, 1, 0])
        self.assertNotIn("--live-from-start", regular)
        self.assertIn("--merge-output-format", regular)
        self.assertIn("--cookies-from-browser", regular)

    def test_live_without_cookie_source_tries_once_then_falls_back(self):
        first, regular = self._record_live([1, 0], browser="")
        self.assertIn("--live-from-start", first)
        self.assertNotIn("--live-from-start", regular)

    def test_log_line_parsing_classifies_backend_and_raw_lines(self):
        ts, msg, kind = gui.parse_log_line(
            "2026-11-08 15:44:34,556 - INFO - Audio conversion finished: a.wav")
        self.assertEqual((ts, msg, kind), (
            "2026-11-08 15:44:34", "Audio conversion finished: a.wav", "ok"))
        self.assertEqual(gui.parse_log_line("2026-11-08 15:44:34,556 - ERROR - boom")[2], "error")
        line = "2026-11-08 15:44:34,556 - WARNING - slow"
        self.assertEqual(gui.parse_log_line(line)[2], "accent")
        # Raw output without a time (such as yt-dlp's) gets the current time.
        with patch("gui.datetime") as clock:
            clock.now.return_value = datetime(2026, 11, 8, 9, 5, 7)
            self.assertEqual(
                gui.parse_log_line("[download]  45.3% of 120MiB"),
                ("2026-11-08 09:05:07", "[download]  45.3% of 120MiB", "dim"))
        self.assertEqual(gui.parse_log_line("Error: cannot start")[2], "error")

    def test_newest_media_since_ignores_old_and_non_media_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new, note = Path(tmp) / "old.mp4", Path(tmp) / "new.m4a", Path(tmp) / "x.txt"
            for path in (old, new, note):
                path.write_bytes(b"x")
            os.utime(old, (1000, 1000))
            self.assertEqual(gui.newest_media_since(tmp, 5000), new)
            self.assertIsNone(gui.newest_media_since(tmp, time.time() + 3600))
            self.assertIsNone(gui.newest_media_since(str(Path(tmp) / "missing"), 0))

    def test_shorten_path_keeps_both_ends(self):
        self.assertEqual(gui.shorten_path("D:/a/b.mp4"), "D:/a/b.mp4")
        short = gui.shorten_path("D:/" + "x" * 200 + "/end.mp4", limit=40)
        self.assertLessEqual(len(short), 40)
        self.assertTrue(short.startswith("D:/") and short.endswith("/end.mp4") and "…" in short)

    def test_subtitles_only_downloads_audio_and_keeps_nothing_with_chosen_options(self):
        # Subtitles without the media (delete=True): audio is enough.
        _, env = gui.App._build_command(
            self.fake_app(video=True, compute="float16", beam=3, quality="720p"),
            "https://x.test/v", "D:/out"
        )
        self.assertEqual(env["DOWNLOAD_VIDEO"], "false")
        self.assertNotIn("VIDEO_QUALITY", env)
        self.assertEqual(env["DELETE_AFTER_TRANSCRIBE"], "true")
        self.assertEqual((env["COMPUTE_TYPE"], env["BEAM_SIZE"]), ("float16", 3))

    def test_video_with_subtitles_keeps_the_video(self):
        command, env = gui.App._build_command(
            self.fake_app(video=True, delete=False, quality="720p"), "https://x.test/v", "D:/out"
        )
        self.assertEqual(Path(command[1]).name, "transcribe.py")
        self.assertEqual((env["DOWNLOAD_VIDEO"], env["VIDEO_QUALITY"]), ("true", "720p"))
        self.assertNotIn("DELETE_AFTER_TRANSCRIBE", env)

    def test_media_is_deleted_after_transcribing_but_never_a_local_input(self):
        for local in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                media = Path(tmp) / "audio.m4a"
                media.write_bytes(b"media")
                cfg = config(Path(tmp))
                cfg.url_or_path = str(media) if local else "https://example.test/v"
                cfg.delete_after_transcribe = True
                pipeline = TranscriptionPipeline(cfg)
                if not local:
                    pipeline.downloader.created = {media}
                with patch("transcribe.AudioProcessor.convert_to_wav",
                           side_effect=lambda _i, o: o.write_bytes(b"wav")), patch.object(
                    pipeline.transcriber, "transcribe"
                ):
                    pipeline._process_transcription(media, media.stem)
                self.assertEqual(media.exists(), local)

    def _subtitles_only(self, out_dir, existing, downloaded, reported):
        """Run a job that keeps only the subtitles; return the names left in the folder."""
        for name in existing:
            (out_dir / name).write_bytes(b"user")
        cfg = config(out_dir)
        cfg.url_or_path, cfg.playlist_items = "https://example.test/watch?v=1", ""
        cfg.delete_after_transcribe = True
        pipeline = TranscriptionPipeline(cfg)

        def download(command, **_kwargs):
            for name in downloaded:
                (out_dir / name).write_bytes(b"new")
            report = Path(command[command.index("--print-to-file") + 2])
            report.write_text("".join(f"{out_dir / name}\n" for name in reported),
                              encoding="utf-8")

        def transcribe(_wav, srt):
            srt.write_text("text", encoding="utf-8")
            return "ja"

        with patch("media_downloader.VideoInfoExtractor.get_video_info", return_value={}), \
                patch("transcribe.vc_runtime.is_outdated", return_value=False), \
                patch.object(pipeline.downloader.command_runner, "run_command",
                             side_effect=download), \
                patch("transcribe.AudioProcessor.convert_to_wav",
                      side_effect=lambda _i, o: o.write_bytes(b"wav")), \
                patch.object(pipeline.transcriber, "transcribe", side_effect=transcribe):
            pipeline.run()
        return {path.name for path in out_dir.iterdir()}

    def test_media_downloaded_earlier_is_kept_when_only_subtitles_are_wanted(self):
        with tempfile.TemporaryDirectory() as tmp:
            left = self._subtitles_only(Path(tmp), ["a.m4a"], [], ["a.m4a"])
        self.assertEqual(left, {"a.m4a", "a.srt"})

    def test_only_thumbnails_from_this_job_are_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            left = self._subtitles_only(
                Path(tmp), ["a.jpg"], ["a.m4a", "a.webp"], ["a.m4a"])
        self.assertEqual(left, {"a.jpg", "a.srt"})

    def test_files_other_programs_save_meanwhile_are_left_alone(self):
        # The output folder is often Downloads, where a browser may finish a video at any time.
        for reported, expected in ((["a.m4a"], {"a.srt", "other.mp4"}),
                                   ([], {"a.m4a", "a.srt", "other.mp4", "other.srt"})):
            with self.subTest(reported=reported), tempfile.TemporaryDirectory() as tmp:
                left = self._subtitles_only(Path(tmp), [], ["a.m4a", "other.mp4"], reported)
                self.assertEqual(left, expected)

    def test_different_subtitles_are_kept_as_a_backup(self):
        with tempfile.TemporaryDirectory() as tmp:
            output, temporary = Path(tmp) / "a.srt", Path(tmp) / "a.tmp"
            for text in ("mine", "first", "first", "second"):
                temporary.write_text(text, encoding="utf-8")
                translate.replace_subtitles(temporary, output)
            self.assertEqual(
                {path.name: path.read_text(encoding="utf-8") for path in Path(tmp).iterdir()},
                {"a.srt": "second", "a.srt.bak": "mine", "a.srt.bak2": "first"})

    def test_local_file_is_transcribed_without_playlist_cookies_or_deleting(self):
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "talk.mp4"
            media.write_bytes(b"media")
            command, env = gui.App._build_command(self.fake_app(), str(media), "D:/out")
        self.assertEqual(Path(command[1]).name, "transcribe.py")
        self.assertEqual(command[2:], ["--", str(media.resolve())])
        for name in ("COOKIES_FROM_BROWSER", "DELETE_AFTER_TRANSCRIBE"):
            self.assertNotIn(name, env)

    def test_quality_is_in_video_names_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader_ = MediaDownloader(config(Path(tmp)))
            video = downloader_._build_video_download_command()
            live = downloader_._build_live_download_command()
        self.assertIn("height", video[video.index("-o") + 1])
        self.assertNotIn("height", live[live.index("-o") + 1])

    def test_download_video_passes_quality(self):
        command, env = gui.App._build_command(
            self.fake_app(transcribe=False, video=True, quality="720p"),
            "https://x.test/v", "D:/out"
        )
        self.assertEqual((env["DOWNLOAD_VIDEO"], env["VIDEO_QUALITY"]), ("true", "720p"))
        self.assertEqual(Path(command[1]).name, "downloader.py")

    def test_only_the_chosen_cookie_source_is_passed(self):
        for choice, expected in (("none", (None, None)), ("firefox", ("firefox", None)),
                                 ("file", (None, "D:/c.txt"))):
            _, env = gui.App._build_command(self.fake_app(
                cookies=choice), "https://x.test/v", "D:/o")
            self.assertEqual(
                (env.get("COOKIES_FROM_BROWSER"), env.get("COOKIES_FILE")), expected)

    def test_firefox_is_off_until_the_user_agrees(self):
        self.assertEqual(gui.Settings().cookies, "none")

    def test_cookie_choice_needs_consent_and_is_saved_at_once(self):
        for agree, expected in ((False, "none"), (True, "firefox")):
            app = Mock(settings=Mock(cookies="none"))
            app.cookies_code.return_value = "firefox"
            app._confirm_firefox_cookies.return_value = agree
            gui.App._on_cookies_changed(app)
            self.assertEqual(app.settings.cookies, expected)
            self.assertEqual(app.settings.save.called, agree)
            if not agree:
                app.cookies_var.set.assert_called_once_with(gui.COOKIE_LABELS["none"])
        # Withdrawing needs no question and is saved at once.
        app.cookies_code.return_value = "none"
        gui.App._on_cookies_changed(app)
        self.assertEqual((app.settings.cookies, app.settings.save.call_count), ("none", 2))
        app._confirm_firefox_cookies.assert_called_once()

    def test_cookie_file_is_checked_and_only_a_copy_is_used(self):
        row = "\t".join([".youtube.com", "TRUE", "/", "TRUE", "0", "SID", "secret"])
        with tempfile.TemporaryDirectory() as tmp, \
                patch("cookies_file.RUNTIME_DIR", Path(tmp) / "runtime"):
            file = Path(tmp) / "c.txt"
            for content, ok in ((f"# Netscape HTTP Cookie File\n{row}\n", True),
                                (f"#HttpOnly_{row}\n", True), (f"# {row}\n", False),
                                ('[{"name": "SID"}]', False), ("", False)):
                file.write_text(content, encoding="utf-8")
                self.assertEqual(cookies_file.find_problem(str(file)) == "", ok, content)
            self.assertTrue(cookies_file.find_problem(""))
            self.assertTrue(cookies_file.find_problem(str(file) + ".missing"))
            copy, stale = cookies_file.make_copy(str(file)), cookies_file.make_copy(str(file))
            self.assertNotEqual(copy, file)
            os.utime(stale, (0, 0))
            cookies_file.remove_stale_copies()
            self.assertEqual((copy.exists(), stale.exists(), file.exists()), (True, False, True))

    def test_downloader_reads_env_and_flags_override_it(self):
        env = {"DOWNLOAD_VIDEO": "false", "VIDEO_QUALITY": "720p",
               "OUT_DIR": "D:/env", "COOKIES_FILE": "c.txt"}
        with patch.dict(os.environ, env), patch("sys.argv", ["downloader.py", "--", "URL"]):
            cfg = downloader.parse_config()
        self.assertEqual(
            (cfg.url_or_path, cfg.download_video, cfg.video_quality,
             cfg.out_dir, cfg.cookies_file),
            ("URL", False, "720p", Path("D:/env"), "c.txt"))
        flags = ["downloader.py", "--audio-only", "--quality", "480p",
                 "--out-dir", "D:/x", "URL"]
        with patch.dict(os.environ, {}, clear=False), patch("sys.argv", flags):
            for name in env:
                os.environ.pop(name, None)
            cfg = downloader.parse_config()
            with patch("sys.argv", ["downloader.py", "URL"]):
                self.assertTrue(downloader.parse_config().download_video)
        self.assertEqual(
            (cfg.download_video, cfg.video_quality, cfg.out_dir), (False, "480p", Path("D:/x")))

    def test_unmerged_recording_is_found_until_it_is_merged(self):
        with tempfile.TemporaryDirectory() as tmp:
            def write(name, age, content="x"):
                path = Path(tmp) / name
                path.write_text(content)
                os.utime(path, (1000 - age, 1000 - age))
                return path
            for name in ("done.mp4", "half.f137.mp4", "half.f140.m4a.part", "空.f1.mkv"):
                write(name, 0, "" if "空" in name else "x")
            self.assertIsNone(live_merge.find_unmerged(tmp))
            old = [write("old.f140.mkv", 50), write("old.f248.mkv", 50)]
            new = [write("a [id] 直播.f140.mkv", 9), write("a [id] 直播.f248.mkv", 5)]
            found = live_merge.find_unmerged(tmp)
            self.assertEqual(found.pieces, new)
            self.assertEqual(found.output.name, "a [id] 直播 [incomplete].mp4")
            self.assertIsNone(live_merge.find_unmerged(tmp, since=996))
            write(found.output.name, 1)
            self.assertEqual(live_merge.find_unmerged(tmp).pieces, old)
            write(new[1].name, 0)  # recording continued after the merge
            self.assertEqual(live_merge.find_unmerged(tmp).pieces, new)
        self.assertIsNone(live_merge.find_unmerged(tmp))

    def test_failed_merge_keeps_the_pieces_and_leaves_no_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            pieces = [Path(tmp) / "a.f1.mkv", Path(tmp) / "a.f2.mkv"]
            for piece in pieces:
                piece.write_text("x")
            output = Path(tmp) / "a [incomplete].mp4"

            def fail(command, **_):
                Path(command[-1]).write_text("half")
                raise subprocess.CalledProcessError(1, command)
            with patch("live_merge._stream_types", side_effect=[{"video"}, {"audio"}]), \
                    patch("live_merge.subprocess.run", side_effect=fail), \
                    self.assertRaises(RuntimeError):
                live_merge.merge(output, pieces)
            self.assertEqual(sorted(Path(tmp).iterdir()), pieces)

    def test_failed_video_download_shows_the_real_reason(self):
        wrapper = "2026-12-27 10:12:50,1 - ERROR - Failed: The video download failed"
        blocked = "ERROR: [youtube] x: Sign in to confirm you’re not a bot. This helps"
        self.assertIn("wants a login", error_help.explain([blocked, wrapper]))
        self.assertEqual(error_help.explain(["ERROR: something new", wrapper]), "")

    def test_sentences_lost_to_the_vocabulary_are_restored(self):
        def make(*items):
            return [SimpleNamespace(start=a, end=b, text=text) for a, b, text in items]
        plain = make((0, 2, "ノビ伸びたです"), (3, 6, "今日は一発勝負でいきます"),
                     (7, 10, "緊張しなかったけどな"), (11, 12, "よし"))
        hot = make((0, 2, "野比のび太です"), (3, 10, "チャオズ"), (11, 12, "よし"),
                   (20, 21, "チャオズ"))
        result = segments.restore_missing(hot, plain, ["野比のび太", "チャオズ"])
        self.assertEqual([item.text for item in result],
                         ["野比のび太です", "今日は一発勝負でいきます", "緊張しなかったけどな", "よし"])
        # With nothing missing, only the result with the vocabulary is used.
        hot = make((0, 2, "野比のび太です"), (3, 10, "今日は一発勝負 緊張しなかった"),
                   (11, 12, "よし"))
        self.assertEqual(segments.restore_missing(hot, plain, ["野比のび太"]), hot)

    def test_long_subtitles_shrink_to_where_someone_speaks(self):
        def trim_to_voice(start, end, parts):
            segment = SimpleNamespace(start=start, end=end, text="x")
            with patch("hallucination.voice_parts", side_effect=[parts]):
                result, = segments.trim_to_voice([segment], Path("a.wav"))
            return round(result.start, 2), round(result.end, 2)
        # A subtitle that is early: it starts with the end of the last sentence, the real one comes
        # at the end.
        self.assertEqual(trim_to_voice(100, 120, [(100, 100.1), (117, 119)]), (116.8, 119.2))
        self.assertEqual(trim_to_voice(100, 120, [(100.1, 102)]), (100, 102.2))
        self.assertEqual(trim_to_voice(100, 120, [(100, 101), (118, 119)]), (100, 119.2))
        # Too short is extended to 1 second, but never beyond the original range.
        self.assertEqual(trim_to_voice(100, 120, [(119.9, 120)]), (119, 120))
        self.assertEqual(trim_to_voice(100, 120, [(100, 100.1)]), (100, 101))
        # No voice, a failed check, or not long to begin with: unchanged.
        self.assertEqual(trim_to_voice(100, 120, []), (100, 120))
        self.assertEqual(trim_to_voice(100, 120, OSError()), (100, 120))
        self.assertEqual(trim_to_voice(100, 104, [(103, 104)]), (100, 104))

    def test_only_our_own_logs_are_listed_for_deletion(self):
        with tempfile.TemporaryDirectory() as tmp, patch("gui.LOG_DIR", Path(tmp)):
            self.assertEqual(gui.log_files(), [])
            own = Path(tmp) / datetime(2026, 1, 2, 3, 4, 5).strftime(gui.LOG_NAME)
            for path in (own, Path(tmp) / "筆記.txt", Path(tmp) / "transcription_log_重要.txt"):
                path.touch()
            self.assertEqual(gui.log_files(), [own])

    def test_vocabulary_is_split_deduplicated_and_keeps_translations(self):
        self.assertEqual(
            gui.parse_vocabulary(" メン限=會員限定、Apex Legends，野比のび太＝野比大雄;野比のび太\n、=x"),
            [("メン限", "會員限定"), ("Apex Legends", ""), ("野比のび太", "野比大雄")])
        self.assertEqual(gui.parse_vocabulary(""), [])

    def test_vocabulary_sends_only_the_source_words_within_the_limit(self):
        _, env = gui.App._build_command(
            self.fake_app(vocabulary="メン限=會員限定、さくらもち"), "https://x.test/v", "D:/o")
        self.assertEqual(env["HOTWORDS"], "メン限 さくらもち")
        for app in (self.fake_app(), self.fake_app(transcribe=False, vocabulary="a")):
            self.assertNotIn("HOTWORDS", gui.App._build_command(
                app, "https://x.test/v", "D:/o")[1])
        words = "、".join(f"{i:02d}" + "あ" * 38 for i in range(5))
        self.assertEqual(len(gui.used_vocabulary(words)), gui.VOCABULARY_LIMIT // 40)

    def test_playlist_items_share_one_loaded_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            transcriber = WhisperTranscriber(config(Path(tmp)))
            fake = Mock()
            fake.WhisperModel.return_value.transcribe.side_effect = lambda *a, **k: (
                iter([]), SimpleNamespace(language="en", language_probability=1.0))
            with patch.dict(sys.modules, {"faster_whisper": fake}):
                for name in ("a", "b"):
                    transcriber.transcribe(Path(tmp) / f"{name}.wav", Path(tmp) / f"{name}.srt")
                self.assertEqual(fake.WhisperModel.call_count, 1)
                transcriber.release()
                transcriber.transcribe(Path(tmp) / "c.wav", Path(tmp) / "c.srt")
                self.assertEqual(fake.WhisperModel.call_count, 2)

    def test_transcriber_passes_hotwords_only_when_set(self):
        for words in ("", "さくらもち"):
            with tempfile.TemporaryDirectory() as tmp:
                cfg = config(Path(tmp))
                cfg.hotwords = words
                transcriber = WhisperTranscriber(cfg)
                transcriber.model = Mock()
                transcriber.model.transcribe.return_value = (
                    iter([]), SimpleNamespace(language="ja", language_probability=1.0))
                with patch.object(transcriber, "_load_model"):
                    transcriber.transcribe(Path(tmp) / "a.wav", Path(tmp) / "a.srt")
                kwargs = transcriber.model.transcribe.call_args.kwargs
                self.assertEqual(kwargs.get("hotwords", ""), words)

    def test_cached_model_always_runs_offline(self):
        with patch("gui.is_model_cached", return_value=True):
            _, env = gui.App._build_command(self.fake_app(), "https://x.test/v", "D:/out")
        self.assertEqual(env["HF_HUB_OFFLINE"], 1)

    def test_uncached_model_is_downloaded_at_run_time(self):
        with patch("gui.is_model_cached", return_value=False):
            _, env = gui.App._build_command(self.fake_app(), "https://x.test/v", "D:/out")
        self.assertNotIn("HF_HUB_OFFLINE", env)

    def test_model_cache_follows_the_hugging_face_variables(self):
        default = Path.home() / ".cache" / "huggingface" / "hub"
        names = ("HF_HOME", "HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "XDG_CACHE_HOME")
        for env, expected in (({}, default), ({"HF_HOME": "D:/hf"}, Path("D:/hf/hub")),
                              ({"XDG_CACHE_HOME": "D:/x"}, Path("D:/x/huggingface/hub")),
                              ({"HF_HOME": "D:/hf", "HF_HUB_CACHE": "E:/m"}, Path("E:/m"))):
            with patch.dict(os.environ, env):
                for name in names:
                    if name not in env:
                        os.environ.pop(name, None)
                self.assertEqual(model_cache.hub_dir(), expected)

    def test_model_counts_as_cached_only_when_its_files_are_readable(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("model_cache.hub_dir", return_value=Path(tmp)):
            repo = model_cache.model_dir("tiny")
            snapshot = repo / "snapshots" / "rev"
            snapshot.mkdir(parents=True)
            (repo / "refs").mkdir()
            (repo / "refs" / "main").write_text("rev")
            # Only the folder: a half-finished download
            self.assertFalse(gui.is_model_cached("tiny"))
            for name in model_cache.REQUIRED_FILES:
                (snapshot / name).write_text("x")
            self.assertTrue(gui.is_model_cached("tiny"))
            self.assertFalse(gui.is_model_cached("not-a-model"))

    def test_model_update_command_is_online(self):
        command = gui.build_model_update_command("medium")
        self.assertEqual((command[0], *command[3:5]), (
            str(runtime_env.PYTHON), "medium", "Systran/faster-whisper-medium"))
        with patch.dict(os.environ, {"HF_HUB_OFFLINE": "1"}):
            self.assertNotIn("HF_HUB_OFFLINE", runtime_env.child_env({}))

    def run_model_update_script(self, model, repos, fail=False):
        """Run the model update script with a fake faster_whisper and huggingface_hub."""
        import io
        from contextlib import redirect_stdout

        deleted = []

        def download_model(name):
            if fail:
                raise OSError("network down")
            return f"/cache/{name}"

        def delete_revisions(*hashes):
            plan = SimpleNamespace(expected_freed_size_str="3.1G")
            plan.execute = lambda: deleted.extend(hashes)
            return plan

        info = SimpleNamespace(repos=repos, delete_revisions=delete_revisions)
        modules = {
            "faster_whisper": SimpleNamespace(),
            "faster_whisper.utils": SimpleNamespace(download_model=download_model),
            "huggingface_hub": SimpleNamespace(scan_cache_dir=lambda: info),
        }
        out = io.StringIO()
        with patch.dict(sys.modules, modules), patch.object(
                sys, "argv", ["-c", *gui.build_model_update_command(model)[3:]]), \
                redirect_stdout(out):
            exec(gui.MODEL_UPDATE_SCRIPT, {})
        return deleted, out.getvalue()

    @staticmethod
    def repo(name, *revisions):
        return SimpleNamespace(repo_id=model_cache.repo_id(name), revisions=[
            SimpleNamespace(commit_hash=commit, refs=frozenset(refs)) for commit, refs in revisions
        ])

    def test_model_update_deletes_only_old_revisions_of_that_model(self):
        repos = [
            self.repo("large-v3", ("old1", ()), ("new", ("main",)), ("old2", ())),
            # Other models are left alone, even with old versions
            self.repo("large-v3-turbo", ("turbo-old", ())),
        ]
        deleted, out = self.run_model_update_script("large-v3", repos)
        self.assertEqual(deleted, ["old1", "old2"])
        self.assertIn("freed 3.1G", out)

    def test_turbo_comes_from_its_own_repository(self):
        self.assertEqual(model_cache.model_dir("large-v3-turbo").name,
                         "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo")
        deleted, _ = self.run_model_update_script(
            "large-v3-turbo", [self.repo("large-v3-turbo", ("old", ()), ("new", ("main",)))])
        self.assertEqual(deleted, ["old"])

    def test_model_update_without_old_revisions_deletes_nothing(self):
        deleted, out = self.run_model_update_script(
            "large-v3", [self.repo("large-v3", ("new", ("main",)))])
        self.assertEqual(deleted, [])
        self.assertIn("No old model versions to delete", out)

    def test_failed_model_download_never_deletes_the_old_version(self):
        with self.assertRaises(OSError):
            self.run_model_update_script(
                "large-v3", [self.repo("large-v3", ("old", ()))], fail=True)

    @staticmethod
    def contrast(fg, bg):
        def lum(color):
            r, g, b = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))

            def f(c):
                return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

            return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
        hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    def test_every_theme_keeps_text_readable_on_every_surface(self):
        # fg-muted and fg-subtle were once too grey to read in the dark theme; this fixes a
        # minimum.
        for name, palette in theme.PALETTES.items():
            for fg in ("FG_DEFAULT", "FG_MUTED", "FG_SUBTLE"):
                for bg in ("BG_BASE", "BG_ELEVATED", "BG_OVERLAY", "BG_INSET"):
                    self.assertGreaterEqual(
                        self.contrast(palette[fg], palette[bg]), 4.5, f"{name}: {fg} on {bg}"
                    )
            pairs = (("SUCCESS", "BG_INSET"), ("WARNING", "WARNING_BG"), ("DANGER", "BG_INSET"),
                     ("WARNING", "BG_INSET"))
            for fg, bg in pairs:
                self.assertGreaterEqual(
                    self.contrast(palette[fg], palette[bg]), 4.3, f"{name}: {fg} on {bg}"
                )
            # The primary button (white on blue); the earlier red had only 3.7:1 in the dark theme.
            self.assertGreaterEqual(
                self.contrast(palette["FG_ON_ACCENT"], palette["ACCENT"]), 4.5, name)

    def test_both_palettes_define_the_same_tokens(self):
        self.assertEqual(set(theme.PALETTES["dark"]), set(theme.PALETTES["light"]))

    def test_theme_apply_switches_constants_and_rejects_unknown_names(self):
        try:
            self.assertEqual(theme.apply("light"), "light")
            self.assertEqual(theme.BG_ELEVATED, theme.PALETTES["light"]["BG_ELEVATED"])
            self.assertEqual(theme.apply("nonsense"), "dark")
            self.assertEqual(theme.FG_DEFAULT, theme.PALETTES["dark"]["FG_DEFAULT"])
        finally:
            theme.apply("dark")

    def test_settings_theme_defaults_to_dark_and_survives_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("gui.SETTINGS_FILE", Path(tmp) / "s.json"):
            self.assertEqual(gui.Settings.load().theme, "dark")
            gui.Settings(theme="light").save()
            self.assertEqual(gui.Settings.load().theme, "light")

    def test_pick_installable_skips_releases_needing_a_newer_python(self):
        releases = {
            "2026.10.26": [{"requires_python": ">=3.11", "upload_time": "2026-10-26T00:00:00"}],
            "2026.10.21": [{"requires_python": ">=3.10", "upload_time": "2026-10-21T00:00:00"}],
            "2026.8.19": [{"requires_python": ">=3.9", "upload_time": "2026-08-19T00:00:00"}],
            "2026.9.1": [{"requires_python": ">=3.10", "upload_time": "2026-09-01T00:00:00",
                          "yanked": True}],
            "empty": [],
            # yt-dlp puts a nightly on PyPI every day; pip skips pre-releases, so it must not count
            # as an update.
            "2026.11.4.232659.dev0": [{"requires_python": ">=3.10",
                                       "upload_time": "2026-11-04T23:26:59"}],
            "2026.11.5rc1": [{"requires_python": ">=3.10", "upload_time": "2026-11-05T00:00:00"}],
        }
        self.assertEqual(gui.newest_installable_version(releases, (3, 10)), "2026.10.21")
        self.assertEqual(gui.newest_installable_version(releases, (3, 12)), "2026.10.26")
        self.assertEqual(gui.newest_installable_version(releases, (3, 8)), None)

    def test_ytdlp_status_compares_the_installed_version_with_pypi(self):
        pypi = {"info": {"version": "2026.10.26", "requires_python": ">=3.11"}, "releases": {
            "2026.10.26": [{"requires_python": ">=3.11", "upload_time": "2026-10-26T00:00:00"}],
            "2026.10.21": [{"requires_python": ">=3.10", "upload_time": "2026-10-21T00:00:00"}]}}
        response = Mock()
        response.__enter__ = lambda self_: self_
        response.__exit__ = lambda *a: False
        response.read.return_value = json.dumps(pypi).encode()
        env = gui.EnvStatus(ytdlp="2026.10.21", python="3.10")
        with patch("gui.urllib.request.urlopen", return_value=response):
            status = gui.fetch_ytdlp_status(env)
        self.assertEqual(
            (status.current, status.installable, status.newest, status.python,
             status.newest_requires),
            ("2026.10.21", "2026.10.21", "2026.10.26", "3.10", ">=3.11"),
        )

    def test_already_downloaded_file_reported_by_ytdlp_is_reused(self):
        # The same URL again: the file exists and yt-dlp skips it, which is not a failed download.
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            existing = out_dir / "video.m4a"
            existing.write_bytes(b"x")
            downloader_ = MediaDownloader(config(out_dir))
            listing = Path(downloader_._report_files_args()[-1])
            listing.write_text(f"{existing}\n", encoding="utf-8")

            found = downloader_._find_downloaded_files({existing})

            self.assertEqual(found, [(existing, "video")])
            self.assertFalse(listing.exists())  # the report is deleted once read

    def test_unreported_existing_files_are_still_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            stale, fresh = out_dir / "stale.m4a", out_dir / "fresh.m4a"
            stale.write_bytes(b"x")
            fresh.write_bytes(b"x")
            downloader_ = MediaDownloader(config(out_dir))
            Path(downloader_._report_files_args()[-1]).write_text(f"{fresh}\n", encoding="utf-8")
            self.assertEqual(
                [p for p, _ in downloader_._find_downloaded_files({stale})], [fresh]
            )

    def test_nothing_new_and_nothing_reported_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            stale = out_dir / "stale.m4a"
            stale.write_bytes(b"x")
            downloader_ = MediaDownloader(config(out_dir))
            downloader_._report_files_args()
            with self.assertRaisesRegex(FileNotFoundError, "No newly downloaded file"):
                downloader_._find_downloaded_files({stale})

    def test_reported_paths_ignore_missing_and_non_media_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            note = out_dir / "x.txt"
            note.write_bytes(b"x")
            downloader_ = MediaDownloader(config(out_dir))
            Path(downloader_._report_files_args()[-1]).write_text(
                f"{note}\n{out_dir / 'gone.m4a'}\n", encoding="utf-8"
            )
            with self.assertRaises(FileNotFoundError):
                downloader_._find_downloaded_files(set())

    def test_download_commands_ask_ytdlp_to_report_final_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader_ = MediaDownloader(config(Path(tmp)))
            command = downloader_._build_video_download_command()
            index = command.index("--print-to-file")
            self.assertEqual(command[index + 1], "after_move:filepath")
            downloader_._read_reported_files()

    def test_output_folder_is_separate_from_the_trimmed_file_name(self):
        # --trim-filenames counts the whole -o path; a folder in it would leave only a few
        # characters.
        with tempfile.TemporaryDirectory() as tmp:
            downloader_ = MediaDownloader(config(Path(tmp)))
            with patch.object(downloader_, "_run_playlist_with_retry") as run, \
                    patch.object(downloader_, "_find_downloaded_files"):
                downloader_._download_from_url()
            downloader_._read_reported_files()
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("-P") + 1], tmp)
        self.assertEqual(command[command.index("-o") + 1], ytdlp_common.OUTPUT_TEMPLATE)

    def test_single_video_that_is_live_is_recorded_from_the_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(Path(tmp))
            cfg.url_or_path, cfg.playlist_items = "https://example.test/watch?v=1", ""
            downloader_ = MediaDownloader(cfg)
            with patch("media_downloader.VideoInfoExtractor.get_video_info",
                       return_value={"is_live": True}), \
                    patch.object(downloader_, "_record_live") as record, \
                    patch.object(downloader_, "_find_downloaded_files", return_value=[]), \
                    patch.object(downloader_, "_download_audio") as audio:
                downloader_._download_from_url()
            record.assert_called_once()
            audio.assert_not_called()

    def test_unknown_or_finished_stream_downloads_normally(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(Path(tmp))
            cfg.url_or_path, cfg.playlist_items = "https://example.test/watch?v=1", ""
            downloader_ = MediaDownloader(cfg)
            for info in ({}, {"is_live": False}):
                with patch("media_downloader.VideoInfoExtractor.get_video_info",
                           return_value=info), \
                        patch.object(downloader_, "_record_live") as record, \
                        patch.object(downloader_, "_download_audio") as audio:
                    downloader_._download_from_url()
                record.assert_not_called()
                audio.assert_called_once()

    def test_playlists_skip_live_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            downloader_ = MediaDownloader(config(Path(tmp)))
            with patch("media_downloader.VideoInfoExtractor.get_video_info") as info, \
                    patch.object(downloader_, "_download_audio"):
                downloader_._download_from_url()
            info.assert_not_called()

    def test_transcription_logs_progress_in_five_percent_steps(self):
        segments = (SimpleNamespace(start=i, end=i + 1, text="字")
                    for i in range(100))
        with self.assertLogs("transcribe", "INFO") as logs:
            list(WhisperTranscriber._report_progress(segments, 100, 0, 100))
        steps = [line.rsplit(" ", 1)[1] for line in logs.output if "Transcribed" in line]
        self.assertEqual(steps[:3], ["5%", "10%", "15%"])
        self.assertEqual(steps[-1], "95%")
        self.assertEqual(gui.progress_from_line("Transcribed 45%"), ("transcribe", 45.0))


class RedesignTests(unittest.TestCase):
    def test_compute_type_always_fits_the_device(self):
        for device, default in gui.DEFAULT_COMPUTE.items():
            self.assertIn(default, gui.COMPUTE_CHOICES[device])
        for gpu, before, after in ((False, "float16", "int8"), (False, "int8_float16", "int8"),
                                   (True, "int16", "float16"), (True, "int8", "float16"),
                                   (True, "float32", "float32"), (False, "int16", "int16")):
            chosen = [before]
            app = SimpleNamespace(
                uses_gpu=lambda gpu=gpu: gpu, _refresh_settings_window=lambda: None,
                compute_type_var=SimpleNamespace(get=lambda: chosen[-1], set=chosen.append))
            app.compute_choices = lambda: gui.App.compute_choices(app)
            gui.App._on_device_changed(app)
            self.assertEqual(chosen[-1], after, (gpu, before))

    def test_settings_round_trip_utf8(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch("gui.SETTINGS_FILE", Path(tmp) / "s.json"):
            gui.Settings(language="zh", vocabulary="野比大雄", url_subtitles=True).save()
            loaded = gui.Settings.load()
            self.assertEqual((loaded.language, loaded.vocabulary, loaded.url_subtitles),
                             ("zh", "野比大雄", True))

    def test_unknown_saved_language_means_auto_detect(self):
        self.assertEqual(gui.language_label("ja"), "Japanese")
        self.assertEqual(gui.language_label("xx"), "Auto-detect")

    def test_describe_url_kinds(self):
        self.assertEqual(gui.describe_url("  "), "empty")
        self.assertEqual(gui.describe_url("https://youtu.be/abc"), "video")
        self.assertEqual(gui.describe_url("https://x.test/watch?v=1&list=PL"), "playlist")
        self.assertEqual(gui.describe_url("https://x.test/playlist?list=PL"), "playlist")
        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "a.mp4"
            media.write_bytes(b"x")
            self.assertEqual(gui.describe_url(str(media)), "file")

    def test_start_label_names_what_will_happen(self):
        self.assertEqual(gui.start_button_text(True, True), "Download and create subtitles")
        self.assertEqual(gui.start_button_text(True, False), "Download")
        self.assertEqual(gui.start_button_text(False, True), "Create subtitles")
        self.assertEqual(gui.start_button_text(False, False), "Start")

    def test_progress_from_line_detects_steps(self):
        self.assertEqual(gui.progress_from_line("[download]  45.3% of 1MiB"), ("download", 45.3))
        self.assertEqual(gui.progress_from_line("Transcribing..."), ("transcribe", None))
        self.assertEqual(gui.progress_from_line("any line"), (None, None))

    def test_env_summary_reports_the_first_blocking_problem(self):
        env = gui.EnvStatus
        self.assertEqual(gui.env_summary(None, None)[1], "idle")
        self.assertEqual(gui.env_summary(env(state="missing"), None),
                         ("Not installed yet", "warning"))
        self.assertEqual(gui.env_summary(env(state="broken"), None)[1], "error")
        old = gui.YtdlpStatus(current="1", installable="2", newest="2")
        self.assertEqual(gui.env_summary(env(), old), ("yt-dlp update available", "warning"))
        blocked = gui.YtdlpStatus(current="1", installable="1", newest="2")
        self.assertTrue(blocked.blocked_by_python)
        self.assertEqual(gui.env_summary(env(), blocked),
                         ("Python is too old", "warning"))
        latest = gui.YtdlpStatus(current="2", installable="2", newest="2")
        self.assertEqual(gui.env_summary(env(), latest), ("Ready", "ok"))

    def test_ytdlp_update_pins_the_version_when_known(self):
        self.assertEqual(runtime_env.ytdlp_update_command("2026.12.1")[-1],
                         "yt-dlp[default]==2026.12.1")
        self.assertEqual(runtime_env.ytdlp_update_command()[-1], "yt-dlp[default]")

    def test_quality_presets_map_to_models_and_others_show_as_custom(self):
        self.assertEqual(gui.preset_label("large-v3"), "Most accurate")
        self.assertEqual(gui.preset_label("large-v3-turbo"), "Fast")
        self.assertEqual(gui.preset_label("large-v2"), "Custom (large-v2)")
        self.assertTrue(set(gui.QUALITY_PRESETS.values()) <= set(gui.MODEL_CHOICES))

    def test_step_progress_only_moves_forward(self):
        import tkinter as tk
        import widgets

        theme.apply("dark")
        root = tk.Tk()
        try:
            theme.init(root)
            progress = widgets.StepProgress(root)
            progress.set_steps([("download", "Download"), ("transcribe", "Transcribe")])
            progress.start_step("download")
            progress.start_step("transcribe")
            progress.start_step("download")  # the next playlist item starts downloading
            self.assertEqual(progress.active(), "transcribe")
            progress.finish("error")
            self.assertEqual([step[2] for step in progress.snapshot()["steps"]],
                             ["done", "error"])
        finally:
            root.destroy()


class ErrorHelpTests(unittest.TestCase):
    PREFIX = "2026-12-27 02:15:11,531 - ERROR - "

    def explain(self, *lines):
        return error_help.explain([line for line in lines if error_help.is_relevant(line)])

    def test_real_messages_are_explained(self):
        # Messages from real runs of yt-dlp, ffmpeg and faster-whisper.
        for line, expected in (
            ("ERROR: [youtube] aaaaaaaaaaa: This video is unavailable", "Video not found"),
            ("ERROR: Unsupported URL: https://example.com/", "URL is not supported"),
            ("ERROR: [generic] v: Unable to download webpage: HTTPSConnection(host='x', "
             "port=443): Failed to resolve 'x' ([Errno 11001] getaddrinfo failed)",
             "network problem"),
            ("ERROR: [youtube] yZIXLfi8CZQ: Private video. If the owner of this video has "
             "granted you access, please sign in.", "video is private"),
            ("ERROR: [youtube] PhI1EBqEcmc: This live event will begin in 40 hours.",
             "not started yet (in about 40 h)"),
            ("Error opening input files: Invalid data found when processing input",
             "file is damaged"),
            ("[out#0/wav @ 0000] Output file does not contain any stream", "has no sound"),
            (self.PREFIX + "Processing failed: Cannot find an appropriate cached snapshot "
             "folder for the specified revision", "Download model"),
            ("PermissionError: [WinError 5] 存取被拒。: 'C:\\\\Windows\\\\nope'", "No permission"),
            (self.PREFIX + "Processing failed: CUDA failed with error out of memory",
             "Graphics memory is full"),
            (self.PREFIX + "Processing failed: The translation did not finish; the original "
             "subtitles were kept. The translation model failed to start:", "graphics memory"),
            (self.PREFIX + "The translation did not finish: The subtitle file is not UTF-8; "
             "save it as UTF-8 in Notepad and try again", "is not UTF-8"),
        ):
            self.assertIn(expected, self.explain(line), line)

    def test_unknown_errors_are_left_to_the_log(self):
        self.assertEqual(self.explain("ERROR: something new", self.PREFIX + "Failed: weird"), "")
        self.assertEqual(self.explain(), "")

    def test_titles_and_paths_do_not_trigger_an_explanation(self):
        command = "Command '['ffmpeg', '-i', 'C:\\\\Private video out of memory.mp4']' returned 1"
        self.assertEqual(self.explain(
            "2026-12-27 02:15:11,531 - INFO - Running: yt-dlp out of memory",
            "[download] Destination: C:\\ERROR: Private video.mp4",
            self.PREFIX + "Failed: " + command,
            "Error opening input file C:\\out of memory.mp4."), "")

    def test_expired_login_changes_the_advice(self):
        members = "ERROR: [youtube] x: Join this channel to get access to members-only content"
        warning = "WARNING: [youtube] The provided YouTube account cookies are no longer valid."
        self.assertIn(error_help.LOGIN, self.explain(members))
        self.assertIn(error_help.LOGIN_EXPIRED, self.explain(warning, members))
        self.assertEqual(self.explain(warning), "")

    def test_only_a_missing_or_old_visual_cpp_is_outdated(self):
        for version, expected in ((None, True), ((14, 36), True), ((14, 39), True),
                                  ((14, 40), False), ((14, 44), False), ((15, 0), False)):
            with self.subTest(version=version), patch("vc_runtime.os.name", "nt"), \
                    patch("vc_runtime.installed_version", return_value=version):
                self.assertEqual(vc_runtime.is_outdated(), expected)
        with patch("vc_runtime.installed_version", side_effect=OSError):
            self.assertFalse(vc_runtime.is_outdated())  # a failed check blocks nobody

    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_visual_cpp_version_is_read(self):
        version = vc_runtime.installed_version()
        if version is not None:
            self.assertEqual(version[0], 14)
        with patch("vc_runtime.ctypes.WinDLL", side_effect=OSError):
            self.assertIsNone(vc_runtime.installed_version())

    def test_old_visual_cpp_stops_before_the_download_and_is_explained(self):
        with tempfile.TemporaryDirectory() as tmp:
            pipeline = TranscriptionPipeline(config(Path(tmp)))
            pipeline.downloader = Mock()
            with patch("transcribe.vc_runtime.is_outdated", return_value=True), \
                    self.assertLogs("transcribe", "ERROR") as logs, \
                    self.assertRaises(SystemExit):
                pipeline.run()
            pipeline.downloader.download_media.assert_not_called()
        self.assertEqual(self.explain(self.PREFIX + logs.records[-1].getMessage()),
                         vc_runtime.OUTDATED)
        # What installing prints when there is no Visual C++ at all
        self.assertEqual(self.explain(
            "FileNotFoundError: Could not find module 'E:\\x\\ctranslate2.dll' (or one of its "
            "dependencies). Try using the full path with constructor syntax."),
            vc_runtime.OUTDATED)

    def test_partial_playlist_says_the_rest_is_done(self):
        text = self.explain("ERROR: [youtube] a: Private video.", self.PREFIX
                            + "Failed: Some playlist items failed to download; the finished "
                            "ones were still processed")
        self.assertIn("the others are done", text)
        self.assertIn("video is private", text)


class SplitLongTests(unittest.TestCase):
    @staticmethod
    def segment(words, seconds):
        words = [SimpleNamespace(word=word, start=i * seconds, end=(i + 1) * seconds)
                 for i, word in enumerate(words)]
        return SimpleNamespace(start=0, end=words[-1].end, words=words,
                               text="".join(word.word for word in words))

    def test_long_segment_is_cut_at_punctuation_without_losing_text(self):
        source = self.segment(
            [" We", " study", " bone", " here.", " It", " is", " strong,", " and", " light."], 1.5)
        parts = list(segments.split_long_subtitles([source]))
        self.assertEqual([p.text for p in parts],
                         [" We study bone here.", " It is strong, and light."])
        self.assertEqual((parts[0].start, parts[-1].end), (0, 13.5))

    def test_japanese_is_cut_at_the_space_between_phrases(self):
        source = self.segment(["かわ", "いい", "です", " あり", "がと", "う"], 2)
        self.assertEqual([p.text for p in segments.split_long_subtitles([source])],
                         ["かわいいです", " ありがとう"])

    def test_short_or_wordless_segments_are_unchanged(self):
        short = self.segment([" a", " b"], 1)
        no_words = SimpleNamespace(start=0, end=20, text="x", words=None)
        self.assertEqual(list(segments.split_long_subtitles([short, no_words])), [short, no_words])

    def test_every_part_is_short_enough_without_punctuation(self):
        parts = list(segments.split_long_subtitles([self.segment([" word"] * 60, 0.5)]))
        self.assertTrue(all(p.end - p.start <= segments.MAX_SECONDS for p in parts))
        self.assertEqual("".join(p.text for p in parts), " word" * 60)


class HallucinationTests(unittest.TestCase):
    def test_only_whole_known_phrases_are_suspicious(self):
        for text in ("ご視聴ありがとうございました。", " Thank you for watching!", "謝謝 觀看", "You",
                     "由 Amara.org 社群提供的字幕", "作詞・作曲・編曲 初音ミク",
                     "字幕提供者 野比大雄", "繁體中文輸出字幕，保留原句語。"):
            self.assertTrue(hallucination.looks_like_hallucination(text), text)
        for text in ("ありがとうございます", "Thank you for watching my dog.", "謝謝你來看我", "",
                     "今日はご視聴ありがとうございました、また明日", "作詞は難しい"):
            self.assertFalse(hallucination.looks_like_hallucination(text), text)

    def test_phrases_are_written_in_the_compared_form(self):
        for phrase in hallucination.PHRASES:
            self.assertEqual(phrase, hallucination._normalize(phrase))

    def test_phrase_is_removed_only_without_a_voice(self):
        segments = [SimpleNamespace(start=i, end=i + 1, text=text) for i, text in enumerate(
            ["こんにちは", "Thank you.", "Thank you.", "Thank you."])]
        with patch("hallucination.voice_seconds",
                   side_effect=[0.13, 1.18, OSError("讀不到")]) as voice, \
                self.assertLogs("hallucination", "INFO") as logs:
            kept = list(hallucination.remove(segments, Path("a.wav")))
        self.assertEqual([segment.start for segment in kept], [0, 2, 3])
        self.assertEqual(voice.call_count, 3)  # ordinary sentences are not checked
        self.assertIn("Thank you.", logs.output[0])


class LanguageTests(unittest.TestCase):
    PLACEHOLDER = re.compile(r"\{\w+[^}]*\}|%s")

    def setUp(self):
        self.addCleanup(i18n.use, "en")

    def test_every_text_in_the_program_has_a_chinese_version(self):
        constants = [
            *gui.LANGUAGE_MAP, *gui.QUALITY_PRESETS, *gui.COOKIE_LABELS.values(),
            *gui.DEVICE_LABELS.values(), *gui.TRANSLATE_LABELS.values(),
            *gui.TRANSLATOR_LABELS.values(), *gui.DONE_TEXT.values(), *dict(gui.SOURCES).values(),
            *dict(gui.SOURCE_FILETYPES),
            *dict(settings_window.TABS).values(), *(text for text, _ in gui._STEP_MESSAGES),
            *dict(error_help.YTDLP_RULES + error_help.GENERAL_RULES).values(),
            *error_help._UNITS.values(), error_help.LOGIN, error_help.LOGIN_EXPIRED,
            error_help.UPDATE, widgets.LogPane.EMPTY_TEXT, live_merge._SUFFIX,
        ]
        used = {text for text in constants if text != "CPU"}
        for path in Path(gui.__file__).parent.glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                        and node.func.id == "tr" and isinstance(node.args[0], ast.Constant)):
                    used.add(node.args[0].value)
        self.assertGreater(len(used), 300)
        self.assertEqual(used - set(locale_zh.TEXTS), set())
        self.assertEqual(set(locale_zh.TEXTS) - used, set())  # no longer used

    def test_placeholders_match(self):
        for english, chinese in locale_zh.TEXTS.items():
            with self.subTest(english):
                self.assertEqual(sorted(self.PLACEHOLDER.findall(chinese)),
                                 sorted(self.PLACEHOLDER.findall(english)))

    def test_language_follows_the_system_unless_chosen(self):
        for system, choice, expected in (("en", "auto", "en"), ("zh", "auto", "zh"),
                                         ("zh", "en", "en"), ("en", "zh", "zh")):
            with patch("i18n.system_language", return_value=system):
                i18n.use(choice)
                self.assertEqual(i18n.language, expected)
                self.assertEqual(runtime_env.child_env()["UI_LANGUAGE"], expected)

    def test_progress_is_recognised_in_both_languages(self):
        for language in ("zh", "en"):
            i18n.use(language)
            for message, expected in (
                (i18n.tr("Transcribed {percent}%", percent=45), ("transcribe", 45.0)),
                (i18n.tr("Translated {percent}%", percent=5), ("translate", 5.0)),
                (i18n.tr("Downloading the {label}: {percent}% of "
                         "{total:.1f} GB", total=5.02, percent=10,
                         label=i18n.tr("Translation model")), ("translate", 10.0)),
                (i18n.tr("Translating the subtitles..."), ("translate", None)),
            ):
                for current in ("zh", "en"):  # the user may switch while a job runs
                    i18n.use(current)
                    self.assertEqual(gui.progress_from_line(message), expected, message)
                i18n.use(language)
            for text in ("Audio conversion finished: {output_path}",
                         "Finished saving the SRT subtitles: {output_path}"):
                self.assertEqual(gui.parse_log_line(i18n.tr(text, output_path="a"))[2], "ok")
            self.assertEqual(gui.parse_log_line(i18n.tr("Error: {error}", error="x"))[2], "error")

    def test_failures_are_explained_in_english(self):
        i18n.use("en")
        prefix = "2026-12-27 10:00:00,1 - ERROR - "

        def explain(*lines):
            return error_help.explain([line for line in lines if error_help.is_relevant(line)])

        failed = prefix + i18n.tr("Failed: {error}", error=i18n.tr("The video download failed"))
        self.assertIn("members only. Choose a cookie source", explain(
            "ERROR: [youtube] x: Join this channel to get access", failed))
        self.assertIn("(in about 3 h)", explain(
            "ERROR: [youtube] x: This live event will begin in 3 hours.", failed))
        reason = i18n.tr("The translation model failed to start:")
        reason = i18n.tr("The translation did not finish; the original subtitles "
                         "were kept. {error}", error=reason)
        self.assertIn("graphics memory is full", explain(
            prefix + i18n.tr("Processing failed: {error}", error=reason)))
        self.assertEqual(explain(prefix + i18n.tr(
            "The translation did not finish: {error}", error=i18n.tr(
                "This file has no subtitles"))), "This file has no subtitles")
        partial = i18n.tr("Some playlist items failed to download; the finished ones were still "
                          "processed")
        self.assertIn("the others are done", explain(
            "ERROR: [youtube] x: Private video",
            prefix + i18n.tr("Failed: {error}", error=partial)))
        interrupted = i18n.tr("The {label} download was interrupted; trying again continues from "
                              "there", label="translation model")
        self.assertIn("network problem", explain(
            i18n.tr("Error: Download failed: {error}", error=interrupted)))
        self.assertEqual(explain(i18n.tr("Error: Installation failed: {error}", error="x")),
                         "Installation failed: x")
        self.assertEqual(explain(prefix + "Failed: something unknown"), "")

    def test_failures_are_explained_in_chinese(self):
        i18n.use("zh")
        prefix = "2026-12-27 10:00:00,1 - ERROR - "
        for lines, expected in (
            ([prefix + "失敗: 影片下載失敗"], ""),
            (["ERROR: [youtube] x: Private video", prefix + "失敗: 影片下載失敗"], "這是私人影片"),
            ([prefix + "處理失敗: 翻譯沒有完成，原文字幕已保留。翻譯模型啟動失敗："], "翻譯模型無法啟動"),
            ([prefix + "翻譯沒有完成: 這個檔案裡沒有字幕"], "這個檔案裡沒有字幕"),
            (["錯誤: 安裝失敗：x"], "安裝失敗：x"),
            (["錯誤: 下載失敗：翻譯模型下載中斷，再試一次會從斷掉的地方繼續"], "網路連線有問題"),
            ([prefix + "失敗: weird"], ""),
        ):
            self.assertTrue(all(map(error_help.is_relevant, lines)))
            text = error_help.explain(lines)
            self.assertTrue(text.startswith(expected) if expected else not text, (lines, text))

    def test_texts_on_screen_change_language(self):
        i18n.use("en")
        self.assertEqual(i18n.retranslate("已執行 01:05"), "Elapsed 01:05")
        self.assertEqual(i18n.retranslate("a.mp4"), "a.mp4")
        i18n.use("zh")
        self.assertEqual(i18n.retranslate("Transcribe"), "轉錄")
        self.assertEqual(i18n.retranslate("Downloading model tiny…"), "正在下載模型 tiny…")


class TranslateTests(unittest.TestCase):
    SRT = ("1\n00:00:00,000 --> 00:00:01,000\n野比のび太の\n\n"
           "2\n00:00:01,000 --> 00:00:02,000\n\n\n"
           "3\n00:00:02,000 --> 00:00:03,000\n100\n\n")

    def test_srt_round_trip_keeps_timing_and_falls_back_to_the_source(self):
        cues = translate.parse_srt(self.SRT)
        self.assertEqual([c.text for c in cues], ["野比のび太の", "", "100"])
        both = translate.render_srt(cues, ["野比大雄的", None, None], bilingual=True)
        self.assertIn("1\n00:00:00,000 --> 00:00:01,000\n野比のび太の\n野比大雄的\n", both)
        chinese = translate.render_srt(cues, ["野比大雄的", None, None], bilingual=False)
        self.assertNotIn("野比のび太", chinese)
        self.assertTrue(chinese.endswith("3\n00:00:02,000 --> 00:00:03,000\n100\n"))
        self.assertEqual([c.timing for c in translate.parse_srt(chinese)],
                         [c.timing for c in cues])

    @staticmethod
    def cues(*texts, gap=0.0, length=3.0):
        def stamp(seconds):
            return f"00:00:{int(seconds):02d},{int(seconds % 1 * 1000):03d}"
        return [translate.Subtitle(f"{stamp(i * (length + gap))} --> "
                                   f"{stamp(i * (length + gap) + length)}", text)
                for i, text in enumerate(texts)]

    def test_sentences_are_grouped_only_when_their_ends_are_visible(self):
        def sizes(cues, language="en"):
            return [len(group) for group in translate.group_sentences(cues, language)]

        cues = self.cues("I study how", "children grow.", "Really?", "Yes and", "no.")
        self.assertEqual(sizes(cues), [2, 1, 2])
        self.assertEqual(sizes(cues, None), [2, 1, 2])
        self.assertEqual(sizes(cues, "ja"), [1] * 5)
        # Almost no punctuation
        self.assertEqual(sizes(self.cues("a", "b", "c", "d", "e.")), [1] * 5)
        self.assertEqual(sizes(self.cues("a", "b.", gap=2)), [1, 1])  # a long pause
        self.assertEqual(sizes(self.cues(*"abcdefg", "h.", "i.", "j.")), [6, 2, 1, 1])

    def test_sentence_is_split_back_at_punctuation_or_merged(self):
        cues = self.cues("We bring together", "techniques from physics", "to build models.")
        blocks = translate.split_translation(cues, "我們結合各領域，運用物理學的技術，來建立模型。")
        self.assertEqual([text for _, text in blocks],
                         ["我們結合各領域，", "運用物理學的技術，", "來建立模型。"])
        self.assertEqual([cue for cue, _ in blocks], cues)
        merged = translate.split_translation(cues[:2], "沒有標點的一句話")
        self.assertEqual(merged, [(translate.Subtitle("00:00:00,000 --> 00:00:06,000",
                                                      "We bring together techniques from physics"),
                                   "沒有標點的一句話")])

    def test_split_never_loses_text_or_time(self):
        cues = self.cues("one two", "three", "four five six", "seven", "eight.", length=7)
        for text in ("甲。", "甲，乙，丙，丁，戊，己。", "很長很長很長很長很長很長，短。",
                     "他說：「好。」然後走了，沒有回頭。"):
            blocks = translate.split_translation(cues, text)
            self.assertEqual("".join(part for _, part in blocks), text)
            self.assertTrue(all(part for _, part in blocks))
            self.assertEqual(" ".join(cue.text for cue, _ in blocks),
                             " ".join(cue.text for cue in cues))
            self.assertEqual(blocks[0][0].timing[:12], cues[0].timing[:12])
            self.assertEqual(blocks[-1][0].timing[-12:], cues[-1].timing[-12:])

    def test_untranslated_sentence_keeps_its_original_cues(self):
        cues = self.cues("a", "b.")
        self.assertEqual(translate.place_translations([cues], [None]), (cues, [None, None]))

    def test_title_drops_date_id_and_quality(self):
        for name in ("2023-05-24 [abc-_Defg12] 標題【切り抜き】.srt",
                     "2023-05-24 [abc-_Defg12] [1080p] 標題【切り抜き】.srt"):
            self.assertEqual(translate.title_of(Path(name)), "標題【切り抜き】")
        self.assertEqual(translate.title_of(Path("會議 錄音.srt")), "會議 錄音")

    def test_each_line_gets_context_history_and_only_its_own_terms(self):
        cues = [translate.Subtitle("t", text) for text in ("野比のび太", "はい", "壊れ")]
        calls = []

        def answer(text, options, history):
            calls.append((text, options, list(history)))
            return "" if text == "壊れ" else f"<{text}>"

        job = translate.Job(Path("a.srt"), "ja", "標題")
        with self.assertLogs("translate", "WARNING"):
            result = translate.translate_subtitles(
                SimpleNamespace(translate=answer), cues, job, {"野比のび太": "野比大雄", "x": "y"})
        self.assertEqual(result, ["<野比のび太>", "<はい>", None])
        self.assertEqual(calls[0][1]["glossary"], [{"source": "野比のび太", "target": "野比大雄"}])
        self.assertEqual(calls[0][1]["source_lang"], "ja")
        self.assertIn("はい 壊れ", calls[0][1]["context"])
        self.assertNotIn("glossary", calls[1][1])
        self.assertEqual(calls[1][2], [("野比のび太", "<野比のび太>")])
        # The second try has no history
        self.assertEqual([len(call[2]) for call in calls[2:]], [2, 0])

    def test_files_are_written_next_to_the_source_and_chinese_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            names = {"ja": Path(tmp) / "a.srt", "zh": Path(tmp) / "b.srt"}
            for path in names.values():
                path.write_text(self.SRT, encoding="utf-8")
            jobs = [translate.Job(path, lang, "t") for lang, path in names.items()]
            server = Mock()
            server.__enter__ = lambda _: SimpleNamespace(translate=lambda *a: "譯")
            server.__exit__ = lambda *a: None
            with patch("translate.LlamaServer", return_value=server), \
                    patch("translate.translator_files.download_missing"), \
                    self.assertLogs("translate", "INFO") as logs:
                translate.translate_files(jobs, "bilingual", {}, True)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()),
                             ["a.bilingual.srt", "a.srt", "b.srt"])
            self.assertEqual(names["ja"].read_text(encoding="utf-8"), self.SRT)
        self.assertTrue(any("Translated" in line for line in logs.output))

    def test_pipeline_translates_after_releasing_whisper_and_keeps_srt_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = config(Path(tmp))
            cfg.translate = "zh-hant"
            pipeline = TranscriptionPipeline(cfg)
            media = Path(tmp) / "a.m4a"
            media.touch()
            pipeline.downloader = Mock(download_incomplete=False)
            pipeline.downloader.download_media.return_value = [(media, "a")]
            pipeline.transcriber = Mock()
            pipeline.transcriber.model = object()

            def fake_transcribe(_, srt):
                srt.write_text(self.SRT, encoding="utf-8")
                return "ja"

            pipeline.transcriber.transcribe.side_effect = fake_transcribe
            with patch("transcribe.vc_runtime.is_outdated", return_value=False), \
                    patch("transcribe.AudioProcessor.convert_to_wav"), \
                    patch("transcribe.translate.translate_files",
                          side_effect=RuntimeError("壞了")) as run, \
                    self.assertLogs("transcribe", "ERROR") as logs, \
                    self.assertRaises(SystemExit):
                pipeline.run()
            pipeline.transcriber.release.assert_called_once()
            self.assertEqual(run.call_args.args[0][0].language, "ja")
            self.assertIn("original subtitles were kept", logs.output[0])
            self.assertTrue((Path(tmp) / "a.srt").exists())

    def test_gui_passes_mode_and_only_terms_with_a_translation(self):
        app = self.app(translate="bilingual", vocabulary="野比のび太=野比大雄、ぬい")
        _, env = gui.App._build_command(app, "https://x.test/v", "D:/o")
        self.assertEqual(env["TRANSLATE"], "bilingual")
        self.assertEqual(json.loads(env["TRANSLATE_GLOSSARY"]), {"野比のび太": "野比大雄"})
        self.assertEqual(env["HOTWORDS"], "野比のび太 ぬい")
        for app in (self.app(), self.app(transcribe=False, translate="zh-hant")):
            self.assertNotIn("TRANSLATE", gui.App._build_command(
                app, "https://x.test/v", "D:/o")[1])

    @staticmethod
    def app(**values):
        return CoreTests.fake_app(**values)

    def test_gui_translates_an_existing_srt_without_transcribing(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt = Path(tmp) / "a.SRT"
            srt.write_text(self.SRT, encoding="utf-8")
            app = self.app(translate="bilingual", vocabulary="野比のび太=野比大雄", gpu=True,
                           translator="plamo-2b")
            command, env = gui.App._build_command(app, str(srt), "D:/o")
        self.assertEqual([Path(command[1]).name, command[2]], ["translate.py", str(srt.resolve())])
        self.assertEqual(env, {"OUT_DIR": "D:/o", "DEVICE": "cuda", "TRANSLATE": "bilingual",
                               "TRANSLATE_MODEL": "plamo-2b",
                               "TRANSLATE_GLOSSARY": '{"野比のび太": "野比大雄"}'})

    def test_english_translation(self):
        cues = [translate.Subtitle("00:00:00,000 --> 00:00:02,000", "Hoy vamos a hablar de esto,"),
                translate.Subtitle("00:00:02,000 --> 00:00:04,000", "porque afecta a todos.")]
        blocks = translate.split_translation(
            cues, "Today we will talk about this 3.5 topic, because it affects us.", "en")
        self.assertEqual([text for _, text in blocks],
                         ["Today we will talk about this 3.5 topic,", "because it affects us."])
        options = translate._prompt_options(cues, 0, translate.Job(Path("a"), "es", "T"), {}, "en")
        self.assertEqual((options["target_lang"], options["context"]),
                         ("en", "Video title: T\nNext lines: porque afecta a todos."))
        self.assertIn("into natural spoken English", translate.gemma_system(options))

    def test_translation_is_skipped_only_for_the_target_language(self):
        for language, mode, same in (
                ("zh", "bilingual", True), ("en", "en", True), ("en", "bilingual-en", True),
                ("zh", "en", False), ("en", "zh-hant", False), (None, "en", False)):
            self.assertEqual(translate.is_in_target(language, mode), same, (language, mode))
        for name, mode, refused in (
                ("a.en.srt", "zh-hant", False), ("a.en.srt", "en", True),
                ("a.bilingual-en.srt", "zh-hant", True), ("a.zh-hant.srt", "en", True),
                ("a.srt", "en", False)):
            self.assertEqual(translate.is_translated(Path(name), mode), refused, (name, mode))

    def test_existing_srt_is_translated_into_the_output_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            srt, out = Path(tmp) / "a.srt", Path(tmp) / "out"
            srt.write_text(self.SRT, encoding="utf-8-sig")
            settings = {"TRANSLATE": "bilingual", "OUT_DIR": str(out), "DEVICE": "cpu",
                        "TRANSLATE_MODEL": "gemma-12b",
                        "TRANSLATE_GLOSSARY": '{"野比のび太": "野比大雄"}'}
            with patch.dict(os.environ, settings), \
                    patch("translate.translate_files") as run:
                translate.translate_existing(srt)
                self.assertEqual(run.call_args.args, (
                    [translate.Job(srt, "ja", "a", out)], "bilingual", {"野比のび太": "野比大雄"}, False,
                    "gemma-12b"))
                for name, content in (("a.zh-hant.srt", self.SRT), ("b.srt", "沒有時間軸")):
                    path = Path(tmp) / name
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        translate.translate_existing(path)
            self.assertEqual(run.call_count, 1)

    def test_srt_encodings_and_language_guess(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "a.srt"
            for encoding in ("utf-8", "utf-8-sig", "utf-16"):
                path.write_text(self.SRT, encoding=encoding)
                self.assertEqual(len(translate.parse_srt(translate.read_srt(path))), 3)
            path.write_bytes("字幕".encode("cp950"))
            with self.assertRaisesRegex(ValueError, "UTF-8"):
                translate.read_srt(path)
        for text, language in (("野比のび太の", "ja"), ("안녕", "ko"), ("hello", None)):
            self.assertEqual(translate.guess_language([translate.Subtitle("t", text)]), language)

    def test_translation_progress_lines(self):
        self.assertEqual(gui.progress_from_line("Translating the "
                                                "subtitles..."), ("translate", None))
        self.assertEqual(gui.progress_from_line("Translated 45%"), ("translate", 45.0))
        self.assertEqual(gui.progress_from_line("Downloading the translation model: 5% of 5.3 GB"),
                         ("translate", 5.0))

    def test_missing_translator_parts_are_named_with_their_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            server = Path(tmp) / "s.exe"
            app, other = self.app(), self.app(translator="gemma-12b")
            with patch.object(translator_files, "SERVER", server), \
                    patch("model_cache.hub_dir", return_value=Path(tmp)):
                texts = [gui.App.translator_status(app)[0]]
                path = translator_files.MODELS["plamo-8b"].path
                path.parent.mkdir(parents=True)
                path.touch()
                texts.append(gui.App.translator_status(app)[0])
                server.touch()
                texts.append(gui.App.translator_status(app)[0])
                texts.append(gui.App.translator_status(other)[0])
        self.assertEqual(texts, ["Not downloaded (about 6.1 GB)",
                                 "Translation tool missing (about 0.8 GB)", "Downloaded",
                                 "Not downloaded (about 7.1 GB)"])

    def test_translation_model_is_stored_like_hugging_face_does(self):
        model = translator_files.MODELS["plamo-8b"]
        with tempfile.TemporaryDirectory() as tmp, \
                patch("model_cache.hub_dir", return_value=Path(tmp)), \
                patch.object(translator_files, "SERVER", Path(__file__)), \
                patch("translator_files.download_file") as download:
            repo = Path(tmp) / "models--pfnet--plamo-3-translate-8b-GGUF"
            ref = repo / "refs" / "main"
            translator_files.download_missing("plamo-8b", print_nothing)
            self.assertEqual(download.call_args.args[1],
                             repo / "snapshots" / model.revision / model.filename)
            self.assertEqual(ref.read_text(encoding="utf-8"), model.revision)
            ref.write_text("newer", encoding="utf-8")
            translator_files.download_missing("plamo-8b", print_nothing)
            self.assertEqual(ref.read_text(encoding="utf-8"), "newer")

    def test_every_translation_model_can_be_chosen(self):
        self.assertEqual(set(gui.TRANSLATOR_LABELS), set(translator_files.MODELS))
        self.assertEqual(gui.Settings().translate_model, "plamo-8b")
        for value, expected in (("", "plamo-8b"), ("gemma-12b", "gemma-12b")):
            with patch.dict(os.environ, {"TRANSLATE_MODEL": value}):
                self.assertEqual(translator_files.model_from_env(), expected)
        with patch.dict(os.environ, {"TRANSLATE_MODEL": "x"}), self.assertRaises(ValueError):
            translator_files.model_from_env()

    def test_each_model_family_gets_its_own_request_format(self):
        options = {"target_lang": "zh-hant", "context": "影片標題：T",
                   "glossary": [{"source": "野比のび太", "target": "野比大雄"}]}
        for model in translator_files.MODELS:
            server = translate.LlamaServer(True, model)
            with patch.object(server, "_request", return_value={"choices": [
                    {"finish_reason": "stop", "message": {"content": "譯"}}]}) as request:
                self.assertEqual(server.translate("原", options, [("a", "b")]), "譯")
            body = request.call_args.args[1]
            roles = [message["role"] for message in body["messages"]]
            if model.startswith("gemma"):
                self.assertEqual(roles, ["system", "user", "assistant", "user"])
                self.assertIn("影片標題：T\n譯名：野比のび太=野比大雄", body["messages"][0]["content"])
                self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
            else:
                self.assertEqual(roles, ["user", "assistant", "user"])
                self.assertEqual(body["chat_template_kwargs"], options)

    def test_translator_download_failure_is_reported(self):
        with patch("translator_files.download_missing", side_effect=OSError("斷線")), \
                patch("builtins.print") as output:
            with patch.object(sys, "argv", ["translator_files.py"]):
                self.assertEqual(translator_files.main(), 1)
        self.assertIn("斷線", output.call_args.args[0])

    def test_download_resumes_and_rejects_wrong_content(self):
        import hashlib
        data = b"0123456789"
        good = hashlib.sha256(data).hexdigest()

        def response(body, status):
            r = Mock(status=status, headers={"Content-Length": str(len(body))})
            r.read.side_effect = [body, b""]
            r.__enter__ = lambda s: s
            r.__exit__ = lambda *a: None
            return r

        with tempfile.TemporaryDirectory() as tmp:
            target, part = Path(tmp) / "m", Path(tmp) / "m.part"
            for status, body in ((206, data[4:]), (200, data)):
                part.write_bytes(data[:4])
                with patch("translator_files.urllib.request.urlopen",
                           return_value=response(body, status)) as urlopen:
                    translator_files.download_file(
                        "https://x.test/m", target, good, "Model", print_nothing)
                self.assertEqual(urlopen.call_args.args[0].get_header("Range"), "bytes=4-")
                self.assertEqual(target.read_bytes(), data)
                target.unlink()
            with patch("translator_files.urllib.request.urlopen",
                       return_value=response(b"bad", 200)):
                with self.assertRaisesRegex(RuntimeError, "wrong checksum"):
                    translator_files.download_file(
                        "https://x.test/m", target, good, "Model", print_nothing)
            self.assertEqual(list(Path(tmp).iterdir()), [])


def print_nothing(_):
    pass


class RuntimeTests(unittest.TestCase):
    def test_unsupported_python_is_refused_before_anything_is_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            venv = Path(tmp) / "venv"
            ready = venv / "install-complete"
            venv.mkdir()
            ready.write_text("ok")
            with patch.multiple(runtime_env, RUNTIME_DIR=Path(tmp), VENV_DIR=venv,
                                READY_FILE=ready), patch("runtime_env.subprocess.run") as run:
                for version in ((3, 10, 9), (3, 15, 0)):
                    with self.subTest(version=version), \
                            patch("runtime_env.sys.version_info", version), \
                            self.assertRaisesRegex(RuntimeError, r"Install Python 3\.14"):
                        runtime_env.install(clean=True)
            self.assertTrue(ready.exists())
            run.assert_not_called()

    def test_the_supported_python_versions_are_the_same_everywhere(self):
        low, limit = runtime_env.MIN_PYTHON, runtime_env.PYTHON_LIMIT
        newest = f"3.{limit[1] - 1}"
        project = Path(runtime_env.__file__).parent
        batch = (project / "start_gui.bat").read_text(encoding="utf-8")
        self.assertEqual(batch.count(f"not {low} <= sys.version_info < {limit}"), 2)
        for name, text in (("start_gui.bat", f"3.{low[1]} to {newest}"),
                           ("README.md", f"3.{low[1]} to {newest}"),
                           ("README.zh-TW.md", f"3.{low[1]} 到 {newest}")):
            self.assertIn(text, (project / name).read_text(encoding="utf-8"), name)

    def test_environment_is_missing_until_the_install_finished(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = [root / "python.exe", root / "ready", root / "ffmpeg.exe",
                     root / "ffprobe.exe"]
            with patch.multiple(runtime_env, PYTHON=files[0], READY_FILE=files[1], BIN_DIR=root):
                for file in files:
                    self.assertFalse(runtime_env.is_installed())
                    self.assertEqual(gui.check_environment().state, "missing")
                    file.touch()
                self.assertTrue(runtime_env.is_installed())

    def test_environment_that_cannot_run_is_reported_as_broken(self):
        good = SimpleNamespace(returncode=0, stdout="2026.12.12 3.13 1.2.1\n")
        bad = SimpleNamespace(returncode=1, stdout="")
        with patch("gui.runtime_env.is_installed", return_value=True):
            with patch("gui.subprocess.run", return_value=good):
                env = gui.check_environment()
            self.assertEqual((env.state, env.ytdlp, env.python), ("ok", "2026.12.12", "3.13"))
            with patch("gui.subprocess.run", return_value=bad):
                self.assertEqual(gui.check_environment().state, "broken")
            with patch("gui.subprocess.run", side_effect=OSError):
                self.assertEqual(gui.check_environment().state, "broken")

    def test_child_env_drops_same_named_system_variables(self):
        system = {"LANGUAGE": "en_US", "MODEL_NAME": "x", "PYTHONPATH": "x", "KEEP_ME": "1"}
        with patch.dict(os.environ, system):
            env = runtime_env.child_env({"BEAM_SIZE": 5})
        self.assertFalse({"LANGUAGE", "MODEL_NAME", "PYTHONPATH"} & set(env))
        self.assertEqual((env["KEEP_ME"], env["BEAM_SIZE"], env["PYTHONUTF8"]), ("1", "5", "1"))
        self.assertTrue(env["PATH"].startswith(str(runtime_env.SCRIPTS_DIR)))

    def test_every_setting_the_scripts_read_is_isolated_from_the_system(self):
        import re
        names = set()
        for script in ("transcribe.py", "downloader.py", "media_downloader.py"):
            text = (gui.PROJECT_DIR / script).read_text(encoding="utf-8")
            names |= set(re.findall(r'(?:getenv|env_bool)\(\s*"([A-Z_]+)"', text))
        self.assertGreater(len(names), 10)
        self.assertEqual(names - set(runtime_env.CONFIG_NAMES), set())

    def test_checksum_must_be_listed_for_the_downloaded_file(self):
        sums = "AAA *other.zip\nBBB  wanted.zip\n"
        self.assertEqual(runtime_env._expected_sha256(sums, "wanted.zip"), "bbb")
        with self.assertRaises(RuntimeError):
            runtime_env._expected_sha256(sums, "missing.zip")

    def test_corrupt_ffmpeg_download_is_rejected(self):
        response = Mock()
        response.__enter__ = lambda self_: self_
        response.__exit__ = lambda *a: False
        response.read.return_value = f"{'0' * 64} *{runtime_env.FFMPEG_ZIP}".encode()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.multiple(runtime_env, RUNTIME_DIR=Path(tmp), BIN_DIR=Path(tmp) / "bin"), \
                patch("runtime_env._download", return_value="1" * 64), \
                patch("runtime_env.urllib.request.urlopen", return_value=response), \
                patch("builtins.print"):
            with self.assertRaisesRegex(RuntimeError, "wrong checksum"):
                runtime_env.install_ffmpeg()
            self.assertEqual(list((Path(tmp) / "bin").iterdir()), [])

    def test_job_cancelled_before_it_starts_never_runs(self):
        results = []
        worker = gui.DownloadWorker(["a"], {}, lambda _: None, results.append)
        worker.kill()
        with patch("gui.subprocess.Popen") as popen:
            worker.run()
        popen.assert_not_called()
        self.assertEqual(results, [False])

    @unittest.skipUnless(os.name == "nt", "CREATE_NO_WINDOW only exists on Windows")
    def test_background_commands_never_open_a_console_window(self):
        # Without this flag every command flashes a CMD window when started with pythonw.
        ok = SimpleNamespace(returncode=0, stdout="", stderr="")
        proc = Mock(stdout=iter([]), _handle=0)
        with patch("gui.subprocess.run", return_value=ok) as run, \
                patch("gui.subprocess.Popen", return_value=proc) as popen, \
                patch("gui.runtime_env.is_installed", return_value=True):
            gui.check_environment()
            worker = gui.DownloadWorker(["python"], {}, lambda _: None, lambda _: None)
            worker.run()
        calls = run.call_args_list + popen.call_args_list
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertEqual(call.kwargs.get("creationflags"),
                             subprocess.CREATE_NO_WINDOW, call.args)


class YtdlpCommonTests(unittest.TestCase):
    def test_env_bool_only_accepts_true_case_insensitively(self):
        for value, expected in (("true", True), ("TRUE", True), ("false", False),
                                ("yes", False), ("", False)):
            with patch.dict(os.environ, {"X_FLAG": value}):
                self.assertIs(ytdlp_common.env_bool("X_FLAG", not expected), expected, value)

    def test_env_bool_falls_back_to_default_when_unset(self):
        with patch.dict(os.environ, clear=False):
            os.environ.pop("X_FLAG", None)
            self.assertTrue(ytdlp_common.env_bool("X_FLAG", True))
            self.assertFalse(ytdlp_common.env_bool("X_FLAG", False))

    def test_cookies_args_prefers_browser_then_existing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "c.txt"
            file.write_text("x")
            self.assertEqual(ytdlp_common.cookies_args("firefox:/p", str(file)),
                             ["--cookies-from-browser", "firefox:/p"])
            self.assertEqual(ytdlp_common.cookies_args("", str(file)), ["--cookies", str(file)])
            self.assertEqual(ytdlp_common.cookies_args("", str(file) + ".missing"), [])
            self.assertEqual(ytdlp_common.cookies_args("", ""), [])

    def test_both_entrypoints_use_the_same_flags_and_output_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            command = MediaDownloader(config(Path(tmp)))._build_video_download_command()
            for flag in ytdlp_common.COMMON_FLAGS:
                self.assertIn(flag, command)
        self.assertTrue(ytdlp_common.OUTPUT_TEMPLATE.endswith(".%(ext)s"))


if __name__ == "__main__":
    unittest.main()
