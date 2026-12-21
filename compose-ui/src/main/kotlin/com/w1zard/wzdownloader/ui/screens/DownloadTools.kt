package com.w1zard.wzdownloader.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.api.*
import com.w1zard.wzdownloader.ui.components.formatBytes
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

internal val DiskReport.blocked get() = insufficient || !ok

@Composable
internal fun rememberStorage(
    vm: AppViewModel, size: Long, choice: String, transcode: Boolean = false, clip: Boolean = false
): DiskReport? {
    val folder = vm.destination
    val config = listOf(folder, vm.settings.save_dir, size, choice, transcode, clip, vm.backendReady, vm.tasks.size)
    var current by remember(config) { mutableStateOf<DiskReport?>(null) }
    LaunchedEffect(config) {
        if (!vm.backendReady) return@LaunchedEffect
        delay(180)
        while (true) {
            current = CoreClient.diskReport(folder, size, choice, transcode, clip)
            delay(12_000)
        }
    }
    return current
}

@Composable
internal fun SpaceLine(disk: DiskReport?, batch: Boolean = false) {
    val warning = disk?.blocked == true
    val text = when {
        disk == null -> "正在检查保存目录…"
        !disk.ok -> disk.error.ifBlank { "目录不可用，请选择其他位置" }
        else -> buildString {
            if (disk.insufficient) append("空间不足，请换目录 · ")
            append("剩余 " + formatBytes(disk.free))
            if (disk.unknown) append(if (batch) " · 总大小未知，解析后逐项检查" else " · 文件大小未知")
            else append(" · 预计需 " + formatBytes(disk.required) + "（含临时文件）")
            if (disk.reserved > 0L) append(" · 队列预计占用 " + formatBytes(disk.reserved))
        }
    }
    Text(text, style = MaterialTheme.typography.bodySmall,
        color = if (warning) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 4.dp), maxLines = 3, overflow = TextOverflow.Ellipsis)
}

@Composable
internal fun DuplicatePrompt(vm: AppViewModel, item: ExistingDownload) {
    val label = when (item.status) {
        "done" -> "打开已有文件"
        "paused" -> "继续下载"
        "error" -> "重试原任务"
        else -> "查看任务"
    }
    AlertDialog(onDismissRequest = { vm.resolveDuplicate("dismiss") },
        icon = { Icon(Icons.Rounded.FileCopy, contentDescription = null) },
        title = { Text(if (item.status == "done") "已下载过这个文件" else "已有相同任务") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(item.title, maxLines = 3, overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.SemiBold)
                Text(item.location, maxLines = 3, overflow = TextOverflow.MiddleEllipsis,
                    style = MaterialTheme.typography.bodySmall)
                Text("另存一份会保留原文件，遇到同名文件时自动添加编号。")
            }
        },
        confirmButton = { Button(onClick = { vm.resolveDuplicate("existing") }) { Text(label) } },
        dismissButton = {
            Row {
                TextButton(onClick = { vm.resolveDuplicate("dismiss") }) { Text("取消") }
                TextButton(onClick = { vm.resolveDuplicate("copy") }) { Text("另存一份") }
            }
        })
}

