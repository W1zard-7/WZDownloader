# WZDownloader（WZ下载器）

基于 `pywebview`（Edge WebView2）与 `yt-dlp` 构建的 Windows 桌面端多媒体下载与归档工具，内置 Chromium Manifest V3 浏览器扩展与免开发者模式油猴脚本。

> **免责声明 / Legal Disclaimer**  
> 本项目仅供个人学习、技术研究与本地媒体归档使用。请**仅下载您本人拥有版权或已获得合法授权的内容**，并严格遵守各平台服务条款及所在地法律法规。本项目不含任何收费、广告或 DRM 破解功能；因使用本项目产生的任何版权、合规或其他法律后果均由使用者自行承担，与作者无关。

---

## 直接下载（推荐）

前往 [GitHub Releases](https://github.com/W1zard-7/WZDownloader/releases) 下载单文件免安装版 `WZDownloader_v1.0.0_Windows_x64.exe`（双击即用，无需安装 Python 或额外依赖）。

- 配套浏览器扩展已内置于主程序中：打开软件进入「**浏览器插件**」页即可一键引导拖入 Edge / Chrome 安装（支持桌面端关闭时通过 `wzdownloader://` 协议自动唤醒接力下载）。
- 建议下载后使用同页提供的 `SHA256SUMS.txt` 校验文件完整性。

---

## 主要特性

- **多平台媒体解析与下载**：支持基于 `yt-dlp` 的通用站点及 B站（视频 1080P/4K DASH 与动态图集无损原图，自动切换官方高速 UPOS 镜像规避 PCDN 断流）、YouTube、X (Twitter)、Instagram（贴文 / Reels / 快拍 / 多图）、抖音等页面的视频、多图与音频下载。
- **窗口自由缩放与自适应排版**：无边框原生窗口支持 8 方向自由拖拽缩放、高 DPI 适配、记忆窗口尺寸与位置，界面在宽屏 / 中等 / 窄屏下自动重排，下载进度增量平滑更新无闪烁。
- **批量导入与队列调度**：支持多行链接或 `.txt` 文件批量导入、自动建文件夹按 `P1~PN` 打包、并发数可设 `1~5` 或 `不限`、支持暂停 / 继续 / 取消 / 断点续传。
- **字幕、封面与音频进阶**：可选独立 SRT 字幕或内嵌软字幕、同时保存高清封面、支持 MP3 (320k) / M4A / FLAC 音频提取并自动写入标题/作者/封面元数据，支持 4 种文件命名模板。
- **账号 Cookie 与智能代理**：支持读取本机浏览器 Cookie（Edge / Chrome / Firefox）或导入 `cookies.txt`；内置国内直连、海外自动走系统代理与自定义代理。
- **系统托盘、桌面通知与剪贴板监测**：支持单实例防多开、可选关闭最小化到托盘后台下载、任务完成发送 Windows 通知、可选剪贴板链接自动监测提示。
- **解析内核独立热更新**：支持在设置页一键从 PyPI 拉取并校验最新 `yt-dlp` 纯 Python wheel 至本地数据目录，网站改版时无需重新编译主程序即可更新内核，也支持一键还原内置版本。
- **配套浏览器扩展 / 油猴脚本**：内置 Manifest V3 扩展及免开发者模式油猴脚本，可与桌面端双向联动（支持 1080P/4K 音画合并与自动唤醒桌面端）。

---

## 目录结构

```text
WZDownloader/
├── app.py                   # 桌面端主程序（pywebview + 本地桥接 + yt-dlp 调度）
├── ui/
│   └── index.html           # 自适应桌面端界面
├── extension/               # 内置浏览器扩展 (Manifest V3) 与油猴脚本
│   ├── manifest.json
│   ├── background.js
│   ├── content.js
│   ├── page_hook.js
│   ├── popup.html
│   ├── popup.js
│   ├── wzdownloader.user.js
│   └── icons/
├── app.ico                  # 应用与托盘图标
├── requirements.txt         # Python 依赖
├── WZDownloader.spec        # PyInstaller 单文件打包配置
├── 启动源码版_run.bat        # 源码直接运行脚本
├── 打包构建_build.bat        # 一键构建单文件 WZDownloader.exe
├── LICENSE                  # MIT 开源协议
└── .gitignore
```

---

## 源码运行与自行构建

需要 **Windows 10 / 11** 与 **Python 3.10+**（系统需已安装 Microsoft Edge WebView2 Runtime）：

```bash
pip install -r requirements.txt
python app.py
```

或直接双击 `启动源码版_run.bat`。

### 本地构建单文件 exe

```bash
pip install pyinstaller
python -m PyInstaller --noconfirm --clean WZDownloader.spec
```

构建完成后输出文件位于 `dist\WZDownloader.exe`。数据与配置独立保存于 `%APPDATA%\WZDownloader\`。

---

## 开源协议与第三方组件致谢

本项目源码采用 [MIT License](LICENSE) 开源（Author: **W1zard**）。

本项目使用以下第三方开源组件：
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** — Unlicense
- **[pywebview](https://github.com/r0x0r/pywebview)** — BSD-3-Clause
- **[imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)** — BSD-2-Clause
- **[FFmpeg](https://ffmpeg.org/)** — LGPL v2.1+ / GPL v2+（通过 `imageio-ffmpeg` 提供；若您分发包含预编译 FFmpeg 二进制的可执行文件，请务必遵守对应构建版本的 FFmpeg 许可证及源码提供义务，FFmpeg 官方源码见 <https://ffmpeg.org/download.html>）
