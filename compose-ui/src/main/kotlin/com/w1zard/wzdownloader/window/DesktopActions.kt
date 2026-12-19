package com.w1zard.wzdownloader.window

import com.sun.jna.platform.win32.Advapi32Util
import com.sun.jna.platform.win32.WinReg
import java.io.File

object DesktopActions {
    private const val KEY = "Software\\Microsoft\\Windows\\CurrentVersion\\Run"
    private const val NAME = "WZDownloader"
    private val hive get() = WinReg.HKEY_CURRENT_USER

    private fun startupCommand(): String {
        val exe = File(ProcessHandle.current().info().command().orElse(""))
        require(exe.isFile && exe.name.equals("WZDownloader.exe", true)) { "请从免安装版 WZDownloader.exe 开启此功能" }
        return ("\"" + exe.absolutePath + "\" --tray").also {
            require(it.length <= 260) { "请将程序移到更短的路径" }
        }
    }

    fun startsOnLogin() = runCatching {
        Advapi32Util.registryValueExists(hive, KEY, NAME) &&
            Advapi32Util.registryGetStringValue(hive, KEY, NAME).equals(startupCommand(), true)
    }.getOrDefault(false)

    // Only an explicit switch action may change the per-user startup entry.
    fun setStartsOnLogin(enabled: Boolean) {
        if (enabled) {
            val command = startupCommand()
            if (!Advapi32Util.registryKeyExists(hive, KEY)) Advapi32Util.registryCreateKey(hive, KEY)
            Advapi32Util.registrySetStringValue(hive, KEY, NAME, command)
        } else if (startsOnLogin()) {
            Advapi32Util.registryDeleteValue(hive, KEY, NAME)
        }
        check(startsOnLogin() == enabled) { "登录启动设置未生效" }
    }

    fun finishQueue(action: String) {
        val args = when (action) {
            "hibernate" -> listOf("/h")
            "shutdown" -> listOf("/s", "/t", "0")
            else -> return
        }
        val exe = File(System.getenv("SystemRoot"), "System32/shutdown.exe")
        check(ProcessBuilder(listOf(exe.absolutePath) + args).start().waitFor() == 0) { "Windows 未执行该操作，请检查系统电源设置" }
    }

}
