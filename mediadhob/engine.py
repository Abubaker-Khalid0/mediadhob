"""Download engine and Rich helpers used by the terminal interface."""
import os
import json
import logging
import glob
import re
import subprocess
from datetime import datetime
from urllib.parse import urlparse, parse_qs
import requests
from rich.console import Console, Group
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text
from rich.rule import Rule
from rich import box
import yt_dlp
from mediadhob.instagram_auth import InstagramAuth
from mediadhob.config import write_private_text
from mediadhob.design import colors
from mediadhob.dailymotion import download as download_dailymotion_video
from mediadhob.youtube import youtube_ydl_opts

class Theme:
    # ── base palette (24-bit truecolor) ──
    _colors  = colors("dark")
    BLUE     = _colors["agent"]
    INDIGO   = _colors["border"]
    VIOLET   = _colors["category"]
    CYAN     = _colors["info"]
    TEAL     = _colors["success"]
    MINT     = _colors["success"]
    AMBER    = _colors["warning"]
    ORANGE   = _colors["accent"]
    ROSE     = _colors["error"]
    FG       = _colors["text"]
    SOFT     = _colors["text"]
    MUTED    = _colors["muted"]
    FAINT    = _colors["border"]
    BG_CARD  = _colors["panel"]

    # ── semantic / back-compat aliases (used throughout the app) ──
    ACCENT       = ORANGE
    ACCENT2      = CYAN
    GREEN        = MINT
    YELLOW       = AMBER
    RED          = ROSE
    MAGENTA      = VIOLET
    DIM          = MUTED
    WHITE        = FG
    BOLD_WHITE   = "bold " + FG
    SUCCESS      = MINT
    ERROR        = ROSE
    WARN         = AMBER
    INFO         = CYAN
    HIGHLIGHT    = "bold " + ORANGE
    BORDER_MAIN  = INDIGO
    BORDER_SUB   = FAINT
    BORDER_OK    = TEAL
    BORDER_ERR   = ROSE
    BORDER_WARN  = AMBER
    BORDER_FORGE = VIOLET

T = Theme

# ─── Terminal symbols ──────────────────────────────────────────────────────
class Icon:
    DOWNLOAD  = "⤓"
    YOUTUBE   = "►"
    AUDIO     = "♪"
    REFRESH   = "⟳"
    FORGE     = "✦"
    THUMB     = "▣"
    FOLDER    = "⌂"
    QUIT      = "⏻"
    SUCCESS   = "✓"
    ERROR     = "✗"
    WARN      = "▲"
    INFO      = "ℹ"
    ARROW     = "❯"
    BULLET    = "▪"
    STAR      = "◆"
    CLOCK     = "◴"
    BATCH     = "▦"
    DOT       = "●"
    LINK      = "⛓"
    GEAR      = "⚙"
    SPARK     = "✧"

I = Icon







