"""Offline regression tests. Keep all settings and output outside the user profile."""
import hashlib
import io
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import core_update
import youtube_support as youtube


def setUpModule():
    global core
    sandbox = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(sandbox.cleanup)
    with patch.dict(os.environ, APPDATA=sandbox.name):
        import core_daemon as core


URL = "https://www.youtube.com/watch?v=aqz-KE-bpKQ"
DENIED = "unable to download video data: HTTP Error 403: Forbidden"
CAPTION_LIMIT = "Unable to download video subtitles for 'zh-Hans': HTTP Error 429: Too Many Requests"


class DownloadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        with patch.object(core.Manager, "_clipboard_loop", lambda _: None), \
                patch.object(core, "load_json", side_effect=lambda _, default: default):
            self.mgr = core.Manager()
        self.mgr.settings.update(save_dir=tmp.name, proxy_mode="none")
        self.mgr.schedule = Mock()
        self.mgr._save_tasks = Mock()
        self.mgr._save_history = Mock()
        self.task = {"id": "test", "url": URL, "choice": "v:2160", "label": "4K",
                     "title": "Test", "thumbnail": "", "files": [], "out_dir": tmp.name}
        wait = patch("youtube_support.time.sleep")
        self.sleep = wait.start()
        self.addCleanup(wait.stop)

    def test_accepts_only_youtube_hosts(self):
        for value in (URL, "https://youtu.be/x", "https://music.youtube.com/x",
                      "https://www.youtube-nocookie.com/embed/x"):
            self.assertTrue(youtube.is_youtube(value))
        for value in ("https://notyoutube.com", "https://youtube.com.example.org",
                      "https://example.com/?x=youtube.com"):
            self.assertFalse(youtube.is_youtube(value))

    def test_shorts_1080p_uses_short_side_not_608_by_1080(self):
        self.task.update(url="https://www.youtube.com/shorts/p59IPsbyJ_k", choice="v:1080")
        opts = self.mgr._build_opts(self.task)
        # Use the real yt-dlp format selector. 608x1080 also has a 1080 side.
        with core.yt_dlp.YoutubeDL(opts) as ydl:
            selected = list(ydl.build_format_selector(opts["format"])({
                "formats": [
                    dict(format_id="788", height=1080, width=608, ext="mp4",
                         vcodec="av01", acodec="none", url="https://example.invalid/small"),
                    dict(format_id="137", height=1920, width=1080, ext="mp4",
                         vcodec="avc1", acodec="none", url="https://example.invalid/large"),
                    dict(format_id="140", ext="m4a", vcodec="none", acodec="mp4a",
                         url="https://example.invalid/audio"),
                ],
                "has_merged_format": False, "incomplete_formats": False,
            }))
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["format_id"], "137+140")

    def test_refresh_reextracts_using_same_url_and_quality(self):
        result = {"requested_downloads": [{"filepath": "saved.mp4"}]}
        with patch.object(core.yt_dlp, "YoutubeDL") as ydl:
            extract = ydl.return_value.__enter__.return_value.extract_info
            extract.side_effect = [RuntimeError(DENIED), result]
            self.assertEqual(self.mgr._run_ydl_download(self.task), "saved.mp4")
            self.assertEqual([call.args[0] for call in extract.call_args_list], [URL, URL])
            old, new = [call.args[0] for call in ydl.call_args_list]
            self.assertTrue(old["js_runtimes"])
            self.assertEqual(old["format"], new["format"])
            self.assertIn("2160", new["format"])
            self.assertFalse(new["cachedir"])
            self.assertTrue(new["continuedl"])
            self.assertFalse(new["skip_unavailable_fragments"])

    def test_repeat_403_is_bounded_and_safe_to_copy(self):
        extract = Mock(side_effect=RuntimeError(DENIED + " https://example.org?private=123"))
        with self.assertRaisesRegex(RuntimeError, "HTTP 403") as caught:
            youtube.download_youtube(self.task, extract, Mock())
        self.assertNotIn("private", str(caught.exception))
        self.assertEqual(extract.call_count, 2)

    def test_caption_429_keeps_quality_and_discards_only_subtitle_options(self):
        for mode in ("srt", "embed"):
            self.mgr.settings["download_subs"] = mode
            with self.subTest(mode=mode), patch.object(core.yt_dlp, "YoutubeDL") as ydl:
                extract = ydl.return_value.__enter__.return_value.extract_info
                extract.side_effect = [RuntimeError(CAPTION_LIMIT), {"filepath": "test.mp4"}]
                self.assertEqual(self.mgr._run_ydl_download(self.task), "test.mp4")
                first, second = [call.args[0] for call in ydl.call_args_list]
                self.assertTrue(first["writesubtitles"] and first["writeautomaticsub"])
                self.assertFalse(second["writesubtitles"] or second["writeautomaticsub"])
                self.assertEqual(second["subtitleslangs"], [])
                self.assertEqual([p["key"] for p in second["postprocessors"]], ["FFmpegMetadata"])
                for key in ("outtmpl", "format", "continuedl", "merge_output_format"):
                    self.assertEqual(first[key], second[key])
                self.assertEqual(self.mgr.settings["download_subs"], mode)
                self.assertIn("429", self.task["subtitle_warning"])

    def test_subtitle_limit_is_bounded_and_does_not_mask_media_errors(self):
        for error in ("unable to download video data: HTTP Error 429", "No space left on device"):
            extract = Mock(side_effect=RuntimeError(error))
            with self.assertRaisesRegex(RuntimeError, error):
                youtube.download_youtube(self.task, extract, Mock())
            extract.assert_called_once()
        repeated = Mock(side_effect=RuntimeError(CAPTION_LIMIT))
        with self.assertRaisesRegex(RuntimeError, "429"):
            youtube.download_youtube(self.task, repeated, Mock())
        self.assertEqual(repeated.call_count, 2)
        mixed = Mock(side_effect=[RuntimeError(CAPTION_LIMIT), RuntimeError(DENIED), {"filepath": "test.mp4"}])
        self.assertTrue(youtube.download_youtube(self.task, mixed, Mock()))
        self.assertEqual(mixed.call_count, 3)
        self.assertFalse(mixed.call_args.args[0]["writesubtitles"])
        self.assertFalse(mixed.call_args.args[0]["cachedir"])

    def test_real_ydl_with_simulated_caption_limit_completes_media_and_warns(self):
        from yt_dlp.networking import Response
        from yt_dlp.networking.exceptions import HTTPError

        self.mgr.settings.update(download_subs="srt", embed_metadata=False, notify_on_complete=False)
        self.task.update(choice="v:360", label="360P")
        self.mgr.tasks.append(self.task)
        requests = []

        def extract(ydl, url, download):
            return ydl.process_ie_result({
                "id": "sample", "title": "Sample", "ext": "mp4", "height": 360,
                "url": "https://example.invalid/media", "vcodec": "h264", "acodec": "aac",
                "extractor": "youtube", "webpage_url": url,
                "automatic_captions": {"zh-Hans": [{"url": "https://example.invalid/sub", "ext": "vtt"}]},
            }, download=download)

        def request(ydl, req):
            requests.append(req.url)
            if req.url.endswith("/sub"):
                raise HTTPError(Response(io.BytesIO(), req.url, {}, status=429, reason="Too Many Requests"))
            return Response(io.BytesIO(b"fixture"), req.url, {"Content-Length": "7"}, status=200)

        with patch.object(core.yt_dlp.YoutubeDL, "extract_info", extract), \
                patch.object(core.yt_dlp.YoutubeDL, "urlopen", request):
            self.mgr._worker(self.task)
        self.assertEqual(requests, ["https://example.invalid/sub", "https://example.invalid/media"])
        self.assertFalse(self.mgr.tasks, self.task.get("error"))
        self.assertIn("429", self.mgr.history[0]["subtitle_warning"])
        self.assertEqual(Path(self.mgr.history[0]["path"]).read_bytes(), b"fixture")

    def test_media_403_with_real_ydl_resumes_partial_bytes(self):
        """Use the real downloader and substitute only metadata and HTTP transport."""
        from yt_dlp.networking import Response
        from yt_dlp.networking.exceptions import HTTPError

        self.mgr.settings["embed_metadata"] = False
        self.task["choice"] = "v:360"
        output = self.root / "Example [360P].mp4"
        Path(str(output) + ".part").write_bytes(b"prefix")
        urls = iter(("https://example.invalid/old", "https://example.invalid/fresh"))
        requests = []

        def extract(ydl, url, download):
            self.assertEqual(url, URL)
            return ydl.process_ie_result({
                "id": "sample", "title": "Example", "ext": "mp4", "height": 360,
                "url": next(urls), "vcodec": "h264", "acodec": "aac",
                "extractor": "youtube", "webpage_url": url,
            }, download=download)

        def request(ydl, req):
            requests.append((req.url, req.headers.get("Range")))
            if req.url.endswith("/old"):
                raise HTTPError(Response(io.BytesIO(), req.url, {}, status=403, reason="Forbidden"))
            return Response(io.BytesIO(b"suffix"), req.url,
                            {"Content-Range": "bytes 6-11/12", "Content-Length": "6"}, status=206)

        with patch.object(core.yt_dlp.YoutubeDL, "extract_info", extract), \
                patch.object(core.yt_dlp.YoutubeDL, "urlopen", request):
            result = self.mgr._run_ydl_download(self.task)
        self.assertEqual(Path(result), output)
        self.assertEqual(output.read_bytes(), b"prefixsuffix")
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[-1], ("https://example.invalid/fresh", "bytes=6-"))

    def test_no_retry_on_other_errors_or_page_denial(self):
        for error in ("HTTP Error 403: Forbidden", "HTTP Error 404", "No space left on device"):
            extract = Mock(side_effect=RuntimeError(error))
            with self.assertRaises(RuntimeError):
                youtube.download_youtube(self.task, extract, Mock())
            extract.assert_called_once()

    def test_pause_and_cancel_interrupt_refresh(self):
        for flag in ("pause", "cancel"):
            self.task["flag"] = None
            self.sleep.side_effect = lambda _, flag=flag: self.task.update(flag=flag)
            self.mgr.run_ydl = Mock(side_effect=RuntimeError(DENIED))
            with self.assertRaises(core.TaskAborted):
                self.mgr._run_ydl_download(self.task)
            self.mgr.run_ydl.assert_called_once()

    def test_avoid_stale_urls_and_duplicate_writers(self):
        tid = self.mgr.add_task(URL, "v:900", "900P", direct_url="https://expired.invalid/")
        t = self.mgr._find(tid)
        self.assertFalse(t["direct_urls"])
        t["status"] = "error"
        self.assertEqual(self.mgr.add_task(URL, "v:900", "900P"), tid)
        self.assertEqual(t["status"], "queued")
        self.assertNotEqual(self.mgr.add_task(URL, "v:720", "720P"), tid)
        self.assertEqual(len(self.mgr.tasks), 2)

    def test_cleanup_keeps_final_and_shared_files(self):
        final = self.root / "out.mp4"
        part = self.root / "out.mp4.part"
        for item in (final, part):
            item.write_bytes(b"keep")
        self.task["files"] = [str(final)]
        self.mgr.tasks = [self.task.copy()]
        self.mgr._cleanup(self.task)
        self.assertTrue(part.exists())
        self.mgr.tasks.clear()
        self.mgr._cleanup(self.task)
        self.assertFalse(part.exists())
        self.assertTrue(final.exists())

    def test_missing_output_not_marked_complete(self):
        self.mgr._run_ydl_download = Mock(return_value="")
        self.mgr._worker(self.task)
        self.assertEqual(self.task["status"], "error")
        self.assertEqual(self.mgr.history, [])

    def test_other_site_retains_direct_url(self):
        t = self.mgr.add_task("https://example.org/item", "v:720", "720P", direct_url="https://example.org/a.mp4")
        self.assertEqual(self.mgr._find(t)["direct_urls"], ["https://example.org/a.mp4"])

    def test_cookie_fallback_reports_actual_download_error(self):
        self.mgr.settings["cookie_source"] = "edge"
        with patch.object(core.yt_dlp, "YoutubeDL"):
            action = Mock(side_effect=[RuntimeError("Could not copy cookie DB"), RuntimeError(DENIED)])
            with self.assertRaisesRegex(RuntimeError, "403"):
                self.mgr.run_ydl(URL, {}, action)


