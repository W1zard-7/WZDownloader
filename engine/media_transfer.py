"""Media stream transfer, yt-dlp format options, progress hooks and merging."""
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from urllib.parse import urlparse

import yt_dlp

from transfer_files import InvalidRange, receive_media, workdir
from youtube_support import download_youtube, is_youtube
from .common import TaskAborted, _QuietLogger
from .config import FFMPEG
from .links import (BILI_UPOS_MIRRORS, FILENAME_TEMPLATES, RES_NAMES, _bili_url_candidates,
                    _sanitize_bili_info, is_douyin_url)


class MediaTransfer:
    # ---- 下载线程 ----
    def _hook(self, t):
        previous = {}
        def hook(d):
            if t.get("flag"):
                raise TaskAborted(t["flag"])
            fn = d.get("filename")
            if fn and fn not in t["files"]:
                t["files"].append(fn)
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                done = d.get("downloaded_bytes") or 0
                delta = done - previous[fn] if fn in previous else min(done, 65536)
                previous[fn] = done
                self.bandwidth.consume(t, delta)
                if t.get("flag"):
                    raise TaskAborted(t["flag"])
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
        if t.get("filename"):
            return t["filename"]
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
        if t.get("filename"):
            tpl_base = t["filename"].replace("%", "%%")
        if t.get("clip"):
            tpl_base += " [%s-%ss]" % tuple(t["clip"])
        sub_mode = self.settings.get("download_subs") or "none"
        sub_langs = [x.strip() for x in (self.settings.get("sub_langs") or "zh-Hans,zh-CN,zh,en").split(",") if x.strip()]
        save_thumb = bool(self.settings.get("save_thumbnail", False))
        embed_meta = bool(self.settings.get("embed_metadata", True))

        opts = {
            "noplaylist": True, "ffmpeg_location": FFMPEG,
            "paths": {"home": workdir(t)}, "windowsfilenames": True,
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
            # The quality selector refers to the short side. A portrait
            # 608x1080 stream must not win over 1080x1920 for "1080P".
            horizontal, vertical = f"[height={h}]", f"[width={h}]"
            horizontal += f"[width>=?{h}]"
            vertical += f"[height>=?{h}]"
            opts["format"] = (
                f"bestvideo{horizontal}+bestaudio[ext=m4a]/"
                f"bestvideo{vertical}+bestaudio[ext=m4a]/"
                f"bestvideo{horizontal}+bestaudio/"
                f"bestvideo{vertical}+bestaudio/"
                f"best{horizontal}/best{vertical}/best[height<={h}]/best[width<={h}]/best"
            )
            if t.get("clip"):
                opts["download_ranges"] = yt_dlp.utils.download_range_func(None, [tuple(t["clip"])])
                opts["force_keyframes_at_cuts"] = True
                opts["ignore_no_formats_error"] = False
            opts["merge_output_format"] = "mp4"
            opts["outtmpl"] = f"{tpl_base} [{tag}].%(ext)s"
            if sub_mode in ("srt", "embed") and not t.get("subtitle_warning"):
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

    def _http_media(self, t, urls, part, dest, headers, phase, base, span):
        def check():
            if t.get("flag") or self.stopping:
                raise TaskAborted(t.get("flag") or "pause")

        def progress(done, total, speed):
            t.update(phase=phase, downloaded=done, total=total, speed=speed,
                     progress=round(base + span * done / total, 1) if total else base,
                     eta=int((total - done) / speed) if total > done and speed else None)

        last = None
        for u in urls:
            proxy = self.pick_proxy(u)
            routes = [proxy, ""] if proxy and self.settings["proxy_mode"] == "auto" else [proxy]
            for route in routes:
                op = urllib.request.build_opener(urllib.request.ProxyHandler(
                    {"http": route, "https": route} if route else {}))
                for restart in (False, True):
                    check()
                    try:
                        offset = os.path.getsize(part) if not restart and os.path.isfile(part) else 0
                        hdr = dict(headers)
                        if offset:
                            hdr["Range"] = f"bytes={offset}-"
                        resp = op.open(urllib.request.Request(u, headers=hdr), timeout=20)
                        try:
                            receive_media(resp, part, offset, lambda n: self.bandwidth.consume(t, n), progress, check)
                        finally:
                            resp.close()
                        os.replace(part, dest)
                        return
                    except TaskAborted:
                        raise
                    except InvalidRange as exc:
                        last = exc
                        if offset and not restart:
                            continue
                    except Exception as exc:
                        last = exc
                    break
        raise last or ValueError("无可用媒体地址，请重新解析。")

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
                file_path = os.path.join(workdir(t), f"P{b_idx}.{ext}")
            elif b_idx > 0:
                file_path = os.path.join(workdir(t), f"{safe_title} [P{b_idx}].{ext}")
            else:
                if val == "cover":
                    tag = "封面原图"
                elif val.isdigit():
                    tag = f"原图P{val}"
                else:
                    tag = "原图"
                file_path = os.path.join(workdir(t), f"{safe_title} [{tag}].{ext}")
        else:
            if in_sub:
                file_path = os.path.join(workdir(t), f"P{b_idx}.mp4")
            elif b_idx > 0:
                file_path = os.path.join(workdir(t), f"{safe_title} [P{b_idx}].mp4")
            else:
                if kind == "v" and val.isdigit():
                    tag = RES_NAMES.get(int(val), f"{val}P")
                elif kind == "v" and val.lower().startswith("p") and val[1:].isdigit():
                    tag = f"视频P{val[1:]}"
                else:
                    tag = val.upper()
                base_name = f"{safe_title} [{tag}]" if kind == "v" else safe_title
                file_path = os.path.join(workdir(t), f"{base_name}.mp4")

        part_path = file_path + ".part"
        if file_path not in t["files"]:
            t["files"].append(file_path)

        haystack = t["url"] + " " + first_url
        is_ig = bool(re.search(r"(?:instagram\.com|cdninstagram\.com|fbcdn\.net)", haystack, re.I))
        is_x = bool(re.search(r"(?:x\.com|twitter\.com|twimg\.com)", haystack, re.I))
        is_bili = bool(re.search(r"(?:bilibili\.com|hdslb\.com|bilivideo\.com|bilivideo\.cn|mountaintoys)", haystack, re.I))
        if is_bili and urls:
            urls = [c for u in urls for c in _bili_url_candidates(u)]
        referer = "https://www.instagram.com/" if is_ig else (
            "https://x.com/" if is_x else ("https://www.bilibili.com/" if is_bili else "https://www.douyin.com/")
        )
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Referer": referer,
        }

        def try_download(url_list):
            self._http_media(t, url_list, part_path, file_path, headers,
                             "原图" if kind == "img" else "视频", 0, 100)

        try:
            if not urls:
                raise RuntimeError("refresh")
            try_download(urls)
        except TaskAborted:
            raise
        except ValueError:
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
            refreshed = streams.get(t["choice"]) or []
            if kind == "a" and not refreshed and is_douyin_url(t["url"]):
                refreshed = next((value for key, value in streams.items() if key.startswith("v:")), [])
            if not refreshed or (is_x and first_url and not any(
                    urlparse(u).path == urlparse(first_url).path for u in refreshed)):
                raise ValueError("原选项已不可用，请重新解析并选择媒体。") from None
            urls = refreshed
            t["direct_urls"] = urls
            try_download(urls)

        if kind == "img":
            return file_path

        if kind == "a":
            t.update(status="processing", phase="转换音频", speed=0, eta=None)
            afmt = val if val in ("mp3", "m4a", "flac") else (self.settings.get("audio_format") or "mp3")
            out_audio = os.path.join(workdir(t), f"{safe_title}.{afmt}")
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
        out_path = os.path.join(workdir(t), f"{safe_base} [{tag}].mp4")
        v_tmp = out_path + ".v.m4s"
        a_tmp = out_path + ".a.m4s"
        for f in (out_path, v_tmp, a_tmp):
            if f not in t["files"]:
                t["files"].append(f)

        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36",
            "Referer": "https://www.bilibili.com/",
        }
        def _dl_stream(raw_url, dst, phase_name, pct_base, pct_span):
            self._http_media(t, _bili_url_candidates(raw_url), dst + ".part", dst, headers,
                             phase_name, pct_base, pct_span)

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
        """执行 yt-dlp 下载，并由 FFmpeg 处理指定的远程片段。"""
        t["_remote_clip"] = bool(t.get("clip"))
        if t["_remote_clip"]:
            t.update(phase="截取视频片段")
        if not t["_remote_clip"]:
            return self._extract_download(t)
        # FFmpegFD checks availability before constructing the downloader. Like
        # the yt-dlp CLI, also provide the location in this worker's context.
        from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
        location = FFmpegPostProcessor._ffmpeg_location
        token = location.set(FFMPEG)
        try:
            return self._extract_download(t)
        finally:
            location.reset(token)

    def _record_quality(self, t, result):
        width, height = result.get("width"), result.get("height")
        if width and height and re.fullmatch(r"v:\d+", t["choice"]):
            actual = min(int(width), int(height))
            if int(t["choice"][2:]) != actual:
                t["label"] = f"{width}×{height}"
                self.toast(f"所选画质不可用，实际下载为 {t['label']}", "info")

    def _extract_download(self, t):
        host = (urlparse(t["url"]).hostname or "").lower()
        is_bili = any(host == d or host.endswith("." + d) for d in ("bilibili.com", "b23.tv"))
        if not is_bili:
            def extract(extra):
                opts = {**self._build_opts(t), **extra}
                return self.run_ydl(t["url"], opts, lambda y: y.extract_info(t["url"], download=True),
                                    check_abort=check_abort)

            def check_abort():
                if t.get("flag"):
                    raise TaskAborted(t["flag"])

            info = download_youtube(t, extract, check_abort) if is_youtube(t["url"]) else extract({})
            reqs = (info or {}).get("requested_downloads") or []
            result = reqs[-1] if reqs else (info or {})
            self._record_quality(t, result)
            return result.get("filepath") or result.get("_filename") or ""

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
                result = reqs[-1] if reqs else (info or {})
                self._record_quality(t, result)
                return result.get("filepath") or result.get("_filename") or ""
            except TaskAborted:
                raise
            except Exception as e:
                last_err = e
                msg = str(e).lower()
                if not any(k in msg for k in ("ssl", "eof", "connection", "timeout", "reset", "403", "502", "503")):
                    raise
        raise last_err