# ─── UI helpers ───────────────────────────────────────────────────────
class UIHelper:
    def __init__(self, console: Console):
        self.console = console

    def rule(self, title: str = "", style: str = T.BORDER_SUB):
        self.console.print(Rule(title, style=style))

    def blank(self):
        self.console.print()

    def print(self, *args, **kwargs):
        self.console.print(*args, **kwargs)

    def panel(self, content, title: str = "", border: str = T.BORDER_MAIN,
              subtitle: str = "", padding=(1, 2), box_style=box.SIMPLE):
        p = Panel(content, title=title, subtitle=subtitle,
                  border_style=border, padding=padding, box=box_style,
                  style=f"on {T.BG_CARD}", width=min(75, self.console.width))
        self.console.print(p)

    def _badge_panel(self, glyph: str, color: str, label: str,
                     msg: str, extra_lines: list = None):
        """A modern notification card: colored badge + message body."""
        head = Table.grid(padding=(0, 1))
        head.add_column(width=3, justify="center")
        head.add_column(ratio=1)
        head.add_row(
            Text(f" {glyph} ", style=f"bold {color}"),
            Text(msg, style=T.BOLD_WHITE),
        )
        body = [head]
        for line in (extra_lines or []):
            body.append(Text.from_markup(f"   [{T.MUTED}]{I.BULLET}[/] [{T.SOFT}]{line}[/]"))
        self.console.print(
            Panel(
                Group(*body),
                title=f"[{color}] {label} [/]",
                title_align="left",
                border_style=color,
                box=box.SQUARE,
                padding=(1, 2),
                width=min(60, self.console.width),
                style=f"on {T._colors['raised']}",
            )
        )

    def success(self, msg: str, detail: str = ""):
        extra = [detail] if detail else []
        self._badge_panel(I.SUCCESS, T.SUCCESS, "success", msg, extra)

    def error(self, msg: str, hints: list = None):
        self._badge_panel(I.ERROR, T.ERROR, "error", msg, hints or [])

    def warn(self, msg: str):
        self._badge_panel(I.WARN, T.WARN, "warning", msg)

    def info(self, msg: str):
        self.console.print(f"  [{T.CYAN}]{I.INFO}[/]  [{T.SOFT}]{msg}[/]")

    def status(self, msg: str, spinner: str = "dots"):
        return self.console.status(
            f"[{T.ACCENT}]{msg}[/]", spinner=spinner,
            spinner_style=T.CYAN
        )

    def ask(self, prompt: str, **kwargs) -> str:
        label = f"[{T.VIOLET}]{I.ARROW}[/] [{T.WHITE}]{prompt}[/]"
        return Prompt.ask(label, **kwargs)

    def ask_choice(self, prompt: str, choices: list, default: str = None) -> str:
        chips = Text("  ")
        for c in choices:
            if c == (default or choices[0]):
                chips.append(f" {c} ", style=f"{T._colors['focus-text']} on {T._colors['focus']}")
            else:
                chips.append(f" {c} ", style=f"{T.SOFT} on {T.FAINT}")
            chips.append(" ")
        self.console.print(chips)
        label = f"[{T.VIOLET}]{I.ARROW}[/] [{T.WHITE}]{prompt}[/]"
        return Prompt.ask(label, choices=choices, default=default or choices[0])



# ══════════════════════════════════════════════════════════════════════════════
#  CORE DOWNLOADER ENGINE
# ══════════════════════════════════════════════════════════════════════════════

