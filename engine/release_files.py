"""Portable Windows releases. Only publish a verified tree alongside the old installation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import tempfile
from zipfile import ZipFile

PLATFORM = "windows-x64"
VERSION = re.compile(r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}")
HASH = re.compile(r"[0-9a-f]{64}")
LABELS = {"desktop": "桌面程序", "engine": "下载内核和扩展", "libraries": "界面依赖",
          "java": "Java 运行环境", "quickjs": "QuickJS-NG", "aria2": "aria2", "media": "完整 FFmpeg"}
CORE = "app/resources/wzcore.exe"
REQUIRED = {"WZDownloader.exe", CORE, "app/WZDownloader.cfg", "runtime/lib/modules",
            "runtime/bin/server/jvm.dll", "app/resources/bin/aria2c.exe",
            "app/resources/bin/quickjs/qjs.exe", "app/resources/media/ffmpeg.exe"}
MAX_INDEX = 1024 * 1024
MAX_TOTAL = 768 * 1024 * 1024
BLOCK = 512 * 1024


class UpdateError(ValueError):
    """Safe message for the local desktop."""


class Cancelled(UpdateError):
    pass


def require(ok, message="更新清单格式不正确，请改用完整包。"):
    if not ok:
        raise UpdateError(message)


def index_name(version):
    return f"WZ-v{version}-components.json"


def archive_name(version, key):
    return f"WZ-v{version}-{key}.zip"


def component(name):
    if name.startswith("runtime/"):
        return "java"
    if name.startswith("app/resources/media/") or name == "licenses/imageio-ffmpeg.txt":
        return "media"
    if name == "app/resources/bin/aria2c.exe" or name == "licenses/aria2.txt":
        return "aria2"
    if name.startswith("app/resources/bin/quickjs/") or name == "licenses/QuickJS-NG.txt":
        return "quickjs"
    if name.startswith("app/resources/") or name == "licenses/yt-dlp-ejs.txt":
        return "engine"
    if name.startswith("app/") and not name.startswith(
            ("app/wzdownloader-compose-", "app/wz-icons-", "app/WZDownloader.cfg", "app/.jpackage.xml")):
        return "libraries"
    return "desktop"


def validate_entry(item):
    require(isinstance(item, dict) and type(item.get("size")) is int and 0 <= item["size"] <= MAX_TOTAL)
    require(isinstance(item.get("sha256"), str) and HASH.fullmatch(item["sha256"]))


def parse_index(data, expected):
    require(len(data) <= MAX_INDEX and VERSION.fullmatch(expected))
    obj = json.loads(data)
    require(isinstance(obj, dict) and obj.get("version") == expected and obj.get("schema") == 1
            and obj.get("platform") == PLATFORM)
    groups = obj.get("components")
    require(isinstance(groups, dict) and groups.keys() == LABELS.keys())
    names = set()
    seen = set()
    total = 0
    for key, group in groups.items():
        validate_entry(group)
        require(group["size"] and isinstance(group.get("files"), dict) and group["files"])
        for name, item in group["files"].items():
            require(isinstance(name, str) and len(name) < 240 and component(name) == key)
            require(name == "WZDownloader.exe" or name.startswith(("app/", "runtime/", "licenses/"))
                    or name == f"RELEASE_NOTES_v{expected}.md")
            for part in name.split("/"):
                require(re.fullmatch(r"[\w.+-]+", part, re.ASCII) and not part.endswith(".")
                        and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", part))
            require(name.lower() not in seen and len(seen) < 4096)
            seen.add(name.lower())
            names.add(name)
            validate_entry(item)
            total += item["size"]
    require(REQUIRED <= names and total <= MAX_TOTAL and sum(g["size"] for g in groups.values()) <= MAX_TOTAL)
    require(any(n.startswith(f"app/wzdownloader-compose-{expected}-") and n.endswith(".jar") for n in names))
    return groups


def check_cancel(stop):
    if stop and stop.is_set():
        raise Cancelled("已取消更新，原版仍可使用。")


def copy_checked(reader, info, dest=None, stop=None, progress=None):
    total = 0
    digest = hashlib.sha256()
    while True:
        check_cancel(stop)
        chunk = reader.read(BLOCK)
        if not chunk:
            break
        total += len(chunk)
        require(total <= info["size"], "收到的文件超出清单大小。")
        digest.update(chunk)
        if dest:
            dest.write(chunk)
        if progress:
            progress(len(chunk))
    require(total == info["size"] and digest.hexdigest() == info["sha256"],
            "文件与更新清单不匹配，请重试或下载完整包。")


def local_file(root, name):
    path = root
    for part in name.split("/"):
        path = path / part
        st = path.lstat()
        require(not stat.S_ISLNK(st.st_mode)
                and not getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                "检测到链接或重定向目录，无法复用该文件。")
    require(stat.S_ISREG(st.st_mode))
    return path


def matches(root, name, info, stop=None):
    try:
        path = local_file(root, name)
        if path.stat().st_size != info["size"]:
            return False
        with path.open("rb") as source:
            copy_checked(source, info, stop=stop)
        return True
    except Cancelled:
        raise
    except (UpdateError, OSError):
        return False


def changed_groups(root, groups, stop=None):
    return [key for key, group in groups.items()
            if not all(matches(root, n, item, stop) for n, item in group["files"].items())]


def unpack(archive, group, dest, stop):
    expected = group["files"]
    with ZipFile(archive) as z:
        require(sorted(z.namelist()) == sorted(expected), "组件文件清单不匹配。")
        for member in z.infolist():
            name = member.filename
            info = expected[name]
            require(member.file_size == info["size"] and not stat.S_ISLNK(member.external_attr >> 16))
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with z.open(member) as source, path.open("xb") as target:
                copy_checked(source, info, target, stop)


def install(root, version, groups, changed, download, *, stop=None, progress=None, local_source=None):
    """download(key, output_stream) must supply only the matching component archive."""
    root = root.resolve(strict=True)
    require(VERSION.fullmatch(version) and root.parent != root)
    target = root.parent / f"WZDownloader_v{version}"
    require(not target.exists(), "新版目录已存在，请查看同级文件夹。未覆盖任何文件。")
    need = sum(i["size"] for g in groups.values() for i in g["files"].values())
    need += max((groups[key]["size"] for key in changed), default=0) + 16 * 1024 * 1024
    require(shutil.disk_usage(root.parent).free >= need, "程序所在磁盘空间不足，请先腾出空间。")
    with tempfile.TemporaryDirectory(prefix=".wz-update-", dir=root.parent) as folder:
        stage = Path(folder) / "new"
        stage.mkdir()
        for key, group in groups.items():
            check_cancel(stop)
            if key in changed:
                if progress:
                    progress(key)
                with tempfile.TemporaryFile(dir=folder) as archive:
                    download(key, archive)
                    archive.seek(0)
                    copy_checked(archive, group, stop=stop)
                    archive.seek(0)
                    unpack(archive, group, stage, stop)
            else:
                for name, info in group["files"].items():
                    dest = stage / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    path = local_source(name) if local_source else local_file(root, name)
                    with path.open("rb") as src, dest.open("xb") as out:
                        copy_checked(src, info, out, stop)
        cfg = (stage / "app/WZDownloader.cfg").read_text("utf-8").splitlines()
        require(f"java-options=-Djpackage.app-version={version}" in cfg, "桌面程序版本与清单不一致。")
        for line in cfg:
            if line.startswith("app.classpath=$APPDIR\\"):
                jar = line.split("\\", 1)[1]
                require("/" not in jar and "\\" not in jar and (stage / "app" / jar).is_file(),
                        "新版界面缺少运行库，请使用完整包。")
        check_cancel(stop)
        # A single same-volume rename on Windows fails if the destination was created meanwhile.
        require(not target.exists(), "新版目录已存在。")
        stage.rename(target)
    return target
