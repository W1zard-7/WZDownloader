package com.w1zard.wzdownloader.ui.screens

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.api.HistoryItem
import com.w1zard.wzdownloader.ui.components.*
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import java.io.File

private val historyIO = Dispatchers.IO.limitedParallelism(3)

@Composable
fun TasksScreen(vm: AppViewModel) {
    val running = vm.tasks.count { it.status == "downloading" || it.status == "processing" }
    val queued = vm.tasks.count { it.status == "queued" }
    val paused = vm.tasks.count { it.status == "paused" }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 28.dp, vertical = 18.dp)
    ) {
        val failures = vm.tasks.count { it.status == "error" }
        val summary = "进行中 $running · 排队 $queued · 暂停 $paused" + if (failures > 0) " · 失败 $failures" else ""
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val actions: @Composable RowScope.() -> Unit = {
                ExpressiveTonalButton(
                    text = "全部开始",
                    icon = Icons.Rounded.PlayArrow,
                    height = 36.dp,
                    onClick = { vm.taskAction("resume_all") }
                )
                ExpressiveTonalButton(
                    text = "全部暂停",
                    icon = Icons.Rounded.Pause,
                    height = 36.dp,
                    onClick = { vm.taskAction("pause_all") }
                )
            }
            if (maxWidth < 630.dp) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text("任务列表", style = MaterialTheme.typography.headlineSmall)
                        Text(summary, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    actions()
                }
            } else PageHeader("任务列表", summary, actions = actions)
        }

        QueueActions(vm)
        if (vm.tasks.isEmpty()) {
            EmptyStateCard(icon = Icons.Rounded.FormatListBulleted, text = "暂无下载任务，去「新建下载」添加链接吧")
        } else {
            val rows = vm.newestTasksFirst
            val listState = rememberLazyListState()
            val newestId = rows.first().id
            var previousTop by remember { mutableStateOf(newestId) }
            LaunchedEffect(newestId) {
                // LazyColumn anchors by id. Follow new arrivals only when viewing the old top row.
                val first = listState.firstVisibleItemIndex
                if (previousTop != newestId && !listState.isScrollInProgress &&
                    (first == 0 || rows.getOrNull(first)?.id == previousTop)) {
                    listState.requestScrollToItem(0)
                }
                previousTop = newestId
            }
            LazyColumn(
                state = listState,
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 20.dp),
                modifier = Modifier.fillMaxSize()
            ) {
                items(rows, key = { it.id }) { t ->
                    ExpressiveTaskCard(
                        task = t,
                        onPause = { vm.taskAction("pause", t.id) },
                        onResume = { vm.taskAction("resume", t.id) },
                        onOpenFolder = { vm.historyAction("open_folder", path = t.out_dir) },
                        onCancel = { vm.confirmCancelTask = t },
                        onCopied = { vm.showMessage(it) }
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun HistoryScreen(vm: AppViewModel) {
    val totalBytes = remember(vm.history.toList()) { vm.history.sumOf { it.size } }
    val q = vm.historyQuery.trim().lowercase()
    val filtered = remember(vm.history.toList(), q) {
        if (q.isEmpty()) vm.history.toList()
        else vm.history.filter { it.title.lowercase().contains(q) || it.label.lowercase().contains(q) }
    }
    val clipboard = LocalClipboardManager.current

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(horizontal = 28.dp, vertical = 18.dp)
    ) {
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            val compact = maxWidth < 746.dp
            val summary = "共 " + vm.history.size + " 条 · " + formatBytes(totalBytes)
            val actions: @Composable RowScope.() -> Unit = {
                OutlinedTextField(
                    value = vm.historyQuery,
                    onValueChange = { vm.historyQuery = it },
                    singleLine = true,
                    placeholder = { Text("搜索记录") },
                    leadingIcon = { Icon(Icons.Rounded.Search, contentDescription = null, modifier = Modifier.size(18.dp)) },
                    trailingIcon = {
                        if (vm.historyQuery.isNotEmpty()) {
                            IconButton(onClick = { vm.historyQuery = "" }, modifier = Modifier.size(28.dp)) {
                                Icon(Icons.Rounded.Clear, contentDescription = "清除", modifier = Modifier.size(16.dp))
                            }
                        }
                    },
                    shape = RoundedCornerShape(999.dp),
                    modifier = if (compact) Modifier.weight(1f) else Modifier.width(210.dp)
                )
                ExpressiveTonalButton(
                    text = "打开目录",
                    icon = Icons.Rounded.FolderOpen,
                    height = 36.dp,
                    onClick = { vm.historyAction("open_folder", path = vm.settings.save_dir) }
                )
                ExpressiveTonalButton(
                    text = "清空",
                    icon = Icons.Rounded.DeleteSweep,
                    height = 36.dp,
                    onClick = { vm.confirmClearHistory = true }
                )
            }
            if (compact) {
                Column(Modifier.fillMaxWidth().padding(bottom = 14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("下载记录", style = MaterialTheme.typography.headlineSmall, maxLines = 1)
                        Text(summary, style = MaterialTheme.typography.bodyMedium, maxLines = 1,
                            color = MaterialTheme.colorScheme.onSurfaceVariant, overflow = TextOverflow.Ellipsis)
                    }
                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp), content = actions)
                }
            } else PageHeader("下载记录", summary, actions = actions)
        }

        if (filtered.isEmpty()) {
            EmptyStateCard(
                icon = Icons.Rounded.History,
                text = if (q.isNotEmpty()) "没有匹配的下载记录" else "还没有已完成的下载记录"
            )
        } else {
            LazyColumn(
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 20.dp),
                modifier = Modifier.fillMaxSize()
            ) {
                items(filtered, key = { it.id }) { h ->
                    var available by remember(h.id, h.path) { mutableStateOf<Boolean?>(if (h.exists) true else null) }
                    LaunchedEffect(h.id, h.path) {
                        delay(150)
                        while (true) {
                            available = withContext(historyIO) { h.path.isNotBlank() && File(h.path).exists() }
                            delay(15_000)
                        }
                    }
                    val visible = h.copy(exists = available == true)
                    HistoryCard(
                        item = visible, checking = available == null,
                        supplementing = vm.supplementJobs[h.id].orEmpty(),
                        onSupplement = { kind -> vm.supplement(h, kind) },
                        onOpenFile = { vm.historyAction("open_file", path = h.path) },
                        onOpenOriginal = { vm.historyAction("open_file", path = h.source_path) },
                        onOpenFolder = { vm.historyAction("open_folder", path = h.path) },
                        onRedownload = { vm.redownload(h.url, h.id) },
                        onCopyUrl = {
                            clipboard.setText(AnnotatedString(h.url))
                            vm.showMessage("下载链接已复制")
                        },
                        onDelete = { vm.confirmDeleteHistory = visible }
                    )
                }
            }
        }
    }
}