class MediaDownloader:
    def __init__(self, console: Console, ui: UIHelper,
                 cookies_file="cookies.txt", username=None,
                 password=None, save_dir=None, progress_callback=None):
        self.console       = console
        self.progress_callback = progress_callback
        self.ui            = ui
        self.cookies_file  = cookies_file
        self.username      = username
        self.password      = password
        self.save_dir      = save_dir or os.environ.get('SAVE_PATH', 'downloaded_media')
        self.metadata_file = os.path.join(self.save_dir, 'metadata.json')
        self.proxy_list    = self._load_proxies()
        self._validate_save_dir()

        # Initialize Instagram Private API auth
        self._ig_auth = None
        if self.username and self.password:
            try:
                self._ig_auth = InstagramAuth(
                    username=self.username,
                    password=self.password,
                    cookies_file=self.cookies_file,
                    session_file=os.path.join(
                        os.path.dirname(self.cookies_file) or '.', 'ig_session.json'
                    ),
                    ui=self.ui,
                )
            except ImportError:
                logging.warning("instagrapi not installed — Instagram auth disabled")

    # ── Directory helpers ─────────────────────────────────────────────────────

    def _load_proxies(self) -> list:
        return []

    def _validate_save_dir(self):
        try:
            os.makedirs(self.save_dir, exist_ok=True)
            if not os.access(self.save_dir, os.W_OK):
                raise PermissionError(f"no write permission for {self.save_dir}")
            logging.info(f"save dir validated: {self.save_dir}")
        except Exception as e:
            logging.error(f"save dir error: {e}")
            raise ValueError(f"invalid save directory '{self.save_dir}': {e}")

    def set_save_dir(self, new_path: str):
        old_meta = self.metadata_file
        self.save_dir      = new_path
        self.metadata_file = os.path.join(self.save_dir, 'metadata.json')
        self._validate_save_dir()
        if os.path.exists(old_meta) and old_meta != self.metadata_file:
            try:
                os.rename(old_meta, self.metadata_file)
                self.ui.info(f"metadata migrated → {self.metadata_file}")
            except Exception as e:
                self.ui.warn(f"could not migrate metadata: {e}")
        self.ui.success(f"save directory → {self.save_dir}")
        logging.info(f"save dir set: {self.save_dir}")

    # ── Metadata ──────────────────────────────────────────────────────────────

    def save_metadata(self, metadata: dict):
        try:
            existing = []
            if os.path.exists(self.metadata_file):
                with open(self.metadata_file, 'r', encoding='utf-8') as f:
                    try:
                        existing = json.load(f)
                        if not isinstance(existing, list):
                            existing = []
                    except json.JSONDecodeError:
                        existing = []
            existing.append(metadata)
            os.makedirs(os.path.dirname(self.metadata_file), exist_ok=True)
            with open(self.metadata_file, 'w', encoding='utf-8') as f:
                json.dump(existing, f, indent=2, ensure_ascii=False)
            logging.info(f"metadata saved to {self.metadata_file}")
        except Exception as e:
            logging.error(f"metadata save failed: {e}")
            self.ui.warn(f"could not save metadata: {e}")

    # ── Instagram cookies (via Private API — no browser needed) ────────────────

    def refresh_instagram_cookies(self):
        """
        تحديث كوكيز Instagram باستخدام Private API (instagrapi).
        لا يحتاج متصفح — يتصل مباشرة بـ Instagram API.
        """
        if not self._ig_auth:
            if not (self.username and self.password):
                raise ValueError("INSTA_USER / INSTA_PASS not set in .env")
            self._ig_auth = InstagramAuth(
                username=self.username,
                password=self.password,
                cookies_file=self.cookies_file,
                session_file=os.path.join(os.path.dirname(self.cookies_file) or '.', 'ig_session.json'),
                ui=self.ui,
            )

        success = self._ig_auth.force_refresh()
        if success:
            info = self._ig_auth.get_session_info()
            self.ui.success(
                "instagram cookies refreshed (Private API)",
                f"saved {info.get('cookie_count', '?')} cookies "
                f"| sessionid: {'found' if info.get('has_sessionid') else 'MISSING'}"
            )
        else:
            raise Exception(
                "instagram authentication failed — "
                "check INSTA_USER / INSTA_PASS in .env"
            )
        return success

    def refresh_instagram_cookies_manual(self, session_id: str):
        """
        تحديث كوكيز Instagram يدوياً — يلصق المستخدم sessionid من المتصفح.
        """
        session_id = session_id.strip()
        if not session_id:
            raise ValueError("sessionid is empty")
        if any(char.isspace() for char in session_id):
            raise ValueError("sessionid must not contain whitespace")

        from datetime import timedelta
        expiry = str(int((datetime.now() + timedelta(days=365)).timestamp()))

        lines = [
            "# Netscape HTTP Cookie File",
            "# Generated by MEDIADHOB (manual paste)",
            f"# Date: {datetime.now().isoformat()}",
            "",
            f".instagram.com\tTRUE\t/\tTRUE\t{expiry}\tsessionid\t{session_id}",
            f".instagram.com\tTRUE\t/\tTRUE\t{expiry}\tds_user_id\t{session_id.split('%3A')[0] if '%3A' in session_id else ''}",
        ]

        write_private_text(self.cookies_file, '\n'.join(lines) + '\n')

        self.ui.success(
            "cookies saved (manual)",
            f"sessionid written to {self.cookies_file}"
        )
        return True

    def download_youtube(self, video_url: str, download_type="video+audio",
                         start_time=None, end_time=None):
        try:
            yt_dir = os.path.join(self.save_dir, 'YouTube')
            os.makedirs(yt_dir, exist_ok=True)

            if start_time and end_time:
                out_dir = os.path.join(yt_dir, 'Clips')
                outtmpl = os.path.join(out_dir, 'temp_youtube_%(id)s_segment.%(ext)s')
            else:
                out_dir = os.path.join(yt_dir, 'Videos')
                outtmpl = os.path.join(out_dir, 'youtube_%(id)s.%(ext)s')
            os.makedirs(out_dir, exist_ok=True)

            base_opts = youtube_ydl_opts(quiet=True, noprogress=True, no_warnings=True,
                             ignoreerrors=False, retries=3, fragment_retries=3)
            if self.progress_callback:
                base_opts['progress_hooks'] = [self.progress_callback]

            if download_type == "video+audio":
                ydl_opts = {**base_opts, 'outtmpl': outtmpl,
                    'format': 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best[ext=mp4]/best',
                    'merge_output_format': 'mp4',
                    'postprocessors': [{'key': 'FFmpegVideoConvertor', 'preferedformat': 'mp4'}]}
            elif download_type == "video_only":
                ydl_opts = {**base_opts, 'outtmpl': outtmpl,
                    'format': 'bestvideo[ext=mp4]/bestvideo/best[ext=mp4]/best'}
            elif download_type == "audio_only":
                ydl_opts = {**base_opts, 'outtmpl': outtmpl,
                    'format': 'bestaudio[ext=m4a]/bestaudio/best',
                    'postprocessors': [{'key': 'FFmpegExtractAudio', 'preferredcodec': 'm4a'}]}
            else:
                raise ValueError(f"invalid download type: {download_type}")

            spinner = "earth"
            lbl = f"downloading youtube [{download_type}] …"
            with self.ui.status(lbl, spinner):
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    try:
                        info     = ydl.extract_info(video_url, download=True)
                        filename = ydl.prepare_filename(info)

                        if not os.path.exists(filename):
                            vid_id = info.get('id', '')
                            found  = glob.glob(os.path.join(os.path.dirname(filename), f'*{vid_id}*'))
                            if found:
                                filename = found[0]
                            else:
                                return {"status": "failed", "error": "file not found after download"}

                        if start_time and end_time:
                            clips_dir = os.path.join(yt_dir, 'Clips')
                            ext = os.path.splitext(filename)[1]
                            trimmed = os.path.join(clips_dir, f'youtube_{info.get("id","")}_segment{ext}')
                            cmd = ['ffmpeg', '-y', '-i', filename,
                                   '-ss', start_time, '-to', end_time,
                                   '-c:v', 'copy', '-c:a', 'copy', trimmed]
                            try:
                                subprocess.run(cmd, check=True, capture_output=True, text=True)
                                try:
                                    os.remove(filename)
                                except Exception:
                                    pass
                                filename = trimmed
                            except subprocess.CalledProcessError as e:
                                return {"status": "failed", "error": f"ffmpeg trim failed: {e.stderr[:200]}"}

                        meta = {
                            "platform": "youtube", "post_id": info.get("id", ""),
                            "filename": filename, "download_type": download_type,
                            "timestamp": datetime.now().isoformat(),
                            "post_url": video_url, "title": info.get("title", ""),
                            "start_time": start_time or "", "end_time": end_time or "",
                        }
                        self.save_metadata(meta)
                        return {"status": "success", "filename": filename, "metadata": meta}

                    except yt_dlp.utils.DownloadError as e:
                        err = str(e)
                        if "Requested format is not available" in err:
                            self.ui.info("retrying with fallback format …")
                            ydl_opts['format'] = 'best'
                            try:
                                with yt_dlp.YoutubeDL(ydl_opts) as ydl2:
                                    info     = ydl2.extract_info(video_url, download=True)
                                    filename = ydl2.prepare_filename(info)
                                    if not os.path.exists(filename):
                                        vid_id = info.get('id', '')
                                        found  = glob.glob(os.path.join(os.path.dirname(filename), f'*{vid_id}*'))
                                        if found:
                                            filename = found[0]
                                    meta = {
                                        "platform": "youtube", "post_id": info.get("id", ""),
                                        "filename": filename, "download_type": "best_available",
                                        "timestamp": datetime.now().isoformat(),
                                        "post_url": video_url, "title": info.get("title", ""),
                                    }
                                    self.save_metadata(meta)
                                    return {"status": "success", "filename": filename, "metadata": meta}
                            except Exception as e2:
                                return {"status": "failed", "error": str(e2)}
                        return {"status": "failed", "error": err}

        except Exception as e:
            logging.error(f"youtube download error: {e}")
            return {"status": "failed", "error": str(e)}

    # ── Instagram download ────────────────────────────────────────────────────

    def download_instagram(self, post_url: str, download_type="video+audio"):
        try:
            ig_dir = os.path.join(self.save_dir, 'Instagram')
            os.makedirs(ig_dir, exist_ok=True)

            # Auto-authenticate if no cookies exist
            if not os.path.exists(self.cookies_file):
                if self._ig_auth:
                    self.ui.info("no cookies found — authenticating via Private API …")
                    if not self._ig_auth.login():
                        return {"status": "failed",
                                "error": "authentication failed — use option [5]"}
                else:
                    return {"status": "failed",
                            "error": "cookies.txt not found — use option [5] to refresh cookies first"}

            fmt_map = {
                "video+audio": ('bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
                                'mp4', 'insta_%(id)s.%(ext)s'),
                "video_only":  ('bestvideo[ext=mp4]', None, 'insta_%(id)s_video.%(ext)s'),
                "audio_only":  ('bestaudio[ext=m4a]', None, 'insta_%(id)s_audio.%(ext)s'),
            }
            if download_type not in fmt_map:
                raise ValueError(f"invalid type: {download_type}")

            fmt, merge, tmpl = fmt_map[download_type]
            ydl_opts = dict(
                outtmpl=os.path.join(ig_dir, tmpl),
                format=fmt, cookiefile=self.cookies_file,
                quiet=True, retries=3, fragment_retries=3,
                noprogress=True, no_warnings=True, ignoreerrors=False,
            )
            if merge:
                ydl_opts['merge_output_format'] = merge
            if self.progress_callback:
                ydl_opts['progress_hooks'] = [self.progress_callback]

            with self.ui.status(f"downloading instagram [{download_type}] …", "earth"):
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    try:
                        info     = ydl.extract_info(post_url, download=True)
                        filename = ydl.prepare_filename(info)
                        meta = {
                            "platform": "instagram", "post_id": info.get("id", ""),
                            "filename": filename, "download_type": download_type,
                            "timestamp": datetime.now().isoformat(),
                            "post_url": post_url, "title": info.get("title", ""),
                        }
                        self.save_metadata(meta)
                        return {"status": "success", "filename": filename, "metadata": meta}
                    except yt_dlp.utils.DownloadError as e:
                        err = str(e).lower()
                        if ("login required" in err or "private" in err) and self._ig_auth:
                            # Auto-retry: refresh cookies and try again
                            self.ui.warn("cookies expired — auto-refreshing …")
                            if self._ig_auth.force_refresh():
                                self.ui.info("retrying download with fresh cookies …")
                                with yt_dlp.YoutubeDL(ydl_opts) as ydl2:
                                    info2     = ydl2.extract_info(post_url, download=True)
                                    filename2 = ydl2.prepare_filename(info2)
                                    meta2 = {
                                        "platform": "instagram", "post_id": info2.get("id", ""),
                                        "filename": filename2, "download_type": download_type,
                                        "timestamp": datetime.now().isoformat(),
                                        "post_url": post_url, "title": info2.get("title", ""),
                                    }
                                    self.save_metadata(meta2)
                                    return {"status": "success", "filename": filename2, "metadata": meta2}
                        if "login required" in err or "private" in err:
                            msg = "instagram requires login or cookies are expired — use option [5]"
                        else:
                            msg = f"instagram download failed: {e}"
                        logging.error(msg)
                        return {"status": "failed", "error": msg}

        except Exception as e:
            logging.error(f"instagram download error: {e}")
            return {"status": "failed", "error": str(e)}

    # ── Dailymotion download ──────────────────────────────────────────────────

    def download_dailymotion(self, video_url: str, download_type="video+audio"):
        try:
            with self.ui.status(f"downloading dailymotion [{download_type}] …", "earth"):
                info = download_dailymotion_video(
                    self.save_dir,
                    video_url,
                    download_type=download_type,
                    progress_callback=self.progress_callback,
                )
            meta = {
                "platform": "dailymotion",
                "post_id": info.get("id", ""),
                "filename": info["filename"],
                "download_type": download_type,
                "timestamp": datetime.now().isoformat(),
                "post_url": info.get("url", video_url),
                "title": info.get("title", ""),
            }
            self.save_metadata(meta)
            return {"status": "success", "filename": info["filename"], "metadata": meta}
        except Exception as e:
            logging.error(f"dailymotion download error: {e}")
            return {"status": "failed", "error": str(e)}

    # ── Thumbnail download ────────────────────────────────────────────────────

    def download_youtube_thumbnail(self, video_url: str):
        try:
            parsed = urlparse(video_url)
            if parsed.hostname in ['www.youtube.com', 'youtube.com']:
                vid_id = parse_qs(parsed.query).get('v', [None])[0]
            elif parsed.hostname == 'youtu.be':
                vid_id = parsed.path[1:]
            else:
                raise ValueError("invalid youtube url")

            if not vid_id:
                raise ValueError("could not extract video id")

            qualities = ['maxresdefault', 'sddefault', 'hqdefault', 'mqdefault', 'default']
            thumb_url = None
            for q in qualities:
                url = f"https://img.youtube.com/vi/{vid_id}/{q}.jpg"
                if requests.head(url, timeout=10).status_code == 200:
                    thumb_url = url
                    self.ui.info(f"found thumbnail quality: {q}")
                    break

            if not thumb_url:
                raise Exception("no thumbnail found for this video")

            out_dir  = os.path.join(self.save_dir, 'YouTube', 'Thumbnails')
            os.makedirs(out_dir, exist_ok=True)
            filename = os.path.join(out_dir, f'youtube_{vid_id}_thumbnail.jpg')

            with requests.get(thumb_url, timeout=10, stream=True) as r:
                r.raise_for_status()
                with open(filename, 'wb') as f:
                    for chunk in r.iter_content(chunk_size=8192):
                        f.write(chunk)

            meta = {
                "platform": "youtube_thumbnail", "post_id": vid_id,
                "filename": filename, "timestamp": datetime.now().isoformat(),
                "post_url": video_url,
            }
            self.save_metadata(meta)
            logging.info(f"thumbnail saved → {filename}")
            return {"status": "success", "filename": filename, "metadata": meta}

        except requests.RequestException as e:
            return {"status": "failed", "error": f"network error: {e}"}
        except Exception as e:
            return {"status": "failed", "error": str(e)}

    # ── ClipForge ─────────────────────────────────────────────────────────────

    def run_clipforge_process(self, video_path: str, original_url: str):
        if not os.path.exists(video_path):
            self.ui.error(f"video file not found: {video_path}")
            return

        self.ui.panel(
            f"[{T.MAGENTA}]{I.FORGE}  ClipForge activated[/]\n"
            f"[{T.DIM}]source: {video_path}[/]",
            title=f"[{T.MAGENTA}] clipforge [/]",
            border=T.BORDER_FORGE,
        )

        try:
            self.ui.info("fetching arabic auto-subtitles …")
            tmp = os.path.join(self.save_dir,
                               f"tmp_subs_{datetime.now().strftime('%Y%m%d%H%M%S')}")
            cmd = f'yt-dlp --write-auto-subs --sub-lang ar --skip-download "{original_url}" -o "{tmp}"'
            subprocess.run(cmd, shell=True, capture_output=True, text=True, check=True)

            vtt_files = glob.glob(f'{tmp}.ar.vtt')
            if vtt_files:
                script_path = os.path.join(self.save_dir, "clean_script.txt")
                with open(vtt_files[0], 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                clean = [re.sub(r'<[^>]+>', '', l).strip()
                         for l in lines
                         if '-->' not in l and 'WEBVTT' not in l
                         and l.strip() and not l.strip().isdigit()]
                with open(script_path, 'w', encoding='utf-8') as f:
                    f.write(' '.join(clean))
                self.ui.success(f"clean script → {script_path}")
                try:
                    os.remove(vtt_files[0])
                except Exception:
                    pass
            else:
                self.ui.warn("no arabic subtitles found — analyze video manually")

        except subprocess.CalledProcessError as e:
            self.ui.warn(f"subtitle fetch failed: {e.stderr[:100] if e.stderr else 'unknown'}")
        except Exception as e:
            self.ui.warn(f"subtitle processing error: {e}")

        try:
            n_str = self.ui.ask("how many clips to forge", default="1")
            n     = int(n_str)
            if n <= 0:
                self.ui.error("number must be positive"); return

            ok_count = fail_count = 0

            for i in range(1, n + 1):
                self.ui.rule(f"  clip {i} / {n}  ", style=T.MAGENTA)

                start = self.ui.ask(f"start time for clip {i} (HH:MM:SS)")
                if not re.match(r"^\d{2}:\d{2}:\d{2}$", start):
                    self.ui.warn("invalid time format — skipping"); fail_count += 1; continue

                end = self.ui.ask(f"end time for clip {i} (HH:MM:SS)")
                if not re.match(r"^\d{2}:\d{2}:\d{2}$", end):
                    self.ui.warn("invalid time format — skipping"); fail_count += 1; continue

                base = os.path.splitext(os.path.basename(video_path))[0]
                out  = os.path.join(self.save_dir, f"forged_clip_{i}_{base}.mp4")
                cmd2 = ['ffmpeg', '-y', '-i', video_path,
                        '-ss', start, '-to', end,
                        '-c:v', 'libx264', '-preset', 'veryslow', '-crf', '17',
                        '-c:a', 'aac', '-b:a', '320k', out]

                with self.ui.status(f"forging clip {i} with ffmpeg …", "moon"):
                    try:
                        subprocess.run(cmd2, check=True, capture_output=True, text=True)
                        self.ui.success(f"clip {i} saved → {out}")
                        ok_count += 1
                    except subprocess.CalledProcessError as e:
                        self.ui.error(f"ffmpeg failed for clip {i}",
                                      hints=[e.stderr[:200] if e.stderr else "unknown error"])
                        fail_count += 1

            self.ui.blank()
            self.ui.panel(
                f"[{T.SUCCESS}]{I.SUCCESS}  successful  {ok_count}[/]\n"
                f"[{T.ERROR}]{I.ERROR}  failed      {fail_count}[/]\n"
                f"[{T.DIM}]{I.INFO}  total       {ok_count + fail_count}[/]",
                title=f"[{T.MAGENTA}] clipforge summary [/]",
                border=T.BORDER_FORGE,
            )

        except ValueError:
            self.ui.error("invalid number entered")
        except Exception as e:
            self.ui.error(f"unexpected clipforge error: {e}")

