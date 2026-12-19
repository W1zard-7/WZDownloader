package com.w1zard.wzdownloader.ui.screens

import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.w1zard.wzdownloader.api.SelectionItem
import com.w1zard.wzdownloader.api.SmartSubmitResp
import com.w1zard.wzdownloader.ui.components.ExpressivePrimaryButton
import com.w1zard.wzdownloader.ui.components.formatBytes
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import com.w1zard.wzdownloader.viewmodel.NavPage

@Composable
internal fun ClipboardLinkBanner(vm: AppViewModel) {
    val clip = vm.pendingClip ?: return
    Surface(
        color = MaterialTheme.colorScheme.primaryContainer,
        contentColor = MaterialTheme.colorScheme.onPrimaryContainer,
        shape = RoundedCornerShape(20.dp),
        modifier = Modifier.fillMaxWidth().padding(horizontal = 28.dp, vertical = 6.dp)
    ) {
        Row(
            modifier = Modifier.padding(start = 16.dp, end = 10.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Icon(Icons.Rounded.ContentPaste, null, Modifier.size(21.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("检测到剪贴板链接", style = MaterialTheme.typography.titleSmall)
                Text(clip.url, style = MaterialTheme.typography.bodySmall,
                    maxLines = 1, overflow = TextOverflow.Ellipsis)
            }
            ExpressivePrimaryButton(
                text = if (clip.direct) "立即下载" else "立即解析",
                height = 36.dp,
                enabled = !vm.isParsing && vm.selection == null,
                onClick = vm::acceptClipBanner
            )
            IconButton(onClick = vm::dismissClipBanner, modifier = Modifier.size(36.dp)) {
                Icon(Icons.Rounded.Close, contentDescription = "忽略此链接", modifier = Modifier.size(19.dp))
            }
        }
    }
}

@Composable
internal fun BrowserCaptureRows(vm: AppViewModel) {
    val s = vm.settings
    var size by remember(s.capture_min_mb) { mutableStateOf(s.capture_min_mb.toString()) }
    var exceptions by remember(s.capture_exclude) { mutableStateOf(s.capture_exclude) }
    SettingSwitchRow("浏览器下载自动接管", "需要新版扩展和运行中的桌面端。按住 Alt 点击链接可临时跳过。", s.capture_enabled) {
        vm.updateSettings({ old -> old.copy(capture_enabled = it) })
    }
    if (s.capture_enabled) {
        val dirty = size != s.capture_min_mb.toString() || exceptions != s.capture_exclude
        OutlinedTextField(size, { size = it.filter(Char::isDigit).take(7) },
            label = { Text("接管下限（MB，0 表示不限）") }, singleLine = true, modifier = Modifier.fillMaxWidth())
        OutlinedTextField(exceptions, { exceptions = it.take(2000) }, maxLines = 3,
            label = { Text("跳过这些网站（域名用逗号分隔，包含子域名）") },
            placeholder = { Text("example.com, example.org") }, modifier = Modifier.fillMaxWidth())
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Text(if (dirty) "规则有未保存的更改" else "仅接管可用的 HTTP(S) 文件。私密窗口和扩展发起的下载保持原样。",
                style = MaterialTheme.typography.bodySmall, modifier = Modifier.weight(1f))
            FilledTonalButton(onClick = {
                vm.updateSettings({ it.copy(capture_min_mb = size.toInt(), capture_exclude = exceptions.trim()) })
            }, enabled = dirty && (size.toIntOrNull() ?: -1) in 0..1000000) { Text(if (dirty) "保存规则" else "已保存") }
        }
    }
}

@Composable
internal fun DownloadLimitRow(vm: AppViewModel) {
    val s = vm.settings
    var limit by remember(s.limit_kib) { mutableStateOf(s.limit_kib.toString()) }
    SettingRow("全局下载限速", "单位 KiB/s，0 不限速。任务列表可快速切换。") {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(limit, { limit = it.filter(Char::isDigit).take(8) }, singleLine = true,
                modifier = Modifier.width(120.dp), label = { Text("KiB/s") })
            TextButton(onClick = { vm.updateSettings({ it.copy(limit_kib = limit.toInt()) }) },
                enabled = limit != s.limit_kib.toString() && (limit.toIntOrNull() ?: -1) in 0..10000000) {
                Text(if (limit != s.limit_kib.toString()) "保存" else "已保存")
            }
        }
    }
}

private val actions = listOf("none" to "无操作", "notify" to "仅提醒", "hibernate" to "休眠", "shutdown" to "关机")

