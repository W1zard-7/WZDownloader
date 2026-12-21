@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo [1/3] 正在打包零 WebView 下载与解析守护引擎 wzcore.exe ...
setlocal
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" tools\prepare_quickjs.py || exit /b 1
"%PY%" -m PyInstaller --noconfirm --clean WZCore.spec || exit /b 1
if not exist "compose-resources\common" mkdir "compose-resources\common"
copy /Y "dist\wzcore.exe" "compose-resources\common\wzcore.exe" >nul || exit /b 1

echo.
echo [2/3] 正在编译打包原生 Jetpack Compose Material 3 Expressive 桌面端...
if exist "C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot\bin\java.exe" (
    set "JAVA_HOME=C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot"
)
cd compose-ui
call gradlew.bat createDistributable || exit /b 1
cd ..
echo.
echo [3/3] 正在校验组件并生成 Windows 免安装包和浏览器扩展...
"%PY%" tools\package_windows.py %* || exit /b 1
echo.
echo 打包完成！压缩包和校验文件位于 dist 目录。
pause
