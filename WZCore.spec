# -*- mode: python ; coding: utf-8 -*-
import hashlib
import shutil
import sys
import imageio_ffmpeg
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from yt_dlp_ejs import version as ejs_version
from yt_dlp_ejs.yt import solver
from yt_dlp.extractor.youtube.jsc._builtin.vendor._info import VERSION

if VERSION != ejs_version or not solver.core() or not solver.lib():
    raise SystemExit('Install matching yt-dlp and yt-dlp-ejs from requirements.txt')
sys.path.insert(0, SPECPATH)
from runtime_components import FFMPEG_SHA256, QJS_SHA256, quickjs_path

qjs = quickjs_path()
if not qjs.is_file() or hashlib.sha256(qjs.read_bytes()).hexdigest() != QJS_SHA256:
    raise SystemExit('Run python tools/prepare_quickjs.py to prepare the pinned QuickJS-NG runtime')
ffmpeg, = (Path(imageio_ffmpeg.__file__).parent / 'binaries').glob('ffmpeg-win-x86_64-*.exe')
if hashlib.sha256(ffmpeg.read_bytes()).hexdigest() != FFMPEG_SHA256:
    raise SystemExit('Unexpected FFmpeg build. Install imageio-ffmpeg from requirements.txt.')

datas = [('extension', 'extension'), ('app.ico', '.')]
hiddenimports = []
datas += collect_data_files('yt_dlp_ejs') + copy_metadata('yt-dlp-ejs')
hiddenimports += collect_submodules('yt_dlp_ejs')
hiddenimports += collect_submodules('yt_dlp')

a = Analysis(
    ['core_daemon.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['webview', 'clr', 'pythonnet', 'tkinter', 'imageio_ffmpeg'],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='wzcore',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app.ico'],
)

# Keep all three bundled tools next to the core to avoid extraction on every launch.
for dest in (Path(DISTPATH), Path(SPECPATH) / 'compose-resources' / 'common'):
    for src, relative in ((ffmpeg, 'media/ffmpeg.exe'), (qjs, 'bin/quickjs/qjs.exe'),
                          (Path(SPECPATH) / 'bin/aria2c.exe', 'bin/aria2c.exe')):
        target = dest / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
