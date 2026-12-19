"""Read-only list previews. Only the indices explicitly confirmed are enqueued."""
import base64
import json
import re
import tempfile
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from transfer_files import redirected
from youtube_support import is_youtube


def torrent_files(blob):
    """Read BEP 3 file entries in their original order (aria2 is 1-based)."""
    if not 0 < len(blob) <= 16 * 1024 * 1024:
        raise ValueError("种子为空或超过 16 MB")
    i = 0

    def parse(depth=0):
        nonlocal i
        if depth > 48 or i >= len(blob):
            raise ValueError("种子结构无效")
        marker = blob[i:i+1]
        i += 1
        if marker == b"i":
            end = blob.index(b"e", i)
            n = int(blob[i:end])
            i = end + 1
            return n
        if marker in (b"l", b"d"):
            obj = [] if marker == b"l" else {}
            while blob[i:i+1] != b"e":
                item = parse(depth+1)
                if isinstance(obj, list):
                    obj.append(item)
                else:
                    if not isinstance(item, bytes):
                        raise ValueError("种子结构无效")
                    obj[item] = parse(depth+1)
            i += 1
            return obj
        if marker.isdigit():
            end = blob.index(b":", i-1)
            length = int(blob[i-1:end])
            i = end + 1 + length
            if length < 0 or i > len(blob):
                raise ValueError("种子已损坏")
            return blob[end+1:i]
        raise ValueError("无效的 BT 种子")

    def component(s):
        value = s.decode("utf-8", "replace")
        if value in ("", ".", "..") or re.search(r"[/\\:\x00]", value):
            raise ValueError("无效的种子文件路径")
        return value

    try:
        info = parse()[b"info"]
        title = component(info.get(b"name.utf-8") or info[b"name"])
        rows = []
        if b"files" not in info:
            rows.append({"index": 1, "title": title, "size": int(info[b"length"])})
        else:
            for n, entry in enumerate(info[b"files"], 1):
                parts = entry.get(b"path.utf-8") or entry[b"path"]
                if not isinstance(parts, list) or not parts:
                    raise ValueError
                name = "/".join(component(p) for p in parts)
                rows.append({"index": n, "title": name, "size": int(entry[b"length"])})
        if not rows or any(r["size"] < 0 for r in rows):
            raise ValueError
        return title, rows
    except (TypeError, KeyError, AttributeError, ValueError, IndexError) as exc:
        raise ValueError("无法读取种子文件列表，请检查种子格式和路径") from exc


class MagnetPreview:
    timeout = 60

    def __init__(self, request_id):
        self.request_id = request_id
        self.cancelled = threading.Event()
        self.started = time.monotonic()
        self.connections = 0
        self.had_peer = False

    def state(self):
        return {"id": self.request_id, "connections": self.connections, "limit": self.timeout,
                "elapsed": min(self.timeout, int(time.monotonic() - self.started))}


def magnet_metadata(aria, url, folder, preview=None):
    preview = preview or MagnetPreview(uuid.uuid4().hex)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        opts = {"dir": tmp, "bt-metadata-only": "true", "bt-save-metadata": "true",
                "follow-torrent": "false", "seed-time": "0",
                "bt-tracker-connect-timeout": "6", "bt-tracker-timeout": "10"}
        gid = aria.rpc("aria2.addUri", [[url], opts])
        complete = False
        try:
            deadline = preview.started + preview.timeout
            while not preview.cancelled.is_set():
                state = aria.rpc("aria2.tellStatus", [gid, ["status", "connections", "errorMessage"]])
                preview.connections = int(state.get("connections") or 0)
                preview.had_peer |= preview.connections > 0
                if state["status"] in ("error", "removed"):
                    raise RuntimeError(state.get("errorMessage") or "无法获取磁力元数据")
                if state["status"] == "complete":
                    complete = True
                    path = next(Path(tmp).glob("*.torrent"), None)
                    if not path:
                        raise RuntimeError("已收到响应，但没有生成种子文件。请重试或打开本地 .torrent 文件。")
                    return path.read_bytes()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    if state["status"] in ("waiting", "paused"):
                        reason = "下载引擎一直在排队或暂停中"
                    elif preview.had_peer:
                        reason = "曾连上节点，但未收到完整文件清单"
                    else:
                        reason = "未连上提供文件清单的节点，可在设置中更新 Tracker"
                    raise RuntimeError(f"获取清单超时（{preview.timeout} 秒）。{reason}。请稍后重试或打开 .torrent 文件。")
                preview.cancelled.wait(min(.4, remaining))
            return None
        finally:
            if not complete:
                try:
                    aria.rpc("aria2.forceRemove", [gid])
                except Exception:
                    pass
            try:
                aria.rpc("aria2.removeDownloadResult", [gid])
            except Exception:
                pass


