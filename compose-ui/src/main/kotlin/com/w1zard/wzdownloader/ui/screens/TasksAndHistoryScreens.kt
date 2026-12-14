package com.w1zard.wzdownloader.ui.screens

import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.api.HistoryItem
import com.w1zard.wzdownloader.ui.components.*
import com.w1zard.wzdownloader.viewmodel.AppViewModel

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
        PageHeader(
            title = "任务列表",
            subtitle = "$running 个进行中 · $queued 个排队 · $paused 个暂停",
            actions = {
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
        )

        if (vm.tasks.isEmpty()) {
            EmptyStateCard(icon = Icons.Rounded.FormatListBulleted, text = "暂无下载任务，去「新建下载」添加链接吧")
        } else {
            LazyColumn(
                verticalArrangement = Arrangement.spacedBy(10.dp),
                contentPadding = PaddingValues(bottom = 20.dp),
                modifier = Modifier.fillMaxSize()
            ) {
                items(vm.tasks, key = { it.id }) { t ->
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
    val totalBytes = remember(vm.history.size) { vm.history.sumOf { it.size } }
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
        PageHeader(
            title = "下载记录",
            subtitle = "共 ${vm.history.size} 条 · ${formatBytes(totalBytes)}",
            actions = {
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
                    modifier = Modifier.width(210.dp)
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
        )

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
                    HistoryCard(
                        item = h,
                        onOpenFile = { vm.historyAction("open_file", path = h.path) },
                        onOpenFolder = { vm.historyAction("open_folder", path = h.path) },
                        onRedownload = { vm.redownload(h.url) },
                        onCopyUrl = {
                            clipboard.setText(AnnotatedString(h.url))
                            vm.showMessage("下载链接已复制")
                        },
                        onDelete = { vm.confirmDeleteHistory = h }
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
private fun HistoryCard(
    item: HistoryItem,
    onOpenFile: () -> Unit,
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
                    if (!item.exists) {
                        Text("文件已移动或删除", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.error)
                    }
                }
            }

            Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                if (item.exists) {
                    FilledTonalIconButton(onClick = onOpenFile, modifier = Modifier.size(35.dp)) {
                        Icon(Icons.Rounded.OpenInNew, contentDescription = "打开文件", modifier = Modifier.size(17.dp))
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
                IconButton(onClick = onDelete, modifier = Modifier.size(35.dp)) {
                    Icon(Icons.Rounded.DeleteOutline, contentDescription = "删除记录", tint = MaterialTheme.colorScheme.error, modifier = Modifier.size(18.dp))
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
                            Text("同时从磁盘删除本地已下载文件", style = MaterialTheme.typography.bodyMedium)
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
