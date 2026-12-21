# WZ 下载器 v3.0.1 验收记录

2026 年 12 月 22 日 · Windows x64 · [安装与升级说明](RELEASE_NOTES_v3.0.1.md)

## 本版检查

| 项目 | 结果 |
| --- | --- |
| 软件更新 | 使用 v3.0.0 的发布检查代码读取模拟的 v3.0.1 发布数据，选择 Windows 完整包。v3.0.1 不会重复提示同版本。即使发布中含有旧组件清单，新版也只查询一次版本信息。 |
| 下载目标 | 完整包地址可直接创建文件下载任务。扩展包、未上传完成的附件和第三方网址不会被当作软件更新。找不到匹配的完整包时提供正式发布页。 |
| 解析内核 | 模拟检查、更新和失败回退，验证 yt-dlp 与配套 EJS 同步处理。桌面端可以同时显示软件和解析内核更新。 |
| 内置工具 | 打包版自检通过。原有工具管理和组件下载接口均返回 HTTP 404。FFmpeg、aria2、QuickJS-NG 与 v3.0.0 优化包逐字节一致。 |
| 桌面与任务 | 开发环境和随包 Java 21 均通过离屏回归。临时配置验证直链保存、重名保护、重复记录和浏览器接管的确认与回退。 |
| 音视频 | 本地生成 H.264 与 AAC 测试信号，验证合并、剪辑转码和 MP3、M4A、FLAC 导出及解码。 |
| 自动化测试 | Python 96 项、浏览器扩展 14 项全部通过。另通过 Ruff、Python 依赖和扩展脚本语法检查。 |

## 发行文件

- Windows 完整 ZIP 共 132,620,856 字节，约 126.48 MiB。归档内 222 个文件逐一校验，包含一份完整的 FFmpeg 9.0.2，大小为 105,423,872 字节。
- 浏览器扩展和油猴脚本也可单独下载。三份文件的 SHA-256 见 [GitHub 发布说明](https://github.com/W1zard-7/WZDownloader/releases/tag/v3.0.1)。
- 本版不再生成组件清单或组件 ZIP。打包脚本生成的校验文件保留在本地。

## 本机复查

在已安装依赖的项目根目录用 PowerShell 运行。离线桌面回归需要本机已有 Gradle 缓存。最后一项依赖构建生成的 Windows 应用目录。

```powershell
.\.venv\Scripts\python.exe tools\prepare_quickjs.py
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test (Get-ChildItem tests -Filter '*.test.js').FullName
.\compose-ui\gradlew.bat -p compose-ui --offline desktopRegression
.\打包构建_build.bat
.\.venv\Scripts\python.exe tests/package_smoke.py compose-ui/build/compose/binaries/main/app/WZDownloader/app/resources/wzcore.exe 3.0.1
```

[更新检查测试](../tests/test_release_update.py) · [内核更新测试](../tests/test_downloader.py) · [桌面回归](../compose-ui/src/test/kotlin/WZRegression.kt) · [发行包测试](../tests/package_smoke.py)

## 测试范围

下载与转码回归使用本地样本。界面演示使用真实界面组件和示例数据。未使用个人账号、真实视频站点或公网 BT 节点，未覆盖所有网络、代理和 Windows 显示设置。
