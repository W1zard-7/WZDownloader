"""WZDownloader headless service entry point and shared download state."""
import importlib.abc
import os
import shutil
import sys
import threading
import time
import uuid
import zipimport

import history_extras
# The offline update package reuses this executable as its installer and new core.
# Keep it outside daemon startup so it never migrates data, loads overrides or starts workers.
if __name__ == "__main__" and getattr(sys, "frozen", False) and os.path.basename(sys.executable).lower() == "wzupgrade.exe":
    from engine.offline_update import main as run_upgrade
    raise SystemExit(run_upgrade())

from core_update import UPDATE_LOCK, check_update, stage_update, version_tuple
from engine.aria_engine import Aria2Engine
from engine.browser import export_extension_files
from engine.clipboard import _clipboard_sequence, get_clipboard_text
from engine.common import TaskAborted, _QuietLogger as _QuietLogger, load_json, save_json
from engine.config import (APP_VERSION as APP_VERSION, ARIA2C as ARIA2C, BASE_DIR as BASE_DIR,
                           DATA_DIR, DEFAULT_SETTINGS, FFMPEG as FFMPEG, HISTORY_FILE,
                           SETTINGS_FILE, TASKS_FILE, YTDLP_OVERRIDE, YTDLP_PENDING)
from engine.history import do_delete_history as do_delete_history
from engine.links import ACTIVE, _extract_clip_candidate, clean_error, is_domestic, is_proxy_error, proxy_alive, system_proxy
from engine.queue import TaskQueue
from engine.release_update import ComponentUpdates
from engine.resolver import MediaResolver
from media_lists import SelectionStore
from runtime_components import js_runtimes
from transfer_options import Bandwidth
import transfer_plan as plan
from youtube_support import is_youtube, with_runtime_fallback

LOCAL_PORT = 17890
os.makedirs(DATA_DIR, exist_ok=True)

# 无控制台 exe 下 stdout/stderr 为 None，yt-dlp 写输出会崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _migrate_legacy_data():
    """首次切换到独立 WZDownloader 数据目录时，自动迁移旧版 WZDDownloader / VideoDownloader 的配置与历史记录"""
    appdata = os.environ.get("APPDATA", os.path.expanduser("~"))
    for legacy_name in ("WZDDownloader", "VideoDownloader"):
        legacy_dir = os.path.join(appdata, legacy_name)
        if not os.path.isdir(legacy_dir) or os.path.abspath(legacy_dir) == os.path.abspath(DATA_DIR):
            continue
        for fname in ("settings.json", "history.json"):
            src = os.path.join(legacy_dir, fname)
            dst = os.path.join(DATA_DIR, fname)
            if os.path.isfile(src) and not os.path.exists(dst):
                try:
                    shutil.copy2(src, dst)
                except Exception:
                    pass


_migrate_legacy_data()


class _ZipPkgFinder(importlib.abc.MetaPathFinder):
    """Limit the override to these two packages. Submodules use their package path."""
    def __init__(self, zpath):
        self.zi = zipimport.zipimporter(zpath)

    def find_spec(self, fullname, path=None, target=None):
        if fullname in ("yt_dlp", "yt_dlp_ejs"):
            return self.zi.find_spec(fullname, target)
        return None


YTDLP_USING_OVERRIDE = False
if os.path.isfile(YTDLP_PENDING):
    try:
        os.replace(YTDLP_PENDING, YTDLP_OVERRIDE)
    except OSError:
        pass
if os.path.isfile(YTDLP_OVERRIDE):
    _finder = None
    try:
        _finder = _ZipPkgFinder(YTDLP_OVERRIDE)
        sys.meta_path.insert(0, _finder)
        import yt_dlp
        import yt_dlp_ejs
        from yt_dlp_ejs.yt import solver
        from yt_dlp.extractor.youtube.jsc._builtin.vendor._info import VERSION
        if (version_tuple(yt_dlp.version.__version__) < (2026, 12, 12)
                or VERSION != yt_dlp_ejs.version or not solver.lib() or not solver.core()):
            raise ImportError("Incompatible yt-dlp bundle")
        YTDLP_USING_OVERRIDE = True
    except Exception:
        if _finder and _finder in sys.meta_path:
            sys.meta_path.remove(_finder)
        for _k in list(sys.modules):
            if _k.split(".", 1)[0] in ("yt_dlp", "yt_dlp_ejs"):
                del sys.modules[_k]

import yt_dlp
import yt_dlp_ejs as yt_dlp_ejs


# Only load consumers of yt-dlp once the selected version and EJS are active.
from engine import api_server
from engine.worker import TransferWorker


