"""Per-transfer staging, no-clobber publishing and validation of resumable HTTP media."""
import hashlib
import json
import os
import re
import stat
import time
import uuid
from pathlib import Path


def _identity(task):
    fields = [task.get(k) for k in ("id", "url", "choice", "filename", "clip", "transcode")]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False).encode()).hexdigest()


def _stage(task):
    key = task.get("stage_key") or ""
    if not re.fullmatch(r"[0-9a-f]{32}", key):
        return None
    return Path(task["out_dir"]) / (".wz-" + key)


def redirected(path):
    # Path.is_junction() was added in 3.12. The source build supports Python 3.10.
    try:
        attrs = path.lstat()
    except OSError:
        return True
    return stat.S_ISLNK(attrs.st_mode) or bool(getattr(attrs, "st_file_attributes", 0) &
                                                stat.FILE_ATTRIBUTE_REPARSE_POINT)


def owned_stage(task):
    path = _stage(task)
    if path is None or redirected(path):
        return None
    try:
        if not (path / ".owner").is_symlink() and (path / ".owner").read_text("ascii") == _identity(task):
            return path
    except (OSError, UnicodeError):
        pass
    return None


def prepare_stage(task):
    stage = owned_stage(task)
    if not stage:
        if _stage(task) and _stage(task).exists():
            raise RuntimeError("下载临时目录与任务不匹配，已保留原文件。请另存一份。")
        task["stage_key"] = uuid.uuid4().hex
        stage = _stage(task)
        stage.mkdir()
        (stage / ".owner").write_text(_identity(task), encoding="ascii")
        task["files"] = []
    return str(stage)


def workdir(task):
    stage = _stage(task)
    return str(stage) if stage else task["out_dir"]


def discard_stage(task):
    """Only remove files from the job's private directory, never descend into subfolders."""
    stage = owned_stage(task)
    if not stage:
        return
    try:
        for item in stage.iterdir():
            if item.name != ".owner" and item.is_file():
                item.unlink()
        (stage / ".owner").unlink()
        stage.rmdir()
    except OSError:
        pass


def move_new(source, target):
    # Windows rename fails if a destination appears between allocation and commit.
    if os.name == "nt":
        source.rename(target)
    else:
        os.link(source, target)
        source.unlink()


def publish(task, path):
    """Commit same-volume, moving the main file last. Give all sidecars the same suffix."""
    stage = owned_stage(task)
    main = Path(path)
    if not stage or main.name.lower() == ".owner" or main.is_symlink() or main.resolve().parent != stage.resolve():
        raise RuntimeError("输出文件不在本任务的临时目录，已中止保存。")
    if not main.is_file() or main.stat().st_size <= 0:
        raise RuntimeError("下载内容为空，已保留临时文件供重试。")
    root = Path(task["out_dir"])
    sidecars = [p for p in stage.iterdir() if p.is_file() and p != main and not p.is_symlink()
                and p.suffix.lower() in (".srt", ".ass", ".vtt", ".lrc", ".jpg", ".jpeg", ".png", ".webp", ".avif")
                and p.name != ".owner" and p.stat().st_size > 0]
    # A clip/transcode can change the main filename after subtitles have been fetched.
    original = Path(task["_original_path"]) if task.get("_original_path") else None
    if original == main:
        original = None
    if original and (redirected(original) or not original.is_file() or original.stat().st_size <= 0
                     or original.resolve().parent != stage.resolve()):
        raise RuntimeError("找不到本次转码的原片，已保留临时文件。")
    source_stem = original.stem if original else main.stem
    for n in range(10000):
        base = main.stem if not n else f"{main.stem} ({n})"
        target = root / (base + main.suffix)
        pairs = []
        for item in sidecars:
            suffix = next((item.name[len(stem):] for stem in (main.stem, source_stem)
                           if item.name.startswith(stem + ".")), item.suffix)
            pairs.append((item, root / (base + suffix)))
        if original:
            suffix = "" if not n else f" ({n})"
            original_target = root / (original.stem + suffix + original.suffix)
            pairs.append((original, original_target))
        pairs.append((main, target))
        if len({p for _, p in pairs}) < len(pairs):
            raise RuntimeError("附加文件重名，请检查临时目录。")
        if any(dst.exists() or dst.is_symlink() or Path(str(dst) + ".aria2").exists()
               or Path(str(dst) + ".part").exists() for _, dst in pairs):
            continue
        moved = []
        try:
            for src, dst in pairs:
                move_new(src, dst)
                moved.append((src, dst))
        except OSError as exc:
            for src, dst in reversed(moved):
                move_new(dst, src)
            if isinstance(exc, FileExistsError):
                continue
            raise
        if original:
            task["_saved_source"] = str(original_target)
        return str(target)
    raise RuntimeError("同名文件过多，请另选文件名。")


class InvalidRange(ValueError):
    pass


def receive_media(response, part, offset, consume, progress, check):
    """Validate each HTTP segment, including a 206 without a Content-Length."""
    status = getattr(response, "status", 200)
    if status not in (200, 206):
        raise ValueError(f"媒体服务器返回 HTTP {status}")
    headers = response.headers
    kind = (headers.get("Content-Type") or "").lower().split(";", 1)[0].strip()
    if kind in {"text/html", "application/xhtml+xml", "application/json", "text/plain", "application/xml"}:
        raise ValueError("服务器返回的内容不是媒体文件，请检查链接是否已过期。")
    length = headers.get("Content-Length")
    size = int(length) if length is not None else None
    if status == 206:
        match = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+)", headers.get("Content-Range", "").strip(), re.I)
        if not match:
            raise InvalidRange("服务器没有返回有效的续传范围。")
        start, end, total = map(int, match.groups())
        if start != offset or end < start or end >= total or (size is not None and end-start+1 != size):
            raise InvalidRange("续传范围不匹配，已停止拼接。")
        size = end - start + 1
    else:
        offset, total = 0, size or 0
    start_time, received = time.monotonic(), 0
    check()
    chunk = response.read(65536)
    if not chunk:
        raise ValueError("媒体内容为空，请稍后重试。")
    if re.match(rb"(?:\xef\xbb\xbf)?\s*(?:<!doctype\s+html|<html\b|<head\b|<body\b)", chunk, re.I):
        raise ValueError("媒体服务器返回网页，请重新解析。")
    with open(part, "ab" if offset else "wb") as out:
        if out.tell() != offset:
            raise InvalidRange("本地断点已改变，无法继续拼接。")
        while chunk:
            check()
            consume(len(chunk))
            check()
            if size is not None and received + len(chunk) > size:
                raise InvalidRange("收到的数据超出媒体声明的长度。")
            out.write(chunk)
            received += len(chunk)
            speed = received / max(.001, time.monotonic() - start_time)
            progress(offset + received, total, speed)
            chunk = response.read(65536)
    if (size is not None and size != received) or (total and total != offset + received):
        raise ValueError(f"媒体传输不完整（已收 {offset+received} / {total} 字节），请重试。")
    check()
