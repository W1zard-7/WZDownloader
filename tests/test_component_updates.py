"""No network access. Fixtures represent the release API, a local install and checked components."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from engine import release_files as files, release_update as updates, tool_store

VERSION = "3.3.0"
CORE = files.CORE
MEDIA = "app/resources/media/ffmpeg.exe"


def identity(data):
    return dict(size=len(data), sha256=hashlib.sha256(data).hexdigest())


def zipped(payload):
    out = io.BytesIO()
    with ZipFile(out, "w") as z:
        for name, data in payload.items():
            z.writestr(name, data)
    return out.getvalue()


class Components(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(temp)
        self.root = self.base / "旧版"
        self.output = self.base / f"WZDownloader_v{VERSION}"
        self.payload = {n: n.encode() for n in files.REQUIRED}
        self.payload.update({"app/wzdownloader-compose-3.3.0-x.jar": b"app",
                             "app/other.jar": b"libs",
                             "app/WZDownloader.cfg": b"java-options=-Djpackage.app-version=3.3.0\n"})
        for name, data in self.payload.items():
            old = self.root / name
            old.parent.mkdir(parents=True, exist_ok=True)
            old.write_bytes(data if name != CORE else b"old")
        self.groups, self.assets = {}, {}
        for key in files.LABELS:
            parts = {p: data for p, data in self.payload.items() if files.component(p) == key}
            packed = zipped(parts)
            self.assets[files.archive_name(VERSION, key)] = packed
            self.groups[key] = dict(**identity(packed), files={p: identity(b) for p, b in parts.items()})
        self.index = files.index_name(VERSION)
        self.assets[self.index] = self.manifest()
        prefix = f"{updates.BASE}/download/v{VERSION}/"
        self.full = f"WZDownloader_v{VERSION}_Windows_x64.zip"
        self.assets.update({self.full: b"full", "Other_Windows_x64.zip": b"other"})
        self.release = dict(tag_name=f"v{VERSION}", assets=[
            dict(name=n, browser_download_url=prefix+n, size=len(b), digest="sha256:"+identity(b)["sha256"])
            for n, b in reversed(self.assets.items())])
        self.called = []
        self.enterContext(patch.object(updates, "_open", side_effect=self.fetch))
        self.service = updates.ComponentUpdates("3.0.0", lambda url: "")
        self.service.root = self.root
        self.addCleanup(self.service.shutdown)

    def manifest(self):
        return json.dumps(dict(schema=1, platform=files.PLATFORM, version=VERSION, components=self.groups)).encode()

    def fetch(self, url, proxy, current):
        if url == updates.API:
            return io.BytesIO(json.dumps(self.release).encode())
        name = url.split("/")[-1]
        self.called.append(name)
        return io.BytesIO(self.assets[name])

    def run_action(self, command):
        result = self.service.action(command, VERSION)
        if result.get("state") in ("checking", "preparing"):
            self.service.thread.join(timeout=5)
            self.assertFalse(self.service.thread.is_alive())
        return self.service.action("status", VERSION)

    def test_downloads_only_changed_component_and_leaves_other_files_untouched(self):
        (self.root / "user-data.txt").write_bytes(b"private")
        self.assertFalse(self.service.action("install", VERSION)["ok"])
        ready = self.run_action("plan")
        self.assertEqual(ready["state"], "ready")
        self.assertEqual(ready["components"], [files.LABELS["engine"]])
        self.assertEqual(self.called, [self.index])
        self.assertFalse(self.output.exists())
        result = self.run_action("install")
        self.assertEqual(result["state"], "done")
        self.assertEqual(result["received"], ready["total"])
        self.assertEqual(self.called, [self.index, files.archive_name(VERSION, "engine")])
        self.assertFalse((self.output / "user-data.txt").exists())
        self.assertEqual((self.root / CORE).read_bytes(), b"old")
        for n, data in self.payload.items():
            self.assertEqual((self.output / n).read_bytes(), data)

    def test_independent_repair_of_missing_aria_and_damaged_same_size_media(self):
        (self.root / "app/resources/bin/aria2c.exe").unlink()
        (self.root / MEDIA).write_bytes(b"x" * len(self.payload[MEDIA]))
        self.assertEqual(set(self.run_action("plan")["components"]),
                         {files.LABELS[k] for k in ["media", "aria2", "engine"]})
        self.assertEqual(self.run_action("install")["state"], "done")
        self.assertEqual((self.output / MEDIA).read_bytes(), self.payload[MEDIA])

    def test_no_publish_if_reused_file_changes_after_preview(self):
        self.run_action("plan")
        (self.root / MEDIA).write_bytes(b"changed")
        self.assertEqual(self.run_action("install")["state"], "error")
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.base.glob(".wz-update-*")))

    def test_damaged_manifest_and_component_are_rejected(self):
        self.assets[self.index] += b" "
        self.assertEqual(self.run_action("plan")["state"], "error")
        self.assets[self.index] = self.manifest()
        self.assertEqual(self.run_action("plan")["state"], "ready")
        self.assets[files.archive_name(VERSION, "engine")] += b"!"
        self.assertEqual(self.run_action("install")["state"], "error")
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.base.glob(".wz-update-*")))

    def test_version_binding_and_full_fallback(self):
        with patch.object(updates, "installation", return_value=self.root):
            result = updates.latest_release("3.0.0", "")
            self.assertTrue(result["incremental"])
            self.assertTrue(result["path"].endswith("/"+self.full))
            self.assertFalse(updates.latest_release("3.3.0", "")["incremental"])
            for asset in self.release["assets"]:
                asset.pop("digest")
            full_only = updates.latest_release("3.0.0", "")
            self.assertFalse(full_only["incremental"])
            self.assertEqual(full_only["path"], result["path"])
        self.assertEqual(self.run_action("plan")["state"], "error")
        self.assertEqual(self.called, [])

    def test_reject_invalid_names_and_case_collisions(self):
        group = self.groups["libraries"]["files"]
        for name in ("app/../other", "app/a:b", "app/other.jar.", "app/Other.jar", "app/aux.txt",
                     "app/dir\\a", "app//file", "/external", "app/dir/./foo"):
            group[name] = identity(b"extra")
            with self.subTest(name=name), self.assertRaises(files.UpdateError):
                files.parse_index(self.manifest(), VERSION)
            group.pop(name)

    def test_reject_extra_archive_members(self):
        archive = io.BytesIO(zipped({CORE: self.payload[CORE], "other": b"unlisted"}))
        with self.assertRaises(files.UpdateError):
            files.unpack(archive, self.groups["engine"], self.output, None)
        self.assertFalse(self.output.exists())

    def test_existing_directory_is_not_replaced(self):
        self.output.mkdir()
        sentinel = self.output / "mine.txt"
        sentinel.write_bytes(b"stay")
        self.run_action("plan")
        self.assertEqual(self.run_action("install")["state"], "error")
        self.assertEqual(sentinel.read_bytes(), b"stay")
        self.assertEqual(self.called, [self.index])

    def test_disk_full_prevents_download(self):
        self.run_action("plan")
        with patch.object(files.shutil, "disk_usage") as disk:
            disk.return_value.free = 1
            self.assertEqual(self.run_action("install")["state"], "error")
        self.assertEqual(self.called, [self.index])
        self.assertFalse(self.output.exists())

    def test_cancel_in_progress_and_reject_parallel_install(self):
        self.run_action("plan")
        started, resume = threading.Event(), threading.Event()

        def wait_download(*args):
            started.set()
            resume.wait(3)
            return self.fetch(*args)

        with patch.object(updates, "_open", side_effect=wait_download):
            self.service.action("install", VERSION)
            self.assertTrue(started.wait(3))
            thread = self.service.thread
            self.service.action("install", VERSION)
            self.assertIs(thread, self.service.thread)
            self.service.action("cancel", VERSION)
            resume.set()
            thread.join(5)
        self.assertEqual(self.service.status["state"], "cancelled")
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.base.glob(".wz-update-*")))

    def test_closed_redirect_list_and_incomplete_release(self):
        with self.assertRaises(files.UpdateError):
            updates.ReleaseRedirects().redirect_request(None, None, 302, "", {}, "https://example.org/other")
        self.release["assets"] = [a for a in self.release["assets"] if "engine.zip" not in a["name"]]
        self.assertEqual(self.run_action("plan")["state"], "error")
        self.assertFalse(self.output.exists())

    def offer_tool(self, key="aria2", edition="full", version="1.38.0"):
        tool, license_path, _ = tool_store.TOOLS[key]
        self.payload[tool] = b"updated"
        self.payload[license_path] = b"license"
        contents = {n: self.payload[n] for n in (tool, license_path)}
        archive = files.archive_name(VERSION, key)
        self.assets[archive] = zipped(contents)
        self.groups[key] = dict(**identity(self.assets[archive]), files={n: identity(b) for n, b in contents.items()},
                                standalone=dict(api=1, version=version, edition=edition))
        self.assets[self.index] = self.manifest()
        for asset in self.release["assets"]:
            data = self.assets[asset["name"]]
            asset.update(size=len(data), digest="sha256:" + identity(data)["sha256"])
        return tool

    def test_single_tool_stays_inactive_until_restart_and_can_revert_offline(self):
        tool = self.offer_tool()
        service = self.service.tools
        base = tool_store.running(self.root, "aria2")
        self.assertFalse(service.action("install", "aria2")["ok"])
        self.assertTrue(service.action("check", None)["ok"])
        self.assertEqual(self.called, [self.index])
        self.assertTrue(service.action("install", "aria2")["ok"])
        self.assertEqual(self.called, [self.index, files.archive_name(VERSION, "aria2")])
        self.assertEqual(tool_store.running(self.root, "aria2"), base)
        tool_store.running.cache_clear()
        active = tool_store.running(self.root, "aria2")
        self.assertEqual(active[0].read_bytes(), b"updated")
        self.assertEqual(active[1], "1.38.0")
        self.assertEqual((self.root / tool).read_bytes(), tool.encode())
        with patch.object(updates, "_open", side_effect=AssertionError):
            self.assertTrue(service.action("restore", "aria2")["ok"])
        tool_store.running.cache_clear()
        self.assertEqual(tool_store.running(self.root, "aria2"), base)

    def test_tool_already_on_disk_is_reused_in_whole_release(self):
        self.offer_tool()
        tools = self.service.tools
        tools.action("check", None)
        self.assertTrue(tools.action("install", "aria2")["ok"])
        ready = self.run_action("plan")
        self.assertNotIn("aria2", ready["components"])
        self.assertEqual(self.run_action("install")["state"], "done")
        self.assertEqual((self.output / "app/resources/bin/aria2c.exe").read_bytes(), b"updated")
        self.assertEqual(self.called.count(files.archive_name(VERSION, "aria2")), 1)

    def test_partial_ffmpeg_and_older_tool_ignored(self):
        self.offer_tool("media", edition="minimal", version="10.0.0")
        self.offer_tool("quickjs", version="0.10.0")
        tools = self.service.tools
        self.assertTrue(tools.action("check", None)["ok"])
        self.assertFalse(tools.offers)
        self.assertFalse(tools.action("install", "media")["ok"])
        self.assertEqual(self.called, [self.index])

    def test_tampered_tool_falls_back_to_bundled_copy(self):
        self.offer_tool()
        tools = self.service.tools
        tools.action("check", None)
        self.assertTrue(tools.action("install", "aria2")["ok"])
        path, version, _ = tool_store.running(self.root, "aria2")
        self.assertEqual(version, "1.38.0")
        path.write_bytes(b"modified")
        tool_store.running.cache_clear()
        self.assertEqual(tool_store.running(self.root, "aria2")[1], "1.37.0")

    def test_tool_hash_failure_does_not_write_pointer(self):
        self.offer_tool()
        tools = self.service.tools
        tools.action("check", None)
        self.assets[files.archive_name(VERSION, "aria2")] = b"broken"
        self.assertFalse(tools.action("install", "aria2")["ok"])
        self.assertIsNone(tool_store.selected(self.root, "aria2"))
