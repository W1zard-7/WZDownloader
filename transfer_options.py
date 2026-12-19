"""Shared queue options for the desktop client and both download engines."""
import json
import os
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

GROUPS = {
    "视频": "mp4 mkv webm mov avi flv wmv m4v ts mpg mpeg",
    "音频": "mp3 wav m4a flac aac opus ogg wma",
    "图片": "jpg jpeg png webp gif bmp svg avif heic tif tiff ico",
    "压缩包": "zip 7z rar tar gz tgz bz2 xz zst iso",
    "安装包": "exe msi msix apk dmg pkg deb rpm",
    "3D 模型": "obj gltf glb blend fbx stl dae usd usdz 3ds ply abc",
}
EXT_GROUP = {ext: folder for folder, types in GROUPS.items() for ext in types.split()}
NEW_SETTINGS = {
    "capture_enabled": False, "capture_min_mb": 5, "capture_exclude": "",
    "auto_classify": False, "limit_kib": 0, "check_updates": True, "check_ytdlp_updates": True,
}


def output_dir(settings, *, filename="", kind=""):
    root = settings["save_dir"]
    if not settings.get("auto_classify"):
        return root
    group = {"v": "视频", "a": "音频", "img": "图片"}.get(kind)
    if not group:
        group = EXT_GROUP.get(Path(filename).suffix.lower().lstrip("."))
    return os.path.join(root, group) if group else root


def clock_seconds(text):
    parts = text.strip().split(":")
    if not (1 <= len(parts) <= 3 and all(re.fullmatch(r"[0-9]{1,6}", v) for v in parts)):
        raise ValueError("时间请填写秒数、分:秒或时:分:秒")
    if any(int(v) >= 60 for v in parts[1:]):
        raise ValueError("分和秒必须小于 60")
    return sum(int(n) * 60 ** i for i, n in enumerate(reversed(parts)))


def edit_options(data, choice, duration=0):
    name = str(data.get("filename") or "").strip()
    if name:
        name = re.sub(r"\.(mp4|m4a|mkv|webm|mp3|flac|mov)$", "", name, flags=re.I)
        if (not name.strip(". ") or len(name) > 100 or re.search(r'[\x00-\x1f<>:"/\\|?*]', name)
                or name.endswith((".", " ")) or re.match(r"(?i)^(CON|PRN|AUX|NUL|LPT\d|COM\d)(\.|$)", name)):
            raise ValueError("文件名无效，请使用不含路径和特殊字符的名称（最多 100 字符）")
    start = str(data.get("clip_start") or "").strip()
    end = str(data.get("clip_end") or "").strip()
    transcode = data.get("transcode") is True
    clip = None
    if start or end:
        left = clock_seconds(start or "0")
        right = clock_seconds(end) if end else int(duration or 0)
        if right <= left or (duration and right > float(duration) + .5):
            raise ValueError("结束时间须晚于开始时间，且不能超过视频时长")
        clip = [left, right]
    if (clip or transcode) and not choice.startswith("v:"):
        raise ValueError("截取和转码仅支持视频")
    return {"filename": name, "clip": clip, "transcode": transcode}


def finalize_video(task, path, ffmpeg, remote_clip):
    """Keep the input intact on conversion failure. Never replace a preexisting output."""
    local_clip = task.get("clip") if not remote_clip else None
    transcode = task.get("transcode")
    if not (local_clip or transcode):
        return path
    source = Path(path)
    times = " [%s-%ss]" % tuple(local_clip) if local_clip else ""
    target = source.with_name(source.stem + times + (" [剪辑]" if transcode else " [截取]") + ".mp4")
    if target.exists():
        raise FileExistsError("输出文件已存在，请换一个文件名再下载")
    temp = source.with_name(f".wz-{task['id']}.tmp.mp4")
    task.update(status="processing", phase="转换 H.264 + AAC" if transcode else "截取视频", speed=0, eta=None)
    cmd = [ffmpeg, "-nostdin", "-loglevel", "error", "-y"]
    if local_clip:
        cmd += ["-ss", str(local_clip[0])]
    cmd += ["-i", str(source)]
    if local_clip:
        cmd += ["-t", str(local_clip[1] - local_clip[0])]
    cmd += ["-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "18", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(temp)]
    try:
        with subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=0x08000000 if os.name == "nt" else 0) as proc:
            while proc.poll() is None:
                if task.get("flag"):
                    proc.terminate()
                    raise RuntimeError("已取消处理")
                time.sleep(.2)
            if proc.returncode or not temp.exists() or temp.stat().st_size < 512:
                raise RuntimeError("视频转换失败，已保留原视频。请检查截取范围和磁盘空间。")
        temp.rename(target)
        return str(target)
    finally:
        temp.unlink(missing_ok=True)


class Bandwidth:
    """Divide the current total between aria2 and the Python transfers."""
    def __init__(self, manager):
        self.manager = manager
        self.lock = threading.Lock()
        self.next = 0.0
        self.last_aria = None

    def rates(self):
        with self.manager.lock:
            total = int(self.manager.settings.get("limit_kib", 0)) * 1024
            active = [t for t in self.manager.tasks if t["status"] == "downloading"]
            aria = sum(t["choice"].startswith("aria2:") for t in active)
        if not active or not total:
            return total, total
        part = total * aria // len(active)
        return part if aria else total, total - part if aria < len(active) else total

    def sync(self):
        rate, _ = self.rates()
        engine = self.manager.aria2
        if engine._proc is None or engine._proc.poll() is not None:
            self.last_aria = None
        elif rate != self.last_aria:
            engine._rpc_unlocked("aria2.changeGlobalOption", [{"max-overall-download-limit": str(rate)}])
            self.last_aria = rate

    def consume(self, task, amount):
        if amount <= 0 or not self.manager.settings.get("limit_kib"):
            return
        _, rate = self.rates()
        if not rate:
            return
        with self.lock:
            now = time.monotonic()
            self.next = max(self.next, now) + amount / rate
            due = self.next
        while not task.get("flag") and due > time.monotonic():
            if self.rates()[1] != rate:
                with self.lock:
                    self.next = 0
                return
            time.sleep(max(0, min(.15, due - time.monotonic())))


def latest_release(current, proxy):
    base = "https://github.com/W1zard-7/WZDownloader/releases"
    api = "https://api.github.com/repos/W1zard-7/WZDownloader/releases/latest"
    op = urllib.request.build_opener(urllib.request.ProxyHandler({"https": proxy} if proxy else {}))
    req = urllib.request.Request(api, headers={"Accept": "application/vnd.github+json",
                                                "User-Agent": f"WZDownloader/{current}"})
    with op.open(req, timeout=12) as response:
        data = json.loads(response.read(2 * 1024 * 1024))
    tag = str(data.get("tag_name") or "")
    if not re.fullmatch(r"[vV]?\d+\.\d+\.\d+", tag):
        raise ValueError("无法识别发布版本")
    ver = tag.lstrip("vV")
    newer = tuple(map(int, ver.split("."))) > tuple(map(int, current.split(".")))
    assets = [item.get("browser_download_url", "") for item in data.get("assets", [])]
    asset = next((u for u in assets if u.startswith(f"{base}/download/{tag}/")
                  and re.search(r"(?:x64|amd64|win64).*\.zip$", urlsplit(u).path, re.I)), "")
    return {"ok": True, "updated": newer, "version": ver, "text": str(data.get("body") or "")[:6000],
            "path": asset, "msg": f"{base}/tag/{tag}"}
