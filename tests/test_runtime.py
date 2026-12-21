"""Offline checks of the standalone engine, fallback boundaries and media dependencies."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import runtime_components as runtime
from youtube_support import with_runtime_fallback

RUNTIMES = {"quickjs": {"path": "qjs.exe"}, "node": {"path": "node.exe"}}
VIDEO = "https://www.youtube.com/shorts/aqz-KE-bpKQ"


class RuntimeChoice(unittest.TestCase):
    def test_switches_only_once_and_preserves_order_and_logger(self):
        for prefer_node in (True, False):
            seen = []
            logger, toast = Mock(), Mock()

            def extract(options, seen=seen):
                seen.append(options["js_runtimes"])
                if len(seen) == 1:
                    options["logger"].warning("n challenge solving failed: some formats may be missing")
                    raise RuntimeError("Requested format is not available")
                return "ok"

            self.assertEqual(with_runtime_fallback(RUNTIMES, prefer_node, logger, extract, toast), "ok")
            keys = ["node", "quickjs"] if prefer_node else ["quickjs", "node"]
            self.assertEqual(seen, [{key: RUNTIMES[key]} for key in keys])
            toast.assert_called_once()
            logger.warning.assert_called_once()

    def test_no_switch_for_http_caption_or_unrelated_errors(self):
        for message in ("HTTP Error 403: Forbidden", "HTTP Error 429", "Unable to download video subtitles",
                        "Permission denied", "Sign in to confirm"):
            def extract(options, message=message):
                options["logger"].warning("n challenge solving failed")
                raise RuntimeError(message)

            attempt = Mock(side_effect=extract)
            with self.assertRaisesRegex(RuntimeError, message):
                with_runtime_fallback(RUNTIMES, False, None, attempt, Mock())
            attempt.assert_called_once()
        attempt = Mock(side_effect=RuntimeError("Requested format is not available"))
        with self.assertRaisesRegex(RuntimeError, "Requested format"):
            with_runtime_fallback(RUNTIMES, False, None, attempt, Mock())
        attempt.assert_called_once()

    def test_no_loop_on_double_failure_or_missing_runtime(self):
        toast = Mock()
        attempt = Mock(side_effect=RuntimeError("Error running QuickJS process"))
        with self.assertRaisesRegex(RuntimeError, "EJS"):
            with_runtime_fallback(RUNTIMES, False, None, attempt, toast)
        self.assertEqual(attempt.call_count, 2)
        toast.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, "缺少可用"):
            with_runtime_fallback({}, False, None, attempt, toast)
        self.assertEqual(attempt.call_count, 2)

    def test_cancel_prevents_switch(self):
        attempt = Mock(side_effect=RuntimeError("Error running QuickJS process"))
        stop = Mock(side_effect=[None, InterruptedError("cancel")])
        toast = Mock()
        with self.assertRaises(InterruptedError):
            with_runtime_fallback(RUNTIMES, False, None, attempt, toast, stop)
        attempt.assert_called_once()
        toast.assert_not_called()

    def test_node_preference_with_only_quickjs_available(self):
        only = {"quickjs": RUNTIMES["quickjs"]}
        options = with_runtime_fallback(only, True, None, lambda opts: opts, Mock())
        self.assertEqual(options["js_runtimes"], only)

    def test_frozen_app_ignores_path_and_resolves_media_relative_to_core(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(sys, "frozen", True, create=True), \
                patch.object(sys, "executable", str(Path(temp) / "wzcore.exe")), \
                patch.dict(os.environ, {"PATH": temp}, clear=True), \
                patch.object(runtime.shutil, "which", side_effect=AssertionError):
            self.assertEqual(list(runtime._node_candidates()), [])
            self.assertEqual(Path(runtime.ffmpeg_path()), Path(temp) / "media" / "ffmpeg.exe")

    def test_old_node_and_invalid_embedded_runtime_rejected(self):
        with patch.object(runtime.subprocess, "run", return_value=Mock(stdout=b"v20.9.0\n")) as run:
            self.assertFalse(runtime._probe("node", Path("unit-node"), 10, 20))
            self.assertFalse(runtime._probe("quickjs", Path("unit-qjs"), 10, 20))
            self.assertEqual(run.call_count, 1)
        runtime._probe.cache_clear()

    @unittest.skipUnless(runtime.quickjs_path().is_file(), "Run tools/prepare_quickjs.py for Windows EJS checks")
    def test_local_ejs_in_chinese_path_without_network(self):
        from yt_dlp import YoutubeDL
        from yt_dlp_ejs.yt import solver
        from yt_dlp.extractor.youtube.jsc._builtin.quickjs import QuickJSJCP
        # Exercise the same packaged library and core with an empty request, no remote player or media.
        source = SimpleNamespace(_lib_script=SimpleNamespace(code=solver.lib()),
                                 _core_script=SimpleNamespace(code=solver.core()))
        script = QuickJSJCP._construct_stdin(source, "({})", True, [])
        installed = runtime.js_runtimes()
        self.assertIn("quickjs", installed)
        with tempfile.TemporaryDirectory(prefix="WZ 测试 ") as folder:
            js = Path(folder) / "加载 EJS.js"
            js.write_text(script, "utf-8")
            for name in ("quickjs", "node"):
                if name not in installed:
                    continue
                with self.subTest(name=name), YoutubeDL({"js_runtimes": {name: installed[name]}}) as ydl:
                    self.assertTrue(ydl._js_runtimes[name].info.supported)
                    flags = ["--script"] if name == "quickjs" else []
                    output = subprocess.check_output([installed[name]["path"], *flags, js], timeout=10)
                    self.assertEqual(json.loads(output), {"type": "result", "responses": []})


class DownloaderIntegration(unittest.TestCase):
    def setUp(self):
        profile = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, APPDATA=profile, LOCALAPPDATA=profile))
        import core_daemon
        self.core = core_daemon
        self.manager = Mock(settings={"proxy_mode": "auto", "prefer_node": False})
        self.manager._cookie_opts.return_value = {"cookiesfrombrowser": ("edge",)}
        self.manager.pick_proxy.return_value = "http://localhost:10000"

    def test_default_uses_existing_node_and_keeps_embedded_engine_as_fallback(self):
        self.assertIs(self.core.DEFAULT_SETTINGS["prefer_node"], True)
        self.manager.settings = dict(self.core.DEFAULT_SETTINGS)
        with patch.object(self.core, "js_runtimes", return_value=RUNTIMES), \
                patch.object(self.core.yt_dlp, "YoutubeDL") as ydl:
            action = Mock(side_effect=[RuntimeError("Error running node process"), "ok"])
            self.assertEqual(self.core.Manager.run_ydl(self.manager, VIDEO, {}, action), "ok")
            self.assertEqual([next(iter(c.args[0]["js_runtimes"])) for c in ydl.call_args_list],
                             ["node", "quickjs"])

    def test_cookie_and_proxy_decisions_survive_runtime_change(self):
        with patch.object(self.core, "js_runtimes", return_value=RUNTIMES), \
                patch.object(self.core.yt_dlp, "YoutubeDL") as ydl:
            action = Mock(side_effect=[RuntimeError("cookie unavailable"), RuntimeError("proxy error"),
                                       RuntimeError("Error running QuickJS process"), 42])
            self.assertEqual(self.core.Manager.run_ydl(self.manager, VIDEO, {"format": "2160"}, action), 42)
            opts = [c.args[0] for c in ydl.call_args_list]
            self.assertEqual([next(iter(o["js_runtimes"])) for o in opts], ["quickjs"] * 3 + ["node"])
            self.assertEqual([bool(o["proxy"]) for o in opts], [True, True, False, False])
            self.assertEqual(["cookiesfrombrowser" in o for o in opts], [True, False, False, False])
            self.assertTrue(all(o["format"] == "2160" for o in opts))

    def test_non_youtube_ignores_js_runtime_and_missing_ffmpeg_spares_direct_tasks(self):
        with patch.object(self.core, "js_runtimes", side_effect=AssertionError), \
                patch.object(self.core.yt_dlp, "YoutubeDL"):
            self.assertEqual(self.core.Manager.run_ydl(self.manager, "https://www.bilibili.com/", {},
                                                        lambda ydl: 42), 42)
        with patch("engine.worker.FFMPEG", "deliberately-missing-ffmpeg.exe"):
            for choice in ("a:mp3", "v:2160"):
                with self.assertRaisesRegex(RuntimeError, "完整解压"):
                    self.core.Manager._run_transfer(self.manager, {"choice": choice, "url": VIDEO})
            self.core.Manager._run_transfer(self.manager, {"choice": "aria2:direct"})
            self.manager._download_aria2_task.assert_called_once()
