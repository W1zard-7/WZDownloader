"""Opt-in component upgrades for portable Windows releases from the project's GitHub repository."""
from __future__ import annotations

from dataclasses import dataclass
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import shutil
import threading
import urllib.request
from urllib.parse import urlsplit

from . import release_files as files, tool_store

BASE = "https://github.com/W1zard-7/WZDownloader/releases"
API = "https://api.github.com/repos/W1zard-7/WZDownloader/releases/latest"
HOSTS = {"github.com", "api.github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}


def installation():
    if not getattr(sys, "frozen", False):
        return None
    core = Path(sys.executable).resolve()
    root = core.parents[2] if len(core.parents) >= 3 else None
    if root and root / files.CORE == core and (root / "WZDownloader.exe").is_file():
        return root
    return None


class ReleaseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlsplit(newurl)
        files.require(parsed.scheme == "https" and parsed.netloc in HOSTS, "更新地址异常，已停止。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url, proxy, version):
    parsed = urlsplit(url)
    files.require(parsed.scheme == "https" and parsed.netloc in HOSTS)
    handler = urllib.request.ProxyHandler({"https": proxy} if proxy else {})
    request = urllib.request.Request(url, headers={"User-Agent": f"WZDownloader/{version}",
                                                "Accept": "application/vnd.github+json" if url == API else "*/*"})
    return urllib.request.build_opener(handler, ReleaseRedirects()).open(request, timeout=12)


def _release(current, proxy):
    with _open(API, proxy, current) as response:
        data = json.loads(response.read(2 * 1024 * 1024))
    tag = str(data.get("tag_name") or "")
    files.require(re.fullmatch(r"[vV]?[0-9]+\.[0-9]+\.[0-9]+", tag) and not data.get("draft")
                  and not data.get("prerelease"), "无法识别正式发布版本。")
    version = tag.lstrip("vV")
    files.require(files.VERSION.fullmatch(version))
    prefix = f"{BASE}/download/{tag}/"
    assets = {}
    for item in data.get("assets", []):
        url = str(item.get("browser_download_url") or "")
        name = url.removeprefix(prefix)
        if url.startswith(prefix) and re.fullmatch(r"[A-Za-z0-9._-]+", name) and item.get("name", name) == name:
            assets[name] = item
    full = assets.get(f"WZDownloader_v{version}_Windows_x64.zip") or assets.get("WZDownloader_x64.zip", {})
    newer = tuple(map(int, version.split("."))) > tuple(map(int, current.split(".")))
    index = assets.get(files.index_name(version), {})
    can_update = bool(re.fullmatch(r"sha256:[0-9a-f]{64}", str(index.get("digest", "")))
                      and type(index.get("size")) is int and 0 < index["size"] <= files.MAX_INDEX)
    result = dict(ok=True, updated=newer, version=version, text=str(data.get("body") or "")[:6000],
                  path=full.get("browser_download_url", ""), msg=f"{BASE}/tag/{tag}", incremental=newer and can_update)
    return result, assets


def latest_release(current, proxy):
    result, _ = _release(current, proxy)
    result["incremental"] &= installation() is not None
    return result


@dataclass(frozen=True)
class Plan:
    version: str
    groups: dict
    urls: dict
    changed: list[str]
    reuse: dict[str, str]


def _manifest(current, proxy, stop, version=None):
    release, assets = _release(current, proxy)
    latest = release["version"]
    if version is not None:
        files.require(latest == version and release["incremental"], "版本或清单已变化，请重新检查更新。")
    else:
        files.require(latest == current or release["updated"], "当前没有更新的工具版本。")
    item = assets.get(files.index_name(latest), {})
    files.require(re.fullmatch(r"sha256:[0-9a-f]{64}", str(item.get("digest", "")))
                  and type(item.get("size")) is int and 0 < item["size"] <= files.MAX_INDEX,
                  "发布页暂未提供可校验的工具清单。")
    buf = io.BytesIO()
    with _open(item["browser_download_url"], proxy, current) as src:
        files.copy_checked(src, {"size": item["size"], "sha256": item["digest"][7:]}, buf, stop)
    return latest, files.parse_index(buf.getvalue(), latest), assets


def _url(assets, version, key, group):
    part = assets.get(files.archive_name(version, key), {})
    files.require(part.get("digest") == "sha256:" + group["sha256"] and part.get("size") == group["size"],
                  "发布页缺少匹配的组件包，请改用完整包。")
    return part["browser_download_url"]


def plan_update(root, current, version, proxy, stop):
    files.require(root is not None, "请使用完整解压的免安装版。")
    _, groups, assets = _manifest(current, proxy, stop, version)
    changed = files.changed_groups(root, groups, stop)
    reuse = {}
    for key in tool_store.TOOLS:
        if key in changed and (active := tool_store.selected(root, key)):
            if active["files"] == groups[key]["files"]:
                package = tool_store.folder(root, key) / active["sha256"]
                for name in active["files"]:
                    reuse[name] = (package / name).relative_to(root).as_posix()
                changed.remove(key)
    urls = {k: _url(assets, version, k, groups[k]) for k in changed}
    return Plan(version, groups, urls, changed, reuse)


class ComponentUpdates:
    """A single background job. The desktop only supplies an action and version, never a path or URL."""
    def __init__(self, current, pick_proxy):
        self.current = current
        self.pick_proxy = pick_proxy
        self.root = installation()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.status = dict(ok=True, state="idle")
        self.plan = None
        self.thread = None
        self.tools = ToolUpdates(self)

    def action(self, command, version):
        with self.lock:
            if command == "status":
                return dict(self.status)
            if command == "cancel":
                if version == self.status.get("version") and self.status["state"] in ("checking", "preparing"):
                    self.stop.set()
                return dict(self.status)
            if not self.root or not isinstance(version, str) or not files.VERSION.fullmatch(version):
                return dict(ok=False, error="请在完整免安装版中检查更新。")
            if self.status["state"] in ("checking", "preparing"):
                return dict(self.status)
            if command == "plan":
                self.plan = None
                self.status = dict(ok=True, version=version, state="checking", msg="核对本机文件与新版清单…")
            elif command == "install" and self.plan and version == self.plan.version and self.status["state"] == "ready":
                self.status.update(state="preparing", msg="正在准备新版目录…", received=0)
            else:
                return dict(ok=False, error="请先检查增量更新。")
            self.stop.clear()
            self.thread = threading.Thread(target=self._run, args=(version,), daemon=True, name="WZ-update")
            self.thread.start()
            return dict(self.status)

    def _set(self, **values):
        with self.lock:
            self.status.update(values)

    def _run(self, version):
        try:
            proxy = self.pick_proxy(API)
            if self.plan is None:
                plan = plan_update(self.root, self.current, version, proxy, self.stop)
                with self.lock:
                    files.check_cancel(self.stop)
                    self.plan = plan
                    self.status.update(state="ready", msg="校验通过后生成同级新版目录，旧版会保留。",
                                       components=[files.LABELS[k] for k in plan.changed],
                                       total=sum(plan.groups[k]["size"] for k in plan.changed))
                return
            plan = self.plan

            def advance(count):
                with self.lock:
                    self.status["received"] += count

            def download(key, dest):
                files.check_cancel(self.stop)
                with _open(plan.urls[key], proxy, self.current) as src:
                    files.copy_checked(src, plan.groups[key], dest, self.stop, advance)
                self._set(msg="正在校验和组装新版…")

            target = files.install(self.root, version, plan.groups, plan.changed, download, stop=self.stop,
                                   progress=lambda key: self._set(msg="正在下载" + files.LABELS[key] + "…"),
                                   local_source=lambda name: files.local_file(self.root, plan.reuse.get(name, name)))
            self._set(state="done", path=str(target / "WZDownloader.exe"), msg="新版已就绪。请先退出旧版，再打开新版。")
        except files.Cancelled as exc:
            self._set(state="cancelled", msg=str(exc))
        except files.UpdateError as exc:
            self._set(state="error", msg=str(exc))
        except PermissionError:
            self._set(state="error", msg="当前目录无法写入，请改用完整包。")
        except Exception:
            self._set(state="error", msg="组件更新未完成，已保留旧版。请检查网络或改用完整包。")

    def shutdown(self):
        with self.lock:
            self.stop.set()
            self.tools.stop.set()
            thread = self.thread
        if thread and thread.is_alive():
            thread.join(timeout=1.2)


class ToolUpdates:
    """Stage one compatible tool at a time. Neither update nor rollback rewrites an active binary."""
    def __init__(self, owner):
        self.owner = owner
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.offers = {}

    def _report(self, message, ok=True):
        rows = []
        for key, (_, _, base) in tool_store.TOOLS.items():
            active = tool_store.selected(self.owner.root, key)
            current = active["standalone"]["version"] if active else base
            group, _ = self.offers.get(key, ({}, ""))
            rows.append(dict(key=key, title=files.LABELS[key], current=current, restore=bool(active),
                             version=group.get("standalone", {}).get("version", ""), size=group.get("size", 0)))
        return dict(ok=ok, msg=message, tools=rows)

    def _check(self):
        self.offers.clear()
        owner = self.owner
        version, groups, assets = _manifest(owner.current, owner.pick_proxy(API), self.stop)
        for key, (_, _, base) in tool_store.TOOLS.items():
            group = groups[key]
            if not tool_store.compatible(key, group):
                continue
            active = tool_store.selected(owner.root, key)
            current = active["standalone"]["version"] if active else base
            offered = group["standalone"]["version"]
            if tuple(map(int, offered.split("."))) > tuple(map(int, current.split("."))):
                self.offers[key] = (group, _url(assets, version, key, group))
        return self._report("可按需更新以下工具。" if self.offers else "三个工具均无可用更新。")

    def action(self, command, key):
        if command == "cancel":
            self.stop.set()
            return dict(ok=True)
        if not self.owner.root or not self.lock.acquire(blocking=False):
            return dict(ok=False, msg="工具更新忙或未使用完整便携版。")
        try:
            self.stop.clear()
            if command == "check":
                return self._check()
            if command == "local":
                return self._report("下次启动时使用以下版本。")
            files.require(isinstance(key, str) and key in tool_store.TOOLS, "未知的工具。")
            root = self.owner.root
            if command == "restore":
                tool_store.restore(root, key)
                self.offers.pop(key, None)
                return self._report("已选择随包版本，重启应用后生效。")
            files.require(command == "install" and key in self.offers, "请先检查可用版本。")
            group, url = self.offers[key]
            required = group["size"] + sum(item["size"] for item in group["files"].values())
            files.require(shutil.disk_usage(root).free > required + 16 * 1024 * 1024, "程序所在磁盘空间不足。")
            with tempfile.TemporaryFile(dir=root) as archive:
                with _open(url, self.owner.pick_proxy(url), self.owner.current) as src:
                    files.copy_checked(src, group, archive, self.stop)
                tool_store.stage(root, key, group, archive, self.stop)
            self.offers.pop(key, None)
            return self._report("已单独更新" + files.LABELS[key] + "，重启应用后生效。")
        except files.UpdateError as exc:
            return self._report(str(exc), False)
        except Exception:
            return self._report("工具更新未完成，原版本保持可用。请检查网络和写入权限。", False)
        finally:
            self.lock.release()
