"""Source matching, output sizing and batch presets. No network requests."""
import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from media_lists import bili_video, youtube_video_id
from youtube_support import is_youtube


def source(url):
    """Ignore tracking and playlist context only on known, stable video pages."""
    try:
        if is_youtube(url) and (video := youtube_video_id(url)):
            return ("youtube", video)
        if match := bili_video(url):
            page = (parse_qs(urlsplit(url).query).get("p") or ["1"])[0]
            if page.isdigit():
                return ("bilibili", match[1], max(1, int(page)))
        parsed = urlsplit(url)
        if parsed.hostname in ("x.com", "www.x.com", "twitter.com", "www.twitter.com"):
            post = re.fullmatch(r"/[^/]+/status/(\d+)/?", parsed.path)
            if post:
                return ("x", post[1])
    except (ValueError, TypeError):
        pass
    return ("raw", url)


def failed_title(url):
    """Keep watch IDs and episode numbers visible without query strings or credentials."""
    key = source(url)
    if key[0] == "youtube":
        return f"YouTube · {key[1]}"
    if key[0] == "bilibili":
        return f"B站 · {key[1]} · P{key[2]}"
    try:
        parsed = urlsplit(url)
        if parsed.scheme in ("magnet", "thunder"):
            return "磁力链接" if parsed.scheme == "magnet" else "迅雷链接"
        return ((parsed.hostname or "") + parsed.path)[:120] or "批量链接"
    except (TypeError, ValueError):
        return "批量链接"


def identity(row):
    return (source(row.get("source_url") or row.get("url") or ""), row.get("choice"),
            tuple(row.get("clip") or []), bool(row.get("transcode")), tuple(row.get("select_files") or []))


def duplicate(manager, candidate):
    if candidate["choice"] == "img:all":
        return None
    key = identity(candidate)
    with manager.lock:
        rows = [dict(row) for row in reversed(manager.tasks) if row.get("choice") == candidate["choice"]]
        rows.extend(dict(row) for row in manager.history if row.get("choice") == candidate["choice"])
    for row in rows:
        if identity(row) != key:
            continue
        path = row.get("path", "")
        if path and not os.path.exists(path):
            continue
        return dict(id=row["id"], title=row.get("title", ""), status=row.get("status") or "done",
                    path=path, location=path or row.get("out_dir", ""))
    return None


def select_option(options, preset, audio_format):
    if not options:
        return None
    if preset == "audio" or preset.startswith("a:"):
        fmt = preset[2:] if preset.startswith("a:") else audio_format or "mp3"
        audio = [o for o in options if str(o.get("value", "")).startswith("a:")]
        return next((o for o in audio if o.get("value") == "a:" + fmt), audio[0] if audio else None)
    if preset.isdigit() and 0 < int(preset) <= 16384:
        videos = []
        for option in options:
            match = re.match(r"^v:(\d+)(?:_|$)", str(option.get("value") or ""))
            if match:
                videos.append((int(match[1]), option))
        if videos:
            eligible = [v for v in videos if v[0] <= int(preset)]
            return (max(eligible, key=lambda v: v[0]) if eligible else min(videos, key=lambda v: v[0]))[1]
    return options[0]


def estimate(size, choice, transcode=False, clip=False):
    size = max(0, int(size or 0))
    # During muxing, input streams and the final file can coexist. A conversion also
    # needs an output file of its own. Encoded sizes are only estimates.
    factor = 2 if choice.startswith(("v:", "a:")) else 1
    if transcode or clip:
        factor += 1
    return size * factor


def _volume(folder):
    return os.path.normcase(os.path.splitdrive(os.path.abspath(folder))[0])


def storage(manager, folder, size, choice, transcode=False, clip=False, *, task_id="", done=0, explicit=False):
    """Reserve space for preceding jobs. Never perform disk checks with the queue locked."""
    folder = folder or manager.settings["save_dir"]
    base = Path(folder)
    if not base.is_absolute():
        raise ValueError("请指定有效的下载目录")
    needed = estimate(size, choice, transcode, clip)
    volume = _volume(folder)
    reserved = 0
    with manager.lock:
        for row in manager.tasks:
            if task_id and row["id"] == task_id:
                break
            if row.get("status") not in ("queued", "processing", "downloading") or not row.get("out_dir"):
                continue
            if _volume(row["out_dir"]) == volume:
                amount = row.get("estimate_size") or row.get("total") or 0
                reserved += max(0, estimate(amount, row.get("choice", ""), row.get("transcode"), row.get("clip"))
                                - int(row.get("downloaded") or 0))
    while not explicit and not base.exists() and base.parent != base:
        base = base.parent
    if not base.is_dir():
        raise ValueError("保存目录不可用，请检查磁盘或选择其他目录")
    try:
        free = shutil.disk_usage(base).free
    except OSError as exc:
        raise ValueError("读取剩余空间失败，请检查磁盘或切换目录") from exc
    remaining = max(0, needed - int(done or 0))
    insufficient = free == 0 or (remaining > 0 and remaining + reserved > free)
    return dict(ok=True, free=free, required=remaining, reserved=reserved, insufficient=insufficient,
                unknown=not bool(needed))


def require_storage(*args, **kwargs):
    result = storage(*args, **kwargs)
    if result["insufficient"]:
        need = (result["required"] + result["reserved"]) / 1048576
        free = result["free"] / 1048576
        raise ValueError(f"磁盘空间不足，含队列与临时文件预计需 {need:.1f} MB，剩余 {free:.1f} MB。请换目录或减少选集。")
    return result


def error_stage(task, exc):
    text = str(exc).lower()
    if task.get("pending_history") or isinstance(exc, (PermissionError, FileNotFoundError)) or (
            getattr(exc, "errno", None) in (13, 28, 30) or
            any(k in text for k in ("disk full", "space left", "磁盘", "目录", "写入", "保存失败"))):
        return "磁盘"
    if task.get("choice") == "retry:parse":
        return "解析"
    if "subtitle" in text or "字幕" in text:
        return "字幕"
    if task.get("status") == "processing" or "ffmpeg" in text:
        return "后处理"
    return "传输"


def clean_favorites(values):
    result, seen = [], set()
    if isinstance(values, list):
        for value in values:
            if not isinstance(value, str) or not os.path.isabs(value) or "\x00" in value:
                continue
            path = os.path.normpath(value)
            key = os.path.normcase(path)
            if key not in seen:
                result.append(path)
                seen.add(key)
    return result
