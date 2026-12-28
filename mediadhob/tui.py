"""OpenCode's terminal design adapted to MEDIADHOB's Python download engine."""
import argparse
import json
import os
import time
from pathlib import Path
from urllib.parse import urlparse

from rich.text import Text
from textual import events, on, work
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Input, RichLog, Static

from mediadhob.arabic import display_text
from mediadhob.config import configure_runtime, persist_save_path, redact_sensitive
from mediadhob.design import SPINNER, colors, textual_theme, wordmark
from mediadhob.i18n import format_label, t
from mediadhob.preview import fetch_preview
from mediadhob.ui import (
    AlignInput, Choice, ChoiceModal, CookieModal, FormatModal, InfoModal, SaveDirModal,
    SessionIdModal, TextButton, Toast, align_text,
)

class UrlInput(AlignInput):
    """Open the command list when / is typed into an empty URL field."""

    async def _on_key(self, event: events.Key) -> None:
        if event.character == "/" and not self.value and len(self.app.screen_stack) == 1:
            event.stop()
            event.prevent_default()
            self.app.action_commands()
            return
        await super()._on_key(event)


def platform_label(platform):
    key = "platform_" + str(platform or "")
    if platform in ("youtube", "instagram", "dailymotion", "youtube_thumbnail"):
        return t(key)
    return str(platform or "—")


def platform_for(url):
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower().rstrip(".")
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        return None
    for platform, domains in (
        ("youtube", ("youtube.com", "youtu.be")),
        ("instagram", ("instagram.com", "instagr.am")),
        ("dailymotion", ("dailymotion.com", "dai.ly")),
    ):
        if any(host == domain or host.endswith("." + domain) for domain in domains):
            return platform
    return None


def progress_bar(ratio, width=28):
    width = max(8, int(width))
    filled = max(0, min(width, round(float(ratio) * width)))
    return "█" * filled + "░" * (width - filled)


