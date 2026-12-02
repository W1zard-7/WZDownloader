# -*- coding: utf-8 -*-
"""
WZ下载器 (WZDownloader) v1.0.0 —— pywebview (Edge WebView2) 界面 + yt-dlp 下载内核
功能：链接解析 / 画质选择 / 多任务队列 / 暂停 / 继续 / 取消 / 重试 / 下载记录 / 设置
"""
import os
import re
import sys
import html
import json
import time
import uuid
import glob
import shutil
import socket
import hashlib
import zipfile
import zipimport
import itertools
import threading
import subprocess
import importlib.abc
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

# 无控制台 exe 下 stdout/stderr 为 None，yt-dlp 写输出会崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

APP_NAME = "WZDownloader"
APP_VERSION = "1.0.0"
APP_UPDATED = "2026-12-03"
APP_AUTHOR = "W1zard"
APP_AUTHOR_URL = "https://github.com/W1zard-7"
APP_REPO_URL = "https://github.com/W1zard-7/WZDownloader"
APP_RELEASES_URL = "https://github.com/W1zard-7/WZDownloader/releases"
MIN_WIN_SIZE = (640, 460)  # 窗口最小尺寸（逻辑像素）
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
os.makedirs(DATA_DIR, exist_ok=True)
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
TASKS_FILE = os.path.join(DATA_DIR, "tasks.json")
EXT_DIR = os.path.join(DATA_DIR, "browser-extension")
YTDLP_OVERRIDE = os.path.join(DATA_DIR, "yt_dlp_core.whl")
LOCAL_PORT = 17890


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
    """优先从数据目录的 yt_dlp_core.whl 加载热更新内核（兼容 PyInstaller FrozenImporter）"""
    def __init__(self, pkg, zpath):
        self.pkg = pkg
        self.zi = zipimport.zipimporter(zpath)

    def find_spec(self, fullname, path=None, target=None):
        if fullname == self.pkg or fullname.startswith(self.pkg + "."):
            return self.zi.find_spec(fullname, target)
        return None


YTDLP_USING_OVERRIDE = False
if os.path.isfile(YTDLP_OVERRIDE):
    _finder = None
    try:
        _finder = _ZipPkgFinder("yt_dlp", YTDLP_OVERRIDE)
        sys.meta_path.insert(0, _finder)
        import yt_dlp
        _ = yt_dlp.version.__version__
        YTDLP_USING_OVERRIDE = True
    except Exception:
        if _finder and _finder in sys.meta_path:
            sys.meta_path.remove(_finder)
        for _k in list(sys.modules):
            if _k == "yt_dlp" or _k.startswith("yt_dlp."):
                sys.modules.pop(_k, None)
        try:
            os.remove(YTDLP_OVERRIDE)
        except OSError:
            pass
        import yt_dlp
else:
    import yt_dlp

import webview
import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

DEFAULT_SETTINGS = {
    "save_dir": os.path.join(os.path.expanduser("~"), "Downloads"),
    "proxy_mode": "auto",      # auto / none / system / custom
    "proxy_custom": "http://127.0.0.1:7890",
    "max_concurrent": 2,
    "batch_subfolder": True,   # 批量下载时自动以原标题创建文件夹，并将文件命名为 P1, P2...
    "cookie_source": "none",   # none / edge / chrome / firefox / file
    "cookie_file": "",
    "download_subs": "none",   # none / srt / embed
    "sub_langs": "zh-Hans,zh-CN,zh,en",
    "save_thumbnail": False,
    "audio_format": "mp3",     # mp3 / m4a / flac
    "embed_metadata": True,
    "filename_template": "title",  # title / uploader_title / date_title / date_uploader_title
    "clipboard_monitor": False,
    "close_to_tray": False,
    "notify_on_complete": True,
    "win_bounds": None,        # {"x": int, "y": int, "w": int, "h": int, "maximized": bool}
}
FILENAME_TEMPLATES = {
    "title": "%(title).120B",
    "uploader_title": "%(uploader,channel|未知作者).40B - %(title).100B",
    "date_title": "%(upload_date>%Y-%m-%d|未知日期)s_%(title).100B",
    "date_uploader_title": "%(upload_date>%Y-%m-%d|未知日期)s_%(uploader,channel|未知作者).35B_%(title).80B",
}
CLIP_URL_RE = re.compile(
    r"https?://(?:[\w-]+\.)?(?:"
    r"douyin\.com|iesdouyin\.com|bilibili\.com|b23\.tv|t\.bilibili\.com|"
    r"youtube\.com|youtu\.be|x\.com|twitter\.com|instagram\.com|"
    r"xiaohongshu\.com|xhslink\.com|kuaishou\.com|weibo\.com|tiktok\.com"
    r")/[^\s<>\"'，。！？、）】\]]*",
    re.I,
)
RES_NAMES = {4320: "8K", 2160: "4K", 1440: "2K", 1080: "1080P", 720: "720P",
             480: "480P", 360: "360P", 240: "240P", 144: "144P"}
DOMESTIC_HOSTS = ("bilibili.com", "b23.tv", "bilivideo.com", "bilivideo.cn", "hdslb.com",
                  "douyin.com", "iesdouyin.com", "kuaishou.com", "ixigua.com", "weibo.com",
                  "weibo.cn", "youku.com", "iqiyi.com", "qq.com", "163.com", "acfun.cn",
                  "zhihu.com", "xiaohongshu.com", "xhslink.com", "huya.com", "douyu.com")
BILI_UPOS_MIRRORS = (
    "upos-sz-mirrorcos.bilivideo.com",
    "upos-sz-mirror08c.bilivideo.com",
    "upos-sz-mirrorhw.bilivideo.com",
    "upos-sz-mirrorali.bilivideo.com",
)
ACTIVE = ("downloading", "processing")


def _is_bili_pcdn(u):
    """识别 B站 容易触发 SSL EOF / 限速的 PCDN 节点（如 edge.mountaintoys.cn:4483、mcdn.bilivideo.cn 等）"""
    if not u or "/upgcxcode/" not in u:
        return False
    p = urllib.parse.urlsplit(u)
    host = (p.hostname or "").lower()
    if p.port and p.port not in (80, 443):
        return True
    if any(k in host for k in ("mountaintoys", "mcdn.", "szbdyd", "xycdn", "pcdn")):
        return True
    if not (host.endswith(".bilivideo.com") or host.endswith(".akamaized.net")):
        return True
    return False


def _rewrite_bili_pcdn(u, mirror=BILI_UPOS_MIRRORS[0]):
    """将 B站 PCDN 节点地址无缝替换为官方高速 UPOS 镜像节点"""
    if not _is_bili_pcdn(u):
        return u
    p = urllib.parse.urlsplit(u)
    return urllib.parse.urlunsplit((p.scheme or "https", mirror, p.path, p.query, p.fragment))


def _bili_url_candidates(u):
    """为单个 B站 媒体直链生成按稳定性排序的候选节点列表"""
    if not u:
        return []
    out = []
    if _is_bili_pcdn(u):
        p = urllib.parse.urlsplit(u)
        for m in BILI_UPOS_MIRRORS:
            alt = urllib.parse.urlunsplit((p.scheme or "https", m, p.path, p.query, p.fragment))
            if alt not in out:
                out.append(alt)
    if u not in out:
        out.append(u)
    return out


def _sanitize_bili_info(info, mirror=BILI_UPOS_MIRRORS[0]):
    """原地重写 yt-dlp 提取出的 B站 info 中的所有 PCDN 节点为官方 UPOS 镜像"""
    if not isinstance(info, dict):
        return info
    if info.get("url"):
        info["url"] = _rewrite_bili_pcdn(info["url"], mirror)
    for key in ("formats", "requested_formats", "requested_downloads"):
        arr = info.get(key)
        if isinstance(arr, list):
            for f in arr:
                if isinstance(f, dict) and f.get("url"):
                    f["url"] = _rewrite_bili_pcdn(f["url"], mirror)
    return info


# ---------------- 工具函数 ----------------
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def system_proxy():
    p = urllib.request.getproxies()
    return p.get("https") or p.get("http") or ""


def proxy_alive(proxy, timeout=1.5):
    u = urlparse(proxy if "://" in proxy else "http://" + proxy)
    if not u.hostname:
        return False
    try:
        with socket.create_connection((u.hostname, u.port or 80), timeout=timeout):
            return True
    except OSError:
        return False


def is_domestic(url):
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in DOMESTIC_HOSTS)


def is_proxy_error(err):
    s = str(err).lower()
    return "proxy" in s or "10061" in s


def clean_error(err):
    s = str(err).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
    return s.replace("ERROR: ", "").strip()[:500]


def extract_url_from_text(text):
    """支持直接粘贴『7.43 复制打开抖音... https://v.douyin.com/xxx/ ...』整段分享文案"""
    s = (text or "").strip()
    m = re.search(r"https?://[^\s\u4e00-\u9fff\"'<>]+", s)
    return m.group(0).rstrip("，。！？、,.;!)）】") if m else s


