package com.w1zard.wzdownloader.viewmodel

import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.w1zard.wzdownloader.api.AppInfo
import com.w1zard.wzdownloader.api.AppSettings
import com.w1zard.wzdownloader.api.ClipItem
import com.w1zard.wzdownloader.api.CoreClient
import com.w1zard.wzdownloader.api.HistoryItem
import com.w1zard.wzdownloader.api.MediaOption
import com.w1zard.wzdownloader.api.NotifItem
import com.w1zard.wzdownloader.api.ParsedMedia
import com.w1zard.wzdownloader.api.TaskItem
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

enum class NavPage(val title: String) {
    NEW("新建下载"),
    TASKS("任务列表"),
    HISTORY("下载记录"),
    EXTENSION("浏览器插件"),
    SETTINGS("设置"),
    ABOUT("关于")
}

class AppViewModel(
    val onFocusRequested: () -> Unit = {},
    val onDesktopNotification: (NotifItem) -> Unit = {}
) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    val snackbarHostState = SnackbarHostState()

    var backendReady by mutableStateOf(false)
    var currentPage by mutableStateOf(NavPage.NEW)

    var settings by mutableStateOf(AppSettings())
    var appInfo by mutableStateOf(AppInfo())

    val tasks = mutableStateListOf<TaskItem>()
    val history = mutableStateListOf<HistoryItem>()
    var pendingClip by mutableStateOf<ClipItem?>(null)

    // 新建下载页状态
    var urlInput by mutableStateOf("")
    var isParsing by mutableStateOf(false)
    var parsedMedia by mutableStateOf<ParsedMedia?>(null)
    var selectedQuality by mutableStateOf("")
    var previewSlideIdx by mutableIntStateOf(0)
    var showLightbox by mutableStateOf(false)
    var showBatchDialog by mutableStateOf(false)

    // 下载记录搜索与确认弹窗
    var historyQuery by mutableStateOf("")
    var confirmCancelTask by mutableStateOf<TaskItem?>(null)
    var confirmDeleteHistory by mutableStateOf<HistoryItem?>(null)
    var confirmClearHistory by mutableStateOf(false)

    // 设置页内核更新状态
    var updatingYtdlp by mutableStateOf(false)
    var ytdlpNeedRestart by mutableStateOf(false)
    var ytdlpStatusOverride by mutableStateOf("")
    var updatingTrackers by mutableStateOf(false)
    var trackerCountDisplay by mutableIntStateOf(0)

    private var lastFocusSeq = 0

    fun start() {
        scope.launch {
            backendReady = CoreClient.ensureBackendRunning()
            if (!backendReady) {
                showMessage("后台下载守护内核启动超时，请检查防病毒拦截")
                return@launch
            }
            CoreClient.fetchSettings()?.let { settings = it }
            CoreClient.fetchAppInfo()?.let {
                appInfo = it
                trackerCountDisplay = it.tracker_count
            }
            pollLoop()
        }
    }

    private suspend fun pollLoop() {
        while (scope.isActive) {
            var nextDelay = 1800L
            runCatching {
                val s = CoreClient.fetchState()
                if (s.ok) {
                    syncList(tasks, s.tasks)
                    syncList(history, s.history)
                    pendingClip = s.pending_clip

                    // 同步浏览器插件侧发起的外观或设置修改
                    s.settings?.let { remote ->
                        if (remote.theme_mode != settings.theme_mode ||
                            remote.seed_color != settings.seed_color ||
                            remote.batch_subfolder != settings.batch_subfolder
                        ) {
                            settings = remote
                        }
                    }

                    s.toasts.forEach { t -> showMessage(t.text) }
                    s.notifications.forEach { n -> onDesktopNotification(n) }

                    if (s.focus_seq > lastFocusSeq) {
                        lastFocusSeq = s.focus_seq
                        onFocusRequested()
                    }
                    if (s.pending_parse_url.isNotBlank()) {
                        currentPage = NavPage.NEW
                        urlInput = s.pending_parse_url
                        submitUrl(s.pending_parse_url)
                    }
                    val hasActive = s.tasks.any { it.status in listOf("downloading", "processing", "queued") }
                    nextDelay = when {
                        hasActive -> 450L
                        settings.clipboard_monitor -> 950L
                        else -> 1900L
                    }
                }
            }
            delay(nextDelay)
        }
    }

    private fun <T> syncList(target: MutableList<T>, incoming: List<T>) {
        if (target == incoming) return
        target.clear()
        target.addAll(incoming)
    }

    fun showMessage(msg: String) {
        if (msg.isBlank()) return
        scope.launch {
            snackbarHostState.currentSnackbarData?.dismiss()
            snackbarHostState.showSnackbar(message = msg, duration = SnackbarDuration.Short)
        }
    }

    fun looksLikeDirectInput(raw: String): Boolean {
        val s = raw.trim()
        if (s.isEmpty()) return false
        if (Regex("^(?:magnet:\\?|thunder://|flashget://|qqdl://|ftps?://)", RegexOption.IGNORE_CASE).containsMatchIn(s)) return true
        if (s.trim('"', '\'').lowercase().endsWith(".torrent")) return true
        val m = Regex("https?://[^\\s\"'<>]+", RegexOption.IGNORE_CASE).find(s)?.value ?: return false
        val path = runCatching { java.net.URI(m).path ?: "" }.getOrDefault("").lowercase()
        return Regex("\\.(?:glb|gltf|obj|stl|fbx|blend|svg|png|jpe?g|webp|gif|bmp|ico|tiff?|avif|zip|7z|rar|tar|gz|tgz|bz2|xz|zst|iso|img|dmg|exe|msi|apk|deb|rpm|pdf|docx?|xlsx?|pptx?|epub|csv|ttf|otf|woff2?|onnx|safetensors|gguf|bin|torrent|mp4|mkv|mov|mp3|flac|wav)$")
            .containsMatchIn(path)
    }

    fun submitUrl(overrideUrl: String? = null) {
        val u = (overrideUrl ?: urlInput).trim()
        if (u.isEmpty()) {
            showMessage("请先粘贴视频链接、磁力链接或文件直链")
            return
        }
        if (isParsing) return
        isParsing = true
        parsedMedia = null
        scope.launch {
            val res = CoreClient.smartSubmit(u)
            isParsing = false
            if (!res.ok) {
                showMessage("处理失败：${res.error.ifBlank { "未知错误" }}")
                return@launch
            }
            if (res.mode == "direct_started") {
                urlInput = ""
                parsedMedia = null
                showMessage("⚡ 已开始下载：${res.title}")
                refreshNow()
                return@launch
            }
            val data = res.data
            if (data != null) {
                parsedMedia = data
                selectedQuality = data.options.firstOrNull()?.value ?: ""
                val idxMatch = Regex("[?&]img_index=(\\d+)", RegexOption.IGNORE_CASE).find(u)
                val slides = getSlideOptions(data)
                previewSlideIdx = if (idxMatch != null && slides.isNotEmpty()) {
                    ((idxMatch.groupValues[1].toIntOrNull() ?: 1) - 1).coerceIn(0, slides.lastIndex)
                } else 0
            }
        }
    }

    fun getSlideOptions(media: ParsedMedia? = parsedMedia): List<MediaOption> {
        val opts = media?.options ?: return emptyList()
        return opts.filter { o ->
            o.value != "img:all" && !o.value.startsWith("a:") && (o.kind == "image" || o.value.startsWith("v:p"))
        }
    }

    fun stepSlide(delta: Int) {
        val slides = getSlideOptions()
        if (slides.size <= 1) return
        previewSlideIdx = (previewSlideIdx + delta + slides.size) % slides.size
        val target = slides[previewSlideIdx]
        if (selectedQuality != "img:all") {
            selectedQuality = target.value
        }
    }

    fun startSelectedParsedDownload() {
        val media = parsedMedia ?: return
        if (selectedQuality.isBlank()) return
        val opt = media.options.find { it.value == selectedQuality }
        val lbl = opt?.label ?: selectedQuality
        scope.launch {
            val r = CoreClient.addTask(media.url, selectedQuality, lbl)
            if (r.ok) {
                val slides = getSlideOptions(media)
                if (selectedQuality == "img:all" && slides.size > 1) {
                    showMessage("已批量添加全部 ${slides.size} 项下载任务：${media.title}")
                } else {
                    showMessage("已加入下载队列：${media.title}（$lbl）")
                }
                parsedMedia = null
                urlInput = ""
                refreshNow()
            } else {
                showMessage("添加任务失败：${r.error}")
            }
        }
    }

    fun pasteAndSubmit() {
        scope.launch {
            val clip = CoreClient.readClipboard()
            if (clip.isNotBlank()) {
                urlInput = clip
                submitUrl(clip)
            } else {
                showMessage("剪贴板为空")
            }
        }
    }

    fun addTorrentFiles(paths: List<String>) {
        if (paths.isEmpty()) return
        scope.launch {
            val r = CoreClient.addTorrents(paths)
            if (r.ok && r.count > 0) {
                showMessage("⚡ 已添加 ${r.count} 个 BT 种子任务：${r.titles.joinToString("、")}")
                refreshNow()
            } else if (r.error.isNotBlank()) {
                showMessage("添加种子失败：${r.error}")
            }
        }
    }

    fun submitBatch(text: String, preset: String) {
        if (text.isBlank()) {
            showMessage("请先粘贴至少一条链接")
            return
        }
        scope.launch {
            val r = CoreClient.batchAdd(text, preset)
            if (r.ok) {
                showBatchDialog = false
                showMessage("已提交 ${r.count} 条链接，后台正在依次入队下载")
                refreshNow()
            } else {
                showMessage(r.error.ifBlank { "批量导入失败" })
            }
        }
    }

    fun acceptClipBanner() {
        val u = pendingClip?.url ?: return
        pendingClip = null
        scope.launch { CoreClient.dismissClip() }
        currentPage = NavPage.NEW
        urlInput = u
        submitUrl(u)
    }

    fun dismissClipBanner() {
        pendingClip = null
        scope.launch { CoreClient.dismissClip() }
    }

    fun taskAction(action: String, id: String = "") {
        scope.launch {
            CoreClient.taskAction(action, id)
            refreshNow()
        }
    }

    fun historyAction(action: String, id: String = "", path: String = "", deleteFile: Boolean = false) {
        scope.launch {
            CoreClient.historyAction(action, id, path, deleteFile)
            refreshNow()
        }
    }

    fun redownload(url: String) {
        currentPage = NavPage.NEW
        urlInput = url
        submitUrl(url)
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings, silent: Boolean = false) {
        val next = transform(settings)
        settings = next
        scope.launch {
            CoreClient.saveSettings(next)?.let { settings = it }
            if (!silent) showMessage("设置已保存")
        }
    }

    fun triggerExtensionAction(mode: String) {
        scope.launch {
            val r = CoreClient.installExtension(mode)
            if (r.ok) showMessage(r.msg) else showMessage(r.error.ifBlank { "操作失败" })
        }
    }

    fun updateYtdlpCore() {
        if (updatingYtdlp) return
        updatingYtdlp = true
        scope.launch {
            val r = CoreClient.updateYtdlp()
            updatingYtdlp = false
            if (r.ok) {
                showMessage(r.msg)
                if (r.need_restart) {
                    ytdlpNeedRestart = true
                    ytdlpStatusOverride = "已下载 yt-dlp ${r.version}（点击右侧立即热重载内核生效）"
                }
            } else {
                showMessage(r.error.ifBlank { "检查更新失败" })
            }
        }
    }

    fun resetYtdlpCore() {
        scope.launch {
            val r = CoreClient.resetYtdlp()
            if (r.ok) {
                showMessage(r.msg)
                if (r.removed) ytdlpNeedRestart = true
            } else {
                showMessage(r.error.ifBlank { "还原失败" })
            }
        }
    }

    fun reloadDaemonCore() {
        scope.launch {
            showMessage("正在热重载后台解析内核...")
            val ok = CoreClient.restartBackendCore()
            if (ok) {
                ytdlpNeedRestart = false
                ytdlpStatusOverride = ""
                CoreClient.fetchAppInfo()?.let { appInfo = it }
                showMessage("✓ 解析内核热重载完成，新版本已生效！")
            } else {
                showMessage("内核重载失败，请重启软件")
            }
        }
    }

    fun updateBtTrackers() {
        if (updatingTrackers) return
        updatingTrackers = true
        scope.launch {
            val r = CoreClient.updateTrackers()
            updatingTrackers = false
            if (r.ok) {
                trackerCountDisplay = r.count
                showMessage(r.msg)
            } else {
                showMessage(r.error.ifBlank { "更新 Tracker 失败" })
            }
        }
    }

    fun openExternalUrl(url: String) {
        scope.launch { CoreClient.openUrl(url) }
    }

    suspend fun refreshNow() {
        runCatching {
            val s = CoreClient.fetchState()
            if (s.ok) {
                syncList(tasks, s.tasks)
                syncList(history, s.history)
            }
        }
    }
}
