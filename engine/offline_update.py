"""Apply a portable offline patch to a selected, unmodified older installation."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import re
import sys

from .config import APP_VERSION
from .release_files import CORE, MAX_INDEX, UpdateError, index_name, install, local_file, parse_index, require


def upgrade(executable, old_launcher):
    package = executable.parent
    source = old_launcher.resolve(strict=True).parent
    require(old_launcher.name.lower() == "wzdownloader.exe" and old_launcher.is_file(),
            "请选择原版 WZDownloader.exe。")
    base = local_file(package, "base.txt").read_text("ascii").strip()
    require(re.fullmatch(r"\d+\.\d+\.\d+", base))
    cfg = local_file(source, "app/WZDownloader.cfg").read_text("utf-8").splitlines()
    require(f"java-options=-Djpackage.app-version={base}" in cfg, f"此增量包需要 v{base} 原版程序。")
    with local_file(package, index_name(APP_VERSION)).open("rb") as f:
        groups = parse_index(f.read(MAX_INDEX + 1), APP_VERSION)

    def lookup(name):
        if name == CORE:
            return executable
        try:
            return local_file(package, "files/" + name)
        except FileNotFoundError:
            return local_file(source, name)

    return install(source, APP_VERSION, groups, [], None, local_source=lookup)


def select_launcher():
    class OpenFileName(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("owner", wintypes.HWND), ("instance", wintypes.HINSTANCE),
                    ("filter", wintypes.LPCWSTR), ("custom", wintypes.LPWSTR), ("maxCustom", wintypes.DWORD),
                    ("index", wintypes.DWORD), ("file", wintypes.LPWSTR), ("maxFile", wintypes.DWORD),
                    ("fileTitle", wintypes.LPWSTR), ("maxTitle", wintypes.DWORD), ("initial", wintypes.LPCWSTR),
                    ("title", wintypes.LPCWSTR), ("flags", wintypes.DWORD), ("offset", wintypes.WORD),
                    ("extension", wintypes.WORD), ("defaultExt", wintypes.LPCWSTR), ("data", wintypes.LPARAM),
                    ("hook", ctypes.c_void_p), ("template", wintypes.LPCWSTR), ("reserved", ctypes.c_void_p),
                    ("flags1", wintypes.DWORD), ("flags2", wintypes.DWORD)]
    buf = ctypes.create_unicode_buffer(32768)
    picker = OpenFileName(size=ctypes.sizeof(OpenFileName), file=ctypes.cast(buf, wintypes.LPWSTR),
                          maxFile=len(buf), filter="WZDownloader.exe\0WZDownloader.exe\0\0",
                          title="请选择旧版本的 WZDownloader.exe，将在同级目录生成新版",
                          flags=0x00080000 | 0x00001000 | 0x00000800 | 0x8)
    if ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(picker)):
        return Path(buf.value)
    if ctypes.windll.comdlg32.CommDlgExtendedError():
        raise UpdateError("无法打开文件选择器，请将原版 WZDownloader.exe 拖到升级程序上。")
    return None


def main():
    quiet = len(sys.argv) == 3 and sys.argv[1] == "--from"
    try:
        old = Path(sys.argv[-1]) if len(sys.argv) > 1 else select_launcher()
        if not old:
            return 0
        target = upgrade(Path(sys.executable), old)
        if not quiet:
            ctypes.windll.user32.MessageBoxW(None, f"新版已校验并保存到\n{target}\n请退出旧版后运行新版。",
                                           "WZ 下载器", 0x40)
            os.startfile(target)
        return 0
    except Exception as exc:
        msg = str(exc) if isinstance(exc, UpdateError) else "请检查旧版目录、增量包和写入权限。"
        if not quiet:
            ctypes.windll.user32.MessageBoxW(None, msg + "\n旧版未改动，可改用完整包。", "升级未完成", 0x10)
        return 1
