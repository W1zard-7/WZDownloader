"""The lifecycle and RPC client of the local aria2 process."""
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import threading
import time
import urllib.request
import uuid

from .config import APP_VERSION, ARIA2C, DHT_FILE, TRACKERS_FILE
from .common import TaskAborted
from .links import clean_error


DEFAULT_BT_TRACKERS = (
    "udp://tracker.opentrackr.org:1337/announce",
    "udp://open.stealth.si:80/announce",
    "udp://tracker.torrent.eu.org:451/announce",
    "udp://exodus.desync.com:6969/announce",
    "udp://open.demonii.com:1337/announce",
    "udp://tracker.moeking.me:6969/announce",
    "udp://explodie.org:6969/announce",
    "udp://tracker1.bt.moack.co.kr:80/announce",
    "udp://tracker.theoks.net:6969/announce",
    "udp://tracker-udp.gbitt.info:80/announce",
    "udp://p4p.arenabg.com:1337/announce",
    "udp://movies.zsw.ca:6969/announce",
    "http://tracker.opentrackr.org:1337/announce",
    "http://tracker.openbittorrent.com:80/announce",
    "https://tracker.gbitt.info:443/announce",
    "https://tracker.tamersunion.org:443/announce",
    "https://tracker.loligirl.cn:443/announce",
)