@Composable
private fun OpenFileIcon(path: String) {
    when (path.substringAfterLast('.', "").lowercase()) {
        "mp4", "mkv", "webm", "mov", "m4v", "avi", "flv", "wmv", "mpg", "mpeg", "ts", "m2ts", "3gp",
        "mp3", "m4a", "wav", "flac", "ogg", "oga", "opus", "aac", "wma", "alac", "aiff" ->
            Icon(Icons.Rounded.PlayArrow, "播放文件", Modifier.size(21.dp))
        "jpg", "jpeg", "jfif", "png", "gif", "webp", "bmp", "tiff", "tif", "avif", "heic", "heif", "svg", "ico" ->
            Icon(Icons.Rounded.Image, "查看图片", Modifier.size(18.dp))
        else -> Icon(Icons.Rounded.Description, "打开文件", Modifier.size(18.dp))
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
private fun HistoryCard(
    item: HistoryItem,
    checking: Boolean,
    supplementing: String,
    onSupplement: (String) -> Unit,
    onOpenFile: () -> Unit,
    onOpenOriginal: () -> Unit,
    onOpenFolder: () -> Unit,
    onRedownload: () -> Unit,
    onCopyUrl: () -> Unit,
    onDelete: () -> Unit
) {
    var expanded by remember(item.id) { mutableStateOf(false) }
    var overflowing by remember(item.id, item.title) { mutableStateOf(false) }

    Surface(
        shape = RoundedCornerShape(22.dp),
        color = MaterialTheme.colorScheme.surfaceContainer,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.45f)),
        modifier = Modifier
            .fillMaxWidth()
            .animateContentSize(spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessMediumLow))
    ) {
        Row(
            modifier = Modifier.padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            RemoteThumbnail(
                url = item.thumbnail,
                label = item.label,
                modifier = Modifier.width(108.dp).height(62.dp).clip(RoundedCornerShape(14.dp))
            )

            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        text = item.title.ifBlank { item.url },
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                        maxLines = if (expanded) 5 else 1,
                        overflow = TextOverflow.Ellipsis,
                        onTextLayout = { res -> if (!expanded) overflowing = res.hasVisualOverflow },
                        modifier = Modifier
                            .weight(1f)
                            .clickable(enabled = expanded || overflowing) { expanded = !expanded }
                    )
                    if (expanded || overflowing) {
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerHighest,
                            modifier = Modifier.clickable { expanded = !expanded }
                        ) {
                            Text(
                                text = if (expanded) "收起" else "展开",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                }

                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    if (item.label.isNotBlank()) {
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = MaterialTheme.colorScheme.secondaryContainer
                        ) {
                            Text(
                                item.label,
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onSecondaryContainer,
                                modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp)
                            )
                        }
                    }
                    if (item.size > 0L) {
                        Text(formatBytes(item.size), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Text(formatFinishedTime(item.finished_at), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (!checking && !item.exists) {
                        Text("文件或磁盘不可用", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
                    }
                }
                if (supplementing.isNotBlank()) {
                    Text(if (supplementing == "cover") "正在保存封面…" else "正在补下字幕…",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                } else if (item.subtitle_warning.isNotBlank()) {
                    Text(item.subtitle_warning, style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (item.exists && item.can_supplement) {
                        TextButton(onClick = { onSupplement("subtitle") },
                            contentPadding = PaddingValues(horizontal = 6.dp, vertical = 2.dp)) {
                            Icon(Icons.Rounded.Subtitles, null, Modifier.size(16.dp))
                            Spacer(Modifier.width(6.dp))
                            Text("补下字幕")
                        }
                    }
                }
            }

            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                if (item.exists) {
                    FilledTonalIconButton(onClick = onOpenFile, modifier = Modifier.size(35.dp)) {
                        OpenFileIcon(item.path)
                    }
                    FilledTonalIconButton(onClick = onOpenFolder, modifier = Modifier.size(35.dp)) {
                        Icon(Icons.Rounded.FolderOpen, contentDescription = "定位文件夹", modifier = Modifier.size(17.dp))
                    }
                }
                IconButton(onClick = onRedownload, modifier = Modifier.size(35.dp)) {
                    Icon(Icons.Rounded.Refresh, contentDescription = "重新下载", modifier = Modifier.size(18.dp))
                }
                IconButton(onClick = onCopyUrl, modifier = Modifier.size(35.dp)) {
                    Icon(Icons.Rounded.ContentCopy, contentDescription = "复制链接", modifier = Modifier.size(17.dp))
                }
                if (item.can_supplement && item.exists) {
                    var more by remember { mutableStateOf(false) }
                    Box {
                        IconButton(onClick = { more = true }, modifier = Modifier.size(35.dp)) {
                            if (supplementing.isNotBlank()) CircularProgressIndicator(Modifier.size(17.dp), strokeWidth = 2.dp)
                            else Icon(Icons.Rounded.MoreVert, "字幕、封面和删除", Modifier.size(19.dp))
                        }
                        DropdownMenu(expanded = more, onDismissRequest = { more = false }) {
                            if (item.source_path.isNotBlank()) {
                                DropdownMenuItem(text = { Text("打开转码前的原片") },
                                    leadingIcon = { Icon(Icons.Rounded.VideoFile, null) },
                                    onClick = { more = false; onOpenOriginal() })
                            }
                            DropdownMenuItem(text = { Text("补下字幕") }, enabled = supplementing.isBlank(),
                                leadingIcon = { Icon(Icons.Rounded.Subtitles, null) },
                                onClick = { more = false; onSupplement("subtitle") })
                            DropdownMenuItem(text = { Text("保存封面") }, enabled = supplementing.isBlank(),
                                leadingIcon = { Icon(Icons.Rounded.Image, null) },
                                onClick = { more = false; onSupplement("cover") })
                            HorizontalDivider()
                            DropdownMenuItem(text = { Text("删除记录", color = MaterialTheme.colorScheme.error) },
                                enabled = supplementing.isBlank(), leadingIcon = { Icon(Icons.Rounded.DeleteOutline, null) },
                                onClick = { more = false; onDelete() })
                        }
                    }
                } else {
                    IconButton(onClick = onDelete, modifier = Modifier.size(35.dp)) {
                        Icon(Icons.Rounded.DeleteOutline, contentDescription = "删除记录", tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(18.dp))
                    }
                }
            }
        }
    }
}

