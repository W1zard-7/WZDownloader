# -*- mode: python ; coding: utf-8 -*-
import shutil
import subprocess
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules, copy_metadata
from yt_dlp_ejs import version as ejs_version
from yt_dlp_ejs.yt import solver
from yt_dlp.extractor.youtube.jsc._builtin.vendor._info import VERSION

if VERSION != ejs_version or not solver.core() or not solver.lib():
    raise SystemExit('Install matching yt-dlp and yt-dlp-ejs from requirements.txt')
node_path = shutil.which('node.exe')
if not node_path or int(subprocess.check_output([node_path, '-p', 'process.versions.node.split(".")[0]'])) < 22:
    raise SystemExit('Node.js 22+ is required to build the Windows package')
node = Path(node_path).resolve()
license_file = node.with_name('LICENSE')
if not license_file.is_file():
    raise SystemExit('Use the official Windows Node.js distribution with its LICENSE file')

datas = [('extension', 'extension'), ('bin', 'bin'), ('app.ico', '.')]
hiddenimports = []
datas += collect_data_files('imageio_ffmpeg')
datas += [(str(node), 'node'), (str(license_file), 'node')]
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
    excludes=['webview', 'clr', 'pythonnet', 'tkinter'],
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
