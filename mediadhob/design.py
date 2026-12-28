"""OpenCode's pinned semantic tokens, adapted to Textual and Rich.

Source: anomalyco/opencode@f7577a1f65b465b35b0dcb30b23f22c14e3b5460.
The JSON documents are the output of OpenCode's original theme resolver.
"""

import json
from functools import lru_cache
from pathlib import Path

from rich.cells import cell_len
from rich.text import Text
from textual.theme import Theme

COMMIT = "f7577a1f65b465b35b0dcb30b23f22c14e3b5460"
SPINNER = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")


@lru_cache(maxsize=2)
def colors(mode: str = "dark") -> dict[str, str]:
    if mode not in ("dark", "light"):
        raise ValueError("Theme must be dark or light")
    doc = json.loads((Path(__file__).with_name("design") / f"opencode.{mode}.json").read_text("utf-8"))
    base, dialog = doc["base"], doc["dialog"]
    return {
        "bg": base["background"]["base"],
        "panel": base["background"]["raised"]["base"],
        # decrease(raised.base) shifts gray.700 to gray.600 in both modes.
        "prompt": base["hue"]["gray"]["600"],
        "raised": base["background"]["raised"]["high"],
        "text": base["text"]["base"], "muted": base["text"]["muted"],
        "faint": base["text"]["faint"], "border": base["border"]["base"],
        "scrollbar": base["scrollbar"]["base"],
        "accent": base["text"]["action"]["primary"]["selected"],
        "agent": base["hue"]["blue"]["200"],
        "category": dialog["hue"]["purple"]["200"],
        "focus": dialog["background"]["action"]["primary"]["focused"],
        "focus-text": dialog["text"]["action"]["primary"]["focused"],
        "dialog": dialog["background"]["base"],
        "success": base["text"]["feedback"]["success"]["base"],
        "error": base["text"]["feedback"]["error"]["base"],
        "warning": base["text"]["feedback"]["warning"]["base"],
        "info": base["text"]["feedback"]["info"]["base"],
    }


def textual_theme(mode: str) -> Theme:
    c = colors(mode)
    return Theme(name=f"opencode-{mode}", dark=mode == "dark",
                 primary=c["accent"], secondary=c["agent"], accent=c["accent"],
                 foreground=c["text"], background=c["bg"], surface=c["panel"],
                 panel=c["dialog"], success=c["success"], error=c["error"], warning=c["warning"],
                 variables={**{f"oc-{key}": value for key, value in c.items()},
                            "input-cursor-background": c["text"],
                            "input-cursor-foreground": c["prompt"],
                            "input-selection-background": c["focus"]})


# Fixed English wordmark. MEDIA stays muted and DHOB stays bright.
LETTERS = {
    "M": ("█▄ ▄█", "█ █ █", "█   █", "▀   ▀"),
    "E": ("█▀▀▀", "█▄▄ ", "█   ", "▀▀▀▀"),
    "D": ("█▀▀▄", "█  █", "█  █", "▀▀▀ "),
    "I": ("▀█▀", " █ ", " █ ", "▀▀▀"),
    "A": ("▄▀▀▄", "█▄▄█", "█  █", "▀  ▀"),
    "H": ("█  █", "█▄▄█", "█  █", "▀  ▀"),
    "O": ("▄▀▀▄", "█  █", "█  █", " ▀▀ "),
    "B": ("█▀▀▄", "█▄▄▀", "█  █", "▀▀▀ "),
}
_TAGLINE = "Media Downloader"


def _word_row(word: str, row: int) -> str:
    return " ".join(LETTERS[letter][row] for letter in word)


_FULL_WIDTH = cell_len(_word_row("MEDIA", 0) + " " + _word_row("DHOB", 0))
_COMPACT_WIDTH = cell_len("MEDIADHOB")


def _append_tagline(out: Text, width: int, color: str) -> None:
    rule = "─" * max(0, (width - cell_len(_TAGLINE) - 4) // 2)
    pad = max(0, width - cell_len(rule + "  " + _TAGLINE + "  " + rule))
    out.append("\n" + " " * (pad // 2))
    if rule:
        out.append(rule + "  ", style=color)
    out.append(_TAGLINE, style=color)
    if rule:
        out.append("  " + rule, style=color)


def wordmark(
    mode: str = "dark",
    compact: bool = False,
    lang: str | None = None,
    *,
    width: int | None = None,
) -> Text:
    """Render the fixed English wordmark. lang is accepted for compatibility."""
    del lang
    c = colors(mode)
    available = _FULL_WIDTH if width is None else max(1, width)
    out = Text(no_wrap=True, overflow="crop")

    if available < _COMPACT_WIDTH:
        out.append("MEDIADHOB", style=f"bold {c['text']}")
        return out

    if compact or available < _FULL_WIDTH:
        block = max(cell_len(_word_row("MEDIA", 0)), cell_len(_word_row("DHOB", 0)), cell_len(_TAGLINE))
        rows = [("MEDIA", row, c["muted"]) for row in range(4)] + [
            ("DHOB", row, f"bold {c['text']}") for row in range(4)
        ]
        for index, (word, row, style) in enumerate(rows):
            line = _word_row(word, row)
            pad = max(0, block - cell_len(line))
            out.append(" " * (pad // 2))
            out.append(line, style=style)
            if index != len(rows) - 1:
                out.append("\n")
        _append_tagline(out, block, c["muted"])
        return out

    for row in range(4):
        out.append(_word_row("MEDIA", row) + " ", style=c["muted"])
        out.append(_word_row("DHOB", row), style=f"bold {c['text']}")
        if row != 3:
            out.append("\n")
    _append_tagline(out, _FULL_WIDTH, c["border"])
    return out
