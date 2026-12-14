@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/2] 正在打包零 WebView 下载与解析守护引擎 wzcore.exe ...
taskkill /F /IM WZDownloader.exe >nul 2>&1
taskkill /F /IM wzcore.exe >nul 2>&1
taskkill /F /IM aria2c.exe >nul 2>&1
python -m PyInstaller --noconfirm --clean WZCore.spec
if not exist "compose-resources\common" mkdir "compose-resources\common"
copy /Y "dist\wzcore.exe" "compose-resources\common\wzcore.exe" >nul

echo.
echo [2/2] 正在编译打包原生 Jetpack Compose Material 3 Expressive 桌面端...
if exist "C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot\bin\java.exe" (
    set "JAVA_HOME=C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot"
)
cd compose-ui
call gradlew.bat createDistributable
echo.
echo 打包完成！免安装原生程序目录：compose-ui\build\compose\binaries\main\app\WZDownloader\
pause
