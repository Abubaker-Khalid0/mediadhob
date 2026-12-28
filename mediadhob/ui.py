"""OpenCode's dialog, list and notification patterns adapted to Textual."""

import time
from dataclasses import dataclass
from rich.cells import cell_len
from rich.text import Text
from textual import on, events
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.strip import Strip
from textual.widgets import Button, Input, OptionList, Static
from textual.widgets.option_list import Option

from mediadhob.arabic import display_text, has_arabic, normalize_search
from mediadhob.i18n import t


class TextButton(Button):
    """One-cell-high text action without Textual's implicit label padding."""
    def __init__(self, label, **kwargs):
        super().__init__(label, **kwargs)
        # Textual 3.2's CSS parser rejects zero for line-pad; its style API supports it.
        self.styles.line_pad = 0


def align_text(value, style=""):
    return value.copy() if isinstance(value, Text) else Text(str(value), style=style or None)


class AlignInput(Input):
    """Keep the English interface left-to-right, and render Arabic values clearly."""

    def render_line(self, y: int) -> Strip:
        if y != 0 or self.password or not has_arabic(self.value):
            return super().render_line(y)
        return self._render_arabic_value()

    def _render_arabic_value(self):
        console = self.app.console
        width = max(1, self.scrollable_content_region.width)
        value = Text(self.value, no_wrap=True, overflow="ignore", end="")
        if self.has_focus:
            if not self.selection.is_empty:
                start, end = sorted(self.selection)
                value.stylize_before(self.get_component_rich_style("input--selection"), start, end)
            if self._cursor_visible:
                cursor = self.cursor_position
                if self._cursor_at_end:
                    value.pad_right(1)
                value.stylize(self.get_component_rich_style("input--cursor"), cursor, cursor + 1)
        pad = max(0, width - cell_len(value.plain))
        line = Text(" " * pad, end="") + value
        line.justify = "left"
        return Strip(console.render(line, console.options.update_width(width))).apply_style(self.rich_style)


@dataclass(frozen=True)
class Choice:
    key: str
    title: str
    category: str = ""
    hint: str = ""
    keywords: str = ""


def match_score(query: str, title: str, extra: str = "") -> float:
    query = normalize_search(query)
    if not query:
        return 1
    def score(text):
        text = normalize_search(text)
        if query in text:
            return 10 + len(query) / max(len(text), 1)
        position, gaps = -1, 0
        for char in query.replace(" ", ""):
            found = text.find(char, position + 1)
            if found < 0:
                return 0
            gaps += found - position - 1
            position = found
        return 1 / (gaps + 1)
    return max(score(title) * 2, score(extra))


