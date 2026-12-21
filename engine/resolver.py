"""Resolve a media preview, including Bilibili albums and extension submissions."""
import html
import json
import re
import urllib.parse
import urllib.request

from media_lists import bili_video
from .common import _QuietLogger
from .douyin import DouyinSource
from .links import RES_NAMES, extract_url_from_text, is_douyin_url
from .social import SocialSources


class MediaResolver(DouyinSource, SocialSources):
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
            except Exception as exc:
                raise ValueError("Instagram 快拍 (Stories) 需要登录态，请先在已安装插件的浏览器中打开该快拍页面，即可在插件或软件端直接下载") from exc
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
        for p_short in direct_prog:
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
        options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 · M4A", "size": 0, "kind": "audio"})
        options.append({"value": "a:flac", "label": "FLAC", "sub": "仅音频 · FLAC", "size": 0, "kind": "audio"})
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
        if bili_video(url) and "p" in urllib.parse.parse_qs(urllib.parse.urlsplit(url).query):
            data["url"] = url  # Some extractors omit the selected part in webpage_url.
        self.parsed[data["url"]] = data
        self.parsed[url] = data
        return data
