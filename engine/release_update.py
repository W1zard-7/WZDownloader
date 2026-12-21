"""Check the latest official Windows package. The user chooses when to download it."""
import json
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit

BASE = "https://github.com/W1zard-7/WZDownloader/releases"
API = "https://api.github.com/repos/W1zard-7/WZDownloader/releases/latest"
MAX_RESPONSE = 2 * 1024 * 1024


class ReleaseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc != "api.github.com":
            raise ValueError("更新地址异常，已停止。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def latest_release(current, proxy):
    handler = urllib.request.ProxyHandler({"https": proxy} if proxy else {})
    request = urllib.request.Request(API, headers={"User-Agent": f"WZDownloader/{current}",
                                                   "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.build_opener(handler, ReleaseRedirects()).open(request, timeout=12) as response:
            raw = response.read(MAX_RESPONSE + 1)
    except urllib.error.HTTPError as exc:
        if exc.code == 429 or (exc.code == 403 and exc.headers.get("X-RateLimit-Remaining") == "0"):
            raise ValueError("GitHub 检查次数已达上限，请稍后再试或前往发布页。") from exc
        raise
    if len(raw) > MAX_RESPONSE:
        raise ValueError("发布信息过大，请前往发布页。")
    data = json.loads(raw)
    tag = str(data.get("tag_name") or "")
    match = re.fullmatch(r"[vV]?([0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6})", tag)
    if not match or data.get("draft") or data.get("prerelease"):
        raise ValueError("无法识别正式发布版本。")
    version = match[1]
    newer = tuple(map(int, version.split("."))) > tuple(map(int, current.split(".")))
    # Select by exact release URL, never by asset order or an arbitrary ZIP suffix.
    path = ""
    for name in (f"WZDownloader_v{version}_Windows_x64.zip", "WZDownloader_x64.zip"):
        url = f"{BASE}/download/{tag}/{name}"
        if any(isinstance(item, dict) and item.get("name", name) == name
               and item.get("browser_download_url") == url and item.get("state", "uploaded") == "uploaded"
               for item in data.get("assets") or []):
            path = url
            break
    return dict(ok=True, updated=newer, version=version, text=str(data.get("body") or "")[:6000],
                path=path, msg=f"{BASE}/tag/{tag}")
