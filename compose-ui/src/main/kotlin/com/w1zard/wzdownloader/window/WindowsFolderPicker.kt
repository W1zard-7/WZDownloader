package com.w1zard.wzdownloader.window

import com.sun.jna.Native
import com.sun.jna.Pointer
import com.sun.jna.WString
import com.sun.jna.platform.win32.COM.COMUtils
import com.sun.jna.platform.win32.COM.Unknown
import com.sun.jna.platform.win32.Guid.CLSID
import com.sun.jna.platform.win32.Guid.IID
import com.sun.jna.platform.win32.Ole32
import com.sun.jna.platform.win32.WTypes
import com.sun.jna.platform.win32.WinDef.HWND
import com.sun.jna.platform.win32.WinNT.HRESULT
import com.sun.jna.ptr.IntByReference
import com.sun.jna.ptr.PointerByReference
import com.sun.jna.win32.StdCallLibrary
import kotlinx.coroutines.asCoroutineDispatcher
import kotlinx.coroutines.withContext
import java.awt.Window
import java.io.File
import java.util.concurrent.Executors

/** Windows Common Item Dialog, restricted to filesystem folders. */
internal object WindowsFolderPicker {
    private const val FOS_NOCHANGEDIR = 0x8
    private const val FOS_PICKFOLDERS = 0x20
    private const val FOS_FORCEFILESYSTEM = 0x40
    private const val FOS_PATHMUSTEXIST = 0x800
    private const val SIGDN_FILESYSPATH = 0x80058000.toInt()
    private const val CANCELLED = 0x800704C7.toInt()

    private interface Shell : StdCallLibrary {
        fun SHCreateItemFromParsingName(path: WString, context: Pointer?, iid: IID, out: PointerByReference): HRESULT
    }

    private val shell by lazy { Native.load("shell32", Shell::class.java) }

    // Keep creation, Show's modal message loop and cleanup on one STA, off the Compose UI thread.
    suspend fun show(parent: Window?, initialDir: String): String? {
        val owner = parent?.takeIf { it.isDisplayable }?.let { HWND(Native.getWindowPointer(it)) }
        return Executors.newSingleThreadExecutor { Thread(it, "WZ-FolderPicker").apply { isDaemon = true } }
            .asCoroutineDispatcher().use { sta ->
                withContext(sta) { pick(owner, initialDir) }
            }
    }

    private fun pick(owner: HWND?, initialDir: String): String? {
        val ole = Ole32.INSTANCE
        COMUtils.checkRC(ole.CoInitializeEx(null, Ole32.COINIT_APARTMENTTHREADED or Ole32.COINIT_DISABLE_OLE1DDE))
        try {
            val out = PointerByReference()
            COMUtils.checkRC(ole.CoCreateInstance(
                CLSID("{DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7}"), null, WTypes.CLSCTX_INPROC_SERVER,
                IID("{D57C7288-D4AD-4768-BE02-9D969532D960}"), out
            ))
            return FolderDialog(out.value).use { it.select(owner, initialDir) }
        } finally {
            ole.CoUninitialize()
        }
    }

    // Slots from IModalWindow / IFileDialog and IShellItem in shobjidl_core.h.
    private open class ComRef(ptr: Pointer) : Unknown(ptr), AutoCloseable {
        protected fun invoke(slot: Int, argument: Any?): HRESULT =
            HRESULT(_invokeNativeInt(slot, arrayOf(pointer, argument)))

        override fun close() { Release() }
    }

    private class FolderDialog(ptr: Pointer) : ComRef(ptr) {
        fun select(owner: HWND?, initialDir: String): String? {
            val options = IntByReference()
            COMUtils.checkRC(invoke(10, options)) // GetOptions
            val flags = FOS_PICKFOLDERS or FOS_FORCEFILESYSTEM or FOS_PATHMUSTEXIST or FOS_NOCHANGEDIR
            COMUtils.checkRC(invoke(9, options.value or flags)) // SetOptions
            COMUtils.checkRC(invoke(17, WString("选择下载保存目录"))) // SetTitle
            COMUtils.checkRC(invoke(18, WString("选择文件夹"))) // SetOkButtonLabel
            setInitialFolder(initialDir)

            val result = invoke(3, owner) // Show
            if (result.toInt() == CANCELLED) return null
            COMUtils.checkRC(result)
            val item = PointerByReference()
            COMUtils.checkRC(invoke(20, item)) // GetResult
            return ShellItem(item.value).use { it.path() }
        }

        private fun setInitialFolder(path: String) {
            // A removed folder or a disconnected drive must not prevent choosing a new one.
            if (path.isBlank() || !File(path).isDirectory) return
            val item = PointerByReference()
            val iid = IID("{43826D1E-E718-42EE-BC55-A1E261C37BFE}")
            val hr = shell.SHCreateItemFromParsingName(WString(File(path).absolutePath), null, iid, item)
            if (COMUtils.SUCCEEDED(hr)) {
                ShellItem(item.value).use { invoke(12, it.pointer) } // SetFolder, best effort
            }
        }
    }

    private class ShellItem(ptr: Pointer) : ComRef(ptr) {
        fun path(): String {
            val out = PointerByReference()
            COMUtils.checkRC(HRESULT(_invokeNativeInt(5, arrayOf(pointer, SIGDN_FILESYSPATH, out)))) // GetDisplayName
            return try {
                out.value.getWideString(0)
            } finally {
                Ole32.INSTANCE.CoTaskMemFree(out.value)
            }
        }
    }
}
