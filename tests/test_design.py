"""Behavioral checks for the OpenCode design port and real downloader integration."""
import json
import os
import tempfile
import threading
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from rich.console import Console
from textual.widgets import Input, OptionList, DataTable
from mediadhob.arabic import display_text, has_arabic, normalize_search
from mediadhob.design import colors, wordmark
from mediadhob.i18n import t
from mediadhob.engine import MediaDownloader, UIHelper
from mediadhob.preview import format_duration
from mediadhob.youtube import youtube_ydl_opts
from mediadhob.tui import MediadhobApp, platform_for, progress_bar
from mediadhob.ui import ChoiceModal, FormatModal, SaveDirModal, SessionIdModal, Toast, match_score

PREVIEW = {
    "title": "Sample preview",
    "uploader": "Example channel",
    "duration": 62,
    "duration_label": "1:02",
    "platform": "youtube",
    "id": "sample",
    "webpage_url": "https://youtu.be/test",
}


async def wait_for_format(pilot, app):
    for _ in range(80):
        if isinstance(app.screen, FormatModal):
            return
        await pilot.pause(0.02)
    raise AssertionError("format dialog did not open")


class DesignTokensTests(unittest.TestCase):
    def test_original_semantic_colors(self):
        self.assertEqual(colors("dark")["focus"], "#fab283")
        self.assertEqual(colors("dark")["bg"], "#0a0a0a")
        self.assertEqual(colors("dark")["prompt"], "#1e1e1e")
        self.assertEqual(colors("light")["focus"], "#3b7dd8")
        self.assertEqual(colors("light")["bg"], "#ffffff")
        self.assertEqual(colors("light")["prompt"], "#f5f5f5")

    def test_wordmark_is_clear_uppercase_brand(self):
        mark = wordmark(lang="en").plain
        self.assertIn("█▄ ▄█", mark)
        self.assertIn("Media Downloader", mark)
        self.assertNotIn("محمّل الوسائط", mark)
        self.assertGreaterEqual(mark.count("\n"), 4)
        compact = wordmark(compact=True, lang="ar").plain
        self.assertIn("Media Downloader", compact)
        self.assertNotIn("محمّل الوسائط", compact)
        self.assertGreaterEqual(compact.count("\n"), 8)
        narrow = wordmark(width=8).plain
        self.assertEqual(narrow, "MEDIADHOB")

    def test_youtube_options_enable_available_js_runtime(self):
        opts = youtube_ydl_opts(quiet=True)
        self.assertTrue(opts["quiet"])
        runtimes = opts.get("js_runtimes") or {}
        self.assertTrue(runtimes)
        self.assertTrue(set(runtimes) <= {"deno", "node"})

    def test_url_hosts_and_supported_schemes(self):
        for value in ("https://www.youtube.com/watch?v=x", "https://youtu.be/x", "https://m.youtube.com/x"):
            self.assertEqual(platform_for(value), "youtube")
        self.assertEqual(platform_for("https://www.instagram.com/p/x"), "instagram")
        self.assertEqual(platform_for("https://www.dailymotion.com/video/xalfjry"), "dailymotion")
        self.assertEqual(platform_for("https://dai.ly/xalfjry"), "dailymotion")
        for value in ("https://youtube.com.attacker.invalid/x", "https://example.invalid/youtube.com",
                      "file:///youtube.com/x", "youtube.com/x", "https://a:b@youtube.com/x", "https://[invalid",
                      "https://dailymotion.com.attacker.invalid/video/x"):
            self.assertIsNone(platform_for(value))

    def test_search_uses_title_priority_and_fuzzy_subsequence(self):
        self.assertGreater(match_score("dlh", "Download history"), 0)
        self.assertGreater(match_score("download", "Download history"), match_score("download", "Settings", "Download"))
        self.assertEqual(match_score("qzxv", "Download history"), 0)

    def test_duration_and_progress_bar_formatting(self):
        self.assertEqual(format_duration(62), "1:02")
        self.assertEqual(format_duration(3723), "1:02:03")
        self.assertEqual(format_duration(None), "")
        self.assertEqual(progress_bar(0.5, 10), "█████░░░░░")

    def test_arabic_search_normalizes_letters_and_marks(self):
        self.assertTrue(has_arabic("درس تجريبي"))
        self.assertEqual(normalize_search("أَحْمَد"), normalize_search("احمد"))
        self.assertGreater(match_score("احمد", "أحمد علي"), 0)
        isolated = display_text("عنوان عربي")
        self.assertTrue(isolated.startswith("\u2067") and isolated.endswith("\u2069"))
        self.assertEqual(t("download"), "Download")


