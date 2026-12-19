@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/2] 正在打包零 WebView 下载与解析守护引擎 wzcore.exe ...
setlocal
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m PyInstaller --noconfirm --clean WZCore.spec || exit /b 1
if not exist "compose-resources\common" mkdir "compose-resources\common"
copy /Y "dist\wzcore.exe" "compose-resources\common\wzcore.exe" >nul || exit /b 1

echo.
echo [2/2] 正在编译打包原生 Jetpack Compose Material 3 Expressive 桌面端...
if exist "C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot\bin\java.exe" (
    set "JAVA_HOME=C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot"
)
cd compose-ui
call gradlew.bat createDistributable || exit /b 1
fc /b "..\dist\wzcore.exe" "build\compose\binaries\main\app\WZDownloader\app\resources\wzcore.exe" >nul
if errorlevel 1 (
    echo 构建失败，发行目录中的下载内核和本次构建不一致。
    exit /b 1
)
echo.
echo 打包完成！免安装原生程序目录：compose-ui\build\compose\binaries\main\app\WZDownloader\
pause
