"""Dailymotion downloads using the DailyDL extractor settings.

Dailymotion's CDN rejects non-browser TLS fingerprints with HTTP 403.
Chrome impersonation via curl-cffi must be enabled before the first request.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
from urllib.parse import parse_qs, urlsplit

import yt_dlp
from yt_dlp.extractor.dailymotion import DailymotionIE
from yt_dlp.networking.impersonate import ImpersonateTarget

VIDEO_ID = re.compile(r"[A-Za-z0-9]{5,12}\Z")
HOSTS = {
    "dailymotion.com",
    "www.dailymotion.com",
    "m.dailymotion.com",
    "geo.dailymotion.com",
}
DOWNLOAD_TYPES = {"video+audio", "video_only", "audio_only"}


def _hostname(value: str) -> str:
    parsed = urlsplit(value.strip())
    return (parsed.hostname or "").lower()


def is_dailymotion_url(value: str) -> bool:
    """Return True for public Dailymotion or dai.ly URLs."""
    if not isinstance(value, str) or not value.strip():
        return False
    host = _hostname(value)
    return host in HOSTS or host.endswith(".dailymotion.com") or host in {
        "dai.ly",
        "www.dai.ly",
    }


def detect_platform(value: str) -> str | None:
    """Identify a supported MediaDhob download source from a pasted URL."""
    if not isinstance(value, str) or not value.strip():
        return None
    host = _hostname(value)
    if host in {"instagram.com", "www.instagram.com", "instagr.am", "www.instagr.am"} or host.endswith(
        ".instagram.com"
    ):
        return "instagram"
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be", "www.youtu.be"} or host.endswith(
        ".youtube.com"
    ):
        return "youtube"
    if is_dailymotion_url(value):
        return "dailymotion"
    return None


def canonical_url(value: str) -> str:
    """Normalize a Dailymotion URL or bare video ID to a watch URL."""
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValueError("Enter a Dailymotion video URL or video ID.")
    value = value.strip()
    if VIDEO_ID.fullmatch(value):
        video_id = value
    else:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or parsed.username or parsed.password:
            raise ValueError("Only public Dailymotion video URLs are supported.")
        if parsed.port not in {None, 80, 443}:
            raise ValueError("Custom URL ports are not supported.")
        host = (parsed.hostname or "").lower()
        path = parsed.path.rstrip("/")
        if host in {"dai.ly", "www.dai.ly"}:
            match = re.fullmatch(r"/([A-Za-z0-9]{5,12})", path)
            video_id = match[1] if match else ""
        elif host in HOSTS or host.endswith(".dailymotion.com"):
            match = re.fullmatch(
                r"/(?:embed/)?video/([A-Za-z0-9]{5,12})(?:_[^/]*)?", path
            )
            video_id = match[1] if match else ""
            if not video_id and re.fullmatch(r"/player(?:/[^/]+)?(?:\.html)?", path):
                video_id = parse_qs(parsed.query).get("video", [""])[0]
        else:
            raise ValueError("The URL must belong to dailymotion.com or dai.ly.")
        if not VIDEO_ID.fullmatch(video_id):
            raise ValueError("The URL does not contain a valid video ID.")
    return f"https://www.dailymotion.com/video/{video_id}"


def _impersonate_target():
    try:
        from yt_dlp.dependencies import curl_cffi
    except Exception:
        curl_cffi = None
    if not curl_cffi:
        raise ValueError(
            "curl-cffi is required for Dailymotion downloads. "
            'Install it with: python -m pip install "yt-dlp[curl-cffi]"'
        )
    return ImpersonateTarget.from_str("chrome")


def _format_options(download_type: str) -> dict:
    if download_type == "video+audio":
        return {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "merge_output_format": "mp4",
        }
    if download_type == "video_only":
        return {"format": "bestvideo[ext=mp4]/bestvideo/best[ext=mp4]/best"}
    if download_type == "audio_only":
        return {
            "format": "bestaudio[ext=m4a]/bestaudio/best",
            "postprocessors": [
                {"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}
            ],
        }
    raise ValueError(f"invalid download type: {download_type}")


def _locate_file(out_dir: str, video_id: str, prepared: str) -> str | None:
    candidates = []
    if prepared and os.path.isfile(prepared) and os.path.getsize(prepared) > 0:
        candidates.append(prepared)
    for path in glob.glob(os.path.join(out_dir, f"*{video_id}*")):
        if (
            os.path.isfile(path)
            and os.path.getsize(path) > 0
            and not path.endswith((".part", ".ytdl", ".tmp"))
        ):
            candidates.append(path)
    if not candidates:
        return None
    preferred = [path for path in candidates if path.endswith((".mp4", ".m4a", ".mp3"))]
    chosen = preferred or candidates
    return max(chosen, key=os.path.getmtime)


class DailymotionDL(yt_dlp.YoutubeDL):
    """Restrict media fetches to Dailymotion hosts."""

    def urlopen(self, request):
        url = request if isinstance(request, str) else request.url
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
        allowed = any(
            host == suffix or host.endswith("." + suffix)
            for suffix in ("dailymotion.com", "dmcdn.net", "dai.ly")
        )
        if (
            not allowed
            or parsed.scheme not in {"https", "http"}
            or parsed.username
            or parsed.password
            or parsed.port not in {None, 80, 443}
        ):
            raise ValueError("The provider returned an unsupported media destination.")
        return super().urlopen(request)


def preview_options(**extra) -> dict:
    """yt-dlp options for reading a Dailymotion title without downloading."""
    options = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "impersonate": _impersonate_target(),
    }
    options.update(extra)
    return options


def download(save_dir: str, video_url: str, download_type: str = "video+audio", progress_callback=None) -> dict:
    """Download one Dailymotion video into save_dir/Dailymotion."""
    if download_type not in DOWNLOAD_TYPES:
        raise ValueError(f"invalid download type: {download_type}")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ValueError("FFmpeg and ffprobe are required for Dailymotion downloads.")

    url = canonical_url(video_url)
    out_dir = os.path.join(save_dir, "Dailymotion", "Videos")
    os.makedirs(out_dir, exist_ok=True)
    outtmpl = os.path.join(out_dir, "dailymotion_%(id)s.%(ext)s")

    options = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        "extractor_retries": 2,
        "socket_timeout": 20,
        "cachedir": False,
        "windowsfilenames": True,
        "hls_prefer_native": True,
        "concurrent_fragment_downloads": 1,
        "skip_unavailable_fragments": False,
        "overwrites": False,
        "fixup": "detect_or_warn",
        "outtmpl": outtmpl,
        # Dailymotion CDN rejects non-browser TLS fingerprints with HTTP 403.
        "impersonate": _impersonate_target(),
        **_format_options(download_type),
    }
    if progress_callback:
        options["progress_hooks"] = [progress_callback]

    with DailymotionDL(options, auto_init=False) as ydl:
        ydl.add_info_extractor(DailymotionIE())
        info = ydl.extract_info(url, download=False)
        if not info:
            raise ValueError("Dailymotion did not return video information.")
        if info.get("is_live"):
            raise ValueError("Live streams are not supported; use a completed video.")
        ydl.params.update({"format": options["format"]})
        ydl.format_selector = ydl.build_format_selector(options["format"])
        ydl.process_ie_result(info, download=True)
        prepared = ydl.prepare_filename(info)
        if download_type == "audio_only":
            prepared = os.path.splitext(prepared)[0] + ".m4a"
        elif download_type == "video+audio":
            prepared = os.path.splitext(prepared)[0] + ".mp4"
        filename = _locate_file(out_dir, info.get("id", ""), prepared)
        if not filename:
            raise ValueError("file not found after download")
        return {
            "id": info.get("id", ""),
            "title": info.get("title", ""),
            "filename": filename,
            "url": url,
        }