class InterfaceTests(unittest.IsolatedAsyncioTestCase):
    async def test_home_geometry_focus_and_theme_modes(self):
        for mode in ("dark", "light"):
            for width in (100, 40):
                with self.subTest(mode=mode, width=width), tempfile.TemporaryDirectory() as folder:
                    app = MediadhobApp(save_dir=folder, theme=mode)
                    async with app.run_test(size=(width, 32)) as pilot:
                        await pilot.pause()
                        self.assertEqual(app.focused.id, "url-input")
                        self.assertEqual(app.query_one("#prompt-row").size.width, min(75, width - (2 if width < 44 else 4)))
                        self.assertEqual(app.query_one("#prompt-row").size.height, 3)
                        self.assertEqual(len(app.query("#prompt-metadata")), 0)
                        self.assertEqual(app.query_one("#prompt-row").styles.background.hex, colors(mode)["prompt"].upper())
                        self.assertEqual(app.query_one("#prompt-footer").size.height, 1)
                        self.assertEqual(len(app.query("#statusbar")), 0)
                        await pilot.press("ctrl+p")
                        self.assertIsInstance(app.screen, ChoiceModal)
                        self.assertEqual(app.screen.query_one(".dialog").region.width, min(60, width - 2))
                        self.assertEqual(app.screen.query_one(".dialog").region.y, 8)
                        field = app.screen.query_one("#choice-search", Input)
                        field.value = "not-a-command-998"
                        await pilot.pause()
                        self.assertTrue(app.screen.query_one("#no-results").display)
                        await pilot.press("enter")
                        self.assertIsInstance(app.screen, ChoiceModal)
                        await pilot.press("escape")
                        self.assertEqual(app.focused.id, "url-input")

    async def test_palette_search_theme_and_ctrl_c_close(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.press("ctrl+p")
            app.screen.query_one("#choice-search", Input).value = "light theme"
            await pilot.pause()
            await pilot.press("enter")
            self.assertEqual(app.mode, "light")
            self.assertEqual(len(app.screen_stack), 1)
            await pilot.press("ctrl+p", "ctrl+c")
            self.assertEqual(len(app.screen_stack), 1)
            self.assertEqual(app.focused.id, "url-input")
            app._toast("Example", "Theme check", "error")
            app.action_toggle_theme()
            self.assertEqual(app.query_one(Toast).styles.border.top[1].hex, colors("dark")["error"].upper())

    async def test_mouse_actions_and_hover_pauses_toast(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.click("#command-button")
            self.assertIsInstance(app.screen, ChoiceModal)
            self.assertEqual(app.screen.query_one("#dialog-close").styles.line_pad, 0)
            await pilot.click("#dialog-close")
            self.assertEqual(len(app.screen_stack), 1)
            await pilot.press("ctrl+p")
            await pilot.click(offset=(0, 0))
            self.assertEqual(len(app.screen_stack), 1)
            app._toast("Example", "Synthetic notification", "info")
            await pilot.pause()
            toast = app.query_one(Toast)
            await pilot.hover("#toast")
            remaining = toast.remaining
            await pilot.pause(.1)
            self.assertTrue(toast.display)
            self.assertEqual(toast.remaining, remaining)
            await pilot.click("#toast")
            self.assertFalse(toast.display)

    async def test_format_cancel_preserves_url_without_starting_download(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            field = app.query_one("#url-input", Input)
            field.value = "https://youtu.be/test"
            with patch("mediadhob.tui.fetch_preview", return_value=PREVIEW), patch.object(app, "_do_download") as download:
                await pilot.press("enter")
                await wait_for_format(pilot, app)
                self.assertIsInstance(app.screen, FormatModal)
                await pilot.press("escape")
                download.assert_not_called()
                self.assertIn("Sample preview", str(app.query_one("#preview-card").render()))
            self.assertEqual(field.value, "https://youtu.be/test")
            self.assertEqual(app.focused.id, "url-input")

    async def test_resize_while_dialog_open_restores_narrow_composer(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.press("ctrl+p")
            await pilot.resize_terminal(40, 24)
            await pilot.press("escape")
            self.assertTrue(app.screen.has_class("narrow"))
            self.assertEqual(app.query_one("#prompt-row").region.width, 38)
            self.assertEqual(app.query_one("#prompt-body").styles.padding.left, 1)

    async def test_formats_dispatch_to_backend(self):
        for platform, url in (("youtube", "https://youtu.be/test"), ("instagram", "https://instagram.com/p/test"),
                              ("dailymotion", "https://www.dailymotion.com/video/xalfjry")):
            for fmt in ("video+audio", "video_only", "audio_only"):
                with self.subTest(platform=platform, fmt=fmt):
                    app = MediadhobApp()
                    async with app.run_test() as pilot:
                        with patch("mediadhob.tui.fetch_preview", return_value={**PREVIEW, "platform": platform}), \
                                patch.object(app, "_do_download") as download:
                            app.query_one("#url-input", Input).value = url
                            await pilot.press("enter")
                            await wait_for_format(pilot, app)
                            options = app.screen.query_one("#choices", OptionList)
                            options.highlighted = options.get_option_index(fmt)
                            await pilot.press("enter")
                            download.assert_called_once_with(url, platform, fmt)
                            self.assertTrue(app._busy)
                        app._busy = False

    async def test_worker_progress_success_history_and_next_url(self):
        with tempfile.TemporaryDirectory() as folder:
            app = MediadhobApp(save_dir=folder)
            started, finish = threading.Event(), threading.Event()
            class Downloader:
                def download_youtube(self, url, download_type):
                    app._progress_from_thread({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100, "speed": 20, "eta": 2})
                    started.set()
                    finish.wait(5)
                    filename = str(Path(folder, "sample.mp4"))
                    Path(filename).write_bytes(b"synthetic media fixture")
                    meta = {"filename": filename, "title": "Sample [title]", "platform": "youtube", "download_type": download_type}
                    Path(folder, "metadata.json").write_text(json.dumps([meta]), "utf-8")
                    return {"status": "success", "filename": filename, "metadata": meta}
            app._downloader = Downloader()
            async with app.run_test() as pilot:
                field = app.query_one("#url-input", Input)
                field.value = "https://youtu.be/test"
                with patch("mediadhob.tui.fetch_preview", return_value=PREVIEW):
                    await pilot.press("enter")
                    await wait_for_format(pilot, app)
                    await pilot.press("enter")
                for _ in range(50):
                    if started.is_set():
                        break
                    await pilot.pause(.02)
                self.assertTrue(started.is_set())
                self.assertIn("50%", app._activity)
                field.value = "https://youtu.be/next"
                finish.set()
                await app.workers.wait_for_complete()
                await pilot.pause()
                self.assertFalse(app._busy)
                self.assertEqual(field.value, "https://youtu.be/next")
                self.assertEqual(app.downloads_count, 1)
                await pilot.press("ctrl+d")
                self.assertEqual(app.query_one("#downloads-table", DataTable).row_count, 1)
                await pilot.press("enter")
                self.assertIn("Download details", str(app.screen.query_one(".dialog-title").render()))

    async def test_failure_retry_and_toast_bounds(self):
        app = MediadhobApp()
        async with app.run_test(size=(40, 24)) as pilot:
            url = "https://youtu.be/test"
            app.query_one("#url-input", Input).value = url
            app._busy = True
            app._finish_download({"status": "failed", "error": "Example failure [bold]"}, url)
            await pilot.pause()
            self.assertEqual(app.query_one("#url-input", Input).value, url)
            self.assertFalse(app._busy)
            toast = app.query_one(Toast)
            self.assertGreaterEqual(toast.region.x, 0)
            self.assertLessEqual(toast.region.right, 38)
            self.assertEqual(toast.region.y, 1)
            with patch("mediadhob.tui.fetch_preview", return_value=PREVIEW):
                await pilot.press("enter")
                await wait_for_format(pilot, app)
            self.assertIsInstance(app.screen, FormatModal)

    async def test_session_masking_and_dialog_shortcuts(self):
        app = MediadhobApp()
        async with app.run_test(size=(40, 24)) as pilot:
            app.push_screen(SessionIdModal())
            await pilot.pause()
            self.assertTrue(app.screen.query_one("#sid-input", Input).password)
            await pilot.press("ctrl+d")
            self.assertIsInstance(app.screen, SessionIdModal)
            await pilot.press("escape")
            self.assertEqual(app.focused.id, "url-input")

    async def test_resize_preserves_input_and_history_navigation(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            field = app.query_one("#url-input", Input)
            field.value = "https://youtu.be/keep"
            await pilot.resize_terminal(40, 20)
            self.assertEqual(field.value, "https://youtu.be/keep")
            self.assertEqual(app.query_one("#prompt-row").size.width, 38)
            await pilot.press("ctrl+d")
            self.assertTrue(app.screen.has_class("session"))
            await pilot.press("ctrl+n")
            self.assertFalse(app.screen.has_class("session"))
            self.assertEqual(app.focused.id, "url-input")

    async def test_home_progress_panel(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.pause()
            self.assertEqual(len(app.query("#recent-panel")), 0)
            self.assertEqual(len(app.query("#home-status")), 0)
            app._preview = PREVIEW
            app._busy = True
            app._update_progress({"status": "downloading", "downloaded_bytes": 50, "total_bytes": 100, "speed": 20, "eta": 2})
            await pilot.pause()
            rendered = str(app.query_one("#progress-panel").render())
            self.assertIn("Sample preview", rendered)
            self.assertIn("50%", rendered)
            self.assertTrue(app.query_one("#progress-panel").display)
            app._busy = False

    async def test_compact_history_keeps_name_and_date(self):
        with tempfile.TemporaryDirectory() as folder:
            app = MediadhobApp(save_dir=folder)
            app._metadata = [{
                "title": "Narrow title", "filename": "missing.mp4", "platform": "youtube",
                "download_type": "video+audio", "timestamp": "2026-10-22T10:00:00",
            }]
            async with app.run_test(size=(40, 24)) as pilot:
                await pilot.press("ctrl+d")
                await pilot.pause()
                table = app.query_one("#downloads-table", DataTable)
                labels = [str(column.label) for column in table.columns.values()]
                self.assertEqual(labels, ["Name", "Date"])
                self.assertEqual(table.row_count, 1)

    async def test_settings_can_change_save_directory(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path(".env").write_text("INSTA_USER=example_user\n", "utf-8")
            start = str(Path(folder, "first"))
            target = str(Path(folder, "second"))
            app = MediadhobApp(save_dir=start)
            async with app.run_test(size=(100, 32)) as pilot:
                app.action_settings_action()
                await pilot.pause()
                self.assertIsInstance(app.screen, ChoiceModal)
                app.screen.dismiss("save-dir")
                await pilot.pause()
                self.assertIsInstance(app.screen, SaveDirModal)
                app.screen.dismiss(target)
                await pilot.pause()
                self.assertEqual(app.save_dir, target)
                self.assertTrue(Path(target).is_dir())
                self.assertIn("second", Path(".env").read_text("utf-8"))

    async def test_slash_opens_commands_and_arrows_select(self):
        app = MediadhobApp()
        async with app.run_test(size=(100, 32)) as pilot:
            await pilot.pause()
            await pilot.press("/")
            await pilot.pause()
            self.assertIsInstance(app.screen, ChoiceModal)
            choices = app.screen.query_one("#choices", OptionList)
            first = choices.highlighted
            await pilot.press("down")
            await pilot.pause()
            self.assertNotEqual(choices.highlighted, first)
            await pilot.press("up")
            await pilot.pause()
            self.assertEqual(choices.highlighted, first)
            await pilot.press("escape")
            field = app.query_one("#url-input", Input)
            field.value = "https://youtu.be/test"
            await pilot.pause()
            await pilot.press("/")
            await pilot.pause()
            self.assertEqual(len(app.screen_stack), 1)
            self.assertEqual(field.value, "https://youtu.be/test/")

    async def test_arabic_titles_stay_readable_in_english_interface(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path(folder, "metadata.json").write_text(json.dumps([{
                "title": "درس يوتيوب تجريبي", "filename": "clip.mp4", "platform": "youtube",
                "download_type": "video+audio", "timestamp": "2026-10-22T10:00:00",
            }]), "utf-8")
            app = MediadhobApp(save_dir=folder)
            async with app.run_test(size=(100, 32)) as pilot:
                await pilot.pause()
                self.assertFalse(app.screen.has_class("rtl"))
                self.assertIn("Paste a YouTube", app.query_one("#url-input", Input).placeholder)
                self.assertFalse(hasattr(app, "action_toggle_language"))
                await pilot.press("ctrl+p")
                app.screen.query_one("#choice-search", Input).value = "arabic"
                await pilot.pause()
                self.assertTrue(app.screen.query_one("#no-results").display)
                await pilot.press("escape")
                await pilot.press("ctrl+d")
                await pilot.pause()
                self.assertIn("All", str(app.query_one("#table-subtitle").render()))
                self.assertIn("درس يوتيوب تجريبي", str(app.query_one("#downloads-table", DataTable).get_row_at(0)))
                self.assertIn("YouTube", str(app.query_one("#downloads-table", DataTable).get_row_at(0)))


class EngineProgressTests(unittest.TestCase):
    def test_progress_hook_reaches_existing_youtube_and_instagram_engine(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            console = Console(quiet=True)
            events = []
            downloader = MediaDownloader(console, UIHelper(console), save_dir="downloads", progress_callback=events.append)
            downloader.refresh_instagram_cookies_manual("123%3Asynthetic-session")
            class FakeYoutubeDL:
                def __init__(self, options):
                    self.options = options
                def __enter__(self):
                    return self
                def __exit__(self, *args):
                    return False
                def extract_info(self, url, download=True):
                    for hook in self.options.get("progress_hooks", []):
                        hook({"status": "downloading", "downloaded_bytes": 100, "total_bytes": 200})
                    Path("sample.mp4").write_bytes(b"synthetic")
                    return {"id": "sample", "title": "Synthetic"}
                def prepare_filename(self, info):
                    return "sample.mp4"
            with patch("mediadhob.engine.yt_dlp.YoutubeDL", FakeYoutubeDL):
                self.assertEqual(downloader.download_youtube("https://youtu.be/test")["status"], "success")
                self.assertEqual(downloader.download_instagram("https://instagram.com/p/test")["status"], "success")
            self.assertEqual(len(events), 2)
            self.assertEqual(len(json.loads(Path("downloads/metadata.json").read_text("utf-8"))), 2)


if __name__ == "__main__":
    unittest.main()