@Composable
internal fun FinishRow(vm: AppViewModel) {
    SettingDropdownRow("本轮全部成功后", "仅本次有效。关机和休眠前有 60 秒倒计时，可随时取消。", vm.finishAction, actions, vm::chooseFinish)
}

@Composable
internal fun QueueActions(vm: AppViewModel) {
    val rate = vm.settings.limit_kib
    var limits by remember { mutableStateOf(false) }
    var finish by remember { mutableStateOf(false) }
    val failures = vm.tasks.count { it.status == "error" }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically,
        modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp)) {
        Box {
            FilterChip(selected = rate > 0, onClick = { limits = true },
                label = { Text(if (rate == 0) "不限速" else "限速 " + formatBytes(rate.toLong() * 1024) + "/s") },
                leadingIcon = { Icon(Icons.Rounded.Speed, null, Modifier.size(17.dp)) })
            DropdownMenu(expanded = limits, onDismissRequest = { limits = false }) {
                listOf(0, 512, 1024, 2048, 5120, 10240, 20480).forEach { k ->
                    DropdownMenuItem(text = { Text(if (k == 0) "不限速" else formatBytes(k.toLong() * 1024) + "/s") },
                        onClick = { vm.updateSettings({ it.copy(limit_kib = k) }); limits = false })
                }
                DropdownMenuItem(text = { Text("自定义限速…") }, onClick = { limits = false; vm.currentPage = NavPage.SETTINGS })
            }
        }
        Box {
            FilterChip(selected = vm.finishAction != "none", onClick = { finish = true },
                label = { Text("完成后 · " + actions.first { it.first == vm.finishAction }.second) },
                leadingIcon = { Icon(Icons.Rounded.Timer, null, Modifier.size(17.dp)) })
            DropdownMenu(expanded = finish, onDismissRequest = { finish = false }) {
                actions.forEach { (id, label) ->
                    DropdownMenuItem(text = { Text(label) }, onClick = { vm.chooseFinish(id); finish = false })
                }
            }
        }
        if (failures > 0) {
            Spacer(Modifier.weight(1f))
            FilledTonalButton(onClick = { vm.taskAction("retry_failed") },
                contentPadding = PaddingValues(horizontal = 14.dp, vertical = 5.dp)) {
                Icon(Icons.Rounded.Refresh, null, Modifier.size(17.dp))
                Spacer(Modifier.width(5.dp))
                Text("只重试失败项 (" + failures + ")", maxLines = 1)
            }
        }
    }
}

@Composable
internal fun MediaExportOptions(vm: AppViewModel) {
    if (vm.selectedQuality == "img:all" || vm.selectedQuality.startsWith("img:")) return
    val isVideo = vm.selectedQuality.startsWith("v:")
    val active = vm.filename.isNotBlank() || (isVideo && (vm.transcode || vm.clipStart.isNotBlank() || vm.clipEnd.isNotBlank()))
    TextButton(onClick = { vm.editExpanded = !vm.editExpanded }) {
        Icon(Icons.Rounded.Tune, null, Modifier.size(18.dp))
        Spacer(Modifier.width(8.dp))
        Text((if (isVideo) "文件名、截取与转码" else "自定义文件名") + if (active) " · 已设置" else "")
        Icon(if (vm.editExpanded) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore, null)
    }
    if (vm.editExpanded) {
        OutlinedTextField(vm.filename, { vm.filename = it.take(100) }, singleLine = true,
            label = { Text("文件名（留空使用原名，自动添加画质和后缀）") }, modifier = Modifier.fillMaxWidth())
        if (isVideo) {
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedTextField(vm.clipStart, { vm.clipStart = it.take(12) }, singleLine = true,
                    label = { Text("开始时间") }, placeholder = { Text("00:01:20") }, modifier = Modifier.weight(1f))
                OutlinedTextField(vm.clipEnd, { vm.clipEnd = it.take(12) }, singleLine = true,
                    label = { Text("结束时间") }, placeholder = { Text("00:02:10") }, modifier = Modifier.weight(1f))
            }
            Text("时间可填秒数或时:分:秒，留空下载完整视频。部分来源需下载后截取。",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            SettingSwitchRow("转为剪辑兼容 MP4", "H.264 + AAC，适用于 PR 和剪映。另存一份并保留原视频。", vm.transcode) {
                vm.transcode = it
            }
        }
    }
}

