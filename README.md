<div align="center">

<img src="docs/assets/app-icon.png" alt="WZDownloader Icon" width="88" height="88" />

# WZDownloader（WZ下载器）

**Google Material 3 Expressive 原生桌面端 · `yt-dlp` + `aria2` 双引擎全能下载工具**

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

## 🚀 直接下载（推荐）

前往 **[GitHub Releases](https://github.com/W1zard-7/WZDownloader/releases)** 下载免安装绿色压缩包 `WZDownloader_v2.0.0_Windows_x64.zip`，解压后双击 **`WZDownloader.exe`** 即可直接使用：

- **开箱即用**：已内置精简 JRE 21 运行时、零 WebView 独立守护内核 `wzcore.exe`、`FFmpeg` 与 `aria2 1.37.0`，**无需安装 Java 或 Python**。
- **扩展内置**：配套 **Material 3 Expressive 浏览器扩展 (`WZ下载器 Pro v2.0.0`)** 已随主程序打包，打开软件进入「**浏览器插件**」页即可一键引导安装。
- **完整性校验**：下载后可使用同页附带的 `SHA256SUMS.txt` 校验压缩包哈希值。

---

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

内置 **WZ下载器 Pro (`v2.0.0`)** Chromium Manifest V3 扩展与免开发者模式油猴脚本：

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

开发环境需要 **Windows 10 / 11**、**JDK 21+** 与 **Python 3.10+**：

```powershell
# 1. 安装守护内核依赖
pip install -r requirements.txt

# 2. 源码直接运行调试（或双击 启动源码版_run.bat）
cd compose-ui
.\gradlew.bat run

# 3. 完整打包免安装绿色版（或双击 打包构建_build.bat）
# 输出目录：compose-ui\build\compose\binaries\main\app\WZDownloader\
```

---

## 📜 开源协议与第三方组件致谢

本项目自身源码采用 **[MIT License](LICENSE)** 开源（Author: **[W1zard](https://github.com/W1zard-7)**）。

本项目集成并使用以下优秀开源组件：
- **[Jetpack Compose Multiplatform & Material 3](https://github.com/JetBrains/compose-multiplatform)** — Apache-2.0
- **[Kotlin & Kotlinx Serialization / Coroutines](https://kotlinlang.org/)** — Apache-2.0
- **[Java Native Access (JNA)](https://github.com/java-native-access/jna)** — Apache-2.0 / LGPL-2.1+
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)** — Unlicense
- **[aria2](https://github.com/aria2/aria2)** — GPL-2.0-or-later（独立子进程 JSON-RPC 调用；随附许可证见 [`bin/COPYING.aria2.txt`](bin/COPYING.aria2.txt)）
- **[FFmpeg](https://ffmpeg.org/)** — LGPL v2.1+ / GPL v2+（经 `imageio-ffmpeg` 提供）

<div align="center">
<br />
如果觉得好用，欢迎点一个 ⭐ <b>Star</b> 支持一下！
</div>
