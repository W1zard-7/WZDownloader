package com.w1zard.wzdownloader.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.PlaylistPlay
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.blur
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.input.key.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.w1zard.wzdownloader.api.CoreClient
import com.w1zard.wzdownloader.api.MediaOption
import com.w1zard.wzdownloader.api.ParsedMedia
import com.w1zard.wzdownloader.ui.components.*
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import com.w1zard.wzdownloader.viewmodel.NavPage
import com.w1zard.wzdownloader.window.NativeWin32
import com.w1zard.wzdownloader.window.downloadDropTarget
import kotlinx.coroutines.launch
import java.awt.Frame

@OptIn(ExperimentalMaterial3ExpressiveApi::class, ExperimentalLayoutApi::class)
@Composable
fun NewDownloadScreen(
    vm: AppViewModel,
    awtFrame: Frame?
) {
    val scrollState = rememberScrollState()
    val inputFocus = remember { FocusRequester() }
    var dragging by remember { mutableStateOf(false) }
    val magnet = vm.magnetPreview
    val magnetError = vm.magnetError
    val isDirectHint = remember(vm.urlInput) { vm.looksLikeDirectInput(vm.urlInput) }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(scrollState)
            .padding(horizontal = 28.dp, vertical = 18.dp)
    ) {
        var showFormats by remember { mutableStateOf(false) }
        PageHeader(title = "新建下载", subtitle = "", actions = {
            TextButton(onClick = { showFormats = !showFormats }) {
                Text(if (showFormats) "收起说明" else "支持哪些链接")
                Icon(if (showFormats) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore, null, Modifier.size(18.dp))
            }
        })
        AnimatedVisibility(showFormats) {
            Text("支持 B 站、YouTube（含 Shorts）、抖音、X 和 Instagram 的视频或图片，以及磁力链接、BT 种子、迅雷链接和文件直链。多条链接可用 TXT 导入。",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(bottom = 16.dp))
        }

        // Material 3 Expressive 大圆角输入操作容器
        Surface(
            shape = RoundedCornerShape(28.dp),
            color = MaterialTheme.colorScheme.surfaceContainer,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(
                modifier = Modifier.padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    OutlinedTextField(
                        value = vm.urlInput,
                        colors = if (dragging) OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = MaterialTheme.colorScheme.primary,
                            unfocusedBorderColor = MaterialTheme.colorScheme.primary,
                            focusedContainerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = .4f),
                            unfocusedContainerColor = MaterialTheme.colorScheme.primaryContainer.copy(alpha = .4f)
                        ) else OutlinedTextFieldDefaults.colors(),
                        onValueChange = vm::editUrl,
                        readOnly = magnet != null,
                        singleLine = true,
                        shape = RoundedCornerShape(999.dp),
                        leadingIcon = {
                            Icon(Icons.Rounded.Link, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        },
                        trailingIcon = {
                            if (magnet == null) Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(end = 4.dp)) {
                                if (vm.urlInput.isNotEmpty()) {
                                    IconButton(onClick = { vm.editUrl("") }, modifier = Modifier.size(34.dp)) {
                                        Icon(Icons.Rounded.Clear, contentDescription = "清空", modifier = Modifier.size(18.dp))
                                    }
                                }
                                IconButton(onClick = { vm.pasteAndSubmit() }, modifier = Modifier.size(36.dp)) {
                                    Icon(Icons.Rounded.ContentPaste, contentDescription = "粘贴并开始", modifier = Modifier.size(18.dp))
                                }
                            }
                        },
                        placeholder = {
                            Text(
                                if (dragging) "松开鼠标填入链接" else "粘贴或拖入链接，按回车开始",
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                        },
                        modifier = Modifier
                            .weight(1f)
                            .focusRequester(inputFocus)
                            .downloadDropTarget(hover = { dragging = it }) { drop ->
                                if (drop.files.isNotEmpty()) {
                                    vm.acceptDrop(drop.files, "")
                                    true
                                } else {
                                    val filled = vm.fillDroppedLinks(drop.links)
                                    if (filled && drop.links.size == 1) inputFocus.requestFocus()
                                    filled
                                }
                            }
                            .onPreviewKeyEvent { ev ->
                                if (ev.type == KeyEventType.KeyDown && (ev.key == Key.Enter || ev.key == Key.NumPadEnter)) {
                                    vm.submitUrl()
                                    true
                                } else false
                            }
                    )

                    if (magnet != null) {
                        ExpressiveTonalButton(
                            text = if (vm.cancellingMagnet) "取消中" else "取消获取",
                            icon = Icons.Rounded.Close,
                            height = 50.dp,
                            onClick = vm::cancelMagnet
                        )
                    } else {
                        ExpressivePrimaryButton(
                            text = when {
                                vm.isParsing -> "解析中"
                                magnetError != null -> "重新获取"
                                isDirectHint && !vm.urlInput.contains("magnet:", true) &&
                                    !vm.urlInput.contains(".torrent", true) -> "立即下载"
                                else -> "解析 / 直下"
                            },
                            icon = when {
                                magnetError != null -> Icons.Rounded.Refresh
                                isDirectHint -> Icons.Rounded.Download
                                else -> Icons.Rounded.TravelExplore
                            },
                            loading = vm.isParsing,
                            height = 50.dp,
                            onClick = { vm.submitUrl() }
                        )
                    }
                }

                Row(
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    ExpressiveTonalButton(
                        text = "打开 BT 种子 (.torrent)",
                        icon = Icons.Rounded.Hub,
                        height = 38.dp,
                        onClick = {
                            val files = NativeWin32.chooseFiles(
                                parent = awtFrame,
                                title = "选择 BT 种子文件 (.torrent)",
                                initialDir = vm.settings.save_dir,
                                extFilter = "*.torrent",
                                multiple = true
                            )
                            vm.addTorrentFiles(files)
                        }
                    )
                    ExpressiveTonalButton(
                        text = "批量多行导入",
                        icon = Icons.Rounded.PlaylistAdd,
                        height = 38.dp,
                        onClick = { vm.batchDraft = ""; vm.showBatchDialog = true }
                    )
                }
            }
        }

        val hint = when {
            magnet != null -> {
                val phase = if (magnet.connections == 0) "正在查找磁力节点" else "正在获取文件清单"
                "$phase · 已连接 " + magnet.connections + " 个节点 · " + magnet.elapsed + " / " + magnet.limit + " 秒"
            }
            magnetError != null -> magnetError
            vm.isParsing -> "正在解析链接或获取文件清单，请稍候…"
            vm.waitingLinks > 0 -> "还有 " + vm.waitingLinks + " 条链接等待解析。开始下载或清空当前链接后自动继续。"
            else -> "拖到输入框自动填写，拖到窗口其他位置直接解析。"
        }
        Text(
            hint,
            style = MaterialTheme.typography.bodySmall,
            color = when {
                magnetError != null -> MaterialTheme.colorScheme.error
                magnet != null -> MaterialTheme.colorScheme.primary
                else -> MaterialTheme.colorScheme.onSurfaceVariant
            },
            modifier = Modifier.padding(top = 8.dp, start = 6.dp)
        )

        // 解析结果画质与多图预览大卡片
        val media = vm.parsedMedia
        AnimatedVisibility(visible = media != null) {
            if (media != null) {
                ParsedMediaPreviewCard(
                    media = media,
                    awtFrame = awtFrame,
                    vm = vm,
                    modifier = Modifier.padding(top = 16.dp)
                )
            }
        }

        // 进行中 / 最近任务预览区
        Spacer(Modifier.height(22.dp))
        Row(
            modifier = Modifier.fillMaxWidth().padding(bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            Row(verticalAlignment = Alignment.Bottom, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("进行中", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onBackground)
                Text("最近的任务队列", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            TextButton(onClick = { vm.currentPage = NavPage.TASKS }) {
                Text("查看全部 (${vm.tasks.size})")
                Spacer(Modifier.width(4.dp))
                Icon(Icons.Rounded.ArrowForward, contentDescription = null, modifier = Modifier.size(16.dp))
            }
        }

        if (vm.tasks.isEmpty()) {
            EmptyStateCard(icon = Icons.Rounded.DownloadDone, text = "当前没有进行中的任务，粘贴任意链接即可开始下载")
        } else {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                vm.newestTasksFirst.take(4).forEach { t ->
                    key(t.id) {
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

    // 多图/高清原图全屏预览灯箱
    if (vm.showLightbox && vm.parsedMedia != null) {
        MediaLightboxDialog(vm = vm)
    }

    // 批量导入弹窗
    if (vm.showBatchDialog) {
        BatchImportDialog(vm = vm, awtFrame = awtFrame)
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class, ExperimentalLayoutApi::class)
@Composable
private fun ParsedMediaPreviewCard(
    media: ParsedMedia,
    awtFrame: Frame?,
    vm: AppViewModel,
    modifier: Modifier = Modifier
) {
    val slides = remember(media, vm.selectedQuality) { vm.previewSlides(media) }
    val selOpt = media.options.find { it.value == vm.selectedQuality } ?: media.options.firstOrNull()
    val activeSlide = if (slides.isNotEmpty()) {
        val found = slides.indexOfFirst { it.value == vm.selectedQuality }
        if (found >= 0) slides[found] else slides[vm.previewSlideIdx.coerceIn(0, slides.lastIndex)]
    } else selOpt

    val activeThumb = (activeSlide?.thumbnail?.ifBlank { if (activeSlide.kind == "image") activeSlide.direct_url else "" })
        ?.ifBlank { media.thumbnail } ?: media.thumbnail

    BoxWithConstraints(modifier = modifier.fillMaxWidth()) {
        val isNarrow = maxWidth < 680.dp

        Surface(
            shape = RoundedCornerShape(28.dp),
            color = MaterialTheme.colorScheme.surfaceContainerLow,
            border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.55f)),
            modifier = Modifier.fillMaxWidth()
        ) {
            if (isNarrow) {
                Column(modifier = Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    PreviewThumbnailBox(
                        thumbUrl = activeThumb,
                        durationSec = media.duration,
                        slideIdx = vm.previewSlideIdx,
                        slideCount = slides.size,
                        onPrev = { vm.stepSlide(-1) },
                        onNext = { vm.stepSlide(1) },
                        onOpenLightbox = { vm.showLightbox = true },
                        modifier = Modifier.fillMaxWidth().height(210.dp)
                    )
                    PreviewMetaSelector(media, slides, selOpt, vm, awtFrame)
                }
            } else {
                Row(
                    modifier = Modifier.padding(18.dp),
                    horizontalArrangement = Arrangement.spacedBy(20.dp),
                    verticalAlignment = Alignment.Top
                ) {
                    PreviewThumbnailBox(
                        thumbUrl = activeThumb,
                        durationSec = media.duration,
                        slideIdx = vm.previewSlideIdx,
                        slideCount = slides.size,
                        onPrev = { vm.stepSlide(-1) },
                        onNext = { vm.stepSlide(1) },
                        onOpenLightbox = { vm.showLightbox = true },
                        modifier = Modifier.width(290.dp).height(220.dp)
                    )
                    Box(modifier = Modifier.weight(1f)) {
                        PreviewMetaSelector(media, slides, selOpt, vm, awtFrame)
                    }
                }
            }
        }
    }
}

@Composable
private fun PreviewThumbnailBox(
    thumbUrl: String,
    durationSec: Double,
    slideIdx: Int,
    slideCount: Int,
    onPrev: () -> Unit,
    onNext: () -> Unit,
    onOpenLightbox: () -> Unit,
    modifier: Modifier = Modifier
) {
    Box(
        modifier = modifier
            .clip(RoundedCornerShape(20.dp))
            .background(Color(0xFF0B0D13))
            .clickable(enabled = thumbUrl.isNotBlank()) { onOpenLightbox() },
        contentAlignment = Alignment.Center
    ) {
        if (thumbUrl.isNotBlank()) {
            RemoteThumbnail(
                url = thumbUrl,
                label = "",
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize().blur(18.dp)
            )
            Box(Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.35f)))
            RemoteThumbnail(
                url = thumbUrl,
                label = "",
                contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxSize()
            )
        } else {
            Icon(Icons.Rounded.Movie, contentDescription = null, tint = Color.White.copy(alpha = 0.6f), modifier = Modifier.size(42.dp))
        }

        if (slideCount > 1) {
            Surface(
                shape = RoundedCornerShape(999.dp),
                color = Color.Black.copy(alpha = 0.68f),
                modifier = Modifier.align(Alignment.TopStart).padding(10.dp)
            ) {
                Text(
                    "P${(slideIdx + 1).coerceIn(1, slideCount)} / $slideCount",
                    style = MaterialTheme.typography.labelSmall,
                    color = Color.White,
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp)
                )
            }
            FilledTonalIconButton(
                onClick = onPrev,
                modifier = Modifier.align(Alignment.CenterStart).padding(start = 8.dp).size(32.dp)
            ) {
                Icon(Icons.Rounded.ChevronLeft, contentDescription = "上一张")
            }
            FilledTonalIconButton(
                onClick = onNext,
                modifier = Modifier.align(Alignment.CenterEnd).padding(end = 8.dp).size(32.dp)
            ) {
                Icon(Icons.Rounded.ChevronRight, contentDescription = "下一张")
            }
        }

        val durTxt = formatDuration(durationSec)
        if (durTxt.isNotBlank()) {
            Surface(
                shape = RoundedCornerShape(8.dp),
                color = Color.Black.copy(alpha = 0.72f),
                modifier = Modifier.align(Alignment.BottomEnd).padding(10.dp)
            ) {
                Text(
                    durTxt,
                    style = MaterialTheme.typography.labelSmall,
                    color = Color.White,
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp)
                )
            }
        }
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class, ExperimentalLayoutApi::class)
@Composable
private fun PreviewMetaSelector(
    media: ParsedMedia,
    slides: List<MediaOption>,
    selOpt: MediaOption?,
    vm: AppViewModel,
    awtFrame: Frame?
) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Text(
            text = media.title,
            style = MaterialTheme.typography.titleLarge,
            color = MaterialTheme.colorScheme.onSurface,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
            if (media.uploader.isNotBlank()) {
                Text("@${media.uploader}", style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1,
                    overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
            }
            if (media.extractor.isNotBlank()) {
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = MaterialTheme.colorScheme.secondaryContainer
                ) {
                    Text(
                        media.extractor,
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSecondaryContainer,
                        modifier = Modifier.padding(horizontal = 9.dp, vertical = 3.dp)
                    )
                }
            }
            if (media.playlist_known || vm.playlist != null) {
                FilledTonalButton(
                    onClick = vm::openPlaylist,
                    enabled = !vm.loadingPlaylist,
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 6.dp),
                    modifier = Modifier.height(34.dp)
                ) {
                    if (vm.loadingPlaylist) {
                        CircularProgressIndicator(modifier = Modifier.size(15.dp), strokeWidth = 2.dp)
                    } else {
                        Icon(Icons.AutoMirrored.Rounded.PlaylistPlay, null, modifier = Modifier.size(19.dp))
                    }
                    Spacer(Modifier.width(5.dp))
                    val count = vm.playlist?.items?.size
                    Text(if (count == null) "播放列表" else "播放列表 · $count 集",
                        style = MaterialTheme.typography.labelMedium, maxLines = 1)
                }
            }
        }

        Text(
            if (slides.size > 1) "选择下载画质 / 媒体（点击不同图集项可实时切换左侧缩略图）" else "选择下载画质 / 媒体",
            style = MaterialTheme.typography.labelMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant
        )

        FlowRow(
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
            modifier = Modifier.fillMaxWidth()
        ) {
            media.options.forEach { opt ->
                val selected = opt.value == vm.selectedQuality
                val interactionSource = remember { MutableInteractionSource() }
                val pressed by interactionSource.collectIsPressedAsState()
                val radius by animateDpAsState(
                    targetValue = when {
                        pressed -> 10.dp
                        selected -> 20.dp
                        else -> 14.dp
                    },
                    animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
                )
                val safeRadius = radius.coerceAtLeast(0.dp)

                Surface(
                    shape = RoundedCornerShape(safeRadius),
                    color = if (selected) MaterialTheme.colorScheme.primaryContainer else MaterialTheme.colorScheme.surfaceContainerHigh,
                    border = BorderStroke(
                        width = if (selected) 1.5.dp else 1.dp,
                        color = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.4f)
                    ),
                    modifier = Modifier.clickable(interactionSource = interactionSource, indication = LocalIndication.current) {
                        vm.selectedQuality = opt.value
                        val sIdx = vm.getSlideOptions(media).indexOfFirst { it.value == opt.value }
                        if (sIdx >= 0) vm.previewSlideIdx = sIdx
                    }
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 13.dp, vertical = 9.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        if (slides.size > 1 && opt.value != "img:all" && (opt.thumbnail.isNotBlank() || opt.direct_url.isNotBlank())) {
                            RemoteThumbnail(
                                url = opt.thumbnail.ifBlank { opt.direct_url },
                                label = "",
                                modifier = Modifier.size(34.dp).clip(RoundedCornerShape(8.dp))
                            )
                        }
                        Column {
                            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                if (selected) {
                                    Icon(
                                        Icons.Rounded.Check,
                                        contentDescription = null,
                                        tint = MaterialTheme.colorScheme.onPrimaryContainer,
                                        modifier = Modifier.size(15.dp)
                                    )
                                }
                                Text(
                                    opt.label,
                                    style = MaterialTheme.typography.labelLarge,
                                    color = if (selected) MaterialTheme.colorScheme.onPrimaryContainer else MaterialTheme.colorScheme.onSurface
                                )
                            }
                            val szTxt = if (opt.size > 0L) " · ~${formatBytes(opt.size)}" else ""
                            Text(
                                "${opt.sub}$szTxt",
                                style = MaterialTheme.typography.labelSmall,
                                color = if (selected) MaterialTheme.colorScheme.onPrimaryContainer.copy(alpha = 0.82f) else MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }
            }
        }

        MediaExportOptions(vm)
        val disk = rememberStorage(vm, selOpt?.size ?: 0L, vm.selectedQuality,
            vm.transcode && vm.selectedQuality.startsWith("v:"),
            vm.selectedQuality.startsWith("v:") && (vm.clipStart.isNotBlank() || vm.clipEnd.isNotBlank()))
        Spacer(Modifier.height(4.dp))
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween
        ) {
            DownloadDestination(vm, media, slides.size, awtFrame, Modifier.weight(1f).padding(end = 12.dp))

            val dlText = when {
                selOpt?.value == "img:all" -> "一键批量下载全部"
                selOpt?.kind == "image" -> "下载高清原图"
                selOpt?.kind == "audio" -> "下载音频"
                else -> "开始下载"
            }
            ExpressivePrimaryButton(
                text = dlText,
                icon = Icons.Rounded.Download,
                loading = vm.addingTask,
                enabled = disk?.blocked != true && !vm.addingTask && vm.selectedQuality.isNotBlank(),
                onClick = { vm.startSelectedParsedDownload() }
            )
        }
        SpaceLine(disk)
    }
}

