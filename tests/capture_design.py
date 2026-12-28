"""Capture synthetic, credential-free UI states using the real Textual renderer."""
import asyncio
import json
import os
import sys
from pathlib import Path

os.environ.pop("NO_COLOR", None)
os.environ["TERM"] = "xterm-256color"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from unittest.mock import patch
from mediadhob.tui import MediadhobApp
from mediadhob.ui import FormatModal, SessionIdModal

PREVIEW = {
    "title": "Sample preview",
    "uploader": "Example channel",
    "duration_label": "1:02",
    "platform": "youtube",
}


async def main():
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "design-previews").resolve()
    output.mkdir(parents=True, exist_ok=True)
    for mode in ("dark", "light"):
        for width in (100, 40):
            app = MediadhobApp(save_dir="downloads", theme=mode)
            async with app.run_test(size=(width, 32)) as pilot:
                await pilot.pause()
                def capture(name):
                    (output / f"{name}-{mode}-{width}.svg").write_text(app.export_screenshot(title="MEDIADHOB"), "utf-8")
                    root = app.screen_stack[0]
                    geometry = {node.id: {"region": list(node.region), "padding": list(node.styles.padding), "border": str(node.styles.border), "visible": node.visible, "display": node.display} for node in root.query("#workspace, #home, #banner, #prompt-row, #command-button, #toast")}
                    (output / f"{name}-{mode}-{width}.json").write_text(json.dumps(geometry, indent=2), "utf-8")
                capture("home")
                await pilot.press("ctrl+p")
                await pilot.pause()
                capture("commands")
                await pilot.press("escape")
                with patch("mediadhob.tui.fetch_preview", return_value=PREVIEW):
                    app._start_download("https://www.youtube.com/watch?v=sample")
                    for _ in range(50):
                        if isinstance(app.screen, FormatModal):
                            break
                        await pilot.pause(0.02)
                await pilot.pause()
                capture("formats")
                await pilot.press("escape")
                capture("preview")
                app.push_screen(SessionIdModal())
                await pilot.pause()
                capture("session")
                await pilot.press("escape")
                app._preview = PREVIEW
                app._busy = True
                app._update_progress({"status": "downloading", "downloaded_bytes": 12500000,
                                      "total_bytes": 25000000, "speed": 1200000, "eta": 10})
                await pilot.pause()
                capture("progress")
                app._busy = False
                app._set_activity("✗ Download failed · open history for details", "error")
                app._toast("Download failed", "Example: connection interrupted. Your URL is kept for retry.", "error")
                await pilot.pause()
                capture("error")
                app.query_one("#toast").hide()
                app._metadata = [{"title": "Example tutorial", "filename": "downloads/YouTube/Videos/example.mp4", "platform": "youtube", "download_type": "video+audio", "timestamp": "2026-10-22T10:00:00", "post_url": "https://youtu.be/example"},
                                 {"title": "Example audio", "filename": "downloads/YouTube/Videos/audio.m4a", "platform": "youtube", "download_type": "audio_only", "timestamp": "2026-10-22T09:00:00"}]
                app.downloads_count = len(app._metadata)
                app._set_activity("Ready")
                app.action_history()
                await pilot.pause()
                capture("history")
            print(f"Captured {mode} at {width} columns", flush=True)


if __name__ == "__main__":
    os.environ.pop("NO_COLOR", None)
    os.environ["TERM"] = "xterm-256color"
    os.environ["INSTA_USER"] = ""
    os.environ["INSTA_PASS"] = ""
    asyncio.run(main())
