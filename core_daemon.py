# -*- coding: utf-8 -*-
"""
WZ下载器无界面守护内核 (wzcore) v2.0.0 —— 0 WebView · yt-dlp & aria2 双引擎本地 REST 服务
功能：视频/图集解析 · 任意文件直链高速下载 · 磁力链接 (Magnet) / BT种子 · 迅雷专用链解码 · 多任务队列
"""
import os
import re
import sys
import html
import json
import time
import uuid
import glob
import base64
import shutil
import socket
import hashlib
import zipfile
import mimetypes
import zipimport
import itertools
import threading
import subprocess
import importlib.abc
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

# 无控制台 exe 下 stdout/stderr 为 None，yt-dlp 写输出会崩溃
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

APP_NAME = "WZDownloader"
APP_VERSION = "2.0.0"
APP_UPDATED = "2026-12-15"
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
TRACKERS_FILE = os.path.join(DATA_DIR, "bt_trackers.txt")
DHT_FILE = os.path.join(DATA_DIR, "dht.dat")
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

import imageio_ffmpeg

FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()
_BUNDLED_ARIA2 = os.path.join(BASE_DIR, "bin", "aria2c.exe")
ARIA2C = _BUNDLED_ARIA2 if os.path.isfile(_BUNDLED_ARIA2) else (shutil.which("aria2c") or _BUNDLED_ARIA2)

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
    "bt_stop_seeding": True,   # BT / 磁力任务下载完成后自动停止做种，避免后台占用上传带宽
    "theme_mode": "dark",      # dark / light / system (Material 3 Expressive 主题模式，桌面与插件双向同步)
    "seed_color": "indigo",    # indigo / blue / emerald / amber / rose (Material 3 动态种子色)
    "win_bounds": None,        # {"x": int, "y": int, "w": int, "h": int, "maximized": bool}
}
DEFAULT_BT_TRACKERS = (
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://open.demonii.com:1337/announce",
    "udp://tracker.moeking.me:6969/announce",
    "udp://explodie.org:6969/announce",
    "udp://tracker1.bt.moack.co.kr:80/announce",
    "udp://tracker.theoks.net:6969/announce",
    "udp://tracker-udp.gbitt.info:80/announce",
    "udp://p4p.arenabg.com:1337/announce",
    "udp://movies.zsw.ca:6969/announce",
    "http://tracker.opentrackr.org:1337/announce",
    "http://tracker.openbittorrent.com:80/announce",
    "https://tracker.gbitt.info:443/announce",
    "https://tracker.tamersunion.org:443/announce",
    "https://tracker.loligirl.cn:443/announce",
)
STATIC_DIRECT_EXTS = {
    # 3D 模型 / CAD / 设计资产
    ".glb", ".gltf", ".obj", ".stl", ".fbx", ".blend", ".dae", ".3ds", ".ply",
    ".step", ".stp", ".iges", ".igs", ".usd", ".usdz", ".hdr", ".exr",
    ".psd", ".ai", ".eps", ".fig", ".sketch", ".cdr",
    # 矢量图 / 图片原文件
    ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".ico",
    ".tif", ".tiff", ".avif", ".heic", ".raw", ".dng",
    # 压缩包 / 镜像 / 开发包
    ".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst", ".lz4",
    ".iso", ".img", ".dmg", ".vhd", ".vhdx", ".vmdk", ".cab",
    ".whl", ".nupkg", ".jar", ".war", ".vsix", ".crx", ".xpi",
    # 安装包 / 可执行程序
    ".exe", ".msi", ".msix", ".appx", ".appxbundle", ".apk", ".apks", ".xapk",
    ".aab", ".ipa", ".deb", ".rpm", ".pkg", ".appimage", ".dll",
    # 文档 / 字体 / 数据与权重文件
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf",
    ".epub", ".mobi", ".azw3", ".csv", ".tsv", ".parquet",
    ".ttf", ".otf", ".ttc", ".woff", ".woff2",
    ".db", ".sqlite", ".sqlite3", ".sql", ".bak",
    ".onnx", ".safetensors", ".pt", ".pth", ".ckpt", ".gguf", ".bin", ".dat", ".pak",
    # 独立单文件音视频直链
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".m4v",
    ".mp3", ".flac", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".wma",
}
KNOWN_MEDIA_HOSTS = (
    "douyin.com", "iesdouyin.com", "bilibili.com", "b23.tv", "bili2233.cn",
    "youtube.com", "youtu.be", "x.com", "twitter.com", "instagram.com",
    "tiktok.com", "xiaohongshu.com", "xhslink.com", "kuaishou.com",
    "weibo.com", "weibo.cn", "vimeo.com", "twitch.tv", "dailymotion.com",
    "nicovideo.jp", "soundcloud.com", "youku.com", "iqiyi.com", "qq.com",
    "acfun.cn", "ixigua.com", "huya.com", "douyu.com",
)
WEBPAGE_EXTS = {".html", ".htm", ".shtml", ".xhtml", ".php", ".asp", ".aspx", ".jsp", ".do", ".action"}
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
    return host.endswith(".cn") or any(host == h or host.endswith("." + h) for h in DOMESTIC_HOSTS)


def is_proxy_error(err):
    s = str(err).lower()
    return "proxy" in s or "10061" in s


def clean_error(err):
    s = str(err).replace("\x1b[0;31m", "").replace("\x1b[0m", "")
    return s.replace("ERROR: ", "").strip()[:500]


def _b64_decode_text(b64_str):
    raw = re.sub(r"\s+", "", b64_str or "")
    pad = (-len(raw)) % 4
    if pad:
        raw += "=" * pad
    data = base64.b64decode(raw)
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "ignore")


def decode_special_link(url):
    """自动解码迅雷 thunder://、快车 flashget://、旋风 qqdl:// 专用加密链接"""
    u = (url or "").strip().strip('"').strip("'")
    for _ in range(3):
        low = u.lower()
        if low.startswith("thunder://"):
            body = u[10:].rstrip("/")
            try:
                dec = _b64_decode_text(body).strip()
                if dec.startswith("AA") and dec.endswith("ZZ"):
                    dec = dec[2:-2]
                elif dec.startswith("AA"):
                    dec = dec[2:]
                u = dec.strip()
                continue
            except Exception:
                break
        elif low.startswith("flashget://"):
            body = u[11:].split("&", 1)[0].rstrip("/")
            try:
                dec = _b64_decode_text(body).strip()
                if dec.upper().startswith("[FLASHGET]"):
                    dec = dec[10:]
                if dec.upper().endswith("[FLASHGET]"):
                    dec = dec[:-10]
                u = dec.strip()
                continue
            except Exception:
                break
        elif low.startswith("qqdl://"):
            body = u[7:].rstrip("/")
            try:
                u = _b64_decode_text(body).strip()
                continue
            except Exception:
                break
        break
    return u


def extract_url_from_text(text):
    """从粘贴文本中提取 http(s)/ftp(s)/magnet/thunder/flashget/qqdl 链接或本地 .torrent 路径，并自动解码专用链"""
    s = (text or "").strip()
    if not s:
        return ""
    unquoted = s.strip('"').strip("'")
    if unquoted.lower().endswith(".torrent") and os.path.isfile(unquoted):
        return os.path.abspath(unquoted)
    m = re.search(
        r"(?:magnet:\?xt=urn:[^\s\"'<>，。！？、）】\]]+"
        r"|(?:thunder|flashget|qqdl)://[A-Za-z0-9+/=%&_=-]+/?"
        r"|(?:https?|ftps?)://[^\s\u4e00-\u9fff\"'<>]+)",
        s,
        re.I,
    )
    extracted = m.group(0).rstrip("，。！？、,.;!)）】") if m else unquoted
    return decode_special_link(extracted)


def _sanitize_filename(name, fallback="download_file"):
    s = html.unescape(str(name or "")).strip()
    s = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", s)
    s = re.sub(r"\s+", " ", s).strip(" ._")
    if not s:
        return fallback
    root, ext = os.path.splitext(s)
    if root.upper() in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        root = "_" + root
    if len(root) > 140:
        root = root[:140].rstrip(" ._")
    return (root or fallback) + ext[:20]