@Composable
internal fun UpdatePrompt(vm: AppViewModel) {
    val app = vm.release
    val core = vm.ytdlpCheck?.takeIf { vm.showYtdlpUpdate }
    if ((app == null && core == null) || vm.checkingRelease || vm.ytdlpAction == "检查中…") return
    fun close() {
        vm.release = null
        vm.showYtdlpUpdate = false
    }
    AlertDialog(onDismissRequest = ::close, title = { Text("发现可用更新") },
        text = {
            Column(Modifier.heightIn(max = 390.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(10.dp)) {
                app?.let { update ->
                    Text("WZ下载器   v" + vm.appInfo.version + " → v" + update.version,
                        style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text(update.text.ifBlank { "可在发布页查看更新内容。" },
                        Modifier.heightIn(max = 150.dp).verticalScroll(rememberScrollState()))
                    FilledTonalButton(onClick = {
                        vm.release = null
                        vm.scope.launch {
                            if (update.path.isBlank()) CoreClient.openUrl(update.msg)
                            else {
                                val result = CoreClient.smartSubmit(update.path)
                                vm.showMessage(when {
                                    result.duplicate != null -> "新版压缩包已在任务或记录中"
                                    result.ok -> "新版压缩包已加入任务列表"
                                    else -> result.error
                                })
                            }
                        }
                    }) { Text(if (update.path.isBlank()) "查看发布页" else "下载完整包") }
                }
                if (app != null && core != null) HorizontalDivider()
                core?.let { update ->
                    Text("解析内核   yt-dlp " + vm.appInfo.ytdlp_version + " → " + update.version,
                        style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("下载后可在设置中重载内核，或重启软件生效。")
                    FilledTonalButton(onClick = vm::updateYtdlpCore) { Text("下载内核更新") }
                }
            }
        }, confirmButton = { TextButton(onClick = ::close) {
            Text("关闭")
        } })
}

private val componentNames = setOf("桌面内核", "内置扩展", "本次启动已连接扩展", "yt-dlp", "EJS", "QuickJS-NG", "Node.js", "Deno", "FFmpeg", "aria2")
private val versionPattern = Regex("""\d+(?:\.\d+){1,4}""")

private val ComponentCheck.description: String get() {
    val number = version.takeIf { it.matches(versionPattern) }.orEmpty()
    return when {
        state == "ok" && number.isNotBlank() -> number
        state == "error" -> if (number.isBlank()) "不可用" else number + " · 需检查"
        else -> "未知"
    }
}

internal fun diagnosticText(report: CheckReport): String = buildString {
    appendLine("WZ下载器 v" + AppInfo().version + " · 组件自检")
    report.checks.filter { it.title in componentNames }.forEach { appendLine(it.title + "  " + it.description) }
}.trimEnd()

@Composable
internal fun DiagnosticsRow(vm: AppViewModel) {
    val clipboard = LocalClipboardManager.current
    SettingRow("组件自检", "检查本地下载组件和浏览器扩展，不访问视频网站。") {
        FilledTonalButton(enabled = !vm.checkingComponents, onClick = vm::checkComponents) {
            Text(if (vm.checkingComponents) "检查中…" else "一键自检")
        }
    }
    val result = vm.checkReport ?: return
    AlertDialog(onDismissRequest = { vm.checkReport = null },
        title = { Text("组件自检") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                if (!result.ok) Text("无法连接内核，请退出旧版程序后重试。")
                result.checks.filter { it.title in componentNames }.forEach { item ->
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        val color = when (item.state) {
                            "ok" -> MaterialTheme.colorScheme.primary
                            "error" -> MaterialTheme.colorScheme.error
                            else -> MaterialTheme.colorScheme.onSurfaceVariant
                        }
                        Icon(when (item.state) {
                            "ok" -> Icons.Rounded.CheckCircle
                            "error" -> Icons.Rounded.ErrorOutline
                            else -> Icons.Rounded.HelpOutline
                        }, null, Modifier.size(18.dp), tint = color)
                        Text(item.title, Modifier.weight(1f))
                        Text(item.description, color = color, fontWeight = FontWeight.Medium)
                    }
                }
                HorizontalDivider()
                Text("扩展版本未知时，打开浏览器中的 WZ下载器 Pro 再试。复制内容仅含软件和组件版本及状态。",
                    style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = { Button(enabled = result.ok, onClick = {
            clipboard.setText(AnnotatedString(diagnosticText(result)))
            vm.checkReport = null
            vm.showMessage("已复制诊断摘要")
        }) { Text("复制诊断摘要") } },
        dismissButton = { TextButton(onClick = { vm.checkReport = null }) { Text("关闭") } })
}
