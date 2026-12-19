package com.w1zard.wzdownloader.window

import com.sun.jna.Native
import com.sun.jna.Platform
import com.sun.jna.Pointer
import com.sun.jna.WString
import com.sun.jna.platform.win32.User32
import com.sun.jna.platform.win32.WinDef.HMENU
import com.sun.jna.platform.win32.WinDef.HWND
import com.sun.jna.platform.win32.WinDef.POINT
import com.sun.jna.win32.StdCallLibrary
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.awt.Font
import java.awt.MenuItem
import java.awt.PopupMenu
import java.awt.TrayIcon
import java.awt.event.MouseAdapter
import java.awt.event.MouseEvent

private data class Action(val label: String, val english: String, val run: () -> Unit)

internal fun TrayIcon.installTrayMenu(
    scope: CoroutineScope,
    onOpen: () -> Unit,
    onResumeAll: () -> Unit,
    onPauseAll: () -> Unit,
    onQuit: () -> Unit
) {
    val entries = listOf(
        Action("打开 WZ下载器", "Open WZDownloader", onOpen),
        null,
        Action("全部开始", "Resume all", onResumeAll),
        Action("全部暂停", "Pause all", onPauseAll),
        null,
        Action("退出程序", "Exit", onQuit)
    )
    fun awtMenu() = PopupMenu().apply {
        entries.forEach { entry ->
            if (entry == null) addSeparator()
            else add(MenuItem(if (Platform.isWindows()) entry.english else entry.label).apply {
                addActionListener { entry.run() }
            })
        }
    }
    if (!Platform.isWindows()) {
        popupMenu = awtMenu()
        return
    }

    // AWT 在 Windows 上自行绘制菜单，指定中文字体后仍可能画出方框。
    val font = Font(Font.DIALOG, Font.PLAIN, 12)
    val useChinese = entries.filterNotNull().all { font.canDisplayUpTo(it.label) == -1 }
    val labels = entries.map { if (useChinese) it?.label else it?.english }
    addMouseListener(object : MouseAdapter() {
        private var showing = false

        override fun mouseReleased(e: MouseEvent) {
            if (e.button != MouseEvent.BUTTON3 || showing || popupMenu != null) return
            showing = true
            scope.launch {
                val selected = try {
                    // Win32 的菜单消息循环会阻塞调用线程，不能占用 Compose 事件线程。
                    withContext(Dispatchers.IO) { runCatching { WindowsTrayMenu.show(labels) } }
                } finally {
                    showing = false
                }
                val id = selected.getOrElse {
                    popupMenu = awtMenu()
                    return@launch
                }
                entries.getOrNull(id - 1)?.run()
            }
        }
    })
}

private object WindowsTrayMenu {
    private const val WS_EX_TOOLWINDOW = 0x80
    private const val WS_POPUP = 0x80000000.toInt()
    private const val MF_SEPARATOR = 0x800
    private const val TPM_RIGHTBUTTON = 0x02
    private const val TPM_NONOTIFY = 0x80
    private const val TPM_RETURNCMD = 0x100

    private interface Menus : StdCallLibrary {
        fun CreatePopupMenu(): HMENU?
        fun AppendMenuW(menu: HMENU, flags: Int, id: Long, text: WString?): Boolean
        fun TrackPopupMenuEx(menu: HMENU, flags: Int, x: Int, y: Int, owner: HWND, params: Pointer?): Int
        fun DestroyMenu(menu: HMENU): Boolean
    }

    private val menus by lazy { Native.load("user32", Menus::class.java) }

    fun show(labels: List<String?>): Int {
        val ui = User32.INSTANCE
        val cursor = POINT()
        check(ui.GetCursorPos(cursor))
        // 主窗口可能已隐藏。使用当前线程拥有的临时窗口，保证托盘模式也能取消菜单。
        val owner = checkNotNull(ui.CreateWindowEx(WS_EX_TOOLWINDOW, "STATIC", "", WS_POPUP,
            cursor.x, cursor.y, 0, 0, null, null, null, null))
        try {
            val menu = checkNotNull(menus.CreatePopupMenu())
            try {
                labels.forEachIndexed { i, label ->
                    check(if (label == null) menus.AppendMenuW(menu, MF_SEPARATOR, 0, null)
                          else menus.AppendMenuW(menu, 0, i + 1L, WString(label)))
                }
                ui.SetForegroundWindow(owner)
                return menus.TrackPopupMenuEx(menu, TPM_RIGHTBUTTON or TPM_NONOTIFY or TPM_RETURNCMD,
                    cursor.x, cursor.y, owner, null)
            } finally {
                menus.DestroyMenu(menu)
            }
        } finally {
            ui.DestroyWindow(owner)
        }
    }
}
