"""Local-only component checks. No configuration, locations or URLs in diagnostics."""
import json
import os
import re
import subprocess
from pathlib import Path

from runtime_components import RUNTIME_NAMES, installed_runtimes

VERSION = re.compile(r"\d+(?:\.\d+){1,4}")


def version(value):
    return str(value) if VERSION.fullmatch(str(value)) else ""


def probe(program, flag, prefix):
    if not program or not Path(program).is_absolute() or not Path(program).is_file():
        return ""
    try:
        process = subprocess.run([program, flag], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, timeout=4, check=True,
                                 creationflags=0x08000000 if os.name == "nt" else 0)
        result = re.search(prefix + r"(\d+(?:\.\d+){1,4})", process.stdout.decode("utf-8", "ignore"), re.I)
        return result[1] if result else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def report(app_version, observed, manifest, ytdlp, ejs, ffmpeg, aria):
    try:
        packaged = version(json.loads(Path(manifest).read_text("utf-8"))["version"])
    except (OSError, ValueError, KeyError, TypeError):
        packaged = ""
    try:
        from yt_dlp_ejs.yt import solver
        from yt_dlp.extractor.youtube.jsc._builtin.vendor._info import VERSION as expected
        ejs_ready = bool(expected == ejs and solver.core() and solver.lib())
    except Exception:
        ejs_ready = False
    runtimes = installed_runtimes()
    observed = version(observed)
    checks = []

    def add(title, value, ok=None, unknown=False):
        clean = version(value)
        state = "unknown" if unknown else "ok" if clean and ok is not False else "error"
        checks.append(dict(title=title, version=clean, state=state))

    add("桌面内核", app_version)
    add("内置扩展", packaged, packaged == app_version)
    add("本次启动已连接扩展", observed, observed == packaged, unknown=not observed)
    add("yt-dlp", ytdlp)
    add("EJS", ejs, ejs_ready)
    if "quickjs" not in runtimes:
        add("QuickJS-NG", "", False)
    for key, (_, number) in runtimes.items():
        add(RUNTIME_NAMES[key], number)
    add("FFmpeg", probe(ffmpeg, "-version", r"ffmpeg version\s+(?:n|v)?"))
    add("aria2", probe(aria, "--version", r"aria2 version\s+"))
    return {"ok": True, "checks": checks}