class Manager(TaskQueue, TransferWorker, MediaResolver):
    """Own queue state, long-lived services and the locks shared by download workers."""

    def __init__(self):
        self.lock = threading.RLock()
        self.dy_lock = threading.Lock()
        self._dy_win = None
        self.settings = {**DEFAULT_SETTINGS, **load_json(SETTINGS_FILE, {})}
        self.settings["prefer_node"] = self.settings.get("prefer_node") is True
        self.settings["favorite_dirs"] = plan.clean_favorites(self.settings.get("favorite_dirs"))
        self.history = load_json(HISTORY_FILE, [])
        self.history_revision = uuid.uuid4().hex
        if not self.settings["last_download_dir"]:
            # Existing installations can reuse the previous save folder immediately.
            for item in self.history:
                path = item.get("path") or ""
                if os.path.isabs(path) and not item.get("download_files"):
                    self.settings["last_download_dir"] = os.path.dirname(path)
                    break
        self.tasks = []  # 有序
        self.parsed = {}  # url -> 精简信息
        self.toasts = []
        self.pending_clip = None
        self.parse_inbox = []
        self.event_batch = None
        self.submissions = {}
        self.extra_jobs = set()
        self.observed_extension = ""
        self.publish_lock = threading.Lock()
        self.conversion_slots = threading.BoundedSemaphore(1)
        self._clip_sequence = None
        self._clip_generation = 0
        self.focus_seq = 0
        self.notifications = []
        self._notify_cb = self._push_notification
        self._last_notify_ts = 0.0
        self._dy_proc = None
        self._dy_port = None
        self.updates = ComponentUpdates(APP_VERSION, self.pick_proxy)
        self.aria2 = Aria2Engine(self)
        self.bandwidth = Bandwidth(self)
        self.selections = SelectionStore(self, DATA_DIR)
        self.stopping = False
        self.completed_seq = self.cancel_seq = self.importing = 0
        completed_ids = {row["id"] for row in self.history if row.get("id")}
        for t in load_json(TASKS_FILE, []):
            if t.get("id") in completed_ids:
                continue
            t["files"] = t.get("files") or []
            t.update(speed=0, eta=None, phase="")
            # 上次未完成的任务恢复为暂停
            if t.get("status") in ("queued", "downloading", "processing", "paused"):
                t.update(status="paused", speed=0, eta=None, flag=None)
                self.tasks.append(t)
            elif t.get("status") == "error":
                t["flag"] = None
                self.tasks.append(t)
        for task in list(self.tasks):
            if task.get("request_id"):
                self.submissions[task["request_id"]] = task["id"]
            if task.get("pending_history"):
                try:
                    self._commit_history(task, recovered=True)
                except (OSError, RuntimeError):
                    task.update(status="error", error="文件已保存，等待恢复下载记录。请重试。")
        threading.Thread(target=self._clipboard_loop, daemon=True).start()

    @property
    def pending_parse_url(self):
        return self.parse_inbox[0] if self.parse_inbox else ""

    @pending_parse_url.setter
    def pending_parse_url(self, url):
        with self.lock:
            if url:
                self.parse_inbox.append(url)

    def _events(self, ack):
        # Polling owns delivery. Snapshots and lost HTTP responses cannot consume events.
        if self.event_batch and ack == self.event_batch["event_id"]:
            self.event_batch = None
        if not self.event_batch and (self.toasts or self.notifications or self.parse_inbox):
            self.event_batch = dict(event_id=uuid.uuid4().hex, toasts=self.toasts,
                                    notifications=self.notifications, parse_urls=self.parse_inbox,
                                    pending_parse_url=self.pending_parse_url)
            self.toasts, self.notifications, self.parse_inbox = [], [], []
        return self.event_batch or dict(event_id="", toasts=[], notifications=[], parse_urls=[], pending_parse_url="")


    def _clipboard_loop(self):
        while not self.stopping:
            try:
                self._poll_clipboard()
            except (OSError, AttributeError, ValueError):
                # A failed clipboard read must not terminate monitoring.
                pass
            time.sleep(0.25 if self.settings.get("clipboard_monitor") else 0.5)

    def _poll_clipboard(self):
        with self.lock:
            if self.settings.get("clipboard_monitor") is not True:
                return
            generation = self._clip_generation
            previous = self._clip_sequence
        sequence = _clipboard_sequence()
        if sequence == previous:
            return
        # Opening a clipboard owned by another process may block. Never hold the queue lock here.
        text = get_clipboard_text()
        if text is None or _clipboard_sequence() != sequence:
            return
        candidate = _extract_clip_candidate(text)
        with self.lock:
            if generation != self._clip_generation or not self.settings.get("clipboard_monitor"):
                return
            self._clip_sequence = sequence
            self.pending_clip = {**candidate, "ts": time.time()} if candidate else None

    def set_clipboard_monitor(self, enabled):
        with self.lock:
            if enabled != self.settings.get("clipboard_monitor"):
                self._clip_generation += 1
                self._clip_sequence = None
                self.pending_clip = None
                self.settings["clipboard_monitor"] = enabled

    def _push_notification(self, title, body):
        with self.lock:
            self.notifications.append({"title": str(title), "body": str(body), "ts": time.time()})

    def request_focus(self):
        with self.lock:
            self.focus_seq += 1

    def dismiss_clip(self, ts=None):
        with self.lock:
            if ts is None or (self.pending_clip and self.pending_clip["ts"] == ts):
                self.pending_clip = None

    def _notify_complete(self, title):
        if not self.settings.get("notify_on_complete", True) or not self._notify_cb:
            return
        now = time.time()
        with self.lock:
            remaining = sum(1 for x in self.tasks if x.get("status") in ("queued", "downloading", "processing"))
        if remaining == 0:
            self._last_notify_ts = now
            self._notify_cb("WZ下载器 · 下载完成", f"{title[:70]}")
        elif now - self._last_notify_ts > 5.0:
            self._last_notify_ts = now
            self._notify_cb("WZ下载器 · 任务完成", f"{title[:60]}（队列中还有 {remaining} 项）")

    # ---- 持久化 ----
    def _save_tasks(self):
        keep = ("id", "url", "title", "thumbnail", "uploader", "label", "choice", "out_dir",
                "status", "progress", "downloaded", "total", "error", "files", "created_at",
                "direct_urls", "dash_video_url", "dash_audio_url", "aria2_out", "bt_root_dir",
                "batch_index", "batch_subfolder", "select_files", "filename", "transcode", "clip",
                "stage_key", "pending_history", "request_id", "subtitle_warning", "source_url",
                "error_stage", "retry_preset", "retry_destination", "estimate_size")
        save_json(TASKS_FILE, [{k: t.get(k) for k in keep} for t in self.tasks if not t.get("_capture")])

    def prepare_shutdown(self):
        with self.lock:
            if self.stopping:
                return
            self.stopping = True
            for t in self.tasks:
                if t["status"] in ACTIVE and not t.get("flag"):
                    t["flag"] = "pause"
            self._save_tasks()
        self.updates.shutdown()

    def monitor_transfers(self):
        last_save = 0.0
        while not self.stopping:
            try:
                self.bandwidth.sync()
                now = time.monotonic()
                with self.lock:
                    expired = [t["id"] for t in self.tasks if t.get("_capture") and now >= t["_capture_until"]]
                for tid in expired:
                    self.cancel(tid)
                if now - last_save >= 3:
                    with self.lock:
                        if any(t["status"] in ACTIVE for t in self.tasks):
                            self._save_tasks()
                    last_save = now
            except (OSError, RuntimeError, ValueError):
                self.bandwidth.last_aria = None
            time.sleep(.5)

    def _save_history(self):
        save_json(HISTORY_FILE, self.history[:1000])
        self.history_revision = uuid.uuid4().hex
        old = self.history[1000:]
        del self.history[1000:]
        for row in old:
            self.selections.cleanup_cache(row)

    def toast(self, text, kind="info"):
        with self.lock:
            self.toasts.append({"text": text, "kind": kind})

    # ---- 代理 ----
    def pick_proxy(self, url):
        mode = self.settings.get("proxy_mode", "auto")
        if mode == "none":
            return ""
        if mode == "custom":
            return self.settings.get("proxy_custom", "").strip()
        if mode == "system":
            return system_proxy()
        if is_domestic(url):
            return ""
        return self._available_system_proxy()

    @staticmethod
    def _available_system_proxy():
        sp = system_proxy()
        return sp if sp and proxy_alive(sp) else ""

    def _cookie_opts(self):
        src = (self.settings.get("cookie_source") or "none").strip().lower()
        if src in ("edge", "chrome", "firefox"):
            return {"cookiesfrombrowser": (src,)}
        if src == "file":
            cf = (self.settings.get("cookie_file") or "").strip()
            if cf and os.path.isfile(cf):
                return {"cookiefile": cf}
        return {}

    def run_ydl(self, url, opts, action, *, check_abort=None):
        merged = {**self._cookie_opts(), **opts, "proxy": self.pick_proxy(url)}

        def invoke(runtime_options):
            # Keep cookie and proxy decisions across a runtime switch. Each fallback
            # removes its own option, so the number of retries remains bounded.
            while True:
                if check_abort:
                    check_abort()
                try:
                    with yt_dlp.YoutubeDL({**merged, **runtime_options}) as ydl:
                        return action(ydl)
                except TaskAborted:
                    raise
                except Exception as exc:
                    msg = str(exc).lower()
                    if "cookiesfrombrowser" in merged and any(k in msg for k in (
                            "cookie", "dpapi", "could not copy", "sqlite", "decrypt", "keyring")):
                        self.toast("读取浏览器 Cookie 失败（可能被浏览器占用或加密限制），已降级无 Cookie 重试；建议改用 cookies.txt 导入", "info")
                        merged.pop("cookiesfrombrowser")
                    elif merged["proxy"] and is_proxy_error(exc) and self.settings.get("proxy_mode") == "auto":
                        merged["proxy"] = ""
                    else:
                        raise

        if not is_youtube(url):
            return invoke({})
        return with_runtime_fallback(js_runtimes(), self.settings.get("prefer_node", True),
                                     opts.get("logger"), invoke, self.toast, check_abort)

    def check_ytdlp_core(self):
        try:
            return check_update(yt_dlp.version.__version__, self.pick_proxy("https://pypi.org"))
        except Exception as exc:
            return {"ok": False, "error": f"检查解析内核更新失败：{clean_error(exc)}"}

    def update_ytdlp_core(self):
        try:
            with UPDATE_LOCK:
                return stage_update(yt_dlp.version.__version__, self.pick_proxy("https://pypi.org"), YTDLP_PENDING)
        except Exception as exc:
            return {"ok": False, "error": f"更新未生效，已保留原内核：{clean_error(exc)}"}

    def reset_ytdlp_core(self):
        removed = False
        with UPDATE_LOCK:
            for path in (YTDLP_PENDING, YTDLP_OVERRIDE):
                try:
                    os.remove(path)
                    removed = True
                except FileNotFoundError:
                    pass
                except OSError as exc:
                    return {"ok": False, "error": str(exc)}
        return {"ok": True, "removed": removed, "msg": "重启后恢复内置内核" if removed else "当前正在使用内置内核"}

    # ---- 状态 ----
    def state(self, ack="", history_revision=""):
        with self.lock:
            events = self._events(ack)
            fields = ("id", "url", "title", "thumbnail", "uploader", "label", "status", "progress",
                      "downloaded", "total", "speed", "eta", "error", "phase", "out_dir", "error_stage", "estimate_size")
            # File probes are deferred to visible history cards on a bounded desktop I/O pool.
            changed = self.history_revision != history_revision
            hist = []
            if changed:
                for h in self.history:
                    item = {key: value for key, value in h.items()
                            if key not in ("download_files", "torrent_cache", "select_files")}
                    item["can_supplement"] = history_extras.available(h)
                    hist.append(item)
            return {
                "tasks": [{k: t.get(k) for k in fields} for t in self.tasks],
                "history": hist, "history_revision": self.history_revision, "history_changed": changed,
                **events,
                "pending_clip": self.pending_clip,
                "magnet_preview": self.selections.magnet.state() if self.selections.magnet else None,
                "focus_seq": self.focus_seq,
                "completed_seq": self.completed_seq,
                "cancel_seq": self.cancel_seq,
                "importing": self.importing,
                "settings": dict(self.settings),
            }



