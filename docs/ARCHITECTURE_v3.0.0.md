# WZDownloader v3.0.0 架构与打包

> 本页记录 v3.0.0 当时的实现。自 [v3.0.1](RELEASE_NOTES_v3.0.1.md) 起，软件升级使用完整包，yt-dlp 与 EJS 仍支持独立更新。旧版组件包已停止分发。

## 服务边界

桌面层沿用 Kotlin、Compose Desktop 和 Java 21。浏览器扩展和桌面程序使用同一套本机 HTTP 接口。程序仍由桌面进程管理一个 Python 下载内核，按任务需要调用 aria2、FFmpeg 和脚本运行环境。此次拆分没有增加常驻服务。

| 职责 | 主要文件 |
| --- | --- |
| 进程启动、旧数据迁移、共享状态、进程退出 | [core_daemon.py](../core_daemon.py)、[config.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/config.py) |
| 本地接口、浏览器安装、剪贴板 | [api_server.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/api_server.py)、[browser.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/browser.py)、[clipboard.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/clipboard.py) |
| 链接归类、预览和站点适配 | [links.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/links.py)、[resolver.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/resolver.py)、[douyin.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/douyin.py)、[social.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/social.py) |
| 队列、批量导入、任务执行和历史写入 | [queue.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/queue.py)、[worker.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/worker.py)、[history.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/history.py) |
| 媒体、文件直链和 BT | [media_transfer.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/media_transfer.py)、[aria_engine.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/aria_engine.py)、[aria_transfer.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/aria_transfer.py) |
| 工具选择和单独更新 | [runtime_components.py](../runtime_components.py)、[tool_store.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/tool_store.py)、[core_update.py](../core_update.py) |
| 整版更新、校验和离线升级 | [release_update.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/release_update.py)、[release_files.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/release_files.py)、[offline_update.py](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/offline_update.py) |

Manager 通过组合多个职能类保留现有方法，统一持有任务、锁、设置和历史记录。队列按原顺序调度，下载完成后由工作线程统一校验、发布文件并保存历史。各模块共享这一份状态，避免分别启动新的队列或下载进程。更换 yt-dlp 与 EJS 的加载顺序时，需要先选定可用版本，再导入依赖它们的传输和接口模块。

## Java 运行环境

[Gradle 配置](../compose-ui/build.gradle.kts)使用 JDK 21。根据 jdeps 对发行 JAR 的分析保留桌面、日志、HTTP 客户端、协程与加密提供程序，移除未使用的管理、命名和 SQL 模块及其专属依赖。jlink 使用常量字符串共享。此设置使用 Compose 1.13.0 的内部构建选项，升级 Compose 或 JDK 时需复核。界面扩展图标继续根据编译后的类引用自动收集。

## 组件和更新

1. **整版更新**。下载器读取固定项目的 GitHub 正式发布信息。桌面端仅传入操作和版本，下载地址由内核确定。增量检查先核对发布资产的 SHA-256 摘要和清单，再比较本机文件。没有可用清单时保留完整包入口。
2. **按组件下载**。桌面程序、界面依赖、Java、下载内核与扩展、aria2、QuickJS-NG、完整版 FFmpeg 分为七组。任一文件变化时下载对应组件包。未变化的组从旧目录复制，独立更新过的工具如与目标文件一致也会复用。新目录在同一磁盘上组装，校验完成后整体改名。程序不会覆盖已存在的目标目录，也不会自动执行新版。
3. **单独更新工具**。仅允许清单中明确声明接口版本 1、完整版本、固定文件列表和更高版本号的 aria2、QuickJS-NG 与 FFmpeg。工具按摘要存入当前程序的 app/resources/tool-updates 目录，校验完成后原子切换下次启动使用的配置。现有进程继续使用启动时选定的版本。恢复随包版本会移除选择标记，缓存保留。yt-dlp 与 EJS 仍通过原有流程配套更新。
4. **离线增量**。升级包包含目标内核的同一份可执行文件 WZUpgrade.exe、清单、基础版本号及其他变化文件。升级程序对照指定旧版逐文件组装新版。它不启动下载服务，也不读取用户下载历史。离线包请先和可信发布页上的校验值核对。

客户端对比 [GitHub 发布资产 API](https://docs.github.com/en/rest/releases/assets) 提供的摘要，再逐文件核对 SHA-256。该机制依赖项目发布账号和 HTTPS 的可信性。离线包没有额外的代码签名。

## 构建和发布文件

在 Windows x64 项目目录中使用准备好的 Python 虚拟环境和 JDK 21。

~~~powershell
.\打包构建_build.bat
# 可选，使用本地 v2.1.9 构建测试离线升级
.\.venv\Scripts\python.exe tools\package_windows.py --previous 2.1.9
~~~

该示例需要将本地旧版完整解压到 dist/WZDownloader_v2.1.9。v3.0.0 首次采用独立工具目录，公开发行提供完整包。构建器仅对照目标发行文件列表，不会把旧目录中额外的私人文件打入升级包。

- 面向用户的 Windows 完整包、独立扩展包、可选离线增量包及各自的校验文件位于 dist。
- 发布增量更新时，将 dist/components/v3.0.0 下的 WZ-v3.0.0-components.json 和七个组件 ZIP 与完整包放在同一个 v3.0.0 正式 Release 中。各 ZIP 保持原文件名，无需用户手工解压组件包。
- 发布后续版本前，核对 [工具版本表](https://github.com/W1zard-7/WZDownloader/blob/v3.0.0/engine/tool_store.py)、FFmpeg 和 QuickJS-NG 的构建摘要与实际二进制。仅在独立工具兼容现有调用方式且完成验证时，才沿用相同的接口版本。
- 完整包升级和增量升级都会保留原目录。两套程序共享用户设置和下载历史，请先退出旧版再启动新版。
