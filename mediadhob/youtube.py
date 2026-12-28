"""YouTube extraction options shared by preview, download, and captions."""

import shutil


def youtube_ydl_opts(**extra):
    """Enable an available JavaScript runtime so YouTube can serve media URLs."""
    opts = dict(extra)
    runtimes = {}
    if shutil.which("deno"):
        runtimes["deno"] = {}
    if shutil.which("node"):
        runtimes["node"] = {}
    if runtimes:
        opts["js_runtimes"] = runtimes
    return opts
