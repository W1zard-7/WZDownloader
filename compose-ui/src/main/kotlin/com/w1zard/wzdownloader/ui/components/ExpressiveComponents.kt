package com.w1zard.wzdownloader.ui.components

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.w1zard.wzdownloader.api.CoreClient
import com.w1zard.wzdownloader.api.TaskItem
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import kotlin.math.ln
import kotlin.math.pow

fun formatBytes(bytes: Long): String {
    if (bytes <= 0L) return "0 B"
    if (bytes < 1024L) return "$bytes B"
    val units = arrayOf("KB", "MB", "GB", "TB")
    val exp = (ln(bytes.toDouble()) / ln(1024.0)).toInt().coerceIn(1, 4)
    val value = bytes / 1024.0.pow(exp.toDouble())
    return String.format("%.1f %s", value, units[exp - 1])
}

fun formatSpeed(bytesPerSec: Double): String {
    if (bytesPerSec <= 1.0) return "0 B/s"
    return "${formatBytes(bytesPerSec.toLong())}/s"
}

fun formatDuration(seconds: Double): String {
    val s = seconds.toLong()
    if (s <= 0L) return ""
    val h = s / 3600
    val m = (s % 3600) / 60
    val sec = s % 60
    return if (h > 0) String.format("%d:%02d:%02d", h, m, sec) else String.format("%d:%02d", m, sec)
}

fun formatEta(seconds: Long?): String {
    val s = seconds ?: return ""
    if (s < 0) return ""
    if (s < 60) return "${s}秒"
    val m = s / 60
    val sec = s % 60
    if (m < 60) return "${m}分${sec}秒"
    return "${m / 60}小时${m % 60}分"
}

fun formatFinishedTime(epochSec: Double): String {
    if (epochSec <= 0.0) return ""
    val diff = (System.currentTimeMillis() / 1000L) - epochSec.toLong()
    return when {
        diff < 60 -> "刚刚"
        diff < 3600 -> "${diff / 60} 分钟前"
        diff < 86400 -> "${diff / 3600} 小时前"
        else -> runCatching {
            Instant.ofEpochSecond(epochSec.toLong())
                .atZone(ZoneId.systemDefault())
                .format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm"))
        }.getOrDefault("")
    }
}

