"""Classify input, enqueue work, manage pause/resume, concurrency and batch imports."""
import html
import os
from pathlib import Path
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid

from media_lists import bili_video, youtube_playlist, youtube_video_id
from transfer_files import discard_stage
from transfer_options import edit_options, output_dir
import transfer_plan as plan
from youtube_support import is_youtube
from .common import TaskAborted
from .links import (ACTIVE, KNOWN_MEDIA_HOSTS, STATIC_DIRECT_EXTS, WEBPAGE_EXTS,
                    _filename_from_headers_or_url, _sanitize_filename, clean_error,
                    extract_url_from_text, is_douyin_url)


class TaskQueue:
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
        """为新直链任务挑选不覆盖已有完成文件的文件名（未确认归属的旧断点也视为占用）"""
        clean = _sanitize_filename(filename)
        root, ext = os.path.splitext(clean)
        cand = clean
        idx = 1
        while True:
            full = os.path.join(out_dir, cand)
            if not any(os.path.lexists(full + suffix) for suffix in ("", ".aria2", ".part")):
                return cand
            cand = f"{root} ({idx}){ext}"
            idx += 1

    def add_aria2_task(self, target):
        """将直链文件、磁力链接或 .torrent 种子直接加入下载队列立即开下"""
        mode = target["mode"]
        url = target["url"]
        out_dir = target.get("destination") or output_dir(self.settings, filename=target.get("filename", "") if mode == "direct_file" else "")
        plan.require_storage(self, out_dir, target.get("size"), "aria2", explicit=bool(target.get("destination")))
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
            "estimate_size": int(target.get("size") or 0),
            "bt_root_dir": "",
            "select_files": target.get("select_files", []),
            "source_url": target.get("source_url", ""),
            "_capture": target.get("capture", ""),
            "_capture_size": target.get("size", 0),
            "_capture_until": target.get("deadline", 0),
        }
        with self.lock:
            if aria2_out:
                # Another browser event may have reserved the same path before
                # aria2 has created it on disk.
                reserved = {os.path.normcase(p) for task in self.tasks for p in task.get("files", [])}
                stem, suffix = os.path.splitext(aria2_out)
                n = 0
                while os.path.normcase(t["files"][0]) in reserved or (n and os.path.exists(t["files"][0])):
                    n += 1
                    title = f"{stem} ({n}){suffix}"
                    t.update(title=title, aria2_out=title, files=[os.path.join(out_dir, title)])
            self.tasks.append(t)
            try:
                self._save_tasks()
            except Exception:
                self.tasks.remove(t)
                raise
        self.schedule()
        return t["id"], title, label

    def smart_submit(self, raw_input, request_id="", history_id="", force_copy=False, destination=""):
        """当前视频优先。仅 BT 和没有指定视频的列表链接直接进入选择器。"""
        if history_id:
            cached = self.selections.from_history(history_id, raw_input, request_id)
            if cached:
                return cached
        target = self.classify_target(raw_input, allow_probe=True)
        url = target["url"]
        has_list = youtube_playlist(url)
        video_id = youtube_video_id(url) if has_list else ""
        if target["mode"] in ("magnet", "torrent") or (has_list and not video_id):
            return self.selections.preview(target, request_id)
        if target["mode"] == "direct_file":
            if not force_copy and (duplicate := plan.duplicate(self, dict(url=url, choice="aria2:direct"))):
                return {"ok": True, "mode": "duplicate", "duplicate": duplicate, "url": url}
            tid, title, label = self.add_aria2_task({**target, "destination": destination})
            return {"ok": True, "mode": "direct_started", "kind": target["mode"], "task_id": tid, "title": title, "label": label}
        try:
            video_url = "https://www.youtube.com/watch?v=" + video_id if video_id else url
            d = dict(self.parse(video_url))
            d.pop("_dy_streams", None)
            # Return the single video immediately. Playlist lookup has its own read-only endpoint.
            if video_id:
                d.update(playlist_url=url, playlist_known=True)
            elif bili_video(url):
                d["playlist_url"] = url
            elif urllib.parse.urlsplit(url).hostname in ("b23.tv", "bili2233.cn"):
                d["playlist_url"] = d.get("url") or url
            return {"ok": True, "mode": "parsed", "data": d}
        except Exception as e:
            # 兜底：若 yt-dlp 报 Unsupported URL，再强制探测一次是否为重定向直链文件
            if "unsupported url" in str(e).lower():
                probed = self._probe_http_file(target["url"], timeout=6.0)
                if probed:
                    tid, title, label = self.add_aria2_task({**probed, "destination": destination})
                    return {"ok": True, "mode": "direct_started", "kind": probed["mode"], "task_id": tid, "title": title, "label": label}
            return {"ok": False, "error": clean_error(e)}

    # ---- 任务操作 ----
    def add_task(self, url, value, label, direct_url="", custom_title="", batch_index=0, batch_subfolder=None,
                 dash_video_url="", dash_audio_url="", edits=None, destination="", request_id="", force_copy=False):
        if destination:
            if not isinstance(destination, str) or not os.path.isabs(destination) or not os.path.isdir(destination):
                raise ValueError("所选保存文件夹不可用，请重新选择")
            destination = os.path.normpath(destination)
        p = self.parsed.get(url) or self.parsed.get(url.rstrip("/")) or self.parsed.get(url.rstrip("/") + "/") or {}
        edits = edit_options(edits or {}, value, p.get("duration") or 0)
        streams = p.get("_dy_streams") or {}
        use_sub = bool(self.settings.get("batch_subfolder", True)) if batch_subfolder is None else bool(batch_subfolder)
        if value == "img:all" and not direct_url:
            sub_opts = [
                o for o in (p.get("options") or [])
                if o.get("value") and o.get("value") != "img:all" and not str(o.get("value")).startswith("a:") and o.get("direct_url")
                and (not re.search(r"(?:x\.com|twitter\.com)/[^/]+/status/", url, re.I)
                     or o["value"].startswith("img:"))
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
                        destination=destination, request_id=f"{request_id}/{idx}" if request_id else "",
                    )
                    if not first_id:
                        first_id = tid
                return first_id
            raise ValueError("原图列表已过期，请重新解析后再下载。")
        if is_youtube(url):
            # Signed URLs from a prior parse may be stale by the time a queued task starts.
            direct_urls = []
            dash_video_url = dash_audio_url = ""
        elif direct_url:
            direct_urls = [direct_url]
        elif value in streams:
            direct_urls = streams[value]
        elif is_douyin_url(url) and streams and value.startswith("a:"):
            direct_urls = next((v for k, v in streams.items() if k.startswith("v:")), [])
        else:
            direct_urls = []
        title_str = edits["filename"] or html.unescape(str(custom_title or p.get("title", url)))
        # A folder picked for this job wins over the default category directory.
        out_dir = destination or output_dir(self.settings, kind=value.split(":")[0])
        b_idx = int(batch_index or 0)
        in_sub = bool(b_idx > 0 and use_sub)
        if in_sub:
            safe_folder = re.sub(r'[\x00-\x1f\x7f\\/:*?"<>|\r\n]+', "_", title_str).strip(" ._")[:80] or "batch_download"
            out_dir = os.path.join(out_dir, safe_folder)
        option = next((o for o in p.get("options", []) if o.get("value") == value), {})
        expected = max(0, int(option.get("size") or 0))
        plan.require_storage(self, out_dir, expected, value, edits["transcode"], edits["clip"])
        t = {
            "id": uuid.uuid4().hex[:12], "url": url, "estimate_size": expected,
            "title": title_str, "thumbnail": option.get("thumbnail") or p.get("thumbnail", ""),
            "uploader": p.get("uploader", ""), "label": label, "choice": value,
            "out_dir": out_dir, "status": "queued", "progress": 0,
            "downloaded": 0, "total": 0, "speed": 0, "eta": None, "error": "",
            "files": [], "flag": None, "created_at": time.time(), "phase": "",
            "direct_urls": direct_urls,
            "dash_video_url": dash_video_url or "",
            "dash_audio_url": dash_audio_url or "",
            "batch_index": b_idx,
            "batch_subfolder": in_sub,
            "request_id": request_id,
            **edits,
        }
        with self.lock:
            if request_id and request_id in self.submissions:
                return self.submissions[request_id]
            if is_youtube(url) and not force_copy:
                for old in self.tasks:
                    if ((old.get("url"), old.get("choice"), old.get("out_dir")) == (url, value, out_dir)
                            and all((old.get(k) or None) == (v or None) for k, v in edits.items())):
                        if old["status"] in ("error", "paused"):
                            self.resume(old["id"])
                        return old["id"]
            self.tasks.append(t)
            try:
                self._save_tasks()
            except Exception:
                self.tasks.remove(t)
                raise
            if request_id:
                self.submissions[request_id] = t["id"]
                if len(self.submissions) > 4096:
                    self.submissions.pop(next(iter(self.submissions)))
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
                t.update(status="queued", error="", error_stage="", flag=None)
                self._save_tasks()
        self.schedule()

    def cancel(self, tid):
        with self.lock:
            t = self._find(tid)
            if not t:
                return
            self.cancel_seq += 1
            if t["status"] in ACTIVE:
                t["flag"] = "cancel"  # 由下载线程收尾
                return
            self.tasks.remove(t)
            self._save_tasks()
        self._cleanup(t)

    def pause_all(self):
        with self.lock:
            changed = False
            for t in self.tasks:
                if t["status"] == "queued":
                    t["status"] = "paused"
                    changed = True
                elif t["status"] == "downloading" and not t.get("flag"):
                    t["flag"] = "pause"
                    changed = True
            if changed:
                self._save_tasks()

    def resume_all(self, failed_only=False):
        changed = False
        with self.lock:
            eligible = ("error",) if failed_only else ("paused", "error")
            for t in self.tasks:
                if t["status"] in eligible:
                    t.update(status="queued", error="", error_stage="", flag=None)
                    changed = True
            if changed:
                self._save_tasks()
        if changed:
            self.schedule()

    def concurrency(self):
        limit = int(self.settings.get("max_concurrent", 2))
        if limit > 0:
            return min(5, limit)
        return min(5, max(2, (os.cpu_count() or 4) // 2))

    def _cleanup(self, t):
        if t.get("source_url"):
            self.selections.cleanup_cache(t)
        if t.get("stage_key"):
            discard_stage(t)
            return
        # No ownership marker on legacy BT / direct tasks. Leave unknown payloads alone.
        if t.get("choice", "").startswith("aria2:"):
            return
        with self.lock:
            claimed = {os.path.normcase(os.path.abspath(p)) for task in self.tasks
                       for p in task.get("files") or [] if p}
        for f in t.get("files") or []:
            if os.path.normcase(os.path.abspath(f)) not in claimed:
                for suffix in (".part", ".ytdl"):
                    try:
                        if Path(f).resolve().is_relative_to(Path(t["out_dir"]).resolve()):
                            Path(f + suffix).unlink(missing_ok=True)
                    except OSError:
                        pass

    def schedule(self):
        def youtube_key(t):
            return (t["url"], t["choice"], t["out_dir"]) if is_youtube(t["url"]) else None

        with self.lock:
            if self.stopping:
                return
            running = sum(1 for t in self.tasks if t["status"] in ACTIVE)
            busy = {youtube_key(t) for t in self.tasks if t["status"] in ACTIVE}
            limit = self.concurrency()
            for t in self.tasks:
                if limit > 0 and running >= limit:
                    break
                if t["status"] == "queued":
                    key = youtube_key(t)
                    if key and key in busy:
                        continue
                    busy.add(key)
                    t.update(status="downloading", flag=None, phase="准备中")
                    running += 1
                    threading.Thread(target=self._worker, args=(t,), daemon=True).start()

    def _add_batch_url(self, url, preset, destination, retry=None):
        def check():
            if self.stopping or (retry and retry.get("flag")):
                raise TaskAborted("pause")

        check()
        target = self.classify_target(url, allow_probe=True)
        audio = preset == "audio" or preset.startswith("a:")
        if target["mode"] in ("magnet", "torrent", "direct_file"):
            if audio and os.path.splitext(target.get("filename", ""))[1].lower() not in (
                    ".mp3", ".m4a", ".ogg", ".flac", ".wav", ".opus", ".aac"):
                raise ValueError("此直链不提供单独的音频")
            engine_choice = {"magnet": "aria2:magnet", "torrent": "aria2:torrent", "direct_file": "aria2:direct"}
            if plan.duplicate(self, dict(url=target["url"], choice=engine_choice[target["mode"]])):
                return False
            check()
            self.add_aria2_task({**target, "destination": destination})
        else:
            info = self.parse(target["url"])
            opt = plan.select_option(info.get("options") or [], preset, self.settings.get("audio_format"))
            if not opt:
                raise ValueError("没有可单独提取的音轨" if audio else "无可下载项")
            if plan.duplicate(self, dict(url=info["url"], choice=opt["value"])):
                return False
            check()
            self.add_task(info["url"], opt["value"], opt["label"], destination=destination,
                          request_id="retry-" + retry["id"] if retry else "")
        return True

    def batch_add_tasks(self, text, preset="best", destination=""):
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

        if destination:
            plan.require_storage(self, destination, 0, "batch", explicit=True)

        def _worker_batch():
            ok_n, fail_n, duplicates = 0, 0, 0
            for u in urls:
                if self.stopping:
                    break
                try:
                    if self._add_batch_url(u, preset, destination):
                        ok_n += 1
                    else:
                        duplicates += 1
                except Exception as exc:
                    fail_n += 1
                    t = dict(id=uuid.uuid4().hex[:12], url=u, title=plan.failed_title(u), thumbnail="",
                             uploader="", label="批量", choice="retry:parse", retry_preset=preset,
                             out_dir=destination or self.settings["save_dir"], retry_destination=destination,
                             status="error", error=clean_error(exc), phase="", created_at=time.time(),
                             progress=0, downloaded=0, total=0, speed=0, eta=None, files=[], flag=None)
                    t["error_stage"] = plan.error_stage(t, exc)
                    with self.lock:
                        self.cancel_seq += 1
                        self.tasks.append(t)
                        try:
                            self._save_tasks()
                        except OSError:
                            self.toast("批量失败项暂时无法写入磁盘。", "error")
            suffix = f"，跳过重复 {duplicates} 条" if duplicates else ""
            self.toast(f"批量导入完成：加入 {ok_n} 条，失败 {fail_n} 条{suffix}", "error" if fail_n else "success")

        def run_import():
            try:
                _worker_batch()
            finally:
                with self.lock:
                    self.importing -= 1

        with self.lock:
            self.importing += 1
        threading.Thread(target=run_import, daemon=True).start()
        return {"ok": True, "count": len(urls)}
