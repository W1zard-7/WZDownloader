"""Build and check standard Windows ZIPs from the current Compose image."""
import hashlib
from importlib.metadata import distribution
import json
from pathlib import Path
import re
import sys
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile

from PyInstaller.archive.readers import CArchiveReader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime_components import FFMPEG_SHA256, QJS_SHA256  # noqa: E402

DIST = ROOT / "dist"
BASE = ROOT / "compose-ui/build/compose/binaries/main/app/WZDownloader"
EXT = ROOT / "extension"


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(chunk)
    return h.hexdigest()


def checksum(path):
    with path.open("rb") as f:
        return digest(f)


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def entries(folder):
    result = {}
    for path in folder.rglob("*"):
        require(not path.is_symlink(), f"Unexpected symbolic link: {path}")
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = path
    return result


def package_license(package):
    dist = distribution(package)
    return Path(dist.locate_file(next(item for item in dist.files if item.name == "LICENSE")))


def validate(version, desktop, extension):
    cfg = desktop["app/WZDownloader.cfg"].read_text("utf-8")
    require("WZDownloader.exe" in desktop and f"java-options=-Djpackage.app-version={version}" in cfg.splitlines(),
            "Version mismatch in Windows launcher")
    require(f"wzdownloader-compose-{version}-" in cfg and "wz-icons-" in cfg, "Missing versioned UI or icons")
    for line in cfg.splitlines():
        if line.startswith("app.classpath=$APPDIR\\"):
            name = line.split("\\", 1)[1].replace("\\", "/")
            require("app/" + name in desktop, f"Missing runtime library: {name}")
    require(not any("material-icons-extended" in n or p.name.lower() == "node.exe"
                    for n, p in desktop.items()), "Unexpected complete icon library or Node.js in image")
    media = [p for p in desktop.values() if p.name.lower().startswith("ffmpeg") and p.suffix == ".exe"]
    require(media == [BASE / "app/resources/media/ffmpeg.exe"] and checksum(media[0]) == FFMPEG_SHA256,
            "Expected one full FFmpeg build in app/resources/media")
    core = desktop["app/resources/wzcore.exe"]
    require(checksum(core) == checksum(DIST / "wzcore.exe"), "Stale desktop core. Rebuild createDistributable.")
    archive = CArchiveReader(str(core))
    names = {name.replace("\\", "/"): name for name in archive.toc}
    require(not any(re.search(r"(^|/)(?:node|ffmpeg[^/]*)\.exe$", n, re.I) for n in names),
            "Unexpected bundled Node.js or duplicate FFmpeg in the core")
    require(checksum(desktop["app/resources/bin/quickjs/qjs.exe"]) == QJS_SHA256,
            "Invalid packaged QuickJS-NG")
    require(checksum(desktop["app/resources/bin/aria2c.exe"]) == checksum(ROOT / "bin/aria2c.exe"),
            "Stale aria2 executable")
    require("bin/quickjs/qjs.exe" not in names and "bin/aria2c.exe" not in names,
            "Unexpected duplicate runtime tools in the core")
    require({n for n in names if n.startswith("extension/")} == {"extension/" + n for n in extension},
            "Core and standalone extension file lists differ")
    for name, path in extension.items():
        require(archive.extract(names["extension/" + name]) == path.read_bytes(), f"Stale extension file: {name}")
    require(re.search(r"^// @version\s+" + re.escape(version) + r"\s*$",
                      extension["wzdownloader.user.js"].read_text("utf-8"), re.M), "Userscript version mismatch")


def build_zip(target, paths):
    with ZipFile(target, "x", compression=ZIP_DEFLATED, compresslevel=9) as out:
        for name, path in sorted(paths.items()):
            out.write(path, name)
    with ZipFile(target) as saved:
        require(saved.namelist() == sorted(paths), "ZIP file list mismatch")
        for name, path in paths.items():
            with saved.open(name) as f:
                require(digest(f) == checksum(path), f"ZIP integrity check failed: {name}")
    sha = checksum(target)
    target.with_suffix(".sha256").write_text(f"{sha}  {target.name}\n", "ascii")
    print(f"{target.name}  {target.stat().st_size:,} bytes  SHA256 {sha}", flush=True)


def main():
    if len(sys.argv) != 1:
        raise SystemExit("Usage: python tools/package_windows.py")
    version = json.loads((EXT / "manifest.json").read_text("utf-8"))["version"]
    require(re.fullmatch(r"\d+\.\d+\.\d+", version), "Invalid application version")
    desktop, extension = entries(BASE), entries(EXT)
    validate(version, desktop, extension)
    notes = f"RELEASE_NOTES_v{version}.md"
    desktop.update({
        notes: ROOT / "docs" / notes,
        "licenses/WZDownloader.txt": ROOT / "LICENSE",
        "licenses/aria2.txt": ROOT / "bin/COPYING.aria2.txt",
        "licenses/QuickJS-NG.txt": ROOT / "bin/quickjs/LICENSE",
        "licenses/yt-dlp-ejs.txt": package_license("yt-dlp-ejs"),
        "licenses/imageio-ffmpeg.txt": package_license("imageio-ffmpeg"),
    })
    with tempfile.TemporaryDirectory(dir=DIST) as folder:
        tmp = Path(folder)
        build_zip(tmp / f"WZDownloader_Pro_v{version}.zip", extension)
        build_zip(tmp / f"WZDownloader_v{version}_Windows_x64.zip",
                  {"WZDownloader/" + name: path for name, path in desktop.items()})
        for artifact in sorted(tmp.iterdir()):
            if artifact.is_file():
                artifact.replace(DIST / artifact.name)


if __name__ == "__main__":
    main()
