package com.w1zard.wzdownloader

import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.foundation.*
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.window.WindowDraggableArea
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.awt.ComposeWindow
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.painter.BitmapPainter
import androidx.compose.ui.graphics.toComposeImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.pointer.PointerIcon
import androidx.compose.ui.input.pointer.pointerHoverIcon
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.*
import com.w1zard.wzdownloader.api.AppSettings
import com.w1zard.wzdownloader.api.CoreClient
import com.w1zard.wzdownloader.api.WinBounds
import com.w1zard.wzdownloader.theme.WZExpressiveTheme
import com.w1zard.wzdownloader.ui.components.formatSpeed
import com.w1zard.wzdownloader.ui.screens.*
import com.w1zard.wzdownloader.viewmodel.AppViewModel
import com.w1zard.wzdownloader.viewmodel.NavPage
import com.w1zard.wzdownloader.window.NativeWin32
import com.w1zard.wzdownloader.window.installTrayMenu
import com.w1zard.wzdownloader.window.downloadDropTarget
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import org.jetbrains.skia.Image
import java.awt.*
import java.awt.event.MouseAdapter
import java.awt.event.MouseEvent
import java.io.File
import javax.imageio.ImageIO
import kotlin.system.exitProcess

private fun loadInitialSavedSettings(): AppSettings {
    val appData = System.getenv("APPDATA") ?: System.getProperty("user.home")
    val file = File(appData, "WZDownloader/settings.json")
    if (!file.isFile) return AppSettings()
    return runCatching {
        CoreClient.json.decodeFromString<AppSettings>(file.readText(Charsets.UTF_8))
    }.getOrDefault(AppSettings())
}