def youtube_video_id(url):
    parsed = urlsplit(url)
    video = (parse_qs(parsed.query).get("v") or [""])[0]
    if not video:
        path = parsed.path.strip("/").split("/")
        if parsed.hostname in ("youtu.be", "www.youtu.be"):
            video = path[0]
        elif len(path) >= 2 and path[0] in ("shorts", "live", "embed", "v"):
            video = path[1]
    return video if re.fullmatch(r"[\w-]{11}", video) else ""


def youtube_playlist(url):
    return is_youtube(url) and bool(parse_qs(urlsplit(url).query).get("list"))


def bili_video(url):
    parsed = urlsplit(url)
    if re.search(r"(^|\.)bilibili\.com$", parsed.hostname or ""):
        return re.match(r"/video/(BV[\w]+|av\d+)", parsed.path, re.I)


def bili_list(manager, url):
    parsed = urlsplit(url)
    match = bili_video(url)
    if not match:
        return None
    code = match[1]
    arg = "bvid=" + code if code[:2].upper() == "BV" else "aid=" + code[2:]
    api = "https://api.bilibili.com/x/web-interface/view?" + arg
    proxy = manager.pick_proxy(api)
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy} if proxy else {}))
    req = urllib.request.Request(api, headers={"Referer": "https://www.bilibili.com/",
                                              "User-Agent": "Mozilla/5.0"})
    with op.open(req, timeout=8) as response:
        data = json.loads(response.read(8 * 1024 * 1024)).get("data") or {}
    pages = data.get("pages") or []
    root = f"https://www.bilibili.com/video/{code}"
    if len(pages) > 1:
        entries = [(p.get("part") or f"P{n}", f"{root}?p={p.get('page') or n}")
                   for n, p in enumerate(pages, 1)]
        part = (parse_qs(parsed.query).get("p") or ["1"])[-1]
        current = next((i for i, (_, link) in enumerate(entries, 1) if link == f"{root}?p={part}"), 0)
        return data.get("title") or "B站多 P", entries, current
    season = data.get("ugc_season") or {}
    entries = [(ep["title"], f"https://www.bilibili.com/video/{ep['bvid']}")
               for sec in season.get("sections", []) for ep in sec.get("episodes", [])
               if ep.get("bvid") and ep.get("title")]
    if len(entries) > 1:
        current_url = "https://www.bilibili.com/video/" + (data.get("bvid") or code)
        current = next((i for i, (_, link) in enumerate(entries, 1) if link == current_url), 0)
        return season.get("title") or "B站合集", entries, current


def playlist(manager, url):
    parsed = urlsplit(url)
    if youtube_playlist(url):
        opts = {"quiet": True, "noplaylist": False, "extract_flat": "in_playlist",
                "ignoreerrors": True, "skip_download": True, "socket_timeout": 15}
        info = manager.run_ydl(url, opts, lambda y: y.extract_info(url, download=False)) or {}
        entries = []
        for item in info.get("entries") or []:
            if not item or not item.get("id"):
                continue
            key = item["id"]
            if re.fullmatch(r"[\w-]{11}", key):
                entries.append((item.get("title") or key, "https://www.youtube.com/watch?v=" + key))
        if entries:
            video = youtube_video_id(url)
            current = next((i for i, (_, link) in enumerate(entries, 1)
                            if video and link.endswith("v=" + video)), 0)
            return info.get("title") or "YouTube 播放列表", entries, current
        raise ValueError("无法读取播放列表，请确认该列表可以访问")
    if parsed.hostname in ("b23.tv", "bili2233.cn"):
        url = manager.run_ydl(url, {"quiet": True}, lambda y: y.urlopen(url).url)
    try:
        return bili_list(manager, url)
    except (OSError, ValueError, TypeError, KeyError):
        return None


