"""Link classification, output names, quality labels and site URL helpers."""
import base64
import html
import itertools
import mimetypes
import os
import re
import socket
import time
import urllib.parse
import urllib.request
from urllib.parse import urlparse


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
    r"douyin\.com|iesdouyin\.com|bilibili\.com|b23\.tv|bili2233\.cn|"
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


def _trim_shared_link(s):
    s = s.rstrip("，。！？、,.;!）】")
    while s.endswith(")") and s.count(")") > s.count("("):
        s = s[:-1]
    return s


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
        r"|(?:https?|ftps?)://[^\s\"'<>，。！？、】]+)",
        s,
        re.I,
    )
    extracted = _trim_shared_link(m.group(0)) if m else unquoted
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
    # A selection from a browser address bar can omit the scheme.
    if re.match(r"(?:(?:www|m|t)\.)?(?:bilibili\.com|b23\.tv|bili2233\.cn)/\S", s, re.I):
        s = "https://" + s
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
        try:
            ext = os.path.splitext(urllib.parse.unquote(urllib.parse.urlsplit(u).path or ""))[1].lower()
        except ValueError:
            return None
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
