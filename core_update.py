"""Stage yt-dlp and its matching EJS as one atomic, local update."""

import hashlib
import io
import json
import os
import re
import tempfile
import threading
import urllib.request
import zipfile
from urllib.parse import urlsplit


UPDATE_LOCK = threading.Lock()


def version_tuple(version):
    return tuple(map(int, version.split(".")))


def _fetch(url, proxy, limit, *, timeout=25):
    if urlsplit(url).hostname not in ("pypi.org", "files.pythonhosted.org") or not url.startswith("https://"):
        raise ValueError("更新来源不受支持")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler(
        {"https": proxy} if proxy else {}))
    with opener.open(url, timeout=timeout) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("更新包超过大小限制")
    return data


def _wheel(meta, proxy):
    item = next((f for f in meta["urls"] if f["packagetype"] == "bdist_wheel"
                 and f["filename"].endswith("py3-none-any.whl") and not f.get("yanked")), None)
    if not item:
        raise ValueError("当前版本没有适用的通用内核包")
    data = _fetch(item["url"], proxy, 32 * 1024 * 1024)
    if hashlib.sha256(data).hexdigest() != item["digests"]["sha256"]:
        raise ValueError("更新包 SHA256 校验失败")
    return zipfile.ZipFile(io.BytesIO(data))


def _release_metadata(proxy, *, timeout):
    meta = json.loads(_fetch("https://pypi.org/pypi/yt-dlp/json", proxy, 16 * 1024 * 1024, timeout=timeout))
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){2,3}", meta["info"]["version"]):
        raise ValueError("无法识别解析内核版本")
    return meta


def check_update(current, proxy):
    """Only read the release metadata. No downloads of wheels or changes to the active bundle."""
    latest = _release_metadata(proxy, timeout=8)["info"]["version"]
    return {"ok": True, "version": latest, "update_available": version_tuple(latest) > version_tuple(current)}


def stage_update(current, proxy, pending):
    meta = _release_metadata(proxy, timeout=25)
    latest = meta["info"]["version"]
    if version_tuple(latest) <= version_tuple(current):
        return {"ok": True, "updated": False, "version": current,
                "msg": f"当前解析内核已是最新版 (yt-dlp {current})"}
    pin = next((match[1] for req in meta["info"]["requires_dist"]
                if (match := re.match(r"yt[-_]dlp[-_]ejs\s*==\s*(\d+\.\d+\.\d+)(?:\s*;|$)", req, re.I))), None)
    if not pin:
        raise ValueError("无法确定配套 EJS 版本，已保留原内核")
    scripts = json.loads(_fetch(f"https://pypi.org/pypi/yt-dlp-ejs/{pin}/json", proxy, 1024 * 1024))
    if scripts["info"]["version"] != pin:
        raise ValueError("EJS 版本不匹配")
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(pending), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as stream, zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as out:
            for package, release in (("yt_dlp", meta), ("yt_dlp_ejs", scripts)):
                with _wheel(release, proxy) as wheel:
                    for item in wheel.infolist():
                        if item.filename.startswith(package + "/") and not item.is_dir():
                            out.writestr(item.filename, wheel.read(item))
            required = ("yt_dlp/__init__.py", "yt_dlp/version.py", "yt_dlp_ejs/__init__.py",
                        "yt_dlp_ejs/yt/solver/core.min.js", "yt_dlp_ejs/yt/solver/lib.min.js")
            if not all(out.getinfo(name).file_size for name in required):
                raise ValueError("内核或 EJS 文件不完整")
        # Do not replace the archive still used by a running zipimporter.
        os.replace(tmp, pending)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return {"ok": True, "updated": True, "version": latest, "need_restart": True,
            "msg": f"已下载 yt-dlp {latest} 和 EJS {pin}，重载后生效"}