@Composable
fun GlobalConfirmationDialogs(vm: AppViewModel) {
    // 1. 取消任务确认
    val cancelTarget = vm.confirmCancelTask
    if (cancelTarget != null) {
        AlertDialog(
            onDismissRequest = { vm.confirmCancelTask = null },
            shape = RoundedCornerShape(26.dp),
            title = { Text("取消下载任务") },
            text = { Text("确定取消「${cancelTarget.title}」吗？未下载完成的临时分片将被清理。") },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                    onClick = {
                        vm.taskAction("cancel", cancelTarget.id)
                        vm.confirmCancelTask = null
                    }
                ) { Text("确定取消") }
            },
            dismissButton = {
                TextButton(onClick = { vm.confirmCancelTask = null }) { Text("返回") }
            }
        )
    }

    // 2. 删除单条历史记录确认
    val delHist = vm.confirmDeleteHistory
    if (delHist != null) {
        var alsoDeleteFile by remember(delHist.id) { mutableStateOf(false) }
        AlertDialog(
            onDismissRequest = { vm.confirmDeleteHistory = null },
            shape = RoundedCornerShape(26.dp),
            title = { Text("删除下载记录") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Text("确定删除「${delHist.title}」的下载记录吗？")
                    if (delHist.exists) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.clickable { alsoDeleteFile = !alsoDeleteFile }
                        ) {
                            Checkbox(checked = alsoDeleteFile, onCheckedChange = { alsoDeleteFile = it })
                            Text(if (delHist.source_path.isBlank()) "同时从磁盘删除本地已下载文件" else "同时删除成品，保留原片和附件", style = MaterialTheme.typography.bodyMedium)
                        }
                    }
                }
            },
            confirmButton = {
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                    onClick = {
                        vm.historyAction("delete", id = delHist.id, deleteFile = alsoDeleteFile)
                        vm.confirmDeleteHistory = null
                    }
                ) { Text("删除") }
            },
            dismissButton = {
                TextButton(onClick = { vm.confirmDeleteHistory = null }) { Text("取消") }
            }
        )
    }

    // 3. 清空全部历史记录确认
    if (vm.confirmClearHistory) {
        AlertDialog(
            onDismissRequest = { vm.confirmClearHistory = false },
            shape = RoundedCornerShape(26.dp),
            title = { Text("清空下载记录") },
            text = { Text("只清除列表记录，不会删除磁盘上已下载好的任何本地文件。") },
            confirmButton = {
                Button(
                    onClick = {
                        vm.historyAction("clear")
                        vm.confirmClearHistory = false
                    }
                ) { Text("确定清空") }
            },
            dismissButton = {
                TextButton(onClick = { vm.confirmClearHistory = false }) { Text("取消") }
            }
        )
    }
}
