"""Regressions for local file ownership, media integrity, task state and event delivery."""
import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch

from transfer_files import (InvalidRange, discard_stage, owned_stage, prepare_stage,
                            publish, receive_media, workdir)

URL = "https://x.com/demo/status/12345678900"


def setUpModule():
    global core
    profile = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(profile.cleanup)
    with patch.dict(os.environ, APPDATA=profile.name, LOCALAPPDATA=profile.name):
        import core_daemon as core


class Sandbox(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for key in ("TASKS_FILE", "HISTORY_FILE", "SETTINGS_FILE"):
            self.enterContext(patch.object(core, key, str(self.root / key)))
        self.enterContext(patch.object(core, "DATA_DIR", self.root))
        self.enterContext(patch.object(core.Manager, "_clipboard_loop", lambda _: None))
        self.m = core.Manager()
        self.m.settings.update(save_dir=tmp.name, proxy_mode="none", cookie_source="none")
        self.m.schedule = Mock()

    def task(self, **kw):
        return self.m._find(self.m.add_task(URL, "v:1080", "1080P", **kw))


class Stability(Sandbox):
    def test_owned_stage_survives_restart_but_cannot_be_reused_by_another_job(self):
        t = self.task()
        stage = Path(prepare_stage(t))
        (stage / "before.part").write_bytes(b"abc")
        self.m._save_tasks()
        pending = core.Manager().tasks[0]
        self.assertEqual(Path(prepare_stage(pending)), stage)
        wrong = dict(t, id="other")
        self.assertIsNone(owned_stage(wrong))
        with self.assertRaises(RuntimeError):
            prepare_stage(wrong)
        discard_stage(wrong)
        self.assertTrue((stage / "before.part").exists())
        with self.assertRaises(RuntimeError):
            publish(t, stage / ".owner")
        discard_stage(pending)
        self.assertFalse(stage.exists())

    def test_audio_extraction_preserves_same_name_mp4_and_mp3_on_success_failure_and_cancel(self):
        import subprocess
        fixture = self.root / "input.mp4"
        subprocess.run([core.FFMPEG, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "sine=frequency=440:duration=0.3", "-c:a", "aac", str(fixture)],
                       check=True, creationflags=0x08000000 if os.name == "nt" else 0)
        video, audio = self.root / "素材.mp4", self.root / "素材.mp3"
        video.write_bytes(b"previous-video")
        audio.write_bytes(b"previous-audio")
        for outcome in ("failure", "cancel", "success"):
            with self.subTest(outcome=outcome):
                job = self.m._find(self.m.add_task("https://www.douyin.com/video/1234567890123456789",
                                                   "a:mp3", "MP3", custom_title="素材",
                                                   direct_url="https://example.invalid/test.mp4"))
                job["status"] = "downloading"

                def supply(t, urls, partial, finished, *args, outcome=outcome):
                    self.assertEqual(Path(finished).parent, owned_stage(t))
                    Path(finished).write_bytes(fixture.read_bytes())
                    if outcome == "cancel":
                        self.m.cancel(t["id"])
                        raise core.TaskAborted("cancel")

                self.m._http_media = supply
                if outcome == "failure":
                    with patch("subprocess.run", side_effect=subprocess.CalledProcessError(1, "ffmpeg")):
                        self.m._worker(job)
                    self.assertEqual(job["status"], "error")
                    self.m.cancel(job["id"])
                else:
                    self.m._worker(job)
                self.assertEqual(video.read_bytes(), b"previous-video")
                self.assertEqual(audio.read_bytes(), b"previous-audio")
                self.assertFalse(self.m.tasks)
                self.assertFalse(list(self.root.glob(".wz-*")))
                self.assertEqual(len(self.m.history), int(outcome == "success"))
        exported = Path(self.m.history[0]["path"])
        self.assertEqual(exported.name, "素材 (1).mp3")
        self.assertGreater(exported.stat().st_size, 100)

    def test_parallel_publish_never_overwrites_or_splits_a_video_and_subtitles(self):
        def transfer(task):
            p = Path(workdir(task)) / "same.mp4"
            p.write_text(task["id"])
            p.with_suffix(".zh.srt").write_text(task["id"])
            return str(p)
        self.m._run_transfer = transfer
        (self.root / "same.mp4").write_text("existing")
        (self.root / "same (1).zh.srt").write_text("keep")
        jobs = [self.task() for _ in range(5)]
        with ThreadPoolExecutor(5) as pool:
            list(pool.map(self.m._worker, jobs))
        self.assertEqual(len(self.m.history), 5)
        self.assertEqual((self.root / "same.mp4").read_text(), "existing")
        self.assertEqual((self.root / "same (1).zh.srt").read_text(), "keep")
        for row in self.m.history:
            self.assertEqual(Path(row["path"]).read_text(), row["id"])
            self.assertEqual(Path(row["path"]).with_suffix(".zh.srt").read_text(), row["id"])

    def test_unknown_breakpoint_not_reused_or_cleaned(self):
        old = self.root / "pack.zip"
        side = self.root / "pack.zip.aria2"
        old.write_bytes(b"partial")
        side.write_bytes(b"old")
        self.assertEqual(self.m._pick_unique_out_name(str(self.root), old.name), "pack (1).zip")
        self.m._cleanup(dict(choice="aria2:direct", files=[str(old)], out_dir=str(self.root)))
        self.assertEqual(old.read_bytes(), b"partial")
        self.assertEqual(side.read_bytes(), b"old")

    def test_receive_media_checks_body_and_declared_length(self):
        dest = self.root / "seg.part"

        def read(data, headers, status=200, offset=0):
            r = io.BytesIO(data)
            r.headers, r.status = headers, status
            receive_media(r, dest, offset, Mock(), Mock(), Mock())

        for data, headers in [(b"", {}), (b"abc", {"Content-Length": "4"}),
                              (b" <HTML>login", {}), (b"{}", {"Content-Type": "application/json"})]:
            with self.assertRaises(ValueError):
                read(data, headers)
        dest.write_bytes(b"abc")
        for header in ("bytes 1-2/5", "bytes 3-5/5", "bad"):
            with self.assertRaises(InvalidRange):
                read(b"de", {"Content-Range": header}, 206, 3)
        self.assertEqual(dest.read_bytes(), b"abc")
        read(b"de", {"Content-Range": "bytes 3-4/5"}, 206, 3)
        self.assertEqual(dest.read_bytes(), b"abcde")
        read(b"restart", {}, 200, 5)
        self.assertEqual(dest.read_bytes(), b"restart")

    def test_pending_history_recovered_after_write_failure(self):
        t = self.task()

        def transfer(task):
            path = Path(workdir(task)) / "video.mp4"
            path.write_bytes(b"complete")
            return str(path)

        self.m._run_transfer = transfer
        self.m._save_history = Mock(side_effect=OSError("read-only"))
        self.m._worker(t)
        self.assertEqual(t["status"], "error")
        self.assertEqual(self.m.completed_seq, 0)
        self.assertFalse(self.m.history)
        self.assertTrue(t["pending_history"])
        for _ in range(2):
            recovered = core.Manager()
            self.assertFalse(recovered.tasks)
            self.assertEqual(len(recovered.history), 1)
            self.assertEqual(Path(recovered.history[0]["path"]).read_bytes(), b"complete")
            self.assertEqual(recovered.completed_seq, 0)

    def test_delete_locked_file_preserves_row(self):
        path = self.root / "busy.mp4"
        path.write_bytes(b"open")
        row = dict(id="busy", path=str(path))
        self.m.history.append(row)
        with patch("os.remove", side_effect=PermissionError("in use")), self.assertRaises(RuntimeError):
            core.do_delete_history(self.m, "busy", True)
        self.assertEqual(self.m.history, [row])
        core.do_delete_history(self.m, "busy", False)
        self.assertTrue(path.exists())

    def test_manual_request_is_idempotent(self):
        with ThreadPoolExecutor(4) as pool:
            jobs = list(pool.map(lambda _: self.task(request_id="same-id"), range(4)))
        self.assertEqual(len(set(t["id"] for t in jobs)), 1)
        self.assertEqual(len(self.m.tasks), 1)

    def test_state_is_acknowledged_in_order(self):
        self.m.pending_parse_url = "a"
        self.m.pending_parse_url = "b"
        self.m.toast("message")
        self.m._push_notification("ready", "file")
        first = self.m.state()
        self.m.pending_parse_url = "c"
        self.assertEqual(self.m.state()["parse_urls"], ["a", "b"])
        self.assertEqual(len(self.m.state()["notifications"]), 1)
        self.assertEqual(len(self.m.state()["toasts"]), 1)
        second = self.m.state(first["event_id"])
        self.assertEqual(second["parse_urls"], ["c"])
        self.assertFalse(self.m.state(second["event_id"])["parse_urls"])

    def test_fixed_proxy_does_not_switch_on_forbidden(self):
        self.enterContext(patch.object(core, "system_proxy", return_value="http://system.invalid"))
        self.enterContext(patch.object(core, "proxy_alive", return_value=True))
        for mode, proxy in [("none", ""), ("system", "http://system.invalid"),
                            ("custom", "http://custom.invalid"), ("auto", "http://system.invalid")]:
            self.m.settings.update(proxy_mode=mode, proxy_custom="http://custom.invalid")
            used = []

            def rpc(method, args, used=used):
                if method == "aria2.addUri":
                    used.append(args[1].get("all-proxy", ""))
                    return "gid"
                return dict(status="error", errorMessage="HTTP 403")

            self.m.aria2.rpc = rpc
            t = dict(choice="aria2:direct", out_dir=str(self.root), url="https://example.invalid/x")
            with self.assertRaisesRegex(RuntimeError, "403"):
                self.m._download_aria2_task(t)
            self.assertEqual(used, [proxy, proxy] + ([""] if mode == "auto" else []))

    def test_empty_aria_result_not_treated_as_folder(self):
        self.m.aria2.rpc = Mock(return_value={"status": "complete", "files": []})
        t = dict(choice="aria2:direct", out_dir=str(self.root), url="https://example.invalid/x")
        with self.assertRaisesRegex(RuntimeError, "文件清单"):
            self.m._download_aria2_task(t)

    def test_ambiguous_media_and_chinese_link(self):
        def video(name):
            return {"video_info": {"variants": [dict(content_type="video/mp4", bitrate=10000,
                    url="https://example.invalid/1920x1080/" + name + ".mp4")]}}

        def parse(items):
            with patch("urllib.request.build_opener") as opener:
                opener.return_value.open.return_value.read.return_value = json.dumps(
                    dict(mediaDetails=items, text="合辑", user=dict(screen_name="demo"))).encode()
                return self.m._parse_x_tweet(URL)

        post = parse([video("one"), video("two")])
        selected = post["options"][0]
        t = self.m._find(self.m.add_task(URL, selected["value"], selected["label"]))
        self.assertTrue(t["direct_urls"][0].endswith("one.mp4"))
        self.m.tasks.clear()
        photos = [{"type": "photo", "media_url_https": f"https://example.invalid/{idx}.jpg"} for idx in (1, 2)]
        parse(photos + [video("three")])
        self.m.add_task(URL, "img:all", "全部图片")
        self.assertEqual([t["choice"] for t in self.m.tasks], ["img:1", "img:2"])
        self.assertEqual([t["thumbnail"] for t in self.m.tasks], [p["media_url_https"] for p in photos])
        target = self.m.classify_target("https://example.invalid/files/素材.glb", allow_probe=False)
        self.assertEqual(target["filename"], "素材.glb")

class Efficiency(Sandbox):
    def test_bulk_actions_persist_and_schedule_once(self):
        self.m.tasks = [dict(id=str(i), status="queued") for i in range(192)]
        self.m._save_tasks = Mock()
        self.m.pause_all()
        self.assertEqual(sum(x["status"] == "paused" for x in self.m.tasks), 192)
        self.m._save_tasks.assert_called_once()
        self.m._save_tasks.reset_mock()
        self.m.resume_all()
        self.m._save_tasks.assert_called_once()
        self.m.schedule.assert_called_once()
        self.assertTrue(all(x["status"] == "queued" for x in self.m.tasks))

    def test_automatic_limit_bounds_threads_and_preserves_fifo(self):
        self.m.tasks = [dict(id=str(i), url=URL, status="queued") for i in range(192)]
        self.m.settings["max_concurrent"] = 0
        with patch("threading.Thread") as launch, patch("os.cpu_count", return_value=64):
            core.Manager.schedule(self.m)
        self.assertEqual(launch.call_count, 5)
        self.assertEqual([x["id"] for x in self.m.tasks if x["status"] == "downloading"], list("01234"))

    def test_history_poll_no_per_path_io_or_repeat_payload(self):
        self.m.history = [dict(id=str(i), path="missing.mp4") for i in range(1000)]
        with patch("os.path.exists", side_effect=AssertionError("I/O in queue lock")):
            initial = self.m.state()
            following = self.m.state(history_revision=initial["history_revision"])
        self.assertEqual(len(initial["history"]), 1000)
        self.assertFalse(following["history_changed"])
        self.assertEqual(following["history"], [])
        core.do_delete_history(self.m, "10")
        updated = self.m.state(history_revision=initial["history_revision"])
        self.assertTrue(updated["history_changed"])
        self.assertEqual(len(updated["history"]), 999)

    def test_magnet_retains_selection_and_uses_cache_until_last_reference(self):
        seed = (b"d4:infod5:filesld6:lengthi4e4:pathl3:dir5:a.txteed6:lengthi6e"
                b"4:pathl3:dir5:b.txteee4:name4:Demoee")
        link = "magnet:?xt=urn:btih:" + "a" * 40
        dest = self.root / "project"
        dest.mkdir()
        with patch("media_lists.magnet_metadata", return_value=seed):
            preview = self.m.smart_submit(link)
        self.m.selections.confirm(preview["token"], [2], "best", str(dest))
        t = self.m.tasks[0]
        cache = Path(t["url"])
        self.assertEqual(t["out_dir"], str(dest))
        self.assertEqual(t["source_url"], link)
        self.assertEqual(cache.read_bytes(), seed)
        saved = dest / "b.txt"
        saved.write_bytes(b"sample")
        self.m._run_transfer = Mock(return_value=str(saved))
        self.m._worker(t)
        row = self.m.history[0]
        self.assertEqual(row["url"], link)
        self.assertNotIn("torrent_cache", self.m.state()["history"][0])
        with patch("media_lists.magnet_metadata", side_effect=AssertionError("should use cache")):
            follow = core.Manager().smart_submit(link, history_id=t["id"])
        self.assertEqual(follow["preselected"], [2])
        self.m.history.append(dict(row, id="another"))
        core.do_delete_history(self.m, t["id"])
        self.assertTrue(cache.exists())
        core.do_delete_history(self.m, "another")
        self.assertFalse(cache.exists())
        self.assertTrue(saved.exists())

    def test_tracker_reload_matches_restart_and_reports_rpc_failure(self):
        path = self.root / "trackers.txt"
        self.enterContext(patch("engine.aria_engine.TRACKERS_FILE", str(path)))
        entries = [f"https://test.invalid/{i}" for i in range(95)]
        self.enterContext(patch("engine.aria_engine.DEFAULT_BT_TRACKERS", ()))
        a = self.m.aria2
        a._direct_opener = Mock()
        a._direct_opener.open.return_value.read.return_value = "\n".join(entries).encode()
        a._proc = Mock()
        a._proc.poll.return_value = None
        a._port = 1
        a._rpc_unlocked = Mock(return_value="OK")
        result = a.update_trackers()
        self.assertTrue(result["ok"])
        self.assertEqual(result["tracker_configured"], 95)
        csv = a._rpc_unlocked.call_args.args[1][0]["bt-tracker"]
        self.assertEqual(csv.split(","), a.tracker_config(a.load_trackers()))
        a._rpc_unlocked.side_effect = RuntimeError("busy")
        self.assertFalse(a.update_trackers()["ok"])
        a._proc = None
        a._rpc_unlocked = Mock(return_value={"version": "1.37"})
        with patch("subprocess.Popen") as popen, patch.object(a, "_pick_free_port", return_value=1):
            popen.return_value.poll.return_value = None
            a.ensure_started()
        self.assertIn("--bt-tracker=" + csv, popen.call_args.args[0])

    def test_capture_queue_timeout_and_html_are_returned_to_browser(self):
        import transfer_handoff as handoff
        self.m.settings.update(capture_enabled=True, capture_min_mb=0)
        data = dict(url="https://example.invalid/x.zip", size=9, protocol=2)
        with patch.object(handoff, "WAIT", .01), self.assertRaises(RuntimeError):
            handoff.begin(self.m, data, "x.zip")
        self.assertFalse(self.m.tasks)
        t = self.task()
        p = Path(prepare_stage(t)) / "x.zip"
        t.update(files=[str(p)], downloaded=9, total=9, _capture_size=9)
        p.write_bytes(b"<html>bad")
        with self.assertRaises(ValueError):
            handoff.check_bytes(t)
        p.write_bytes(b"123456789")
        self.assertTrue(handoff.check_bytes(t))
        t.update(_capture="expected", _capture_size=13)
        with self.assertRaises(ValueError):
            handoff.check_bytes(t)
        self.assertFalse(handoff.decide(self.m, dict(task_id=t["id"], token="wrong", accept=True))["ok"])
        self.assertEqual(t["_capture"], "expected")


class DownloadTools(Sandbox):
    def test_failed_only_preserves_paused_and_reprocesses_failed_link(self):
        import time
        paused = self.task()
        paused["status"] = "paused"
        dest = self.root / "project"
        dest.mkdir()
        link = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
        self.m.parse = Mock(side_effect=RuntimeError("fixture unavailable"))
        self.assertTrue(self.m.batch_add_tasks(link, "720", str(dest))["ok"])
        end = time.monotonic()+2
        while self.m.importing and time.monotonic()<end:
            time.sleep(.01)
        self.assertFalse(self.m.importing)
        self.m = core.Manager()
        self.m.schedule = Mock()
        old, failure = self.m.tasks
        self.assertEqual((failure["status"], failure["url"], failure["error_stage"]), ("error", link, "解析"))
        self.assertIn("aqz-KE-bpKQ", failure["title"])
        self.m.resume_all(failed_only=True)
        self.assertEqual(old["status"], "paused")
        self.assertEqual(failure["status"], "queued")
        self.m.parse = Mock(return_value=dict(url=link, options=[dict(value=f"v:{p}", label=f"{p}P")
                                                               for p in (1080, 720, 360)]))
        self.m._worker(failure)
        self.assertEqual(len(self.m.tasks), 2)
        new = self.m.tasks[1]
        self.assertEqual((new["choice"], new["out_dir"], new["status"]), ("v:720", str(dest), "queued"))

    def test_failed_titles_preserve_video_and_part_without_private_query(self):
        import transfer_plan as plan
        for url, label in [
            ("https://www.youtube.com/watch?v=aqz-KE-bpKQ&sig=private", "aqz-KE-bpKQ"),
            ("https://www.bilibili.com/video/BV1sfULzZEsq?p=3&token=private", "P3"),
            ("https://private@example.invalid/素材.glb?sig=private", "素材.glb"),
            ("magnet:?xt=private", "磁力链接"),
        ]:
            shown = plan.failed_title(url)
            self.assertIn(label, shown)
            self.assertNotIn("private", shown)

    def test_duplicate_keys_exclude_title_and_include_part_quality_and_edits(self):
        import transfer_plan as plan
        base = dict(id="test", title="same", choice="v:720", url="https://www.bilibili.com/video/BV1sfULzZEsq?p=2",
                    status="paused", clip=[1, 6])
        self.m.tasks.append(base)
        self.assertEqual(plan.duplicate(self.m, dict(base, url=base["url"]+"&share=1"))["status"], "paused")
        for change in ({"clip": [1, 9]}, {"transcode": True}, {"choice": "v:480"},
                       {"url": base["url"][:-1]+"1"}, {"url": URL}):
            self.assertIsNone(plan.duplicate(self.m, {**base, **change}))
        yt = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
        self.m.tasks.clear()
        one = self.m.add_task(yt, "v:720", "720P")
        same = plan.duplicate(self.m, dict(url="https://youtu.be/aqz-KE-bpKQ?si=mock", choice="v:720"))
        self.assertEqual(same["id"], one)
        self.assertNotEqual(self.m.add_task(yt, "v:720", "720P", force_copy=True), one)

    def test_batch_skips_same_magnet_or_torrent_but_not_a_different_selection(self):
        for mode, url in [("magnet", "magnet:?xt=urn:btih:"+"2"*40), ("torrent", str(self.root/"fixture.torrent"))]:
            self.m.classify_target = Mock(return_value=dict(mode=mode, url=url))
            with self.subTest(mode=mode):
                self.assertTrue(self.m._add_batch_url(url, "best", ""))
                self.assertFalse(self.m._add_batch_url(url, "best", ""))
                self.m.tasks[-1]["select_files"] = [2]
                self.assertTrue(self.m._add_batch_url(url, "best", ""))
                self.assertEqual(self.m.tasks[-1]["choice"], "aria2:"+mode)

    def test_space_reserves_queued_and_distinguishes_unknown_and_offline(self):
        import transfer_plan as plan
        directory = str(self.root)
        self.assertEqual(plan.estimate(1024, "v:2160", True), 3072)
        self.assertEqual(plan.estimate(1024, "aria2:torrent"), 1024)
        with patch.object(plan.shutil, "disk_usage", return_value=Mock(free=2500)):
            self.assertTrue(plan.storage(self.m, directory, 0, "batch")["unknown"])
            with self.assertRaisesRegex(ValueError, "磁盘空间不足"):
                plan.require_storage(self.m, directory, 1024, "v:2160", True)
            with self.assertRaisesRegex(ValueError, "不可用"):
                plan.storage(self.m, str(self.root/"offline"), 6, "bt", explicit=True)
            self.m.add_aria2_task(dict(url="https://example.invalid/a", mode="direct_file", size=1500))
            self.assertEqual(plan.storage(self.m, directory, 500, "v:720")["reserved"], 1500)
            self.assertTrue(plan.storage(self.m, directory, 501, "v:720")["insufficient"])
        self.assertEqual(plan.clean_favorites([directory, directory, "relative", 123]), [directory])

    def test_selected_bt_space_failure_keeps_preview_and_original_seed(self):
        import transfer_plan as plan
        seed = (b"d4:infod5:filesld6:lengthi4e4:pathl3:dir5:a.txteed6:lengthi6e"
                b"4:pathl3:dir5:b.txteee4:name4:Demoee")
        path = self.root / "source.torrent"
        path.write_bytes(seed)
        token = self.m.smart_submit(str(path))["token"]
        with patch.object(plan.shutil, "disk_usage", return_value=Mock(free=7)):
            with self.assertRaisesRegex(ValueError, "磁盘空间不足"):
                self.m.selections.confirm(token, [1, 2], "")
            self.assertIn(token, self.m.selections.previews)
            self.m.selections.confirm(token, [2], "")
        self.assertEqual(self.m.tasks[0]["total"], 6)
        self.m.cancel(self.m.tasks[0]["id"])
        self.assertTrue(path.is_file())

    def history_row(self):
        path = self.root / "电影.mp4"
        path.write_bytes(b"never touch video")
        row = dict(id="sample", choice="v:2160", url="https://youtu.be/aqz-KE-bpKQ",
                   title="sample", path=str(path), subtitle_warning="429", finished_at=1)
        self.m.history.append(row)
        return row

    def test_real_ytdlp_fetches_sidecars_without_media_or_overwriting(self):
        import history_extras
        from yt_dlp.networking import Response
        row = self.history_row()
        old = self.root / "电影.en.srt"
        old.write_bytes(b"prior")
        calls = []
        caption = b"1\n00:00:00,000 --> 00:00:01,000\nSample\n"
        cover = b"\xff\xd8\xffsample-cover\xff\xd9"

        def extract(ydl, url, download):
            self.assertTrue(ydl.params.get("skip_download"))
            return ydl.process_ie_result({
                "id": "sample", "title": "Sample", "ext": "mp4", "height": 360,
                "url": "https://example.invalid/media", "vcodec": "h264", "acodec": "aac",
                "extractor": "youtube", "webpage_url": url,
                "thumbnail": "https://example.invalid/cover.jpg",
                "subtitles": {"en": [{"url": "https://example.invalid/sub", "ext": "srt"}]},
            }, download=download)

        def request(ydl, req):
            calls.append(req.url.rsplit("/", 1)[-1])
            data = {"cover.jpg": cover, "sub": caption}[calls[-1]]
            return Response(io.BytesIO(data), req.url, {"Content-Length": str(len(data))}, status=200)

        with patch.object(core.yt_dlp.YoutubeDL, "extract_info", extract), \
                patch.object(core.yt_dlp.YoutubeDL, "urlopen", request):
            for kind in ("subtitle", "cover"):
                history_extras.supplement(self.m, row["id"], kind, core.FFMPEG, core._QuietLogger())
        self.assertEqual(calls, ["sub", "cover.jpg"])
        self.assertNotIn("subtitle_warning", row)
        self.assertEqual((self.root/"电影 (1).en.srt").read_bytes(), caption)
        self.assertEqual(old.read_bytes(), b"prior")
        self.assertEqual((self.root/"电影.jpg").read_bytes(), cover)
        self.assertEqual(Path(row["path"]).read_bytes(), b"never touch video")
        self.assertFalse(list(self.root.glob(".wz-*")))

    def test_429_cooldown_survives_restart(self):
        import history_extras
        row = self.history_row()
        self.m.run_ydl = Mock(side_effect=RuntimeError("HTTP Error 429"))
        with self.assertRaisesRegex(RuntimeError, "限流"):
            history_extras.supplement(self.m, row["id"], "subtitle", core.FFMPEG, core._QuietLogger())
        restored = core.Manager()
        restored.run_ydl = Mock()
        with self.assertRaisesRegex(ValueError, "冷却"):
            history_extras.supplement(restored, row["id"], "subtitle", core.FFMPEG, core._QuietLogger())
        restored.run_ydl.assert_not_called()
        self.assertFalse(self.m.extra_jobs)

    def test_diagnostics_has_only_safe_versions_and_distinguishes_missing_extension(self):
        import component_check
        report = component_check.report(core.APP_VERSION, "https://signed.invalid/?user=secret",
                                        Path(core.BASE_DIR)/"extension"/"manifest.json",
                                        core.yt_dlp.version.__version__, core.yt_dlp_ejs.version,
                                        core.FFMPEG, core.ARIA2C)
        self.assertNotIn("secret", json.dumps(report))
        self.assertNotIn("http", json.dumps(report))
        self.assertEqual(report["checks"][2]["state"], "unknown")
        for item in report["checks"]:
            self.assertEqual(set(item), {"title", "version", "state"})
            if item["version"]:
                self.assertRegex(item["version"], r"^\d+(?:\.\d+)+$")

    def test_legacy_profile_restores_queue_and_preserves_old_files(self):
        legacy = self.root / "archive"
        legacy.mkdir()
        original = legacy / "sample.mp4"
        original.write_bytes(b"old-video")
        resume = legacy / "example.zip.aria2"
        resume.write_bytes(b"unknown")
        core.save_json(core.SETTINGS_FILE, dict(save_dir=str(legacy), max_concurrent=0, theme_mode="light"))
        core.save_json(core.HISTORY_FILE, [dict(id="done", url="https://youtu.be/aqz-KE-bpKQ", title="Video",
                                                label="720P", path=str(original), size=9)])
        pending = dict(id="p1", url="https://example.invalid/example.zip", out_dir=str(legacy),
                       choice="aria2:direct", title="example.zip", aria2_out="example.zip",
                       status="downloading", files=[str(legacy / "example.zip")])
        core.save_json(core.TASKS_FILE, [pending])
        for _ in range(2):
            mgr = core.Manager()
            self.assertEqual(mgr.settings["last_download_dir"], str(legacy))
            self.assertFalse(mgr.settings["capture_enabled"])
            self.assertEqual(mgr.settings["favorite_dirs"], [])
            self.assertEqual(mgr.settings["theme_mode"], "light")
            self.assertEqual((len(mgr.history), mgr.tasks[0]["status"]), (1, "paused"))
            self.assertTrue(mgr.state()["history"][0]["can_supplement"])
            self.assertLessEqual(mgr.concurrency(), 5)
            mgr._save_tasks()
        mgr.cancel("p1")
        self.assertEqual(resume.read_bytes(), b"unknown")
        self.assertEqual(original.read_bytes(), b"old-video")

    def test_bilibili_1080_selects_larger_portrait(self):
        opts = self.m._build_opts(dict(url="https://www.bilibili.com/video/BV1sfULzZEsq",
                                       choice="v:1080", out_dir=str(self.root)))
        with core.yt_dlp.YoutubeDL(opts) as ydl:
            formats = [dict(format_id="small", height=1080, width=608, ext="mp4", vcodec="avc1",
                            acodec="none", url="https://example.invalid/small"),
                       dict(format_id="large", height=1920, width=1080, ext="mp4", vcodec="avc1",
                            acodec="none", url="https://example.invalid/large"),
                       dict(format_id="audio", ext="m4a", vcodec="none", acodec="mp4a",
                            url="https://example.invalid/audio")]
            selected = list(ydl.build_format_selector(opts["format"])(dict(
                formats=formats, incomplete_formats=False, has_merged_format=False)))
        self.assertEqual(selected[0]["format_id"], "large+audio")

    def test_clipped_sidecars_keep_languages_and_share_suffix(self):
        task = self.task()
        stage = Path(prepare_stage(task))
        task["_original_path"] = str(stage / "source.mp4")
        (stage / "source.mp4").write_bytes(b"original")
        for lang in ("en", "zh-Hans"):
            (stage / f"source.{lang}.srt").write_text(lang)
        main = stage / "source [剪辑].mp4"
        main.write_bytes(b"new")
        (self.root / main.name).write_bytes(b"old")
        result = Path(publish(task, main))
        self.assertEqual(result.name, "source [剪辑] (1).mp4")
        self.assertEqual(Path(task["_saved_source"]).name, "source (1).mp4")
        self.assertEqual(Path(task["_saved_source"]).read_bytes(), b"original")
        self.assertEqual((self.root/main.name).read_bytes(), b"old")
        for lang in ("en", "zh-Hans"):
            self.assertEqual(result.with_suffix(f".{lang}.srt").read_text(), lang)

    def test_bt_incomplete_or_replaced_selection_not_recorded(self):
        seed = self.root / "sample.torrent"
        seed.write_bytes(b"fixture")
        file = self.root / "one.mp4"
        file.write_bytes(b"present")
        for indices, files in [([1, 2], [dict(path=str(file), index="1")]),
                               ([2], [dict(path=str(file), index="1")]),
                               ([1], [dict(path=str(file), length="500", index="1")]),
                               ([1], [])]:
            t = self.m._find(self.m.add_aria2_task(dict(mode="torrent", url=str(seed), select_files=indices))[0])
            self.m.aria2.rpc = Mock(side_effect=["gid", dict(status="complete", files=files), None])
            self.m._worker(t)
            self.assertEqual(t["status"], "error")
            self.assertFalse(self.m.history)
        self.assertEqual(file.read_bytes(), b"present")

    def test_real_ffmpeg_conversion_keeps_original_and_grouped_subtitles(self):
        import subprocess
        source = self.root / "fixture.mp4"
        subprocess.run([core.FFMPEG, "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
                        "color=c=blue:size=160x90:rate=10:duration=1.2", "-c:v", "libx264", "-pix_fmt",
                        "yuv420p", str(source)], check=True, creationflags=0x08000000 if os.name == "nt" else 0)
        content = source.read_bytes()
        task = self.task(edits={"transcode": True})

        def stage_media(t):
            base = Path(workdir(t))
            (base / "fixture.mp4").write_bytes(content)
            for lang in ("zh", "en"):
                (base / f"fixture.{lang}.srt").write_text(lang)
            return str(base / "fixture.mp4")

        self.m._run_transfer = stage_media
        self.m._worker(task)
        self.assertFalse(self.m.tasks, task.get("error"))
        row = self.m.history[0]
        self.assertEqual(Path(row["source_path"]).read_bytes(), content)
        self.assertEqual(source.read_bytes(), content)
        self.assertNotEqual(Path(row["source_path"]), source)
        self.assertNotEqual(Path(row["source_path"]), Path(row["path"]))
        for lang in ("zh", "en"):
            self.assertEqual(Path(row["path"]).with_suffix(f".{lang}.srt").read_text(), lang)
        core.do_delete_history(self.m, row["id"], True)
        self.assertTrue(Path(row["source_path"]).exists())
        self.assertTrue(source.exists())