def is_douyin_url(url):
    host = (urlparse(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in ("douyin.com", "iesdouyin.com"))


def resolve_douyin_aweme_id(url):
    """从抖音长链或 v.douyin.com 短链提取 aweme_id；若短链跳回首页，自动尝试 l/I/1、0/O 相近字符纠错"""
    m = re.search(r"(?:video|note)/(\d{15,22})", url)
    if m:
        return m.group(1)
    m = re.search(r"modal_id=(\d{15,22})", url)
    if m:
        return m.group(1)

    class _NoRedir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    op = urllib.request.build_opener(_NoRedir, urllib.request.ProxyHandler({}))

    def check_redirect(target):
        try:
            op.open(urllib.request.Request(target, headers={"User-Agent": "Mozilla/5.0"}), timeout=6)
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location") or ""
            m2 = re.search(r"(?:video|note)/(\d{15,22})", loc)
            if m2:
                return m2.group(1)
        except Exception:
            pass
        return None

    aid = check_redirect(url)
    if aid:
        return aid

    # 若是 v.douyin.com/<code>/ 且因手输混淆了 l/I/1 或 0/O，自动尝试邻近组合
    sm = re.match(r"(https?://v\.douyin\.com/)([A-Za-z0-9_-]{6,16})(/.*)?$", url)
    if sm:
        prefix, code, suffix = sm.group(1), sm.group(2), sm.group(3) or "/"
        amb = {"l": "lI1", "I": "Il1", "1": "1lI", "0": "0O", "O": "O0"}
        choices = [amb.get(c, c) for c in code]
        # 控制组合上限，避免过多请求
        for idx, combo in enumerate(itertools.product(*choices)):
            if idx == 0 or idx > 32:
                continue
            cand = "".join(combo)
            aid = check_redirect(f"{prefix}{cand}{suffix}")
            if aid:
                return aid
    raise ValueError("未能解析该抖音分享链接，请确认链接是否完整有效")


def get_clipboard_text():
    import ctypes
    from ctypes import wintypes
    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.OpenClipboard(None):
        return ""
    try:
        h = user32.GetClipboardData(13)  # CF_UNICODETEXT
        if not h:
            return ""
        p = kernel32.GlobalLock(h)
        if not p:
            return ""
        try:
            return ctypes.wstring_at(p)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


class _QuietLogger:
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


class TaskAborted(Exception):
    pass


# ---------------- 核心 ----------------
class Manager:
    def __init__(self):
        self.lock = threading.RLock()
        self.dy_lock = threading.Lock()
        self._dy_win = None
        self.settings = {**DEFAULT_SETTINGS, **load_json(SETTINGS_FILE, {})}
        self.history = load_json(HISTORY_FILE, [])
        self.tasks = []  # 有序
        self.parsed = {}  # url -> 精简信息
        self.toasts = []
        self.pending_clip = None
        self.pending_parse_url = ""
        self._last_clip_text = ""
        self._clip_armed = False
        self._notify_cb = None
        self._last_notify_ts = 0.0
        for t in load_json(TASKS_FILE, []):
            # 上次未完成的任务恢复为暂停
            if t.get("status") in ("queued", "downloading", "processing", "paused"):
                t.update(status="paused", speed=0, eta=None, flag=None)
                self.tasks.append(t)
            elif t.get("status") == "error":
                t["flag"] = None
                self.tasks.append(t)
        threading.Thread(target=self._clipboard_loop, daemon=True).start()

    def _clipboard_loop(self):
        """剪贴板监听线程（仅在设置开启时轮询，检测支持的媒体链接）"""
        while True:
            time.sleep(1.1)
            if not self.settings.get("clipboard_monitor"):
                self._clip_armed = False
                continue
            try:
                txt = (get_clipboard_text() or "").strip()
            except Exception:
                continue
            if not self._clip_armed:
                self._last_clip_text = txt
                self._clip_armed = True
                continue
            if not txt or txt == self._last_clip_text:
                continue
            self._last_clip_text = txt
            m = CLIP_URL_RE.search(txt)
            if m:
                url = m.group(0).rstrip(".,;:!?)")
                with self.lock:
                    self.pending_clip = {"url": url, "ts": time.time()}

    def dismiss_clip(self):
        with self.lock:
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
                "direct_urls", "dash_video_url", "dash_audio_url")
        save_json(TASKS_FILE, [{k: t.get(k) for k in keep} for t in self.tasks])

    def _save_history(self):
        save_json(HISTORY_FILE, self.history[:1000])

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
        sp = system_proxy()
        if sp and not proxy_alive(sp):
            return ""
        return sp

    def _cookie_opts(self):
        src = (self.settings.get("cookie_source") or "none").strip().lower()
        if src in ("edge", "chrome", "firefox"):
            return {"cookiesfrombrowser": (src,)}
        if src == "file":
            cf = (self.settings.get("cookie_file") or "").strip()
            if cf and os.path.isfile(cf):
                return {"cookiefile": cf}
        return {}

    def run_ydl(self, url, opts, action):
        proxy = self.pick_proxy(url)
        ck = self._cookie_opts()
        merged = {**ck, **opts, "proxy": proxy}
        try:
            with yt_dlp.YoutubeDL(merged) as ydl:
                return action(ydl)
        except TaskAborted:
            raise
        except Exception as e:
            msg = str(e).lower()
            # Chrome/Edge 新版 DPAPI 锁库导致读取 Cookie 失败时，自动降级无 Cookie 重试并提示改用 cookies.txt
            if "cookiesfrombrowser" in merged and any(k in msg for k in ("cookie", "dpapi", "could not copy", "sqlite", "decrypt", "keyring")):
                self.toast("读取浏览器 Cookie 失败（可能被浏览器占用或加密限制），已降级无 Cookie 重试；建议改用 cookies.txt 导入", "info")
                no_ck = {k: v for k, v in merged.items() if k != "cookiesfrombrowser"}
                try:
                    with yt_dlp.YoutubeDL(no_ck) as ydl:
                        return action(ydl)
                except Exception as e2:
                    e = e2
                    merged = no_ck
            if proxy and is_proxy_error(e) and self.settings.get("proxy_mode") == "auto":
                with yt_dlp.YoutubeDL({**merged, "proxy": ""}) as ydl:
                    return action(ydl)
            raise

    # ---- 抖音专用解析与下载 (WebView2 内核过风控) ----
    def _ensure_dy_window(self):
        if self._dy_win is not None:
            return self._dy_win
        w = webview.create_window("dy-helper", html="<html><body></body></html>",
                                  width=400, height=300, hidden=True)
        w.events.loaded.wait(10)
        from System import Func, Object
        wv = w.native.webview
        hook_js = """
        window.__dy_detail = null;
        (function() {
            function quiet() {
                document.querySelectorAll('video,audio').forEach(function(m) {
                    try { m.muted = true; m.pause(); } catch(e) {}
                });
            }
            setInterval(quiet, 200);
            var origOpen = XMLHttpRequest.prototype.open;
            var origSend = XMLHttpRequest.prototype.send;
            XMLHttpRequest.prototype.open = function(m, u) {
                this.__url = u;
                return origOpen.apply(this, arguments);
            };
            XMLHttpRequest.prototype.send = function() {
                this.addEventListener('load', function() {
                    if (this.__url && this.__url.indexOf('/aweme/v1/web/aweme/detail') !== -1) {
                        try { window.__dy_detail = JSON.parse(this.responseText); } catch(e) {}
                    }
                });
                return origSend.apply(this, arguments);
            };
            var origFetch = window.fetch;
            window.fetch = function(input, init) {
                var u = typeof input === 'string' ? input : (input && input.url) || '';
                return origFetch.apply(this, arguments).then(function(resp) {
                    if (u.indexOf('/aweme/v1/web/aweme/detail') !== -1) {
                        resp.clone().json().then(function(d) { window.__dy_detail = d; }).catch(function(){});
                    }
                    return resp;
                });
            };
        })();
        """
        wv.Invoke(Func[Object](lambda: wv.CoreWebView2.AddScriptToExecuteOnDocumentCreatedAsync(hook_js)))
        self._dy_win = w
        return w

    def _fetch_douyin_detail(self, aweme_id):
        with self.dy_lock:
            w = self._ensure_dy_window()
            w.load_url(f"https://www.douyin.com/video/{aweme_id}")
            detail = None
            for _ in range(30):
                time.sleep(0.4)
                try:
                    d = w.evaluate_js("window.__dy_detail")
                    if d and isinstance(d, dict) and d.get("aweme_detail"):
                        detail = d["aweme_detail"]
                        break
                except Exception:
                    pass
            try:
                w.load_url("about:blank")
            except Exception:
                pass
            if not detail:
                raise RuntimeError("未能从抖音页面获取到作品详情，可能触发了验证码或作品已删除")
            return detail

    def _parse_douyin(self, raw_url):
        aweme_id = resolve_douyin_aweme_id(raw_url)
        ad = self._fetch_douyin_detail(aweme_id)
        vid = ad.get("video") or {}
        best = {}
        for b in vid.get("bit_rate") or []:
            # 过滤掉纯视频无音轨的 dash 分片流，仅保留音画合一的 mp4 流
            if str(b.get("format") or "").lower() == "dash":
                continue
            pa = b.get("play_addr") or {}
            urls = [u for u in (pa.get("url_list") or []) if u]
            w, h = int(pa.get("width") or 0), int(pa.get("height") or 0)
            if not urls or not w or not h:
                continue
            short = min(w, h)
            size = int(pa.get("data_size") or 0)
            fps = int(b.get("FPS") or 30)
            # 优先选择 H.264 编码且体积最大的流，兼顾画质与播放器兼容性
            h264 = 0 if (b.get("is_h265") or b.get("is_bytevc1")) else 1
            cur = best.get(short)
            if not cur or (h264, size) > (cur["h264"], cur["size"]):
                best[short] = {"size": size, "fps": fps, "urls": urls, "w": w, "h": h, "h264": h264}
        if not best:
            pa = vid.get("play_addr_h264") or vid.get("play_addr") or {}
            urls = [u for u in (pa.get("url_list") or []) if u]
            if urls:
                w = int(vid.get("width") or 1080)
                h = int(vid.get("height") or 1920)
                short = min(w, h)
                best[short] = {"size": int(pa.get("data_size") or 0), "fps": 30, "urls": urls, "w": w, "h": h, "h264": 1}
        options = []
        stream_map = {}
        for short in sorted(best, reverse=True):
            item = best[short]
            name = RES_NAMES.get(short, f"{short}P")
            val = f"v:{short}"
            options.append({
                "value": val, "label": name,
                "sub": f"{item['w']}×{item['h']} · {item['fps']}fps",
                "size": item["size"], "kind": "video",
                "direct_url": item["urls"][0],
            })
            stream_map[val] = item["urls"]
        options.append({"value": "a:mp3", "label": "MP3", "sub": "仅音频 320k", "size": 0, "kind": "audio"})
        options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 原始音质", "size": 0, "kind": "audio"})
        options.append({"value": "a:flac", "label": "FLAC", "sub": "仅音频 无损", "size": 0, "kind": "audio"})
        cover_urls = (vid.get("cover") or {}).get("url_list") or (vid.get("origin_cover") or {}).get("url_list") or []
        thumb = cover_urls[0] if cover_urls else ""
        if thumb.startswith("http://"):
            thumb = "https://" + thumb[7:]
        canon_url = f"https://www.douyin.com/video/{aweme_id}"
        title = (ad.get("desc") or "").strip() or f"抖音视频_{aweme_id}"
        data = {
            "url": canon_url,
            "title": title,
            "thumbnail": thumb,
            "uploader": (ad.get("author") or {}).get("nickname") or "",
            "duration": round((vid.get("duration") or 0) / 1000) if (vid.get("duration") or 0) > 1000 else (vid.get("duration") or 0),
            "extractor": "Douyin",
            "options": options,
            "_dy_streams": stream_map,
        }
        self.parsed[canon_url] = data
        return data

    def _parse_x_tweet(self, url):
        m = re.search(r"(?:x\.com|twitter\.com)/[^/]+/status/(\d{10,25})", url, re.I)
        if not m:
            raise ValueError("未能从 X (Twitter) 链接中提取推文 ID")
        tweet_id = m.group(1)
        api_url = f"https://cdn.syndication.twimg.com/tweet-result?id={tweet_id}&token=0"
        req = urllib.request.Request(api_url, headers={"User-Agent": "Mozilla/5.0"})
        raw_bytes = None
        for handler in (None, urllib.request.ProxyHandler({})):
            try:
                op = urllib.request.build_opener(handler) if handler else urllib.request.build_opener()
                raw_bytes = op.open(req, timeout=10).read()
                break
            except Exception:
                continue
        if not raw_bytes:
            raise ValueError("无法连接到 X (Twitter) 解析服务，请检查网络或代理设置")
        data = json.loads(raw_bytes.decode("utf-8", "ignore"))
        media_list = data.get("mediaDetails") or (data.get("extended_entities") or {}).get("media") or []
        options = []
        stream_map = {}
        thumb = ""
        duration = 0
        photo_idx = 0

        for md in media_list:
            if not isinstance(md, dict):
                continue
            m_thumb = md.get("media_url_https") or md.get("media_url") or ""
            if m_thumb and not thumb:
                thumb = m_thumb
            v_info = md.get("video_info") or {}
            variants = v_info.get("variants") or []
            if variants:
                dur_ms = int(v_info.get("duration_millis") or 0)
                if dur_ms > 0:
                    duration = round(dur_ms / 1000)
                mp4s = [v for v in variants if isinstance(v, dict) and v.get("url") and "mp4" in str(v.get("content_type", ""))]
                mp4s.sort(key=lambda x: int(x.get("bitrate") or 0), reverse=True)
                seen_res = set()
                for v in mp4s:
                    vurl = v["url"]
                    rm = re.search(r"/(\d{2,4})x(\d{2,4})/", vurl)
                    w = int(rm.group(1)) if rm else int((md.get("original_info") or {}).get("width") or 0)
                    h = int(rm.group(2)) if rm else int((md.get("original_info") or {}).get("height") or 0)
                    short = min(w, h) if (w and h) else (int(v.get("bitrate") or 0) // 1000 or 720)
                    if short in seen_res:
                        continue
                    seen_res.add(short)
                    br = int(v.get("bitrate") or 0)
                    est_size = int((br / 8) * (dur_ms / 1000)) if (br and dur_ms) else 0
                    label = RES_NAMES.get(short, f"{short}P") if short <= 4320 else "高清MP4"
                    val = f"v:{short}"
                    options.append({
                        "value": val,
                        "label": label,
                        "sub": f"{w}×{h} · {br // 1000}kbps" if (w and h and br) else "MP4 视频直链",
                        "size": est_size,
                        "kind": "video",
                        "direct_url": vurl,
                        "thumbnail": m_thumb or thumb,
                        "ext": "mp4",
                    })
                    stream_map[val] = [vurl]
            elif md.get("type") == "photo" or "/media/" in m_thumb:
                photo_idx += 1
                pm = re.search(r"/media/([A-Za-z0-9_-]+)(?:\.([a-zA-Z0-9]+))?", m_thumb)
                if pm:
                    pid, fmt = pm.group(1), (pm.group(2) or "jpg").lower()
                    orig_url = f"https://pbs.twimg.com/media/{pid}?format={fmt}&name=orig"
                    prev_url = f"https://pbs.twimg.com/media/{pid}?format={fmt}&name=medium"
                else:
                    fmt, orig_url, prev_url = "jpg", m_thumb, m_thumb
                w = int((md.get("original_info") or {}).get("width") or 0)
                h = int((md.get("original_info") or {}).get("height") or 0)
                val = f"img:{photo_idx}"
                options.append({
                    "value": val,
                    "label": f"原图 P{photo_idx}" if len(media_list) > 1 else "原图最高画质",
                    "sub": f"{w}×{h} · {fmt.upper()} 无损原图" if (w and h) else f"{fmt.upper()} 无损原图",
                    "size": 0,
                    "kind": "image",
                    "direct_url": orig_url,
                    "thumbnail": prev_url or orig_url,
                    "ext": fmt,
                })
                stream_map[val] = [orig_url]

        if not options:
            raise ValueError("该 X 推文中未检测到可下载的视频或图片")

        if photo_idx > 1:
            all_photo_urls = [o["direct_url"] for o in options if o.get("kind") == "image" and o.get("direct_url")]
            options.insert(0, {
                "value": "img:all",
                "label": f"一键下载全部 ({photo_idx}张)",
                "sub": f"批量下载全部 {photo_idx} 张无损原图",
                "size": 0,
                "kind": "image",
                "direct_url": all_photo_urls[0] if all_photo_urls else "",
                "thumbnail": thumb or (all_photo_urls[0] if all_photo_urls else ""),
                "urls": all_photo_urls,
                "ext": "jpg",
            })

        user_obj = data.get("user") or {}
        screen_name = user_obj.get("screen_name") or "X"
        clean_txt = re.sub(r"https?://t\.co/\S+", "", data.get("text") or "").strip()
        canon_url = f"https://x.com/{screen_name}/status/{tweet_id}"
        res = {
            "url": canon_url,
            "title": clean_txt or f"X_{screen_name}_{tweet_id}",
            "thumbnail": thumb,
            "uploader": screen_name,
            "duration": duration,
            "extractor": "X (Twitter)",
            "options": options,
            "_dy_streams": stream_map,
        }
        self.parsed[canon_url] = res
        self.parsed[url] = res
        return res

    def _parse_instagram(self, url):
        m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{6,20})", url, re.I)
        if not m:
            raise ValueError("未能从 Instagram 链接中提取贴文编码")
        code = m.group(1)
        embed_url = f"https://www.instagram.com/p/{code}/embed/captioned/"
        req = urllib.request.Request(embed_url, headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        html = ""
        for handler in (None, urllib.request.ProxyHandler({})):
            try:
                op = urllib.request.build_opener(handler) if handler else urllib.request.build_opener()
                html = op.open(req, timeout=12).read().decode("utf-8", "ignore")
                if html:
                    break
            except Exception:
                continue
        if not html:
            raise ValueError("无法连接到 Instagram，请检查网络或代理设置")

        options = []
        stream_map = {}
        thumb = ""
        uploader = ""
        title = f"Instagram_{code}"

        # 解析 embed 页面中的 contextJSON
        ctx_m = re.search(r'"contextJSON"\s*:\s*("(?:\\.|[^"\\])*")', html)
        if ctx_m:
            try:
                ctx_str = json.loads(ctx_m.group(1))
                ctx = json.loads(ctx_str)
                media = (ctx.get("gql_data") or {}).get("shortcode_media") or (ctx.get("gql_data") or {}).get("xdt_shortcode_media") or {}
                if media:
                    uploader = (media.get("owner") or {}).get("username") or ""
                    cap_edges = (media.get("edge_media_to_caption") or {}).get("edges") or []
                    if cap_edges and isinstance(cap_edges[0], dict):
                        cap_txt = ((cap_edges[0].get("node") or {}).get("text") or "").strip()
                        if cap_txt:
                            title = re.sub(r"\s+", " ", cap_txt)[:90]
                    thumb = media.get("display_url") or ""
                    sidecar = ((media.get("edge_sidecar_to_children") or {}).get("edges")) or []
                    if sidecar:
                        for idx, edge in enumerate(sidecar, 1):
                            node = (edge or {}).get("node") or {}
                            nd_thumb = node.get("display_url") or thumb
                            nd_w = int((node.get("dimensions") or {}).get("width") or 0)
                            nd_h = int((node.get("dimensions") or {}).get("height") or 0)
                            if node.get("is_video") and node.get("video_url"):
                                vurl = node["video_url"]
                                val = f"v:p{idx}"
                                options.append({
                                    "value": val, "label": f"🎬 视频 P{idx}",
                                    "sub": f"{nd_w}×{nd_h} · MP4 音画合一" if (nd_w and nd_h) else "MP4 音画合一",
                                    "size": 0, "kind": "video",
                                    "direct_url": vurl, "thumbnail": nd_thumb, "ext": "mp4",
                                })
                                stream_map[val] = [vurl]
                            elif node.get("display_url"):
                                iurl = node["display_url"]
                                val = f"img:{idx}"
                                options.append({
                                    "value": val, "label": f"🖼 原图 P{idx}",
                                    "sub": f"{nd_w}×{nd_h} · JPG 无损原图" if (nd_w and nd_h) else "JPG 无损原图",
                                    "size": 0, "kind": "image",
                                    "direct_url": iurl, "thumbnail": iurl, "ext": "jpg",
                                })
                                stream_map[val] = [iurl]
                        if len(options) > 1:
                            all_urls = [o["direct_url"] for o in options if o.get("direct_url")]
                            options.insert(0, {
                                "value": "img:all",
                                "label": f"📦 一键下载全部 ({len(options)}项)",
                                "sub": f"批量下载该贴文全部 {len(options)} 个视频/原图",
                                "size": 0,
                                "kind": "image",
                                "direct_url": all_urls[0] if all_urls else "",
                                "thumbnail": thumb or (all_urls[0] if all_urls else ""),
                                "urls": all_urls,
                                "ext": "jpg",
                            })
                    elif media.get("is_video") and media.get("video_url"):
                        vurl = media["video_url"]
                        h = int((media.get("dimensions") or {}).get("height") or 1080)
                        w = int((media.get("dimensions") or {}).get("width") or 1080)
                        short = min(w, h)
                        val = f"v:{short}"
                        options.append({
                            "value": val, "label": RES_NAMES.get(short, f"{short}P"),
                            "sub": f"{w}×{h} · MP4 音画合一", "size": 0, "kind": "video",
                            "direct_url": vurl, "ext": "mp4",
                        })
                        stream_map[val] = [vurl]
                    elif media.get("display_url") and not media.get("is_video"):
                        iurl = media["display_url"]
                        val = "img:1"
                        options.append({
                            "value": val, "label": "原图最高画质",
                            "sub": "JPG 无损原图", "size": 0, "kind": "image",
                            "direct_url": iurl, "ext": "jpg",
                        })
                        stream_map[val] = [iurl]
            except Exception:
                pass

        # 若 contextJSON 未命中，使用 embed DOM 中的 video_url / EmbeddedMediaImage 兜底（若含视频标识则绝不把封面当原图）
        if not options:
            is_embed_video = bool(re.search(r'EmbeddedMediaVideo|"is_video"\s*:\s*true|Watch on Instagram', html, re.I))
            v_m = re.search(r'"video_url"\s*:\s*"([^"]+)"', html)
            if v_m:
                vurl = v_m.group(1).replace("\\u0026", "&").replace("\\/", "/")
                options.append({
                    "value": "v:1080", "label": "高清视频",
                    "sub": "MP4 音画合一", "size": 0, "kind": "video",
                    "direct_url": vurl, "ext": "mp4",
                })
                stream_map["v:1080"] = [vurl]
            elif not is_embed_video:
                img_m = re.search(r'class="EmbeddedMediaImage"[^>]+src="([^"]+)"', html)
                if img_m:
                    import html as _html
                    iurl = _html.unescape(img_m.group(1))
                    thumb = thumb or iurl
                    options.append({
                        "value": "img:1", "label": "原图最高画质",
                        "sub": "JPG 无损原图", "size": 0, "kind": "image",
                        "direct_url": iurl, "ext": "jpg",
                    })
                    stream_map["img:1"] = [iurl]

        if not options:
            raise ValueError("未能从 Instagram 页面提取到公开媒体")

        canon_url = f"https://www.instagram.com/p/{code}/"
        res = {
            "url": canon_url,
            "title": title,
            "thumbnail": thumb,
            "uploader": uploader,
            "duration": 0,
            "extractor": "Instagram",
            "options": options,
            "_dy_streams": stream_map,
        }
        self.parsed[canon_url] = res
        self.parsed[url] = res
        self.parsed[f"ig_code:{code}"] = res
        return res

    def _parse_instagram_ydl(self, url):
        """使用 yt-dlp (process=False) 解析 Instagram 单视频/Reels、单图及多图/混合轮播贴文"""
        opts = {"quiet": True, "no_warnings": True, "logger": _QuietLogger()}
        try:
            info = self.run_ydl(url, opts, lambda y: y.extract_info(url, download=False, process=False))
        except Exception:
            return self._parse_instagram(url)

        if not isinstance(info, dict):
            return self._parse_instagram(url)

        code_m = re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv)/([A-Za-z0-9_-]{6,20})", url, re.I)
        code = code_m.group(1) if code_m else (info.get("id") or "")
        uploader = info.get("uploader") or info.get("channel") or info.get("uploader_id") or ""
        raw_desc = (info.get("description") or info.get("title") or "").strip()
        title = re.sub(r"\s+", " ", raw_desc)[:90] if raw_desc else f"Instagram_{code or 'media'}"
        thumb = info.get("thumbnail") or ""
        duration = info.get("duration") or 0
        options = []
        stream_map = {}

        def best_thumb_from(obj):
            thumbs = list(obj.get("thumbnails") or [])
            if thumbs:
                orig_w, orig_h = int(obj.get("width") or 0), int(obj.get("height") or 0)
                if not (orig_w and orig_h):
                    for t in thumbs:
                        cm = re.search(r"stp=c(\d+)\.(\d+)\.(\d+)\.(\d+)a", t.get("url") or "")
                        if cm:
                            cx, cy, cw, ch = int(cm.group(1)), int(cm.group(2)), int(cm.group(3)), int(cm.group(4))
                            orig_w, orig_h = cw + 2 * cx, ch + 2 * cy
                            break

                def thumb_score(idx_t):
                    idx, t = idx_t
                    u = t.get("url") or ""
                    w = int(t.get("width") or 0)
                    h = int(t.get("height") or 0)
                    if w and h:
                        return (w * h, idx)
                    has_crop = bool(re.search(r"stp=c\d+\.", u))
                    sm = re.search(r"_[sp](\d+)x(\d+)", u)
                    if not sm and not has_crop and u:
                        return (50_000_000, idx)
                    if sm:
                        sw, sh = int(sm.group(1)), int(sm.group(2))
                        area = sw * sh
                        return (area // 2 if has_crop else area, idx)
                    return (idx, idx)

                best_idx, best_t = max(enumerate(thumbs), key=thumb_score)
                bw = int(best_t.get("width") or 0) or orig_w
                bh = int(best_t.get("height") or 0) or orig_h
                return (best_t.get("url") or "", bw, bh)
            u = obj.get("thumbnail") or obj.get("display_url") or obj.get("url") or ""
            return (u, int(obj.get("width") or 0), int(obj.get("height") or 0))

        entries = list(info.get("entries") or []) if (info.get("_type") == "playlist" or info.get("entries")) else []
        if entries:
            for idx, ent in enumerate(entries, 1):
                if not isinstance(ent, dict):
                    continue
                t_url, tw, th = best_thumb_from(ent)
                if t_url and not thumb:
                    thumb = t_url
                fmts = list(ent.get("formats") or [])
                best_vurl = ""
                vw, vh = 0, 0
                for f in fmts:
                    furl = f.get("url") or ""
                    if not furl.startswith("http"):
                        continue
                    vcodec = f.get("vcodec")
                    acodec = f.get("acodec")
                    fw = int(f.get("width") or 0)
                    fh = int(f.get("height") or 0)
                    is_prog = (vcodec not in (None, "none") and acodec not in (None, "none")) or (
                        vcodec is None and acodec is None and "dash" not in str(f.get("format_id", "")).lower()
                    )
                    if is_prog or not best_vurl:
                        best_vurl = furl
                        vw, vh = fw, fh
                        if is_prog:
                            break
                if best_vurl:
                    val = f"v:p{idx}"
                    options.append({
                        "value": val,
                        "label": f"🎬 视频 P{idx}",
                        "sub": f"{vw}×{vh} · MP4 音画合一" if (vw and vh) else "MP4 音画合一",
                        "size": 0,
                        "kind": "video",
                        "direct_url": best_vurl,
                        "thumbnail": t_url or thumb,
                        "ext": "mp4",
                    })
                    stream_map[val] = [best_vurl]
                elif t_url:
                    val = f"img:{idx}"
                    options.append({
                        "value": val,
                        "label": f"🖼 原图 P{idx}" if len(entries) > 1 else "🖼 原图最高画质",
                        "sub": f"{tw}×{th} · JPG 无损原图" if (tw and th) else "JPG 无损原图",
                        "size": 0,
                        "kind": "image",
                        "direct_url": t_url,
                        "thumbnail": t_url,
                        "ext": "jpg",
                    })
                    stream_map[val] = [t_url]

            if len(options) > 1:
                all_urls = [o["direct_url"] for o in options if o.get("direct_url")]
                options.insert(0, {
                    "value": "img:all",
                    "label": f"📦 一键下载全部 ({len(options)}项)",
                    "sub": f"批量下载该贴文全部 {len(options)} 个视频/原图",
                    "size": 0,
                    "kind": "image",
                    "direct_url": all_urls[0] if all_urls else "",
                    "thumbnail": thumb or (all_urls[0] if all_urls else ""),
                    "urls": all_urls,
                    "ext": "jpg",
                })
        else:
            t_url, tw, th = best_thumb_from(info)
            if t_url:
                thumb = t_url
            best = {}
            direct_prog = {}
            for f in info.get("formats") or []:
                furl = f.get("url") or ""
                vcodec = f.get("vcodec")
                acodec = f.get("acodec")
                w = f.get("width")
                h = f.get("height")
                if furl.startswith("http") and (f.get("ext") == "mp4" or ".mp4" in furl) and f.get("protocol") in ("https", "http", None):
                    if (vcodec not in (None, "none") and acodec not in (None, "none")) or (
                        vcodec is None and acodec is None and "dash" not in str(f.get("format_id", "")).lower()
                    ):
                        p_short = min(w, h) if (w and h) else (h or w or 720)
                        if p_short not in direct_prog:
                            direct_prog[p_short] = furl
                if not h or vcodec in (None, "none"):
                    continue
                short = min(w, h) if (w and h) else h
                size = f.get("filesize") or f.get("filesize_approx") or 0
                cur = best.get(short)
                if not cur or size > cur["size"]:
                    best[short] = {"size": size, "fps": int(f.get("fps") or 0), "w": w or short, "h": h}
            for p_short, p_url in direct_prog.items():
                if p_short not in best:
                    best[p_short] = {"size": 0, "fps": 30, "w": p_short, "h": p_short}

            if best:
                fallback_direct = next(iter(direct_prog.values()), "")
                for short in sorted(best, reverse=True):
                    name = RES_NAMES.get(short, f"{short}P")
                    item = best[short]
                    dim_txt = f"{item['w']}×{item['h']}" if (item.get("w") and item.get("h") and item["w"] != item["h"]) else f"{short}p"
                    sub_txt = f"{dim_txt} · {item['fps']}fps" if item["fps"] else dim_txt
                    val = f"v:{short}"
                    opt = {
                        "value": val, "label": name, "sub": sub_txt,
                        "size": item["size"], "kind": "video", "ext": "mp4",
                        "thumbnail": thumb,
                    }
                    if short in direct_prog:
                        opt["direct_url"] = direct_prog[short]
                        stream_map[val] = [direct_prog[short]]
                    elif fallback_direct and len(best) == 1:
                        opt["direct_url"] = fallback_direct
                        stream_map[val] = [fallback_direct]
                    options.append(opt)
                if thumb:
                    options.append({
                        "value": "img:cover",
                        "label": "🖼 视频封面原图",
                        "sub": f"{tw}×{th} · JPG 高清封面" if (tw and th) else "JPG 高清封面",
                        "size": 0,
                        "kind": "image",
                        "direct_url": thumb,
                        "thumbnail": thumb,
                        "ext": "jpg",
                    })
                    stream_map["img:cover"] = [thumb]
                options.append({"value": "a:mp3", "label": "MP3", "sub": "仅音频 320k", "size": 0, "kind": "audio", "thumbnail": thumb})
                options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 原始音质", "size": 0, "kind": "audio", "thumbnail": thumb})
            elif t_url:
                options.append({
                    "value": "img:1",
                    "label": "🖼 原图最高画质",
                    "sub": f"{tw}×{th} · JPG 无损原图" if (tw and th) else "JPG 无损原图",
                    "size": 0,
                    "kind": "image",
                    "direct_url": t_url,
                    "thumbnail": t_url,
                    "ext": "jpg",
                })
                stream_map["img:1"] = [t_url]

        if not options:
            return self._parse_instagram(url)

        if thumb.startswith("http://"):
            thumb = "https://" + thumb[7:]
        canon_url = info.get("webpage_url") or (f"https://www.instagram.com/p/{code}/" if code else url)
        res = {
            "url": canon_url,
            "title": title,
            "thumbnail": thumb,
            "uploader": uploader,
            "duration": duration,
            "extractor": "Instagram",
            "options": options,
            "_dy_streams": stream_map,
        }
        self.parsed[canon_url] = res
        self.parsed[url] = res
        if code:
            self.parsed[f"ig_code:{code}"] = res
        return res

    def cache_from_extension(self, payload):
        """缓存浏览器插件嗅探到的媒体（如 Instagram 快拍 Stories / 贴文 / X 推文），供软件端直接解析下载"""
        if not isinstance(payload, dict) or not payload.get("url") or not payload.get("options"):
            return
        url = payload["url"].strip()
        options = []
        stream_map = {}
        for o in payload.get("options") or []:
            if not isinstance(o, dict) or not o.get("value"):
                continue
            d_url = o.get("direct_url") or o.get("url") or ""
            is_img = o.get("kind") == "image" or str(o["value"]).startswith("img:")
            opt = {
                "value": o["value"],
                "label": o.get("label") or o["value"],
                "sub": o.get("sub") or "",
                "size": int(o.get("size") or 0),
                "kind": o.get("kind") or ("image" if is_img else "video"),
                "direct_url": d_url,
                "thumbnail": o.get("thumbnail") or (d_url if is_img else (payload.get("thumbnail") or "")),
                "ext": o.get("ext") or ("jpg" if is_img else "mp4"),
            }
            if o.get("urls"):
                opt["urls"] = o["urls"]
            options.append(opt)
            if d_url and o["value"] != "img:all":
                stream_map[o["value"]] = [d_url]
        if not options:
            return
        res = {
            "url": url,
            "title": payload.get("title") or url,
            "thumbnail": payload.get("thumbnail") or "",
            "uploader": payload.get("uploader") or "",
            "duration": int(payload.get("duration") or 0),
            "extractor": payload.get("site") or "Browser",
            "options": options,
            "_dy_streams": stream_map,
        }
        self.parsed[url] = res
        self.parsed[url.rstrip("/")] = res
        self.parsed[url.rstrip("/") + "/"] = res
        if payload.get("igPk"):
            self.parsed[f"ig_pk:{payload['igPk']}"] = res
        if payload.get("igCode"):
            self.parsed[f"ig_code:{payload['igCode']}"] = res

    def _parse_bili_dynamic(self, url):
        """解析 B站 动态专栏 / 图文图集 / 视频动态 (/opus/:id, /dynamic/:id, t.bilibili.com/:id)"""
        m = (
            re.search(r"bilibili\.com/(?:opus|dynamic)/(\d+)", url, re.I)
            or re.search(r"t\.bilibili\.com/(?:detail/)?(\d+)", url, re.I)
        )
        if not m:
            raise ValueError("未能从 B站 动态链接中提取动态 ID")
        dyn_id = m.group(1)
        ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        # 获取匿名 buvid3/buvid4 Cookie，避免页面/接口触发 -352 风控
        cookie_hdr = ""
        try:
            spi = json.loads(op.open(urllib.request.Request(
                "https://api.bilibili.com/x/frontend/finger/spi", headers={"User-Agent": ua}
            ), timeout=8).read().decode("utf-8"))
            sd = spi.get("data") or {}
            parts = []
            if sd.get("b_3"):
                parts.append(f"buvid3={sd['b_3']}")
            if sd.get("b_4"):
                parts.append(f"buvid4={sd['b_4']}")
            cookie_hdr = "; ".join(parts)
        except Exception:
            pass

        author, face, title = "B站UP主", "", ""
        raw_photos = []
        archive_bvid = ""

        # 通道 1：优先解析 opus 页面 SSR 内嵌的 window.__INITIAL_STATE__（免登录且稳定绕开 -352）
        try:
            h_headers = {"User-Agent": ua, "Referer": "https://www.bilibili.com/"}
            if cookie_hdr:
                h_headers["Cookie"] = cookie_hdr
            html = op.open(urllib.request.Request(f"https://www.bilibili.com/opus/{dyn_id}", headers=h_headers), timeout=12).read().decode("utf-8", "ignore")
            sm = re.search(r"window\.__INITIAL_STATE__\s*=\s*(\{.*?\});\s*(?:\(function|</script>)", html, re.S)
            if sm:
                st = json.loads(sm.group(1))
                mods = (st.get("detail") or {}).get("modules") or []
                text_parts = []
                for mod in mods:
                    if not isinstance(mod, dict):
                        continue
                    ma = mod.get("module_author")
                    if isinstance(ma, dict):
                        author = ma.get("name") or author
                        face = (ma.get("face") or face).replace("http:", "https:")
                    mt = mod.get("module_title")
                    if isinstance(mt, dict) and mt.get("text"):
                        title = mt["text"].strip()
                    mtop = mod.get("module_top")
                    if isinstance(mtop, dict):
                        alb_pics = ((mtop.get("display") or {}).get("album") or {}).get("pics") or []
                        raw_photos.extend(alb_pics)
                    mc = mod.get("module_content")
                    if isinstance(mc, dict):
                        for para in (mc.get("paragraphs") or []):
                            if not isinstance(para, dict):
                                continue
                            if isinstance(para.get("pic"), dict):
                                raw_photos.extend(para["pic"].get("pics") or [])
                            if isinstance(para.get("text"), dict):
                                for nd in (para["text"].get("nodes") or []):
                                    w = (nd.get("word") or {}).get("words") if isinstance(nd, dict) else ""
                                    if w:
                                        text_parts.append(w)
                            if isinstance(para.get("link_card"), dict):
                                card = para["link_card"].get("card") or {}
                                ugc = card.get("ugc") or {}
                                if ugc.get("jump_url"):
                                    bvm = re.search(r"(BV[0-9A-Za-z]{10})", ugc["jump_url"])
                                    if bvm and not archive_bvid:
                                        archive_bvid = bvm.group(1)
                if not title and text_parts:
                    title = "".join(text_parts).strip()
        except Exception:
            pass

        # 通道 2：若 SSR 未提取到媒体，回退调用官方动态详情 API
        if not raw_photos and not archive_bvid:
            api_url = f"https://api.bilibili.com/x/polymer/web-dynamic/v1/detail?id={dyn_id}"
            a_headers = {"User-Agent": ua, "Referer": f"https://www.bilibili.com/opus/{dyn_id}"}
            if cookie_hdr:
                a_headers["Cookie"] = cookie_hdr
            resp = json.loads(op.open(urllib.request.Request(api_url, headers=a_headers), timeout=12).read().decode("utf-8"))
            if resp.get("code") != 0 or not (resp.get("data") or {}).get("item"):
                raise ValueError(f"B站 动态解析失败 (code={resp.get('code')})")

            def _extract_item(it):
                mods = it.get("modules") or {}
                a_mod = mods.get("module_author") or {}
                d_mod = mods.get("module_dynamic") or {}
                maj = d_mod.get("major") or {}
                mtype = maj.get("type") or ""
                opus_obj = maj.get("opus") or {}
                desc_obj = d_mod.get("desc") or {}
                a_name = a_mod.get("name") or "B站UP主"
                a_face = (a_mod.get("face") or "").replace("http:", "https:")
                r_title = (opus_obj.get("title") or (opus_obj.get("summary") or {}).get("text") or desc_obj.get("text") or "").strip()
                pics, bvid = [], ""
                if mtype == "MAJOR_TYPE_DRAW" and (maj.get("draw") or {}).get("items"):
                    pics.extend(maj["draw"]["items"])
                elif mtype == "MAJOR_TYPE_OPUS" and opus_obj.get("pics"):
                    pics.extend(opus_obj["pics"])
                elif mtype == "MAJOR_TYPE_ARCHIVE" and (maj.get("archive") or {}).get("bvid"):
                    bvid = maj["archive"]["bvid"]
                return a_name, a_face, r_title, pics, bvid

            item = resp["data"]["item"]
            author, face, title, raw_photos, archive_bvid = _extract_item(item)
            if not raw_photos and not archive_bvid and isinstance(item.get("orig"), dict):
                o_author, o_face, o_title, o_pics, o_bvid = _extract_item(item["orig"])
                raw_photos, archive_bvid = o_pics, o_bvid
                if not face:
                    face = o_face
                if o_title and not title:
                    title = o_title

        title = re.sub(r"\s+", " ", title or "").strip()[:90] or f"{author}的动态"

        # 视频动态直接走 yt-dlp 标准解析（可解锁 4K/1080P/字幕/音频）
        if archive_bvid and not raw_photos:
            vdata = self.parse(f"https://www.bilibili.com/video/{archive_bvid}")
            self.parsed[url] = vdata
            return vdata

        photos = []
        seen = set()
        for it in raw_photos:
            src = (it.get("src") or it.get("url") or "").strip()
            if not src:
                continue
            clean_url = re.sub(r"@.*$", "", src.replace("http:", "https:"))
            if clean_url in seen:
                continue
            seen.add(clean_url)
            low = clean_url.lower()
            ext = "png" if ".png" in low else ("webp" if ".webp" in low else ("gif" if ".gif" in low else "jpg"))
            w = int(it.get("width") or 0)
            h = int(it.get("height") or 0)
            sz = float(it.get("size") or 0)
            size_bytes = int(sz) if sz > 10000 else int(sz * 1024)
            photos.append({"url": clean_url, "w": w, "h": h, "size": size_bytes, "ext": ext})

        if not photos:
            raise ValueError("该 B站 动态中未包含图片或视频媒体")

        options = []
        dy_streams = {}
        if len(photos) > 1:
            options.append({
                "value": "img:all",
                "label": f"📦 一键下载全部 ({len(photos)}张)",
                "sub": f"共 {len(photos)} 张无损原图",
                "size": sum(p["size"] for p in photos),
                "kind": "image",
                "thumbnail": photos[0]["url"],
            })
        for idx, p in enumerate(photos, 1):
            val = f"img:{idx}"
            dim = f"{p['w']}×{p['h']} · " if p["w"] and p["h"] else ""
            options.append({
                "value": val,
                "label": f"🖼 原图 P{idx}" if len(photos) > 1 else "🖼 原图最高画质",
                "sub": f"{dim}{p['ext'].upper()} 无损原图",
                "size": p["size"],
                "kind": "image",
                "direct_url": p["url"],
                "thumbnail": p["url"],
            })
            dy_streams[val] = [p["url"]]

        canon_url = f"https://www.bilibili.com/opus/{dyn_id}"
        data = {
            "url": canon_url,
            "title": title,
            "thumbnail": photos[0]["url"] or face,
            "uploader": author,
            "duration": 0,
            "extractor": "Bilibili 动态",
            "options": options,
            "_dy_streams": dy_streams,
        }
        self.parsed[canon_url] = data
        self.parsed[url] = data
        return data

    # ---- 解析 ----
    def parse(self, url):
        url = extract_url_from_text(url)
        if is_douyin_url(url):
            return self._parse_douyin(url)
        if re.search(r"(?:bilibili\.com/(?:opus|dynamic)/|t\.bilibili\.com/(?:detail/)?)\d+", url, re.I):
            return self._parse_bili_dynamic(url)
        if re.search(r"(?:x\.com|twitter\.com)/[^/]+/status/\d+", url, re.I):
            try:
                return self._parse_x_tweet(url)
            except Exception:
                pass
        # Instagram 快拍 (Stories) 优先使用插件同步缓存或 yt-dlp
        story_m = re.search(r"instagram\.com/stories/([^/?#]+)(?:/(\d+))?", url, re.I)
        if story_m:
            spk = story_m.group(2) or ""
            cached = (
                (self.parsed.get(f"ig_pk:{spk}") if spk else None)
                or self.parsed.get(url)
                or self.parsed.get(url.rstrip("/"))
                or self.parsed.get(url.rstrip("/") + "/")
            )
            if cached:
                return cached
            try:
                return self._parse_instagram_ydl(url)
            except Exception:
                raise ValueError("Instagram 快拍 (Stories) 需要登录态，请先在已安装插件的浏览器中打开该快拍页面，即可在插件或软件端直接下载")
        is_ig = bool(re.search(r"instagram\.com/(?:[^/]+/)?(?:p|reel|reels|tv)/[A-Za-z0-9_-]+", url, re.I))
        if is_ig:
            return self._parse_instagram_ydl(url)
        opts = {"quiet": True, "no_warnings": True, "noplaylist": True, "logger": _QuietLogger()}
        try:
            info = self.run_ydl(url, opts, lambda y: y.extract_info(url, download=False))
        except Exception:
            if is_ig:
                return self._parse_instagram(url)
            raise
        if info.get("_type") == "playlist" and info.get("entries"):
            entries = list(info["entries"])
            if entries:
                info = entries[0]
        best = {}
        direct_prog = {}
        for f in info.get("formats") or []:
            furl = f.get("url") or ""
            vcodec = f.get("vcodec")
            acodec = f.get("acodec")
            w = f.get("width")
            h = f.get("height")
            # 识别音画合一的渐进式 MP4 直链（供浏览器插件直接下载）
            if furl.startswith("http") and (f.get("ext") == "mp4" or ".mp4" in furl) and f.get("protocol") in ("https", "http", None):
                if (vcodec not in (None, "none") and acodec not in (None, "none")) or (vcodec is None and acodec is None and "dash" not in str(f.get("format_id", "")).lower()):
                    p_short = min(w, h) if (w and h) else (h or w or 720)
                    if p_short not in direct_prog:
                        direct_prog[p_short] = furl
            if not h or vcodec in (None, "none"):
                continue
            short = min(w, h) if (w and h) else h
            size = f.get("filesize") or f.get("filesize_approx") or 0
            cur = best.get(short)
            if not cur or size > cur["size"]:
                best[short] = {"size": size, "fps": int(f.get("fps") or 0), "w": w or short, "h": h}
        for p_short, p_url in direct_prog.items():
            if p_short not in best:
                best[p_short] = {"size": 0, "fps": 30, "w": p_short, "h": p_short}
        if not best and is_ig:
            return self._parse_instagram(url)
        options = []
        fallback_direct = next(iter(direct_prog.values()), "")
        for short in sorted(best, reverse=True):
            name = RES_NAMES.get(short, f"{short}P")
            item = best[short]
            dim_txt = f"{item['w']}×{item['h']}" if (item.get("w") and item.get("h") and item["w"] != item["h"]) else f"{short}p"
            sub_txt = f"{dim_txt} · {item['fps']}fps" if item["fps"] else dim_txt
            opt = {
                "value": f"v:{short}", "label": name, "sub": sub_txt,
                "size": item["size"], "kind": "video",
            }
            if short in direct_prog:
                opt["direct_url"] = direct_prog[short]
            elif is_ig and fallback_direct and len(best) == 1:
                opt["direct_url"] = fallback_direct
            options.append(opt)
        options.append({"value": "a:mp3", "label": "MP3", "sub": "仅音频 320k", "size": 0, "kind": "audio"})
        options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 原始音质", "size": 0, "kind": "audio"})
        options.append({"value": "a:flac", "label": "FLAC", "sub": "仅音频 无损", "size": 0, "kind": "audio"})
        thumb = info.get("thumbnail") or ""
        if thumb.startswith("http://"):
            thumb = "https://" + thumb[7:]
        raw_title = info.get("title") or info.get("fulltitle") or info.get("description") or "未知标题"
        clean_title = html.unescape(re.sub(r"\s+", " ", str(raw_title)).strip()) or "未知标题"
        data = {
            "url": info.get("webpage_url") or url,
            "title": clean_title,
            "thumbnail": thumb,
            "uploader": html.unescape(str(info.get("uploader") or info.get("channel") or info.get("uploader_id") or "")),
            "duration": info.get("duration") or 0,
            "extractor": info.get("extractor_key") or "",
            "options": options,
        }
        self.parsed[data["url"]] = data
        self.parsed[url] = data
        return data

    # ---- 任务操作 ----
    def add_task(self, url, value, label, direct_url="", custom_title="", batch_index=0, batch_subfolder=None,
                 dash_video_url="", dash_audio_url=""):
        p = self.parsed.get(url) or self.parsed.get(url.rstrip("/")) or self.parsed.get(url.rstrip("/") + "/") or {}
        streams = p.get("_dy_streams") or {}
        use_sub = bool(self.settings.get("batch_subfolder", True)) if batch_subfolder is None else bool(batch_subfolder)
        if value == "img:all" and not direct_url:
            sub_opts = [
                o for o in (p.get("options") or [])
                if o.get("value") and o.get("value") != "img:all" and not str(o.get("value")).startswith("a:") and o.get("direct_url")
            ]
            if sub_opts:
                first_id = ""
                base_title = custom_title or p.get("title") or url
                for idx, o in enumerate(sub_opts, 1):
                    sub_lbl = f"P{idx}" if use_sub else (re.sub(r"^[^\w\u4e00-\u9fff]+", "", o.get("label") or o["value"]).strip() or f"P{idx}")
                    tid = self.add_task(
                        url, o["value"], sub_lbl,
                        direct_url=o.get("direct_url") or "",
                        custom_title=base_title,
                        batch_index=idx,
                        batch_subfolder=use_sub,
                    )
                    if not first_id:
                        first_id = tid
                return first_id
        if direct_url:
            direct_urls = [direct_url]
        elif value in streams:
            direct_urls = streams[value]
        elif is_douyin_url(url) and streams:
            direct_urls = next(iter(streams.values()), [])
        else:
            direct_urls = []
        title_str = html.unescape(str(custom_title or p.get("title", url)))
        b_idx = int(batch_index or 0)
        in_sub = bool(b_idx > 0 and use_sub)
        if in_sub:
            safe_folder = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", title_str).strip(" ._")[:80] or "batch_download"
            out_dir = os.path.join(self.settings["save_dir"], safe_folder)
        else:
            out_dir = self.settings["save_dir"]
        t = {
            "id": uuid.uuid4().hex[:12], "url": url,
            "title": title_str, "thumbnail": p.get("thumbnail", ""),
            "uploader": p.get("uploader", ""), "label": label, "choice": value,
            "out_dir": out_dir, "status": "queued", "progress": 0,
            "downloaded": 0, "total": 0, "speed": 0, "eta": None, "error": "",
            "files": [], "flag": None, "created_at": time.time(), "phase": "",
            "direct_urls": direct_urls,
            "dash_video_url": dash_video_url or "",
            "dash_audio_url": dash_audio_url or "",
            "batch_index": b_idx,
            "batch_subfolder": in_sub,
        }
        with self.lock:
            self.tasks.append(t)
            self._save_tasks()
        self.schedule()
        return t["id"]

    def _find(self, tid):
        for t in self.tasks:
            if t["id"] == tid:
                return t
        return None

    def pause(self, tid):
        with self.lock:
            t = self._find(tid)
            if not t:
                return
            if t["status"] == "queued":
                t["status"] = "paused"
            elif t["status"] == "downloading":
                t["flag"] = "pause"
            self._save_tasks()

    def resume(self, tid):
        with self.lock:
            t = self._find(tid)
            if t and t["status"] in ("paused", "error"):
                t.update(status="queued", error="", flag=None)
                self._save_tasks()
        self.schedule()

    def cancel(self, tid):
        with self.lock:
            t = self._find(tid)
            if not t:
                return
            if t["status"] in ACTIVE:
                t["flag"] = "cancel"  # 由下载线程收尾
                return
            self.tasks.remove(t)
            self._save_tasks()
        self._cleanup(t)

    def pause_all(self):
        for t in list(self.tasks):
            if t["status"] in ("queued", "downloading"):
                self.pause(t["id"])

    def resume_all(self):
        for t in list(self.tasks):
            if t["status"] in ("paused", "error"):
                self.resume(t["id"])

    def _cleanup(self, t):
        """删除未完成的临时文件"""
        for f in t.get("files") or []:
            for p in (f, f + ".part", f + ".ytdl") + tuple(glob.glob(glob.escape(f) + ".part-Frag*")):
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass

    def schedule(self):
        with self.lock:
            running = sum(1 for t in self.tasks if t["status"] in ACTIVE)
            limit = int(self.settings.get("max_concurrent", 2))  # 0 表示不限并发
            for t in self.tasks:
                if limit > 0 and running >= limit:
                    break
                if t["status"] == "queued":
                    t.update(status="downloading", flag=None, phase="准备中")
                    running += 1
                    threading.Thread(target=self._worker, args=(t,), daemon=True).start()

    # ---- 下载线程 ----
    def _hook(self, t):
        def hook(d):
            if t.get("flag"):
                raise TaskAborted(t["flag"])
            fn = d.get("filename")
            if fn and fn not in t["files"]:
                t["files"].append(fn)
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                vcodec = (d.get("info_dict") or {}).get("vcodec")
                t.update(
                    downloaded=done, total=total,
                    progress=round(done / total * 100, 1) if total else 0,
                    speed=d.get("speed") or 0, eta=d.get("eta"),
                    phase="音频" if vcodec in (None, "none") else "视频",
                )
        return hook

    def _pp_hook(self, t):
        names = {"Merger": "合并音视频", "FFmpegMerger": "合并音视频",
                 "FFmpegExtractAudio": "转换音频", "MoveFiles": "整理文件",
                 "FFmpegEmbedSubtitle": "内嵌字幕", "FFmpegSubtitlesConvertor": "转换字幕",
                 "FFmpegMetadata": "写入元数据", "EmbedThumbnail": "写入封面"}

        def hook(d):
            if d["status"] == "started":
                t.update(status="processing", phase=names.get(d.get("postprocessor"), "处理中"),
                         speed=0, eta=None)
        return hook

    def _name_base(self, t):
        tpl = self.settings.get("filename_template") or "title"
        safe_title = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", t.get("title") or "").strip(" ._")[:80] or "media_file"
        safe_up = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", t.get("uploader") or "").strip(" ._")[:36] or "未知作者"
        day = time.strftime("%Y-%m-%d")
        if tpl == "uploader_title":
            return f"{safe_up} - {safe_title}"
        if tpl == "date_title":
            return f"{day}_{safe_title}"
        if tpl == "date_uploader_title":
            return f"{day}_{safe_up}_{safe_title}"
        return safe_title

    def _build_opts(self, t):
        kind, val = t["choice"].split(":", 1)
        tpl_key = self.settings.get("filename_template") or "title"
        tpl_base = FILENAME_TEMPLATES.get(tpl_key, FILENAME_TEMPLATES["title"])
        sub_mode = self.settings.get("download_subs") or "none"
        sub_langs = [x.strip() for x in (self.settings.get("sub_langs") or "zh-Hans,zh-CN,zh,en").split(",") if x.strip()]
        save_thumb = bool(self.settings.get("save_thumbnail", False))
        embed_meta = bool(self.settings.get("embed_metadata", True))

        opts = {
            "noplaylist": True, "ffmpeg_location": FFMPEG,
            "paths": {"home": t["out_dir"]}, "windowsfilenames": True,
            "quiet": True, "noprogress": True, "no_warnings": True, "logger": _QuietLogger(),
            "retries": 10, "fragment_retries": 10, "continuedl": True,
            "progress_hooks": [self._hook(t)], "postprocessor_hooks": [self._pp_hook(t)],
        }
        pps = []
        if save_thumb:
            opts["writethumbnail"] = True

        if kind == "v":
            hm = re.match(r"(\d+)", str(val))
            h = int(hm.group(1)) if hm else 1080
            tag = RES_NAMES.get(h, f"{h}P")
            opts["format"] = (
                f"bestvideo[height={h}]+bestaudio[ext=m4a]/"
                f"bestvideo[width={h}]+bestaudio[ext=m4a]/"
                f"bestvideo[height={h}]+bestaudio/"
                f"bestvideo[width={h}]+bestaudio/"
                f"best[height<={h}]/best[width<={h}]/best"
            )
            opts["merge_output_format"] = "mp4"
            opts["outtmpl"] = f"{tpl_base} [{tag}].%(ext)s"
            if sub_mode in ("srt", "embed"):
                opts["writesubtitles"] = True
                opts["writeautomaticsub"] = True
                opts["subtitleslangs"] = sub_langs or ["zh-Hans", "zh-CN", "zh", "en"]
                opts["subtitlesformat"] = "srt/vtt/best"
                if sub_mode == "srt":
                    pps.append({"key": "FFmpegSubtitlesConvertor", "format": "srt"})
                else:
                    pps.append({"key": "FFmpegEmbedSubtitle"})
            if embed_meta:
                pps.append({"key": "FFmpegMetadata"})
        else:
            opts["outtmpl"] = f"{tpl_base}.%(ext)s"
            afmt = val if val in ("mp3", "m4a", "flac") else (self.settings.get("audio_format") or "mp3")
            if afmt == "mp3":
                opts["format"] = "bestaudio/best"
                pps.append({"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "320"})
            elif afmt == "flac":
                opts["format"] = "bestaudio/best"
                pps.append({"key": "FFmpegExtractAudio", "preferredcodec": "flac", "preferredquality": "0"})
            else:
                opts["format"] = "bestaudio[ext=m4a]/bestaudio"
                pps.append({"key": "FFmpegExtractAudio", "preferredcodec": "m4a", "preferredquality": "0"})
            if embed_meta:
                pps.append({"key": "FFmpegMetadata"})
                opts["writethumbnail"] = True
                pps.append({"key": "EmbedThumbnail", "already_have_thumbnail": save_thumb})
        if pps:
            opts["postprocessors"] = pps
        return opts

    def _download_douyin_task(self, t):
        kind, val = t["choice"].split(":", 1)
        safe_title = self._name_base(t)
        urls = list(t.get("direct_urls") or [])
        first_url = urls[0] if urls else ""
        b_idx = int(t.get("batch_index") or 0)
        in_sub = bool(t.get("batch_subfolder") and b_idx > 0)

        if kind == "img":
            fmt_m = re.search(r"format=([a-zA-Z0-9]+)", first_url)
            if fmt_m:
                ext = fmt_m.group(1).lower()
            else:
                path_ext_m = re.search(r"\.(png|webp|gif|jpeg|jpg)(?:[?#]|$)", first_url, re.I)
                ext = path_ext_m.group(1).lower().replace("jpeg", "jpg") if path_ext_m else "jpg"
            if in_sub:
                file_path = os.path.join(t["out_dir"], f"P{b_idx}.{ext}")
            elif b_idx > 0:
                file_path = os.path.join(t["out_dir"], f"{safe_title} [P{b_idx}].{ext}")
            else:
                if val == "cover":
                    tag = "封面原图"
                elif val.isdigit():
                    tag = f"原图P{val}"
                else:
                    tag = "原图"
                file_path = os.path.join(t["out_dir"], f"{safe_title} [{tag}].{ext}")
        else:
            if in_sub:
                file_path = os.path.join(t["out_dir"], f"P{b_idx}.mp4")
            elif b_idx > 0:
                file_path = os.path.join(t["out_dir"], f"{safe_title} [P{b_idx}].mp4")
            else:
                if kind == "v" and val.isdigit():
                    tag = RES_NAMES.get(int(val), f"{val}P")
                elif kind == "v" and val.lower().startswith("p") and val[1:].isdigit():
                    tag = f"视频P{val[1:]}"
                else:
                    tag = val.upper()
                base_name = f"{safe_title} [{tag}]" if kind == "v" else safe_title
                file_path = os.path.join(t["out_dir"], f"{base_name}.mp4")

        part_path = file_path + ".part"
        if file_path not in t["files"]:
            t["files"].append(file_path)

        haystack = t["url"] + " " + first_url
        is_ig = bool(re.search(r"(?:instagram\.com|cdninstagram\.com|fbcdn\.net)", haystack, re.I))
        is_x = bool(re.search(r"(?:x\.com|twitter\.com|twimg\.com)", haystack, re.I))
        is_bili = bool(re.search(r"(?:bilibili\.com|hdslb\.com|bilivideo\.com|bilivideo\.cn|mountaintoys)", haystack, re.I))
        if is_bili and urls:
            urls = [c for u in urls for c in _bili_url_candidates(u)]
        is_foreign = is_x or is_ig
        referer = "https://www.instagram.com/" if is_ig else (
            "https://x.com/" if is_x else ("https://www.bilibili.com/" if is_bili else "https://www.douyin.com/")
        )
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Referer": referer,
        }

        def try_download(url_list):
            last_err = None
            openers = [urllib.request.build_opener(), urllib.request.build_opener(urllib.request.ProxyHandler({}))] if is_foreign else [urllib.request.build_opener(urllib.request.ProxyHandler({}))]
            for u in url_list:
                for op in openers:
                    try:
                        existing = os.path.getsize(part_path) if os.path.exists(part_path) else 0
                        req_headers = dict(headers)
                        if existing > 0:
                            req_headers["Range"] = f"bytes={existing}-"
                        resp = op.open(urllib.request.Request(u, headers=req_headers), timeout=20)
                        code = getattr(resp, "status", 200)
                        if code == 200:
                            existing = 0
                        cl = int(resp.headers.get("Content-Length") or 0)
                        total = (existing + cl) if cl else t.get("total", 0)
                        mode = "ab" if existing > 0 else "wb"
                        done = existing
                        t0 = time.time()
                        s0 = done
                        t.update(phase="原图" if kind == "img" else "视频", total=total, downloaded=done)
                        with open(part_path, mode) as f:
                            while True:
                                if t.get("flag"):
                                    raise TaskAborted(t["flag"])
                                chunk = resp.read(65536)
                                if not chunk:
                                    break
                                f.write(chunk)
                                done += len(chunk)
                                dt = max(0.001, time.time() - t0)
                                spd = (done - s0) / dt
                                rem = int((total - done) / spd) if spd > 0 and total > done else None
                                t.update(
                                    downloaded=done, total=total,
                                    progress=round(done / total * 100, 1) if total else 0,
                                    speed=spd, eta=rem,
                                )
                        os.replace(part_path, file_path)
                        return
                    except TaskAborted:
                        raise
                    except Exception as e:
                        last_err = e
            raise last_err or RuntimeError("直链下载失败")

        try:
            if not urls:
                raise RuntimeError("refresh")
            try_download(urls)
        except TaskAborted:
            raise
        except Exception:
            # CDN 直链过期时自动重新获取一次
            if is_x:
                info = self._parse_x_tweet(t["url"])
            elif is_ig:
                info = self._parse_instagram_ydl(t["url"])
            elif is_bili:
                info = self._parse_bili_dynamic(t["url"])
            else:
                info = self._parse_douyin(t["url"])
            streams = info.get("_dy_streams") or {}
            urls = streams.get(t["choice"]) or (next(iter(streams.values()), []) if streams else [])
            t["direct_urls"] = urls
            try_download(urls)

        if kind == "img":
            return file_path

        if kind == "a":
            t.update(status="processing", phase="转换音频", speed=0, eta=None)
            afmt = val if val in ("mp3", "m4a", "flac") else (self.settings.get("audio_format") or "mp3")
            out_audio = os.path.join(t["out_dir"], f"{safe_title}.{afmt}")
            cmd = [FFMPEG, "-y", "-i", file_path, "-vn"]
            if self.settings.get("embed_metadata", True):
                if t.get("title"):
                    cmd += ["-metadata", f"title={t['title']}"]
                if t.get("uploader"):
                    cmd += ["-metadata", f"artist={t['uploader']}"]
            if afmt == "mp3":
                cmd += ["-acodec", "libmp3lame", "-b:a", "320k", out_audio]
            elif afmt == "flac":
                cmd += ["-acodec", "flac", out_audio]
            else:
                cmd += ["-acodec", "aac", "-b:a", "192k", out_audio]
            subprocess.run(cmd, check=True, creationflags=0x08000000 if os.name == "nt" else 0)
            try:
                os.remove(file_path)
            except OSError:
                pass
            return out_audio

        if not is_x and not is_ig and not is_bili:
            # 抖音 1080P 常使用 HE-AACv2 (SBR+PS) 音轨并把音轨排在 Stream #0:0，
            # Windows 自带播放器无法解码 HE-AACv2 会导致静音，因此重封装为视频在前 + 标准 AAC-LC 音轨
            t.update(status="processing", phase="优化音轨兼容性", speed=0, eta=None)
            fixed_path = file_path + ".fixed.mp4"
            try:
                cmd = [
                    FFMPEG, "-y", "-i", file_path,
                    "-map", "0:v:0", "-map", "0:a:0?",
                    "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", fixed_path,
                ]
                subprocess.run(cmd, check=True, creationflags=0x08000000 if os.name == "nt" else 0)
                os.replace(fixed_path, file_path)
            except Exception:
                try:
                    if os.path.exists(fixed_path):
                        os.remove(fixed_path)
                except OSError:
                    pass
        return file_path

    def _download_bili_dash_task(self, t):
        """下载浏览器插件传入的 B站 DASH 音视频双流（自动绕开 PCDN 节点并用 FFmpeg 无损混流）"""
        safe_base = self._name_base(t)
        tag = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", str(t.get("label") or "1080P")).strip() or "1080P"
        out_path = os.path.join(t["out_dir"], f"{safe_base} [{tag}].mp4")
        v_tmp = out_path + ".v.m4s"
        a_tmp = out_path + ".a.m4s"
        for f in (out_path, v_tmp, a_tmp):
            if f not in t["files"]:
                t["files"].append(f)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
        }
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))

        def _dl_stream(raw_url, dst, phase_name, pct_base, pct_span):
            cands = _bili_url_candidates(raw_url)
            part = dst + ".part"
            last_err = None
            for u in cands:
                try:
                    existing = os.path.getsize(part) if os.path.exists(part) else 0
                    hdr = dict(headers)
                    if existing > 0:
                        hdr["Range"] = f"bytes={existing}-"
                    resp = op.open(urllib.request.Request(u, headers=hdr), timeout=20)
                    if getattr(resp, "status", 200) == 200:
                        existing = 0
                    cl = int(resp.headers.get("Content-Length") or 0)
                    total = (existing + cl) if cl else 0
                    done = existing
                    t0, s0 = time.time(), done
                    t.update(phase=phase_name, total=total, downloaded=done)
                    with open(part, "ab" if existing > 0 else "wb") as f:
                        while True:
                            if t.get("flag"):
                                raise TaskAborted(t["flag"])
                            chunk = resp.read(65536)
                            if not chunk:
                                break
                            f.write(chunk)
                            done += len(chunk)
                            dt = max(0.001, time.time() - t0)
                            spd = (done - s0) / dt
                            rem = int((total - done) / spd) if spd > 0 and total > done else None
                            ratio = (done / total) if total else 0
                            t.update(
                                downloaded=done, total=total,
                                progress=round(pct_base + ratio * pct_span, 1),
                                speed=spd, eta=rem,
                            )
                    os.replace(part, dst)
                    return
                except TaskAborted:
                    raise
                except Exception as e:
                    last_err = e
            raise last_err or RuntimeError(f"B站 {phase_name}流下载失败")

        _dl_stream(t["dash_video_url"], v_tmp, "视频流", 0.0, 82.0)
        _dl_stream(t["dash_audio_url"], a_tmp, "音频流", 82.0, 16.0)

        t.update(status="processing", phase="合并音视频", progress=99.0, speed=0, eta=None)
        cmd = [FFMPEG, "-y", "-i", v_tmp, "-i", a_tmp, "-c", "copy", "-movflags", "+faststart"]
        if self.settings.get("embed_metadata", True):
            if t.get("title"):
                cmd += ["-metadata", f"title={t['title']}"]
            if t.get("uploader"):
                cmd += ["-metadata", f"artist={t['uploader']}"]
        cmd.append(out_path)
        subprocess.run(cmd, check=True, creationflags=0x08000000 if os.name == "nt" else 0)
        for tmp in (v_tmp, a_tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        return out_path

    def _run_ydl_download(self, t):
        """执行 yt-dlp 下载；对 B站 链接自动重写 PCDN 节点至官方高速 UPOS 镜像，规避 SSL EOF 断流"""
        is_bili = bool(re.search(r"(?:bilibili\.com|b23\.tv)", t["url"], re.I))
        if not is_bili:
            info = self.run_ydl(t["url"], self._build_opts(t), lambda y: y.extract_info(t["url"], download=True))
            reqs = (info or {}).get("requested_downloads") or []
            return reqs[-1].get("filepath") or reqs[-1].get("_filename") or "" if reqs else ""

        last_err = None
        for mirror in BILI_UPOS_MIRRORS[:3]:
            try:
                def _do(y, m=mirror):
                    info = y.extract_info(t["url"], download=False)
                    if info and info.get("_type") == "playlist" and info.get("entries"):
                        entries = list(info["entries"])
                        if entries:
                            info = entries[0]
                    _sanitize_bili_info(info, m)
                    return y.process_ie_result(info, download=True)

                info = self.run_ydl(t["url"], self._build_opts(t), _do)
                reqs = (info or {}).get("requested_downloads") or []
                return reqs[-1].get("filepath") or reqs[-1].get("_filename") or "" if reqs else ""
            except TaskAborted:
                raise
            except Exception as e:
                last_err = e
                msg = str(e).lower()
                if not any(k in msg for k in ("ssl", "eof", "connection", "timeout", "reset", "403", "502", "503")):
                    raise
        raise last_err

    def _worker(self, t):
        try:
            os.makedirs(t["out_dir"], exist_ok=True)
            if t.get("dash_video_url") and t.get("dash_audio_url"):
                try:
                    path = self._download_bili_dash_task(t)
                except TaskAborted:
                    raise
                except Exception:
                    # 浏览器传来的 DASH 签名直链若已过期，自动回退 yt-dlp 镜像通道重新拉取
                    path = self._run_ydl_download(t)
            elif is_douyin_url(t["url"]) or t.get("direct_urls"):
                path = self._download_douyin_task(t)
            else:
                path = self._run_ydl_download(t)
            size = os.path.getsize(path) if path and os.path.exists(path) else t.get("total", 0)
            with self.lock:
                if t in self.tasks:
                    self.tasks.remove(t)
                self.history.insert(0, {
                    "id": t["id"], "url": t["url"], "title": t["title"],
                    "thumbnail": t["thumbnail"], "uploader": t.get("uploader", ""),
                    "label": t["label"], "path": path, "size": size,
                    "finished_at": time.time(),
                })
                self._save_history()
                self._save_tasks()
            self.toast(f"下载完成：{t['title']}", "success")
            self._notify_complete(t["title"])
        except Exception as e:
            flag = t.get("flag")
            with self.lock:
                if flag == "pause":
                    t.update(status="paused", speed=0, eta=None, flag=None)
                elif flag == "cancel":
                    if t in self.tasks:
                        self.tasks.remove(t)
                else:
                    t.update(status="error", error=clean_error(e), speed=0, eta=None, flag=None)
                    self.toast(f"下载失败：{t['title']}", "error")
                self._save_tasks()
            if flag == "cancel":
                time.sleep(0.3)
                self._cleanup(t)
        finally:
            self.schedule()

    def batch_add_tasks(self, text, preset="best"):
        """批量解析多行链接并按预设画质加入下载队列"""
        urls = []
        seen = set()
        for line in (text or "").splitlines():
            s = line.strip()
            if not s:
                continue
            u = extract_url_from_text(s)
            if re.match(r"^https?://", u, re.I) and u not in seen:
                seen.add(u)
                urls.append(u)
        if not urls:
            return {"ok": False, "error": "未检测到有效链接，请每行粘贴一条 http/https 链接"}

        def _pick_opt(opts):
            if not opts:
                return None
            if preset == "audio":
                afmt = self.settings.get("audio_format") or "mp3"
                return (
                    next((o for o in opts if o.get("value") == f"a:{afmt}"), None)
                    or next((o for o in opts if str(o.get("value", "")).startswith("a:")), None)
                    or opts[0]
                )
            if preset in ("1080", "720"):
                cap = int(preset)
                vids = []
                for o in opts:
                    v = str(o.get("value") or "")
                    if v.startswith("v:") and v[2:].isdigit():
                        vids.append((int(v[2:]), o))
                under = [o for h, o in sorted(vids, reverse=True) if h <= cap]
                if under:
                    return under[0]
                if vids:
                    return sorted(vids, reverse=True)[-1][1]
            # preset == "best" 或无视频项（图集等）
            return opts[0]

        def _worker_batch():
            ok_n, fail_n = 0, 0
            for idx, u in enumerate(urls, 1):
                try:
                    info = self.parse(u)
                    opt = _pick_opt(info.get("options") or [])
                    if not opt:
                        raise ValueError("无可下载项")
                    self.add_task(info["url"], opt["value"], opt["label"])
                    ok_n += 1
                except Exception as e:
                    fail_n += 1
                    self.toast(f"批量解析失败 ({idx}/{len(urls)})：{clean_error(e)}", "error")
            self.toast(f"批量导入完成：成功加入 {ok_n} 条，失败 {fail_n} 条", "success" if ok_n else "error")

        threading.Thread(target=_worker_batch, daemon=True).start()
        return {"ok": True, "count": len(urls)}

    def update_ytdlp_core(self):
        """从 PyPI 拉取最新版 yt-dlp 纯 Python wheel 至数据目录，校验 SHA256 后重启即生效"""
        cur_ver = getattr(yt_dlp.version, "__version__", "unknown")
        api_url = "https://pypi.org/pypi/yt-dlp/json"
        proxy = self.pick_proxy(api_url)
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))

        meta = None
        last_err = None
        for op in openers:
            try:
                req = urllib.request.Request(api_url, headers={"User-Agent": f"WZDownloader/{APP_VERSION}"})
                meta = json.loads(op.open(req, timeout=15).read().decode("utf-8"))
                break
            except Exception as e:
                last_err = e
        if not meta:
            return {"ok": False, "error": f"无法连接 PyPI 检查更新：{clean_error(last_err)}"}

        latest = (meta.get("info") or {}).get("version") or ""
        if not latest:
            return {"ok": False, "error": "未能获取最新版本号"}
        if latest == cur_ver:
            return {"ok": True, "updated": False, "version": cur_ver, "msg": f"当前解析内核已是最新版 (yt-dlp {cur_ver})"}

        whl_info = next(
            (u for u in (meta.get("urls") or []) if u.get("packagetype") == "bdist_wheel" and str(u.get("filename", "")).endswith("py3-none-any.whl")),
            None,
        )
        if not whl_info or not whl_info.get("url"):
            return {"ok": False, "error": f"未找到 yt-dlp {latest} 的通用安装内核包"}

        whl_url = whl_info["url"]
        expect_sha = (whl_info.get("digests") or {}).get("sha256") or ""
        data = None
        for op in openers:
            try:
                req = urllib.request.Request(whl_url, headers={"User-Agent": f"WZDownloader/{APP_VERSION}"})
                data = op.open(req, timeout=60).read()
                if data:
                    break
            except Exception as e:
                last_err = e
        if not data:
            return {"ok": False, "error": f"内核包下载失败：{clean_error(last_err)}"}

        if expect_sha and hashlib.sha256(data).hexdigest().lower() != expect_sha.lower():
            return {"ok": False, "error": "内核包 SHA256 校验失败，已取消覆盖"}

        tmp_path = YTDLP_OVERRIDE + ".tmp"
        with open(tmp_path, "wb") as f:
            f.write(data)
        try:
            with zipfile.ZipFile(tmp_path, "r") as zf:
                if "yt_dlp/version.py" not in zf.namelist():
                    raise ValueError("压缩包结构校验失败")
            os.replace(tmp_path, YTDLP_OVERRIDE)
        except Exception as e:
            try:
                os.remove(tmp_path)
            except OSError:
                pass
            return {"ok": False, "error": f"内核包无效：{e}"}

        return {
            "ok": True,
            "updated": True,
            "version": latest,
            "need_restart": True,
            "msg": f"已下载最新解析内核 yt-dlp {latest}，重启软件后立即生效！",
        }

    def reset_ytdlp_core(self):
        """移除外置更新内核，恢复使用软件内置 yt-dlp"""
        removed = False
        if os.path.isfile(YTDLP_OVERRIDE):
            try:
                os.remove(YTDLP_OVERRIDE)
                removed = True
            except OSError as e:
                return {"ok": False, "error": str(e)}
        return {"ok": True, "removed": removed, "msg": "已还原为内置内核，重启软件后生效" if removed else "当前正在使用内置内核"}

    # ---- 状态 ----
    def state(self):
        with self.lock:
            toasts, self.toasts = self.toasts, []
            parse_url, self.pending_parse_url = self.pending_parse_url, ""
            fields = ("id", "url", "title", "thumbnail", "uploader", "label", "status", "progress",
                      "downloaded", "total", "speed", "eta", "error", "phase", "out_dir")
            hist = []
            for h in self.history:
                h2 = dict(h)
                h2["exists"] = bool(h.get("path")) and os.path.exists(h["path"])
                hist.append(h2)
            return {
                "tasks": [{k: t.get(k) for k in fields} for t in self.tasks],
                "history": hist,
                "toasts": toasts,
                "pending_clip": self.pending_clip,
                "pending_parse_url": parse_url,
            }