class SelectionStore:
    def __init__(self, manager, data_dir):
        self.manager = manager
        self.directory = Path(data_dir) / "torrent-cache"
        self.previews = {}
        self.magnet = None

    def cancel_magnet(self, request_id):
        with self.manager.lock:
            if not self.magnet or self.magnet.request_id != request_id:
                return False
            self.magnet.cancelled.set()
            return True

    def cleanup_cache(self, row):
        """Only retire generated torrent files when the last task/history reference is gone."""
        name = row.get("torrent_cache") or row.get("url") or ""
        if not str(name).lower().endswith(".torrent"):
            return
        path = Path(name)
        if not re.fullmatch(r"[0-9a-f]{32}\.torrent", path.name) or path.parent != self.directory:
            return
        with self.manager.lock:
            for other in (*self.manager.tasks, *self.manager.history):
                if any(other.get(k) and Path(other[k]) == path for k in ("url", "torrent_cache")):
                    return
            try:
                if not redirected(self.directory) and not path.is_symlink():
                    path.unlink(missing_ok=True)
            except OSError:
                self.manager.toast("种子缓存暂时无法清理，原文件已保留。", "info")

    def from_history(self, hid, url, request_id):
        with self.manager.lock:
            row = next((x for x in self.manager.history if x["id"] == hid and x["url"] == url), None)
        if not row or not row.get("torrent_cache"):
            return None
        path = Path(row["torrent_cache"])
        if not path.is_file() or path.parent != self.directory or path.is_symlink():
            return None
        return self.preview({"mode": "torrent", "url": str(path), "source_url": url,
                             "selected": row.get("select_files") or []}, request_id)

    def preview(self, target, request_id=""):
        url, mode = target["url"], target["mode"]
        token = uuid.uuid4().hex
        current = 0
        if mode in ("magnet", "torrent"):
            self.directory.mkdir(exist_ok=True)
            if mode == "torrent":
                with open(url, "rb") as inp:
                    blob = inp.read(16 * 1024 * 1024 + 1)
            elif url.lower().startswith("magnet:"):
                query = parse_qs(urlsplit(url).query)
                hashes = [h for key, values in query.items() if key.lower() == "xt" for h in values]
                if not any(re.fullmatch(r"urn:btih:(?:[a-f0-9]{40}|[a-z2-7]{32})", h, re.I) for h in hashes):
                    raise ValueError("磁力链接缺少有效的 BTIH 哈希，请复制完整链接或打开 .torrent 文件")
                with self.manager.lock:
                    if self.magnet is not None:
                        raise RuntimeError("已有磁力链接正在获取清单，请先取消或等待完成")
                    preview = self.magnet = MagnetPreview(request_id or token)
                try:
                    blob = magnet_metadata(self.manager.aria2, url, self.directory, preview)
                finally:
                    with self.manager.lock:
                        self.magnet = None
                if preview.cancelled.is_set():
                    return {"ok": True, "mode": "cancelled"}
            else:
                blob = base64.b64decode(self.manager._fetch_remote_torrent_b64(url))
            title, rows = torrent_files(blob)
            kind, payload = "torrent", blob
        elif mode == "media_page":
            result = playlist(self.manager, url)
            if not result:
                return None
            title, payload, current = result
            kind = "playlist"
            rows = [{"index": i, "title": name} for i, (name, _) in enumerate(payload, 1)]
        else:
            return None
        with self.manager.lock:
            while len(self.previews) >= 8:
                self.previews.pop(next(iter(self.previews)))
            self.previews[token] = (kind, title, rows, payload, target.get("source_url") or url)
        return {"ok": True, "mode": "selection", "kind": kind, "title": title, "token": token,
                "items": rows, "current_index": current, "preselected": target.get("selected") or []}

    def confirm(self, token, indices, preset, destination=""):
        if destination and (not Path(destination).is_absolute() or not Path(destination).is_dir()):
            raise ValueError("保存文件夹不可用，请重新选择")
        with self.manager.lock:
            data = self.previews.get(token)
            if not data:
                raise ValueError("预览已过期，请重新解析")
            kind, title, rows, payload, source_url = data
            selected = sorted(set(int(x) for x in indices))
            if not selected or selected[0] < 1 or selected[-1] > len(rows):
                raise ValueError("请选择有效的下载项")
            del self.previews[token]
        created_file = False
        try:
            if kind == "playlist":
                links = "\n".join(payload[i-1][1] for i in selected)
                return self.manager.batch_add_tasks(links, preset, **({"destination": destination} if destination else {}))
            path = self.directory / (token + ".torrent")
            with path.open("xb") as f:
                created_file = True
                f.write(payload)
            self.manager.add_aria2_task({"mode": "torrent", "title": title, "url": str(path),
                                         "source_url": source_url, "destination": destination,
                                         "select_files": selected, "label": f"BT · {len(selected)} 项",
                                         "size": sum(rows[i-1]["size"] for i in selected)})
            return {"ok": True, "count": len(selected)}
        except Exception:
            with self.manager.lock:
                self.previews[token] = data
                if created_file:
                    self.cleanup_cache({"torrent_cache": str(path)})
            raise
