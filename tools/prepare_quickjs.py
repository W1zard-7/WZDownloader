"""Fetch the pinned Windows x64 QuickJS-NG build only if no cached copy exists."""
import hashlib
import os
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime_components import QJS_SHA256, QJS_VERSION, quickjs_path  # noqa: E402


def prepare():
    target = quickjs_path()
    if target.is_file():
        payload = target.read_bytes()
    else:
        url = ("https://github.com/quickjs-ng/quickjs/releases/download/"
               f"v{QJS_VERSION}/qjs-windows-x86_64.exe")
        with urllib.request.urlopen(url, timeout=45) as response:
            payload = response.read(2_000_000)
    if hashlib.sha256(payload).hexdigest() != QJS_SHA256:
        raise SystemExit("QuickJS-NG checksum mismatch. Check bin/quickjs/qjs.exe before rebuilding.")
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as f:
            f.write(payload)
        try:
            os.replace(f.name, target)
        finally:
            Path(f.name).unlink(missing_ok=True)
    print(f"QuickJS-NG {QJS_VERSION} verified")


if __name__ == "__main__":
    prepare()
