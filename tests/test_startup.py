"""Offline regression tests for public installation and credential handling."""

import json
import logging
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import MagicMock, patch

from dotenv import dotenv_values
from rich.console import Console

from mediadhob.config import RedactingFormatter, persist_save_path, redact_sensitive, write_private_text
from mediadhob.engine import MediaDownloader, UIHelper
from mediadhob.instagram_auth import InstagramAuth
from mediadhob.tui import MediadhobApp, SessionIdModal, run


ROOT = Path(__file__).resolve().parents[1]


class StartupTests(unittest.TestCase):
    def test_imports_and_help_do_not_create_private_files(self):
        commands = [
            ["-c", "import mediadhob.engine; import mediadhob.tui"],
            ["-m", "mediadhob", "--help"],
        ]
        with tempfile.TemporaryDirectory() as folder:
            env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1")
            for command in commands:
                with self.subTest(command=command):
                    result = subprocess.run(
                        [sys.executable, *command], cwd=folder, env=env,
                        capture_output=True, text=True, timeout=60,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(list(Path(folder).iterdir()), [])
                    if command[-1] == "--help" and command[1] == "mediadhob":
                        self.assertNotIn("--lang", result.stdout)
                        self.assertNotIn("--classic", result.stdout)

    def test_tui_failure_exits_without_classic_fallback(self):
        with patch("mediadhob.tui.configure_runtime"), \
                patch.object(MediadhobApp, "run", side_effect=RuntimeError("test terminal")), \
                patch("builtins.print"):
            with self.assertRaises(SystemExit) as raised:
                run(["--save-dir", "a folder"])
        self.assertEqual(raised.exception.code, 1)

    def test_env_loads_from_launch_directory_and_respects_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, ".env").write_text("SAVE_PATH=from_file\nINSTA_USER=example_user\n")
            env = dict(os.environ, PYTHONPATH=str(ROOT), SAVE_PATH="from_environment")
            env.pop("INSTA_USER", None)
            env.pop("PYTHON_DOTENV_DISABLED", None)
            result = subprocess.run(
                [sys.executable, "-c", "from mediadhob.config import configure_runtime; "
                 "configure_runtime(); import os, json; "
                 "print(json.dumps([os.environ['SAVE_PATH'], os.environ['INSTA_USER']]))"],
                cwd=folder, env=env, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), ["from_environment", "example_user"])

    def test_save_directory_persists_in_launch_folder(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            Path(".env").write_text("INSTA_USER=example_user\nSAVE_PATH=old\n")
            value = "C:\\Users\\example\\new folder's downloads"
            persist_save_path(value)
            values = dotenv_values(".env")
            self.assertEqual(values["SAVE_PATH"], value)
            self.assertEqual(values["INSTA_USER"], "example_user")


class PrivacyTests(unittest.TestCase):
    def test_credentials_redacted_including_formatted_exceptions(self):
        with patch.dict(os.environ, {"INSTA_PASS": "synthetic-password"}):
            message = redact_sensitive(
                "synthetic-password https://demo:synthetic-proxy@example.invalid "
                "sessionid=synthetic-session"
            )
            for value in ("synthetic-password", "synthetic-proxy", "synthetic-session"):
                self.assertNotIn(value, message)
            try:
                raise ValueError("synthetic-password")
            except ValueError:
                record = logging.LogRecord("test", logging.ERROR, __file__, 1,
                                           "login failed", (), sys.exc_info())
            self.assertNotIn("synthetic-password", RedactingFormatter().format(record))

    def test_manual_cookie_file_is_compatible_and_has_no_key(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder):
            console = Console(quiet=True)
            downloader = MediaDownloader(console, UIHelper(console), save_dir="downloads")
            downloader.refresh_instagram_cookies_manual("123%3Asynthetic-session")
            import http.cookiejar
            jar = http.cookiejar.MozillaCookieJar("cookies.txt")
            jar.load(ignore_discard=True, ignore_expires=True)
            self.assertEqual({c.name: c.value for c in jar}["sessionid"], "123%3Asynthetic-session")
            self.assertFalse(Path("cookies.key").exists())
            original = Path("cookies.txt").read_bytes()
            for value in ("", "invalid\nrow", "invalid\tfield"):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    downloader.refresh_instagram_cookies_manual(value)
            self.assertEqual(Path("cookies.txt").read_bytes(), original)

    def test_private_files_have_restricted_permissions_on_posix(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "session.json")
            path.write_text("old")
            write_private_text(str(path), "new\n")
            self.assertEqual(path.read_bytes(), b"new\n")
            if os.name != "nt":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_auth_export_and_session_round_trip(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder), \
                patch("mediadhob.instagram_auth.Client") as client_cls:
            client = client_cls.return_value
            settings = {"authorization_data": {"sessionid": "123%3Asynthetic-session", "ds_user_id": "123"}}
            client.get_settings.return_value = settings
            client.private.cookies = []
            client.user_id = 123
            auth = InstagramAuth("example_user", "synthetic-password")
            auth._save_session()
            auth._export_cookies_netscape()
            self.assertEqual(json.loads(Path("ig_session.json").read_text()), settings)
            import http.cookiejar
            jar = http.cookiejar.MozillaCookieJar("cookies.txt")
            jar.load(ignore_discard=True, ignore_expires=True)
            self.assertEqual({c.name: c.value for c in jar}["sessionid"], "123%3Asynthetic-session")

    def test_auth_diagnostics_do_not_show_proxy_or_password(self):
        with patch("mediadhob.instagram_auth.Client"):
            ui = MagicMock()
            proxy = "http://demo:synthetic-proxy@example.invalid"
            auth = InstagramAuth("example_user", "synthetic-password", proxy=proxy, ui=ui)
            auth._log("error", f"Failed: synthetic-password {proxy}")
            messages = " ".join(str(call) for call in ui.mock_calls)
            self.assertNotIn("synthetic-password", messages)
            self.assertNotIn("synthetic-proxy", messages)


class TuiTests(unittest.IsolatedAsyncioTestCase):
    async def test_startup_and_masked_cookie_dialog(self):
        with tempfile.TemporaryDirectory() as folder, chdir(folder), \
                patch.dict(os.environ, {"INSTA_USER": "", "INSTA_PASS": ""}):
            app = MediadhobApp(save_dir="downloads")
            async with app.run_test(size=(120, 40)) as pilot:
                self.assertIsNotNone(app.query_one("#downloads-table"))
                app.push_screen(SessionIdModal())
                await pilot.pause()
                self.assertTrue(app.screen.query_one("#sid-input").password)
                await pilot.press("escape")
            self.assertFalse(Path("cookies.txt").exists())


if __name__ == "__main__":
    unittest.main()
