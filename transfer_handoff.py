"""Browser handoff: don't retire a paused browser job on a queue id alone."""
import re
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from transfer_files import owned_stage

PROTOCOL = 2
WAIT = 5.0
ACK_WAIT = 3.0


def check_bytes(task):
    """Require plausible contents, consistent length and real progress, not preallocation."""
    expected = task.get("_capture_size", 0)
    done = int(task.get("downloaded") or 0)
    total = int(task.get("total") or 0)
    if expected > 0 and total > 0 and expected != total:
        raise ValueError("文件大小与浏览器不符，已交回浏览器")
    if done < min(65536, expected if expected > 0 else (total or 65536)):
        return False
    stage = owned_stage(task)
    if not stage:
        return False
    for name in list(task.get("files") or []):
        path = Path(name)
        try:
            if path.parent != stage or path.is_symlink() or path.name == ".owner":
                continue
            with path.open("rb") as src:
                head = src.read(512)
        except OSError:
            continue
        if not head or not head.strip(b"\x00"):
            continue
        if re.match(rb"(?:\xef\xbb\xbf)?\s*(?:<!doctype\s+html|<html\b|<head\b|<body\b)", head, re.I):
            raise ValueError("服务器返回了网页，已交回浏览器")
        return True
    return False


def begin(manager, data, filename):
    if manager.settings.get("capture_enabled") is not True or data.get("protocol") != PROTOCOL:
        raise ValueError("请开启自动接管并重新加载新版浏览器扩展")
    url = data["url"]
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
        raise ValueError("只支持 HTTP(S) 直链")
    size = max(0, int(data.get("size", 0)))
    if size < int(manager.settings["capture_min_mb"]) * 1024 * 1024:
        raise ValueError("文件未达到接管大小")
    with manager.lock:
        occupied = sum(t["status"] in ("queued", "downloading", "processing") for t in manager.tasks)
        if manager.stopping or occupied >= manager.concurrency():
            raise ValueError("桌面端正在排队，保留浏览器下载")
    key = uuid.uuid4().hex
    until = time.monotonic() + WAIT
    tid, title, _ = manager.add_aria2_task(dict(mode="direct_file", filename=filename, title=filename, url=url,
                                                size=size, capture=key, deadline=until + ACK_WAIT))
    try:
        while time.monotonic() < until and not manager.stopping:
            with manager.lock:
                task = manager._find(tid)
                if not task or task.get("flag") or task["status"] not in ("queued", "downloading"):
                    break
            if check_bytes(task):
                with manager.lock:
                    if task.get("flag") or task["status"] != "downloading":
                        break
                    task["_capture_ready"] = True
                    task["_capture_until"] = time.monotonic() + ACK_WAIT
                return dict(ok=True, ready=True, task_id=tid, title=title, token=key)
            time.sleep(.08)
        raise RuntimeError("未确认有效传输，保留浏览器下载")
    except Exception:
        manager.cancel(tid)
        raise


def decide(manager, data):
    with manager.lock:
        task = manager._find(data.get("task_id"))
        if not task or not task.get("_capture") or task["_capture"] != data.get("token"):
            return {"ok": False}
        if (data.get("accept") is True and task.get("_capture_ready") and not task.get("flag")
                and task["status"] == "downloading" and time.monotonic() < task["_capture_until"]):
            task["_capture"] = ""
            try:
                manager._save_tasks()
            except OSError:
                task["_capture"] = data["token"]
                raise
            return {"ok": True}
        manager.cancel(task["id"])
        return {"ok": False}
