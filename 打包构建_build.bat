@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在打包构建单文件 WZDownloader.exe ...
taskkill /F /IM WZDownloader.exe >nul 2>&1
python -m PyInstaller --noconfirm --clean WZDownloader.spec
echo.
echo 打包完成！输出文件：dist\WZDownloader.exe
pause
