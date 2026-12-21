"""Offline checks for the desktop queue, lists and optional transfer features."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from media_lists import MagnetPreview, SelectionStore, bili_list, magnet_metadata, torrent_files
from transfer_options import edit_options, output_dir
from engine.release_update import latest_release

VIDEO = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
SEED = (b"d4:infod5:filesld6:lengthi4e4:pathl3:dir5:a.txteed6:lengthi6e"
        b"4:pathl3:dir5:b.txteee4:name4:Demoee")


def setUpModule():
    global core
    profile = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(profile.cleanup)
    with patch.dict(os.environ, APPDATA=profile.name):
        import core_daemon as core


class Features(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ("TASKS_FILE", "HISTORY_FILE", "SETTINGS_FILE"):
            self.enterContext(patch.object(core, key, str(self.root / key)))
        self.enterContext(patch.object(core.Manager, "_clipboard_loop", lambda _: None))
        self.mgr = core.Manager()
        self.mgr.settings.update(save_dir=tmp.name, proxy_mode="none")
        self.mgr.schedule = Mock()
        self.mgr.selections = SelectionStore(self.mgr, self.root)

    def test_disabled_by_default_and_category_paths(self):
        s = self.mgr.settings
        self.assertIs(s["capture_enabled"], False)
        self.assertEqual(s["limit_kib"], 0)
        self.assertEqual(output_dir(s, filename="movie.mp4"), str(self.root))
        s["auto_classify"] = True
        for ext, group in [("MP4", "视频"), ("aac", "音频"), ("jpg", "图片"),
                           ("zip", "压缩包"), ("msi", "安装包"), ("glb", "3D 模型")]:
            self.assertEqual(output_dir(s, filename="file." + ext), str(self.root / group))
        self.assertEqual(output_dir(s, kind="a"), str(self.root / "音频"))
        self.assertEqual(output_dir(s, filename="other.xyz"), str(self.root))

    def test_bili_clipboard_candidates(self):
        canonical = "https://www.bilibili.com/video/BV1fFp36HExr/"
        for text, expected in (
            (canonical + "?", canonical),
            (canonical + "?p=2&spm_id_from=333.999", canonical + "?p=2&spm_id_from=333.999"),
            (canonical.removeprefix("https://"), canonical),
            ("【全网好评的华为 Pura X View】 https://b23.tv/AbC123。", "https://b23.tv/AbC123"),
            ("https://bili2233.cn/AbC123", "https://bili2233.cn/AbC123"),
        ):
            with self.subTest(text=text):
                self.assertEqual(core._extract_clip_candidate(text), {"url": expected, "direct": False})
        self.assertIsNone(core._extract_clip_candidate("https://[bad"))
        self.assertIsNone(core._extract_clip_candidate("https://www.bilibili.com.example.org/video/123"))

    def test_first_copy_repeat_copy_and_stale_dismissal(self):
        link = "https://www.bilibili.com/video/BV1fFp36HExr/"
        with patch.object(core, "_clipboard_sequence", return_value=15) as seq, \
                patch.object(core, "get_clipboard_text", return_value=link + "?") as read:
            self.mgr._poll_clipboard()
            seq.assert_not_called()
            read.assert_not_called()
            self.mgr.set_clipboard_monitor(True)
            self.mgr._poll_clipboard()
            first = self.mgr.state()["pending_clip"]
            self.assertEqual(first["url"], link)
            self.mgr.dismiss_clip(first["ts"])
            self.mgr._poll_clipboard()
            self.assertIsNone(self.mgr.pending_clip)
            read.assert_called_once()
            seq.return_value += 1
            with patch.object(core.time, "time", return_value=first["ts"] + 1):
                self.mgr._poll_clipboard()
            self.mgr.dismiss_clip(first["ts"])
            self.assertEqual(self.mgr.pending_clip["url"], link)
            self.assertFalse(self.mgr.tasks)
            self.mgr.set_clipboard_monitor(False)
            self.assertIsNone(self.mgr.state()["pending_clip"])
            self.mgr._poll_clipboard()
            self.assertEqual(read.call_count, 2)

    def test_busy_clipboard_and_invalid_text_recover(self):
        link = "https://b23.tv/Test123"
        with patch.object(core, "_clipboard_sequence", return_value=1) as seq, \
                patch.object(core, "get_clipboard_text", side_effect=[None, "https://[bad", link, "ordinary text"]):
            self.mgr.set_clipboard_monitor(True)
            self.mgr._poll_clipboard()
            self.mgr._poll_clipboard()
            self.assertIsNone(self.mgr.pending_clip)
            seq.return_value = 2
            self.mgr._poll_clipboard()
            self.assertEqual(self.mgr.pending_clip["url"], link)
            seq.return_value = 3
            self.mgr._poll_clipboard()
            self.assertIsNone(self.mgr.pending_clip)

    def test_monitor_disabled_while_reading(self):
        def stop():
            self.mgr.set_clipboard_monitor(False)
            return "https://b23.tv/Test123"

        self.mgr.set_clipboard_monitor(True)
        with patch.object(core, "_clipboard_sequence", return_value=8), \
                patch.object(core, "get_clipboard_text", side_effect=stop):
            self.mgr._poll_clipboard()
        self.assertIsNone(self.mgr.pending_clip)

    def test_clip_options(self):
        edits = {"filename": "50% Demo.mp4", "clip_start": "1:01", "clip_end": "00:01:08", "transcode": True}
        self.assertEqual(edit_options(edits, "v:720", 70),
                         {"filename": "50% Demo", "clip": [61, 68], "transcode": True})
        self.mgr.add_task(VIDEO, "v:720", "720P", edits=edits)
        task = self.mgr.tasks[0]
        opts = self.mgr._build_opts(task)
        self.assertIn("50%% Demo [61-68s]", opts["outtmpl"])
        self.assertTrue(opts["force_keyframes_at_cuts"])
        from yt_dlp.postprocessor.ffmpeg import FFmpegPostProcessor
        location = FFmpegPostProcessor._ffmpeg_location
        previous = location.get()
        with patch.object(self.mgr, "_extract_download", side_effect=lambda _: location.get()):
            self.assertEqual(self.mgr._run_ydl_download(task), core.FFMPEG)
        self.assertEqual(location.get(), previous)

    def test_saved_location_survives_restart_without_overwriting_default(self):
        chosen = self.root / "上次 下载"
        chosen.mkdir()
        settings = self.mgr.settings
        settings.update(auto_classify=True, use_last_dir=True, last_download_dir=str(chosen))
        core.save_json(core.SETTINGS_FILE, settings)
        self.mgr.add_task(VIDEO, "v:720", "720P", destination=str(chosen))
        self.mgr.add_task(VIDEO, "v:720", "720P")
        restored = core.Manager()
        self.assertEqual([t["out_dir"] for t in restored.tasks], [str(chosen), str(self.root / "视频")])
        self.assertTrue(restored.settings["use_last_dir"])
        self.assertEqual(restored.settings["save_dir"], str(self.root))
        settings["use_last_dir"] = False
        core.save_json(core.SETTINGS_FILE, settings)
        restored = core.Manager()
        self.assertFalse(restored.settings["use_last_dir"])
        self.assertEqual(restored.settings["last_download_dir"], str(chosen))

    def test_legacy_location_and_missing_folder(self):
        core.save_json(core.HISTORY_FILE, [{"id": "1", "path": str(self.root / "old.mp4")}])
        restored = core.Manager()
        self.assertEqual(restored.settings["last_download_dir"], str(self.root))
        self.assertFalse(restored.settings["use_last_dir"])
        for value in ("../folder", str(self.root / "missing"), core.HISTORY_FILE):
            with self.assertRaises(ValueError):
                self.mgr.add_task(VIDEO, "a:mp3", "MP3", destination=value)
        self.assertFalse(self.mgr.tasks)

    def test_picked_folder_used_for_whole_gallery(self):
        folder = self.root / "gallery"
        folder.mkdir()
        url = "https://example.invalid/gallery"
        self.mgr.parsed[url] = {"title": "Trip", "options": [
            {"value": f"img:{i}", "direct_url": f"https://example.invalid/{i}.jpg"} for i in [1, 2]
        ]}
        self.mgr.add_task(url, "img:all", "All", destination=str(folder))
        self.assertEqual([t["out_dir"] for t in self.mgr.tasks], [str(folder / "Trip")] * 2)

    def test_reject_invalid_edits(self):
        for params in [{"filename": "../unsafe"}, {"filename": "NUL.mp4"}, {"clip_end": "00:65"},
                       {"clip_start": "02:00"}, {"clip_start": "50", "clip_end": "49"}, {"clip_end": "125"}]:
            with self.assertRaises(ValueError):
                edit_options(params, "v:360", 120)
        with self.assertRaises(ValueError):
            edit_options({"transcode": True}, "a:mp3")

    def test_display_order_does_not_change_scheduling_or_restoration(self):
        self.mgr.settings["max_concurrent"] = 1
        ids = [self.mgr.add_task(VIDEO, f"v:{q}", str(q)) for q in (360, 720, 1080, 1440, 2160)]
        with patch.object(core.threading, "Thread") as start:
            core.Manager.schedule(self.mgr)
            self.assertEqual(start.call_args.kwargs["args"][0]["id"], ids[0])
            start.return_value.start.assert_called_once()
        self.mgr._save_tasks()
        restored = core.Manager()
        self.assertEqual([t["id"] for t in restored.tasks], ids)

    def test_restore_partial_and_skip_already_finished(self):
        edits = dict(filename="clip", clip_start="10", clip_end="20", transcode=True)
        tid = self.mgr.add_task(VIDEO, "v:360", "360P", edits=edits)
        self.assertEqual(self.mgr.add_task(VIDEO, "v:360", "360P", edits=edits), tid)
        self.mgr.tasks[0].update(status="downloading", progress=43.5, downloaded=87, total=200)
        self.mgr._save_tasks()
        restored = core.Manager().tasks[0]
        self.assertEqual((restored["status"], restored["downloaded"], restored["progress"]), ("paused", 87, 43.5))
        self.assertEqual((restored["filename"], restored["clip"], restored["transcode"]), ("clip", [10, 20], True))
        core.save_json(core.HISTORY_FILE, [{"id": tid}])
        self.assertFalse(core.Manager().tasks)

    def test_quit_pauses_workers_and_persists_progress(self):
        self.mgr.add_task(VIDEO, "v:360", "360P")
        self.mgr.tasks[0].update(status="downloading", downloaded=8192, total=16384, progress=50)
        self.mgr.prepare_shutdown()
        self.assertEqual(self.mgr.tasks[0]["flag"], "pause")
        self.assertEqual(core.Manager().tasks[0]["downloaded"], 8192)
        engine = self.mgr.aria2
        engine._proc = Mock()
        engine._proc.poll.return_value = None
        engine._rpc_unlocked = Mock(side_effect=["OK", [], "OK"])
        engine.shutdown()
        self.assertEqual([c.args[0] for c in engine._rpc_unlocked.call_args_list],
                         ["aria2.forcePauseAll", "aria2.tellActive", "aria2.forceShutdown"])
        with self.assertRaises(core.TaskAborted):
            engine.ensure_started()

    def test_aria2_and_native_share_limit(self):
        self.mgr.settings["limit_kib"] = 300
        self.mgr.tasks = [dict(status="downloading", choice=c) for c in ("aria2:direct", "v:360", "v:720")]
        bw = self.mgr.bandwidth
        self.assertEqual(bw.rates(), (102400, 204800))
        self.mgr.aria2._proc = Mock()
        self.mgr.aria2._proc.poll.return_value = None
        self.mgr.aria2._rpc_unlocked = Mock()
        bw.sync()
        bw.sync()
        self.mgr.aria2._rpc_unlocked.assert_called_once_with(
            "aria2.changeGlobalOption", [{"max-overall-download-limit": "102400"}])
        self.mgr.settings["limit_kib"] = 0
        bw.sync()
        self.assertEqual(bw.rates(), (0, 0))
        self.assertEqual(bw.last_aria, 0)

    def test_simultaneous_events_reserve_distinct_outputs(self):
        target = {"mode": "direct_file", "url": "https://example.com/a.zip", "filename": "a.zip"}
        self.mgr.add_aria2_task(target)
        self.mgr.add_aria2_task(target)
        self.assertEqual([t["aria2_out"] for t in self.mgr.tasks], ["a.zip", "a (1).zip"])

    def test_yt_video_before_playlist_and_only_checked_entries_added(self):
        raw = {"title": "Series", "entries": [{"id": "12345678901"}, None, {"id": "aqz-KE-bpKQ"}]}
        self.mgr.run_ydl = Mock(return_value=raw)
        self.mgr.parse = Mock(return_value={"url": VIDEO, "title": "Current video"})
        self.mgr.batch_add_tasks = Mock(return_value={"ok": True, "count": 1})
        for url in (VIDEO + "&list=PL123&index=2", "https://youtu.be/aqz-KE-bpKQ?list=PL123",
                    "https://www.youtube.com/shorts/aqz-KE-bpKQ?list=PL123"):
            res = self.mgr.smart_submit(url)
            self.assertEqual(res["mode"], "parsed")
            self.assertEqual(res["data"]["playlist_url"], url)
            self.assertTrue(res["data"]["playlist_known"])
            self.mgr.parse.assert_called_with(VIDEO)
            self.mgr.run_ydl.assert_not_called()
        result = self.mgr.selections.preview({"mode": "media_page", "url": VIDEO + "&list=PL123"})
        self.assertEqual((len(result["items"]), result["current_index"]), (2, 2))
        self.mgr.batch_add_tasks.assert_not_called()
        self.mgr.selections.confirm(result["token"], [1, 1], "audio")
        self.mgr.batch_add_tasks.assert_called_once_with("https://www.youtube.com/watch?v=12345678901", "audio")

    def test_youtube_playlist_without_a_video_still_opens_selection(self):
        self.mgr.run_ydl = Mock(return_value={"title": "Series", "entries": [{"id": "12345678901"}]})
        self.mgr.parse = Mock()
        for url in ("https://www.youtube.com/playlist?list=PL123", "https://www.youtube.com/watch?list=PL123"):
            result = self.mgr.smart_submit(url)
            self.assertEqual((result["mode"], result["current_index"]), ("selection", 0))
        self.mgr.parse.assert_not_called()
        self.assertEqual(self.mgr.tasks, [])

    @patch("media_lists.urllib.request.build_opener")
    def test_bili_single_video_precedes_season_and_preserves_part(self, op):
        url = "https://www.bilibili.com/video/BV1sfULzZEsq"
        self.mgr.run_ydl = Mock(return_value={"title": "Linked", "webpage_url": url,
            "formats": [{"height": 1080, "vcodec": "avc1"}]})
        for target in (url, url + "?p=2", "https://b23.tv/Test"):
            result = self.mgr.smart_submit(target)
            self.assertEqual(result["mode"], "parsed")
            data = result["data"]
            self.assertTrue(self.mgr.run_ydl.call_args.args[1]["noplaylist"])
            self.assertEqual(data["url"], url if "b23.tv" in target else target)
            self.assertEqual(data["playlist_url"], data["url"])
            self.assertEqual(data["options"][0]["value"], "v:1080")
            op.assert_not_called()
            self.assertFalse(self.mgr.selections.previews)
        self.assertFalse(self.mgr.tasks)

    @patch("media_lists.urllib.request.build_opener")
    def test_bili_pages_and_season(self, op):
        url = "https://www.bilibili.com/video/BV123"
        def response(data, link=url):
            op.return_value.open.return_value = io.BytesIO(json.dumps({"data": data}).encode())
            return bili_list(self.mgr, link)
        pages = {"pages": [{"part": "A"}, {"part": "B"}]}
        self.assertEqual(response(pages)[2], 1)
        _, items, current = response(pages, url + "?p=2")
        self.assertEqual(items[1], ("B", url + "?p=2"))
        self.assertEqual(current, 2)
        eps = [{"bvid": "BV456", "title": "A"}, {"bvid": "BV123", "title": "B"}]
        title, items, current = response({"ugc_season": {"sections": [{"episodes": eps}]}})
        self.assertEqual((items[1][1], current), (url, 2))
        self.assertIsNone(response({"pages": [{"part": "Single"}]}))

    def test_bt_preview_validate_persist_and_select(self):
        path = self.root / "demo.torrent"
        path.write_bytes(SEED)
        preview = self.mgr.smart_submit(str(path))
        self.assertFalse(self.mgr.tasks)
        self.assertEqual(preview["items"][1], dict(index=2, title="dir/b.txt", size=6))
        for indices in ([], [0], [3]):
            with self.assertRaises(ValueError):
                self.mgr.selections.confirm(preview["token"], indices, "")
        self.mgr.selections.confirm(preview["token"], [2], "")
        with self.assertRaises(ValueError):
            self.mgr.selections.confirm(preview["token"], [1], "")
        task = core.Manager().tasks[0]
        self.assertEqual(task["select_files"], [2])
        self.assertEqual(Path(task["url"]).read_bytes(), SEED)
        self.assertEqual(task["total"], 6)
        a, b = (str(self.root / "dir" / f) for f in ["a.txt", "b.txt"])
        status = dict(status="complete", files=[dict(path=a, selected="false"), dict(path=b, selected="true")])
        self.mgr.aria2.rpc = Mock(side_effect=["1", status, None])
        self.assertEqual(self.mgr._download_aria2_task(task), b)
        self.assertEqual(task["files"], [b])
        self.assertEqual(self.mgr.aria2.rpc.call_args_list[0].args[1][-1]["select-file"], "2")

    def test_invalid_seed_and_traversal(self):
        for blob in (b"", b"de", SEED[:-3], SEED.replace(b"3:dir", b"2:..")):
            with self.assertRaises(ValueError):
                torrent_files(blob)

    def test_magnet_fetch_only_metadata(self):
        aria = Mock()
        def rpc(method, params):
            if method == "aria2.addUri":
                self.assertEqual(params[1]["bt-metadata-only"], "true")
                (Path(params[1]["dir"]) / "file.torrent").write_bytes(SEED)
                return "1"
            return {"status": "complete"}
        aria.rpc.side_effect = rpc
        self.assertEqual(magnet_metadata(aria, "magnet:?xt=test", self.root), SEED)
        self.assertFalse(list(self.root.iterdir()))

    def test_invalid_magnet_fails_before_starting_aria(self):
        self.mgr.aria2.rpc = Mock()
        for code in ("a" * 39, "0" * 32, "g" * 40):
            with self.assertRaisesRegex(ValueError, "BTIH"):
                self.mgr.smart_submit("magnet:?xt=urn:btih:" + code)
        self.mgr.aria2.rpc.assert_not_called()

    def test_magnet_progress_and_cancel_only_current_preview(self):
        mgr = self.mgr
        link = "magnet:?xt=urn:btih:" + "a" * 40
        def rpc(method, params):
            if method == "aria2.addUri":
                opts = params[1]
                self.assertEqual(opts["bt-tracker-connect-timeout"], "6")
                self.assertEqual(opts["bt-tracker-timeout"], "10")
                self.assertEqual(opts["bt-metadata-only"], "true")
                return "test-gid"
            if method == "aria2.tellStatus":
                return {"status": "active", "connections": "2"}
        mgr.aria2.rpc = Mock(side_effect=rpc)

        def cancel(seconds):
            state = mgr.state()["magnet_preview"]
            self.assertEqual(state["id"], "current")
            self.assertEqual(state["connections"], 2)
            self.assertEqual(state["limit"], 60)
            self.assertFalse(mgr.selections.cancel_magnet("stale"))
            self.assertTrue(mgr.selections.cancel_magnet("current"))

        with patch("media_lists.threading.Event.wait", side_effect=cancel):
            result = mgr.smart_submit(link, "current")
        self.assertEqual(result["mode"], "cancelled")
        self.assertIsNone(mgr.state()["magnet_preview"])
        self.assertFalse(mgr.selections.cancel_magnet("current"))
        self.assertFalse(mgr.selections.previews)
        self.assertFalse(mgr.tasks)
        mgr.aria2.rpc.assert_any_call("aria2.forceRemove", ["test-gid"])
        mgr.aria2.rpc.assert_any_call("aria2.removeDownloadResult", ["test-gid"])
        self.assertFalse(list(mgr.selections.directory.iterdir()))

    def test_magnet_timeout_distinguishes_missing_peers_from_incomplete_metadata(self):
        link = "magnet:?xt=urn:btih:" + "B" * 32
        mgr = self.mgr
        for peers, reason in (("0", "未连上"), ("1", "曾连上")):
            mgr.aria2.rpc = Mock(side_effect=["gid", {"status": "active", "connections": peers}, None, None])
            with patch.object(MagnetPreview, "timeout", 0), self.assertRaisesRegex(RuntimeError, reason):
                mgr.smart_submit(link)
            self.assertIsNone(mgr.state()["magnet_preview"])
            self.assertFalse(mgr.tasks)
            mgr.aria2.rpc.assert_any_call("aria2.forceRemove", ["gid"])
            mgr.aria2.rpc.assert_any_call("aria2.removeDownloadResult", ["gid"])
        # A retry with the same link should open the file picker, without enqueuing anything.
        def success(method, params):
            if method == "aria2.addUri":
                (Path(params[1]["dir"]) / "preview.torrent").write_bytes(SEED)
                return "success"
            return {"status": "complete"}
        mgr.aria2.rpc = Mock(side_effect=success)
        result = mgr.smart_submit(link)
        self.assertEqual((result["mode"], len(result["items"])), ("selection", 2))
        self.assertIsNone(mgr.state()["magnet_preview"])
        self.assertFalse(mgr.tasks)

    def test_partial_torrent_history_keeps_other_files(self):
        folder = self.root / "folder"
        folder.mkdir()
        a, b, c = folder / "a", folder / "b", self.root / "c"
        for f in (a, b, c):
            f.write_text("test")
        self.mgr.history = [dict(id="1", path=str(folder), download_files=[str(a), str(c)])]
        core.do_delete_history(self.mgr, "1", True)
        self.assertFalse(a.exists())
        self.assertTrue(b.exists() and c.exists())

    def test_release_zip_is_enqueued_as_one_direct_download(self):
        link = "https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_v3.0.1_Windows_x64.zip"
        with patch.object(self.mgr, "add_aria2_task", return_value=("1", "desktop", "ZIP")) as submit:
            result = self.mgr.smart_submit(link)
        self.assertEqual(result["mode"], "direct_started")
        submit.assert_called_once()
        self.assertEqual(submit.call_args.args[0]["url"], link)

    @patch("engine.release_update.urllib.request.build_opener")
    def test_version_and_download_origin(self, op):
        link = "https://github.com/W1zard-7/WZDownloader/releases/download/v2.10.0/WZDownloader_x64.zip"
        data = dict(tag_name="v2.10.0", body="Notes", assets=[
            dict(browser_download_url="https://other.example/win64.zip"), dict(browser_download_url=link)])
        op.return_value.open.return_value = io.BytesIO(json.dumps(data).encode())
        result = latest_release("2.9.0", "")
        self.assertTrue(result["updated"])
        self.assertEqual(result["path"], link)
        self.assertEqual(result["text"], "Notes")
