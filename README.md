<div align="center">

<img src="docs/assets/app-icon.png" alt="WZ 下载器" width="80" height="80" />

# WZDownloader · WZ 下载器 v3.0.1

Windows 多媒体与文件下载器，支持 4K 视频、播放列表、直链和 BT 选文件。

**[下载 Windows x64 免安装版 · 126.48 MiB](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_v3.0.1_Windows_x64.zip)**　·　[更新说明](docs/RELEASE_NOTES_v3.0.1.md)　·　[全部下载文件](https://github.com/W1zard-7/WZDownloader/releases/tag/v3.0.1)

[![Release](https://img.shields.io/github/v/release/W1zard-7/WZDownloader?color=636BBD&style=flat-square&label=Release)](https://github.com/W1zard-7/WZDownloader/releases/latest)
[![Platform](https://img.shields.io/badge/Windows-10%20%2F%2011%20x64-0078D6?style=flat-square)](https://github.com/W1zard-7/WZDownloader/releases)
[![Stack](https://img.shields.io/badge/Kotlin-Compose%20Desktop-7F52FF?style=flat-square)](https://www.jetbrains.com/compose-multiplatform/)
[![License](https://img.shields.io/badge/License-MIT-1F8E5A?style=flat-square)](LICENSE)

<a href="https://raw.githubusercontent.com/W1zard-7/WZDownloader/v3.0.1/docs/assets/demo.mp4"><img src="docs/assets/demo.gif" width="864" alt="WZ 下载器 v3.0.1 演示，选择 4K 画质、查看队列、搜索记录、切换主题并运行一键自检" /></a>

[查看高清演示 · 22 秒](docs/assets/demo.mp4)　·　[下载 MP4](https://raw.githubusercontent.com/W1zard-7/WZDownloader/v3.0.1/docs/assets/demo.mp4)　·　[界面截图](#界面截图)　·　[本地构建](#本地构建)

</div>

## 安装与升级

1. 下载 [Windows 完整包](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_v3.0.1_Windows_x64.zip)。只需这一个 ZIP，里面已包含 Java、下载内核、浏览器扩展和完整 FFmpeg。
2. 升级前先暂停任务，在系统托盘退出旧版。将 ZIP **完整解压到新目录**，保留 `app` 和 `runtime` 文件夹，双击 `WZDownloader.exe`。设置、下载记录和未完成任务会沿用。
3. 如有快捷方式，请更新启动路径。使用浏览器扩展时，请重新加载扩展并刷新网页。开机静默启动和浏览器自动接管默认关闭。

<details>
<summary>校验 Windows 完整包</summary>

在下载目录打开 PowerShell，运行 `Get-FileHash .\WZDownloader_v3.0.1_Windows_x64.zip -Algorithm SHA256`，结果应与下方一致。

```text
90e4bc59f1a91980626f60c84c8e368c7514ca3fa0f8fbf76275c78092c51143
```

</details>

## v3.0.1 更新方式

| 更新内容 | 怎么更新 |
| --- | --- |
| Windows 软件 | 打开「关于 → 检查更新」，点「下载完整包」加入任务列表。以后每次升级都下载完整 ZIP，下载完成后手动解压运行。 |
| yt-dlp 解析内核 | 在「设置 → 软件与内核更新」中单独检查或更新。自动匹配 EJS，无需重新下载软件。 |
| FFmpeg、aria2、QuickJS-NG | 随完整包一起更新。已移除「管理工具」入口，可在「关于 → 一键自检」查看版本。 |

软件和解析内核的启动检查可分别开关，发现新版后由你决定是否下载。

## 常用操作

| 你想做什么 | 在哪里操作 |
| --- | --- |
| 选择当前视频或整套节目 | 粘贴链接先预览当前视频。需要多集时点「播放列表」，按标题、序号或范围勾选，沿用所选画质和目录。 |
| 在几个下载目录间切换 | 点「保存至」切换默认目录、上次位置或已固定的常用目录。提交前能看到磁盘余量和预估占用。 |
| 找回失败和暂停的任务 | 新任务排在顶部。「只重试失败项」保留手动暂停的任务。重启后可继续未完成的任务。 |
| 保护已有文件 | 提交前提醒重复任务，遇到同名文件自动编号。下载记录支持补下字幕、保存封面和定位转码前的原片。 |
| 诊断下载问题 | 打开「关于 → 一键自检」检查本地组件。可复制诊断摘要，里面仅含版本和状态。 |

### 体积与架构

- Windows 完整包从最初的 **200.92 MiB 降至 126.48 MiB**，缩小约 **37%**。保留完整 FFmpeg 9.0.2，内核启动时无需反复解压。
- Java 21 只打包桌面所需模块和用到的扩展图标。YouTube 解析自带 QuickJS-NG，也可使用已安装的 Node.js 22+。
- 下载内核分为解析、调度、传输、记录与更新模块。桌面软件更新只检查正式发布的 Windows 完整包。

[查看本版测试结果](docs/QA_v3.0.1.md) · [了解安装与升级](docs/RELEASE_NOTES_v3.0.1.md)

## 界面截图

以下截图和演示视频使用 v3.0.1 的实际界面组件与示例数据。任务、进度和速度仅用于展示。点击图片可查看大图。

| 选择 4K 画质和保存位置 | 实时查看下载、合并与排队 |
| --- | --- |
| [![画质与保存位置](docs/assets/01-home-parse.png)](docs/assets/01-home-parse.png) | [![任务进度](docs/assets/02-tasks-wavy.png)](docs/assets/02-tasks-wavy.png) |
| **只重试失败的任务** | **搜索记录与打开本地文件** |
| [![失败项重试](docs/assets/v3-tasks.png)](docs/assets/v3-tasks.png) | [![下载历史](docs/assets/v3-history.png)](docs/assets/v3-history.png) |
| **管理下载路径和并发数** | **安装浏览器扩展** |
| [![文件管理和下载队列](docs/assets/v3-path.png)](docs/assets/v3-path.png) | [![浏览器插件](docs/assets/04-extension.png)](docs/assets/04-extension.png) |
| **切换主题和启动检查** | **一键自检与诊断摘要** |
| [![外观和更新设置](docs/assets/03-settings-themes.png)](docs/assets/03-settings-themes.png) | [![检查本地运行环境](docs/assets/v3-tools.png)](docs/assets/v3-tools.png) |

## 支持的下载方式

- **视频与图片**　B 站、YouTube（含 Shorts）、抖音、X、Instagram。支持音视频分轨合并、片段截取、转码、MP3 / M4A / FLAC 导出、字幕和封面。画质与可用格式取决于来源和账号权限。
- **直链与种子**　支持 HTTP / HTTPS 文件、磁力链接、BT 种子和迅雷链接。可勾选 BT 文件，更新公共 Tracker，查看磁力连接进度或取消等待。
- **批量与队列**　支持多行粘贴、拖放链接、TXT 导入、下载限速、自动分类和完成通知。剪贴板监测可单独开启。
- **浏览器扩展**　支持 Chromium 系浏览器的视频识别、右键发送和桌面端唤醒。使用自动接管时，桌面端收到数据才确认交接。

请仅下载本人拥有版权或获准保存的内容，遵守平台服务条款及适用法律。反馈故障时请勿附带账号凭据和临时签名链接。

## 浏览器扩展

完整版内置 WZ 下载器 Pro v3.0.1。进入「浏览器插件 → 打开插件目录」，在 Edge 或 Chrome 的扩展管理页开启开发人员模式，选择「加载解压缩的扩展」，再选择插件目录。若使用独立 ZIP，请先完整解压。

[单独下载扩展](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/WZDownloader_Pro_v3.0.1.zip) · [油猴脚本](https://github.com/W1zard-7/WZDownloader/releases/download/v3.0.1/wzdownloader.user.js)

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
├── core_daemon.py           # 服务入口、共享状态、配置迁移、启动和退出
├── engine/                  # 任务和更新模块
│   ├── api_server.py        # 桌面与浏览器请求
│   ├── resolver.py           # 媒体解析和站点适配
│   ├── queue.py              # 排队、并发、批量任务
│   ├── worker.py             # 下载执行、文件发布和历史保存
│   └── release_update.py     # 正式版检查与 Windows 完整包选择
├── core_update.py           # yt-dlp 与配套 EJS 的独立更新
├── transfer_files.py        # 任务临时目录、断点校验、同名保护和成品保存
├── transfer_plan.py         # 重复匹配、批量预设和磁盘容量估算
├── transfer_handoff.py      # 处理浏览器接管的试传和确认
├── transfer_options.py      # 目录分类、剪辑、转码和下载选项
├── media_lists.py           # 播放列表、BT 选文件和种子缓存
├── history_extras.py        # 单独保存字幕与封面
├── component_check.py       # 本地组件自检与版本信息
├── runtime_components.py    # 解析环境探测和 FFmpeg 路径
├── tools/                   # 校验 QuickJS-NG、生成并验证 ZIP
├── tests/                   # 内核、扩展与打包回归
├── bin/
│   ├── quickjs/             # QuickJS-NG 许可和已校验的本地构建缓存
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

## 本地构建

开发环境需要 **Windows 10 / 11 x64**、**JDK 21** 与 **Python 3.11+**。首次构建时从 QuickJS-NG 官方仓库下载固定版本，校验 SHA-256 后缓存到 bin/quickjs。已缓存时可离线复用。运行浏览器扩展单元测试另需 Node.js 22+。

```powershell
# 1. 安装守护内核依赖
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe tools\prepare_quickjs.py
.\.venv\Scripts\python.exe -m unittest discover -s tests

# 2. 打包 Python 内核与桌面端。修改 Python 后需重新构建以替换旧内核
.\打包构建_build.bat
# dist 目录含Windows 完整包、独立扩展和本地校验文件
```

---

## 回归检查

构建前可依次运行内核、浏览器扩展与离屏桌面检查。完成构建后可用临时配置验证打包内核。命令、测试样本和验证范围见 [v3.0.1 验收记录](docs/QA_v3.0.1.md#本机复查)。

## YouTube 下载排查

「设置 → 软件与内核更新」显示 yt-dlp、EJS 和 JavaScript 运行环境。旧版的单独内核更新无法补齐这些组件，首次升级需完整解压新版。后续内核更新会同时校验匹配的 EJS，停止活动下载后重载生效。

程序在 Windows 的 Program Files 和当前用户的本地 Programs 目录下检测 nodejs/node.exe。若已安装可用的 Node.js 22+，默认优先使用它以缩短解析等待时间。可在「设置 → 软件与内核更新」关闭「优先使用本机 Node.js 解析 YouTube」，改用内置 QuickJS-NG。两者都可用时，脚本执行失败会自动切换一次。未安装 Node.js 也能直接使用内置环境。

YouTube 媒体地址返回 403 时，程序从原视频页重新解析一次，尝试继续未完成的下载。如果仍然失败，请在同一网络下检查原视频的播放权限，保留任务和临时文件。反馈问题时只需提供公开视频页面、应用与内核版本、画质和错误提示。请勿附带 Cookie、账号凭据或包含临时签名的媒体地址。

## 📜 开源协议与第三方组件致谢

本项目自身源码采用 **[MIT License](LICENSE)** 开源（Author: **[W1zard](https://github.com/W1zard-7)**）。

本项目集成并使用以下优秀开源组件：
- **[Jetpack Compose Multiplatform & Material 3](https://github.com/JetBrains/compose-multiplatform)** — Apache-2.0
- **[Kotlin & Kotlinx Serialization / Coroutines](https://kotlinlang.org/)** — Apache-2.0
- **[Java Native Access (JNA)](https://github.com/java-native-access/jna)** — Apache-2.0 / LGPL-2.1+
- **[yt-dlp](https://github.com/yt-dlp/yt-dlp)**、**[yt-dlp-ejs](https://github.com/yt-dlp/ejs)** — Unlicense
- **[QuickJS-NG](https://github.com/quickjs-ng/quickjs/releases/tag/v0.18.0)** — [MIT](bin/quickjs/LICENSE)
- **[Node.js](https://nodejs.org/)** 为可选兼容环境，使用本机已安装的版本
- **[aria2](https://github.com/aria2/aria2)** — GPL-2.0-or-later（独立子进程 JSON-RPC 调用；随附许可证见 [`bin/COPYING.aria2.txt`](bin/COPYING.aria2.txt)）
- **[FFmpeg](https://ffmpeg.org/)** — LGPL v2.1+ / GPL v2+（经 `imageio-ffmpeg` 提供）

<div align="center">
<br />
如果觉得好用，欢迎点一个 ⭐ <b>Star</b> 支持一下！
</div>
