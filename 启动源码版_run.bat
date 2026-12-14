@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在启动 WZ下载器 v2.0.0 (Jetpack Compose Material 3 Expressive 源码模式)...
if exist "C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot\bin\java.exe" (
    set "JAVA_HOME=C:\Program Files\Microsoft\jdk-21.0.13.103-hotspot"
)
cd compose-ui
call gradlew.bat run
pause