fun main(args: Array<String>) {
    if (!NativeWin32.acquireSingleInstanceOrFocusExisting()) {
        return
    }
    NativeWin32.registerUrlProtocol()
    Runtime.getRuntime().addShutdownHook(Thread {
        CoreClient.shutdownSync()
        NativeWin32.releaseSingleInstance()
    })

    val initSettings = loadInitialSavedSettings()
    val initWb = initSettings.win_bounds

    application {
        var windowVisible by remember { mutableStateOf("--tray" !in args || !SystemTray.isSupported()) }
        var awtWindowRef by remember { mutableStateOf<ComposeWindow?>(null) }
        var trayIconRef by remember { mutableStateOf<TrayIcon?>(null) }
        var trayHintShown by remember { mutableStateOf(false) }

        val winState = rememberWindowState(
            placement = if (initWb?.maximized == true) WindowPlacement.Maximized else WindowPlacement.Floating,
            position = if (initWb?.x != null && initWb.y != null) WindowPosition(initWb.x.dp, initWb.y.dp) else WindowPosition(Alignment.Center),
            size = DpSize(
                width = (initWb?.w ?: 1120).coerceIn(640, 3840).dp,
                height = (initWb?.h ?: 760).coerceIn(480, 2160).dp
            )
        )

        val vm = remember {
            AppViewModel(
                onFocusRequested = {
                    windowVisible = true
                    awtWindowRef?.let { NativeWin32.bringWindowToFront(it) }
                },
                onDesktopNotification = { notif ->
                    trayIconRef?.displayMessage(notif.title, notif.body, TrayIcon.MessageType.INFO)
                },
                onClipboardDetected = { direct ->
                    if (!windowVisible || winState.isMinimized || awtWindowRef?.isActive != true) {
                        val action = if (direct) "立即下载" else "立即解析"
                        trayIconRef?.displayMessage(
                            "WZ下载器 · 检测到剪贴板链接",
                            "打开下载器，点击「$action」继续。",
                            TrayIcon.MessageType.INFO
                        )
                    }
                }
            )
        }

        LaunchedEffect(Unit) {
            vm.settings = initSettings
            vm.start()
        }

        val iconBytes = remember {
            object {}.javaClass.getResourceAsStream("/app_icon.png")?.readBytes()
        }
        val composeIcon = remember(iconBytes) {
            iconBytes?.let { BitmapPainter(Image.makeFromEncoded(it).toComposeImageBitmap()) }
        }

        fun persistWindowBounds() {
            val w = awtWindowRef ?: return
            val isMax = winState.placement == WindowPlacement.Maximized
            val wb = if (isMax) {
                (vm.settings.win_bounds ?: WinBounds()).copy(maximized = true)
            } else {
                WinBounds(x = w.x, y = w.y, w = w.width.coerceAtLeast(640), h = w.height.coerceAtLeast(480), maximized = false)
            }
            val patch = buildJsonObject {
                put("win_bounds", buildJsonObject {
                    wb.x?.let { put("x", JsonPrimitive(it)) }
                    wb.y?.let { put("y", JsonPrimitive(it)) }
                    put("w", JsonPrimitive(wb.w))
                    put("h", JsonPrimitive(wb.h))
                    put("maximized", JsonPrimitive(wb.maximized))
                })
            }
            vm.settings = vm.settings.copy(win_bounds = wb)
            kotlinx.coroutines.runBlocking {
                runCatching { CoreClient.saveSettingsPatch(patch) }
            }
        }

        fun quitCleanly() {
            runCatching { persistWindowBounds() }
            trayIconRef?.let { runCatching { SystemTray.getSystemTray().remove(it) } }
            CoreClient.shutdownSync()
            NativeWin32.releaseSingleInstance()
            exitApplication()
            exitProcess(0)
        }

        // 原生 Windows 系统托盘 (AWT SystemTray)
        DisposableEffect(Unit) {
            if (SystemTray.isSupported() && iconBytes != null) {
                runCatching {
                    val awtImg = ImageIO.read(iconBytes.inputStream())
                    val ti = TrayIcon(awtImg, "WZ下载器").apply {
                        installTrayMenu(
                            scope = vm.scope,
                            onOpen = vm.onFocusRequested,
                            onResumeAll = { vm.taskAction("resume_all") },
                            onPauseAll = { vm.taskAction("pause_all") },
                            onQuit = ::quitCleanly
                        )
                        isImageAutoSize = true
                        addActionListener { vm.onFocusRequested() }
                        addMouseListener(object : MouseAdapter() {
                            override fun mouseClicked(e: MouseEvent) {
                                if (e.button == MouseEvent.BUTTON1 && e.clickCount >= 2) {
                                    windowVisible = true
                                    awtWindowRef?.let { NativeWin32.bringWindowToFront(it) }
                                }
                            }
                        })
                    }
                    SystemTray.getSystemTray().add(ti)
                    trayIconRef = ti
                }
            }
            if (trayIconRef == null) windowVisible = true
            onDispose {
                trayIconRef?.let { runCatching { SystemTray.getSystemTray().remove(it) } }
            }
        }

        Window(
            onCloseRequest = {
                if (vm.settings.close_to_tray && trayIconRef != null) {
                    windowVisible = false
                    if (!trayHintShown) {
                        trayHintShown = true
                        trayIconRef?.displayMessage(
                            "WZ下载器 已最小化到托盘",
                            "下载任务将继续在后台进行，双击右下角托盘图标可恢复窗口",
                            TrayIcon.MessageType.INFO
                        )
                    }
                } else {
                    quitCleanly()
                }
            },
            visible = windowVisible,
            state = winState,
            title = "WZ下载器",
            icon = composeIcon,
            undecorated = true,
            resizable = true
        ) {
            LaunchedEffect(window) {
                awtWindowRef = window
                window.minimumSize = Dimension(640, 480)
                NativeWin32.applyWin11RoundedShadow(window, winState.placement == WindowPlacement.Maximized)
            }

            LaunchedEffect(winState.placement) {
                NativeWin32.applyWin11RoundedShadow(window, winState.placement == WindowPlacement.Maximized)
            }

            WZExpressiveTheme(
                themeMode = vm.settings.theme_mode,
                seedColor = vm.settings.seed_color
            ) {
                val isMax = winState.placement == WindowPlacement.Maximized

                Box(modifier = Modifier.fillMaxSize().downloadDropTarget { drop ->
                    vm.acceptDrop(drop.files, drop.links.joinToString("\n"))
                    true
                }) {
                    Surface(
                        color = MaterialTheme.colorScheme.background,
                        border = if (isMax) null else BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant.copy(alpha = 0.5f)),
                        modifier = Modifier.fillMaxSize()
                    ) {
                        BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
                            val wideNav = maxWidth >= 920.dp
                            val railWidth by animateDpAsState(if (wideNav) 224.dp else 76.dp)

                            Row(modifier = Modifier.fillMaxSize()) {
                                // 左侧 Material 3 Expressive 响应式导航栏
                                ExpressiveSidebar(
                                    vm = vm,
                                    expanded = wideNav,
                                    width = railWidth.coerceAtLeast(64.dp),
                                    windowScope = this@Window
                                )

                                // 右侧主工作区 + 一体化无边框顶栏
                                Column(modifier = Modifier.weight(1f).fillMaxHeight()) {
                                    FramelessTitleBar(
                                        windowScope = this@Window,
                                        isMaximized = isMax,
                                        onMinimize = { winState.isMinimized = true },
                                        onToggleMaximize = {
                                            winState.placement = if (isMax) WindowPlacement.Floating else WindowPlacement.Maximized
                                        },
                                        onClose = {
                                            if (vm.settings.close_to_tray && trayIconRef != null) {
                                                windowVisible = false
                                            } else {
                                                quitCleanly()
                                            }
                                        }
                                    )

                                    ClipboardLinkBanner(vm)
                                    Box(modifier = Modifier.weight(1f).fillMaxWidth()) {
                                        Crossfade(targetState = vm.currentPage) { page ->
                                            when (page) {
                                                NavPage.NEW -> NewDownloadScreen(vm = vm, awtFrame = window)
                                                NavPage.TASKS -> TasksScreen(vm = vm)
                                                NavPage.HISTORY -> HistoryScreen(vm = vm)
                                                NavPage.EXTENSION -> ExtensionScreen(vm = vm)
                                                NavPage.SETTINGS -> SettingsScreen(vm = vm, awtFrame = window)
                                                NavPage.ABOUT -> AboutScreen(vm = vm)
                                            }
                                        }

                                        SnackbarHost(
                                            hostState = vm.snackbarHostState,
                                            modifier = Modifier.align(Alignment.BottomEnd).padding(20.dp)
                                        ) { data ->
                                            Snackbar(
                                                snackbarData = data,
                                                shape = RoundedCornerShape(16.dp),
                                                containerColor = MaterialTheme.colorScheme.inverseSurface,
                                                contentColor = MaterialTheme.colorScheme.inverseOnSurface
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 无边框窗口 8 方向自由拖拽缩放热区
                    if (!isMax) {
                        WindowResizeEdges(awtWindow = window)
                    }

                    // 全局确认对话框
                    GlobalConfirmationDialogs(vm = vm)
                    TransferDialogs(vm, showUpdates = windowVisible && !winState.isMinimized)
                }
            }
        }
    }
}

@Composable
private fun ExpressiveSidebar(
    vm: AppViewModel,
    expanded: Boolean,
    width: androidx.compose.ui.unit.Dp,
    windowScope: WindowScope
) {
    val totalSpeed = vm.tasks.sumOf { if (it.status == "downloading") it.speed else 0.0 }

    val navItems = listOf(
        Triple(NavPage.NEW, Icons.Rounded.Download, 0),
        Triple(NavPage.TASKS, Icons.Rounded.FormatListBulleted, vm.tasks.size),
        Triple(NavPage.HISTORY, Icons.Rounded.History, vm.history.size),
        Triple(NavPage.EXTENSION, Icons.Rounded.Extension, 0),
        Triple(NavPage.SETTINGS, Icons.Rounded.Settings, 0),
        Triple(NavPage.ABOUT, Icons.Rounded.Info, 0),
    )

    Surface(
        color = MaterialTheme.colorScheme.surfaceContainerLow,
        modifier = Modifier.width(width).fillMaxHeight()
    ) {
        Column(
            modifier = Modifier.fillMaxSize().padding(horizontal = 12.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            // 顶部品牌区（支持直接按住拖拽窗口）
            windowScope.WindowDraggableArea {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = if (expanded) 8.dp else 0.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = if (expanded) Arrangement.spacedBy(12.dp) else Arrangement.Center
                ) {
                    Surface(
                        shape = RoundedCornerShape(14.dp),
                        color = MaterialTheme.colorScheme.primaryContainer,
                        modifier = Modifier.size(40.dp)
                    ) {
                        Box(contentAlignment = Alignment.Center) {
                            Icon(
                                Icons.Rounded.Download,
                                contentDescription = null,
                                tint = MaterialTheme.colorScheme.onPrimaryContainer,
                                modifier = Modifier.size(22.dp)
                            )
                        }
                    }
                    if (expanded) {
                        Column {
                            Text("WZ下载器", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold, maxLines = 1)
                            Text(
                                "v${vm.appInfo.version}",
                                style = MaterialTheme.typography.labelSmall,
                                color = MaterialTheme.colorScheme.onSurfaceVariant,
                                maxLines = 1
                            )
                        }
                    }
                }
            }

            Spacer(Modifier.height(6.dp))

            navItems.forEach { (page, icon, count) ->
                SidebarNavButton(
                    title = page.title,
                    icon = icon,
                    badgeCount = count,
                    selected = vm.currentPage == page,
                    expanded = expanded,
                    onClick = { vm.currentPage = page }
                )
            }

            // 中下部空白也可拖拽移动窗口
            windowScope.WindowDraggableArea(modifier = Modifier.weight(1f).fillMaxWidth()) {
                Box(Modifier.fillMaxSize())
            }

            // 底部实时总下载速度胶囊
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = MaterialTheme.colorScheme.surfaceContainerHigh,
                modifier = Modifier.fillMaxWidth()
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = if (expanded) 14.dp else 6.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = if (expanded) Arrangement.spacedBy(8.dp) else Arrangement.Center
                ) {
                    Icon(
                        Icons.Rounded.Speed,
                        contentDescription = null,
                        tint = if (totalSpeed > 1.0) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(17.dp)
                    )
                    if (expanded) {
                        Text(
                            "总速度 ${formatSpeed(totalSpeed)}",
                            style = MaterialTheme.typography.labelMedium,
                            color = if (totalSpeed > 1.0) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
private fun SidebarNavButton(
    title: String,
    icon: ImageVector,
    badgeCount: Int,
    selected: Boolean,
    expanded: Boolean,
    onClick: () -> Unit
) {
    val radius by animateDpAsState(
        targetValue = if (selected) 23.dp else 14.dp,
        animationSpec = MaterialTheme.motionScheme.fastSpatialSpec()
    )
    val safeRadius = radius.coerceAtLeast(0.dp)

    Surface(
        shape = RoundedCornerShape(safeRadius),
        color = if (selected) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent,
        modifier = Modifier
            .fillMaxWidth()
            .height(46.dp)
            .clip(RoundedCornerShape(safeRadius))
            .clickable(onClick = onClick)
    ) {
        if (expanded) {
            Row(
                modifier = Modifier.fillMaxSize().padding(horizontal = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(12.dp)
            ) {
                Icon(
                    icon,
                    contentDescription = title,
                    tint = if (selected) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.size(21.dp)
                )
                Text(
                    title,
                    style = MaterialTheme.typography.labelLarge,
                    color = if (selected) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                    maxLines = 1
                )
                if (badgeCount > 0) {
                    Badge(
                        containerColor = if (selected) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.surfaceContainerHighest,
                        contentColor = if (selected) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurfaceVariant
                    ) {
                        Text(badgeCount.toString(), modifier = Modifier.padding(horizontal = 4.dp))
                    }
                }
            }
        } else {
            Box(contentAlignment = Alignment.Center, modifier = Modifier.fillMaxSize()) {
                BadgedBox(
                    badge = {
                        if (badgeCount > 0) {
                            Badge { Text(badgeCount.toString()) }
                        }
                    }
                ) {
                    Icon(
                        icon,
                        contentDescription = title,
                        tint = if (selected) MaterialTheme.colorScheme.onSecondaryContainer else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.size(22.dp)
                    )
                }
            }
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun FramelessTitleBar(
    windowScope: WindowScope,
    isMaximized: Boolean,
    onMinimize: () -> Unit,
    onToggleMaximize: () -> Unit,
    onClose: () -> Unit
) {
    Row(
        modifier = Modifier.fillMaxWidth().height(40.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        windowScope.WindowDraggableArea(
            modifier = Modifier
                .weight(1f)
                .fillMaxHeight()
                .combinedClickable(
                    onClick = {},
                    onDoubleClick = onToggleMaximize
                )
        ) {
            Box(Modifier.fillMaxSize())
        }

        Row(modifier = Modifier.fillMaxHeight()) {
            TitleBarButton(icon = Icons.Rounded.Remove, isClose = false, onClick = onMinimize)
            TitleBarButton(
                icon = if (isMaximized) Icons.Rounded.FilterNone else Icons.Rounded.CropSquare,
                isClose = false,
                onClick = onToggleMaximize
            )
            TitleBarButton(icon = Icons.Rounded.Close, isClose = true, onClick = onClose)
        }
    }
}

@Composable
private fun TitleBarButton(
    icon: ImageVector,
    isClose: Boolean,
    onClick: () -> Unit
) {
    var hovered by remember { mutableStateOf(false) }
    Box(
        contentAlignment = Alignment.Center,
        modifier = Modifier
            .width(46.dp)
            .fillMaxHeight()
            .background(
                when {
                    hovered && isClose -> Color(0xFFE81123)
                    hovered -> MaterialTheme.colorScheme.surfaceContainerHigh
                    else -> Color.Transparent
                }
            )
            .pointerInput(Unit) {
                awaitPointerEventScope {
                    while (true) {
                        val ev = awaitPointerEvent()
                        when (ev.type) {
                            androidx.compose.ui.input.pointer.PointerEventType.Enter -> hovered = true
                            androidx.compose.ui.input.pointer.PointerEventType.Exit -> hovered = false
                        }
                    }
                }
            }
            .clickable(onClick = onClick)
    ) {
        Icon(
            icon,
            contentDescription = null,
            tint = if (hovered && isClose) Color.White else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(16.dp)
        )
    }
}

@Composable
private fun BoxScope.WindowResizeEdges(awtWindow: ComposeWindow) {
    val edge = 6.dp
    val corner = 12.dp

    @Composable
    fun EdgeHandle(modifier: Modifier, cursorId: Int, edgeCode: String) {
        var startBounds by remember { mutableStateOf(Rectangle()) }
        var startMouse by remember { mutableStateOf(Point()) }

        Box(
            modifier = modifier
                .pointerHoverIcon(PointerIcon(Cursor.getPredefinedCursor(cursorId)))
                .pointerInput(edgeCode) {
                    detectDragGestures(
                        onDragStart = {
                            startBounds = awtWindow.bounds
                            startMouse = MouseInfo.getPointerInfo()?.location ?: Point(0, 0)
                        },
                        onDrag = { change, _ ->
                            change.consume()
                            val cur = MouseInfo.getPointerInfo()?.location ?: return@detectDragGestures
                            val dx = cur.x - startMouse.x
                            val dy = cur.y - startMouse.y
                            val minW = 640
                            val minH = 480
                            var x = startBounds.x
                            var y = startBounds.y
                            var w = startBounds.width
                            var h = startBounds.height

                            if ("r" in edgeCode) w = (startBounds.width + dx).coerceAtLeast(minW)
                            if ("b" in edgeCode) h = (startBounds.height + dy).coerceAtLeast(minH)
                            if ("l" in edgeCode) {
                                val newW = (startBounds.width - dx).coerceAtLeast(minW)
                                x = startBounds.x + (startBounds.width - newW)
                                w = newW
                            }
                            if ("t" in edgeCode) {
                                val newH = (startBounds.height - dy).coerceAtLeast(minH)
                                y = startBounds.y + (startBounds.height - newH)
                                h = newH
                            }
                            awtWindow.setBounds(x, y, w, h)
                        }
                    )
                }
        )
    }

    EdgeHandle(Modifier.align(Alignment.TopCenter).fillMaxWidth().height(edge), Cursor.N_RESIZE_CURSOR, "t")
    EdgeHandle(Modifier.align(Alignment.BottomCenter).fillMaxWidth().height(edge), Cursor.S_RESIZE_CURSOR, "b")
    EdgeHandle(Modifier.align(Alignment.CenterStart).fillMaxHeight().width(edge), Cursor.W_RESIZE_CURSOR, "l")
    EdgeHandle(Modifier.align(Alignment.CenterEnd).fillMaxHeight().width(edge), Cursor.E_RESIZE_CURSOR, "r")
    EdgeHandle(Modifier.align(Alignment.TopStart).size(corner), Cursor.NW_RESIZE_CURSOR, "tl")
    EdgeHandle(Modifier.align(Alignment.TopEnd).size(corner), Cursor.NE_RESIZE_CURSOR, "tr")
    EdgeHandle(Modifier.align(Alignment.BottomStart).size(corner), Cursor.SW_RESIZE_CURSOR, "bl")
    EdgeHandle(Modifier.align(Alignment.BottomEnd).size(corner), Cursor.SE_RESIZE_CURSOR, "br")
}
