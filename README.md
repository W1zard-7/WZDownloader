<div align="center">

<img src="docs/assets/app-icon.png" alt="WZDownloader Icon" width="88" height="88" />

# WZDownloader（WZ下载器）v3.0.0

Windows 多媒体与文件下载器，支持视频解析、批量选集、文件直链与 BT 下载。

**[下载 Windows x64 免安装版](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.0/WZDownloader_v3.0.0_Windows_x64.zip)** · [浏览器扩展](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.0/WZDownloader_Pro_v3.0.0.zip) · [更新说明](docs/RELEASE_NOTES_v3.0.0.md)

[![Release](https://img.shields.io/github/v/release/W1zard-7/WZDownloader?color=636BBD&style=for-the-badge&label=Release)](https://github.com/W1zard-7/WZDownloader/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6?style=for-the-badge&logo=windows)](https://github.com/W1zard-7/WZDownloader/releases)
[![UI](https://img.shields.io/badge/UI-Material%203%20Expressive-1F8E5A?style=for-the-badge&logo=materialdesign)](https://m3.material.io/)
[![Stack](https://img.shields.io/badge/Kotlin-Jetpack%20Compose-7F52FF?style=for-the-badge&logo=kotlin)](https://www.jetbrains.com/compose-multiplatform/)
[![License](https://img.shields.io/badge/License-MIT-C88412?style=for-the-badge)](LICENSE)

[✨ 效果演示](#-效果演示) · [🚀 直接下载](#-直接下载推荐) · [🔥 核心特性](#-核心特性) · [🧩 浏览器扩展](#-配套浏览器扩展) · [🛠️ 源码构建](#️-源码运行与本地构建)

</div>

---

> **免责声明 / Legal Disclaimer**  
> 本项目仅供个人学习、技术研究与本地媒体归档使用。请**仅下载您本人拥有版权或已获得合法授权的内容**，并严格遵守各平台服务条款及所在地法律法规。本项目不含任何收费、广告或 DRM 破解功能；因使用本项目产生的任何版权、合规或其他法律后果均由使用者自行承担，与作者无关。

---

## ✨ 效果演示

### v3.0.0 任务与下载记录

| 只重试失败项，保留暂停任务 | 从下载记录单独补下字幕 |
| --- | --- |
| ![任务列表](docs/assets/v3-tasks.png) | ![下载记录](docs/assets/v3-history.png) |

以上为窄窗口下使用示例数据渲染的界面。

<details>
<summary>查看早期版本的完整界面和操作演示</summary>


<div align="center">

<img src="docs/assets/demo.gif" alt="WZDownloader v2.0.0 Material 3 Expressive Demo" width="840" />

<sub>▲ 原生 Jetpack Compose 硬件加速直绘（0% WebView）：侧边栏弹性形变、5 套 M3 Tonal 动态主题色与深浅色实时切换（<a href="docs/assets/demo.mp4">查看高清 MP4 演示视频</a>）</sub>

</div>

<br />

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/assets/01-home-parse.png" alt="新建下载与画质解析" />
      <br />
      <sub><b>新建下载 & 多画质解析</b>（深色 · 经典靛紫）</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/assets/02-tasks-wavy.png" alt="任务队列与动态波浪进度条" />
      <br />
      <sub><b>任务队列 & 原生波浪进度条</b>（深色 · 翡翠绿 · 100+ MB/s）</sub>
    </td>
  </tr>
  <tr>
    <td align="center" width="50%">
      <img src="docs/assets/03-settings-themes.png" alt="Material 3 动态主题与设置" />
      <br />
      <sub><b>5 套 M3 动态种子色 & 全局配置</b>（深色 · 经典靛紫）</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/assets/04-extension.png" alt="浏览器插件一键置入" />
      <br />
      <sub><b>浏览器插件一键置入引导</b>（浅色 · Google 蓝）</sub>
    </td>
  </tr>
</table>

---

</details>

## 🚀 直接下载（推荐）

从 [v3.0.0 发布页](https://github.com/W1zard-7/WZDownloader/releases/tag/v3.0.0) 下载 Windows x64 免安装包。升级前请退出托盘中的旧版，将完整压缩包解压到新目录，双击 **`WZDownloader.exe`**。已安装扩展的用户请重新加载新版扩展并刷新网页。

浏览器下载自动接管和开机静默启动默认关闭，可在设置中分别开启。

- **开箱即用**：已内置精简 JRE 21 运行时、零 WebView 独立守护内核 `wzcore.exe`、`FFmpeg` 与 `aria2 1.37.0`，并随附 Node.js 与 yt-dlp-ejs，**无需单独安装 Java、Python 或 Node.js**。
- **扩展内置**：配套 **Material 3 Expressive 浏览器扩展 (`WZ下载器 Pro v3.0.0`)** 已随主程序打包，打开软件进入「**浏览器插件**」页即可一键引导安装。
- **完整性校验**：下载后可使用同页附带的 `SHA256SUMS.txt` 校验压缩包哈希值。

---

## v3.0.0 升级提示

新增失败项重试、重复下载提醒、常用目录、磁盘空间检查、补下字幕与封面、组件自检。启动更新提醒合并显示。可直接升级到本版，使用浏览器扩展时请同步重新加载。详见 [v3.0.0 使用说明](docs/RELEASE_NOTES_v3.0.0.md) 与 [验收清单](docs/QA_v3.0.0.md)。

<details>
<summary>查看 2.1 系列迭代记录</summary>

## v2.1.9 升级提示

选集沿用预览的画质和保存位置。大队列批量操作只保存一次，浏览器接管确认桌面端开始传输后才交接。 详见 [v2.1.9 使用说明](docs/RELEASE_NOTES_v2.1.9.md)。

## v2.1.8 升级提示

同名文件自动保留两份，临时文件按任务隔离。修复断流误报完成、选错视频和多次提交。请重新加载配套浏览器扩展。 详见 [v2.1.8 使用说明](docs/RELEASE_NOTES_v2.1.8.md)。

## v2.1.7 升级提示

粘贴 B 站或 YouTube 视频链接后，先选择当前视频的画质。需要选集时，点击视频标题下方的「播放列表」。详见 [v2.1.7 使用说明](docs/RELEASE_NOTES_v2.1.7.md)。

## v2.1.6 升级提示

获取磁力文件清单时显示已连接节点数和等待时间，支持取消和重试。修复 Windows 托盘右键菜单中文显示为方框的问题。旧版菜单最下方一项是「退出程序」。详见 [v2.1.6 使用说明](docs/RELEASE_NOTES_v2.1.6.md)。

## v2.1.5 升级提示

首页和任务列表按最新添加的任务在前显示。YouTube 字幕请求遇到 HTTP 429 时，下载器会保留原画质并跳过本次字幕。剪贴板检测提示移到各页顶部，重复复制同一链接也会提示。详见 [v2.1.5 使用说明](docs/RELEASE_NOTES_v2.1.5.md)。

## v2.1.4 升级提示

「更改目录」和「选择其他文件夹」现在使用 Windows 原生文件夹选择器。下载记录中的打开按钮会按文件类型显示播放、图片或文档图标。详见 [v2.1.4 使用说明](docs/RELEASE_NOTES_v2.1.4.md)。

## v2.1.3 升级提示

每次启动时在后台检查一次 yt-dlp 解析内核，发现新版后可选「下载更新」或「稍后」。在「设置 → 软件与内核更新」中可以独立开关软件和内核的启动检查。详见 [v2.1.3 使用说明](docs/RELEASE_NOTES_v2.1.3.md)。

## v2.1.2 升级提示

「默认下载路径」已移到设置页第一项。解析视频后，点「保存至」可切换「上次下载位置」和「设置默认位置」，重启后仍会沿用所选模式。将单条链接拖进输入框后，可先核对地址，再按回车。底部提示条右侧的「×」可立即关闭提示。详见 [v2.1.2 使用说明](docs/RELEASE_NOTES_v2.1.2.md)。

## v2.1.1 升级提示

已修复 YouTube Shorts 连续滑动后漏识别和竖屏画质选错的问题。请完整更新桌面端，然后重新加载 WZ下载器 Pro 扩展并刷新 YouTube 标签页。详见 [v2.1.1 使用说明](docs/RELEASE_NOTES_v2.1.1.md)。

## v2.1.0 升级提示

**浏览器下载自动接管、开机静默启动默认关闭**，在新版设置页分别进入「链接识别与浏览器接管」和「启动与系统托盘」即可开启。已有内置扩展请在新版桌面端启动后到浏览器扩展管理页重新加载。

本版新增队列限速与完成操作、未完成任务恢复、播放列表和 BT 文件勾选、视频片段截取、改名与转码、拖放导入、文件自动分类和软件更新检查。详见 [v2.1.0 使用说明](docs/RELEASE_NOTES_v2.1.0.md)。

</details>

## 🔥 核心特性

| 维度 | 核心能力 |
| :--- | :--- |
| **🎨 原生 M3 Expressive 视觉** | 基于 **Kotlin + Jetpack Compose Multiplatform Desktop** 与 Skia GPU 硬件加速直绘（**0% WebView、0% React**）；支持 Windows 11 原生 DWM 圆角阴影、无边框可拖拽顶栏、8 方向自由缩放与宽窄屏自适应侧边栏。 |
| **🌊 弹性物理动效与主题** | 采用稳定版 `MaterialExpressiveTheme` + `MotionScheme.expressive()` 物理弹簧动画、原生 **`LinearWavyProgressIndicator` 动态波浪进度条**、按压形态渐变按钮，支持 **深色 / 浅色 / 跟随系统** × **5 套 M3 Tonal 种子色**（经典靛紫 / Google 蓝 / 翡翠绿 / 琥珀橙 / 樱花粉）。 |
| **⚡ 直链 / 磁力 / BT 引擎 (`aria2`)** | 粘贴 `.glb`/`.obj`/`.svg`/`.zip`/`.7z`/`.exe`/`.iso`/`.pdf` 等任意文件直链回车直下（最高 **16 线程**，自动保留原文件名）；原生支持 `magnet:?` 磁力链接、`.torrent` 种子与 `thunder://` 等专用链解码，内置公共 BT Tracker 一键在线同步与下载完自动停止做种。 |
| **🎬 全网流媒体与无损原图 (`yt-dlp`)** | 支持 **B站**（1080P/4K DASH 与动态图集无损原图，自动切 UPOS 高速镜像防断流）、**YouTube**、**X (Twitter)**、**Instagram**（贴文/Reels/快拍/多图 + 内置全屏高清预览灯箱）、**抖音**（无水印视频与图集）；支持 MP3/M4A/FLAC 提取、SRT/内嵌字幕、封面与元数据写入、浏览器 Cookie 导入及 `yt-dlp` 在线热更新。 |
| **🛡️ 稳定轻量架构** | 守护内核 `wzcore.exe` 内置 `--parent-pid` Win32 进程看门狗，主界面退出或异常终止时自动清理后台进程与 `aria2c`，零残留；支持系统托盘后台静默下载、剪贴板自动监测与多行混合批量导入。 |

---

## 🧩 配套浏览器扩展

内置 **WZ下载器 Pro (`v3.0.0`)** Chromium Manifest V3 扩展与免开发者模式油猴脚本：

- **同款 Material 3 Expressive 视觉**：弹窗采用原生零框架 M3 Expressive 设计（形变按钮、SVG 动态波浪进度条、M3 开关），并与桌面端 **双向实时同步深浅色与 5 套动态主题色**。
- **网页右键一键直下**：在任意网页的文件链接、图片或选中磁力/迅雷文本上右键点击 **`⚡ 使用 WZ下载器 下载`** 即可直接推送下载。
- **跨端自动唤醒**：即使桌面端尚未打开，点击插件内「桌面端合并下载」「发送到桌面端」或右键下载，均可通过 `wzdownloader://` 协议自动唤醒桌面端接力执行。

---

## 📁 目录结构

```text
WZDownloader/
├── compose-ui/              # 原生 Kotlin + Jetpack Compose Desktop (M3 Expressive) 前端工程
│   ├── build.gradle.kts
│   ├── settings.gradle.kts
│   └── src/main/kotlin/com/w1zard/wzdownloader/
│       ├── Main.kt          # 无边框窗口、8 方向缩放、系统托盘与响应式导航框架
│       ├── api/             # 本地守护引擎通信客户端与序列化模型
│       ├── theme/           # MaterialExpressiveTheme、MotionScheme 与 5 套 M3 动态色阶
│       ├── viewmodel/       # 状态轮询与全局交互调度 ViewModel
│       ├── window/          # JNA Win32 单实例锁、DWM 圆角、协议注册与原生文件对话框
│       └── ui/              # Expressive 波浪进度条/形变按钮组件与 6 大功能页面
├── core_daemon.py           # 零 WebView 后台下载与解析守护内核 (yt-dlp + aria2 调度)
├── transfer_files.py        # 任务临时目录、断点校验、同名保护和成品保存
├── transfer_plan.py         # 重复匹配、批量预设和磁盘容量估算
├── transfer_handoff.py      # 处理浏览器接管的试传和确认
├── transfer_options.py      # 目录分类、剪辑、转码和下载选项
├── media_lists.py           # 播放列表、BT 选文件和种子缓存
├── history_extras.py        # 单独保存字幕与封面
├── component_check.py       # 本地组件自检与版本信息
├── tests/                   # 内核、扩展与打包回归
├── bin/
│   ├── aria2c.exe           # 内置 aria2 1.37.0 (x64) 多线程与 BT/磁力引擎
│   └── COPYING.aria2.txt    # aria2 GPL-2.0 许可证文本
├── extension/               # Material 3 Expressive 浏览器扩展 (Manifest V3) 与油猴脚本
├── docs/assets/             # README 高清界面截图与交互演示视频/动图
├── WZCore.spec              # PyInstaller 守护内核打包配置
├── app.ico                  # 应用与托盘图标
├── requirements.txt         # Python 守护内核依赖
├── 启动源码版_run.bat        # 源码直接运行脚本
├── 打包构建_build.bat        # 一键构建 wzcore + Compose 原生桌面程序
├── LICENSE                  # MIT 开源协议
└── .gitignore
```

---

## 🛠️ 源码运行与本地构建

开发环境需要 **Windows 10 / 11**、**JDK 21**、**Python 3.10+** 与 **Node.js 22+**（官方 Windows 发行版，保留 node.exe 同目录的 LICENSE 文件）：

```powershell
# 1. 安装守护内核依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests

# 2. 打包 Python 内核与桌面端。修改 Python 后需重新构建以替换旧内核
.\打包构建_build.bat
# 输出目录：compose-ui\build\compose\binaries\main\app\WZDownloader\
```

---

## 回归检查

构建前可依次运行内核、浏览器扩展与离屏桌面检查。完成构建后可用临时配置验证打包内核。命令、测试样本和验证范围见 [v3.0.0 验收记录](docs/QA_v3.0.0.md#本机复查)。

## YouTube 下载排查

「设置 → 软件与内核更新」显示 yt-dlp、EJS 和 JavaScript 运行环境。旧版的单独内核更新无法补齐这些组件，首次升级需完整解压新版。后续内核更新会同时校验匹配的 EJS，停止活动下载后重载生效。

YouTube 媒体地址返回 403 时，程序从原视频页重新解析一次，尝试继续未完成的下载。如果仍然失败，请在同一网络下检查原视频的播放权限，保留任务和临时文件。反馈问题时只需提供公开视频页面、应用与内核版本、画质和错误提示。请勿附带 Cookie、账号凭据或包含临时签名的媒体地址。

## 📜 开源协议与第三方组件致谢

本项目自身源码采用 **[MIT License](LICENSE)** 开源（Author: **[W1zard](https://github.com/W1zard-7)**）。

本项目集成并使用以下优秀开源组件：
- **[Jetpack Compose Multiplatform & Material 3](https://github.com/JetBrains/compose-multiplatform)** — Apache-2.0
- **[Kotlin & Kotlinx Serialization / Coroutines](https://kotlinlang.org/)** — Apache-2.0
- **[Java Native Access (JNA)](https://github.com/java-native-access/jna)** — Apache-2.0 / LGPL-2.1+
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)**、**[yt-dlp-ejs](https://github.com/yt-dlp/ejs)** — Unlicense
- **[Node.js](https://nodejs.org/)** — MIT 及其随附第三方许可
- **[aria2](https://github.com/aria2/aria2)** — GPL-2.0-or-later（独立子进程 JSON-RPC 调用；随附许可证见 [`bin/COPYING.aria2.txt`](bin/COPYING.aria2.txt)）
- **[FFmpeg](https://ffmpeg.org/)** — LGPL v2.1+ / GPL v2+（经 `imageio-ffmpeg` 提供）

<div align="center">
<br />
如果觉得好用，欢迎点一个 ⭐ <b>Star</b> 支持一下！
</div>
