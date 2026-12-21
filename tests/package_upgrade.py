"""Verify BOTH update paths against the full build using a disposable old installation."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from engine import release_files as files, release_update as updates, tool_store  # noqa: E402
from package_smoke import verify  # noqa: E402

DIST = ROOT / "dist"


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract(name, dest):
    path = DIST / name
    assert checksum(path) == path.with_suffix(".sha256").read_text("ascii").split()[0]
    with ZipFile(path) as z:
        for member in z.namelist():
            assert (dest / member).resolve().is_relative_to(dest)
        z.extractall(dest)


def tree(folder):
    return {p.relative_to(folder).as_posix(): checksum(p) for p in folder.rglob("*") if p.is_file()}


def main(previous, version):
    assert files.VERSION.fullmatch(previous) and files.VERSION.fullmatch(version)
    parts = DIST / "components" / f"v{version}"
    with tempfile.TemporaryDirectory(dir=ROOT / "build", prefix="WZ 升级验证 ") as temp:
        work = Path(temp)
        old = work / "旧版本"
        extract(f"WZDownloader_v{previous}_Windows_x64.zip", old)
        source = old / "WZDownloader"
        (source / "test-user-file.txt").write_bytes(b"test")
        original = tree(source)
        extract(f"WZDownloader_v{version}_Windows_x64.zip", work)
        expected = tree(work / "WZDownloader")
        patch_dir = work / "差异包"
        extract(f"WZDownloader_v{previous}_to_v{version}_Update.zip", patch_dir)
        # Older packages embedded FFmpeg and aria2 in wzcore. Only standalone, identical
        # files can be reused. Validate the exact delta for the supplied pair of releases.
        changed = {n for n in expected if expected[n] != original.get(n)}
        assert set(tree(patch_dir / "files")) == changed - {files.CORE}
        profile = work / "profile"
        profile.mkdir()
        env = dict(os.environ, APPDATA=str(profile), LOCALAPPDATA=str(profile), USERPROFILE=str(profile),
                   TEMP=str(profile), TMP=str(profile))
        command = [str(patch_dir / "WZUpgrade.exe"), "--from", str(source / "WZDownloader.exe")]
        subprocess.run(command, cwd=work, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
                       check=True, timeout=60)
        target = old / f"WZDownloader_v{version}"
        assert tree(target) == expected and tree(source) == original
        assert not (profile / "WZDownloader").exists()
        print(f"Offline patch matches all {len(expected)} release files. Source, settings and user file untouched.")
        # Retain the first tree for comparison, freeing the target name for the simulated release.
        target.rename(work / "offline")
        api = {"tag_name": "v"+version, "assets": []}
        for asset in parts.iterdir():
            if asset.suffix not in (".zip", ".json"):
                continue
            api["assets"].append({"name": asset.name, "size": asset.stat().st_size,
                                  "digest": "sha256:" + checksum(asset),
                                  "browser_download_url": f"{updates.BASE}/download/v{version}/{asset.name}"})
        requested = []

        def fetch(url, proxy, current):
            if url == updates.API:
                return io.BytesIO(json.dumps(api).encode())
            name = url.rsplit("/", 1)[-1]
            requested.append(name)
            return (parts / name).open("rb")

        service = updates.ComponentUpdates(previous, lambda _: "")
        service.root = source
        with patch.object(updates, "_open", side_effect=fetch):
            for action, state in [("plan", "ready"), ("install", "done")]:
                service.action(action, version)
                service.thread.join(timeout=60)
                result = service.action("status", version)
                assert result["state"] == state, result
        components = {files.component(name) for name in changed}
        downloads = [files.index_name(version), *(files.archive_name(version, k) for k in components)]
        assert sorted(requested) == sorted(downloads), requested
        assert tree(target) == expected and tree(source) == original
        assert result["received"] == result["total"]
        print("Component install matches all files.", result["received"], requested)

        # Use the exact release binaries in the temporary copy to test discovery after restart.
        groups = files.parse_index((parts / files.index_name(version)).read_bytes(), version)
        for key in tool_store.TOOLS:
            with (parts / files.archive_name(version, key)).open("rb") as archive:
                tool_store.stage(target, key, groups[key], archive, None)
            active = tool_store.running(target, key)
            assert active[2] == expected[tool_store.TOOLS[key][0]]
        second_profile = work / "工具回归"
        second_profile.mkdir()
        verify(target / files.CORE, version, second_profile, standalone=True)
        for key in tool_store.TOOLS:
            tool_store.restore(target, key)
            assert tool_store.selected(target, key) is None
        assert all(checksum(target / name) == digest for name, digest in expected.items())
        print("Independent binaries activated and restored. All original files verified.")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