def _filename_from_headers_or_url(headers, url):
    """优先从 Content-Disposition 提取服务器原始文件名，回退从 URL 路径提取纯净文件名（剥离 ?query 参数）"""
    cd = ""
    if headers:
        cd = headers.get("Content-Disposition") or headers.get("content-disposition") or ""
    if cd:
        m_star = re.search(r"filename\*\s*=\s*(?:UTF-8|utf-8)?'[^']*'([^;\r\n]+)", cd)
        if m_star:
            fn = urllib.parse.unquote(m_star.group(1).strip().strip('"'))
            if fn:
                return _sanitize_filename(os.path.basename(fn))
        m_plain = re.search(r'filename\s*=\s*"([^"]+)"', cd, re.I) or re.search(r"filename\s*=\s*([^;\s]+)", cd, re.I)
        if m_plain:
            raw = m_plain.group(1).strip().strip('"').strip("'")
            try:
                raw = raw.encode("latin-1").decode("utf-8")
            except Exception:
                pass
            fn = urllib.parse.unquote(raw)
            if fn:
                return _sanitize_filename(os.path.basename(fn))
    p = urllib.parse.urlsplit(url or "")
    base = os.path.basename(urllib.parse.unquote(p.path or "").rstrip("/"))
    if base:
        return _sanitize_filename(base)
    ctype = ((headers.get("Content-Type") if headers else "") or "").split(";", 1)[0].strip().lower()
    ext_map = {
        "model/gltf-binary": ".glb",
        "model/gltf+json": ".gltf",
        "image/svg+xml": ".svg",
        "application/zip": ".zip",
        "application/x-7z-compressed": ".7z",
        "application/vnd.rar": ".rar",
        "application/x-rar-compressed": ".rar",
        "application/pdf": ".pdf",
        "application/x-bittorrent": ".torrent",
        "application/vnd.android.package-archive": ".apk",
        "application/x-msdownload": ".exe",
    }
    ext = ext_map.get(ctype) or mimetypes.guess_extension(ctype) or ""
    if ext in (".htm", ".html", ".jpe"):
        ext = ".jpg" if ext == ".jpe" else ""
    host_tag = (p.hostname or "file").replace(".", "_")
    return _sanitize_filename(f"{host_tag}_{int(time.time())}{ext}")


def _extract_clip_candidate(text):
    """检测剪贴板中的视频网页链接、磁力链接、迅雷专用链或直链文件"""
    s = (text or "").strip()
    if not s or len(s) > 4096:
        return None
    m_mag = re.search(r"magnet:\?xt=urn:btih:[A-Za-z0-9]{20,}[^\s<>\"'，。！？、）】\]]*", s, re.I)
    if m_mag:
        return {"url": m_mag.group(0), "direct": True}
    m_sp = re.search(r"(?:thunder|flashget|qqdl)://[A-Za-z0-9+/=%&_=-]{12,}/?", s, re.I)
    if m_sp:
        dec = decode_special_link(m_sp.group(0))
        if re.match(r"^(?:magnet:\?|https?://|ftps?://)", dec, re.I):
            return {"url": dec, "direct": True}
    m_vid = CLIP_URL_RE.search(s)
    if m_vid:
        return {"url": m_vid.group(0).rstrip(".,;:!?)"), "direct": False}
    m_http = re.search(r"(?:https?|ftps?)://[^\s<>\"'，。！？、）】\]]+", s, re.I)
    if m_http:
        u = m_http.group(0).rstrip(".,;:!?)")
        ext = os.path.splitext(urllib.parse.unquote(urllib.parse.urlsplit(u).path or ""))[1].lower()
        if ext in STATIC_DIRECT_EXTS or ext == ".torrent":
            return {"url": u, "direct": True}
    return None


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


