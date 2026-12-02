@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 WZ下载器 (WZDownloader) 源码调试模式...
python app.py
pause