class Aria2Engine:
    """内置 aria2c 本地 JSON-RPC 守护引擎：负责多线程文件直链下载、Magnet 磁力链与 .torrent BT 下载"""
    def __init__(self, mgr):
        self._mgr = mgr
        self._lock = threading.Lock()
        self._proc = None
        self._closed = False
        self._port = None
        self._secret = uuid.uuid4().hex
        self._direct_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self._version_cache = ""
        self.configured_trackers = 0

    def get_version(self):
        if self._version_cache:
            return self._version_cache
        if not os.path.isfile(ARIA2C):
            return "未内置"
        try:
            r = subprocess.run(
                [ARIA2C, "--version"],
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=4,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            first = (r.stdout.decode("utf-8", "ignore").splitlines() or [""])[0]
            m = re.search(r"aria2 version\s+([\d.]+)", first, re.I)
            self._version_cache = m.group(1) if m else "未知"
        except Exception:
            self._version_cache = "不可用"
        return self._version_cache

    @staticmethod
    def tracker_config(entries):
        # Use the same list on launch and hot reload. Bound very long custom lists.
        selected, length = [], 0
        for item in entries:
            if len(selected) == 128 or length + len(item) + 1 > 20000:
                break
            if "," not in item and not any(ch.isspace() for ch in item):
                selected.append(item)
                length += len(item) + 1
        return selected

    def tracker_stats(self):
        entries = self.load_trackers()
        running = bool(self._proc is not None and self._proc.poll() is None and self._port)
        return dict(tracker_count=len(entries), tracker_configured=self.configured_trackers if running else 0,
                    tracker_planned=len(self.tracker_config(entries)), tracker_running=running)

    def load_trackers(self):
        seen = []
        if os.path.isfile(TRACKERS_FILE):
            try:
                with open(TRACKERS_FILE, "r", encoding="utf-8", errors="ignore") as f:
                    for line in f:
                        t = line.strip()
                        if t and re.match(r"^(?:udp|https?)://", t, re.I) and t not in seen:
                            seen.append(t)
            except Exception:
                pass
        for t in DEFAULT_BT_TRACKERS:
            if t not in seen:
                seen.append(t)
        return seen

    def _pick_free_port(self):
        for p in range(17891, 17930):
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                try:
                    s.bind(("127.0.0.1", p))
                    return p
                except OSError:
                    continue
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def ensure_started(self):
        with self._lock:
            if self._closed:
                raise TaskAborted("pause")
            if self._proc is not None and self._proc.poll() is None and self._port:
                return
            if not os.path.isfile(ARIA2C):
                raise RuntimeError("未找到内置 aria2c 下载引擎 (bin/aria2c.exe)")
            self._port = self._pick_free_port()
            stop_seed = bool(self._mgr.settings.get("bt_stop_seeding", True))
            entries = self.tracker_config(self.load_trackers())
            trackers_csv = ",".join(entries)
            cmd = [
                ARIA2C,
                "--enable-rpc=true",
                "--rpc-listen-all=false",
                f"--rpc-listen-port={self._port}",
                f"--rpc-secret={self._secret}",
                f"--stop-with-process={os.getpid()}",
                "--disable-ipv6=true",
                "--continue=true",
                "--auto-save-interval=3",
                f"--max-overall-download-limit={int(self._mgr.settings.get('limit_kib', 0)) * 1024}",
                "--max-connection-per-server=16",
                "--split=16",
                "--min-split-size=1M",
                "--max-concurrent-downloads=20",
                "--file-allocation=none",
                "--auto-file-renaming=false",
                "--allow-overwrite=true",
                "--connect-timeout=15",
                "--timeout=25",
                "--max-tries=5",
                "--retry-wait=2",
                "--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "--enable-dht=true",
                "--enable-dht6=false",
                f"--dht-file-path={DHT_FILE}",
                "--bt-enable-lpd=true",
                "--enable-peer-exchange=true",
                "--bt-save-metadata=false",
                "--follow-torrent=mem",
                f"--seed-time={'0' if stop_seed else '30'}",
                f"--seed-ratio={'0.0' if stop_seed else '1.0'}",
                "--quiet=true",
            ]
            if trackers_csv:
                cmd.append(f"--bt-tracker={trackers_csv}")
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000 if os.name == "nt" else 0,
            )
            deadline = time.time() + 5.0
            last_err = None
            while time.time() < deadline:
                if self._proc.poll() is not None:
                    raise RuntimeError(f"aria2c 启动异常退出 (code={self._proc.returncode})")
                try:
                    v = self._rpc_unlocked("aria2.getVersion")
                    if isinstance(v, dict) and v.get("version"):
                        self._version_cache = str(v["version"])
                    self.configured_trackers = len(entries)
                    return
                except Exception as e:
                    last_err = e
                    time.sleep(0.15)
            raise RuntimeError(f"aria2c 本地 RPC 服务未就绪：{last_err}")

    def _rpc_unlocked(self, method, params=None):
        body = json.dumps({
            "jsonrpc": "2.0",
            "id": "wz",
            "method": method,
            "params": [f"token:{self._secret}", *(params or [])],
        }).encode("utf-8")
        req = urllib.request.Request(
            f"http://127.0.0.1:{self._port}/jsonrpc",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            raw = self._direct_opener.open(req, timeout=6).read().decode("utf-8")
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", "ignore")
            try:
                err_obj = json.loads(err_body).get("error") or {}
                raise RuntimeError(err_obj.get("message") or f"aria2 RPC HTTP {he.code}")
            except RuntimeError:
                raise
            except Exception:
                raise RuntimeError(f"aria2 RPC HTTP {he.code}") from he
        resp = json.loads(raw)
        if "error" in resp:
            raise RuntimeError((resp["error"] or {}).get("message") or str(resp["error"]))
        return resp.get("result")

    def rpc(self, method, params=None):
        self.ensure_started()
        return self._rpc_unlocked(method, params)

    def sync_seeding_policy(self):
        with self._lock:
            if self._proc is None or self._proc.poll() is not None or not self._port:
                return
        stop_seed = bool(self._mgr.settings.get("bt_stop_seeding", True))
        try:
            self._rpc_unlocked("aria2.changeGlobalOption", [{
                "seed-time": "0" if stop_seed else "30",
                "seed-ratio": "0.0" if stop_seed else "1.0",
            }])
        except Exception:
            pass

    def update_trackers(self):
        sources = (
            "https://cf.trackerslist.com/best.txt",
            "https://raw.githubusercontent.com/ngosang/trackerslist/master/trackers_best.txt",
            "https://ngosang.github.io/trackerslist/trackers_best.txt",
        )
        proxy = self._mgr.pick_proxy(sources[1])
        openers = []
        if proxy:
            openers.append(urllib.request.build_opener(urllib.request.ProxyHandler({"http": proxy, "https": proxy})))
        if not proxy or self._mgr.settings.get("proxy_mode") == "auto":
            openers.append(self._direct_opener)
        fetched = []
        last_err = None
        for src in sources:
            for op in openers:
                try:
                    req = urllib.request.Request(src, headers={"User-Agent": f"WZDownloader/{APP_VERSION}"})
                    txt = op.open(req, timeout=10).read().decode("utf-8", "ignore")
                    lines = [x.strip() for x in txt.splitlines() if re.match(r"^(?:udp|https?)://", x.strip(), re.I)]
                    if len(lines) >= 5:
                        fetched = lines
                        break
                except Exception as e:
                    last_err = e
            if fetched:
                break
        if not fetched:
            return {"ok": False, "error": f"拉取公共 Tracker 列表失败：{clean_error(last_err)}"}
        merged = []
        for t in (*fetched, *DEFAULT_BT_TRACKERS):
            if t not in merged:
                merged.append(t)
        configured = self.tracker_config(merged)
        try:
            with self._lock:
                store = Path(TRACKERS_FILE)
                tmp = store.with_suffix(".txt.new")
                tmp.write_text("\n".join(merged) + "\n", encoding="utf-8")
                tmp.replace(store)
                running = bool(self._proc is not None and self._proc.poll() is None and self._port)
                if running:
                    result = self._rpc_unlocked("aria2.changeGlobalOption", [{"bt-tracker": ",".join(configured)}])
                    if result != "OK":
                        raise RuntimeError("引擎未确认本次配置")
                    self.configured_trackers = len(configured)
        except OSError as err:
            return {"ok": False, "error": f"更新 Tracker 失败：{clean_error(err)}", **self.tracker_stats()}
        except Exception as err:
            return {"ok": False, "error": f"列表已保存，引擎应用失败，下次启动时重试。{clean_error(err)}",
                    **self.tracker_stats()}
        status = "已配置" if running else "引擎下次启动时配置"
        return {"ok": True, "count": len(merged), **self.tracker_stats(),
                "msg": f"已收录 {len(merged)} 条 Tracker，{status} {len(configured)} 条。"}

    def shutdown(self):
        with self._lock:
            self._closed = True
            proc = self._proc
            self._proc = None
            if proc is None or proc.poll() is not None:
                return
            # Pause first so that aria2 flushes the disk cache and writes the
            # completed pieces to its control file before the process exits.
            try:
                self._rpc_unlocked("aria2.forcePauseAll")
                for _ in range(20):
                    if not self._rpc_unlocked("aria2.tellActive", [["gid"]]):
                        break
                    time.sleep(.05)
            except (OSError, RuntimeError, ValueError):
                pass
            try:
                self._rpc_unlocked("aria2.forceShutdown")
                proc.wait(timeout=1.5)
            except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired):
                if proc.poll() is None:
                    proc.terminate()
