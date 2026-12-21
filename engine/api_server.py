"""Loopback HTTP API. Desktop-only actions are kept separate from permitted web routes."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from urllib.parse import urlparse

import yt_dlp
import yt_dlp_ejs

import component_check
import history_extras
from runtime_components import runtime_label
import transfer_handoff
from transfer_options import edit_options
from .release_update import latest_release
import transfer_plan as plan
from .browser import _render_ext_install_page, do_install_extension, export_extension_files, find_browser_exe
from .clipboard import get_clipboard_text
from .common import _QuietLogger, save_json
from .config import (API_PROTOCOL, APP_AUTHOR, APP_AUTHOR_URL, APP_NAME, APP_RELEASES_URL,
                     APP_REPO_URL, APP_UPDATED, APP_VERSION, ARIA2C, BASE_DIR, DATA_DIR,
                     DEFAULT_SETTINGS, EXT_DIR, FFMPEG, SETTINGS_FILE)
from .history import do_delete_history, do_open_folder
from .links import KNOWN_MEDIA_HOSTS, _filename_from_headers_or_url, _sanitize_filename, clean_error, is_domestic


def serve(mgr, port, using_override):
    """启动本地 127.0.0.1:17890 全功能 REST 服务（同时服务原生 Jetpack Compose 前端与浏览器插件）"""
    img_cache = {}
    img_cache_order = []
    server_ref = []

    class Handler(BaseHTTPRequestHandler):
        def parse_request(self):
            if not super().parse_request():
                return False
            # Sensitive actions belong to the native client, not arbitrary web pages.
            host = self.headers.get("Host", "").lower()
            origin = self.headers.get("Origin", "")
            route = self.path.split("?", 1)[0]
            self.extension = origin.startswith(("chrome-extension://", "moz-extension://"))
            local = not origin or origin in (f"http://127.0.0.1:{port}", f"http://localhost:{port}")
            ext_routes = {"/api/ping", "/api/settings", "/api/parse", "/api/add_task", "/api/smart_add",
                          "/api/cache_media", "/api/focus", "/api/open_parse", "/api/capture", "/api/capture_decision"}
            script = re.fullmatch(r"https://(?:[a-z0-9-]+\.)*(?:douyin|iesdouyin|bilibili|youtube)\.com", origin)
            if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or not (
                    local or (self.extension and route in ext_routes)
                    or (script and route in {"/api/add_task", "/api/ping"})):
                self.send_error(403)
                return False
            self.web_client = not local
            return True

        def log_message(self, *args):
            pass

        def _send_json(self, obj, status=200):
            try:
                body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                if self.headers.get("Origin"):
                    self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                pass

        def do_OPTIONS(self):
            self._send_json({"ok": True})

        def _settings(self):
            if not self.web_client:
                return dict(mgr.settings)
            keys = ("theme_mode", "seed_color", "batch_subfolder", "capture_enabled", "capture_min_mb", "capture_exclude")
            return {k: mgr.settings[k] for k in keys}

        def do_GET(self):
            if self.path.startswith("/api/ping"):
                if self.extension:
                    reported = urllib.parse.parse_qs(urlparse(self.path).query).get("extension_version", [""])[0]
                    if component_check.version(reported):
                        mgr.observed_extension = reported
                self._send_json({"ok": True, "app": APP_NAME, "version": APP_VERSION, "protocol": API_PROTOCOL,
                                 "settings": self._settings(), "capture_protocol": transfer_handoff.PROTOCOL})
            elif self.path.startswith("/api/state"):
                qs = urllib.parse.parse_qs(urlparse(self.path).query)
                self._send_json({"ok": True, **mgr.state(qs.get("ack", [""])[0], qs.get("history", [""])[0])})
            elif self.path.startswith("/api/settings"):
                self._send_json({"ok": True, "settings": self._settings()})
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
                        "ytdlp_override": using_override,
                        "ejs_version": yt_dlp_ejs.version,
                        "js_runtime": runtime_label(),
                        "aria2_version": mgr.aria2.get_version(),
                        **mgr.aria2.tracker_stats(),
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

            if self.path == "/api/storage":
                try:
                    dest = payload.get("destination") or ""
                    report = plan.storage(mgr, dest or mgr.settings["save_dir"], payload.get("size"),
                                          str(payload.get("choice") or ""), payload.get("transcode") is True,
                                          payload.get("clip") is True, explicit=bool(dest))
                    self._send_json(report)
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path == "/api/diagnostics":
                self._send_json(component_check.report(APP_VERSION, mgr.observed_extension,
                                Path(BASE_DIR) / "extension" / "manifest.json", yt_dlp.version.__version__,
                                yt_dlp_ejs.version, FFMPEG, ARIA2C))
            elif self.path == "/api/supplement":
                try:
                    msg = history_extras.supplement(mgr, payload.get("id"), payload.get("kind"), FFMPEG, _QuietLogger())
                    self._send_json({"ok": True, "msg": msg})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path in ("/api/components", "/api/tools"):
                if self.headers.get("Origin") or not isinstance(payload, dict):
                    self._send_json({"ok": False, "error": "仅桌面客户端可操作组件更新。"}, 403)
                    return
                if self.path == "/api/tools":
                    self._send_json(mgr.updates.tools.action(payload.get("action"), payload.get("key")))
                else:
                    self._send_json(mgr.updates.action(payload.get("action"), payload.get("version")))
            elif self.path == "/api/release":
                try:
                    self._send_json(latest_release(APP_VERSION, mgr.pick_proxy("https://api.github.com")))
                except Exception as e:
                    self._send_json({"ok": False, "error": "检查更新失败：" + clean_error(e)})
            elif self.path == "/api/cancel_magnet":
                self._send_json({"ok": mgr.selections.cancel_magnet(payload.get("request_id"))})
            elif self.path == "/api/playlist":
                try:
                    url = (payload.get("url") or "").strip()
                    preview = mgr.selections.preview({"mode": "media_page", "url": url})
                    self._send_json(preview or {"ok": True, "mode": "none"})
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path == "/api/selection":
                try:
                    self._send_json(mgr.selections.confirm(payload["token"], payload["indices"], payload.get("preset", "best"),
                                                          payload.get("destination") or ""))
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path in ("/api/capture", "/api/capture_decision"):
                try:
                    if self.path == "/api/capture":
                        result = transfer_handoff.begin(mgr, payload, _sanitize_filename(payload["name"]))
                    else:
                        result = transfer_handoff.decide(mgr, payload)
                    self._send_json(result)
                except Exception as e:
                    self._send_json({"ok": False, "error": clean_error(e)})
            elif self.path.startswith("/api/focus"):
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
                    self._send_json(mgr.smart_submit(u, payload.get("request_id", ""), payload.get("history_id", ""),
                                                     payload.get("force_copy") is True, payload.get("destination") or ""))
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
                    if target["mode"] in ("magnet", "torrent"):
                        with mgr.lock:
                            mgr.pending_parse_url = target["url"]
                        mgr.request_focus()
                        self._send_json({"ok": True, "mode": "parse_requested"})
                    elif target["mode"] == "direct_file":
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
                        keys = ("theme_mode", "seed_color", "batch_subfolder") if self.web_client else DEFAULT_SETTINGS
                        new = {**mgr.settings, **{k: payload[k] for k in keys if k in payload}}
                        new["max_concurrent"] = max(0, min(5, int(new["max_concurrent"])))
                        new["capture_min_mb"] = max(0, min(1000000, int(new["capture_min_mb"])))
                        new["limit_kib"] = max(0, min(10000000, int(new["limit_kib"])))
                        new["capture_enabled"] = new["capture_enabled"] is True
                        new["prefer_node"] = new["prefer_node"] is True
                        new["favorite_dirs"] = plan.clean_favorites(new.get("favorite_dirs"))
                        new["clipboard_monitor"] = new["clipboard_monitor"] is True
                        save_json(SETTINGS_FILE, new)
                        mgr.set_clipboard_monitor(new["clipboard_monitor"])
                        mgr.settings = new
                    mgr.aria2.sync_seeding_policy()
                    mgr.schedule()
                    self._send_json({"ok": True, "settings": self._settings()})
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
                    desktop = payload.get("from_compose") is True and not self.web_client
                    force_copy = desktop and payload.get("force_copy") is True
                    request_id = str(payload.get("request_id") or "")[:100]
                    if desktop and request_id and request_id in mgr.submissions:
                        self._send_json({"ok": True, "task_id": mgr.submissions[request_id]})
                        return
                    if desktop and not force_copy:
                        parsed = mgr.parsed.get(url) or {}
                        edits = edit_options(payload, val, parsed.get("duration") or 0)
                        duplicate = plan.duplicate(mgr, dict(url=url, choice=val, **edits))
                        if duplicate:
                            self._send_json({"ok": False, "duplicate": duplicate})
                            return
                    tid = mgr.add_task(
                        url, val, label,
                        direct_url=direct_url,
                        custom_title=payload.get("title") or "",
                        batch_index=batch_index,
                        batch_subfolder=batch_subfolder,
                        dash_video_url=dash_video_url,
                        dash_audio_url=dash_audio_url,
                        edits=payload if desktop else None,
                        destination=payload.get("destination", "") if desktop else "",
                        request_id=request_id, force_copy=force_copy,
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
                    self._send_json(mgr.batch_add_tasks(text, preset, payload.get("destination") or ""))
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
                    elif act == "retry_failed":
                        mgr.resume_all(failed_only=True)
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
                            if mgr.extra_jobs:
                                raise ValueError("正在补下附件，请稍后再清空记录")
                            previous, mgr.history = mgr.history, []
                            try:
                                mgr._save_history()
                            except Exception:
                                mgr.history = previous
                                raise
                        for row in previous:
                            mgr.selections.cleanup_cache(row)
                    elif act == "open_file":
                        p = payload.get("path") or ""
                        if not p or not os.path.exists(p):
                            raise ValueError("文件已移动或所在磁盘不可用")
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
                mgr.dismiss_clip(payload.get("ts"))
                self._send_json({"ok": True})
            elif self.path == "/api/ytdlp_check":
                self._send_json(mgr.check_ytdlp_core())
            elif self.path.startswith("/api/ytdlp_update"):
                self._send_json(mgr.update_ytdlp_core())
            elif self.path.startswith("/api/ytdlp_reset"):
                self._send_json(mgr.reset_ytdlp_core())
            elif self.path.startswith("/api/trackers_update"):
                self._send_json(mgr.aria2.update_trackers())
            elif self.path.startswith("/api/install_extension"):
                self._send_json(do_install_extension(payload.get("mode") or "auto", port))
            elif self.path.startswith("/api/shutdown"):
                mgr.prepare_shutdown()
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
            srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            server_ref.append(srv)
            srv.serve_forever()
            return
        except Exception:
            time.sleep(0.3)