/**
 * Google Material 3 Expressive 标志性按压形状形变主按钮（静止全圆角胶囊 -> 按压弹性形变为 12.dp 方圆角）
 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun ExpressivePrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    loading: Boolean = false,
    height: Dp = 44.dp
) {
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val radius by animateDpAsState(
        targetValue = if (isPressed) 12.dp else (height / 2),
        animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
    )
    val scale by animateFloatAsState(
        targetValue = if (isPressed) 0.97f else 1f,
        animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
    )
    val safeRadius = radius.coerceAtLeast(0.dp)
    val safeScale = scale.coerceIn(0.85f, 1.15f)

    Button(
        onClick = onClick,
        enabled = enabled && !loading,
        interactionSource = interactionSource,
        shape = RoundedCornerShape(safeRadius),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 0.dp),
        modifier = modifier
            .height(height)
            .graphicsLayer { scaleX = safeScale; scaleY = safeScale }
    ) {
        if (loading) {
            LoadingIndicator(
                modifier = Modifier.size(20.dp),
                color = MaterialTheme.colorScheme.onPrimary
            )
            Spacer(Modifier.width(8.dp))
        } else if (icon != null) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(7.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1)
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun ExpressiveTonalButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    loading: Boolean = false,
    height: Dp = 44.dp
) {
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val radius by animateDpAsState(
        targetValue = if (isPressed) 12.dp else (height / 2),
        animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
    )
    val scale by animateFloatAsState(
        targetValue = if (isPressed) 0.97f else 1f,
        animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
    )
    val safeRadius = radius.coerceAtLeast(0.dp)
    val safeScale = scale.coerceIn(0.85f, 1.15f)

    FilledTonalButton(
        onClick = onClick,
        enabled = enabled && !loading,
        interactionSource = interactionSource,
        shape = RoundedCornerShape(safeRadius),
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 0.dp),
        modifier = modifier
            .height(height)
            .graphicsLayer { scaleX = safeScale; scaleY = safeScale }
    ) {
        if (loading) {
            LoadingIndicator(
                modifier = Modifier.size(18.dp),
                color = MaterialTheme.colorScheme.onSecondaryContainer
            )
            Spacer(Modifier.width(7.dp))
        } else if (icon != null) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(18.dp))
            Spacer(Modifier.width(6.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, maxLines = 1)
    }
}

@Composable
fun RemoteThumbnail(
    url: String,
    label: String,
    modifier: Modifier = Modifier,
    contentScale: ContentScale = ContentScale.Crop
) {
    var bitmap by remember(url) { mutableStateOf<ImageBitmap?>(null) }
    LaunchedEffect(url) {
        bitmap = if (url.startsWith("http")) CoreClient.loadRemoteImage(url) else null
    }

    Box(
        modifier = modifier.background(MaterialTheme.colorScheme.surfaceContainerHighest),
        contentAlignment = Alignment.Center
    ) {
        val bmp = bitmap
        if (bmp != null) {
            Image(
                bitmap = bmp,
                contentDescription = null,
                contentScale = contentScale,
                modifier = Modifier.fillMaxSize()
            )
        } else {
            val fallbackIcon = when {
                label == "磁力BT" || label == "BT种子" -> Icons.Rounded.Hub
                label.isNotBlank() && !Regex("^(?:\\d+P|[248]K|MP3|M4A|FLAC|P\\d+)", RegexOption.IGNORE_CASE).containsMatchIn(label) -> Icons.Rounded.InsertDriveFile
                else -> Icons.Rounded.SmartDisplay
            }
            Icon(
                imageVector = fallbackIcon,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary.copy(alpha = 0.8f),
                modifier = Modifier.size(28.dp)
            )
        }
    }
}

/**
 * Material 3 Expressive 任务卡片（内置原生 LinearWavyProgressIndicator 动态波浪进度条与弹性展开标题/报错）
 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun ExpressiveTaskCard(
    task: TaskItem,
    onPause: () -> Unit,
    onResume: () -> Unit,
    onOpenFolder: () -> Unit,
    onCancel: () -> Unit,
    onCopied: (String) -> Unit,
    modifier: Modifier = Modifier
) {
    var titleExpanded by remember(task.id) { mutableStateOf(false) }
    var errorExpanded by remember(task.id) { mutableStateOf(false) }
    var titleOverflowing by remember(task.id, task.title) { mutableStateOf(false) }
    var errorOverflowing by remember(task.id, task.error) { mutableStateOf(false) }
    val clipboard = LocalClipboardManager.current

    val pct = (task.progress.toFloat() / 100f).coerceIn(0f, 1f)
    val isActiveWave = task.status == "downloading" || task.status == "processing"

    val statusText = when (task.status) {
        "queued" -> "排队中"
        "downloading" -> if (task.phase.isNotBlank()) "下载中（${task.phase}）" else "下载中"
        "processing" -> if (task.phase.isNotBlank()) "处理中：${task.phase}" else "处理中"
        "paused" -> "已暂停"
        "error" -> task.error_stage.ifBlank { "下载" } + "失败"
        else -> task.status
    }
    val statusColor by animateColorAsState(
        when (task.status) {
            "downloading", "processing" -> MaterialTheme.colorScheme.primary
            "paused" -> MaterialTheme.colorScheme.tertiary
            "error" -> MaterialTheme.colorScheme.error
            else -> MaterialTheme.colorScheme.onSurfaceVariant
        }
    )

    Surface(
        shape = RoundedCornerShape(22.dp),
        color = MaterialTheme.colorScheme.surfaceContainer,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.45f)),
        modifier = modifier
            .fillMaxWidth()
            .animateContentSize(spring(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessMediumLow))
    ) {
        Row(
            modifier = Modifier.padding(14.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            RemoteThumbnail(
                url = task.thumbnail,
                label = task.label,
                modifier = Modifier
                    .width(108.dp)
                    .height(64.dp)
                    .clip(RoundedCornerShape(14.dp))
            )

            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(7.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.Top,
                    horizontalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Text(
                        text = task.title.ifBlank { task.url },
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                        maxLines = if (titleExpanded) 6 else 1,
                        overflow = TextOverflow.Ellipsis,
                        onTextLayout = { res ->
                            if (!titleExpanded) titleOverflowing = res.hasVisualOverflow
                        },
                        modifier = Modifier
                            .weight(1f)
                            .clickable(enabled = titleExpanded || titleOverflowing) {
                                titleExpanded = !titleExpanded
                            }
                    )
                    if (titleExpanded || titleOverflowing) {
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = MaterialTheme.colorScheme.surfaceContainerHighest,
                            modifier = Modifier.clickable { titleExpanded = !titleExpanded }
                        ) {
                            Text(
                                text = if (titleExpanded) "收起" else "展开",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.primary,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                            )
                        }
                    }
                }

                // Material 3 Expressive 动态波浪进度条 (下载中动态波浪，暂停/排队平滑直线)
                if (isActiveWave) {
                    if (task.status == "processing" || (task.total <= 0L && task.progress <= 0.1)) {
                        LinearWavyProgressIndicator(
                            modifier = Modifier.fillMaxWidth().height(10.dp)
                        )
                    } else {
                        LinearWavyProgressIndicator(
                            progress = { pct },
                            modifier = Modifier.fillMaxWidth().height(10.dp)
                        )
                    }
                } else {
                    LinearProgressIndicator(
                        progress = { pct },
                        color = if (task.status == "error") MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
                        trackColor = MaterialTheme.colorScheme.surfaceContainerHighest,
                        modifier = Modifier.fillMaxWidth().height(6.dp).clip(RoundedCornerShape(999.dp))
                    )
                }

                FlowRow(
                    itemVerticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp), verticalArrangement = Arrangement.spacedBy(3.dp)
                ) {
                    if (task.status !in listOf("processing", "queued") && (task.status != "error" || task.progress > 0)) Text(
                        text = String.format("%.1f%%", task.progress),
                        style = MaterialTheme.typography.labelMedium,
                        fontWeight = FontWeight.Bold,
                        color = MaterialTheme.colorScheme.onSurface
                    )
                    if (task.label.isNotBlank()) {
                        Surface(
                            shape = RoundedCornerShape(8.dp),
                            color = MaterialTheme.colorScheme.primaryContainer
                        ) {
                            Text(
                                text = task.label,
                                style = MaterialTheme.typography.labelSmall,
                                fontWeight = FontWeight.SemiBold,
                                color = MaterialTheme.colorScheme.onPrimaryContainer,
                                modifier = Modifier.padding(horizontal = 7.dp, vertical = 2.dp)
                            )
                        }
                    }
                    Text(
                        text = statusText,
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.Medium,
                        color = statusColor
                    )
                    if (task.total > 0L) {
                        Text(
                            text = "${formatBytes(task.downloaded)} / ${formatBytes(task.total)}",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant
                        )
                    }
                    if (task.status == "downloading" && task.speed > 1.0) {
                        Text(
                            text = formatSpeed(task.speed),
                            style = MaterialTheme.typography.bodySmall,
                            fontWeight = FontWeight.SemiBold,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }
                    if (task.status == "downloading" && task.eta != null) {
                        val etaStr = formatEta(task.eta)
                        if (etaStr.isNotBlank()) {
                            Text(
                                text = "剩余 $etaStr",
                                style = MaterialTheme.typography.bodySmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }

                if (task.status == "error" && task.error.isNotBlank()) {
                    Row(
                        verticalAlignment = Alignment.Top,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Text(
                            text = task.error,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.error,
                            maxLines = if (errorExpanded) 8 else 1,
                            overflow = TextOverflow.Ellipsis,
                            onTextLayout = { res ->
                                if (!errorExpanded) errorOverflowing = res.hasVisualOverflow
                            },
                            modifier = Modifier
                                .weight(1f)
                                .clickable(enabled = errorExpanded || errorOverflowing) {
                                    errorExpanded = !errorExpanded
                                }
                        )
                        if (errorExpanded || errorOverflowing) {
                            Surface(
                                shape = RoundedCornerShape(999.dp),
                                color = MaterialTheme.colorScheme.errorContainer,
                                modifier = Modifier.clickable { errorExpanded = !errorExpanded }
                            ) {
                                Text(
                                    text = if (errorExpanded) "收起" else "展开",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onErrorContainer,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                                )
                            }
                        }
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = MaterialTheme.colorScheme.errorContainer,
                            modifier = Modifier.clickable {
                                clipboard.setText(AnnotatedString(task.error))
                                onCopied("错误信息已复制")
                            }
                        ) {
                            Text(
                                text = "复制",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onErrorContainer,
                                modifier = Modifier.padding(horizontal = 8.dp, vertical = 2.dp)
                            )
                        }
                    }
                }
            }

            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                if (task.status == "downloading" || task.status == "queued") {
                    FilledTonalIconButton(onClick = onPause, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Rounded.Pause, contentDescription = "暂停", modifier = Modifier.size(18.dp))
                    }
                }
                if (task.status == "paused") {
                    FilledTonalIconButton(onClick = onResume, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Rounded.PlayArrow, contentDescription = "继续", modifier = Modifier.size(19.dp))
                    }
                }
                if (task.status == "error") {
                    FilledTonalIconButton(onClick = onResume, modifier = Modifier.size(36.dp)) {
                        Icon(Icons.Rounded.Refresh, contentDescription = "重试", modifier = Modifier.size(18.dp))
                    }
                }
                FilledTonalIconButton(onClick = onOpenFolder, modifier = Modifier.size(36.dp)) {
                    Icon(Icons.Rounded.FolderOpen, contentDescription = "打开目录", modifier = Modifier.size(18.dp))
                }
                if (task.status != "processing") {
                    IconButton(onClick = onCancel, modifier = Modifier.size(36.dp)) {
                        Icon(
                            Icons.Rounded.Close,
                            contentDescription = "取消任务",
                            tint = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.size(18.dp)
                        )
                    }
                }
            }
        }
    }
}

@Composable
fun PageHeader(
    title: String,
    subtitle: String,
    stacked: Boolean = false,
    actions: @Composable RowScope.() -> Unit = {}
) {
    if (stacked) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(bottom = 16.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            Text(title, style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.onBackground)
            Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    } else {
        Row(
            modifier = Modifier.fillMaxWidth().padding(bottom = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(title, style = MaterialTheme.typography.headlineSmall, color = MaterialTheme.colorScheme.onBackground)
                    if (subtitle.isNotBlank()) {
                        Text(
                            subtitle,
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.padding(bottom = 2.dp)
                        )
                    }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically, content = actions)
        }
    }
}

@Composable
fun EmptyStateCard(icon: ImageVector, text: String) {
    Surface(
        shape = RoundedCornerShape(24.dp),
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.35f)),
        modifier = Modifier.fillMaxWidth()
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(vertical = 52.dp, horizontal = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.secondaryContainer,
                modifier = Modifier.size(56.dp)
            ) {
                Box(contentAlignment = Alignment.Center) {
                    Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.onSecondaryContainer, modifier = Modifier.size(28.dp))
                }
            }
            Text(text, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