def export_extension_files():
    """将内置的浏览器插件文件释放到固定的 %APPDATA%\\WZDownloader\\browser-extension 目录"""
    src = os.path.join(BASE_DIR, "extension")
    if not os.path.isdir(src):
        return EXT_DIR
    os.makedirs(EXT_DIR, exist_ok=True)
    # 清理不再使用的旧字体目录
    old_fonts = os.path.join(EXT_DIR, "fonts")
    if os.path.isdir(old_fonts):
        shutil.rmtree(old_fonts, ignore_errors=True)
    for root, dirs, files in os.walk(src):
        rel = os.path.relpath(root, src)
        dst_dir = EXT_DIR if rel == "." else os.path.join(EXT_DIR, rel)
        os.makedirs(dst_dir, exist_ok=True)
        for f in files:
            shutil.copy2(os.path.join(root, f), os.path.join(dst_dir, f))
    return EXT_DIR


def find_browser_exe():
    """优先读取 Windows 系统默认浏览器，若非 Chromium 或未找到则回退本机 Edge / Chrome"""
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
            ) as k:
                prog_id, _ = winreg.QueryValueEx(k, "ProgId")
            if prog_id:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"{prog_id}\shell\open\command") as ck:
                    raw_cmd, _ = winreg.QueryValueEx(ck, "")
                m = re.match(r'\s*"([^"]+)"', raw_cmd) or re.match(r"\s*(\S+)", raw_cmd)
                exe = m.group(1) if m else ""
                if exe and os.path.isfile(exe):
                    low = os.path.basename(exe).lower()
                    if "msedge" in low:
                        return "Edge", exe
                    if "chrome" in low:
                        return "Chrome", exe
                    if "brave" in low:
                        return "Brave", exe
                    if "vivaldi" in low:
                        return "Vivaldi", exe
                    if "360" in low:
                        return "360浏览器", exe
                    if "quark" in low:
                        return "夸克浏览器", exe
                    if "firefox" not in low:
                        return os.path.splitext(os.path.basename(exe))[0], exe
        except Exception:
            pass
    candidates = [
        ("Edge", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        ("Edge", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
        ("Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        ("Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        ("Chrome", os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")),
    ]
    for name, path in candidates:
        if os.path.isfile(path):
            return name, path
    return None, None


def _browser_ext_page_url(bname):
    return "edge://extensions/" if (bname or "").lower() == "edge" else "chrome://extensions/"


def _render_ext_install_page(bname, ext_path):
    ext_url = _browser_ext_page_url(bname)
    safe_bname = html.escape(bname or "浏览器")
    safe_url = html.escape(ext_url)
    safe_path = html.escape(ext_path)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>WZ下载器 Pro · 浏览器扩展安装向导</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:#0d0f15;color:#e8eaf2;font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI",sans-serif;min-height:100vh;display:grid;place-items:center;padding:24px}}
  .card{{width:100%;max-width:640px;background:#151823;border:1px solid #262b3b;border-radius:16px;padding:28px 30px;box-shadow:0 20px 50px rgba(0,0,0,.45)}}
  .head{{display:flex;align-items:center;gap:14px;margin-bottom:18px}}
  .logo{{width:44px;height:44px;border-radius:12px;background:linear-gradient(135deg,#7c5cff,#3fa9ff);display:grid;place-items:center;font-weight:700;font-size:20px;color:#fff;flex-shrink:0}}
  h1{{font-size:20px;font-weight:700}}
  .sub{{color:#8a90a6;font-size:13px;margin-top:4px;line-height:1.5}}
  .note{{background:rgba(124,92,255,.1);border:1px solid rgba(124,92,255,.32);border-radius:10px;padding:10px 14px;font-size:12.5px;color:#cbd5e1;line-height:1.6;margin-bottom:18px}}
  .step{{background:#1b1f2d;border:1px solid #262b3b;border-radius:12px;padding:14px 16px;margin-bottom:12px}}
  .step b{{display:block;font-size:14px;margin-bottom:6px;color:#fff}}
  .step p{{color:#9aa1b8;font-size:12.5px;line-height:1.65}}
  .row{{display:flex;gap:8px;align-items:center;margin-top:10px;flex-wrap:wrap}}
  code{{background:#0d0f15;border:1px solid #262b3b;padding:5px 10px;border-radius:8px;font-family:Consolas,monospace;font-size:13px;color:#7dd3fc;user-select:all}}
  .btn{{height:34px;padding:0 14px;border-radius:8px;border:none;cursor:pointer;font:inherit;font-size:13px;font-weight:600;transition:.15s}}
  .btn-p{{background:linear-gradient(135deg,#7c5cff,#3fa9ff);color:#fff}}
  .btn-p:hover{{filter:brightness(1.1)}}
  .btn-g{{background:#0d0f15;border:1px solid #2e354a;color:#e8eaf2}}
  .btn-g:hover{{border-color:#7c5cff}}
  .ok{{color:#2ecc8f;font-size:12.5px;font-weight:600}}
  kbd{{background:#0d0f15;border:1px solid #353c54;border-radius:5px;padding:1px 6px;font-size:12px;color:#e8eaf2}}
</style>
</head>
<body>
<div class="card">
  <div class="head">
    <div class="logo">↓</div>
    <div>
      <h1>WZ下载器 Pro · 3 秒拖入安装（{safe_bname}）</h1>
      <div class="sub">无需点「加载解压缩的扩展」翻找目录，直接把文件夹拖进扩展页即可完成！</div>
    </div>
  </div>
  <div class="note">
    💡 <b>为什么没有直接跳进扩展页？</b> 出于安全机制，Edge / Chrome 禁止外部程序通过命令行直接打开 <code>{safe_url}</code> 内部页，因此为你打开了本向导页，并已将扩展页地址复制到剪贴板。
  </div>
  <div class="step">
    <b>第 1 步：前往 {safe_bname} 扩展管理页</b>
    <p>按下 <kbd>Ctrl+L</kbd> 聚焦地址栏 → 按 <kbd>Ctrl+V</kbd> 粘贴 → 按 <kbd>Enter</kbd> 回车即可立刻打开扩展页：</p>
    <div class="row">
      <code id="ext-url">{safe_url}</code>
      <button class="btn btn-p" onclick="cp('{safe_url}','m1')">复制扩展页地址</button>
      <span class="ok" id="m1"></span>
    </div>
  </div>
  <div class="step">
    <b>第 2 步：打开「开发人员模式」并直接拖入文件夹</b>
    <p>在扩展页打开 <b>开发人员模式</b> 开关，然后把刚弹出的资源管理器里已经高亮选中的 <code>browser-extension</code> 文件夹<b>直接拖进扩展管理页空白处</b>即可一秒装好！</p>
    <div class="row">
      <button class="btn btn-g" onclick="openFolder()">重新定位插件文件夹</button>
      <button class="btn btn-g" onclick="cp({json.dumps(ext_path)},'m2')">复制插件路径</button>
      <span class="ok" id="m2"></span>
    </div>
    <p style="margin-top:8px;font-size:11.5px;word-break:break-all;color:#6f7791">路径：{safe_path}</p>
  </div>
</div>
<script>
function cp(txt, id){{
  navigator.clipboard.writeText(txt).then(()=>{{
    document.getElementById(id).textContent = '✓ 已复制';
    setTimeout(()=>document.getElementById(id).textContent='', 2000);
  }}).catch(()=>{{}});
}}
function openFolder(){{
  fetch('/api/open_ext_folder', {{method:'POST'}}).catch(()=>{{}});
}}
</script>
</body>
</html>"""


def start_local_bridge(mgr):
    """启动本地 127.0.0.1:17890 桥接服务，供独立浏览器插件在需要时联动调用，并提供缩略图防盗链代理"""
    img_cache = {}
    img_cache_order = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send_json(self, obj, status=200):
            try:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                pass

        def do_OPTIONS(self):
            self._send_json({"ok": True})

        def do_GET(self):
            if self.path.startswith("/api/ping"):
                self._send_json({"ok": True, "app": APP_NAME, "version": APP_VERSION, "settings": mgr.settings})
            elif self.path.startswith("/api/settings"):
                self._send_json({"ok": True, "settings": mgr.settings})
            elif self.path.startswith("/api/proxy_img"):
                try:
                    qs = urllib.parse.urlsplit(self.path).query
                    params = urllib.parse.parse_qs(qs)
                    target = (params.get("url") or [""])[0].strip()
                    if not target.startswith("http"):
                        self._send_json({"ok": False, "error": "Invalid url"}, 400)
                        return
                    if target in img_cache:
                        ctype, data = img_cache[target]
                    else:
                        is_ig = bool(re.search(r"(?:instagram\.com|cdninstagram\.com|fbcdn\.net)", target, re.I))
                        is_x = bool(re.search(r"(?:x\.com|twitter\.com|twimg\.com)", target, re.I))
                        is_bili = bool(re.search(r"(?:hdslb\.com|bilibili\.com)", target, re.I))
                        ref = "https://www.instagram.com/" if is_ig else ("https://x.com/" if is_x else ("https://www.bilibili.com/" if is_bili else "https://www.douyin.com/"))
                        req = urllib.request.Request(target, headers={
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
                            "Referer": ref,
                            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                        })
                        openers = [urllib.request.build_opener(), urllib.request.build_opener(urllib.request.ProxyHandler({}))] if (is_ig or is_x or "ytimg" in target) else [urllib.request.build_opener(urllib.request.ProxyHandler({})), urllib.request.build_opener()]
                        data = b""
                        ctype = "image/jpeg"
                        for op in openers:
                            try:
                                resp = op.open(req, timeout=10)
                                data = resp.read()
                                ctype = resp.headers.get("Content-Type") or "image/jpeg"
                                if data:
                                    break
                            except Exception:
                                continue
                        if not data:
                            self._send_json({"ok": False, "error": "Image fetch failed"}, 502)
                            return
                        img_cache[target] = (ctype, data)
                        img_cache_order.append(target)
                        if len(img_cache_order) > 80:
                            old_k = img_cache_order.pop(0)
                            img_cache.pop(old_k, None)
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, 500)
            elif self.path.startswith("/install-extension"):
                try:
                    ext_path = export_extension_files()
                    bname, _ = find_browser_exe()
                    body = _render_ext_install_page(bname, ext_path).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                    pass
                except Exception as e:
                    self._send_json({"ok": False, "error": str(e)}, 500)
            elif self.path.startswith("/wzdownloader.user.js"):
                ujs = os.path.join(EXT_DIR, "wzdownloader.user.js")
                if not os.path.isfile(ujs):
                    export_extension_files()
                if os.path.isfile(ujs):
                    try:
                        with open(ujs, "rb") as f:
                            body = f.read()
                        self.send_response(200)
                        self.send_header("Content-Type", "text/javascript; charset=utf-8")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                    except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                        pass
                else:
                    self._send_json({"ok": False, "error": "UserScript not found"}, 404)
            else:
                self._send_json({"ok": False, "error": "Not found"}, 404)

        def do_POST(self):
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", "ignore") if length else "{}"
            try:
                payload = json.loads(raw)
            except Exception:
                payload = {}

            if self.path.startswith("/api/focus"):
                try:
                    cb = getattr(mgr, "_focus_cb", None)
                    if cb:
                        cb()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/open_ext_folder"):
                try:
                    ext_path = export_extension_files()
                    subprocess.Popen(f'explorer /select,"{os.path.normpath(ext_path)}"')
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/open_parse"):
                try:
                    u = (payload.get("url") or "").strip()
                    if u:
                        with mgr.lock:
                            mgr.pending_parse_url = u
                    cb = getattr(mgr, "_focus_cb", None)
                    if cb:
                        cb()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/parse"):
                try:
                    d = dict(mgr.parse((payload.get("url") or "").strip()))
                    d.pop("_dy_streams", None)
                    self._send_json({"ok": True, "data": d})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/cache_media"):
                try:
                    mgr.cache_from_extension(payload)
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/settings"):
                try:
                    with mgr.lock:
                        if "batch_subfolder" in payload:
                            mgr.settings["batch_subfolder"] = bool(payload["batch_subfolder"])
                        save_json(SETTINGS_FILE, mgr.settings)
                    self._send_json({"ok": True, "settings": mgr.settings})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/add_task"):
                try:
                    url = payload.get("url") or ""
                    val = payload.get("value") or "v:1080"
                    label = payload.get("label") or "1080P"
                    direct_url = payload.get("direct_url") or ""
                    dash_video_url = payload.get("dash_video_url") or ""
                    dash_audio_url = payload.get("dash_audio_url") or ""
                    batch_index = int(payload.get("batch_index") or 0)
                    batch_subfolder = payload.get("batch_subfolder") if "batch_subfolder" in payload else None
                    if url:
                        if url not in mgr.parsed:
                            mgr.parsed[url] = {
                                "url": url,
                                "title": payload.get("title") or url,
                                "thumbnail": payload.get("thumbnail") or "",
                                "uploader": payload.get("uploader") or "",
                                "_dy_streams": {},
                            }
                        if direct_url:
                            mgr.parsed[url].setdefault("_dy_streams", {})[val] = [direct_url]
                    tid = mgr.add_task(
                        url, val, label,
                        direct_url=direct_url,
                        custom_title=payload.get("title") or "",
                        batch_index=batch_index,
                        batch_subfolder=batch_subfolder,
                        dash_video_url=dash_video_url,
                        dash_audio_url=dash_audio_url,
                    )
                    mgr.toast(f"收到浏览器插件下载任务：{payload.get('title') or url}", "info")
                    self._send_json({"ok": True, "task_id": tid})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            else:
                self._send_json({"ok": False, "error": "Unknown endpoint"}, 404)

    def serve():
        for _ in range(10):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", LOCAL_PORT), Handler)
                srv.serve_forever()
                return
            except Exception:
                time.sleep(0.3)

    threading.Thread(target=serve, daemon=True).start()


# ---------------- 单实例互斥锁 ----------------
_SINGLE_MUTEX = None


def _acquire_single_instance():
    """获取单实例 Win32 互斥锁；若已在运行则唤醒已有窗口并返回 False"""
    global _SINGLE_MUTEX
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
        k32.CreateMutexW.restype = wintypes.HANDLE
        h = k32.CreateMutexW(None, False, "Local\\WZDownloader_SingleInstance_v1")
        if not h:
            return True
        if k32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
            k32.CloseHandle(h)
            try:
                req = urllib.request.Request(f"http://127.0.0.1:{LOCAL_PORT}/api/focus", data=b"{}", method="POST")
                urllib.request.urlopen(req, timeout=1.5).read()
            except Exception:
                pass
            try:
                u32 = ctypes.windll.user32
                hwnd = u32.FindWindowW(None, "WZ下载器")
                if hwnd:
                    u32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
                    u32.SetForegroundWindow(wintypes.HWND(hwnd))
            except Exception:
                pass
            return False
        _SINGLE_MUTEX = h
        return True
    except Exception:
        return True


def _release_single_instance():
    global _SINGLE_MUTEX
    if _SINGLE_MUTEX:
        try:
            import ctypes
            ctypes.windll.kernel32.CloseHandle(_SINGLE_MUTEX)
        except Exception:
            pass
        _SINGLE_MUTEX = None


# ---------------- 暴露给前端的 API ----------------
class Api:
    def __init__(self, mgr):
        self._m = mgr
        self._window = None
        self._maximized = False
        self._tray = None
        self._tray_hinted = False

    def setup_tray(self):
        """在 WinForms UI 线程创建原生系统托盘图标与右键菜单"""
        if self._tray is not None or not self._window:
            return
        try:
            import clr
            clr.AddReference("System.Windows.Forms")
            clr.AddReference("System.Drawing")
            import System
            import System.Windows.Forms as WF
            import System.Drawing as Drawing

            native = self._window.native

            def _init():
                if self._tray is not None:
                    return
                ni = WF.NotifyIcon()
                ico = os.path.join(BASE_DIR, "app.ico")
                try:
                    ni.Icon = Drawing.Icon(ico) if os.path.isfile(ico) else native.Icon
                except Exception:
                    ni.Icon = Drawing.SystemIcons.Application
                ni.Text = "WZ下载器"
                menu = WF.ContextMenuStrip()

                it_show = WF.ToolStripMenuItem("打开 WZ下载器")
                it_show.Click += lambda s, e: self.win_show_focus()
                it_resume = WF.ToolStripMenuItem("全部开始")
                it_resume.Click += lambda s, e: threading.Thread(target=self._m.resume_all, daemon=True).start()
                it_pause = WF.ToolStripMenuItem("全部暂停")
                it_pause.Click += lambda s, e: threading.Thread(target=self._m.pause_all, daemon=True).start()
                it_quit = WF.ToolStripMenuItem("退出程序")
                it_quit.Click += lambda s, e: threading.Thread(target=self.win_quit, daemon=True).start()

                menu.Items.Add(it_show)
                menu.Items.Add(WF.ToolStripSeparator())
                menu.Items.Add(it_resume)
                menu.Items.Add(it_pause)
                menu.Items.Add(WF.ToolStripSeparator())
                menu.Items.Add(it_quit)
                ni.ContextMenuStrip = menu
                ni.DoubleClick += lambda s, e: self.win_show_focus()
                ni.Visible = True
                self._tray = ni

            if native.InvokeRequired:
                native.Invoke(System.Action(_init))
            else:
                _init()
        except Exception:
            pass

    def _dispose_tray(self):
        if not self._tray or not self._window:
            return
        try:
            import System
            native = self._window.native
            ni, self._tray = self._tray, None

            def _kill():
                try:
                    ni.Visible = False
                    ni.Dispose()
                except Exception:
                    pass

            if native.InvokeRequired:
                native.Invoke(System.Action(_kill))
            else:
                _kill()
        except Exception:
            pass

    def notify_desktop(self, title, text):
        """通过托盘气泡发送 Windows 桌面通知"""
        if not self._tray or not self._window:
            return
        try:
            import System
            import System.Windows.Forms as WF
            native = self._window.native
            ni = self._tray

            def _show():
                try:
                    if ni and ni.Visible:
                        ni.ShowBalloonTip(3500, str(title)[:60], str(text)[:180], WF.ToolTipIcon.Info)
                except Exception:
                    pass

            if native.InvokeRequired:
                native.Invoke(System.Action(_show))
            else:
                _show()
        except Exception:
            pass

    def win_show_focus(self):
        """从托盘或最小化状态恢复窗口并置顶聚焦"""
        if not self._window:
            return
        try:
            self._window.show()
        except Exception:
            pass
        try:
            import ctypes
            from ctypes import wintypes
            hwnd = self._get_hwnd()
            if hwnd:
                u32 = ctypes.windll.user32
                if u32.IsIconic(wintypes.HWND(hwnd)):
                    u32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
                u32.SetForegroundWindow(wintypes.HWND(hwnd))
        except Exception:
            pass

    def save_win_bounds(self):
        """将当前窗口逻辑坐标、尺寸与最大化状态写入 settings.json"""
        try:
            hwnd = self._get_hwnd()
            if not hwnd:
                return
            import ctypes
            from ctypes import wintypes
            u32 = ctypes.windll.user32
            h = wintypes.HWND(hwnd)
            if u32.IsIconic(h) or not u32.IsWindowVisible(h):
                return
            rc = wintypes.RECT()
            if not u32.GetWindowRect(h, ctypes.byref(rc)):
                return
            try:
                scale = (u32.GetDpiForWindow(h) or 96) / 96.0
            except Exception:
                scale = 1.0
            w = max(MIN_WIN_SIZE[0], int(round((rc.right - rc.left) / scale)))
            h_px = max(MIN_WIN_SIZE[1], int(round((rc.bottom - rc.top) / scale)))
            x = int(round(rc.left / scale))
            y = int(round(rc.top / scale))
            with self._m.lock:
                prev = dict(self._m.settings.get("win_bounds") or {})
                if self._maximized:
                    prev["maximized"] = True
                else:
                    prev = {"x": x, "y": y, "w": w, "h": h_px, "maximized": False}
                self._m.settings["win_bounds"] = prev
                save_json(SETTINGS_FILE, self._m.settings)
        except Exception:
            pass

    def _on_closing(self):
        self.save_win_bounds()
        self._dispose_tray()

    def win_minimize(self):
        if self._window:
            self._window.minimize()

    def win_toggle_maximize(self):
        if not self._window:
            return False
        if not self._maximized:
            # 最大化前先记住还原尺寸
            self.save_win_bounds()
            self._window.maximize()
            self._maximized = True
        else:
            self._window.restore()
            self._maximized = False
        self.save_win_bounds()
        return self._maximized

    def win_close(self):
        self.save_win_bounds()
        if self._m.settings.get("close_to_tray") and self._tray is not None:
            if self._window:
                self._window.hide()
            if not self._tray_hinted:
                self._tray_hinted = True
                self.notify_desktop("WZ下载器 已最小化到托盘", "任务将继续在后台下载，双击右下角图标可恢复窗口")
            return
        self.win_quit()

    def win_quit(self):
        self.save_win_bounds()
        self._dispose_tray()
        if self._m._dy_win:
            try:
                self._m._dy_win.destroy()
            except Exception:
                pass
        if self._window:
            self._window.destroy()

    def _get_hwnd(self):
        """获取主窗口的 Win32 句柄（优先读 native.Handle，回退按进程+标题枚举）"""
        if getattr(self, "_hwnd", None):
            return self._hwnd
        try:
            h = self._window.native.Handle.ToInt64()
            if h:
                self._hwnd = int(h)
                return self._hwnd
        except Exception:
            pass
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        pid, title, found = os.getpid(), (self._window.title if self._window else ""), []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(h, _):
            p = wintypes.DWORD()
            u32.GetWindowThreadProcessId(wintypes.HWND(h), ctypes.byref(p))
            if p.value == pid and u32.IsWindowVisible(wintypes.HWND(h)):
                n = u32.GetWindowTextLengthW(wintypes.HWND(h))
                buf = ctypes.create_unicode_buffer(n + 1)
                u32.GetWindowTextW(wintypes.HWND(h), buf, n + 1)
                if buf.value == title:
                    found.append(int(h))
                    return False
            return True

        u32.EnumWindows(_cb, 0)
        self._hwnd = found[0] if found else None
        return self._hwnd

    def win_start_resize(self, edge):
        """无边框窗口自由缩放：前端在边缘按下鼠标后调用，后台线程跟随鼠标实时调整窗口大小，
        直到松开主键。edge 为 t / b / l / r / tl / tr / bl / br 的组合。"""
        if self._maximized or getattr(self, "_resizing", False):
            return
        try:
            hwnd = self._get_hwnd()
        except Exception:
            hwnd = None
        if not hwnd:
            return
        self._resizing = True
        threading.Thread(target=self._resize_loop, args=(hwnd, str(edge)), daemon=True).start()

    def _resize_loop(self, hwnd, edge):
        import ctypes
        from ctypes import wintypes
        u32 = ctypes.windll.user32
        h = wintypes.HWND(hwnd)
        try:
            rc, pt = wintypes.RECT(), wintypes.POINT()
            if not u32.GetWindowRect(h, ctypes.byref(rc)):
                return
            if not u32.GetCursorPos(ctypes.byref(pt)):
                return
            x0, y0 = pt.x, pt.y
            L, T, R, B = rc.left, rc.top, rc.right, rc.bottom
            try:
                scale = (u32.GetDpiForWindow(h) or 96) / 96.0
            except Exception:
                scale = 1.0
            min_w, min_h = int(MIN_WIN_SIZE[0] * scale), int(MIN_WIN_SIZE[1] * scale)
            vk = 0x02 if u32.GetSystemMetrics(23) else 0x01  # 兼容左右键互换
            last = None
            while u32.GetAsyncKeyState(vk) & 0x8000:
                if not u32.GetCursorPos(ctypes.byref(pt)):
                    break
                dx, dy = pt.x - x0, pt.y - y0
                l, t, r, b = L, T, R, B
                if "l" in edge:
                    l = min(L + dx, R - min_w)
                if "r" in edge:
                    r = max(R + dx, L + min_w)
                if "t" in edge:
                    t = min(T + dy, B - min_h)
                if "b" in edge:
                    b = max(B + dy, T + min_h)
                cur = (l, t, r, b)
                if cur != last:
                    # SWP_NOZORDER | SWP_NOACTIVATE
                    u32.SetWindowPos(h, wintypes.HWND(0), int(l), int(t), int(r - l), int(b - t), 0x0004 | 0x0010)
                    last = cur
                time.sleep(0.008)
        except Exception:
            pass
        finally:
            self._resizing = False
            self.save_win_bounds()

    def get_app_info(self):
        return {
            "name": "WZ下载器",
            "version": APP_VERSION,
            "updated": APP_UPDATED,
            "author": APP_AUTHOR,
            "author_url": APP_AUTHOR_URL,
            "repo_url": APP_REPO_URL,
            "releases_url": APP_RELEASES_URL,
            "ytdlp_version": getattr(yt_dlp.version, "__version__", "unknown"),
            "ytdlp_override": YTDLP_USING_OVERRIDE,
            "data_dir": DATA_DIR,
            "maximized": self._maximized,
        }

    def open_url(self, url):
        """用系统默认浏览器安全打开外部 http/https 链接"""
        u = (url or "").strip()
        if not re.match(r"^https?://", u, re.I):
            return False
        import webbrowser
        webbrowser.open(u)
        return True

    def get_settings(self):
        return self._m.settings

    def save_settings(self, s):
        with self._m.lock:
            self._m.settings.update({k: s[k] for k in DEFAULT_SETTINGS if k in s})
            mc = int(self._m.settings["max_concurrent"])
            self._m.settings["max_concurrent"] = 0 if mc <= 0 else min(5, mc)
            save_json(SETTINGS_FILE, self._m.settings)
        self._m.schedule()
        return self._m.settings

    def choose_dir(self):
        r = self._window.create_file_dialog(webview.FOLDER_DIALOG,
                                            directory=self._m.settings["save_dir"])
        return r[0] if r else ""

    def choose_cookie_file(self):
        cur = self._m.settings.get("cookie_file") or ""
        init_dir = os.path.dirname(cur) if cur and os.path.isdir(os.path.dirname(cur)) else os.path.expanduser("~")
        r = self._window.create_file_dialog(
            webview.OPEN_DIALOG, directory=init_dir,
            file_types=("Cookies 文件 (*.txt)", "所有文件 (*.*)"),
        )
        return r[0] if r else ""

    def import_urls_file(self):
        r = self._window.create_file_dialog(
            webview.OPEN_DIALOG, directory=self._m.settings["save_dir"],
            file_types=("文本文件 (*.txt)", "所有文件 (*.*)"),
        )
        if not r:
            return ""
        try:
            with open(r[0], "r", encoding="utf-8", errors="ignore") as f:
                return f.read()
        except Exception:
            return ""

    def batch_add_tasks(self, text, preset="best"):
        return self._m.batch_add_tasks(text, preset)

    def dismiss_clip(self):
        self._m.dismiss_clip()

    def update_ytdlp_core(self):
        return self._m.update_ytdlp_core()

    def reset_ytdlp_core(self):
        return self._m.reset_ytdlp_core()

    def restart_app(self):
        """释放单实例锁并重启应用（用于应用新下载的 yt-dlp 内核）"""
        self.save_win_bounds()
        _release_single_instance()
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
        subprocess.Popen(cmd, cwd=os.path.dirname(os.path.abspath(cmd[0])))
        self.win_quit()

    def paste(self):
        try:
            return get_clipboard_text().strip()
        except Exception:
            return ""

    def parse(self, url):
        try:
            d = dict(self._m.parse(url.strip()))
            d.pop("_dy_streams", None)
            return {"ok": True, "data": d}
        except Exception as e:
            return {"ok": False, "error": clean_error(e)}

    def add_task(self, url, value, label):
        return self._m.add_task(url, value, label)

    def state(self):
        return self._m.state()

    def pause(self, tid): self._m.pause(tid)
    def resume(self, tid): self._m.resume(tid)
    def cancel(self, tid): self._m.cancel(tid)
    def pause_all(self): self._m.pause_all()
    def resume_all(self): self._m.resume_all()

    def open_file(self, path):
        if path and os.path.exists(path):
            os.startfile(path)
            return True
        return False

    def open_folder(self, path):
        if path and os.path.isfile(path):
            subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')
        else:
            d = path if path and os.path.isdir(path) else self._m.settings["save_dir"]
            os.makedirs(d, exist_ok=True)
            os.startfile(d)

    def delete_history(self, hid, delete_file=False):
        with self._m.lock:
            for h in list(self._m.history):
                if h["id"] == hid:
                    self._m.history.remove(h)
                    if delete_file and h.get("path") and os.path.exists(h["path"]):
                        try:
                            os.remove(h["path"])
                        except OSError:
                            pass
            self._m._save_history()

    def clear_history(self):
        with self._m.lock:
            self._m.history = []
            self._m._save_history()

    def get_extension_info(self):
        path = export_extension_files()
        bname, _ = find_browser_exe()
        return {"path": path, "browser": bname or "Edge / Chrome"}

    def install_extension(self, mode="auto"):
        """一键置入浏览器插件：
        - export: 导出并复制插件文件夹路径 + 打开资源管理器 + 弹出扩展页面指引
        - launch: 直接用 --load-extension 启动挂载好插件的浏览器窗口
        """
        ext_path = export_extension_files()
        # 将插件目录复制到剪贴板，方便用户在加载已解压扩展时直接 Ctrl+V
        try:
            subprocess.run(["clip"], input=ext_path.encode("utf-16le"), check=False,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        except Exception:
            pass
        bname, bexe = find_browser_exe()
        if mode == "folder":
            os.startfile(ext_path)
            return {"ok": True, "path": ext_path, "msg": "已打开插件目录并将路径复制到剪贴板"}
        if mode == "userscript":
            script_url = f"http://127.0.0.1:{LOCAL_PORT}/wzdownloader.user.js"
            if bexe:
                subprocess.Popen([bexe, script_url])
            else:
                os.startfile(script_url)
            return {"ok": True, "path": ext_path, "msg": "已在浏览器打开油猴脚本安装页！安装后即可关闭 Edge 开发人员模式，彻底告别弹窗！"}
        if mode == "scriptcat":
            store_url = "https://microsoftedge.microsoft.com/addons/detail/scriptcat/liilgpjgabokdklappibcjfablkpcekh"
            if bexe:
                subprocess.Popen([bexe, store_url])
            else:
                os.startfile(store_url)
            return {"ok": True, "path": ext_path, "msg": "已打开微软官方商店（脚本猫 ScriptCat），安装后无需开启开发人员模式！"}
        if mode == "launch" and bexe:
            profile_dir = os.path.join(DATA_DIR, "browser-profile")
            os.makedirs(profile_dir, exist_ok=True)
            subprocess.Popen([
                bexe,
                f"--user-data-dir={profile_dir}",
                f"--load-extension={ext_path}",
                "--no-first-run",
                "https://www.douyin.com"
            ])
            return {"ok": True, "path": ext_path, "msg": f"已启动挂载好独立插件的 {bname} 浏览器！"}
        # 默认：复制扩展管理页地址到剪贴板 + 打开本地向导页 + 在资源管理器中直接高亮选中 browser-extension 文件夹方便拖拽
        bname, bexe = find_browser_exe()
        ext_page_url = _browser_ext_page_url(bname)
        try:
            subprocess.run(["clip"], input=ext_page_url.encode("utf-16le"), check=False,
                           creationflags=0x08000000 if os.name == "nt" else 0)
        except Exception:
            pass
        guide_url = f"http://127.0.0.1:{LOCAL_PORT}/install-extension"
        if bexe:
            subprocess.Popen([bexe, guide_url])
        else:
            os.startfile(guide_url)
        subprocess.Popen(f'explorer /select,"{os.path.normpath(ext_path)}"')
        return {"ok": True, "path": ext_path, "msg": f"已打开安装向导并复制 {ext_page_url}：在浏览器按 Ctrl+L → Ctrl+V 回车进扩展页，直接拖入高亮的文件夹即可！"}


def _restore_win_kwargs(settings):
    """读取上次保存的窗口位置与大小，并校验仍在当前可见屏幕范围内"""
    kw = {"width": 1080, "height": 760, "maximized": False}
    wb = settings.get("win_bounds")
    if not isinstance(wb, dict):
        return kw
    try:
        w = int(wb.get("w") or 1080)
        h = int(wb.get("h") or 760)
        if MIN_WIN_SIZE[0] <= w <= 3840 and MIN_WIN_SIZE[1] <= h <= 2160:
            kw["width"], kw["height"] = w, h
        if "x" in wb and "y" in wb and wb["x"] is not None and wb["y"] is not None:
            x, y = int(wb["x"]), int(wb["y"])
            if os.name == "nt":
                import ctypes
                u32 = ctypes.windll.user32
                vx, vy = u32.GetSystemMetrics(76), u32.GetSystemMetrics(77)
                vw, vh = u32.GetSystemMetrics(78), u32.GetSystemMetrics(79)
                if vw > 0 and vh > 0 and (vx - w + 120 <= x <= vx + vw - 120) and (vy <= y <= vy + vh - 80):
                    kw["x"], kw["y"] = x, y
            else:
                kw["x"], kw["y"] = x, y
        kw["maximized"] = bool(wb.get("maximized", False))
    except Exception:
        pass
    return kw


def _register_url_protocol():
    """在 HKCU\\Software\\Classes\\wzdownloader 注册自定义唤醒协议（无需管理员权限），
    允许浏览器插件在桌面端关闭时一键自动拉起 WZ下载器。"""
    if os.name != "nt":
        return
    try:
        import winreg
        if getattr(sys, "frozen", False):
            exe = os.path.abspath(sys.executable)
            cmd = f'"{exe}" "%1"'
            icon = f'"{exe}",0'
        else:
            py = os.path.abspath(sys.executable)
            pyw = os.path.join(os.path.dirname(py), "pythonw.exe")
            launcher = pyw if os.path.isfile(pyw) else py
            script = os.path.abspath(__file__)
            cmd = f'"{launcher}" "{script}" "%1"'
            ico = os.path.join(os.path.dirname(script), "app.ico")
            icon = f'"{ico}",0' if os.path.isfile(ico) else f'"{launcher}",0'

        base = r"Software\Classes\wzdownloader"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:WZDownloader Protocol")
            winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\DefaultIcon") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, icon)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, cmd)
    except Exception:
        pass


def main():
    if not _acquire_single_instance():
        return
    try:
        _register_url_protocol()
        export_extension_files()
        mgr = Manager()
        api = Api(mgr)
        mgr._notify_cb = api.notify_desktop
        mgr._focus_cb = api.win_show_focus
        start_local_bridge(mgr)
        ico = os.path.join(BASE_DIR, "app.ico")
        if os.path.isfile(ico):
            webview._state["icon"] = ico
        wkw = _restore_win_kwargs(mgr.settings)
        api._maximized = wkw["maximized"]
        window = webview.create_window(
            "WZ下载器", os.path.join(BASE_DIR, "ui", "index.html"), js_api=api,
            min_size=MIN_WIN_SIZE, background_color="#0d0f15",
            frameless=True, easy_drag=False, shadow=True, **wkw,
        )
        api._window = window
        window.events.shown += api.setup_tray
        window.events.closing += api._on_closing
        webview.start(debug="--debug" in sys.argv)
    finally:
        _release_single_instance()


if __name__ == "__main__":
    main()
