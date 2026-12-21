"""Discover packaged components independently of the process working directory."""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
from functools import lru_cache
from pathlib import Path

from engine.tool_store import TOOLS, running

FFMPEG_SHA256 = "3256173f3f8bffd7df12227c68adf68025edb1832273a9530688a7bb1ed8edec"
QJS_VERSION = TOOLS["quickjs"][2]
QJS_SHA256 = "ff03398d74ea6e6bd3a8e58058f7003225abcac229d7d57775b7aaae812a49c7"
RUNTIME_NAMES = {"quickjs": "QuickJS-NG", "node": "Node.js", "deno": "Deno"}


def packaged_tool(key):
    executable = Path(sys.executable)
    # Standalone builds in dist/ have no app/resources parent.
    if executable.parent.name.lower() == "resources" and executable.parent.parent.name.lower() == "app":
        return running(executable.parents[2], key)
    filename, _, version = TOOLS[key]
    return executable.parent / filename.removeprefix("app/resources/"), version, None


def ffmpeg_path():
    if getattr(sys, "frozen", False):
        # Full-size binary next to the packaged core. Avoid extracting it on every launch.
        return str(packaged_tool("media")[0])
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def quickjs_path():
    if getattr(sys, "frozen", False):
        return packaged_tool("quickjs")[0]
    return Path(__file__).resolve().parent / "bin" / "quickjs" / "qjs.exe"


def _node_candidates():
    # The frozen build never searches PATH, the working directory or a download folder.
    for name, rel in (("ProgramW6432", "nodejs"), ("ProgramFiles", "nodejs"),
                      ("LOCALAPPDATA", "Programs/nodejs")):
        root = os.environ.get(name, "")
        if root and Path(root).is_absolute():
            yield Path(root) / rel / "node.exe"
    if not getattr(sys, "frozen", False) and (path := shutil.which("node")):
        yield Path(path)


@lru_cache(maxsize=16)
def _probe(name, path, size, mtime):
    """Cache by actual file state so replacing a runtime invalidates the result."""
    if name == "quickjs":
        expected, digest = QJS_VERSION, QJS_SHA256
        if getattr(sys, "frozen", False):
            allowed_path, expected, override = packaged_tool("quickjs")
            if path != allowed_path:
                return ""
            digest = override or digest
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            return ""
    env = {k: v for k, v in os.environ.items() if k.upper() not in ("NODE_OPTIONS", "NODE_PATH")}
    try:
        result = subprocess.run([str(path), "--version"], stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                creationflags=0x08000000 if os.name == "nt" else 0,
                                timeout=4, check=True, env=env)
    except (OSError, subprocess.SubprocessError):
        return ""
    line = result.stdout.decode("utf-8", "replace").strip().splitlines()
    match = re.fullmatch(r"(?:v|deno )?(\d{1,5}\.\d{1,5}\.\d{1,5})(?:\s+.*)?", line[0] if line else "")
    if not match:
        return ""
    version = match[1]
    if name == "quickjs" and version != expected:
        return ""
    if name == "node" and int(version.split(".")[0]) < 22:
        return ""
    return version


def installed_runtimes():
    """Return trusted, launchable candidates. The preferred order is set per request."""
    candidates = [("quickjs", quickjs_path()), *(("node", p) for p in _node_candidates())]
    if not getattr(sys, "frozen", False) and (deno := shutil.which("deno")):
        candidates.append(("deno", Path(deno)))
    found = {}
    for name, path in candidates:
        if name in found or not path.is_absolute():
            continue
        try:
            stat = path.stat()
            if path.is_file() and (version := _probe(name, path, stat.st_size, stat.st_mtime_ns)):
                found[name] = (str(path), version)
        except OSError:
            continue
    return found


def js_runtimes():
    return {name: {"path": path} for name, (path, _) in installed_runtimes().items()}


def runtime_label():
    return " / ".join(RUNTIME_NAMES[name] for name in installed_runtimes())