def run_daemon_server(mgr):
    api_server.serve(mgr, LOCAL_PORT, YTDLP_USING_OVERRIDE)


def _start_parent_watchdog(parent_pid, mgr):
    if not parent_pid or parent_pid <= 0:
        return

    def _watch():
        if os.name == "nt":
            import ctypes
            k32 = ctypes.windll.kernel32
            SYNCHRONIZE = 0x00100000
            h = k32.OpenProcess(SYNCHRONIZE, False, int(parent_pid))
            if h:
                k32.WaitForSingleObject(h, 0xFFFFFFFF)
                k32.CloseHandle(h)
        else:
            while True:
                try:
                    os.kill(int(parent_pid), 0)
                    time.sleep(1.5)
                except OSError:
                    break
        try:
            mgr.prepare_shutdown()
        finally:
            mgr.aria2.shutdown()
            mgr.shutdown_dy_headless()
            os._exit(0)

    threading.Thread(target=_watch, daemon=True).start()


def main():
    parent_pid = 0
    for i, a in enumerate(sys.argv):
        if a == "--local-port" and i + 1 < len(sys.argv):
            global LOCAL_PORT
            port = int(sys.argv[i + 1])
            if not 1024 <= port <= 65535:
                raise ValueError("本地端口超出范围")
            LOCAL_PORT = port
        if a == "--parent-pid" and i + 1 < len(sys.argv):
            try:
                parent_pid = int(sys.argv[i + 1])
            except ValueError:
                pass
    export_extension_files()
    mgr = Manager()
    threading.Thread(target=mgr.monitor_transfers, daemon=True).start()
    _start_parent_watchdog(parent_pid, mgr)
    try:
        run_daemon_server(mgr)
    finally:
        mgr.aria2.shutdown()
        mgr.shutdown_dy_headless()


if __name__ == "__main__":
    main()
