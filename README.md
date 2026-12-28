# MEDIADHOB

A terminal media downloader for YouTube, Instagram, and Dailymotion, with a Textual interface.
Python 3.11 or newer is required.

The terminal interface now follows the **OpenCode default TUI design**: original
dark/light semantic colors, a centered 75-column composer, searchable command
dialogs, flat surfaces, keyboard navigation, and live download status. It stays a
Python application; Node.js and Bun are not required.

[Arabic design and usage guide](docs/OPENCODE-DESIGN.ar.md) ·
[Source attribution](mediadhob/design/SOURCE.md)

## Features

- Download YouTube videos, audio, or video without audio.
- Download Instagram videos using your own login session.
- Download Dailymotion videos, audio, or video without audio.
- Browse download history in the terminal interface.
- Keep Arabic titles and file names readable in preview, progress, and history.
- Change the save directory, download YouTube thumbnails, and browse history.

## Requirements

- Python **3.11+**, with `pip` and `venv`.
- [FFmpeg and ffprobe](https://ffmpeg.org/download.html) on `PATH` for merging
  and audio conversion.
- [Node.js 22+](https://nodejs.org/) or [Deno](https://deno.com/) on `PATH`.
  YouTube downloads need one of these JavaScript runtimes.
- Dailymotion downloads need `curl-cffi` so yt-dlp can impersonate a browser.
  The package installs that extra automatically.
- Internet access for downloads and Instagram authentication.

Check your installation with `python --version`, `ffmpeg -version`, and
`ffprobe -version` (`python3` may be the Python command on macOS/Linux).

## Install from this repository

Clone this repository or download and extract its source ZIP, then open a
terminal inside the project directory.

### Windows (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\mediadhob.exe
```

Alternatively, run `.\install.bat`. It creates a local virtual environment
and installs the project there without administrator access.

### macOS / Linux

```bash
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/mediadhob
```

Alternatively, run `bash Install.sh` (the filename is case-sensitive).
On Linux, install your distribution's Python venv package if `venv` is missing.

Activate the virtual environment to use the short commands below:

```powershell
# Windows PowerShell (direct .venv commands also work without activation)
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS / Linux
source .venv/bin/activate
```

## Usage

```bash
mediadhob
mediadhob --save-dir "path/to/downloads"
mediadhob --theme light
python -m mediadhob --help
```

In the Textual interface, paste a YouTube, Instagram, or Dailymotion URL and press Enter. The app reads the title,
duration, and uploader, then asks for a format with the arrow keys or search.
`/` or `Ctrl+P` opens Commands, `Ctrl+D` opens download history, and `Ctrl+N` returns
to the composer. `Esc` closes a dialog and restores focus; `Ctrl+C` quits when
no operation is running. Commands also contains theme switching, Instagram
session setup, save-directory changes, YouTube thumbnails, filters, and keyboard
help. History supports Enter to view the full title, path, source, format, and date.

The interface is in English. Arabic titles and file names stay readable in
preview, progress, and history.

Download history stays on `Ctrl+D`.
Live status shows a progress bar, downloaded size, speed, and remaining time when
the downloader reports them. Failed URLs stay in the input for retry. Operations
run one at a time so downloads and authentication cannot corrupt shared state.

Dailymotion links such as `https://www.dailymotion.com/video/xalfjry` and
`https://dai.ly/xalfjry` are supported.

Windows Terminal is suitable for the Unicode interface.

## Optional configuration

YouTube use does not require Instagram credentials or a `.env` file. To configure
Instagram or a default save path, copy `.env.example` to `.env` in the directory
**from which you launch the application**:

```powershell
# Windows
Copy-Item .env.example .env
```

```bash
# macOS / Linux
cp .env.example .env
```

Fill in only the values you need. Existing environment variables take precedence.

| Setting | Purpose |
| --- | --- |
| `INSTA_USER` | Your Instagram username; optional for manual session setup. |
| `INSTA_PASS` | Your Instagram password; optional for manual session setup. |
| `SAVE_PATH` | Download directory; defaults to `downloaded_media`. |
| `IG_PROXY` | Optional proxy URL for Instagram authentication. |

`--save-dir` overrides `SAVE_PATH`. Relative paths resolve from the launch
folder. Changing the save directory in the interface can persist the new path in
that folder's `.env`.

For manual Instagram setup, select **Commands → Instagram session**, then paste
your own browser's `sessionid`. This input is masked. Never share session IDs.
If Instagram requests two-factor authentication or account verification, use
manual session setup.
Instagram may reject automated logins; credentials do not guarantee access.

## Local files and privacy

The application creates these files as needed in the launch directory:

- `cookies.txt` and `ig_session.json`: sensitive Instagram session data.
- `media_downloader.log`: diagnostics that can contain URLs and local filenames.
- `downloaded_media/`: default downloads and `metadata.json` history.

These files, local environments, and common downloaded media formats are ignored
by Git. If you choose another save directory, keep its contents out of commits
as well. Session files are plaintext; see [SECURITY.md](SECURITY.md).

The source distribution and wheel contain no bundled credentials, login sessions,
or downloaded media. Use this project only for content you own or are authorized
to download and in accordance with the relevant service's terms.

## Development

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
python -m build
python tests/check_distribution.py dist
python tests/check_local_download.py
```

Tests are offline and use synthetic data. See [CONTRIBUTING.md](CONTRIBUTING.md)
for contribution guidance.

`check_local_download.py` is an optional integration check requiring FFmpeg and
ffprobe. It generates a one-second test clip, serves it only on `127.0.0.1`, and
exercises format selection, the actual yt-dlp engine, audio conversion, history,
and the interface's completion state. It does not contact YouTube, Instagram, or Dailymotion.

Download compatibility also depends on upstream services; update the installed
downloader when needed:

```bash
python -m pip install --upgrade "yt-dlp[default,curl-cffi]"
```

## License

Application code: [MIT](LICENSE), by Abubaker Khalid.
Bundled fonts: SIL Open Font License 1.1; see
[third-party notices](THIRD_PARTY_NOTICES.md).
