"""Optional end-to-end check: Textual → yt-dlp → local HTTP media → FFmpeg → history.

Uses generated media and a loopback-only server. No external service or account.
Requires ffmpeg/ffprobe on PATH. Run from the repository root.
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mediadhob.tui import MediadhobApp
from textual.widgets import Input, OptionList


async def verify(folder, port):
    app = MediadhobApp(save_dir=str(folder / "downloads"))
    async with app.run_test(size=(100, 32)) as pilot:
        for fmt, name in (("video+audio", "video"), ("audio_only", "audio")):
            url = f"http://127.0.0.1:{port}/{name}.mp4"
            app.query_one("#url-input", Input).value = url
            # Only the host classifier is replaced; real format selection, worker,
            # downloader, hooks, yt-dlp, conversion and metadata persistence run.
            with patch("mediadhob.tui.platform_for", return_value="youtube"):
                await pilot.press("enter")
            options = None
            for _ in range(120):
                if getattr(app.screen, "query", None) and app.screen.query("#choices"):
                    candidate = app.screen.query_one("#choices", OptionList)
                    try:
                        candidate.get_option_index(fmt)
                        options = candidate
                        break
                    except Exception:
                        pass
                await asyncio.sleep(0.05)
            assert options is not None, f"format dialog did not become ready: {app._activity}"
            options.highlighted = options.get_option_index(fmt)
            await pilot.press("enter")
            await asyncio.wait_for(app.workers.wait_for_complete(), timeout=60)
            await pilot.pause()
            assert not app._busy, "Worker left the interface busy"
            assert app._status_severity == "success", app._activity
            assert app.query_one("#url-input", Input).value == "", "Completed URL was not cleared"
            record = app._metadata[-1]
            output = Path(record["filename"])
            assert output.is_file() and output.stat().st_size > 1000, record
            probe = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(output)], check=True, capture_output=True, text=True)
            types = {stream["codec_type"] for stream in json.loads(probe.stdout)["streams"]}
            assert types == ({"audio", "video"} if fmt == "video+audio" else {"audio"}), types
            print(f"PASS: UI -> real yt-dlp -> {fmt}; valid streams: {sorted(types)}", flush=True)
        assert app.downloads_count == 2
        history = json.loads((folder / "downloads" / "metadata.json").read_text("utf-8"))
        assert len(history) == 2
        app.action_history()
        await pilot.pause()
        assert app.query_one("#downloads-table").row_count == 2
        print("PASS: saved files, metadata, history refresh and input restoration", flush=True)


def main():
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        fixture = folder / "fixture.mp4"
        subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=160x90:r=12", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100", "-t", "1", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", str(fixture)], check=True, capture_output=True)
        payload = fixture.read_bytes()
        class Handler(BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(200)
                self.send_header("Content-Type", "video/mp4")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
            def do_GET(self):
                self.do_HEAD()
                self.wfile.write(payload)
            def log_message(self, *args):
                pass
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with patch.dict(os.environ, {"INSTA_USER": "", "INSTA_PASS": ""}):
                asyncio.run(verify(folder, server.server_port))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


if __name__ == "__main__":
    main()
