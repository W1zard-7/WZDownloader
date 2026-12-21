package com.w1zard.wzdownloader.ui.screens

import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.theme.SEED_OPTIONS
import com.w1zard.wzdownloader.ui.components.ExpressivePrimaryButton
import com.w1zard.wzdownloader.ui.components.ExpressiveTonalButton
import com.w1zard.wzdownloader.ui.components.PageHeader
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import com.w1zard.wzdownloader.window.NativeWin32
import java.awt.Frame

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ExtensionScreen(vm: AppViewModel) {
    val scroll = rememberScrollState()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scroll)
            .padding(horizontal = 28.dp, vertical = 18.dp)
    ) {
        PageHeader(
            title = "浏览器插件",
            subtitle = "插件已同步升级 Material 3 Expressive 视觉，支持独立运行、网页右键一键下载与自动唤醒桌面端",
            stacked = true
        )

        Surface(
            shape = RoundedCornerShape(26.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(modifier = Modifier.padding(22.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(14.dp)) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = MaterialTheme.colorScheme.primaryContainer,
                        modifier = Modifier.size(50.dp)
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(Icons.Rounded.Extension, contentDescription = null, tint = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.size(26.dp))
                        }
                    }
                    Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text("WZ下载器 Pro · 独立浏览器扩展 (Manifest V3 · v3.0.0)", style = MaterialTheme.typography.titleMedium)
                        Text(
                            "支持 Edge / Chrome / 360 / 夸克 等 Chromium 内核浏览器 · 与桌面端实时同步 Material 3 主题色",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                }

                FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    ExpressivePrimaryButton(
                        text = "一键置入到当前浏览器 (${vm.appInfo.ext_browser})",
                        icon = Icons.Rounded.Extension,
                        onClick = { vm.triggerExtensionAction("auto") }
                    )
                    ExpressiveTonalButton(
                        text = "直接启动带插件的独立浏览器窗口",
                        icon = Icons.Rounded.OpenInBrowser,
                        onClick = { vm.triggerExtensionAction("launch") }
                    )
                    ExpressiveTonalButton(
                        text = "打开插件目录",
                        icon = Icons.Rounded.FolderOpen,
                        onClick = { vm.triggerExtensionAction("folder") }
                    )
                }

                Surface(
                    shape = RoundedCornerShape(16.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerHigh,
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            "插件本地固定路径（点击「打开插件目录」时自动复制到剪贴板）：",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                        SelectionContainer {
                            Text(
                                vm.appInfo.ext_path.ifBlank { "%APPDATA%\\WZDownloader\\browser-extension" },
                                style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace),
                                color = MaterialTheme.colorScheme.primary
                            )
                        }
                    }
                }

                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("💡 永久置入到日常浏览器只需 3 秒（直接拖拽文件夹）：", style = MaterialTheme.typography.titleSmall)
                    Text(
                        "1. 点击上方「一键置入到当前浏览器」，软件会自动打开 M3 安装向导页、复制扩展页地址（如 edge://extensions/），并在资源管理器直接高亮选中 browser-extension 文件夹。\n" +
                            "2. 在浏览器按 Ctrl+L → Ctrl+V → Enter 进入扩展管理页，打开「开发人员模式」开关。\n" +
                            "3. 直接把已高亮选中的 browser-extension 文件夹拖入扩展管理页空白处即可完成安装！",
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    Text(
                        "✨ 支持抖音、B站 (1080P+/动态原图)、YouTube、IG、X 自动嗅探，并在任意网页链接、图片或选中磁力文本上支持鼠标右键「⚡ 使用 WZ下载器 下载」一键直下。",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.primary,
                        fontWeight = FontWeight.Medium
                    )
                }
            }
        }

        Spacer(Modifier.height(14.dp))

        Surface(
            shape = RoundedCornerShape(24.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(modifier = Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("🛡️ 觉得 Edge「关闭开发人员模式下的扩展」弹窗烦人？", style = MaterialTheme.typography.titleMedium)
                Text(
                    "Edge 对通过开发人员模式加载的本地文件夹扩展会在重启浏览器时弹出提示。若想彻底关闭开发人员模式且永不弹窗，可使用内置的免开发者模式油猴脚本版：",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    ExpressiveTonalButton(
                        text = "① 前往微软商店安装「脚本猫」(官方签名)",
                        height = 38.dp,
                        onClick = { vm.triggerExtensionAction("scriptcat") }
                    )
                    ExpressivePrimaryButton(
                        text = "② 一键置入「WZ下载器」免弹窗脚本 (.user.js)",
                        height = 38.dp,
                        onClick = { vm.triggerExtensionAction("userscript") }
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class, ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun SettingsScreen(
    vm: AppViewModel,
    awtFrame: Frame?
) {
    val scroll = rememberScrollState()
    val s = vm.settings

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scroll)
            .padding(horizontal = 28.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        PageHeader(title = "设置", subtitle = if (vm.saving > 0) "正在保存…" else "开关和选项自动保存，输入框修改后请点击保存", stacked = true)

        SettingGroupCard(title = "下载路径与文件管理") {
            SettingRow(
                title = "默认下载路径",
                subtitle = s.save_dir
            ) {
                ExpressiveTonalButton(
                    text = "更改目录",
                    icon = Icons.Rounded.FolderOpen,
                    height = 36.dp,
                    onClick = { vm.pickDownloadDirectory(awtFrame, setDefault = true) }
                )
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingDropdownRow(
                title = "文件命名规则",
                subtitle = "自定义单视频 / 单图 / 音频文件的保存名称格式（直链文件始终保留原始文件名）",
                currentKey = s.filename_template,
                options = listOf(
                    "title" to "仅标题（默认）",
                    "uploader_title" to "作者 - 标题",
                    "date_title" to "日期_标题",
                    "date_uploader_title" to "日期_作者_标题"
                ),
                onSelect = { k -> vm.updateSettings({ it.copy(filename_template = k) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow("按文件类型自动分类", "使用默认路径时，将视频、音频、图片等分目录保存。", s.auto_classify) {
                vm.updateSettings({ old -> old.copy(auto_classify = it) })
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow(
                title = "批量下载自动创建子文件夹",
                subtitle = "一键批量下载多图/多视频时，自动创建以原标题命名的文件夹并按 P1、P2... 保存",
                checked = s.batch_subfolder,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(batch_subfolder = v) }) }
            )
        }

        SettingGroupCard(title = "下载队列与完成操作") {
            BoxWithConstraints(Modifier.fillMaxWidth()) {
                val title = "同时下载数"
                val subtitle = "自动按处理器选择 2–5 个并发任务，额外剪辑和转码逐个处理"
                val limits = listOf(1, 2, 3, 4, 5, 0)
                fun label(n: Int) = if (n == 0) "自动" else n.toString()
                fun select(n: Int) = vm.updateSettings({ it.copy(max_concurrent = n) })
                if (maxWidth < 620.dp) {
                    SettingDropdownRow(title, subtitle, s.max_concurrent.toString(),
                        limits.map { it.toString() to label(it) }) { select(it.toInt()) }
                } else {
                    SettingRow(title, subtitle) {
                        SingleChoiceSegmentedButtonRow {
                            limits.forEachIndexed { idx, n ->
                                SegmentedButton(
                                    selected = s.max_concurrent == n,
                                    onClick = { select(n) },
                                    shape = SegmentedButtonDefaults.itemShape(index = idx, count = limits.size)
                                ) {
                                    Text(label(n), style = MaterialTheme.typography.labelMedium)
                                }
                            }
                        }
                    }
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            DownloadLimitRow(vm)
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow(
                title = "下载完成发送桌面通知",
                subtitle = "任务完成时通过系统托盘弹出 Windows 系统通知提醒",
                checked = s.notify_on_complete,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(notify_on_complete = v) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            FinishRow(vm)
        }

        SettingGroupCard(title = "链接识别与浏览器接管") {
            SettingSwitchRow(
                title = "剪贴板链接自动监测",
                subtitle = "复制视频、磁力、迅雷或文件链接后，任意页面顶部都会提示。窗口在后台时发送系统通知。",
                checked = s.clipboard_monitor,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(clipboard_monitor = v) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            BrowserCaptureRows(vm)
        }

        SettingGroupCard(title = "账号 Cookie 与网络") {
            SettingDropdownRow(
                title = "浏览器 Cookie 导入",
                subtitle = "解锁 B站 1080P+/4K、绕过 YouTube 登录校验与 IG 需登录内容（若浏览器占用报错推荐用 cookies.txt）",
                currentKey = s.cookie_source,
                options = listOf(
                    "none" to "不使用 Cookie",
                    "edge" to "自动读取 Edge Cookie",
                    "chrome" to "自动读取 Chrome Cookie",
                    "firefox" to "自动读取 Firefox Cookie",
                    "file" to "导入 cookies.txt 文件"
                ),
                onSelect = { k -> vm.updateSettings({ it.copy(cookie_source = k) }) }
            )
            if (s.cookie_source == "file") {
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
                SettingRow(
                    title = "cookies.txt 路径",
                    subtitle = s.cookie_file.ifBlank { "未选择文件（可使用浏览器扩展导出 Netscape 格式 cookies.txt）" }
                ) {
                    ExpressiveTonalButton(
                        text = "选择文件",
                        icon = Icons.Rounded.UploadFile,
                        height = 36.dp,
                        onClick = {
                            val files = NativeWin32.chooseFiles(awtFrame, "选择 cookies.txt", s.save_dir, "*.txt", false)
                            val f = files.firstOrNull()
                            if (!f.isNullOrBlank()) vm.updateSettings({ it.copy(cookie_file = f) })
                        }
                    )
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingDropdownRow(
                title = "网络代理",
                subtitle = "自动：国内及 .cn 站点直连，YouTube / Shopify 等海外站走系统代理；代理不可用自动回退直连",
                currentKey = s.proxy_mode,
                options = listOf(
                    "auto" to "自动（推荐）",
                    "system" to "始终使用系统代理",
                    "none" to "不使用代理",
                    "custom" to "自定义代理"
                ),
                onSelect = { k -> vm.updateSettings({ it.copy(proxy_mode = k) }) }
            )
            if (s.proxy_mode == "custom") {
                var customPx by remember(s.proxy_custom) { mutableStateOf(s.proxy_custom) }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
                SettingRow(title = "自定义代理地址", subtitle = "例如 http://127.0.0.1:7890 或 socks5://127.0.0.1:7891") {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(
                            value = customPx,
                            onValueChange = { customPx = it },
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.width(230.dp)
                        )
                        if (customPx != s.proxy_custom) {
                            ExpressivePrimaryButton(
                                text = "保存",
                                height = 36.dp,
                                onClick = { vm.updateSettings({ it.copy(proxy_custom = customPx.trim()) }) }
                            )
                        }
                    }
                }
            }
        }

        SettingGroupCard(title = "字幕、封面与音频") {
            SettingDropdownRow(
                title = "视频字幕下载",
                subtitle = "针对 YouTube / B站等含字幕源，可选保存独立 SRT 文件或内嵌软字幕",
                currentKey = s.download_subs,
                options = listOf(
                    "none" to "不下载",
                    "srt" to "保存为 SRT 字幕文件",
                    "embed" to "内嵌软字幕到视频"
                ),
                onSelect = { k -> vm.updateSettings({ it.copy(download_subs = k) }) }
            )
            if (s.download_subs != "none") {
                var subLangText by remember(s.sub_langs) { mutableStateOf(s.sub_langs) }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
                SettingRow(title = "优先字幕语言", subtitle = "多个语言代码用英文逗号分隔，如 zh-Hans,zh-CN,zh,en") {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedTextField(
                            value = subLangText,
                            onValueChange = { subLangText = it },
                            singleLine = true,
                            shape = RoundedCornerShape(12.dp),
                            modifier = Modifier.width(220.dp)
                        )
                        if (subLangText != s.sub_langs) {
                            ExpressivePrimaryButton(
                                text = "保存",
                                height = 36.dp,
                                onClick = { vm.updateSettings({ it.copy(sub_langs = subLangText.ifBlank { "zh-Hans,zh-CN,zh,en" }) }) }
                            )
                        }
                    }
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow(
                title = "同时保存高清封面图",
                subtitle = "下载视频或音频时，在同目录额外保存视频原封面",
                checked = s.save_thumbnail,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(save_thumbnail = v) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingDropdownRow(
                title = "批量仅音频默认格式",
                subtitle = "批量导入选择「仅音频」时的输出格式（单条解析支持 MP3 / M4A / FLAC 任选）",
                currentKey = s.audio_format,
                options = listOf(
                    "mp3" to "MP3 (320k)",
                    "m4a" to "M4A",
                    "flac" to "FLAC"
                ),
                onSelect = { k -> vm.updateSettings({ it.copy(audio_format = k) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow(
                title = "写入标题 / 作者 / 封面元数据",
                subtitle = "自动将标题、作者信息与专辑封面写入下载的音视频文件",
                checked = s.embed_metadata,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(embed_metadata = v) }) }
            )
        }

        SettingGroupCard(title = "直链、磁力与 BT 引擎 (aria2)") {
            SettingSwitchRow(
                title = "BT / 磁力下载完成后自动停止做种",
                subtitle = "下载进度达到 100% 后立即结束任务，避免后台持续占用上传带宽",
                checked = s.bt_stop_seeding,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(bt_stop_seeding = v) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            LaunchedEffect(vm.backendReady) { vm.refreshTrackerStatus() }
            SettingRow(
                title = "公共 BT Tracker 加速列表",
                subtitle = with(vm.appInfo) {
                    if (tracker_count == 0) "可在线更新公共节点列表"
                    else if (tracker_running) "已收录 $tracker_count 条，当前引擎已配置 $tracker_configured 条"
                    else "已收录 $tracker_count 条，引擎启动时将配置 $tracker_planned 条"
                }
            ) {
                ExpressiveTonalButton(
                    text = if (vm.updatingTrackers) "更新中..." else "更新 Tracker",
                    icon = Icons.Rounded.Sync,
                    loading = vm.updatingTrackers,
                    height = 36.dp,
                    onClick = { vm.updateBtTrackers() }
                )
            }
        }

        SettingGroupCard(title = "外观与主题") {
            SettingRow(
                title = "界面深浅色模式",
                subtitle = "支持深色、浅色或跟随 Windows 系统主题（自动同步至浏览器插件）"
            ) {
                val modes = listOf("dark" to "深色", "light" to "浅色", "system" to "跟随系统")
                SingleChoiceSegmentedButtonRow {
                    modes.forEachIndexed { idx, (key, label) ->
                        SegmentedButton(
                            selected = s.theme_mode == key,
                            onClick = { vm.updateSettings({ it.copy(theme_mode = key) }, silent = true) },
                            shape = SegmentedButtonDefaults.itemShape(index = idx, count = modes.size)
                        ) {
                            Text(label, style = MaterialTheme.typography.labelMedium)
                        }
                    }
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingRow(
                title = "Material 3 动态主题种子色",
                subtitle = "基于 Tonal Palette 自动生成全局色阶（桌面端与浏览器扩展双向同步）"
            ) {
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                    SEED_OPTIONS.forEach { opt ->
                        val active = s.seed_color == opt.key
                        val radius by animateDpAsState(
                            targetValue = if (active) 11.dp else 17.dp,
                            animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
                        )
                        val safeRadius = radius.coerceAtLeast(0.dp)
                        Box(
                            contentAlignment = Alignment.Center,
                            modifier = Modifier
                                .size(34.dp)
                                .clip(RoundedCornerShape(safeRadius))
                                .background(opt.previewColor)
                                .border(
                                    width = if (active) 2.5.dp else 0.dp,
                                    color = if (active) MaterialTheme.colorScheme.onBackground else Color.Transparent,
                                    shape = RoundedCornerShape(safeRadius)
                                )
                                .clickable { vm.updateSettings({ it.copy(seed_color = opt.key) }, silent = true) }
                        ) {
                            if (active) {
                                Icon(Icons.Rounded.Check, contentDescription = opt.label, tint = Color.White, modifier = Modifier.size(18.dp))
                            }
                        }
                    }
                }
            }
        }

        SettingGroupCard(title = "启动与系统托盘") {
            SettingSwitchRow(
                title = "点击关闭按钮最小化到系统托盘",
                subtitle = "在后台继续下载任务，双击右下角托盘图标恢复窗口（右键托盘菜单可彻底退出）",
                checked = s.close_to_tray,
                onCheckedChange = { v -> vm.updateSettings({ it.copy(close_to_tray = v) }) }
            )
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingSwitchRow("开机静默启动", "登录 Windows 后启动到系统托盘，双击托盘图标打开窗口。", vm.startup, vm::toggleStartup)
        }

        UpdateSettings(vm)

        Spacer(Modifier.height(10.dp))
    }
}

@Composable
internal fun UpdateSettings(vm: AppViewModel) {
    val s = vm.settings
    SettingGroupCard(title = "软件与内核更新") {
        ToolUpdatesRow(vm)
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
        SettingSwitchRow("启动时检查软件更新", "查询 GitHub Releases，有新版本时显示更新说明。不会自动安装。", s.check_updates) {
            vm.updateSettings({ old -> old.copy(check_updates = it) })
        }
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
        SettingSwitchRow(
            "启动时检查解析内核更新", "每次启动时检查一次 yt-dlp 版本，发现新版后提醒，确认后才下载。",
            s.check_ytdlp_updates
        ) { enabled ->
            vm.updateSettings({ it.copy(check_ytdlp_updates = enabled) })
        }
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
        if (vm.appInfo.js_runtime.contains("Node.js")) {
            SettingSwitchRow(
                "优先使用本机 Node.js 解析 YouTube",
                "关闭后优先使用内置 QuickJS-NG。脚本运行失败时自动换用另一种环境重试一次。",
                s.prefer_node
            ) { enabled -> vm.updateSettings({ it.copy(prefer_node = enabled) }) }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
        }
        val check = vm.ytdlpCheck
        val available = check?.ok == true && check.update_available
        val busy = vm.ytdlpAction.isNotEmpty()
        val modeTag = if (vm.appInfo.ytdlp_override) "热更新内核" else "内置内核"
        val verText = vm.ytdlpStatusOverride.ifBlank {
            val info = vm.appInfo
            val version = "yt-dlp ${info.ytdlp_version.ifBlank { "读取中" }}（$modeTag）" +
                " · EJS ${info.ejs_version.ifBlank { "未检测到" }} · ${info.js_runtime.ifBlank { "未检测到 JS 运行环境" }}"
            version + when {
                busy || check == null -> ""
                !check.ok -> "\n暂时无法检查更新，可稍后重试。"
                available -> "\n可更新至 yt-dlp ${check.version}"
                else -> " · 已是最新版"
            }
        }
        SettingRow(title = "解析内核（yt-dlp 独立热更新）", subtitle = verText) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ExpressivePrimaryButton(
                    text = when {
                        busy -> vm.ytdlpAction
                        vm.ytdlpNeedRestart -> "重载内核"
                        available -> "下载更新"
                        else -> "检查更新"
                    },
                    enabled = vm.backendReady,
                    loading = busy,
                    height = 36.dp,
                    onClick = {
                        when {
                            vm.ytdlpNeedRestart -> vm.reloadDaemonCore()
                            available -> vm.updateYtdlpCore()
                            else -> vm.checkYtdlpCore()
                        }
                    }
                )
                if (vm.appInfo.ytdlp_override || vm.ytdlpNeedRestart) {
                    ExpressiveTonalButton(
                        text = "还原内置",
                        enabled = !busy,
                        height = 36.dp,
                        onClick = { vm.resetYtdlpCore() }
                    )
                }
            }
        }
    }
}

@Composable
fun AboutScreen(vm: AppViewModel) {
    val scroll = rememberScrollState()
    val info = vm.appInfo

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scroll)
            .padding(horizontal = 28.dp, vertical = 18.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)
    ) {
        PageHeader(title = "关于", subtitle = "软件与开源信息")

        Surface(
            shape = RoundedCornerShape(28.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            Row(
                modifier = Modifier.padding(22.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(18.dp)
            ) {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = MaterialTheme.colorScheme.primaryContainer,
                    modifier = Modifier.size(58.dp)
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Icon(Icons.Rounded.Download, contentDescription = null, tint = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.size(30.dp))
                    }
                }
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("WZ下载器 (WZDownloader)", style = MaterialTheme.typography.titleLarge)
                    Text(
                        "Google Material 3 Expressive 原生 Jetpack Compose 桌面客户端 · 全能视频 / 原图 / 磁力 BT / 多线程直链下载",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
            }
        }

        SettingGroupCard(title = "故障排查") { DiagnosticsRow(vm) }
        SettingGroupCard(title = "软件更新") {
            SettingRow("GitHub Releases", "支持按组件更新，可保留旧版。也可下载完整包。") {
                TextButton(onClick = { vm.checkRelease() }, enabled = !vm.checkingRelease) {
                    Text(if (vm.updateHidden) "查看进度" else if (vm.checkingRelease) "检查中…" else "检查更新")
                }
            }
        }
        SettingGroupCard(title = "版本与作者") {
            SettingRow(title = "软件版本", subtitle = "点击前往 GitHub Releases 查看版本发布") {
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = MaterialTheme.colorScheme.primaryContainer,
                    modifier = Modifier.clickable { vm.openExternalUrl(info.releases_url) }
                ) {
                    Text(
                        "v${info.version} ↗",
                        style = MaterialTheme.typography.labelLarge,
                        color = MaterialTheme.colorScheme.onPrimaryContainer,
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp)
                    )
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingRow(title = "更新日期", subtitle = "") {
                Text(info.updated, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingRow(title = "作者", subtitle = "") {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text(info.author, style = MaterialTheme.typography.titleSmall)
                    Surface(
                        shape = RoundedCornerShape(999.dp),
                        color = MaterialTheme.colorScheme.secondaryContainer,
                        modifier = Modifier.clickable { vm.openExternalUrl(info.author_url) }
                    ) {
                        Text(
                            "GitHub 主页 ↗",
                            style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp)
                        )
                    }
                }
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            val modeTag = if (info.ytdlp_override) "热更新内核" else "内置内核"
            SettingRow(title = "UI 与下载引擎", subtitle = "") {
                Text(
                    "Jetpack Compose M3 Expressive · yt-dlp ${info.ytdlp_version} ($modeTag) · aria2 ${info.aria2_version}",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
            HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f))
            SettingRow(title = "数据目录", subtitle = "点击在资源管理器中打开配置与插件目录") {
                TextButton(onClick = { vm.historyAction("open_folder", path = info.data_dir) }) {
                    Text(info.data_dir, style = MaterialTheme.typography.bodySmall.copy(fontFamily = FontFamily.Monospace))
                }
            }
        }

        // GitHub Star 引导卡片
        Surface(
            shape = RoundedCornerShape(22.dp),
            color = MaterialTheme.colorScheme.primaryContainer,
            modifier = Modifier
                .fillMaxWidth()
                .clickable { vm.openExternalUrl(info.repo_url) }
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 20.dp, vertical = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.Center
            ) {
                Icon(Icons.Rounded.Star, contentDescription = null, tint = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(8.dp))
                Text(
                    "如果觉得好用，欢迎去 GitHub 点个 Star ↗",
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.onPrimaryContainer
                )
            }
        }

        SettingGroupCard(title = "开源致谢与使用声明") {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("开源组件致谢", style = MaterialTheme.typography.titleSmall)
                Text(
                    "Jetpack Compose & Material 3 (Apache-2.0) · Kotlin (Apache-2.0) · yt-dlp (Unlicense) · aria2 (GPL-2.0) · FFmpeg (LGPL/GPL，经 imageio-ffmpeg 提供)",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Spacer(Modifier.height(4.dp))
                Text("使用声明", style = MaterialTheme.typography.titleSmall)
                Text(
                    "本软件仅供个人学习与技术研究使用。请仅下载您拥有版权或已获得合法授权的内容，并遵守各平台用户协议及相关法律法规；下载内容的版权归原作者所有，因使用本软件产生的一切后果由使用者自行承担。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
            }
        }

        Spacer(Modifier.height(10.dp))
    }
}

@Composable
internal fun SettingGroupCard(
    title: String,
    content: @Composable ColumnScope.() -> Unit
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Text(
            title,
            style = MaterialTheme.typography.labelLarge,
            color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.padding(start = 6.dp)
        )
        Surface(
            shape = RoundedCornerShape(24.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.45f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(horizontal = 18.dp, vertical = 14.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
                content = content
            )
        }
    }
}

@Composable
internal fun SettingRow(
    title: String,
    subtitle: String,
    trailing: @Composable () -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp)
    ) {
        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(title, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onSurface)
            if (subtitle.isNotBlank()) {
                Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        trailing()
    }
}

@Composable
internal fun SettingSwitchRow(
    title: String,
    subtitle: String,
    checked: Boolean,
    onCheckedChange: (Boolean) -> Unit
) {
    SettingRow(title = title, subtitle = subtitle) {
        Switch(checked = checked, onCheckedChange = onCheckedChange)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun SettingDropdownRow(
    title: String,
    subtitle: String,
    currentKey: String,
    options: List<Pair<String, String>>,
    onSelect: (String) -> Unit
) {
    var expanded by remember { mutableStateOf(false) }
    SettingRow(title = title, subtitle = subtitle) {
        ExposedDropdownMenuBox(expanded = expanded, onExpandedChange = { expanded = it }) {
            OutlinedTextField(
                value = options.find { it.first == currentKey }?.second ?: currentKey,
                onValueChange = {},
                readOnly = true,
                singleLine = true,
                textStyle = MaterialTheme.typography.bodyMedium,
                trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = expanded) },
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier.menuAnchor(ExposedDropdownMenuAnchorType.PrimaryNotEditable).width(210.dp)
            )
            ExposedDropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                options.forEach { (k, label) ->
                    DropdownMenuItem(
                        text = { Text(label) },
                        onClick = { expanded = false; onSelect(k) }
                    )
                }
            }
        }
    }
}
