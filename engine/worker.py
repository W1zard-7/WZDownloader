"""Dispatch queued tasks and publish files and history after a successful transfer."""
import os
import time

from transfer_files import discard_stage, prepare_stage, publish
from transfer_options import finalize_video
import transfer_plan as plan
from youtube_support import is_youtube
from .aria_transfer import AriaTransfer
from .common import TaskAborted
from .config import FFMPEG
from .links import clean_error, is_douyin_url
from .media_transfer import MediaTransfer


class TransferWorker(MediaTransfer, AriaTransfer):
    def _commit_history(self, t, recovered=False):
        row = t["pending_history"]
        if not os.path.exists(row["path"]):
            raise RuntimeError("已保存的成品目前不可用，请检查磁盘后重试。")
        with self.lock:
            self.history.insert(0, row)
            try:
                self._save_history()
            except Exception:
                self.history.remove(row)
                raise
            if t in self.tasks:
                self.tasks.remove(t)
            if not recovered:
                self.completed_seq += 1
            try:
                self._save_tasks()
            except OSError:
                # A subsequent startup reconciles the persisted ID with the completed history.
                self.toast("成品和历史已保存，待下次启动同步任务列表。", "info")
        discard_stage(t)
        if recovered:
            return
        if t.get("subtitle_warning"):
            self.toast(f"视频已下载，{t['subtitle_warning']}。", "info")
        else:
            self.toast(f"下载完成：{t['title']}", "success")
        self._notify_complete(t["title"])

    def _run_transfer(self, t):
        if t["choice"].startswith("aria2:"):
            return self._download_aria2_task(t)
        if t["choice"].startswith(("v:", "a:")) and not os.path.isfile(FFMPEG):
            raise RuntimeError("缺少 FFmpeg，请重新完整解压程序包，保留 app/resources/media/ffmpeg.exe 后重试。")
        if is_youtube(t["url"]):
            return self._run_ydl_download(t)
        if t.get("dash_video_url") and t.get("dash_audio_url"):
            try:
                return self._download_bili_dash_task(t)
            except TaskAborted:
                raise
            except Exception:
                return self._run_ydl_download(t)
        if is_douyin_url(t["url"]) or t.get("direct_urls"):
            return self._download_douyin_task(t)
        return self._run_ydl_download(t)

    def _worker(self, t):
        try:
            if t.get("pending_history"):
                self._commit_history(t)
                return
            if t["choice"] == "retry:parse":
                t.update(phase="重新解析链接", error_stage="")
                self._add_batch_url(t["url"], t["retry_preset"], t.get("retry_destination") or "", t)
                with self.lock:
                    if t in self.tasks:
                        self.tasks.remove(t)
                    self._save_tasks()
                return
            plan.require_storage(self, t["out_dir"], t.get("estimate_size") or t.get("total"), t["choice"],
                                 t.get("transcode"), t.get("clip"), task_id=t["id"],
                                 done=t.get("downloaded") if t.get("stage_key") else 0)
            os.makedirs(t["out_dir"], exist_ok=True)
            staged = t["choice"] not in ("aria2:torrent", "aria2:magnet")
            if staged:
                prepare_stage(t)
                with self.lock:
                    self._save_tasks()
            path = self._run_transfer(t)
            # A very small file may finish before the extension has confirmed the handoff.
            while t.get("_capture") and not t.get("flag"):
                if self.stopping or time.monotonic() >= t["_capture_until"]:
                    t["flag"] = "cancel"
                    break
                time.sleep(.04)
            if t.get("flag"):
                raise TaskAborted(t["flag"])
            if not path or not os.path.exists(path) or (staged and not os.path.isfile(path)):
                raise RuntimeError("下载结束后未找到输出文件，请检查保存目录或重新解析。")
            if t.get("clip") or t.get("transcode"):
                t["_original_path"] = str(path)
                t.update(status="processing", phase="等待剪辑或转码", speed=0)
                while not self.conversion_slots.acquire(timeout=.25):
                    if t.get("flag") or self.stopping:
                        raise TaskAborted(t.get("flag") or "pause")
                try:
                    if t.get("flag"):
                        raise TaskAborted(t["flag"])
                    path = finalize_video(t, path, FFMPEG, t.get("_remote_clip", False))
                finally:
                    self.conversion_slots.release()
            if (t["choice"] == "aria2:direct" and t.get("total") and os.path.isfile(path)
                    and os.path.getsize(path) != t["total"]):
                raise RuntimeError("直链文件大小与传输记录不一致，请重试。")
            if os.path.isdir(path):
                if os.path.abspath(path) == os.path.abspath(t["out_dir"]):
                    raise RuntimeError("下载引擎没有返回本次任务的文件路径。")
                files = [f for f in t.get("files", []) if os.path.isfile(f)]
                if not files or len(files) < len(t.get("select_files") or []):
                    raise RuntimeError("BT 任务存在缺失的文件，请检查后重试。")
                size = sum(os.path.getsize(f) for f in files)
            else:
                size = os.path.getsize(path)
            if staged:
                with self.publish_lock:
                    if t.get("flag"):
                        raise TaskAborted(t["flag"])
                    path = publish(t, path)
            row = {
                "id": t["id"], "url": t["url"], "title": t["title"], "thumbnail": t["thumbnail"],
                "uploader": t.get("uploader", ""), "label": t["label"], "path": path, "size": size,
                "finished_at": time.time(), "choice": t["choice"],
                **({"source_path": t["_saved_source"]} if t.get("_saved_source") else {}),
                "clip": t.get("clip"), "transcode": bool(t.get("transcode")),
                **({"url": t["source_url"], "torrent_cache": t["url"], "select_files": t["select_files"]}
                   if t.get("source_url") else {}),
                **({"subtitle_warning": t["subtitle_warning"]} if t.get("subtitle_warning") else {}),
                **({"download_files": files} if os.path.isdir(path) else {}),
            }
            with self.lock:
                t["pending_history"] = row
                self._save_tasks()
            self._commit_history(t)
        except Exception as exc:
            flag = "cancel" if t.get("_capture") else t.get("flag")
            with self.lock:
                if flag == "cancel" and not t.get("pending_history"):
                    if t in self.tasks:
                        self.tasks.remove(t)
                elif flag == "pause" and not t.get("pending_history"):
                    t.update(status="paused", speed=0, eta=None, flag=None)
                else:
                    error = ("文件已经保存，下载记录写入失败。请检查磁盘后重试，无需重新下载。"
                             if t.get("pending_history") else clean_error(exc))
                    t.update(status="error", error=error, error_stage=plan.error_stage(t, exc), speed=0, eta=None, flag=None)
                    self.toast(error if t.get("pending_history") else f"下载失败：{t['title']}", "error")
                try:
                    self._save_tasks()
                except OSError:
                    self.toast("任务列表未能保存，请检查磁盘空间和写入权限。", "error")
            if flag == "cancel" and not t.get("pending_history"):
                self._cleanup(t)
        finally:
            self.schedule()