@Composable
private fun MediaLightboxDialog(vm: AppViewModel) {
    val media = vm.parsedMedia ?: return
    val slides = vm.previewSlides(media)
    val active = slides.firstOrNull { it.value == vm.selectedQuality }
        ?: slides.getOrNull(vm.previewSlideIdx) ?: slides.firstOrNull()
    val imgUrl = (active?.let { if (it.kind == "image" && it.direct_url.isNotBlank()) it.direct_url else it.thumbnail })
        ?.ifBlank { media.thumbnail } ?: media.thumbnail

    Dialog(
        onDismissRequest = { vm.showLightbox = false },
        properties = DialogProperties(usePlatformDefaultWidth = false)
    ) {
        Box(
            modifier = Modifier
                .fillMaxSize()
                .background(Color.Black.copy(alpha = 0.88f))
                .onPreviewKeyEvent { ev ->
                    if (ev.type == KeyEventType.KeyDown) {
                        when (ev.key) {
                            Key.Escape -> { vm.showLightbox = false; true }
                            Key.DirectionLeft -> { vm.stepSlide(-1); true }
                            Key.DirectionRight -> { vm.stepSlide(1); true }
                            else -> false
                        }
                    } else false
                }
        ) {
            RemoteThumbnail(
                url = imgUrl,
                label = "",
                contentScale = ContentScale.Fit,
                modifier = Modifier.fillMaxSize().padding(48.dp)
            )

            FilledTonalIconButton(
                onClick = { vm.showLightbox = false },
                modifier = Modifier.align(Alignment.TopEnd).padding(20.dp)
            ) {
                Icon(Icons.Rounded.Close, contentDescription = "关闭")
            }

            if (slides.size > 1) {
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerHigh,
                    modifier = Modifier.align(Alignment.BottomCenter).padding(bottom = 22.dp)
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(12.dp)
                    ) {
                        TextButton(onClick = { vm.stepSlide(-1) }) { Text("‹ 上一张") }
                        Text(
                            "${active?.label ?: ""} (${vm.previewSlideIdx + 1} / ${slides.size})",
                            style = MaterialTheme.typography.labelLarge
                        )
                        TextButton(onClick = { vm.stepSlide(1) }) { Text("下一张 ›") }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun BatchImportDialog(
    vm: AppViewModel,
    awtFrame: Frame?
) {
    var batchText by remember { mutableStateOf(vm.batchDraft) }
    var preset by remember { mutableStateOf("best") }
    val disk = rememberStorage(vm, 0L, "batch")
    var menuOpen by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    val presets = listOf(
        "best" to "最高画质 / 全部原图",
        "1080" to "优先 1080P",
        "720" to "优先 720P",
        "audio" to "仅音频（按设置格式）"
    )

    AlertDialog(
        onDismissRequest = { vm.showBatchDialog = false },
        shape = RoundedCornerShape(28.dp),
        title = { Text("批量导入下载链接", style = MaterialTheme.typography.titleLarge) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.width(520.dp).verticalScroll(rememberScrollState())) {
                Text(
                    "每行粘贴一条链接。已存在的相同任务将跳过，解析失败项会留在任务列表。",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                OutlinedTextField(
                    value = batchText,
                    onValueChange = { batchText = it },
                    minLines = 4,
                    maxLines = 9,
                    shape = RoundedCornerShape(18.dp),
                    placeholder = {
                        Text("https://.../s2-dw-black.glb\nmagnet:?xt=urn:btih:...\nhttps://www.bilibili.com/video/BV...")
                    },
                    modifier = Modifier.fillMaxWidth()
                )
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    ExposedDropdownMenuBox(
                        expanded = menuOpen,
                        onExpandedChange = { menuOpen = it },
                        modifier = Modifier.weight(1f)
                    ) {
                        OutlinedTextField(
                            value = presets.find { it.first == preset }?.second ?: "",
                            onValueChange = {},
                            readOnly = true,
                            singleLine = true,
                            label = { Text("视频默认画质") },
                            trailingIcon = { ExposedDropdownMenuDefaults.TrailingIcon(expanded = menuOpen) },
                            shape = RoundedCornerShape(14.dp),
                            modifier = Modifier.menuAnchor(ExposedDropdownMenuAnchorType.PrimaryNotEditable).fillMaxWidth()
                        )
                        ExposedDropdownMenu(expanded = menuOpen, onDismissRequest = { menuOpen = false }) {
                            presets.forEach { (k, label) ->
                                DropdownMenuItem(
                                    text = { Text(label) },
                                    onClick = { preset = k; menuOpen = false }
                                )
                            }
                        }
                    }

                    ExpressiveTonalButton(
                        text = "导入 .txt",
                        icon = Icons.Rounded.UploadFile,
                        height = 42.dp,
                        onClick = {
                            val chosen = NativeWin32.chooseFiles(awtFrame, "导入链接文本 (.txt)", vm.settings.save_dir, "*.txt", false)
                            val first = chosen.firstOrNull()
                            if (first != null) {
                                scope.launch {
                                    val txt = CoreClient.readTextFile(first)
                                    if (txt.isNotBlank()) {
                                        batchText = if (batchText.isBlank()) txt.trim() else "${batchText.trim()}\n${txt.trim()}"
                                    }
                                }
                            }
                        }
                    )
                }
                DownloadDestination(vm, null, 0, awtFrame, Modifier.fillMaxWidth(), choice = "batch")
                SpaceLine(disk, batch = true)
            }
        },
        confirmButton = {
            ExpressivePrimaryButton(
                text = "全部加入队列",
                enabled = disk?.blocked != true && batchText.isNotBlank(),
                icon = Icons.Rounded.Download,
                height = 40.dp,
                onClick = { vm.submitBatch(batchText, preset) }
            )
        },
        dismissButton = {
            TextButton(onClick = { vm.showBatchDialog = false }) { Text("取消") }
        }
    )
}
