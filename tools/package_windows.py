"""Build and check standard Windows ZIPs from the current Compose image."""
import argparse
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
from engine import tool_store
from engine import release_files as release  # noqa: E402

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


def build_components(folder, version, desktop):
    folder.mkdir()
    groups = {}
    for key in release.LABELS:
        files = {n: p for n, p in desktop.items() if release.component(n) == key}
        part = folder / release.archive_name(version, key)
        build_zip(part, files)
        groups[key] = {
            "size": part.stat().st_size, "sha256": checksum(part),
            "files": {n: {"size": p.stat().st_size, "sha256": checksum(p)} for n, p in files.items()},
        }
        if key in tool_store.TOOLS:
            groups[key]["standalone"] = tool_store.metadata(key)
            require(tool_store.compatible(key, groups[key]), f"Unexpected tool contents: {key}")
    manifest = {"version": version, "schema": 1, "platform": release.PLATFORM, "components": groups}
    index = folder / release.index_name(version)
    index.write_text(json.dumps(manifest, sort_keys=True, indent=2), encoding="utf-8", newline="\n")
    release.parse_index(index.read_bytes(), version)
    index.with_suffix(".sha256").write_text(f"{checksum(index)}  {index.name}\n", "ascii")
    return index, groups


def build_patch(folder, version, previous, desktop, index, groups):
    require(release.VERSION.fullmatch(previous) and tuple(map(int, previous.split("."))) <
            tuple(map(int, version.split("."))), "Invalid previous version")
    base = DIST / f"WZDownloader_v{previous}"
    cfg = (base / "app/WZDownloader.cfg").read_text("utf-8").splitlines()
    require(f"java-options=-Djpackage.app-version={previous}" in cfg, "Unexpected base version")
    metadata = folder / "base.txt"
    metadata.write_text(previous, encoding="ascii")
    files = {"WZUpgrade.exe": desktop[release.CORE], index.name: index, "base.txt": metadata}
    for group in groups.values():
        for name, info in group["files"].items():
            if name != release.CORE and not release.matches(base, name, info):
                files["files/" + name] = desktop[name]
    build_zip(folder / f"WZDownloader_v{previous}_to_v{version}_Update.zip", files)
    metadata.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", help="Also build an offline patch from dist/WZDownloader_vVERSION")
    args = parser.parse_args()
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
        parts = tmp / "components"
        index, groups = build_components(parts, version, desktop)
        if args.previous:
            build_patch(tmp, version, args.previous, desktop, index, groups)
        component_dir = DIST / "components" / f"v{version}"
        component_dir.mkdir(parents=True, exist_ok=True)
        for artifact in sorted(parts.iterdir()):
            artifact.replace(component_dir / artifact.name)
        for artifact in sorted(tmp.iterdir()):
            if artifact.is_file():
                artifact.replace(DIST / artifact.name)


if __name__ == "__main__":
    main()
