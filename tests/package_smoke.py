"""Exercise a packaged Windows core with a disposable profile and loopback test files only."""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BODY = (ROOT / "docs/assets/app-icon.png").read_bytes() * 64


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(BODY)


def verify(exe, version, tmp, *, standalone=False):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    local = f"http://127.0.0.1:{port}/api/"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def api(route, body=None, origin=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(local + route, data=data, headers={"Content-Type": "application/json"})
        if origin:
            request.add_header("Origin", origin)
        with opener.open(request, timeout=20) as r:
            return json.load(r)

    profile = tmp / "WZDownloader"
    profile.mkdir()
    out = tmp / "out"
    out.mkdir()
    (out / "fixture.bin").write_bytes(b"untouched")
    (profile / "settings.json").write_text(json.dumps(dict(
        save_dir=str(out), clipboard_monitor=False, check_updates=False, check_ytdlp_updates=False,
        cookie_source="none", proxy_mode="none", auto_classify=False)), encoding="utf-8")
    proc = subprocess.Popen([str(exe), "--local-port", str(port), "--parent-pid", str(os.getpid())],
                            cwd=tmp, env=dict(os.environ, APPDATA=str(tmp), LOCALAPPDATA=str(tmp),
                                            TEMP=str(tmp), TMP=str(tmp), USERPROFILE=str(tmp)),
                            creationflags=subprocess.CREATE_NO_WINDOW)
    checked = False
    try:
        end = time.monotonic() + 60
        while time.monotonic() < end and proc.poll() is None:
            try:
                ping = api("ping")
                break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError(f"core startup failed {proc.poll()}")
        assert ping["version"] == version and ping["app"] == "WZDownloader", ping.get("version")
        info = api("app_info")["info"]
        assert Path(info["data_dir"]).resolve() == profile.resolve()
        checked = True
        assert info["version"] == version and not ping["settings"]["capture_enabled"]
        assert info["js_runtime"] and info["ytdlp_version"] and info["ejs_version"]
        for file in (ROOT / "extension").rglob("*"):
            if file.is_file():
                actual = Path(info["ext_path"]) / file.relative_to(ROOT / "extension")
                assert file.read_bytes() == actual.read_bytes(), actual.name
        print("packaged", version, *(info[k] for k in ("ytdlp_version", "ejs_version", "js_runtime", "aria2_version")))
        if tuple(map(int, version.split("."))) >= (2, 2, 0):
            report = api("diagnostics", {})
            print("Self-check", [(c["title"], c["version"], c["state"]) for c in report["checks"]])
            assert report["ok"] and report["checks"][2]["state"] == "unknown"
            assert all(c["state"] != "error" for c in report["checks"])
            assert not any(part in json.dumps(report) for part in ["http", "Cookie", "username"])
            if tuple(map(int, version.split("."))) >= (3, 1, 0):
                assert "QuickJS-NG" in info["js_runtime"]
                assert any(c["title"] == "QuickJS-NG" and c["state"] == "ok" for c in report["checks"])
                assert ping["settings"]["prefer_node"]
                assert not api("settings", {"prefer_node": False})["settings"]["prefer_node"]
                assert api("settings", {"prefer_node": True})["settings"]["prefer_node"]
            if tuple(map(int, version.split("."))) >= (3, 2, 0):
                assert api("components", dict(action="status", version=version))["state"] == "idle"
                tools = api("tools", dict(action="local"))
                assert tools["ok"] and {t["key"] for t in tools["tools"]} == {"media", "quickjs", "aria2"}
                assert all(t["restore"] is standalone and not t["version"] for t in tools["tools"])
                assert not api("tools", dict(action="install", key="media"))["ok"]
                assert not api("components", dict(action="install", version=version))["ok"]
                for origin in ("chrome-extension://" + "a" * 32, "http://127.0.0.1:" + str(port)):
                    try:
                        api("components", dict(action="plan", version=version), origin=origin)
                    except urllib.error.HTTPError as error:
                        assert error.code == 403
                    else:
                        raise AssertionError("component update must only accept native requests")
            assert api("ping?extension_version=" + version, origin="chrome-extension://" + "a" * 32)["ok"]
            assert api("diagnostics", {})["checks"][2]["state"] == "ok"
            disk = api("storage", dict(size=1048576, choice="v:2160", transcode=True))
            assert disk["ok"] and disk["required"] == 3145728 and not disk["insufficient"]
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/fixture.bin"
                result = api("smart_add", {"url": url, "force_direct": True})
                assert result["ok"] and result.get("task_id"), result
                end = time.monotonic() + 30
                while time.monotonic() < end:
                    state = api("state")
                    if state["history"] or any(x["status"] == "error" for x in state["tasks"]):
                        break
                    time.sleep(.25)
                assert len(state["history"]) == 1 and not state["tasks"], state["tasks"]
                saved = Path(state["history"][0]["path"])
                assert saved.parent == out and saved.read_bytes() == BODY
                assert (out / "fixture.bin").read_bytes() == b"untouched"
                assert not list(out.glob(".wz-*"))
                print("aria2 + queue + history + collision OK", saved.name, hashlib.sha256(BODY).hexdigest()[:16])
                if tuple(map(int, version.split("."))) >= (2, 2, 0):
                    repeated = api("smart_submit", {"url": url})
                    assert repeated["duplicate"]["status"] == "done" and not api("state")["tasks"]
                    print("duplicate history matched without creating a job")
                if ping.get("capture_protocol") == 2:
                    assert api("settings", dict(capture_enabled=True, capture_min_mb=0))["ok"]
                    for approve in (False, True):
                        offer = api("capture", dict(protocol=2, name="capture.bin", size=len(BODY),
                                                   url=url.replace("fixture", "capture")))
                        assert offer.get("ready"), offer
                        assert len(api("state")["history"]) == 1
                        answer = api("capture_decision", dict(task_id=offer["task_id"], token=offer["token"],
                                                             accept=approve))
                        assert answer["ok"] == approve
                        end = time.monotonic() + 8
                        while time.monotonic() < end and api("state")["tasks"]:
                            time.sleep(.1)
                        assert len(api("state")["history"]) == 1 + int(approve)
                        assert (out / "capture.bin").exists() == approve
                    assert (out / "capture.bin").read_bytes() == BODY
                    assert api("settings", dict(capture_enabled=False))["ok"]
                    print("capture rollback, confirmed handoff and content verified")
            finally:
                server.shutdown()
    finally:
        if checked and proc.poll() is None:
            api("shutdown", {})
        try:
            proc.wait(timeout=12 if checked else 1)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=10)
    assert proc.returncode == 0, proc.returncode


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "build") as directory:
        verify(Path(sys.argv[1]).resolve(strict=True), sys.argv[2], Path(directory).resolve())
