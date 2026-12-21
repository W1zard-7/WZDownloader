"""YouTube-specific yt-dlp options and bounded media URL refresh."""

import re
import time
from urllib.parse import urlsplit

from runtime_components import RUNTIME_NAMES


def is_youtube(url):
    try:
        host = (urlsplit(url).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d)
               for d in ("youtube.com", "youtube-nocookie.com", "youtu.be"))


def _runtime_error(message):
    text = str(message).lower()
    return any(part in text for part in (
        "error running quickjs", "error running node process", "no supported javascript runtime",
        "javascript runtime not found", "javascript runtime is unavailable",
        "challenge solving failed", "error executing javascript", "quickjs execution failed",
    ))


class _RuntimeLog:
    """Forward yt-dlp messages while retaining only the fact of a JS failure."""
    def __init__(self, delegate):
        self.delegate = delegate
        self.failed = False

    def debug(self, msg):
        if self.delegate:
            self.delegate.debug(msg)

    def info(self, msg):
        if self.delegate:
            self.delegate.info(msg)

    def warning(self, msg):
        self.failed |= _runtime_error(msg)
        if self.delegate:
            self.delegate.warning(msg)

    def error(self, msg):
        self.failed |= _runtime_error(msg)
        if self.delegate:
            self.delegate.error(msg)


def with_runtime_fallback(runtimes, prefer_node, logger, invoke, notify, check_abort=None):
    # yt-dlp normally ranks Node above QuickJS. Pass only one provider per attempt.
    choices = [key for key in (("node", "quickjs") if prefer_node else ("quickjs", "node"))
               if key in runtimes]
    if not choices and "deno" in runtimes:
        choices = ["deno"]
    if not choices:
        raise RuntimeError("缺少可用的 YouTube 解析环境，请完整解压新版或安装 Node.js 22+。")
    for index, key in enumerate(choices):
        if check_abort:
            check_abort()
        log = _RuntimeLog(logger)
        try:
            return invoke({"js_runtimes": {key: runtimes[key]}, "no_warnings": False, "logger": log})
        except Exception as exc:
            if check_abort:
                check_abort()
            text = str(exc).lower()
            if re.search(r"\bhttp(?: error)?\s+\d{3}\b", text) or "subtitle" in text:
                raise
            failed = _runtime_error(text) or (log.failed and any(fragment in text for fragment in (
                "requested format is not available", "no video formats", "no formats found")))
            if not failed:
                raise
            if index + 1 == len(choices):
                hint = "请检查解析内核和 EJS。" if "node" in runtimes else "可安装 Node.js 22+ 后重试。"
                raise RuntimeError(f"{RUNTIME_NAMES[key]} 脚本解析失败，{hint}") from exc
            notify(f"{RUNTIME_NAMES[key]} 脚本解析失败，本次改用 {RUNTIME_NAMES[choices[index + 1]]}。", "info")


class YouTubeLogger:
    """Keep actionable categories, never the raw URLs, headers or cookies."""

    def __init__(self):
        self.reason = ""

    def debug(self, msg):
        pass

    info = debug

    def warning(self, msg):
        text = str(msg).lower()
        if _runtime_error(text) or "javascript runtime" in text or "solver scripts" in text:
            self.reason = "JavaScript 解析异常，请到「关于」检查运行环境和 EJS 版本。"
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
