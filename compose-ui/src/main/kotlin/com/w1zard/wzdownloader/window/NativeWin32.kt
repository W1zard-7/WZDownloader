package com.w1zard.wzdownloader.window

import com.sun.jna.Native
import com.sun.jna.Pointer
import com.sun.jna.platform.win32.Advapi32Util
import com.sun.jna.platform.win32.Kernel32
import com.sun.jna.platform.win32.User32
import com.sun.jna.platform.win32.WinDef.HWND
import com.sun.jna.platform.win32.WinError
import com.sun.jna.platform.win32.WinNT.HANDLE
import com.sun.jna.platform.win32.WinReg
import com.sun.jna.ptr.IntByReference
import com.sun.jna.win32.StdCallLibrary
import kotlinx.coroutines.CancellationException
import java.awt.FileDialog
import java.awt.Frame
import java.awt.Window
import java.io.File
import java.net.ProxySelector
import java.net.URI
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.time.Duration
import javax.swing.JFileChooser
import javax.swing.UIManager

interface Dwmapi : StdCallLibrary {
    fun DwmSetWindowAttribute(hwnd: HWND, dwAttribute: Int, pvAttribute: IntByReference, cbAttribute: Int): Int

    companion object {
        val INSTANCE: Dwmapi? = runCatching { Native.load("dwmapi", Dwmapi::class.java) }.getOrNull()
        const val DWMWA_WINDOW_CORNER_PREFERENCE = 33
        const val DWMWCP_ROUND = 2
        const val DWMWCP_DEFAULT = 0
    }
}

object NativeWin32 {
    private var singleMutex: HANDLE? = null

    private val isWindows: Boolean = System.getProperty("os.name", "").lowercase().contains("win")

    fun acquireSingleInstanceOrFocusExisting(): Boolean {
        if (!isWindows) return true
        return runCatching {
            val h = Kernel32.INSTANCE.CreateMutex(null, false, "Local\\WZDownloader_SingleInstance_v1")
            if (h != null && Kernel32.INSTANCE.GetLastError() == WinError.ERROR_ALREADY_EXISTS) {
                Kernel32.INSTANCE.CloseHandle(h)
                // 通知已有实例置顶聚焦
                runCatching {
                    val client = HttpClient.newBuilder().proxy(ProxySelector.of(null)).connectTimeout(Duration.ofMillis(900)).build()
                    val req = HttpRequest.newBuilder(URI.create("http://127.0.0.1:17890/api/focus"))
                        .timeout(Duration.ofMillis(900))
                        .POST(HttpRequest.BodyPublishers.ofString("{}"))
                        .build()
                    client.send(req, HttpResponse.BodyHandlers.discarding())
                }
                runCatching {
                    val hwnd = User32.INSTANCE.FindWindow(null, "WZ下载器")
                    if (hwnd != null) {
                        User32.INSTANCE.ShowWindow(hwnd, User32.SW_RESTORE)
                        User32.INSTANCE.SetForegroundWindow(hwnd)
                    }
                }
                false
            } else {
                singleMutex = h
                true
            }
        }.getOrDefault(true)
    }

    fun releaseSingleInstance() {
        singleMutex?.let {
            runCatching { Kernel32.INSTANCE.CloseHandle(it) }
        }
        singleMutex = null
    }

