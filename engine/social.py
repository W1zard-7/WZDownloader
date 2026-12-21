"""X and Instagram previews using site and extension metadata."""
import json
import re
import urllib.parse
import urllib.request

from .common import _QuietLogger
from .links import RES_NAMES


class SocialSources:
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

        for position, md in enumerate(media_list, 1):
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
                    if len(media_list) > 1:
                        val += f"_p{position}"
                        label = f"P{position} · {label}"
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
            for p_short in direct_prog:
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
                options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 · M4A", "size": 0, "kind": "audio", "thumbnail": thumb})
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
