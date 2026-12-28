import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from mediadhob.dailymotion import (
    DailymotionDL,
    canonical_url,
    detect_platform,
    download,
    is_dailymotion_url,
)
from mediadhob.tui import platform_for


class DailymotionUrlTests(unittest.TestCase):
    def test_canonical_url_accepts_watch_embed_short_and_id(self):
        expected = "https://www.dailymotion.com/video/xalfjry"
        self.assertEqual(canonical_url("xalfjry"), expected)
        self.assertEqual(
            canonical_url("https://www.dailymotion.com/video/xalfjry"), expected
        )
        self.assertEqual(
            canonical_url("https://www.dailymotion.com/embed/video/xalfjry"), expected
        )
        self.assertEqual(canonical_url("https://dai.ly/xalfjry"), expected)

    def test_canonical_url_rejects_other_hosts_and_bad_ids(self):
        for value in (
            "https://example.com/video/xalfjry",
            "https://www.dailymotion.com/video/",
            "not a url",
            "https://user:pass@www.dailymotion.com/video/xalfjry",
        ):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    canonical_url(value)

    def test_detect_platform_covers_supported_hosts(self):
        self.assertEqual(
            detect_platform("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "youtube"
        )
        self.assertEqual(
            detect_platform("https://www.instagram.com/reel/abc123/"), "instagram"
        )
        self.assertEqual(
            detect_platform("https://www.dailymotion.com/video/xalfjry"), "dailymotion"
        )
        self.assertEqual(detect_platform("https://dai.ly/xalfjry"), "dailymotion")
        self.assertIsNone(detect_platform("https://example.com/video/xalfjry"))
        self.assertFalse(is_dailymotion_url("xalfjry"))
        self.assertEqual(platform_for("https://www.dailymotion.com/video/xalfjry"), "dailymotion")
        self.assertEqual(platform_for("https://dai.ly/xalfjry"), "dailymotion")
        self.assertIsNone(platform_for("https://dailymotion.com.attacker.invalid/video/xalfjry"))


class DailymotionDownloadTests(unittest.TestCase):
    def test_download_enables_chrome_impersonation(self):
        captured = {}

        class FakeDL:
            def __init__(self, options, auto_init=False):
                captured["options"] = options
                captured["auto_init"] = auto_init
                self.params = dict(options)
                self.format_selector = None

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def add_info_extractor(self, extractor):
                captured["extractor"] = extractor

            def extract_info(self, url, download=False):
                captured["url"] = url
                return {"id": "xalfjry", "title": "Sample", "is_live": False}

            def build_format_selector(self, selector):
                return selector

            def process_ie_result(self, info, download=True):
                path = os.path.join(captured["out_dir"], "dailymotion_xalfjry.mp4")
                with open(path, "wb") as handle:
                    handle.write(b"mp4")

            def prepare_filename(self, info):
                return os.path.join(captured["out_dir"], "dailymotion_xalfjry.mp4")

        with tempfile.TemporaryDirectory() as tmp:
            captured["out_dir"] = os.path.join(tmp, "Dailymotion", "Videos")
            with (
                patch("mediadhob.dailymotion.shutil.which", return_value="/usr/bin/ffmpeg"),
                patch("mediadhob.dailymotion._impersonate_target", return_value="chrome"),
                patch("mediadhob.dailymotion.DailymotionDL", FakeDL),
            ):
                result = download(
                    tmp,
                    "https://www.dailymotion.com/video/xalfjry",
                    "video+audio",
                )

            self.assertEqual(captured["url"], "https://www.dailymotion.com/video/xalfjry")
            self.assertEqual(captured["options"]["impersonate"], "chrome")
            self.assertFalse(captured["auto_init"])
            self.assertEqual(result["id"], "xalfjry")
            self.assertTrue(result["filename"].endswith("dailymotion_xalfjry.mp4"))

    def test_urlopen_rejects_foreign_hosts(self):
        ydl = DailymotionDL.__new__(DailymotionDL)
        request = MagicMock()
        request.url = "https://evil.example/video.m3u8"
        with self.assertRaises(ValueError):
            ydl.urlopen(request)


if __name__ == "__main__":
    unittest.main()