    fun registerUrlProtocol() {
        if (!isWindows) return
        runCatching {
            val cmdOpt = ProcessHandle.current().info().command()
            if (cmdOpt.isEmpty) return
            val cmdFile = File(cmdOpt.get())
            // 仅当当前主进程本身是打包后的 WZDownloader.exe 时更新注册表唤醒路径
            if (!cmdFile.name.equals("WZDownloader.exe", ignoreCase = true)) return
            val exePath = cmdFile.absolutePath
            val baseKey = "Software\\Classes\\wzdownloader"
            Advapi32Util.registryCreateKey(WinReg.HKEY_CURRENT_USER, baseKey)
            Advapi32Util.registrySetStringValue(WinReg.HKEY_CURRENT_USER, baseKey, "", "URL:WZDownloader Protocol")
            Advapi32Util.registrySetStringValue(WinReg.HKEY_CURRENT_USER, baseKey, "URL Protocol", "")
            Advapi32Util.registryCreateKey(WinReg.HKEY_CURRENT_USER, "$baseKey\\DefaultIcon")
            Advapi32Util.registrySetStringValue(WinReg.HKEY_CURRENT_USER, "$baseKey\\DefaultIcon", "", "\"$exePath\",0")
            Advapi32Util.registryCreateKey(WinReg.HKEY_CURRENT_USER, "$baseKey\\shell\\open\\command")
            Advapi32Util.registrySetStringValue(WinReg.HKEY_CURRENT_USER, "$baseKey\\shell\\open\\command", "", "\"$exePath\" \"%1\"")
        }
    }

    fun applyWin11RoundedShadow(window: Window, maximized: Boolean) {
        if (!isWindows) return
        runCatching {
            val ptr = Native.getComponentPointer(window) ?: return
            val hwnd = HWND(ptr)
            val pref = IntByReference(if (maximized) Dwmapi.DWMWCP_DEFAULT else Dwmapi.DWMWCP_ROUND)
            Dwmapi.INSTANCE?.DwmSetWindowAttribute(hwnd, Dwmapi.DWMWA_WINDOW_CORNER_PREFERENCE, pref, 4)
        }
    }

    fun bringWindowToFront(window: Window) {
        runCatching {
            if (!window.isVisible) window.isVisible = true
            if (window is Frame && (window.extendedState and Frame.ICONIFIED) != 0) {
                window.extendedState = window.extendedState and Frame.ICONIFIED.inv()
            }
            window.toFront()
            window.requestFocus()
            if (isWindows) {
                val ptr: Pointer? = Native.getComponentPointer(window)
                if (ptr != null) {
                    val hwnd = HWND(ptr)
                    User32.INSTANCE.ShowWindow(hwnd, User32.SW_RESTORE)
                    User32.INSTANCE.SetForegroundWindow(hwnd)
                }
            }
        }
    }

    suspend fun chooseDirectory(parent: Frame?, initialDir: String): String? {
        if (isWindows) {
            // A successful null means Cancel. Only fall back if the shell dialog itself failed.
            runCatching { WindowsFolderPicker.show(parent, initialDir) }
                .onSuccess { return it }
                .onFailure { if (it is CancellationException) throw it }
        }
        return chooseDirectoryFallback(parent, initialDir)
    }

    private fun chooseDirectoryFallback(parent: Frame?, initialDir: String): String? = runCatching {
        UIManager.setLookAndFeel(UIManager.getSystemLookAndFeelClassName())
        val chooser = JFileChooser(File(initialDir).takeIf { it.isDirectory } ?: File(System.getProperty("user.home")))
        chooser.dialogTitle = "选择下载保存目录"
        chooser.fileSelectionMode = JFileChooser.DIRECTORIES_ONLY
        chooser.isAcceptAllFileFilterUsed = false
        if (chooser.showOpenDialog(parent) == JFileChooser.APPROVE_OPTION) {
            chooser.selectedFile?.absolutePath
        } else null
    }.getOrNull()

    fun chooseFiles(parent: Frame?, title: String, initialDir: String, extFilter: String, multiple: Boolean = false): List<String> = runCatching {
        val dlg = FileDialog(parent, title, FileDialog.LOAD)
        File(initialDir).takeIf { it.isDirectory }?.let { dlg.directory = it.absolutePath }
        dlg.file = extFilter
        dlg.isMultipleMode = multiple
        dlg.isVisible = true
        if (multiple) {
            dlg.files?.map { it.absolutePath } ?: emptyList()
        } else {
            val f = dlg.file
            val d = dlg.directory
            if (f != null && d != null) listOf(File(d, f).absolutePath) else emptyList()
        }
    }.getOrDefault(emptyList())
}
