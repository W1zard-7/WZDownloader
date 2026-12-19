package com.w1zard.wzdownloader.ui.screens

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.Star
import androidx.compose.material.icons.rounded.StarBorder
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.FolderOpen
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.api.AppSettings
import com.w1zard.wzdownloader.api.ParsedMedia
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import java.awt.Frame
import java.io.File

internal fun defaultDownloadFolder(settings: AppSettings, choice: String): String {
    val category = if (settings.auto_classify) when (choice.substringBefore(':')) {
        "v" -> "视频"
        "a" -> "音频"
        "img" -> "图片"
        else -> ""
    } else ""
    return if (category.isEmpty()) settings.save_dir else File(settings.save_dir, category).path
}

@Composable
internal fun DownloadDestination(
    vm: AppViewModel, media: ParsedMedia?, slideCount: Int, parent: Frame?, modifier: Modifier = Modifier,
    choice: String = vm.selectedQuality
) {
    val settings = vm.settings
    val last = settings.last_download_dir
    val useLast = vm.destination != null
    val favorites = settings.favorite_dirs
    val default = defaultDownloadFolder(settings, choice)
    val folder = vm.destination ?: default
    val pinned = favorites.any { it.equals(folder, ignoreCase = true) }
    val path = if (media != null && choice == "img:all" && settings.batch_subfolder && slideCount > 1) {
        val name = media.title.replace(Regex("""[\p{Cntrl}\\/:*?"<>|]+"""), "_")
            .trim(' ', '.', '_').take(80).ifEmpty { "batch_download" }
        File(folder, name).path
    } else folder
    var expanded by remember { mutableStateOf(false) }
    Box(modifier) {
        Surface(
            onClick = { expanded = true },
            color = MaterialTheme.colorScheme.surfaceContainerHigh,
            shape = RoundedCornerShape(16.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Icon(Icons.Rounded.FolderOpen, null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.primary)
                Column(Modifier.weight(1f)) {
                    Text(if (useLast && pinned) "保存至 · 常用目录" else if (useLast) "保存至 · 上次位置" else "保存至 · 设置默认位置",
                        style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary,
                        maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(path, style = MaterialTheme.typography.bodySmall, maxLines = 1,
                        overflow = TextOverflow.MiddleEllipsis)
                }
                Icon(Icons.Rounded.ExpandMore, "选择下载位置", Modifier.size(18.dp))
            }
        }
        DropdownMenu(expanded, { expanded = false }, modifier = Modifier.width(336.dp)) {
            listOf(true, false).forEach { isLast ->
                val enabled = !isLast || last.isNotBlank()
                DropdownMenuItem(
                    text = {
                        Column(Modifier.padding(vertical = 6.dp)) {
                            Text(if (isLast) "上次下载位置" else "设置默认位置")
                            Text(if (isLast) last.ifBlank { "尚未选择过文件夹" } else default,
                                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 3, overflow = TextOverflow.Ellipsis)
                        }
                    },
                    trailingIcon = {
                        if (useLast == isLast) Icon(Icons.Rounded.Check, "当前选中", tint = MaterialTheme.colorScheme.primary)
                    },
                    enabled = enabled,
                    onClick = {
                        expanded = false
                        if (isLast != useLast) vm.chooseDestination(isLast)
                    }
                )
            }
            HorizontalDivider()
            if (favorites.isNotEmpty()) {
                Text("常用目录", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
                favorites.forEach { favorite ->
                    DropdownMenuItem(
                        text = { Text(favorite, maxLines = 2, overflow = TextOverflow.MiddleEllipsis,
                            style = MaterialTheme.typography.bodyMedium) },
                        trailingIcon = {
                            IconButton(onClick = { vm.toggleFavorite(favorite) }, modifier = Modifier.size(32.dp)) {
                                Icon(Icons.Rounded.Star, "取消固定", Modifier.size(17.dp), tint = MaterialTheme.colorScheme.primary)
                            }
                        },
                        onClick = {
                            expanded = false
                            // A category folder can be pinned before the first download has created it.
                            if (favorite.equals(default, true)) vm.chooseDestination(false)
                            else vm.chooseDestination(true, favorite)
                        })
                }
                HorizontalDivider()
            }
            DropdownMenuItem(
                text = {
                    Column {
                        Text(if (pinned) "取消固定当前目录" else "固定当前目录")
                        if (folder != path) Text(folder, style = MaterialTheme.typography.bodySmall,
                            maxLines = 2, overflow = TextOverflow.MiddleEllipsis)
                    }
                },
                leadingIcon = { Icon(if (pinned) Icons.Rounded.Star else Icons.Rounded.StarBorder, null) },
                onClick = { vm.toggleFavorite(folder) })
            DropdownMenuItem(
                text = { Text("选择其他文件夹…") },
                leadingIcon = { Icon(Icons.Rounded.FolderOpen, null) },
                onClick = {
                    expanded = false
                    vm.pickDownloadDirectory(parent, setDefault = false)
                }
            )
        }
    }
}
