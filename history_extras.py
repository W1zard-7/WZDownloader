"""Explicit sidecar-only requests. Never download or modify a history item's media."""
import os
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from transfer_files import discard_stage, move_new, prepare_stage

COOLDOWN = 300
SUBS = {".srt", ".vtt", ".ass", ".lrc", ".ttml"}
COVERS = {".jpg", ".jpeg", ".png", ".webp", ".avif"}


def available(row):
    choice = row.get("choice") or ""
    if choice:
        media = choice.startswith(("v:", "a:"))
    else:
        media = bool(re.match(r"^(?:[248]K|\d+P|M4A|MP3|FLAC)$", row.get("label", ""), re.I))
    try:
        return bool(media and row.get("path") and urlsplit(row.get("url") or "").scheme in ("https", "http"))
    except ValueError:
        return False


def _cooldown(manager, row, seconds):
    with manager.lock:
        if row in manager.history:
            row["subtitle_retry_at"] = time.time() + seconds
            manager._save_history()


def _store(folder, stem, parts):
    """Reserve one suffix for the whole language set and never replace an existing sidecar."""
    for i in range(10000):
        prefix = stem if not i else f"{stem} ({i})"
        files = [(part, folder / (prefix + part.name[len("extra"):])) for part in parts]
        if any(os.path.lexists(out) for _, out in files):
            continue
        moved = []
        try:
            for part, out in files:
                move_new(part, out)
                moved.append((part, out))
            return [out.name for _, out in files]
        except OSError as exc:
            for part, out in reversed(moved):
                move_new(out, part)
            if not isinstance(exc, FileExistsError):
                raise
    raise ValueError("已有太多同名附件，请整理文件夹后重试")


def supplement(manager, hid, what, ffmpeg, logger):
    if what not in ("subtitle", "cover"):
        raise ValueError("请选择字幕或封面")
    subtitle = what == "subtitle"
    with manager.lock:
        row = next((h for h in manager.history if h.get("id") == hid), None)
        if not row or not available(row):
            raise ValueError("此记录没有可用的视频来源")
        if hid in manager.extra_jobs:
            raise ValueError("正在补下附件，请稍候")
        if subtitle:
            until = row.get("subtitle_retry_at") or 0
            if not until and "429" in (row.get("subtitle_warning") or ""):
                until = row.get("finished_at", 0) + COOLDOWN
            if time.time() < until:
                raise ValueError(f"字幕请求正在冷却，约 {max(1, int(until - time.time()))} 秒后可重试")
        manager.extra_jobs.add(hid)
    video = Path(row["path"])
    job = {"id": uuid.uuid4().hex, "out_dir": str(video.parent), "url": row["url"], "choice": what}
    try:
        if not video.is_file():
            raise ValueError("原文件或所在磁盘不可用")
        folder = Path(prepare_stage(job))
        opts = dict(noplaylist=True, skip_download=True, paths={"home": str(folder)}, outtmpl="extra.%(ext)s",
                    quiet=True, noprogress=True, no_warnings=True, logger=logger, windowsfilenames=True,
                    writethumbnail=not subtitle, writesubtitles=subtitle, writeautomaticsub=subtitle,
                    retries=0, fragment_retries=0, extractor_retries=0, ffmpeg_location=ffmpeg, socket_timeout=12)
        if subtitle:
            langs = [s.strip() for s in manager.settings.get("sub_langs", "").split(",") if s.strip()]
            opts.update(subtitleslangs=langs or ["zh-Hans", "zh-CN", "zh", "en"], subtitlesformat="srt/vtt/best",
                        postprocessors=[{"key": "FFmpegSubtitlesConvertor", "format": "srt"}])
        try:
            manager.run_ydl(row["url"], opts, lambda y: y.extract_info(row["url"], download=True))
        except Exception as exc:
            if subtitle and re.search(r"(?:\b429\b|too many requests)", str(exc), re.I):
                _cooldown(manager, row, COOLDOWN)
                raise RuntimeError("字幕服务限流，5 分钟后可重试。已保存的视频不受影响。") from exc
            raise
        allowed = SUBS if subtitle else COVERS
        parts = [p for p in folder.glob("extra.*") if p.suffix.lower() in allowed
                 and p.is_file() and not p.is_symlink() and p.stat().st_size > 0]
        if not parts:
            raise ValueError("没有找到所选语言的字幕" if subtitle else "没有可用的封面")
        with manager.publish_lock:
            with manager.lock:
                if row not in manager.history or manager.stopping:
                    raise ValueError("记录已移除或程序正在退出")
            if not video.is_file():
                raise ValueError("原文件或所在磁盘不可用")
            names = _store(video.parent, video.stem, parts)
        if subtitle:
            with manager.lock:
                prior = dict(row)
                row.pop("subtitle_warning", None)
                row.pop("subtitle_retry_at", None)
                try:
                    manager._save_history()
                except OSError:
                    row.update(prior)
                    return "字幕已保存，暂时无法更新历史记录。"
        return ("字幕" if subtitle else "封面") + "已保存到原文件旁边 · " + "、".join(names)
    finally:
        discard_stage(job)
        with manager.lock:
            manager.extra_jobs.discard(hid)
