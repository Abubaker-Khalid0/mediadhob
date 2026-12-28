"""Read media details before a download starts, without fetching the file."""

import os

import yt_dlp
from yt_dlp.extractor.dailymotion import DailymotionIE

from mediadhob.dailymotion import DailymotionDL, canonical_url, preview_options
from mediadhob.youtube import youtube_ydl_opts


def format_duration(seconds):
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return ""
    if total < 0:
        return ""
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def fetch_preview(url, platform, cookies_file="cookies.txt"):
    """Return title, uploader and duration for a supported media URL."""
    if platform == "dailymotion":
        url = canonical_url(url)
        with DailymotionDL(preview_options(), auto_init=False) as ydl:
            ydl.add_info_extractor(DailymotionIE())
            info = ydl.extract_info(url, download=False) or {}
    else:
        options = youtube_ydl_opts(
            quiet=True,
            no_warnings=True,
            skip_download=True,
            noplaylist=True,
            ignoreerrors=False,
        )
        if platform == "instagram" and os.path.exists(cookies_file):
            options["cookiefile"] = cookies_file
        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(url, download=False) or {}
    if info.get("_type") == "playlist":
        entries = [entry for entry in (info.get("entries") or []) if entry]
        info = entries[0] if entries else info
    title = str(info.get("title") or info.get("id") or "Untitled").strip() or "Untitled"
    uploader = str(
        info.get("uploader") or info.get("channel") or info.get("creator") or info.get("uploader_id") or ""
    ).strip()
    duration = info.get("duration")
    return {
        "title": title,
        "uploader": uploader,
        "duration": duration,
        "duration_label": format_duration(duration),
        "platform": platform,
        "id": str(info.get("id") or ""),
        "webpage_url": str(info.get("webpage_url") or url),
    }