class Aria2Engine:
    """内置 aria2c 本地 JSON-RPC 守护引擎：负责多线程文件直链下载、Magnet 磁力链与 .torrent BT 下载"""
    def __init__(self, mgr):
        self._mgr = mgr
        self._lock = threading.Lock()
        self._proc = None
        self._port = None
        self._secret = uuid.uuid4().hex
        self._direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self._version_cache = ""

    def get_version(self):
        if self._version_cache:
            return self._version_cache
        if not os.path.isfile(ARIA2C):
            return "未内置"
        try:
            r = subprocess.run(
                [ARIA2C, "--version"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=4,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            first = (r.stdout.decode("utf-8", "ignore").splitlines() or [""])[0]
            m = re.search(r"aria2 version\s+([\d.]+)", first, re.I)
            self._version_cache = m.group(1) if m else "1.37.0"
        except Exception:
            self._version_cache = "1.37.0"
        return self._version_cache

    def load_trackers(self):
        seen = []
        if os.path.isfile(TRACKERS_FILE):
            try:
                with open(TRACKERS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        t = line.strip()
                        if t and re.match(r"^(?:udp|https?)://", t, re.I) and t not in seen:
                            seen.append(t)
            except Exception:
                pass
        for t in DEFAULT_BT_TRACKERS:
            if t not in seen:
                seen.append(t)
        return seen

    def _pick_free_port(self):
        for p in range(17891, 17930):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def ensure_started(self):
        with self._lock:
            if self._proc is not None and self._proc.poll() is None and self._port:
                return
            if not os.path.isfile(ARIA2C):
                raise RuntimeError("未找到内置 aria2c 下载引擎 (bin/aria2c.exe)")
            self._port = self._pick_free_port()
            stop_seed = bool(self._mgr.settings.get("bt_stop_seeding", True))
            trackers_csv = ",".join(self.load_trackers()[:60])
            cmd = [
                ARIA2C,
                "--enable-rpc=true",
                "--rpc-listen-all=false",
                f"--rpc-listen-port={self._port}",
                f"--rpc-secret={self._secret}",
                f"--stop-with-process={os.getpid()}",
                "--disable-ipv6=true",
                "--continue=true",
                "--max-connection-per-server=16",
                "--split=16",
                "--min-split-size=1M",
                "--max-concurrent-downloads=20",
                "--file-allocation=none",
                "--auto-file-renaming=false",
                "--allow-overwrite=true",
                "--connect-timeout=15",
                "--timeout=25",
                "--max-tries=5",
                "--retry-wait=2",
                "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "--enable-dht=true",
                "--enable-dht6=false",
                f"--dht-file-path={DHT_FILE}",
                "--bt-enable-lpd=true",
                "--enable-peer-exchange=true",
                "--bt-save-metadata=false",
                "--follow-torrent=mem",
                f"--seed-time={'0' if stop_seed else '30'}",
                f"--seed-ratio={'0.0' if stop_seed else '1.0'}",
                "--quiet=true",
            ]
            if trackers_csv:
                cmd.append(f"--bt-tracker={trackers_csv}")
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            deadline = time.time() + 5.0
            last_err = None
            while time.time() < deadline:
                if self._proc.poll() is not None:
                    raise RuntimeError(f"aria2c 启动异常退出 (code={self._proc.returncode})")
                try:
                    v = self._rpc_unlocked("aria2.getVersion")
                    if isinstance(v, dict) and v.get("version"):
                        self._version_cache = str(v["version"])
                    return
                except Exception as e:
                    last_err = e
                    time.sleep(0.15)
            raise RuntimeError(f"aria2c 本地 RPC 服务未就绪：{last_err}")

    def _rpc_unlocked(self, method, params=None):
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": "wz",
            "method": method,
            "params": [f"token:{self._secret}", *(params or [])],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/jsonrpc",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            raw = self._direct_opener.open(req, timeout=6).read().decode("utf-8")
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", "ignore")
            try:
                err_obj = json.loads(err_body).get("error") or {}
                raise RuntimeError(err_obj.get("message") or f"aria2 RPC HTTP {he.code}")
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError(f"aria2 RPC HTTP {he.code}")
        resp = json.loads(raw)
        if "error" in resp:
            raise RuntimeError((resp["error"] or {}).get("message") or str(resp["error"]))
        return resp.get("result")

    def rpc(self, method, params=None):
        self.ensure_started()
        return self._rpc_unlocked(method, params)

    def sync_seeding_policy(self):
        with self._lock:
            if self._proc is None or self._proc.poll() is not None or not self._port:
                return
        stop_seed = bool(self._mgr.settings.get("bt_stop_seeding", True))
        try:
            self._rpc_unlocked("aria2.changeGlobalOption", [{
                "seed-time": "0" if stop_seed else "30",
                "seed-ratio": "0.0" if stop_seed else "1.0",
            }])
        except Exception:
            pass

    def update_trackers(self):
        sources = (
            "https://cf.trackerslist.com/best.txt",
            "https://raw.githubusercontent.com/ngosang/trackerslist/master/trackers_best.txt",
            "https://ngosang.github.io/trackerslist/trackers_best.txt",
        )
        proxy = self._mgr.pick_proxy(sources[1])
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        openers.append(self._direct_opener)
        fetched = []
        last_err = None
        for src in sources:
            for op in openers:
                try:
                    req = urllib.request.Request(src, headers={"User-Agent": f"WZDownloader/{APP_VERSION}"})
                    txt = op.open(req, timeout=10).read().decode("utf-8", "ignore")
                    lines = [x.strip() for x in txt.splitlines() if re.match(r"^(?:udp|https?)://", x.strip(), re.I)]
                    if len(lines) >= 5:
                        fetched = lines
                        break
                except Exception as e:
                    last_err = e
            if fetched:
                break
        if not fetched:
            return {"ok": False, "error": f"拉取公共 Tracker 列表失败：{clean_error(last_err)}"}
        merged = []
        for t in (*fetched, *DEFAULT_BT_TRACKERS):
            if t not in merged:
                merged.append(t)
        with open(TRACKERS_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(merged) + "\n")
        with self._lock:
            running = self._proc is not None and self._proc.poll() is None and self._port
        if running:
            try:
                self._rpc_unlocked("aria2.changeGlobalOption", [{"bt-tracker": ",".join(merged[:80])}])
            except Exception:
                pass
        return {"ok": True, "count": len(merged), "msg": f"已更新并激活 {len(merged)} 条公共 BT Tracker 加速节点！"}

    def shutdown(self):
        with self._lock:
            proc = self._proc
            self._proc = None
        if proc is not None and proc.poll() is None:
            try:
                self._rpc_unlocked("aria2.forceShutdown")
            except Exception:
                pass
            try:
                proc.terminate()
            except Exception:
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
        self.focus_seq = 0
        self.notifications = []
        self._notify_cb = self._push_notification
        self._last_notify_ts = 0.0
        self._dy_proc = None
        self._dy_port = None
        self.aria2 = Aria2Engine(self)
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
            cand = _extract_clip_candidate(txt)
            if cand:
                with self.lock:
                    self.pending_clip = {"url": cand["url"], "direct": cand["direct"], "ts": time.time()}

    def _push_notification(self, title, body):
        with self.lock:
            self.notifications.append({"title": str(title), "body": str(body), "ts": time.time()})

    def request_focus(self):
        with self.lock:
            self.focus_seq += 1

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
                "direct_urls", "dash_video_url", "dash_audio_url", "aria2_out", "bt_root_dir")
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

    # ---- 抖音专用解析与下载 (零 WebView：移动端 SSR + 纯后台 Headless Chromium CDP 双通道) ----
    def _ws_cdp_call(self, ws_url, commands, wait_expr=None, timeout=12.0):
        """使用标准库 socket 实现极简 RFC6455 WebSocket 客户端调用本地 Headless 浏览器 CDP"""
        u = urllib.parse.urlsplit(ws_url)
        host, port = u.hostname or "127.0.0.1", u.port or 80
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        sock = socket.create_connection((host, port), timeout=5.0)
        sock.settimeout(2.0)
        try:
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            hs = (
                f"GET {path} HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(hs.encode("ascii"))
            buf = b""
            while b"\r\n\r\n" not in buf:
                chunk = sock.recv(4096)
                if not chunk:
                    raise RuntimeError("CDP WebSocket 握手失败")
                buf += chunk
            rem = buf.split(b"\r\n\r\n", 1)[1]

            def ws_send(obj):
                payload = json.dumps(obj).encode("utf-8")
                mask = os.urandom(4)
                hdr = bytearray([0x81])
                ln = len(payload)
                if ln < 126:
                    hdr.append(0x80 | ln)
                elif ln < 65536:
                    hdr.append(0x80 | 126)
                    hdr.extend(ln.to_bytes(2, "big"))
                else:
                    hdr.append(0x80 | 127)
                    hdr.extend(ln.to_bytes(8, "big"))
                hdr.extend(mask)
                masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
                sock.sendall(bytes(hdr) + masked)

            def ws_recv_frame():
                nonlocal rem
                def read_exact(n):
                    nonlocal rem
                    while len(rem) < n:
                        c = sock.recv(16384)
                        if not c:
                            raise EOFError()
                        rem += c
                    out, rem = rem[:n], rem[n:]
                    return out
                b0, b1 = read_exact(2)
                opcode = b0 & 0x0F
                masked = bool(b1 & 0x80)
                ln = b1 & 0x7F
                if ln == 126:
                    ln = int.from_bytes(read_exact(2), "big")
                elif ln == 127:
                    ln = int.from_bytes(read_exact(8), "big")
                mkey = read_exact(4) if masked else b""
                data = read_exact(ln)
                if masked:
                    data = bytes(b ^ mkey[i & 3] for i, b in enumerate(data))
                if opcode == 0x9:
                    sock.sendall(bytes([0x8A, 0x80]) + os.urandom(4))
                    return None
                if opcode == 0x8:
                    raise EOFError()
                return data.decode("utf-8", "ignore")

            msg_id = 1
            for method, params in commands:
                ws_send({"id": msg_id, "method": method, "params": params or {}})
                msg_id += 1

            if not wait_expr:
                return None

            deadline = time.time() + timeout
            while time.time() < deadline:
                eval_id = msg_id
                msg_id += 1
                ws_send({
                    "id": eval_id,
                    "method": "Runtime.evaluate",
                    "params": {"expression": wait_expr, "returnByValue": True},
                })
                t_step = time.time() + 0.6
                while time.time() < t_step:
                    try:
                        txt = ws_recv_frame()
                        if not txt:
                            continue
                        obj = json.loads(txt)
                        if obj.get("id") == eval_id:
                            val = (((obj.get("result") or {}).get("result") or {}).get("value"))
                            if val:
                                return val
                            break
                    except socket.timeout:
                        break
                time.sleep(0.35)
            return None
        finally:
            try:
                sock.close()
            except Exception:
                pass

    def _ensure_dy_headless(self):
        if self._dy_proc is not None and self._dy_proc.poll() is None and self._dy_port:
            return self._dy_port
        _, bexe = find_browser_exe()
        if not bexe:
            raise RuntimeError("未检测到本机 Edge 或 Chrome 浏览器，无法执行抖音免登录签名解析")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        prof = os.path.join(DATA_DIR, "dy-headless-cdp")
        os.makedirs(prof, exist_ok=True)
        cmd = [
            bexe,
            "--headless=new",
            "--disable-gpu",
            "--mute-audio",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            f"--user-data-dir={prof}",
            f"--remote-debugging-port={port}",
            "about:blank",
        ]
        self._dy_proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=0x08000000 if os.name == "nt" else 0,
        )
        self._dy_port = port
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        for _ in range(25):
            time.sleep(0.2)
            try:
                raw = op.open(f"http://127.0.0.1:{port}/json/list", timeout=1.5).read().decode("utf-8")
                pages = json.loads(raw)
                if pages:
                    return port
            except Exception:
                pass
        raise RuntimeError("启动无界面抖音签名服务超时")

    def shutdown_dy_headless(self):
        p, self._dy_proc = self._dy_proc, None
        if p is not None and p.poll() is None:
            try:
                p.terminate()
            except Exception:
                pass

    def _fetch_douyin_detail(self, aweme_id):
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        m_ua = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_4 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Mobile/15E148 Safari/604.1"
        for kind_path in ("video", "note"):
            try:
                req = urllib.request.Request(f"https://www.iesdouyin.com/share/{kind_path}/{aweme_id}/", headers={"User-Agent": m_ua})
                html_txt = op.open(req, timeout=7).read().decode("utf-8", "ignore")
                m = re.search(r"window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*</script>", html_txt, re.S)
                if m:
                    rdata = json.loads(m.group(1))
                    loader = rdata.get("loaderData") or {}
                    for v in loader.values():
                        if isinstance(v, dict):
                            items = ((v.get("videoInfoRes") or {}).get("item_list")) or []
                            if items and isinstance(items[0], dict) and (items[0].get("video") or items[0].get("images")):
                                d0 = items[0]
                                if ((d0.get("video") or {}).get("bit_rate")) or d0.get("images"):
                                    return d0
            except Exception:
                pass

        with self.dy_lock:
            port = self._ensure_dy_headless()
            pages = json.loads(op.open(f"http://127.0.0.1:{port}/json/list", timeout=3).read().decode("utf-8"))
            page = next((p for p in pages if p.get("type") == "page" and p.get("webSocketDebuggerUrl")), pages[0] if pages else None)
            if not page or not page.get("webSocketDebuggerUrl"):
                raise RuntimeError("未能连接无界面解析通道")
            ws_url = page["webSocketDebuggerUrl"]
            hook_js = """
            window.__dy_detail = null;
            (function() {
                var origOpen = XMLHttpRequest.prototype.open;
                var origSend = XMLHttpRequest.prototype.send;
                XMLHttpRequest.prototype.open = function(m, u) { this.__url = u; return origOpen.apply(this, arguments); };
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
            raw_json = self._ws_cdp_call(
                ws_url,
                [
                    ("Page.enable", {}),
                    ("Runtime.enable", {}),
                    ("Page.addScriptToEvaluateOnNewDocument", {"source": hook_js}),
                    ("Page.navigate", {"url": f"https://www.douyin.com/video/{aweme_id}"}),
                ],
                wait_expr="window.__dy_detail && window.__dy_detail.aweme_detail ? JSON.stringify(window.__dy_detail.aweme_detail) : ''",
                timeout=13.0,
            )
            try:
                self._ws_cdp_call(ws_url, [("Page.navigate", {"url": "about:blank"})])
            except Exception:
                pass
            if not raw_json:
                raise RuntimeError("未能从抖音页面获取到作品详情，可能触发了验证码或作品已删除")
            return json.loads(raw_json)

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

    # ---- 全能直链 / 磁力 / BT 分流与任务创建 ----
    def _probe_http_file(self, url, timeout=4.5):
        """快速探测未知 HTTP/HTTPS 链接是否为可直接下载的非网页文件（跟随重定向，仅读取响应头）"""
        proxy = self.pick_proxy(url)
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
            "Range": "bytes=0-0",
            "Accept": "*/*",
        }
        for op in openers:
            resp = None
            try:
                resp = op.open(urllib.request.Request(url, headers=headers), timeout=timeout)
                final_url = resp.geturl() or url
                hdrs = resp.headers
                cd = (hdrs.get("Content-Disposition") or "").lower()
                ctype = (hdrs.get("Content-Type") or "").split(";", 1)[0].strip().lower()
                final_ext = os.path.splitext(urllib.parse.unquote(urllib.parse.urlsplit(final_url).path or ""))[1].lower()
                cr = hdrs.get("Content-Range") or ""
                m_cr = re.search(r"/(\d+)$", cr)
                total_sz = int(m_cr.group(1)) if m_cr else int(hdrs.get("Content-Length") or 0)
                if final_ext == ".torrent" or ctype == "application/x-bittorrent":
                    fn = _filename_from_headers_or_url(hdrs, final_url)
                    return {"mode": "magnet", "url": final_url, "title": os.path.splitext(fn)[0] or fn, "label": "BT种子"}
                is_html = ctype in ("text/html", "application/xhtml+xml")
                is_stream_manifest = ctype in ("application/vnd.apple.mpegurl", "application/x-mpegurl", "application/dash+xml") or final_ext in (".m3u8", ".mpd")
                if is_stream_manifest:
                    return None
                if "attachment" in cd or "filename=" in cd or "filename*=" in cd or final_ext in STATIC_DIRECT_EXTS or (ctype and not is_html and not ctype.startswith("text/")):
                    fn = _filename_from_headers_or_url(hdrs, final_url)
                    ext_lbl = (os.path.splitext(fn)[1].lstrip(".").upper()[:8]) or "文件"
                    return {
                        "mode": "direct_file",
                        "url": final_url,
                        "filename": fn,
                        "title": fn,
                        "size": total_sz if total_sz > 1 else 0,
                        "label": ext_lbl,
                    }
                return None
            except urllib.error.HTTPError as he:
                if he.code == 416:  # Range Not Satisfiable 说明就是静态文件
                    fn = _filename_from_headers_or_url(he.headers, url)
                    ext_lbl = (os.path.splitext(fn)[1].lstrip(".").upper()[:8]) or "文件"
                    return {"mode": "direct_file", "url": url, "filename": fn, "title": fn, "size": 0, "label": ext_lbl}
            except Exception:
                continue
            finally:
                try:
                    if resp is not None:
                        resp.close()
                except Exception:
                    pass
        return None

    def classify_target(self, raw_input, allow_probe=True):
        """智能识别用户输入链接类型：magnet / torrent / direct_file / media_page"""
        u = extract_url_from_text(raw_input)
        if not u:
            raise ValueError("请输入有效的链接")
        if os.path.isfile(u) and u.lower().endswith(".torrent"):
            name = os.path.splitext(os.path.basename(u))[0] or "BT任务"
            return {"mode": "torrent", "url": os.path.abspath(u), "title": name, "label": "BT种子"}
        if re.match(r"^magnet:\?", u, re.I):
            qs = urllib.parse.parse_qs(urllib.parse.urlsplit(u).query)
            dn = (qs.get("dn") or [""])[0].strip()
            if dn:
                title = html.unescape(urllib.parse.unquote_plus(dn))
            else:
                hm = re.search(r"btih:([A-Za-z0-9]{16,64})", u, re.I)
                title = f"磁力下载_{hm.group(1)[:12]}" if hm else "磁力下载任务"
            return {"mode": "magnet", "url": u, "title": title, "label": "磁力BT"}
        if re.match(r"^ftps?://", u, re.I):
            fn = _filename_from_headers_or_url(None, u)
            ext_lbl = (os.path.splitext(fn)[1].lstrip(".").upper()[:8]) or "FTP"
            return {"mode": "direct_file", "url": u, "filename": fn, "title": fn, "size": 0, "label": ext_lbl}
        if not re.match(r"^https?://", u, re.I):
            raise ValueError("不支持的链接格式，请粘贴 http(s) / magnet: / thunder:// 链接或选择 .torrent 种子")

        sp = urllib.parse.urlsplit(u)
        host = (sp.hostname or "").lower()
        path_unq = urllib.parse.unquote(sp.path or "")
        ext = os.path.splitext(path_unq)[1].lower()

        if ext in (".m3u8", ".mpd"):
            return {"mode": "media_page", "url": u}
        if ext == ".torrent":
            base = os.path.splitext(os.path.basename(path_unq))[0] or "BT种子任务"
            return {"mode": "magnet", "url": u, "title": _sanitize_filename(base), "label": "BT种子"}
        if ext in STATIC_DIRECT_EXTS:
            fn = _filename_from_headers_or_url(None, u)
            ext_lbl = ext.lstrip(".").upper()[:8] or "直链"
            return {"mode": "direct_file", "url": u, "filename": fn, "title": fn, "size": 0, "label": ext_lbl}

        is_known_media = any(host == h or host.endswith("." + h) for h in KNOWN_MEDIA_HOSTS)
        if is_known_media or ext in WEBPAGE_EXTS:
            return {"mode": "media_page", "url": u}

        if allow_probe:
            probed = self._probe_http_file(u)
            if probed:
                return probed
        return {"mode": "media_page", "url": u}

    def _pick_unique_out_name(self, out_dir, filename):
        """为新直链任务挑选不覆盖已有完成文件的文件名（保留 .aria2 断点续传兼容性）"""
        clean = _sanitize_filename(filename)
        root, ext = os.path.splitext(clean)
        cand = clean
        idx = 1
        while True:
            full = os.path.join(out_dir, cand)
            if not os.path.exists(full):
                return cand
            if os.path.exists(full + ".aria2"):
                return cand
            cand = f"{root} ({idx}){ext}"
            idx += 1

    def add_aria2_task(self, target):
        """将直链文件、磁力链接或 .torrent 种子直接加入下载队列立即开下"""
        mode = target["mode"]
        url = target["url"]
        out_dir = self.settings["save_dir"]
        os.makedirs(out_dir, exist_ok=True)
        aria2_out = ""
        if mode == "direct_file":
            choice = "aria2:direct"
            raw_fn = target.get("filename") or ""
            # 仅当明确解析出带后缀的文件名时锁定输出文件名；否则交给 aria2 根据响应头自动命名
            if raw_fn and os.path.splitext(raw_fn)[1]:
                aria2_out = self._pick_unique_out_name(out_dir, raw_fn)
                title = aria2_out
            else:
                title = target.get("title") or _filename_from_headers_or_url(None, url)
        elif mode == "torrent":
            choice = "aria2:torrent"
            title = target.get("title") or os.path.splitext(os.path.basename(url))[0]
        else:
            choice = "aria2:magnet"
            title = target.get("title") or "磁力下载任务"
        label = target.get("label") or ("磁力BT" if mode == "magnet" else ("BT种子" if mode == "torrent" else "直链"))
        t = {
            "id": uuid.uuid4().hex[:12],
            "url": url,
            "title": title,
            "thumbnail": "",
            "uploader": "",
            "label": label,
            "choice": choice,
            "out_dir": out_dir,
            "status": "queued",
            "progress": 0,
            "downloaded": 0,
            "total": int(target.get("size") or 0),
            "speed": 0,
            "eta": None,
            "error": "",
            "files": [os.path.join(out_dir, aria2_out)] if aria2_out else [],
            "flag": None,
            "created_at": time.time(),
            "phase": "准备连接",
            "direct_urls": [],
            "dash_video_url": "",
            "dash_audio_url": "",
            "aria2_out": aria2_out,
            "bt_root_dir": "",
        }
        with self.lock:
            self.tasks.append(t)
            self._save_tasks()
        self.schedule()
        return t["id"], title, label

    def smart_submit(self, raw_input):
        """统一智能入口：直链 / 磁力 / 迅雷链 / 种子直接入队开下；视频平台网页返回画质解析结果"""
        target = self.classify_target(raw_input, allow_probe=True)
        if target["mode"] in ("magnet", "torrent", "direct_file"):
            tid, title, label = self.add_aria2_task(target)
            return {"ok": True, "mode": "direct_started", "kind": target["mode"], "task_id": tid, "title": title, "label": label}
        try:
            d = dict(self.parse(target["url"]))
            d.pop("_dy_streams", None)
            return {"ok": True, "mode": "parsed", "data": d}
        except Exception as e:
            # 兜底：若 yt-dlp 报 Unsupported URL，再强制探测一次是否为重定向直链文件
            if "unsupported url" in str(e).lower():
                probed = self._probe_http_file(target["url"], timeout=6.0)
                if probed:
                    tid, title, label = self.add_aria2_task(probed)
                    return {"ok": True, "mode": "direct_started", "kind": probed["mode"], "task_id": tid, "title": title, "label": label}
            return {"ok": False, "error": clean_error(e)}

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
        """删除未完成的临时文件（兼容 yt-dlp .part 与 aria2 .aria2 控制文件及 BT 临时目录）"""
        for f in t.get("files") or []:
            for p in (f, f + ".part", f + ".ytdl", f + ".aria2") + tuple(glob.glob(glob.escape(f) + ".part-Frag*")):
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass
        bt_root = t.get("bt_root_dir") or ""
        if bt_root and os.path.abspath(bt_root) != os.path.abspath(t.get("out_dir") or ""):
            for p in (bt_root + ".aria2",):
                try:
                    if os.path.isfile(p):
                        os.remove(p)
                except OSError:
                    pass
            try:
                if os.path.isdir(bt_root):
                    shutil.rmtree(bt_root, ignore_errors=True)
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

    def _fetch_remote_torrent_b64(self, url):
        proxy = self.pick_proxy(url)
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))
        last_err = None
        for op in openers:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                data = op.open(req, timeout=15).read(15 * 1024 * 1024)
                if data:
                    return base64.b64encode(data).decode("ascii")
            except Exception as e:
                last_err = e
        raise RuntimeError(f"下载远程种子文件失败：{clean_error(last_err)}")

    def _download_aria2_task(self, t):
        """通过内置 aria2c 下载直链文件、磁力链接 (Magnet) 或本地/远程 .torrent 种子"""
        choice = str(t.get("choice") or "aria2:direct")
        url = t["url"]
        out_dir = t["out_dir"]
        os.makedirs(out_dir, exist_ok=True)

        def _run_once(proxy_str="", referer_str=""):
            if choice == "aria2:torrent":
                if not os.path.isfile(url):
                    raise RuntimeError(f"种子文件不存在：{url}")
                with open(url, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                gid = self.aria2.rpc("aria2.addTorrent", [b64, [], {"dir": out_dir}])
            elif choice == "aria2:magnet":
                if re.match(r"^https?://", url, re.I):
                    b64 = self._fetch_remote_torrent_b64(url)
                    gid = self.aria2.rpc("aria2.addTorrent", [b64, [], {"dir": out_dir}])
                else:
                    gid = self.aria2.rpc("aria2.addUri", [[url], {"dir": out_dir}])
            else:
                opts = {"dir": out_dir}
                if t.get("aria2_out"):
                    opts["out"] = t["aria2_out"]
                if proxy_str:
                    opts["all-proxy"] = proxy_str
                if referer_str:
                    opts["referer"] = referer_str
                gid = self.aria2.rpc("aria2.addUri", [[url], opts])

            st = {}
            while True:
                if t.get("flag"):
                    flg = t["flag"]
                    try:
                        self.aria2.rpc("aria2.forceRemove", [gid])
                    except Exception:
                        pass
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    raise TaskAborted(flg)

                st = self.aria2.rpc("aria2.tellStatus", [gid]) or {}
                followed = st.get("followedBy") or []
                if followed:
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    gid = followed[0]
                    continue

                raw_files = [f for f in (st.get("files") or []) if f.get("path")]
                for fobj in raw_files:
                    fp = os.path.normpath(fobj["path"])
                    if fp not in t["files"]:
                        t["files"].append(fp)
                    try:
                        rel = os.path.relpath(fp, out_dir)
                        parts = rel.split(os.sep)
                        if len(parts) > 1 and parts[0] not in (".", ".."):
                            t["bt_root_dir"] = os.path.join(out_dir, parts[0])
                    except Exception:
                        pass

                bt_obj = st.get("bittorrent") or {}
                bt_name = ((bt_obj.get("info") or {}).get("name") or "").strip()
                if bt_name and t.get("title") != bt_name:
                    t["title"] = bt_name
                elif choice == "aria2:direct" and not t.get("aria2_out") and raw_files:
                    bn = os.path.basename(raw_files[0]["path"])
                    if bn:
                        t["title"] = bn
                        t["aria2_out"] = bn

                total = int(st.get("totalLength") or 0)
                done = int(st.get("completedLength") or 0)
                spd = int(st.get("downloadSpeed") or 0)
                conns = int(st.get("connections") or 0)
                seeders = int(st.get("numSeeders") or 0)
                rem = int((total - done) / spd) if (spd > 0 and total > done) else None
                pct = round(done / total * 100, 1) if total > 0 else 0.0

                if choice in ("aria2:magnet", "aria2:torrent") or bt_obj:
                    if total <= 0 and not bt_name:
                        phase = f"获取磁力元数据 · {conns} 节点"
                    else:
                        phase = f"BT · {conns} 连接 / {seeders} 做种"
                else:
                    phase = f"高速直下 · {conns} 连接" if conns > 1 else "直链下载"

                t.update(downloaded=done, total=total, progress=pct, speed=spd, eta=rem, phase=phase)

                st_status = st.get("status")
                if st_status == "complete":
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    break
                if (choice in ("aria2:magnet", "aria2:torrent") or bt_obj) and str(st.get("seeder")).lower() == "true" and total > 0 and done >= total:
                    if self.settings.get("bt_stop_seeding", True):
                        try:
                            self.aria2.rpc("aria2.forceRemove", [gid])
                        except Exception:
                            pass
                        try:
                            self.aria2.rpc("aria2.removeDownloadResult", [gid])
                        except Exception:
                            pass
                    break
                if st_status == "error":
                    ecode = str(st.get("errorCode") or "")
                    emsg = st.get("errorMessage") or f"aria2 下载失败 (code={ecode})"
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    err = RuntimeError(emsg)
                    err.aria2_code = ecode
                    raise err
                time.sleep(0.38)

            if t.get("bt_root_dir") and os.path.exists(t["bt_root_dir"]):
                return os.path.normpath(t["bt_root_dir"])
            if raw_files:
                return os.path.normpath(raw_files[0]["path"])
            if t.get("aria2_out"):
                return os.path.normpath(os.path.join(out_dir, t["aria2_out"]))
            return out_dir

        if choice != "aria2:direct":
            return _run_once()

        # 直链文件智能容错：优先按代理策略下载；遇网络/代理异常自动切换直连或系统代理重试，遇 403 自动补同源 Referer 重试
        p1 = self.pick_proxy(url)
        sp = system_proxy()
        p2 = "" if p1 else (sp if (sp and proxy_alive(sp)) else None)
        sp_url = urllib.parse.urlsplit(url)
        origin_ref = f"{sp_url.scheme}://{sp_url.netloc}/" if sp_url.scheme and sp_url.netloc else ""
        attempts = [(p1, "")]
        if origin_ref:
            attempts.append((p1, origin_ref))
        if p2 is not None and p2 != p1:
            attempts.append((p2, origin_ref))

        last_err = None
        for idx, (px, ref) in enumerate(attempts):
            try:
                return _run_once(proxy_str=px, referer_str=ref)
            except TaskAborted:
                raise
            except Exception as e:
                last_err = e
                ecode = getattr(e, "aria2_code", "")
                msg_low = str(e).lower()
                # HTTP 404 / 磁盘空间不足等确定性错误不重复重试
                if ecode in ("3", "9", "13", "14", "15", "16", "17", "18") or "404" in msg_low:
                    raise
                if idx + 1 < len(attempts):
                    continue
        raise last_err

    def _worker(self, t):
        try:
            os.makedirs(t["out_dir"], exist_ok=True)
            if str(t.get("choice") or "").startswith("aria2:"):
                path = self._download_aria2_task(t)
            elif t.get("dash_video_url") and t.get("dash_audio_url"):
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
            if path and os.path.isdir(path):
                size = sum(
                    os.path.getsize(os.path.join(dp, fn))
                    for dp, _, fns in os.walk(path)
                    for fn in fns
                    if os.path.isfile(os.path.join(dp, fn))
                ) or t.get("total", 0)
            else:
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
        """批量导入多行链接（支持混合粘贴文件直链、磁力链、迅雷专用链与各平台视频链接）"""
        urls = []
        seen = set()
        for line in (text or "").splitlines():
            s = line.strip()
            if not s:
                continue
            u = extract_url_from_text(s)
            is_valid = bool(
                re.match(r"^(?:https?|ftps?)://", u, re.I)
                or re.match(r"^magnet:\?", u, re.I)
                or (u.lower().endswith(".torrent") and os.path.isfile(u))
            )
            if is_valid and u not in seen:
                seen.add(u)
                urls.append(u)
        if not urls:
            return {"ok": False, "error": "未检测到有效链接，请每行粘贴一条直链 / 磁力链接 (magnet:) / 迅雷链 / 视频链接"}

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
                    target = self.classify_target(u, allow_probe=True)
                    if target["mode"] in ("magnet", "torrent", "direct_file"):
                        self.add_aria2_task(target)
                        ok_n += 1
                        continue
                    info = self.parse(target["url"])
                    opt = _pick_opt(info.get("options") or [])
                    if not opt:
                        raise ValueError("无可下载项")
                    self.add_task(info["url"], opt["value"], opt["label"])
                    ok_n += 1
                except Exception as e:
                    fail_n += 1
                    self.toast(f"批量添加失败 ({idx}/{len(urls)})：{clean_error(e)}", "error")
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
            notifs, self.notifications = self.notifications, []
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
                "notifications": notifs,
                "pending_clip": self.pending_clip,
                "pending_parse_url": parse_url,
                "focus_seq": self.focus_seq,
                "settings": dict(self.settings),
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


M3_PALETTES = {
    "indigo": {
        "dark": {"bg": "#121318", "surf": "#1E1F26", "surfHigh": "#282A32", "primary": "#BDC2FF", "onPrimary": "#242B61", "pCont": "#3B4279", "onPCont": "#DFE0FF", "text": "#E3E1E9", "muted": "#C6C5D0", "outline": "#45464F", "ok": "#83D996"},
        "light": {"bg": "#FAF8FF", "surf": "#EEEDF4", "surfHigh": "#E8E7EF", "primary": "#525A92", "onPrimary": "#FFFFFF", "pCont": "#DFE0FF", "onPCont": "#0D154B", "text": "#1A1B21", "muted": "#45464F", "outline": "#C6C5D0", "ok": "#1E6C36"},
    },
    "blue": {
        "dark": {"bg": "#101418", "surf": "#1D2024", "surfHigh": "#272A2F", "primary": "#9ECAFF", "onPrimary": "#003258", "pCont": "#00497D", "onPCont": "#D1E4FF", "text": "#E1E2E8", "muted": "#C3C7CF", "outline": "#43474E", "ok": "#83D996"},
        "light": {"bg": "#F8F9FF", "surf": "#ECEEF4", "surfHigh": "#E6E8EE", "primary": "#1960A5", "onPrimary": "#FFFFFF", "pCont": "#D1E4FF", "onPCont": "#001D36", "text": "#191C20", "muted": "#43474E", "outline": "#C3C7CF", "ok": "#1E6C36"},
    },
    "emerald": {
        "dark": {"bg": "#0F1512", "surf": "#1B211E", "surfHigh": "#252B28", "primary": "#86D6A5", "onPrimary": "#003820", "pCont": "#005231", "onPCont": "#A2F2BF", "text": "#DFE4DF", "muted": "#BFC9C2", "outline": "#404943", "ok": "#86D6A5"},
        "light": {"bg": "#F5FBF6", "surf": "#E9EFEA", "surfHigh": "#E3EAE4", "primary": "#136B43", "onPrimary": "#FFFFFF", "pCont": "#A2F2BF", "onPCont": "#002111", "text": "#171D1A", "muted": "#404943", "outline": "#BFC9C2", "ok": "#136B43"},
    },
    "amber": {
        "dark": {"bg": "#17130E", "surf": "#231F1A", "surfHigh": "#2E2924", "primary": "#FFB958", "onPrimary": "#452B00", "pCont": "#633F00", "onPCont": "#FFDDB5", "text": "#EBE1D9", "muted": "#D3C4B4", "outline": "#4F4539", "ok": "#83D996"},
        "light": {"bg": "#FFF8F3", "surf": "#F4EDE5", "surfHigh": "#EFE7DF", "primary": "#825500", "onPrimary": "#FFFFFF", "pCont": "#FFDDB5", "onPCont": "#2A1800", "text": "#1F1B16", "muted": "#4F4539", "outline": "#D3C4B4", "ok": "#1E6C36"},
    },
    "rose": {
        "dark": {"bg": "#191114", "surf": "#261D20", "surfHigh": "#31282B", "primary": "#FFB1C5", "onPrimary": "#541D30", "pCont": "#703346", "onPCont": "#FFD9E1", "text": "#EFDFE2", "muted": "#D6C2C6", "outline": "#524347", "ok": "#83D996"},
        "light": {"bg": "#FFF8F8", "surf": "#F6EBED", "surfHigh": "#F0E5E7", "primary": "#8C4A5E", "onPrimary": "#FFFFFF", "pCont": "#FFD9E1", "onPCont": "#3A071B", "text": "#22191C", "muted": "#524347", "outline": "#D6C2C6", "ok": "#1E6C36"},
    },
}


def _render_ext_install_page(bname, ext_path, settings=None):
    ext_url = _browser_ext_page_url(bname)
    safe_bname = html.escape(bname or "浏览器")
    safe_url = html.escape(ext_url)
    safe_path = html.escape(ext_path)
    st = settings or {}
    seed = st.get("seed_color") if st.get("seed_color") in M3_PALETTES else "indigo"
    mode = "light" if st.get("theme_mode") == "light" else "dark"
    pal = M3_PALETTES[seed][mode]
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>WZ下载器 Pro · Material 3 浏览器扩展安装向导</title>
<style>
  *{{box-sizing:border-box;margin:0;padding:0}}
  body{{background:{pal['bg']};color:{pal['text']};font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI",sans-serif;min-height:100vh;display:grid;place-items:center;padding:24px}}
  .card{{width:100%;max-width:660px;background:{pal['surf']};border:1px solid {pal['outline']};border-radius:28px;padding:30px 32px;box-shadow:0 16px 40px rgba(0,0,0,.22)}}
  .head{{display:flex;align-items:center;gap:16px;margin-bottom:20px}}
  .logo{{width:52px;height:52px;border-radius:18px;background:{pal['pCont']};color:{pal['onPCont']};display:grid;place-items:center;font-weight:700;font-size:22px;flex-shrink:0}}
  h1{{font-size:21px;font-weight:700;letter-spacing:-0.2px}}
  .sub{{color:{pal['muted']};font-size:13.5px;margin-top:4px;line-height:1.5}}
  .note{{background:{pal['pCont']};color:{pal['onPCont']};border-radius:18px;padding:12px 16px;font-size:13px;line-height:1.65;margin-bottom:18px}}
  .step{{background:{pal['surfHigh']};border-radius:20px;padding:16px 18px;margin-bottom:14px}}
  .step b{{display:block;font-size:14.5px;margin-bottom:6px}}
  .step p{{color:{pal['muted']};font-size:13px;line-height:1.65}}
  .row{{display:flex;gap:10px;align-items:center;margin-top:12px;flex-wrap:wrap}}
  code{{background:{pal['bg']};border:1px solid {pal['outline']};padding:6px 12px;border-radius:12px;font-family:Consolas,monospace;font-size:13px;color:{pal['primary']};user-select:all}}
  .btn{{height:38px;padding:0 18px;border-radius:999px;border:none;cursor:pointer;font:inherit;font-size:13px;font-weight:600;transition:border-radius .22s cubic-bezier(.2,0,0,1),transform .15s,filter .15s}}
  .btn:active{{border-radius:12px;transform:scale(.97)}}
  .btn-p{{background:{pal['primary']};color:{pal['onPrimary']}}}
  .btn-p:hover{{filter:brightness(1.06)}}
  .btn-g{{background:{pal['surf']};border:1px solid {pal['outline']};color:{pal['text']}}}
  .btn-g:hover{{border-color:{pal['primary']}}}
  .ok{{color:{pal['ok']};font-size:13px;font-weight:600}}
  kbd{{background:{pal['bg']};border:1px solid {pal['outline']};border-radius:7px;padding:2px 7px;font-size:12px}}
</style>
</head>
<body>
<div class="card">
  <div class="head">
    <div class="logo">↓</div>
    <div>
      <h1>WZ下载器 Pro · 3 秒拖入安装（{safe_bname}）</h1>
      <div class="sub">Material 3 Expressive 统一视觉 · 直接拖入文件夹即可完成安装</div>
    </div>
  </div>
  <div class="note">
    💡 <b>为什么没有直接跳进扩展页？</b> 出于浏览器安全限制，Edge / Chrome 禁止外部程序直接打开 <code>{safe_url}</code>，已自动将地址复制到剪贴板。
  </div>
  <div class="step">
    <b>第 1 步：前往 {safe_bname} 扩展管理页</b>
    <p>按下 <kbd>Ctrl+L</kbd> 聚焦地址栏 → 按 <kbd>Ctrl+V</kbd> 粘贴 → 按 <kbd>Enter</kbd> 回车即可打开扩展管理页：</p>
    <div class="row">
      <code id="ext-url">{safe_url}</code>
      <button class="btn btn-p" onclick="cp('{safe_url}','m1')">复制扩展页地址</button>
      <span class="ok" id="m1"></span>
    </div>
  </div>
  <div class="step">
    <b>第 2 步：开启「开发人员模式」并直接拖入文件夹</b>
    <p>打开扩展页的 <b>开发人员模式</b> 开关，把刚弹出的资源管理器中已高亮选中的 <code>browser-extension</code> 文件夹<b>直接拖入网页空白处</b>即可！</p>
    <div class="row">
      <button class="btn btn-g" onclick="openFolder()">重新定位插件文件夹</button>
      <button class="btn btn-g" onclick="cp({json.dumps(ext_path)},'m2')">复制插件路径</button>
      <span class="ok" id="m2"></span>
    </div>
    <p style="margin-top:10px;font-size:11.5px;word-break:break-all;opacity:.75">路径：{safe_path}</p>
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


def do_install_extension(mode="auto"):
    ext_path = export_extension_files()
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
        return {"ok": True, "path": ext_path, "msg": "已在浏览器打开油猴脚本安装页！安装后可关闭开发人员模式，彻底告别弹窗！"}
    if mode == "scriptcat":
        store_url = "https://microsoftedge.microsoft.com/addons/detail/scriptcat/liilgpjgabokdklappibcjfablkpcekh"
        if bexe:
            subprocess.Popen([bexe, store_url])
        else:
            os.startfile(store_url)
        return {"ok": True, "path": ext_path, "msg": "已打开微软官方商店（脚本猫 ScriptCat）！"}
    if mode == "launch" and bexe:
        profile_dir = os.path.join(DATA_DIR, "browser-profile")
        os.makedirs(profile_dir, exist_ok=True)
        subprocess.Popen([
            bexe,
            f"--user-data-dir={profile_dir}",
            f"--load-extension={ext_path}",
            "--no-first-run",
            "https://www.bilibili.com",
        ])
        return {"ok": True, "path": ext_path, "msg": f"已启动挂载好独立插件的 {bname} 浏览器！"}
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
    return {"ok": True, "path": ext_path, "msg": f"已打开安装向导并复制 {ext_page_url}：按 Ctrl+L → Ctrl+V 回车进扩展页，拖入高亮文件夹即可！"}


def do_open_folder(mgr, path):
    norm = os.path.normpath(path) if path else ""
    save_root = os.path.normpath(mgr.settings["save_dir"])
    if norm and os.path.isfile(norm):
        subprocess.Popen(f'explorer /select,"{norm}"')
    elif norm and os.path.isdir(norm) and os.path.abspath(norm) != os.path.abspath(save_root):
        subprocess.Popen(f'explorer /select,"{norm}"')
    else:
        d = norm if (norm and os.path.isdir(norm)) else save_root
        os.makedirs(d, exist_ok=True)
        os.startfile(d)


def do_delete_history(mgr, hid, delete_file=False):
    save_root = os.path.abspath(mgr.settings["save_dir"])
    with mgr.lock:
        for h in list(mgr.history):
            if h["id"] == hid:
                mgr.history.remove(h)
                p = h.get("path") or ""
                if delete_file and p and os.path.exists(p):
                    try:
                        if os.path.isdir(p) and os.path.abspath(p) != save_root:
                            shutil.rmtree(p, ignore_errors=True)
                        elif os.path.isfile(p):
                            os.remove(p)
                    except OSError:
                        pass
        mgr._save_history()


def run_daemon_server(mgr):
    """启动本地 127.0.0.1:17890 全功能 REST 服务（同时服务原生 Jetpack Compose 前端与浏览器插件）"""
    img_cache = {}
    img_cache_order = []
    server_ref = []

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
            elif self.path.startswith("/api/state"):
                self._send_json({"ok": True, **mgr.state()})
            elif self.path.startswith("/api/settings"):
                self._send_json({"ok": True, "settings": mgr.settings})
            elif self.path.startswith("/api/app_info"):
                ext_path = export_extension_files()
                bname, _ = find_browser_exe()
                self._send_json({
                    "ok": True,
                    "info": {
                        "name": "WZ下载器",
                        "version": APP_VERSION,
                        "updated": APP_UPDATED,
                        "author": APP_AUTHOR,
                        "author_url": APP_AUTHOR_URL,
                        "repo_url": APP_REPO_URL,
                        "releases_url": APP_RELEASES_URL,
                        "ytdlp_version": getattr(yt_dlp.version, "__version__", "unknown"),
                        "ytdlp_override": YTDLP_USING_OVERRIDE,
                        "aria2_version": mgr.aria2.get_version(),
                        "tracker_count": len(mgr.aria2.load_trackers()),
                        "data_dir": DATA_DIR,
                        "ext_path": ext_path,
                        "ext_browser": bname or "Edge / Chrome",
                    },
                })
            elif self.path.startswith("/api/clipboard"):
                try:
                    self._send_json({"ok": True, "text": (get_clipboard_text() or "").strip()})
                except Exception:
                    self._send_json({"ok": True, "text": ""})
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
                            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                            "Referer": ref,
                            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                        })
                        px = mgr.pick_proxy(target)
                        px_op = urllib.request.build_opener(urllib.request.ProxyHandler({"http": px, "https": px})) if px else None
                        dir_op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                        openers = ([px_op, dir_op] if px_op else [dir_op]) if (is_ig or is_x or "ytimg" in target or not is_domestic(target)) else ([dir_op, px_op] if px_op else [dir_op])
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
                        if len(img_cache_order) > 100:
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
                    body = _render_ext_install_page(bname, ext_path, mgr.settings).encode("utf-8")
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
                mgr.request_focus()
                self._send_json({"ok": True})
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
                    mgr.request_focus()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/smart_submit"):
                try:
                    u = (payload.get("url") or "").strip()
                    self._send_json(mgr.smart_submit(u))
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/smart_add"):
                try:
                    u = (payload.get("url") or "").strip()
                    force_direct = bool(payload.get("force_direct"))
                    if not u:
                        raise ValueError("链接为空")
                    target = mgr.classify_target(u, allow_probe=True)
                    if force_direct and target["mode"] == "media_page" and re.match(r"^(?:https?|ftps?)://", target["url"], re.I):
                        sp_u = urllib.parse.urlsplit(target["url"])
                        host_u = (sp_u.hostname or "").lower()
                        if not any(host_u == h or host_u.endswith("." + h) for h in KNOWN_MEDIA_HOSTS):
                            fn = _filename_from_headers_or_url(None, target["url"])
                            target = {"mode": "direct_file", "url": target["url"], "filename": fn, "title": fn, "size": 0, "label": "直链"}
                    if target["mode"] in ("magnet", "torrent", "direct_file"):
                        tid, title, label = mgr.add_aria2_task(target)
                        mgr.toast(f"⚡ 已开始直接下载：{title}", "success")
                        mgr.request_focus()
                        self._send_json({"ok": True, "mode": "direct_started", "task_id": tid, "title": title, "label": label})
                    else:
                        with mgr.lock:
                            mgr.pending_parse_url = target["url"]
                        mgr.request_focus()
                        self._send_json({"ok": True, "mode": "open_parse", "url": target["url"]})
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
                        for k in DEFAULT_SETTINGS:
                            if k in payload:
                                mgr.settings[k] = payload[k]
                        mc = int(mgr.settings.get("max_concurrent", 2))
                        mgr.settings["max_concurrent"] = 0 if mc <= 0 else min(5, mc)
                        save_json(SETTINGS_FILE, mgr.settings)
                    mgr.aria2.sync_seeding_policy()
                    mgr.schedule()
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
                    from_ext = bool(payload.get("title") or direct_url or dash_video_url) and not payload.get("from_compose")
                    if url and from_ext:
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
                    if from_ext:
                        mgr.toast(f"收到浏览器插件下载任务：{payload.get('title') or url}", "info")
                    self._send_json({"ok": True, "task_id": tid})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/add_torrents"):
                try:
                    paths = payload.get("paths") or []
                    titles = []
                    for p in paths:
                        if p and os.path.isfile(p):
                            _, t_name, _ = mgr.add_aria2_task({
                                "mode": "torrent",
                                "url": os.path.abspath(p),
                                "title": os.path.splitext(os.path.basename(p))[0] or "BT任务",
                                "label": "BT种子",
                            })
                            titles.append(t_name)
                    self._send_json({"ok": True, "count": len(titles), "titles": titles})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/batch_add"):
                try:
                    text = payload.get("text") or ""
                    preset = payload.get("preset") or "best"
                    self._send_json(mgr.batch_add_tasks(text, preset))
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/task_action"):
                try:
                    act = payload.get("action") or ""
                    tid = payload.get("id") or ""
                    if act == "pause":
                        mgr.pause(tid)
                    elif act == "resume":
                        mgr.resume(tid)
                    elif act == "cancel":
                        mgr.cancel(tid)
                    elif act == "pause_all":
                        mgr.pause_all()
                    elif act == "resume_all":
                        mgr.resume_all()
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/history_action"):
                try:
                    act = payload.get("action") or ""
                    if act == "delete":
                        do_delete_history(mgr, payload.get("id") or "", bool(payload.get("delete_file")))
                    elif act == "clear":
                        with mgr.lock:
                            mgr.history = []
                            mgr._save_history()
                    elif act == "open_file":
                        p = payload.get("path") or ""
                        if p and os.path.exists(p):
                            os.startfile(p)
                    elif act == "open_folder":
                        do_open_folder(mgr, payload.get("path") or "")
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/open_url"):
                try:
                    u = (payload.get("url") or "").strip()
                    if re.match(r"^https?://", u, re.I):
                        import webbrowser
                        webbrowser.open(u)
                    self._send_json({"ok": True})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/read_text_file"):
                try:
                    p = (payload.get("path") or "").strip()
                    txt = ""
                    if p and os.path.isfile(p):
                        with open(p, "r", encoding="utf-8", errors="ignore") as f:
                            txt = f.read()
                    self._send_json({"ok": True, "text": txt})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/dismiss_clip"):
                mgr.dismiss_clip()
                self._send_json({"ok": True})
            elif self.path.startswith("/api/ytdlp_update"):
                self._send_json(mgr.update_ytdlp_core())
            elif self.path.startswith("/api/ytdlp_reset"):
                self._send_json(mgr.reset_ytdlp_core())
            elif self.path.startswith("/api/trackers_update"):
                self._send_json(mgr.aria2.update_trackers())
            elif self.path.startswith("/api/install_extension"):
                self._send_json(do_install_extension(payload.get("mode") or "auto"))
            elif self.path.startswith("/api/shutdown"):
                self._send_json({"ok": True})
                def _stop():
                    time.sleep(0.15)
                    mgr.aria2.shutdown()
                    mgr.shutdown_dy_headless()
                    if server_ref:
                        try:
                            server_ref[0].shutdown()
                        except Exception:
                            pass
                    os._exit(0)
                threading.Thread(target=_stop, daemon=True).start()
            else:
                self._send_json({"ok": False, "error": "Unknown endpoint"}, 404)

    for _ in range(15):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", LOCAL_PORT), Handler)
            server_ref.append(srv)
            srv.serve_forever()
            return
        except Exception:
            time.sleep(0.3)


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
        mgr.aria2.shutdown()
        mgr.shutdown_dy_headless()
        os._exit(0)

    threading.Thread(target=_watch, daemon=True).start()


def main():
    parent_pid = 0
    for i, a in enumerate(sys.argv):
        if a == "--parent-pid" and i + 1 < len(sys.argv):
            try:
                parent_pid = int(sys.argv[i + 1])
            except ValueError:
                pass
    export_extension_files()
    mgr = Manager()
    _start_parent_watchdog(parent_pid, mgr)
    try:
        run_daemon_server(mgr)
    finally:
        mgr.aria2.shutdown()
        mgr.shutdown_dy_headless()


if __name__ == "__main__":
    main()