class MediadhobApp(App):
    CSS_PATH = "tui.tcss"
    TITLE = "mediadhob"
    ENABLE_COMMAND_PALETTE = False
    BINDINGS = [
        Binding("ctrl+p", "commands", "Commands", priority=True),
        Binding("ctrl+c", "quit_app", "Quit", priority=True),
        Binding("ctrl+d", "history", "Downloads", priority=True),
        Binding("ctrl+n", "home", "New download", priority=True),
        Binding("escape", "home", "Home"), Binding("slash", "commands", "Commands"),
        Binding("d", "download", "Download"), Binding("r", "refresh_cookies", "Instagram"),
        Binding("s", "settings_action", "Settings"), Binding("question_mark", "show_help", "Help"),
        Binding("q", "quit_app", "Quit"),
    ]

    def __init__(self, save_dir=None, theme="dark"):
        super().__init__()
        for mode in ("dark", "light"):
            self.register_theme(textual_theme(mode))
        self.mode, self.theme = theme, f"opencode-{theme}"
        self.save_dir = save_dir or os.environ.get("SAVE_PATH", "downloaded_media")
        self.username, self.password = os.environ.get("INSTA_USER"), os.environ.get("INSTA_PASS")
        self.current_filter, self.downloads_count = "all", 0
        self._metadata, self._visible_entries, self._downloader = [], [], None
        self._busy = self._cookie_busy = self._preview_busy = False
        self._pending_url = self._pending_platform = ""
        self._preview = None
        self._progress = {"ratio": None, "done": 0, "total": None, "speed": None, "eta": None}
        self._activity, self._status_severity = t("ready"), "muted"
        self._spinner, self._last_progress = 0, 0.0
        self._load_metadata()

    @property
    def palette(self):
        return colors(self.mode)

    def check_action(self, action, parameters):
        # Global shortcuts must never change the background screen of a dialog.
        if len(self.screen_stack) > 1 and action in {
            "commands", "history", "home", "focus_search", "download", "refresh_cookies",
            "settings_action", "show_help", "quit_app", "toggle_theme",
        }:
            return False
        return True

    def _load_metadata(self):
        self._metadata = []
        try:
            data = json.loads(Path(self.save_dir, "metadata.json").read_text("utf-8"))
            if isinstance(data, list):
                self._metadata = [row for row in data if isinstance(row, dict)]
        except (OSError, ValueError):
            pass
        self.downloads_count = len(self._metadata)

    def _get_downloader(self):
        if self._downloader is None:
            from rich.console import Console
            from mediadhob.engine import MediaDownloader, UIHelper
            console = Console(quiet=True)
            self._downloader = MediaDownloader(console, UIHelper(console), username=self.username,
                password=self.password, save_dir=self.save_dir, progress_callback=self._progress_from_thread)
        return self._downloader

    def compose(self):
        with Vertical(id="workspace"):
            with Vertical(id="session"):
                with Horizontal(id="session-header"):
                    yield Static(t("downloads"), id="table-title")
                    yield TextButton(t("new_download"), id="new-download", classes="text-button")
                yield Static("", id="table-subtitle")
                yield DataTable(id="downloads-table", zebra_stripes=False, cursor_type="row")
                yield Static(t("empty_history"), id="empty-history")
                yield Static(t("activity"), id="activity-title")
                yield RichLog(id="log-panel", markup=False, wrap=True, max_lines=500)
            with Vertical(id="home"):
                yield Static(id="banner")
                yield Static(id="preview-card")
                with Vertical(id="composer"):
                    with Horizontal(id="prompt-row"):
                        yield Static("┃\n┃\n┃", id="prompt-stripe")
                        with Vertical(id="prompt-body"):
                            yield UrlInput(placeholder=t("paste_url"), id="url-input", select_on_focus=False)
                    yield Static(id="prompt-bottom")
                    with Horizontal(id="prompt-footer"):
                        yield Static(id="save-path", markup=False)
                        yield TextButton(t("commands"), id="command-button", classes="text-button")
                    yield Static(id="progress-panel", markup=False)
                    yield Static(id="activity-status", markup=False)
        yield Toast()

    def on_mount(self):
        self._configure_table()
        self._populate_table()
        self._refresh_chrome()
        self._fit()
        self.set_interval(.08, self._tick)
        self.action_focus_search()

    def on_resize(self):
        if self.is_mounted:
            self._configure_table()
            self._populate_table()
            self._fit()

    def _narrow(self):
        return self.size.width < 44

    def _compact_table(self):
        return self.size.width < 72

    def _cell(self, value):
        return value.copy() if isinstance(value, Text) else Text(str(value))

    def _configure_table(self):
        table = self.query_one("#downloads-table", DataTable)
        table.clear(columns=True)
        if self._compact_table():
            columns = [
                ("name", t("col_name"), max(16, self.size.width - 16)), ("date", t("col_date"), 10)]
        else:
            columns = [
                ("name", t("col_name"), 34), ("size", t("col_size"), None),
                ("platform", t("col_platform"), None), ("type", t("col_type"), None),
                ("date", t("col_date"), None),
            ]
        for key, label, width in columns:
            table.add_column(self._cell(label), key=key, width=width)

    def _fit(self):
        root_screen = self.screen_stack[0]
        root_screen.set_class(self.size.width < 44, "narrow")
        root_screen.set_class(self.size.height < 18, "short")
        root_screen.set_class(self.size.width < 72, "compact")
        showing_preview = bool(self._preview) and not root_screen.has_class("session")
        toast_open = self.query_one(Toast).display
        dialog_open = len(self.screen_stack) > 1
        self.query_one("#banner").display = (
            self.size.height >= 12
            and not root_screen.has_class("session")
            and not (showing_preview and self.size.height < 22)
            and not ((toast_open or dialog_open) and self.size.width < 56)
        )
        width = max(1, min(75, self.size.width - (2 if self.size.width < 44 else 4)))
        self.query_one("#banner", Static).update(
            wordmark(self.mode, self.size.width < 56, width=width)
        )
        available = self.size.width - (2 if self.size.width < 44 else 4)
        self.query_one("#home").styles.offset = ((available - width) % 2, 0)
        toast_width = max(1, min(60, self.size.width - 6))
        self.query_one(Toast).styles.width = toast_width
        self.query_one("#prompt-bottom", Static).update(Text.assemble(
            ("╹", self.palette["agent"]), ("▀" * (width - 1), self.palette["prompt"])))
        self.query_one(Toast).styles.offset = (max(0, self.size.width - toast_width - 2), 1)
        self.query_one("#url-input", UrlInput).placeholder = t("paste_url") if width >= 44 else t("paste_url_narrow")
        self._render_preview()
        self._render_progress()

    def _refresh_chrome(self):
        toast = self.query_one(Toast)
        toast.styles.border = ("solid", self.palette[toast.severity])
        self.query_one("#save-path", Static).update(self.save_dir)
        self.query_one("#command-button", TextButton).label = t("commands")
        self.query_one("#new-download", TextButton).label = t("new_download")
        self.query_one("#empty-history", Static).update(align_text(t("empty_history")))
        self.query_one("#activity-title", Static).update(align_text(t("activity")))
        self._render_activity()
        self._render_preview()
        self._render_progress()

    def _session_label(self):
        return t("session_ready") if Path("cookies.txt").exists() else t("session_missing")

    def _tick(self):
        if not self.is_mounted:
            return
        if self._busy or self._cookie_busy or self._preview_busy:
            self._spinner = (self._spinner + 1) % len(SPINNER)
            self._render_activity()
            self._render_progress()

    def _render_activity(self):
        if not self.is_mounted:
            return
        prefix = SPINNER[self._spinner] + " " if self._busy or self._cookie_busy or self._preview_busy else ""
        self.query_one("#activity-status", Static).update(align_text(Text(prefix + self._activity, style=self.palette[self._status_severity])))
        show_text = self._activity != t("ready") and not (self._busy and self._progress.get("ratio") is not None)
        self.query_one("#activity-status").display = show_text

    def _render_preview(self):
        card = self.query_one("#preview-card", Static)
        preview = self._preview
        toast_open = self.query_one(Toast).display
        visible = bool(preview) and not self.screen_stack[0].has_class("session") and not (toast_open and self.size.width < 56)
        card.display = visible
        if not visible:
            card.update("")
            return
        platform = t("platform_" + preview["platform"]) if preview.get("platform") in ("youtube", "instagram", "dailymotion") else str(preview.get("platform") or "").title()
        duration = preview.get("duration_label") or ""
        uploader = display_text(preview.get("uploader") or "")
        meta = " · ".join(part for part in (platform, duration, uploader) if part)
        body = Text()
        body.append(display_text(preview.get("title"), t("untitled")), style=self.palette["text"])
        if meta:
            body.append("\n" + meta, style=self.palette["muted"])
        card.update(align_text(body))

    def _render_progress(self):
        panel = self.query_one("#progress-panel", Static)
        if not self._busy:
            panel.display = False
            panel.update("")
            return
        panel.display = True
        title = display_text((self._preview or {}).get("title") or self._pending_url or t("download"))
        ratio = self._progress.get("ratio")
        width = 12 if self._narrow() else 22
        body = Text()
        body.append(title + "\n", style=self.palette["text"])
        if ratio is None:
            body.append(SPINNER[self._spinner] + " " + self._activity, style=self.palette["info"])
        else:
            body.append(progress_bar(ratio, width) + "  ", style=self.palette["agent"])
            body.append(f"{int(ratio * 100)}%", style=self.palette["info"])
            parts = []
            done, total = self._progress.get("done") or 0, self._progress.get("total")
            if total:
                parts.append(f"{self._bytes(done)} / {self._bytes(total)}")
            elif done:
                parts.append(self._bytes(done))
            if self._progress.get("speed"):
                parts.append(self._bytes(self._progress["speed"]) + t("speed_suffix"))
            if self._progress.get("eta") is not None:
                parts.append(t("seconds_left", count=int(self._progress["eta"])))
            if parts:
                body.append("\n" + " · ".join(parts), style=self.palette["muted"])
        panel.update(align_text(body))

    def _set_activity(self, message, severity="muted"):
        self._activity, self._status_severity = redact_sensitive(str(message)), severity
        self._render_activity()
        self._render_progress()

    @staticmethod
    def _bytes(value):
        value = float(value)
        for unit in ("B", "KB", "MB", "GB"):
            if value < 1024 or unit == "GB":
                return f"{value:.1f} {unit}" if unit != "B" else f"{value:.0f} B"
            value /= 1024

    def _populate_table(self, filter_platform=None):
        if filter_platform is not None:
            self.current_filter = filter_platform
        table = self.query_one("#downloads-table", DataTable)
        table.clear()
        entries = list(reversed(self._metadata))
        if self.current_filter in ("youtube", "instagram", "dailymotion", "thumbs", "clips"):
            platform = "youtube_thumbnail" if self.current_filter == "thumbs" else "youtube" if self.current_filter == "clips" else self.current_filter
            entries = [e for e in entries if e.get("platform") == platform and (self.current_filter != "clips" or e.get("start_time"))]
        compact = self._compact_table()
        for entry in entries:
            filename = str(entry.get("filename") or "")
            try:
                size = self._bytes(os.path.getsize(filename))
            except OSError:
                size = "—"
            title = self._cell(Text(display_text(entry.get("title") or os.path.basename(filename), t("untitled"))))
            date = str(entry.get("timestamp", ""))[:10] or "—"
            if compact:
                table.add_row(title, self._cell(date))
            else:
                table.add_row(title, size, platform_label(entry.get("platform")),
                    format_label(entry.get("download_type")), date)
        self._visible_entries = entries
        self.query_one("#empty-history").display = not entries
        self.query_one("#table-title", Static).update(align_text(Text(t("downloads_count", count=len(entries)), style="bold")))
        filter_label = t("filter_all") if self.current_filter == "all" else t("filter_" + self.current_filter)
        self.query_one("#table-subtitle", Static).update(align_text(t("history_subtitle", filter=filter_label)))

    @on(DataTable.RowSelected, "#downloads-table")
    def show_download(self, event: DataTable.RowSelected):
        if event.cursor_row < len(self._visible_entries):
            entry, body = self._visible_entries[event.cursor_row], Text()
            for name, key in ((t("detail_title"), "title"), (t("detail_file"), "filename"), (t("detail_source"), "post_url"), (t("detail_platform"), "platform"), (t("detail_format"), "download_type"), (t("detail_saved"), "timestamp")):
                value = format_label(entry.get(key)) if key == "download_type" else str(entry.get(key) or "—")
                body.append(name + "\n", style="bold")
                body.append(display_text(value) + "\n\n", style=self.palette["muted"])
            self.push_screen(InfoModal(t("details_title"), align_text(body)))

    def action_commands(self):
        if len(self.screen_stack) > 1:
            return
        self.push_screen(ChoiceModal(t("commands_title"), [
            Choice("new", t("cmd_new"), t("cat_download"), "ctrl+n", "new download"),
            Choice("download", t("cmd_download"), t("cat_download"), "enter", "download url"),
            Choice("thumbnail", t("cmd_thumbnail"), t("cat_download"), keywords="thumbnail"),
            Choice("history", t("cmd_history"), t("cat_downloads"), "ctrl+d", "download history"),
            Choice("youtube", t("cmd_youtube"), t("cat_downloads"), keywords="youtube"),
            Choice("instagram", t("cmd_instagram"), t("cat_downloads"), keywords="instagram"),
            Choice("dailymotion", t("cmd_dailymotion"), t("cat_downloads"), keywords="dailymotion"),
            Choice("clips", t("cmd_clips"), t("cat_downloads"), keywords="clips"),
            Choice("thumbs", t("cmd_thumbs"), t("cat_downloads"), keywords="thumbnails"),
            Choice("cookies", t("cmd_cookies"), t("cat_settings"), keywords="instagram session"),
            Choice("settings", t("cmd_settings"), t("cat_settings"), keywords="save directory settings"),
            Choice("theme", t("cmd_theme_light") if self.mode == "dark" else t("cmd_theme_dark"), t("cat_settings"), keywords="light theme dark theme"),
            Choice("help", t("cmd_help"), t("cat_system"), keywords="help shortcuts"),
            Choice("quit", t("cmd_quit"), t("cat_system"), "ctrl+c", "quit"),
        ]), self._command)

    def _command(self, command):
        actions = {"new": self.action_home, "download": self.action_download, "history": self.action_history,
            "cookies": self.action_refresh_cookies, "settings": self.action_settings_action,
            "theme": self.action_toggle_theme, "help": self.action_show_help, "quit": self.action_quit_app,
            "thumbnail": self.action_thumbnail}
        if command in actions:
            actions[command]()
        elif command in ("youtube", "instagram", "dailymotion", "clips", "thumbs"):
            self.action_history(command)

    @on(Button.Pressed, "#command-button")
    def commands_clicked(self):
        self.action_commands()

    @on(Button.Pressed, "#new-download")
    def home_clicked(self):
        self.action_home()

    def action_home(self):
        if len(self.screen_stack) > 1:
            return
        self.screen.remove_class("session")
        self._fit()
        self.action_focus_search()

    def action_history(self, filter_platform="all"):
        self.screen.add_class("session")
        self._fit()
        self._populate_table(filter_platform)
        self.query_one("#downloads-table", DataTable).focus()

    def action_focus_search(self):
        self.query_one("#url-input", Input).focus()

    def action_download(self):
        self._start_download(self.query_one("#url-input", Input).value.strip())

    def action_settings_action(self):
        self.push_screen(ChoiceModal(t("settings_title"), [
            Choice("save-dir", t("set_save_dir"), t("cat_settings"), keywords="save directory"),
            Choice("details", t("set_details"), t("cat_settings"), keywords="settings"),
        ]), self._settings_command)

    def _settings_command(self, command):
        if command == "save-dir":
            self.push_screen(SaveDirModal(self.save_dir), self._apply_save_dir)
        elif command == "details":
            self.push_screen(InfoModal(t("settings_title"), Text.assemble((t("save_dir_title") + "\n", "bold"),
                (self.save_dir + "\n\n", self.palette["muted"]),
                (t("session_heading") + "\n", "bold"), self._session_label())))

    def _apply_save_dir(self, path):
        if not path:
            return
        try:
            resolved = str(Path(path).expanduser())
            downloader = self._get_downloader()
            downloader.set_save_dir(resolved)
            persist_save_path(resolved)
            self.save_dir = downloader.save_dir
            self._load_metadata()
            self._populate_table()
            self._refresh_chrome()
            self._toast(t("save_dir_ok"), self.save_dir, "success")
        except Exception as error:
            self._toast(t("save_dir_fail"), str(error), "error")

    def action_refresh_cookies(self):
        if self._busy or self._cookie_busy or self._preview_busy:
            self._toast(t("wait_title"), t("wait_session"), "warning")
        else:
            self.push_screen(CookieModal(), self._handle_cookie_result)

    def action_toggle_theme(self):
        self.mode = "light" if self.mode == "dark" else "dark"
        self.theme = f"opencode-{self.mode}"
        self._refresh_chrome()
        self._fit()

    def action_show_help(self):
        self.push_screen(InfoModal(t("help_title"), align_text(t("help_body"))))

    def action_quit_app(self):
        if len(self.screen_stack) > 1:
            return
        if self._busy or self._cookie_busy or self._preview_busy:
            self._toast(t("busy_title"), t("busy_quit"), "warning")
        else:
            self.exit()

    def action_thumbnail(self):
        url = self.query_one("#url-input", Input).value.strip()
        if platform_for(url) != "youtube":
            self._toast(t("thumb_url_title"), t("thumb_url"), "warning")
            return
        if self._busy or self._cookie_busy or self._preview_busy:
            self._toast(t("busy_title"), t("busy_generic"), "warning")
            return
        self._busy = True
        self._set_activity(t("thumbnail_progress"), "info")
        self._do_thumbnail(url)

    @on(Input.Submitted, "#url-input")
    def on_url_submitted(self, event: Input.Submitted):
        self._start_download(event.value.strip())

    def _start_download(self, url):
        if self._busy or self._cookie_busy or self._preview_busy:
            self._toast(t("busy_title"), t("busy_generic"), "warning")
            return
        if not url:
            self.action_focus_search()
            self._toast(t("add_url_title"), t("add_url"))
            return
        platform = platform_for(url)
        if not platform:
            self._toast(t("bad_url_title"), t("bad_url"), "error")
            return
        self._pending_url, self._pending_platform = url, platform
        self._preview_busy = True
        self._preview = None
        self._set_activity(t("reading", platform=t("platform_" + platform)), "info")
        self._do_preview(url, platform)

    @work(thread=True, group="preview")
    def _do_preview(self, url, platform):
        try:
            preview = fetch_preview(url, platform)
            self.call_from_thread(self._finish_preview, preview, "")
        except Exception as error:
            self.call_from_thread(self._finish_preview, None, str(error))

    def _finish_preview(self, preview, error):
        self._preview_busy = False
        if preview:
            self._preview = preview
            self._set_activity(t("ready"))
        else:
            self._preview = {
                "title": self._pending_url,
                "uploader": "",
                "duration_label": "",
                "platform": self._pending_platform,
            }
            self._set_activity(t("preview_unavailable"), "warning")
            if error:
                self._toast(t("preview_unavailable_title"), redact_sensitive(error), "warning")
        self._fit()
        self.push_screen(FormatModal(), self._handle_format_result)

    def _handle_format_result(self, fmt):
        if fmt:
            self._busy = True
            self._progress = {"ratio": None, "done": 0, "total": None, "speed": None, "eta": None}
            title = display_text((self._preview or {}).get("title") or t("platform_" + self._pending_platform))
            self._set_activity(t("connecting", platform=t("platform_" + self._pending_platform)), "info")
            self._log(f"→ {title} · {format_label(fmt)}", "info")
            self._do_download(self._pending_url, self._pending_platform, fmt)

    def _progress_from_thread(self, data):
        now = time.monotonic()
        if data.get("status") == "downloading" and now - self._last_progress < .15:
            return
        self._last_progress = now
        self.call_from_thread(self._update_progress, data)

    def _update_progress(self, data):
        status = data.get("status", "")
        if status == "downloading":
            done = data.get("downloaded_bytes") or 0
            total = data.get("total_bytes") or data.get("total_bytes_estimate")
            ratio = min(1.0, done / total) if total else None
            self._progress = {
                "ratio": ratio, "done": done, "total": total,
                "speed": data.get("speed"), "eta": data.get("eta"),
            }
            parts = [f"{min(100, done / total * 100):.0f}%" if total else self._bytes(done)]
            if data.get("speed"):
                parts.append(self._bytes(data["speed"]) + t("speed_suffix"))
            if data.get("eta") is not None:
                parts.append(t("seconds_left", count=int(data["eta"])))
            self._set_activity(t("downloading") + " · " + " · ".join(parts), "info")
        elif status in ("finished", "processing"):
            self._progress = {**self._progress, "ratio": 1.0}
            self._set_activity(t("processing"), "info")

    @work(thread=True, group="download")
    def _do_download(self, url, platform, fmt):
        try:
            dl = self._get_downloader()
            if platform == "instagram":
                method = dl.download_instagram
            elif platform == "dailymotion":
                method = dl.download_dailymotion
            else:
                method = dl.download_youtube
            result = method(url, download_type=fmt)
        except Exception as error:
            result = {"status": "failed", "error": str(error)}
        self.call_from_thread(self._finish_download, result, url)

    @work(thread=True, group="download")
    def _do_thumbnail(self, url):
        try:
            result = self._get_downloader().download_youtube_thumbnail(url)
        except Exception as error:
            result = {"status": "failed", "error": str(error)}
        self.call_from_thread(self._finish_download, result, url)

    def _finish_download(self, result, url):
        self._busy = False
        self._progress = {"ratio": None, "done": 0, "total": None, "speed": None, "eta": None}
        if result and result.get("status") == "success":
            filename = str(result.get("filename") or "")
            title = display_text((result.get("metadata") or {}).get("title") or os.path.basename(filename), t("untitled"))
            self._load_metadata()
            self._populate_table()
            self._log("✓ " + title, "success")
            self._log("  → " + display_text(filename))
            self._set_activity("✓ " + title, "success")
            self._toast(t("download_complete"), title, "success")
            field = self.query_one("#url-input", Input)
            if field.value.strip() == url:
                field.value = ""
            self._preview = None
            self._fit()
        else:
            message = str(result.get("error", t("download_failed")) if result else t("download_failed"))
            self._log("✗ " + message, "error")
            self._set_activity(t("download_failed_status"), "error")
            self._toast(t("download_failed"), message, "error")
            self._render_progress()

    def _handle_cookie_result(self, method):
        if method == "auto":
            if not self.username or not self.password:
                self._toast(t("account_missing_title"), t("account_missing"), "warning")
                return
            self._cookie_busy = True
            self._set_activity(t("session_refreshing"), "info")
            self._do_cookie("auto")
        elif method == "manual":
            self.push_screen(SessionIdModal(), self._handle_sessionid)

    def _handle_sessionid(self, sid):
        if sid:
            self._cookie_busy = True
            self._set_activity(t("session_saving"), "info")
            self._do_cookie("manual", sid)

    @work(thread=True, group="authentication")
    def _do_cookie(self, method, sid=""):
        try:
            dl = self._get_downloader()
            if method == "manual":
                dl.refresh_instagram_cookies_manual(sid)
            else:
                dl.refresh_instagram_cookies()
            self.call_from_thread(self._finish_cookie, "")
        except Exception as error:
            message = str(error).replace(sid, "[REDACTED]") if sid else str(error)
            self.call_from_thread(self._finish_cookie, message)

    def _finish_cookie(self, error):
        self._cookie_busy = False
        self._set_activity(t("session_failed") if error else t("session_saved"), "error" if error else "success")
        self._toast(t("session_failed_title") if error else t("session_ok_title"), error or t("session_ok"), "error" if error else "success")

    def _log(self, message, severity="muted"):
        self.query_one("#log-panel", RichLog).write(Text(redact_sensitive(str(message)), style=self.palette.get(severity, severity)))

    def _toast(self, title, message, severity="info"):
        self.query_one(Toast).show_message(title, redact_sensitive(str(message)), severity)
        if self.is_mounted:
            self._fit()


def run(argv=None):
    parser = argparse.ArgumentParser(description="MEDIADHOB — Media Downloader")
    parser.add_argument("--save-dir", help="directory to save downloaded media", default=None)
    parser.add_argument("--theme", choices=("dark", "light"), default="dark", help="OpenCode color mode")
    args = parser.parse_args(argv)
    configure_runtime()
    import sys
    if sys.platform == "win32":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
    try:
        MediadhobApp(save_dir=args.save_dir, theme=args.theme).run()
    except Exception as error:
        print(f"\n[!] Textual TUI failed: {redact_sensitive(str(error))}")
        raise SystemExit(1) from error


if __name__ == "__main__":
    run()
