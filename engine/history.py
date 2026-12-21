"""File operations attached to completed downloads."""
import os
from pathlib import Path
import subprocess


def do_open_folder(mgr, path):
    norm = os.path.normpath(path) if path else ""
    save_root = os.path.normpath(mgr.settings["save_dir"])
    if norm and os.path.isfile(norm):
        subprocess.Popen(f'explorer /select,"{norm}"')
    elif norm and os.path.isdir(norm) and os.path.abspath(norm) != os.path.abspath(save_root):
        subprocess.Popen(f'explorer /select,"{norm}"')
    else:
        d = norm if (norm and os.path.isdir(norm)) else save_root
        os.makedirs(d, exist_ok=True)
        os.startfile(d)


def do_delete_history(mgr, hid, delete_file=False):
    with mgr.lock:
        row = next((item for item in mgr.history if item["id"] == hid), None)
        if row is None:
            return
        if hid in mgr.extra_jobs:
            raise ValueError("正在补下附件，请稍后再删除记录")
        path = row.get("path") or ""
        if delete_file and path:
            if any(item is not row and os.path.normcase(item.get("path", "")) == os.path.normcase(path)
                   for item in mgr.history):
                raise ValueError("其他记录仍在使用这个文件，可以选择只删除记录。")
            try:
                os.stat(path)
            except FileNotFoundError:
                pass
            except OSError as exc:
                raise RuntimeError("文件暂时不可访问，已保留记录。") from exc
            else:
                failed = []
                if os.path.isfile(path):
                    try:
                        os.remove(path)
                    except OSError:
                        failed.append(Path(path).name)
                elif os.path.isdir(path):
                    folder = Path(path).resolve()
                    if not row.get("download_files") or folder == Path(mgr.settings["save_dir"]).resolve():
                        raise ValueError("无法确认文件归属，已保留目录。可选择只删除记录。")
                    for filename in row["download_files"]:
                        child = Path(filename)
                        try:
                            if child.resolve().is_relative_to(folder) and not child.is_symlink():
                                child.unlink(missing_ok=True)
                        except OSError:
                            failed.append(child.name)
                    if not failed:
                        try:
                            folder.rmdir()
                        except OSError:
                            pass  # Other downloads can share the directory.
                if failed:
                    raise RuntimeError(f"有 {len(failed)} 个文件未能删除，已保留记录。请关闭占用文件的程序后重试。"
                                       + "、".join(failed[:3]))
        position = mgr.history.index(row)
        mgr.history.remove(row)
        try:
            mgr._save_history()
        except Exception:
            mgr.history.insert(position, row)
            raise
    mgr.selections.cleanup_cache(row)