class OpenCodeDialog(ModalScreen[str]):
    BINDINGS = [Binding("escape", "cancel", "Close", priority=True),
                Binding("ctrl+c", "cancel", "Close", priority=True)]

    def on_mount(self):
        self._fit()
        fit = getattr(self.app, "_fit", None)
        if callable(fit) and self.app.is_mounted:
            fit()

    def on_unmount(self):
        fit = getattr(self.app, "_fit", None)
        if callable(fit) and self.app.is_mounted:
            fit()

    def on_resize(self):
        self._fit()

    def _fit(self):
        top = max(0, self.app.size.height // 4)
        self.styles.padding = 0
        if self.query(".dialog"):
            dialog = self.query_one(".dialog")
            dialog.styles.margin = (top, 0, 0, 0)
            dialog.styles.width = min(60, max(1, self.app.size.width - 2))
            dialog.styles.max_height = max(5, self.app.size.height - top - 1)

    def header(self, title):
        with Horizontal(classes="dialog-header"):
            yield Static(align_text(Text(display_text(title), style="bold")), classes="dialog-title")
            yield TextButton("esc", id="dialog-close", classes="text-button")

    @on(Button.Pressed, "#dialog-close")
    def close_clicked(self):
        self.action_cancel()

    def action_cancel(self):
        self.dismiss("")

    def on_click(self, event: events.Click):
        if event.widget is self:
            self.action_cancel()


class ChoiceModal(OpenCodeDialog):
    BINDINGS = [Binding("up", "previous", "Previous", priority=True),
                Binding("down", "next", "Next", priority=True),
                Binding("pageup", "page(-10)", "Previous page", priority=True),
                Binding("pagedown", "page(10)", "Next page", priority=True)]

    def __init__(self, title, choices, current=""):
        super().__init__()
        self.dialog_title, self.choices, self.current = title, choices, current

    def compose(self):
        with Vertical(classes="dialog choice-dialog"):
            yield from self.header(self.dialog_title)
            yield AlignInput(placeholder=t("search"), id="choice-search", select_on_focus=False)
            yield OptionList(id="choices", markup=False)
            yield Static(t("no_results"), id="no-results")

    def on_mount(self):
        super().on_mount()
        self._rebuild("")
        self.query_one("#choice-search", Input).focus()

    def _fit(self):
        super()._fit()
        if self.query("#choices"):
            self.query_one("#choices").styles.max_height = max(2, self.app.size.height // 2 - 6)

    def _rebuild(self, query):
        selected = self.query_one("#choices", OptionList)
        selected.clear_options()
        ranked = [(match_score(query, choice.title, " ".join(part for part in (choice.category, choice.hint, choice.keywords) if part)), choice) for choice in self.choices]
        choices = [choice for score, choice in (sorted(ranked, key=lambda pair: -pair[0]) if query else ranked) if score > 0]
        category, first = None, None
        for choice in choices:
            if choice.category and choice.category != category and not query:
                heading = ("\n" if category is not None else "") + choice.category
                selected.add_option(Option(align_text(Text(heading, style=f"bold {self.app.palette['category']}")), disabled=True))
                category = choice.category
            label = Text(("● " if choice.key == self.current else "  ") + display_text(choice.title), no_wrap=True, overflow="ellipsis")
            if choice.hint:
                label.append("  " + choice.hint)
            selected.add_option(Option(label, id=choice.key))
            if first is None:
                first = selected.option_count - 1
        selected.highlighted = first
        self.query_one("#no-results").display = not bool(choices)
        selected.display = bool(choices)

    @on(Input.Changed, "#choice-search")
    def search(self, event: Input.Changed):
        self._rebuild(event.value)

    @on(Input.Submitted, "#choice-search")
    def submit(self):
        self.query_one("#choices", OptionList).action_select()

    @on(OptionList.OptionSelected, "#choices")
    def choose(self, event: OptionList.OptionSelected):
        self.dismiss(event.option.id or "")

    def action_previous(self):
        self.query_one("#choices", OptionList).action_cursor_up()

    def action_next(self):
        self.query_one("#choices", OptionList).action_cursor_down()

    def action_page(self, count):
        for _ in range(abs(count)):
            self.action_next() if count > 0 else self.action_previous()


class FormatModal(ChoiceModal):
    def __init__(self):
        super().__init__(t("format_title"), [
            Choice("video+audio", t("video_audio"), t("cat_download"), t("best_mp4"), "video audio"),
            Choice("video_only", t("video_only"), t("cat_download"), t("no_audio"), "video only"),
            Choice("audio_only", t("audio_only"), t("cat_download"), "m4a", "audio only"),
        ], current="video+audio")


class CookieModal(ChoiceModal):
    def __init__(self):
        super().__init__(t("session_title"), [
            Choice("manual", t("paste_sessionid"), t("cat_auth"), keywords="sessionid"),
            Choice("auto", t("login_account"), t("cat_auth"), keywords="login account"),
        ])


class SaveDirModal(OpenCodeDialog):
    def __init__(self, current):
        super().__init__()
        self.current = current

    def compose(self):
        with Vertical(classes="dialog"):
            yield from self.header(t("save_dir_title"))
            yield Static(t("save_dir_help"), classes="dialog-description")
            yield AlignInput(value=self.current, placeholder=t("save_dir_placeholder"), id="save-dir-input", select_on_focus=False)
            yield Static(t("enter_save"), classes="dialog-hint")

    def on_mount(self):
        super().on_mount()
        field = self.query_one("#save-dir-input", Input)
        field.focus()
        field.cursor_position = len(field.value)

    @on(Input.Submitted, "#save-dir-input")
    def submit_input(self, event: Input.Submitted):
        value = event.value.strip().strip('"')
        if value:
            self.dismiss(value)


class SessionIdModal(OpenCodeDialog):
    def compose(self):
        with Vertical(classes="dialog"):
            yield from self.header(t("sessionid_title"))
            yield Static(t("sessionid_help"), classes="dialog-description")
            yield AlignInput(placeholder=t("sessionid_placeholder"), password=True, id="sid-input")
            yield Static(t("enter_save"), classes="dialog-hint")

    def on_mount(self):
        super().on_mount()
        self.query_one("#sid-input", Input).focus()

    @on(Input.Submitted, "#sid-input")
    def submit_input(self, event: Input.Submitted):
        value = event.value.strip()
        if value:
            self.dismiss(value)


class InfoModal(OpenCodeDialog):
    def __init__(self, title, body):
        super().__init__()
        self.dialog_title, self.body = title, body

    def compose(self):
        with Vertical(classes="dialog"):
            yield from self.header(self.dialog_title)
            with VerticalScroll(classes="dialog-body"):
                yield Static(align_text(self.body) if isinstance(self.body, (str, Text)) else self.body, markup=False)


class Toast(Static):
    def __init__(self):
        super().__init__(id="toast", markup=False)
        self.remaining, self.started, self.timer = 0.0, 0.0, None
        self.severity = "info"

    def show_message(self, title, message, severity):
        self.severity = severity
        if self.timer:
            self.timer.stop()
        self.styles.border = ("solid", self.app.palette[severity])
        self.update(align_text(Text.assemble((display_text(title) + "\n", "bold"), display_text(message))))
        self.display = True
        self.remaining = 5.0
        self._resume()

    def _resume(self):
        self.started = time.monotonic()
        self.timer = self.set_timer(max(.01, self.remaining), self.hide)

    def hide(self):
        self.display = False
        fit = getattr(self.app, "_fit", None)
        if callable(fit) and self.app.is_mounted:
            fit()

    def on_enter(self):
        if self.display and self.timer:
            self.timer.stop()
            self.remaining = max(.01, self.remaining - (time.monotonic() - self.started))

    def on_leave(self):
        if self.display:
            self._resume()

    def on_click(self):
        self.hide()
