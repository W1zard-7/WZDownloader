"""YouTube-specific yt-dlp options and bounded media URL refresh."""

import os
import re
import shutil
import sys
import time
from urllib.parse import urlsplit


def is_youtube(url):
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d)
               for d in ("youtube.com", "youtube-nocookie.com", "youtu.be"))


def js_runtimes():
    if getattr(sys, "frozen", False):
        # Never look in the user's downloads or working directory for an executable.
        node = os.path.join(sys._MEIPASS, "node", "node.exe")
        return {"node": {"path": node}} if os.path.isfile(node) else {}
    return {name: {"path": path} for name in ("node", "deno")
            if (path := shutil.which(name))}


class YouTubeLogger:
    """Keep actionable categories, never the raw URLs, headers or cookies."""

    def __init__(self):
        self.reason = ""

    def debug(self, msg):
        pass

    info = debug

    def warning(self, msg):
        text = str(msg).lower()
        if "javascript runtime" in text or "challenge solving failed" in text or "solver scripts" in text:
            self.reason = "JavaScript 解析异常，请检查设置中的 Node.js 和 EJS 版本。"
        elif not self.reason and ("po token" in text or "sign in" in text):
            self.reason = "部分格式需要额外验证，请确认当前账号有权播放。"

    error = warning


def download_youtube(task, extract, check_abort):
    """Allow one caption fallback and one media URL refresh, each independent and bounded."""
    refreshed = False
    task.pop("subtitle_warning", None)
    while True:
        check_abort()
        logger = YouTubeLogger()
        options = {"logger": logger, "skip_unavailable_fragments": False}
        if refreshed:
            options["cachedir"] = False
        if task.get("subtitle_warning"):
            options.update(writesubtitles=False, writeautomaticsub=False, subtitleslangs=[])
        try:
            return extract(options)
        except Exception as exc:
            check_abort()
            message = str(exc)
            # yt-dlp fetches optional captions before it starts the media transfer.
            # Never retry the throttled caption endpoint or suppress a media 429.
            if (not task.get("subtitle_warning") and task.get("choice", "").startswith("v:")
                    and re.search(r"Unable to download video subtitles\b[^\n]*\bHTTP(?: Error)?\s+429\b", message, re.I)):
                task.update(subtitle_warning="YouTube 字幕限流（HTTP 429），本次已跳过字幕",
                            phase="字幕被限流，继续下载视频", speed=0, eta=None)
                continue
            if not re.search(r"\bHTTP(?: Error)?\s+403\b", message, re.I):
                raise
            media_error = re.search(r"video data|audio data|fragment|media data", message, re.I)
            if refreshed or not media_error:
                reason = logger.reason or "请确认原视频可播放，并保持网络和代理节点稳定。"
                where = "重新解析后仍无法获取媒体" if refreshed else "请求被拒绝"
                raise RuntimeError(f"YouTube HTTP 403 · {where}。{reason}") from exc
            refreshed = True
            task.update(status="downloading", phase="重新解析 YouTube 下载地址", speed=0, eta=None)
            # Allow a pending pause/cancel to interrupt the delay before a new request.
            for _ in range(10):
                time.sleep(0.1)
                check_abort()
