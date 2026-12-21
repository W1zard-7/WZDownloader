"""Direct, torrent and magnet transfer including retry policy and file validation."""
import base64
import os
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request

from transfer_files import workdir
from .common import TaskAborted
from .links import clean_error


class AriaTransfer:
    def _fetch_remote_torrent_b64(self, url):
        proxy = self.pick_proxy(url)
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({})))
        last_err = None
        for op in openers:
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                data = op.open(req, timeout=15).read(15 * 1024 * 1024)
                if data:
                    return base64.b64encode(data).decode("ascii")
            except Exception as e:
                last_err = e
        raise RuntimeError(f"下载远程种子文件失败：{clean_error(last_err)}")

    def _download_aria2_task(self, t):
        """通过内置 aria2c 下载直链文件、磁力链接 (Magnet) 或本地/远程 .torrent 种子"""
        choice = str(t.get("choice") or "aria2:direct")
        url = t["url"]
        out_dir = workdir(t)
        os.makedirs(out_dir, exist_ok=True)

        def _run_once(proxy_str="", referer_str=""):
            if choice == "aria2:torrent":
                if not os.path.isfile(url):
                    raise RuntimeError(f"种子文件不存在：{url}")
                with open(url, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                bt_opts = {"dir": out_dir}
                if t.get("select_files"):
                    bt_opts["select-file"] = ",".join(map(str, t["select_files"]))
                gid = self.aria2.rpc("aria2.addTorrent", [b64, [], bt_opts])
            elif choice == "aria2:magnet":
                if re.match(r"^https?://", url, re.I):
                    b64 = self._fetch_remote_torrent_b64(url)
                    gid = self.aria2.rpc("aria2.addTorrent", [b64, [], {"dir": out_dir}])
                else:
                    gid = self.aria2.rpc("aria2.addUri", [[url], {"dir": out_dir}])
            else:
                opts = {"dir": out_dir, "follow-torrent": "false"}
                if t.get("aria2_out"):
                    opts["out"] = t["aria2_out"]
                if proxy_str:
                    opts["all-proxy"] = proxy_str
                if referer_str:
                    opts["referer"] = referer_str
                gid = self.aria2.rpc("aria2.addUri", [[url], opts])

            st = {}
            while True:
                if self.stopping:
                    raise TaskAborted("pause")
                if t.get("flag"):
                    flg = t["flag"]
                    try:
                        self.aria2.rpc("aria2.forceRemove", [gid])
                    except Exception:
                        pass
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    raise TaskAborted(flg)

                st = self.aria2.rpc("aria2.tellStatus", [gid]) or {}
                followed = st.get("followedBy") or []
                if followed:
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    gid = followed[0]
                    continue

                raw_files = [f for f in (st.get("files") or []) if f.get("path")
                             and str(f.get("selected", "true")).lower() == "true"]
                for fobj in raw_files:
                    fp = os.path.normpath(fobj["path"])
                    if fp not in t["files"]:
                        t["files"].append(fp)
                    try:
                        rel = os.path.relpath(fp, out_dir)
                        parts = rel.split(os.sep)
                        if len(parts) > 1 and parts[0] not in (".", ".."):
                            t["bt_root_dir"] = os.path.join(out_dir, parts[0])
                    except Exception:
                        pass

                bt_obj = st.get("bittorrent") or {}
                bt_name = ((bt_obj.get("info") or {}).get("name") or "").strip()
                if bt_name and t.get("title") != bt_name:
                    t["title"] = bt_name
                elif choice == "aria2:direct" and not t.get("aria2_out") and raw_files:
                    bn = os.path.basename(raw_files[0]["path"])
                    if bn:
                        t["title"] = bn
                        t["aria2_out"] = bn

                total = int(st.get("totalLength") or 0)
                done = int(st.get("completedLength") or 0)
                spd = int(st.get("downloadSpeed") or 0)
                conns = int(st.get("connections") or 0)
                seeders = int(st.get("numSeeders") or 0)
                rem = int((total - done) / spd) if (spd > 0 and total > done) else None
                pct = round(done / total * 100, 1) if total > 0 else 0.0

                if choice in ("aria2:magnet", "aria2:torrent") or bt_obj:
                    if total <= 0 and not bt_name:
                        phase = f"获取磁力元数据 · {conns} 节点"
                    else:
                        phase = f"BT · {conns} 连接 / {seeders} 做种"
                else:
                    phase = f"高速直下 · {conns} 连接" if conns > 1 else "直链下载"

                t.update(downloaded=done, total=total, progress=pct, speed=spd, eta=rem, phase=phase)

                st_status = st.get("status")
                if st_status == "complete":
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    break
                if (choice in ("aria2:magnet", "aria2:torrent") or bt_obj) and str(st.get("seeder")).lower() == "true" and total > 0 and done >= total:
                    if self.settings.get("bt_stop_seeding", True):
                        try:
                            self.aria2.rpc("aria2.forceRemove", [gid])
                        except Exception:
                            pass
                        try:
                            self.aria2.rpc("aria2.removeDownloadResult", [gid])
                        except Exception:
                            pass
                    break
                if st_status == "error":
                    ecode = str(st.get("errorCode") or "")
                    emsg = st.get("errorMessage") or f"aria2 下载失败 (code={ecode})"
                    try:
                        self.aria2.rpc("aria2.removeDownloadResult", [gid])
                    except Exception:
                        pass
                    err = RuntimeError(emsg)
                    err.aria2_code = ecode
                    raise err
                time.sleep(0.38)

            if choice in ("aria2:magnet", "aria2:torrent"):
                if not raw_files:
                    raise RuntimeError("下载引擎未返回 BT 文件清单，无法确认任务完成。")
                selected = set(t.get("select_files") or [])
                if selected and (len(raw_files) != len(selected) or
                                 (all("index" in f for f in raw_files) and
                                  {int(f["index"]) for f in raw_files} != selected)):
                    raise RuntimeError("BT 完成清单与所选文件不一致，请检查后重试。")
                folder = Path(out_dir).resolve()
                fresh = []
                for row in raw_files:
                    part = Path(row["path"])
                    if not part.resolve().is_relative_to(folder) or part.is_symlink() or part.resolve() == folder:
                        raise RuntimeError("BT 文件不在本任务的保存目录。")
                    if row.get("length") is not None and (
                            not part.is_file() or part.stat().st_size != int(row["length"])):
                        raise RuntimeError("BT 文件大小与下载清单不一致。")
                    fresh.append(os.path.normpath(row["path"]))
                t["files"] = fresh
                if len(fresh) == 1:
                    return fresh[0]
                common = Path(os.path.commonpath(fresh))
                if common.resolve() == folder or not common.is_dir():
                    raise RuntimeError("无法判断 BT 成品目录，请检查下载清单。")
                return str(common)
            if total > 0 and done != total:
                raise RuntimeError("直链下载未收到完整数据，请重试。")
            if t.get("bt_root_dir") and os.path.exists(t["bt_root_dir"]):
                return os.path.normpath(t["bt_root_dir"])
            if raw_files:
                return os.path.normpath(raw_files[0]["path"])
            if t.get("aria2_out") and choice == "aria2:direct":
                return os.path.normpath(os.path.join(out_dir, t["aria2_out"]))
            raise RuntimeError("下载引擎未返回文件清单，请重试。")

        if choice != "aria2:direct":
            return _run_once()

        # 直链文件智能容错：优先按代理策略下载；遇网络/代理异常自动切换直连或系统代理重试，遇 403 自动补同源 Referer 重试
        p1 = self.pick_proxy(url)
        p2 = None
        if self.settings.get("proxy_mode") == "auto":
            p2 = "" if p1 else self._available_system_proxy() or None
        sp_url = urllib.parse.urlsplit(url)
        origin_ref = f"{sp_url.scheme}://{sp_url.netloc}/" if sp_url.scheme and sp_url.netloc else ""
        attempts = [(p1, "")]
        if origin_ref:
            attempts.append((p1, origin_ref))
        if p2 is not None and p2 != p1:
            attempts.append((p2, origin_ref))

        last_err = None
        for idx, (px, ref) in enumerate(attempts):
            try:
                return _run_once(proxy_str=px, referer_str=ref)
            except TaskAborted:
                raise
            except Exception as e:
                last_err = e
                ecode = getattr(e, "aria2_code", "")
                msg_low = str(e).lower()
                # HTTP 404 / 磁盘空间不足等确定性错误不重复重试
                if ecode in ("3", "9", "13", "14", "15", "16", "17", "18") or "404" in msg_low:
                    raise
                if idx + 1 < len(attempts):
                    continue
        mode = {"none": "仅直连", "system": "系统代理", "custom": "自定义代理"}.get(self.settings.get("proxy_mode"))
        if mode:
            raise RuntimeError(f"{mode}下载失败，已保持所选网络设置。{clean_error(last_err)}") from last_err
        raise last_err