@Composable
internal fun TransferDialogs(vm: AppViewModel, showUpdates: Boolean) {
    if (vm.countdown > 0) {
        AlertDialog(onDismissRequest = { vm.chooseFinish("none") },
            title = { Text("本轮任务已全部完成") },
            text = { Text("电脑将在 " + vm.countdown + " 秒后" + (if (vm.finishAction == "hibernate") "休眠" else "关机") + "，请保存正在编辑的内容。") },
            confirmButton = { Button(onClick = { vm.chooseFinish("none") }) { Text("取消电源操作") } })
        return
    }
    vm.duplicate?.let { DuplicatePrompt(vm, it); return }
    vm.selection?.let { list -> key(list.token) { SelectionDialog(vm, list) }; return }
    if (!showUpdates || vm.checkReport != null || vm.showBatchDialog || vm.showLightbox || vm.confirmCancelTask != null ||
        vm.confirmDeleteHistory != null || vm.confirmClearHistory) return
    UpdatePrompt(vm)
}

private class FileGroup(val folder: String, val items: List<SelectionItem>)

internal fun playlistPreset(choice: String): String = when {
    choice in setOf("a:mp3", "a:m4a", "a:flac") -> choice
    choice.startsWith("a:") -> "audio"
    choice.startsWith("v:") -> choice.drop(2).substringBefore('_').toIntOrNull()?.takeIf { it > 0 }?.toString() ?: "best"
    else -> "best"
}

