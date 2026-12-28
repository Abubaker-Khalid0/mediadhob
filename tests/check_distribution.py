"""Reject missing assets and private/generated files in build artifacts."""

import fnmatch
import sys
import tarfile
import zipfile
from pathlib import Path, PurePosixPath


REQUIRED = {
    "mediadhob/design.py",
    "mediadhob/dailymotion.py",
    "mediadhob/ui.py",
    "mediadhob/design/opencode.dark.json",
    "mediadhob/design/opencode.light.json",
    "mediadhob/design/opencode.theme.json",
    "mediadhob/design/OPENCODE-LICENSE.txt",
    "mediadhob/tui.tcss",
    "mediadhob/fonts/Lato-Regular.ttf",
    "mediadhob/fonts/Lateef-SemiBold.ttf",
    "mediadhob/fonts/Lato-OFL.txt",
    "mediadhob/fonts/Lateef-OFL.txt",
}
PRIVATE_NAMES = ("cookies*", "ig_session*.json", "*.key", "*.pem", "*.log", "*.mp4", "*.srt")
PRIVATE_DIRS = {".git", ".venv", "downloaded_media", ".kiro", "__pycache__"}


def check(path: Path) -> None:
    if path.suffix == ".whl":
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    else:
        with tarfile.open(path, "r:gz") as archive:
            names = [name.partition("/")[2] for name in archive.getnames()]
        assert ".env.example" in names, "Source archive is missing .env.example"
    assert REQUIRED.issubset(names), f"Missing package assets: {REQUIRED - set(names)}"
    assert any(PurePosixPath(name).name == "LICENSE" for name in names), "Missing application license"
    for name in names:
        p = PurePosixPath(name)
        assert not PRIVATE_DIRS.intersection(p.parts), f"Private directory in package: {name}"
        assert not (p.name == ".env" or p.name.startswith(".env.") and p.name != ".env.example"), name
        assert not any(fnmatch.fnmatch(p.name, pat) for pat in PRIVATE_NAMES), name
    print(f"{path.name}: assets and licenses present; private/generated files excluded")


if __name__ == "__main__":
    dist = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
    artifacts = [*dist.glob("*.whl"), *dist.glob("*.tar.gz")]
    assert any(p.suffix == ".whl" for p in artifacts), "Build a wheel first"
    assert any(p.name.endswith(".tar.gz") for p in artifacts), "Build a source distribution first"
    for artifact in artifacts:
        check(artifact)
