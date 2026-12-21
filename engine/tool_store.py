"""Portable, versioned tools. Activate a verified copy on the next core start."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from functools import lru_cache

from . import release_files as files

# Contract 1 is restricted to the three command-line tools, never the JVM or desktop files.
TOOLS = {
    "aria2": ("app/resources/bin/aria2c.exe", "licenses/aria2.txt", "1.37.0"),
    "quickjs": ("app/resources/bin/quickjs/qjs.exe", "licenses/QuickJS-NG.txt", "0.18.0"),
    "media": ("app/resources/media/ffmpeg.exe", "licenses/imageio-ffmpeg.txt", "9.0.2"),
}


def metadata(key):
    return dict(api=1, version=TOOLS[key][2], edition="full")


def compatible(key, group):
    if key not in TOOLS or not isinstance(group, dict):
        return False
    info = group.get("standalone")
    return (isinstance(info, dict) and info.get("api") == 1 and info.get("edition") == "full"
            and isinstance(info.get("version"), str) and bool(files.VERSION.fullmatch(info["version"]))
            and isinstance(group.get("files"), dict) and set(group["files"]) == set(TOOLS[key][:2]))


def folder(root, key):
    files.require(key in TOOLS)
    return root / "app/resources/tool-updates" / key


def selected(root, key):
    """Read the next-start pointer, rejecting invalid or incomplete tool copies."""
    try:
        directory = folder(root, key)
        pointer = files.local_file(root, (directory / "active.json").relative_to(root).as_posix())
        if pointer.stat().st_size > 16384:
            return None
        group = json.loads(pointer.read_bytes())
        if not compatible(key, group):
            return None
        files.validate_entry(group)
        for record in group["files"].values():
            files.validate_entry(record)
        sub = directory / group["sha256"]
        for name, item in group["files"].items():
            if not files.matches(root, (sub / name).relative_to(root).as_posix(), item):
                return None
        return group
    except (OSError, ValueError, TypeError, KeyError):
        return None


@lru_cache(maxsize=6)
def running(root, key):
    # A download in flight must keep its original file, even if a new tool is staged.
    active = selected(root, key)
    filename, _, version = TOOLS[key]
    if active:
        return (folder(root, key) / active["sha256"] / filename, active["standalone"]["version"],
                active["files"][filename]["sha256"])
    return root / filename, version, None


def stage(root, key, group, archive, stop):
    files.require(compatible(key, group), "该工具与当前版本不兼容。")
    files.validate_entry(group)
    directory = folder(root, key)
    files.require(directory.resolve() == directory, "工具目录不能是链接。")
    directory.mkdir(parents=True, exist_ok=True)
    archive.seek(0)
    files.copy_checked(archive, group, stop=stop)
    archive.seek(0)
    target = directory / group["sha256"]
    with tempfile.TemporaryDirectory(dir=directory) as tmp:
        data = Path(tmp) / "files"
        files.unpack(archive, group, data, stop)
        files.check_cancel(stop)
        if target.exists():
            files.require(all(files.matches(root, (target / n).relative_to(root).as_posix(), item, stop)
                              for n, item in group["files"].items()), "已缓存的工具不完整，请使用完整包。")
        else:
            data.rename(target)
        pointer = Path(tmp) / "active.json"
        pointer.write_text(json.dumps(group), encoding="utf-8")
        files.check_cancel(stop)
        os.replace(pointer, directory / "active.json")


def restore(root, key):
    directory = folder(root, key)
    files.require(directory.resolve() == directory and (root / TOOLS[key][0]).is_file(),
                  "原始组件或目录异常，请完整解压安装包。")
    (directory / "active.json").unlink(missing_ok=True)