class HotUpdateTests(unittest.TestCase):
    def test_check_reads_only_metadata_and_compares_numeric_versions(self):
        proxy = "http://127.0.0.1:7890"
        for remote, available in [("2026.10.1", True), ("2026.09.09", False),
                                  ("2026.9.8", False), ("2026.9.9.1", True)]:
            data = json.dumps({"info": {"version": remote}}).encode()
            with self.subTest(remote=remote), patch.object(core_update, "_fetch", return_value=data) as fetch, \
                    patch.object(core_update, "_wheel") as wheel, patch.object(core_update.tempfile, "mkstemp") as temp:
                result = core_update.check_update("2026.9.9", proxy)
                self.assertEqual(result, {"ok": True, "version": remote, "update_available": available})
                fetch.assert_called_once_with("https://pypi.org/pypi/yt-dlp/json", proxy, 16 * 1024 * 1024, timeout=8)
                wheel.assert_not_called()
                temp.assert_not_called()

    def test_startup_check_is_independent_and_read_only_on_failure(self):
        self.assertTrue(core.DEFAULT_SETTINGS["check_ytdlp_updates"])
        mgr = core.Manager.__new__(core.Manager)
        mgr.settings = {"proxy_mode": "none", "check_updates": False}
        with patch.object(core_update, "_fetch", side_effect=[TimeoutError("offline"),
                                      b'{"info":{"version":"invalid"}}', b'{"info":{"version":"9999.1.1"}}']), \
                patch.object(core, "stage_update") as stage:
            for _ in range(2):
                failure = mgr.check_ytdlp_core()
                self.assertFalse(failure["ok"])
                self.assertIn("检查解析内核更新失败", failure["error"])
            self.assertTrue(mgr.check_ytdlp_core()["update_available"])
            stage.assert_not_called()

    def test_paired_update_and_rollback(self):
        def package(name, version, files):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, "w") as out:
                for path in files:
                    out.writestr(name + "/" + path, b"fixture")
            data = stream.getvalue()
            meta = {"info": {"version": version, "requires_dist": ["yt-dlp-ejs==0.9.0; extra == 'default'"]},
                    "urls": [{"filename": name + "-py3-none-any.whl", "packagetype": "bdist_wheel",
                              "url": name, "digests": {"sha256": hashlib.sha256(data).hexdigest()}}]}
            return json.dumps(meta).encode(), data

        engine, wheel = package("yt_dlp", "2026.12.12", ["__init__.py", "version.py"])
        ejs, script = package("yt_dlp_ejs", "0.9.0", ["__init__.py", "yt/solver/core.min.js", "yt/solver/lib.min.js"])
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "bundle.pending"
            with patch.object(core_update, "_fetch", side_effect=[engine, ejs, wheel, script]):
                self.assertTrue(core_update.stage_update("2026.1.1", "", target)["updated"])
            before = target.read_bytes()
            with patch.object(core_update, "_fetch", side_effect=[engine, ejs, wheel, b"broken"]):
                with self.assertRaisesRegex(ValueError, "SHA256"):
                    core_update.stage_update("2026.1.1", "", target)
            self.assertEqual(before, target.read_bytes())
            with patch.object(core_update, "_fetch", return_value=engine) as fetch:
                self.assertFalse(core_update.stage_update("2026.12.13", "", target)["updated"])
                fetch.assert_called_once()