@Composable
private fun SelectionDialog(vm: AppViewModel, list: SmartSubmitResp) {
    val bt = list.kind == "torrent"
    val all = remember(list) { list.items.map { it.index }.toSet() }
    val fromVideo = list === vm.playlist
    val current = list.current_index.takeIf { fromVideo && it in all }
    var selected by remember {
        mutableStateOf(when {
            fromVideo -> setOfNotNull(current)
            list.preselected.isNotEmpty() -> list.preselected.toSet().intersect(all)
            else -> all
        })
    }
    var range by remember { mutableStateOf("") }
    var filter by remember { mutableStateOf("") }
    var preset by remember { mutableStateOf(if (fromVideo) playlistPreset(vm.selectedQuality) else "best") }
    var expanded by remember { mutableStateOf(false) }
    val shown = remember(filter, list) { list.items.filter { it.title.contains(filter.trim(), ignoreCase = true) } }
    val groups = remember(shown) {
        shown.groupBy { if (bt) it.title.substringBeforeLast("/", "") else "" }
            .map { FileGroup(it.key, it.value) }
    }
    val selectedBytes = if (bt) list.items.filter { it.index in selected }.sumOf { it.size } else 0L
    val disk = rememberStorage(vm, selectedBytes, if (bt) "aria2:torrent" else "batch")
    val countText = "已选 " + selected.size + " / " + all.size +
        if (bt) "  ·  " + formatBytes(selectedBytes) else ""
    val presets = buildList {
        add("best" to "最高画质")
        (listOf("2160", "1440", "1080", "720", "480", "360", "240", "144") +
            listOfNotNull(playlistPreset(vm.selectedQuality).takeIf { it.toIntOrNull() != null }))
            .distinct().sortedByDescending { it.toInt() }.forEach { add(it to "优先 " + it + "P") }
        add("audio" to "仅音频")
        listOf("mp3", "m4a", "flac").forEach { add("a:" + it to "仅音频 · " + it.uppercase()) }
    }
    fun toggle(ids: List<Int>) {
        selected = if (selected.containsAll(ids)) selected - ids.toSet() else selected + ids
    }
    Dialog(onDismissRequest = { if (!vm.submittingSelection) vm.finishSelection() },
        properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(shape = RoundedCornerShape(26.dp), color = MaterialTheme.colorScheme.surfaceContainerLow,
            modifier = Modifier.widthIn(max = 700.dp).fillMaxWidth(.94f).heightIn(max = 680.dp).fillMaxHeight(.9f)) {
            Column(modifier = Modifier.padding(horizontal = 22.dp, vertical = 16.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(if (bt) "选择要下载的文件" else "选择要下载的视频",
                    style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                Text(list.title, maxLines = 1, overflow = TextOverflow.Ellipsis,
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedTextField(filter, { filter = it }, singleLine = true, label = { Text("筛选名称") },
                        modifier = Modifier.weight(1f))
                    OutlinedTextField(range, { range = it }, singleLine = true, label = { Text("序号 1-5,8") },
                        modifier = Modifier.weight(1f))
                    val ranges = range.replace('，', ',').split(',').map { it.trim().split('-') }
                    val valid = ranges.all { nums -> nums.size in 1..2 && nums.all { it.toIntOrNull() in all } &&
                        nums.first().toInt() <= nums.last().toInt() }
                    TextButton(enabled = valid, onClick = {
                        selected = ranges.flatMap { it.first().toInt()..it.last().toInt() }.toSet()
                    }) { Text("选区间") }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    val ids = shown.map { it.index }
                    Checkbox(checked = ids.isNotEmpty() && selected.containsAll(ids), onCheckedChange = { toggle(ids) })
                    Text(if (filter.isBlank()) "全选" else "全选筛选结果")
                    TextButton(onClick = { selected = emptySet() }) { Text("清空") }
                    Spacer(Modifier.weight(1f))
                    if (!bt) Box {
                        FilledTonalButton(onClick = { expanded = true }) {
                            Text(presets.first { it.first == preset }.second)
                            Icon(Icons.Rounded.ArrowDropDown, null)
                        }
                        DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                            presets.forEach { (key, value) -> DropdownMenuItem(text = { Text(value) },
                                onClick = { preset = key; expanded = false }) }
                        }
                    }
                }
                val scroll = androidx.compose.foundation.lazy.rememberLazyListState(
                    initialFirstVisibleItemIndex = ((current ?: 1) - 1).coerceAtLeast(0)
                )
                LaunchedEffect(filter) {
                    if (filter.isNotEmpty() && shown.isNotEmpty()) scroll.scrollToItem(0)
                }
                Box(Modifier.weight(1f).fillMaxWidth()) {
                    LazyColumn(state = scroll, modifier = Modifier.fillMaxSize().padding(end = 9.dp)) {
                        groups.forEach { group ->
                            if (group.folder.isNotEmpty()) {
                                item(key = "folder:" + group.folder) {
                                    val ids = group.items.map { it.index }
                                    Row(Modifier.fillMaxWidth().clickable { toggle(ids) },
                                        verticalAlignment = Alignment.CenterVertically) {
                                        Checkbox(selected.containsAll(ids), { toggle(ids) })
                                        Icon(Icons.Rounded.Folder, null, tint = MaterialTheme.colorScheme.primary)
                                        Text(group.folder, modifier = Modifier.padding(start = 8.dp), maxLines = 1,
                                            overflow = TextOverflow.Ellipsis, fontWeight = FontWeight.SemiBold)
                                    }
                                }
                            }
                            items(group.items, key = { it.index }) { entry ->
                                val ids = listOf(entry.index)
                                Row(modifier = Modifier.fillMaxWidth().clickable { toggle(ids) }
                                    .padding(start = if (group.folder.isNotEmpty()) 22.dp else 0.dp),
                                    verticalAlignment = Alignment.CenterVertically) {
                                    Checkbox(entry.index in selected, { toggle(ids) })
                                    Text(entry.index.toString(), modifier = Modifier.width(42.dp),
                                        style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
                                    Text(if (bt) entry.title.substringAfterLast('/') else entry.title,
                                        maxLines = 2, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                                        style = MaterialTheme.typography.bodyMedium)
                                    if (entry.index == current) {
                                        Text("当前视频", style = MaterialTheme.typography.labelMedium,
                                            color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(start = 8.dp))
                                    }
                                    if (bt) Text(formatBytes(entry.size), style = MaterialTheme.typography.labelSmall,
                                        modifier = Modifier.padding(start = 8.dp))
                                }
                            }
                        }
                    }
                    VerticalScrollbar(rememberScrollbarAdapter(scroll), Modifier.align(Alignment.CenterEnd).fillMaxHeight())
                    if (shown.isEmpty()) Text("未找到匹配项", Modifier.align(Alignment.Center))
                }
                DownloadDestination(vm, null, 0, null, Modifier.fillMaxWidth(),
                    choice = if (bt) "bt" else if (preset.startsWith("a")) "a" else "v")
                SpaceLine(disk, batch = !bt)
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(countText, Modifier.weight(1f), style = MaterialTheme.typography.labelLarge)
                    TextButton(onClick = vm::finishSelection, enabled = !vm.submittingSelection) { Text("取消") }
                    Button(onClick = { vm.confirmSelection(selected, preset) },
                        enabled = selected.isNotEmpty() && !vm.submittingSelection && disk?.blocked != true) { Text("下载所选") }
                }
            }
        }
    }
}
