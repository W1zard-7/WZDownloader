# WZ 下载器 v3.0.1

Windows 10 / 11 x64 · 免安装版 · 2026 年 12 月 22 日

**[下载 Windows 完整包](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_v3.0.1_Windows_x64.zip)** · [查看演示](https://github.com/W1zard-7/WZDownloader/blob/v3.0.1/docs/assets/demo.mp4) · [下载文件与 SHA-256 校验值](https://github.com/W1zard-7/WZDownloader/releases/tag/v3.0.1)

## 更新方式

- **软件升级用完整包。** 在「关于 → 检查更新」发现新版后，点「下载完整包」。软件启动时仍可检查版本，确认后才将完整包加入下载任务。每次升级都需要下载整个 ZIP。
- **yt-dlp 仍能单独更新。** 在「设置 → 软件与内核更新」可开启内核启动检查，也可以手动检查。更新时会同时校验配套的 EJS。只更新解析内核时无需下载桌面端。
- **FFmpeg、aria2 和 QuickJS-NG 随软件升级。** 这三个工具继续内置，保留完整 FFmpeg。移除「管理工具」和按组件升级入口，旧版本额外安装的工具不会覆盖新版随包文件。「关于 → 一键自检」仍能查看运行环境。

## 安装或从 v3.0.0 升级

1. 只需下载 `WZDownloader_v3.0.1_Windows_x64.zip`。它包含运行环境和浏览器扩展。只需要浏览器端时可另选 [Pro 扩展](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_Pro_v3.0.1.zip) 或 [油猴脚本](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/wzdownloader.user.js)。
2. 暂停任务，从系统托盘退出旧版。将 ZIP 完整解压到新目录，保留 `app` 和 `runtime` 文件夹，运行 `WZDownloader.exe`。原有设置、下载记录和未完成任务会沿用。
3. 如有快捷方式，请将它指向新版。若已启用开机启动，可在新版关闭后再开启。已安装浏览器扩展的用户可重新加载并刷新网页。

浏览器自动接管和开机静默启动在首次安装时默认关闭。
