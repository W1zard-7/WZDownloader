"""Application identity, paths and initial preferences."""
import os
import shutil
import sys

from runtime_components import ffmpeg_path, packaged_tool
from transfer_options import NEW_SETTINGS


APP_NAME = "WZDownloader"
APP_VERSION = "3.0.0"
API_PROTOCOL = 2
APP_UPDATED = "2026-12-21"
APP_AUTHOR = "W1zard"
APP_AUTHOR_URL = "https://github.com/W1zard-7"
APP_REPO_URL = "https://github.com/W1zard-7/WZDownloader"
APP_RELEASES_URL = "https://github.com/W1zard-7/WZDownloader/releases"
MIN_WIN_SIZE = (640, 460)  # 窗口最小尺寸（逻辑像素）
BASE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), APP_NAME)
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")
HISTORY_FILE = os.path.join(DATA_DIR, "history.json")
TASKS_FILE = os.path.join(DATA_DIR, "tasks.json")
EXT_DIR = os.path.join(DATA_DIR, "browser-extension")
# A legacy stand-alone wheel cannot supply the EJS release it requires.
YTDLP_OVERRIDE = os.path.join(DATA_DIR, "yt_dlp_bundle.zip")
YTDLP_PENDING = YTDLP_OVERRIDE + ".pending"
TRACKERS_FILE = os.path.join(DATA_DIR, "bt_trackers.txt")
DHT_FILE = os.path.join(DATA_DIR, "dht.dat")

FFMPEG = ffmpeg_path()
ARIA2C = os.path.join(BASE_DIR, "bin", "aria2c.exe")
if getattr(sys, "frozen", False):
    ARIA2C = str(packaged_tool("aria2")[0])
    packaged_tool("quickjs")  # Freeze all three tool selections at startup.
elif not os.path.isfile(ARIA2C):
    ARIA2C = shutil.which("aria2c") or ARIA2C

DEFAULT_SETTINGS = {
    **NEW_SETTINGS,
    "prefer_node": True,
    "save_dir": os.path.join(os.path.expanduser("~"), "Downloads"),
    "use_last_dir": False,
    "last_download_dir": "",
    "favorite_dirs": [],
    "proxy_mode": "auto",      # auto / none / system / custom
    "proxy_custom": "http://127.0.0.1:7890",
    "max_concurrent": 2,
    "batch_subfolder": True,   # 批量下载时自动以原标题创建文件夹，并将文件命名为 P1, P2...
    "cookie_source": "none",   # none / edge / chrome / firefox / file
    "cookie_file": "",
    "download_subs": "none",   # none / srt / embed
    "sub_langs": "zh-Hans,zh-CN,zh,en",
    "save_thumbnail": False,
    "audio_format": "mp3",     # mp3 / m4a / flac
    "embed_metadata": True,
    "filename_template": "title",  # title / uploader_title / date_title / date_uploader_title
    "clipboard_monitor": False,
    "close_to_tray": False,
    "notify_on_complete": True,
    "bt_stop_seeding": True,   # BT / 磁力任务下载完成后自动停止做种，避免后台占用上传带宽
    "theme_mode": "dark",      # dark / light / system (Material 3 Expressive 主题模式，桌面与插件双向同步)
    "seed_color": "indigo",    # indigo / blue / emerald / amber / rose (Material 3 动态种子色)
    "win_bounds": None,        # {"x": int, "y": int, "w": int, "h": int, "maximized": bool}
}
