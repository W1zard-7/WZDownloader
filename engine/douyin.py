"""Douyin desktop browser session, page metadata and quality mapping."""
import base64
import json
import os
import re
import socket
import subprocess
import time
import urllib.request

from .browser import find_browser_exe
from .config import DATA_DIR
from .links import RES_NAMES, resolve_douyin_aweme_id


class DouyinSource:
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
        options.append({"value": "a:m4a", "label": "M4A", "sub": "仅音频 · AAC 192k", "size": 0, "kind": "audio"})
        options.append({"value": "a:flac", "label": "FLAC", "sub": "仅音频 · FLAC", "size": 0, "kind": "audio"})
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
