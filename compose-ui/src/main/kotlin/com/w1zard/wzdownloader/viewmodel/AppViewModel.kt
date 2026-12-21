package com.w1zard.wzdownloader.viewmodel

import androidx.compose.material3.SnackbarDuration
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import com.w1zard.wzdownloader.api.AppInfo
import com.w1zard.wzdownloader.api.CheckReport
import com.w1zard.wzdownloader.api.ExistingDownload
import com.w1zard.wzdownloader.api.AppSettings
import com.w1zard.wzdownloader.api.ClipItem
import com.w1zard.wzdownloader.api.CoreClient
import com.w1zard.wzdownloader.api.HistoryItem
import com.w1zard.wzdownloader.api.MediaOption
import com.w1zard.wzdownloader.api.MagnetPreview
import com.w1zard.wzdownloader.api.NotifItem
import com.w1zard.wzdownloader.api.ParsedMedia
import com.w1zard.wzdownloader.api.TaskItem
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import com.w1zard.wzdownloader.api.GenericResp
import com.w1zard.wzdownloader.api.ComponentUpdate
import com.w1zard.wzdownloader.api.ToolReport
import com.w1zard.wzdownloader.api.SmartSubmitResp
import com.w1zard.wzdownloader.api.StateResp
import com.w1zard.wzdownloader.window.DesktopActions
import com.w1zard.wzdownloader.window.NativeWin32
import java.awt.Frame
import java.io.File
import java.util.UUID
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
    val onDesktopNotification: (NotifItem) -> Unit = {},
    val onClipboardDetected: (Boolean) -> Unit = {}
) {
    val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    val snackbarHostState = SnackbarHostState()

    var backendReady by mutableStateOf(false)
    var currentPage by mutableStateOf(NavPage.NEW)

    var settings by mutableStateOf(AppSettings())
    var appInfo by mutableStateOf(AppInfo())

    val tasks = mutableStateListOf<TaskItem>()
    // Reverse only the view. The core still schedules tasks in the order they were added.
    val newestTasksFirst: List<TaskItem> get() = tasks.toList().asReversed()
    val history = mutableStateListOf<HistoryItem>()
    var pendingClip by mutableStateOf<ClipItem?>(null)
        private set
    private var dismissedClipTs: Double? = null
    private val pollNow = Channel<Unit>(Channel.CONFLATED)

    // 新建下载页状态
    var urlInput by mutableStateOf("")
    val destination: String?
        get() = settings.last_download_dir.takeIf { settings.use_last_dir && it.isNotBlank() }

    private var choosingDirectory = false

    fun pickDownloadDirectory(parent: Frame?, setDefault: Boolean) {
        if (choosingDirectory) return
        choosingDirectory = true
        val initial = if (setDefault) settings.save_dir else destination ?: settings.save_dir
        scope.launch {
            try {
                val folder = NativeWin32.chooseDirectory(parent, initial)
                if (folder.isNullOrBlank()) return@launch
                if (setDefault) updateSettings({ it.copy(save_dir = folder) })
                else chooseDestination(true, folder)
            } finally {
                choosingDirectory = false
            }
        }
    }

    fun chooseDestination(useLast: Boolean, folder: String? = null) {
        updateSettings({ old ->
            old.copy(use_last_dir = useLast, last_download_dir = folder ?: old.last_download_dir)
        }, silent = true)
    }
    fun toggleFavorite(path: String) {
        if (path.isBlank()) return
        updateSettings({ current ->
            val existing = current.favorite_dirs.any { it.equals(path, ignoreCase = true) }
            current.copy(favorite_dirs = if (existing) current.favorite_dirs.filterNot { it.equals(path, true) }
                                        else current.favorite_dirs + path)
        })
    }

    var batchDraft by mutableStateOf("")
    var isParsing by mutableStateOf(false)
    private var parseId: String? = null
    var magnetPreview by mutableStateOf<MagnetPreview?>(null)
        private set
    var cancellingMagnet by mutableStateOf(false)
        private set
    private var lastMagnetError by mutableStateOf<Pair<String, String>?>(null)
    val magnetError get() = lastMagnetError?.takeIf { it.first == urlInput.trim() }?.second
    var parsedMedia by mutableStateOf<ParsedMedia?>(null)
    var playlist by mutableStateOf<SmartSubmitResp?>(null)
        private set
    var loadingPlaylist by mutableStateOf(false)
        private set
    var selectedQuality by mutableStateOf("")
    var previewSlideIdx by mutableIntStateOf(0)
    var showLightbox by mutableStateOf(false)
    var showBatchDialog by mutableStateOf(false)

    // 下载记录搜索与确认弹窗
    var historyQuery by mutableStateOf("")
    var duplicate by mutableStateOf<ExistingDownload?>(null)
        private set
    private var duplicateDirect = ""
    val supplementJobs = mutableStateMapOf<String, String>()
    var checkReport by mutableStateOf<CheckReport?>(null)
    var checkingComponents by mutableStateOf(false)
        private set
    var confirmCancelTask by mutableStateOf<TaskItem?>(null)
    var confirmDeleteHistory by mutableStateOf<HistoryItem?>(null)
    var confirmClearHistory by mutableStateOf(false)

    // 设置页内核更新状态
    var ytdlpAction by mutableStateOf("")
        private set
    var ytdlpCheck by mutableStateOf<GenericResp?>(null)
        private set
    var showYtdlpUpdate by mutableStateOf(false)
    var ytdlpStatusOverride by mutableStateOf("")
        private set
    val ytdlpNeedRestart get() = ytdlpStatusOverride.isNotBlank()
    var updatingTrackers by mutableStateOf(false)
    fun refreshTrackerStatus() {
        if (backendReady) scope.launch { CoreClient.fetchAppInfo()?.let { appInfo = it } }
    }

    var selection by mutableStateOf<SmartSubmitResp?>(null)
    var submittingSelection by mutableStateOf(false)
    private data class IncomingLink(val url: String, val historyId: String = "")
    private val torrentQueue = ArrayDeque<IncomingLink>()
    private var historyRevision = ""
    private var eventAck = ""
    private var manualNext: IncomingLink? = null
    var waitingLinks by mutableIntStateOf(0)
        private set
    var addingTask by mutableStateOf(false)
        private set
    private var submissionKey: List<Any?>? = null
    private var submissionId = ""
    var filename by mutableStateOf("")
    var clipStart by mutableStateOf("")
    var clipEnd by mutableStateOf("")
    var transcode by mutableStateOf(false)
    var editExpanded by mutableStateOf(false)
    var checkingRelease by mutableStateOf(false)
    var release by mutableStateOf<GenericResp?>(null)
    var startup by mutableStateOf(DesktopActions.startsOnLogin())
    var finishAction by mutableStateOf("none")
    var countdown by mutableIntStateOf(0)
    private var lastSuccess = -1
    private var lastCancel = -1
    private var pendingSuccess = false
    private var timerId = 0L
    private val saveMutex = Mutex()
    var saving by mutableIntStateOf(0)
        private set

    fun toggleStartup(enabled: Boolean) {
        runCatching { DesktopActions.setStartsOnLogin(enabled) }
            .onSuccess { startup = enabled; showMessage(if (enabled) "登录时将静默启动到托盘" else "已关闭登录启动") }
            .onFailure { showMessage(it.message ?: "无法修改启动设置") }
    }

    var toolReport by mutableStateOf<ToolReport?>(null)
    var toolAction by mutableStateOf("")
        private set

    fun manageTool(action: String, key: String = "") {
        if (action == "cancel") {
            scope.launch { CoreClient.toolAction("cancel") }
            return
        }
        if (toolAction.isNotEmpty()) return
        toolAction = action
        if (toolReport == null) toolReport = ToolReport()
        scope.launch {
            try {
                val report = CoreClient.toolAction(action, key)
                toolReport = if (report.tools.isNotEmpty()) report
                             else report.copy(tools = toolReport?.tools.orEmpty())
            } finally {
                toolAction = ""
            }
        }
    }

    var componentUpdate by mutableStateOf(ComponentUpdate())
        private set
    var updateHidden by mutableStateOf(false)

    fun requestComponents(install: Boolean = false) {
        val app = release?.takeIf { it.incremental } ?: return
        if (componentUpdate.busy || install && componentUpdate.state != "ready") return
        componentUpdate = if (install) componentUpdate.copy(state = "preparing", msg = "正在准备新版目录…")
                          else ComponentUpdate(state = "checking", msg = "正在检查可复用的文件…")
        scope.launch {
            var action = if (install) "install" else "plan"
            while (isActive) {
                val status = CoreClient.updateComponents(action, app.version)
                componentUpdate = when {
                    !status.ok -> ComponentUpdate(state = "error", msg = status.error)
                    status.version != app.version -> ComponentUpdate(state = "error", msg = "更新版本已变化，请重新检查。")
                    else -> status
                }
                if (!componentUpdate.busy) break
                delay(350)
                action = "status"
            }
            if (updateHidden) {
                // A preview still needs consent. Tell the user where it is without interrupting downloads.
                showMessage(if (componentUpdate.state == "ready") "增量检查完成，可在「关于」查看"
                            else componentUpdate.msg + " 在「关于」查看。")
            }
        }
    }

    fun cancelComponentUpdate() {
        val version = release?.version ?: return
        scope.launch { CoreClient.updateComponents("cancel", version) }
    }

    fun checkRelease(manual: Boolean = true) {
        if (updateHidden && release != null) {
            updateHidden = false
            return
        }
        if (checkingRelease || componentUpdate.busy) return
        updateHidden = false
        componentUpdate = ComponentUpdate()
        checkingRelease = true
        scope.launch {
            val r = CoreClient.checkRelease()
            checkingRelease = false
            when {
                r.ok && r.updated -> release = r
                manual && r.ok -> showMessage("当前已是最新版本")
                manual -> showMessage(r.error)
            }
        }
    }

    fun chooseFinish(value: String) {
        timerId++
        countdown = 0
        pendingSuccess = false
        finishAction = value
    }

    private fun observeCompletion(s: StateResp) {
        val stopped = lastCancel >= 0 && (lastCancel != s.cancel_seq || s.completed_seq < lastSuccess)
        if (stopped || s.tasks.any { it.status == "error" }) {
            chooseFinish("none")
        } else if (lastSuccess >= 0 && s.completed_seq > lastSuccess && finishAction != "none") {
            pendingSuccess = true
        }
        lastSuccess = s.completed_seq
        lastCancel = s.cancel_seq
        if (countdown > 0 && (s.tasks.isNotEmpty() || s.importing > 0)) chooseFinish("none")
        if (pendingSuccess && s.tasks.isEmpty() && s.importing == 0 && countdown == 0) {
            pendingSuccess = false
            if (finishAction == "notify") {
                showMessage("全部任务下载完成")
                onDesktopNotification(NotifItem("WZ下载器", "本轮全部任务已完成"))
                chooseFinish("none")
            } else if (finishAction in listOf("shutdown", "hibernate")) {
                onFocusRequested()
                countdown = 60
                val id = ++timerId
                scope.launch { runCountdown(id) }
            }
        }
    }

    private suspend fun runCountdown(id: Long) {
        if (id != timerId) return
        val action = finishAction
        val completed = lastSuccess
        val cancelled = lastCancel
        while (countdown > 0) {
            delay(1000)
            if (id != timerId) return
            if (countdown == 1) break
            countdown--
        }
        val s = runCatching { CoreClient.fetchState() }.getOrElse {
            if (id != timerId) return
            chooseFinish("none")
            showMessage("无法确认队列状态，已取消电源操作")
            return
        }
        if (id != timerId) return
        if (countdown != 1 || !s.ok || s.tasks.isNotEmpty() || s.importing != 0 ||
            s.completed_seq != completed || s.cancel_seq != cancelled || finishAction != action) {
            chooseFinish("none")
            return
        }
        chooseFinish("none")
        runCatching { withContext(Dispatchers.IO) { DesktopActions.finishQueue(action) } }
            .onFailure { showMessage(it.message ?: "电源操作失败") }
    }

    fun fillDroppedLinks(links: List<String>): Boolean {
        if (isParsing || selection != null) {
            showMessage("请先完成当前解析或选择")
            return false
        }
        if (links.isEmpty()) {
            showMessage("没有找到可用链接，请拖入网页链接或选中的网址")
            return false
        }
        if (links.size > 1) {
            batchDraft = links.joinToString("\n")
            showBatchDialog = true
            return true
        }
        val url = links.single()
        if (url != urlInput) {
            parsedMedia = null
            selectedQuality = ""
        }
        urlInput = url
        return true
    }

    fun acceptDrop(files: List<File>, text: String) {
        if (selection != null || isParsing) { showMessage("请先完成当前选择"); return }
        currentPage = NavPage.NEW
        scope.launch {
            val lines = runCatching {
                withContext(Dispatchers.IO) {
                    val links = mutableListOf<String>()
                    files.forEach { file ->
                        when (file.extension.lowercase()) {
                            "torrent" -> links.add(file.absolutePath)
                            "txt" -> {
                                require(file.length() <= 2097152) { "链接文件请控制在 2 MB 以内" }
                                links.addAll(file.readLines())
                            }
                        }
                    }
                    links.addAll(text.lines())
                    links.map { it.trim().removePrefix("\uFEFF") }.filter { it.isNotEmpty() && !it.startsWith("#") }.distinct()
                }
            }.getOrElse { showMessage(it.message ?: "文件读取失败"); return@launch }
            val (seeds, urls) = lines.partition { it.startsWith("magnet:", true) ||
                it.substringBefore('?').endsWith(".torrent", true) }
            if (seeds.isNotEmpty()) addTorrentFiles(seeds)
            when {
                urls.size == 1 && seeds.isEmpty() -> { urlInput = urls[0]; submitUrl() }
                urls.isNotEmpty() -> submitBatch(urls.joinToString("\n"), "best")
                seeds.isEmpty() -> showMessage("请拖入网页链接、.torrent 或 .txt 文件")
            }
        }
    }

    fun nextTorrent() {
        if (isParsing || selection != null || addingTask || parsedMedia != null || duplicate != null) return
        val next = manualNext ?: torrentQueue.removeFirstOrNull() ?: return
        manualNext = null
        waitingLinks = torrentQueue.size
        urlInput = next.url
        submitUrl(historyId = next.historyId)
    }

    fun editUrl(text: String) {
        if (urlInput != text) parsedMedia = null
        urlInput = text
        if (text.isBlank()) {
            manualNext = null
            playlist = null
            nextTorrent()
        }
    }

    fun openPlaylist() {
        val media = parsedMedia ?: return
        if (selection != null || loadingPlaylist || media.playlist_url.isBlank()) return
        playlist?.let {
            selection = it
            return
        }
        fetchPlaylist(media, open = true)
    }

    private fun fetchPlaylist(media: ParsedMedia, open: Boolean) {
        loadingPlaylist = open
        scope.launch {
            val result = CoreClient.playlist(media.playlist_url)
            // Only the video that requested this list can receive it.
            if (parsedMedia !== media) return@launch
            loadingPlaylist = false
            if (result.ok && result.kind == "playlist" && result.items.isNotEmpty()) {
                playlist = result
                if (open && currentPage == NavPage.NEW && selection == null) selection = result
            } else if (open) {
                showMessage(result.error.ifBlank { "没有可用的播放列表" })
            }
        }
    }

    fun finishSelection() {
        val returnToVideo = selection != null && selection === playlist
        selection = null
        if (returnToVideo) return
        urlInput = ""
        nextTorrent()
    }

    fun confirmSelection(indices: Set<Int>, preset: String) {
        val list = selection ?: return
        if (submittingSelection || indices.isEmpty()) return
        submittingSelection = true
        scope.launch {
            val result = CoreClient.confirmSelection(list.token, indices, preset, destination)
            submittingSelection = false
            if (result.ok) {
                showMessage("已提交 " + result.count + " 项")
                if (list === playlist) {
                    playlist = null
                    parsedMedia = null
                }
                finishSelection()
                refreshNow()
            } else showMessage(result.error)
        }
    }

    private var lastFocusSeq = 0
    private var started = false

    fun start() {
        if (started) return
        started = true
        scope.launch {
            backendReady = CoreClient.ensureBackendRunning()
            if (!backendReady) {
                started = false
                showMessage(CoreClient.startupError ?: "后台下载内核启动超时，请尝试重新打开软件")
                return@launch
            }
            CoreClient.fetchSettings()?.let { settings = it }
            CoreClient.fetchAppInfo()?.let {
                appInfo = it
            }
            if (settings.check_updates) checkRelease(false)
            if (settings.check_ytdlp_updates) checkYtdlpCore(manual = false)
            pollLoop()
        }
    }

    private suspend fun pollLoop() {
        while (scope.isActive) {
            var nextDelay = 1800L
            runCatching {
                val s = CoreClient.fetchState(eventAck, historyRevision)
                if (s.ok) {
                    syncList(tasks, s.tasks)
                    applyHistory(s)
                    observeCompletion(s)
                    s.magnet_preview?.takeIf { it.id == parseId }?.let { magnetPreview = it }
                    val clip = s.pending_clip?.takeIf {
                        settings.clipboard_monitor && it.url.isNotBlank() && it.ts != dismissedClipTs
                    }
                    if (clip != pendingClip) {
                        pendingClip = clip
                        if (clip != null) onClipboardDetected(clip.direct)
                    }

                    // 同步浏览器插件侧发起的外观或设置修改
                    s.settings?.let { remote ->
                        if (saving == 0 && (remote.theme_mode != settings.theme_mode ||
                            remote.seed_color != settings.seed_color ||
                            remote.batch_subfolder != settings.batch_subfolder)
                        ) {
                            settings = remote
                        }
                    }

                    if (s.event_id.isBlank() || s.event_id != eventAck) {
                        s.toasts.forEach { t -> showMessage(t.text) }
                        s.notifications.forEach { n -> runCatching { onDesktopNotification(n) } }
                        val incoming = s.parse_urls.ifEmpty { listOf(s.pending_parse_url).filter(String::isNotBlank) }
                        if (incoming.isNotEmpty()) {
                            currentPage = NavPage.NEW
                            torrentQueue.addAll(incoming.map { IncomingLink(it) })
                            waitingLinks = torrentQueue.size
                            nextTorrent()
                        }
                        eventAck = s.event_id
                    }

                    if (s.focus_seq > lastFocusSeq) {
                        lastFocusSeq = s.focus_seq
                        onFocusRequested()
                    }
                    val hasActive = s.tasks.any { it.status in listOf("downloading", "processing", "queued") }
                    nextDelay = when {
                        hasActive || isParsing -> 450L
                        settings.clipboard_monitor -> 500L
                        else -> 1900L
                    }
                }
            }
            withTimeoutOrNull(nextDelay) { pollNow.receive() }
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
            snackbarHostState.showSnackbar(
                message = msg,
                withDismissAction = true,
                duration = SnackbarDuration.Short
            )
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

    fun cancelMagnet() {
        val id = magnetPreview?.id ?: return
        if (cancellingMagnet) return
        cancellingMagnet = true
        scope.launch {
            if (!CoreClient.cancelMagnet(id) && parseId == id) {
                cancellingMagnet = false
                showMessage("未能取消获取，请重试")
            }
        }
    }

    fun submitUrl(overrideUrl: String? = null, historyId: String = "", forceCopy: Boolean = false) {
        val u = (overrideUrl ?: urlInput).trim()
        if (u.isEmpty()) {
            showMessage("请先粘贴视频链接、磁力链接或文件直链")
            return
        }
        if (isParsing || selection != null || addingTask || duplicate != null) return
        if (pendingClip?.url == u.trimEnd('?')) dismissClipBanner()
        val id = UUID.randomUUID().toString()
        parseId = id
        isParsing = true
        parsedMedia = null
        playlist = null
        loadingPlaylist = false
        lastMagnetError = null
        pollNow.trySend(Unit)
        scope.launch {
            val res = CoreClient.smartSubmit(u, id, historyId, forceCopy, destination)
            val wasMagnet = magnetPreview != null || u.contains("magnet:?", true)
            isParsing = false
            parseId = null
            magnetPreview = null
            cancellingMagnet = false
            if (manualNext != null && res.mode != "selection") {
                nextTorrent()
                return@launch
            }
            if (res.mode == "cancelled") {
                nextTorrent()
                return@launch
            }
            if (!res.ok) {
                if (wasMagnet && torrentQueue.isEmpty() && u == urlInput.trim() && res.error.isNotBlank()) {
                    lastMagnetError = u to res.error
                    return@launch
                }
                nextTorrent()
                showMessage("处理失败：${res.error.ifBlank { "未知错误" }}")
                return@launch
            }
            if (res.duplicate != null) {
                duplicateDirect = u
                duplicate = res.duplicate
                return@launch
            }
            if (res.mode == "selection") {
                selection = res
                return@launch
            }
            if (res.mode == "direct_started") {
                urlInput = ""
                parsedMedia = null
                showMessage("⚡ 已开始下载：${res.title}")
                nextTorrent()
                refreshNow()
                return@launch
            }
            val data = res.data
            if (data != null) {
                if (urlInput.trim() != u) {
                    if (urlInput.isBlank()) nextTorrent()
                    return@launch
                }
                filename = ""
                clipStart = ""
                clipEnd = ""
                transcode = false
                editExpanded = false
                parsedMedia = data
                selectedQuality = data.options.firstOrNull()?.value ?: ""
                if (data.playlist_url.isNotBlank() && !data.playlist_known) {
                    fetchPlaylist(data, open = false)
                }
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

    // X videos have their own quality choices. Only the photo group belongs to “all images”.
    fun previewSlides(media: ParsedMedia): List<MediaOption> {
        val slides = getSlideOptions(media)
        val chosen = media.options.firstOrNull { it.value == selectedQuality }
        return if (chosen != null && selectedQuality != "img:all" && chosen !in slides) {
            listOf(chosen)
        } else slides
    }

    fun stepSlide(delta: Int) {
        val slides = parsedMedia?.let { previewSlides(it) } ?: return
        if (slides.size <= 1) return
        previewSlideIdx = (previewSlideIdx + delta + slides.size) % slides.size
        val target = slides[previewSlideIdx]
        if (selectedQuality != "img:all") {
            selectedQuality = target.value
        }
    }

    fun startSelectedParsedDownload(forceCopy: Boolean = false) {
        val media = parsedMedia ?: return
        if (selectedQuality.isBlank() || addingTask || selection != null || duplicate != null) return
        val choice = selectedQuality
        val lbl = media.options.find { it.value == choice }?.label ?: choice
        val video = choice.startsWith("v:")
        val name = if (choice == "img:all") "" else filename
        val start = if (video) clipStart else ""
        val end = if (video) clipEnd else ""
        val convert = video && transcode
        val folder = destination
        val key = listOf(media.url, choice, name, start, end, convert, folder, forceCopy)
        if (submissionKey != key) {
            submissionId = UUID.randomUUID().toString()
            submissionKey = key
        }
        addingTask = true
        scope.launch {
            val r = try {
                CoreClient.addTask(media.url, choice, lbl, name, start, end, convert, folder, submissionId, forceCopy)
            } finally { addingTask = false }
            if (r.duplicate != null) {
                duplicateDirect = ""
                duplicate = r.duplicate
                return@launch
            }
            if (r.ok) {
                submissionKey = null
                val slides = getSlideOptions(media)
                if (choice == "img:all" && slides.size > 1) {
                    showMessage("已批量添加全部 ${slides.size} 项下载任务：${media.title}")
                } else {
                    showMessage("已加入下载队列：${media.title}（$lbl）")
                }
                if (parsedMedia === media) {
                    if (selection === playlist) selection = null
                    playlist = null
                    parsedMedia = null
                    urlInput = ""
                }
                nextTorrent()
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
                redownload(clip)
            } else {
                showMessage("剪贴板为空")
            }
        }
    }

    fun addTorrentFiles(paths: List<String>) {
        torrentQueue.addAll(paths.map { IncomingLink(it) })
        waitingLinks = torrentQueue.size
        nextTorrent()
    }

    fun submitBatch(text: String, preset: String) {
        if (text.isBlank()) {
            showMessage("请先粘贴至少一条链接")
            return
        }
        val (seeds, remaining) = text.lines().map { it.trim() }.filter { it.isNotBlank() }.distinct()
            .partition { it.contains("magnet:?", true) || it.substringBefore('?').substringBefore('#')
                .trim('"', '\'').endsWith(".torrent", true) }
        if (seeds.isNotEmpty()) {
            showBatchDialog = false
            currentPage = NavPage.NEW
            addTorrentFiles(seeds)
            if (remaining.isEmpty()) return
        }
        scope.launch {
            val r = CoreClient.batchAdd(remaining.joinToString("\n"), preset, destination)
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
        if (isParsing || selection != null) return
        val u = pendingClip?.url ?: return
        dismissClipBanner()
        currentPage = NavPage.NEW
        urlInput = u
        submitUrl(u)
    }

    fun dismissClipBanner() {
        val ts = pendingClip?.ts ?: return
        dismissedClipTs = ts
        pendingClip = null
        scope.launch { CoreClient.dismissClip(ts) }
    }

    fun taskAction(action: String, id: String = "") {
        scope.launch {
            if (!CoreClient.taskAction(action, id)) showMessage("操作未完成，请检查内核是否在线")
            refreshNow()
        }
    }

    fun historyAction(action: String, id: String = "", path: String = "", deleteFile: Boolean = false) {
        scope.launch {
            val result = CoreClient.historyAction(action, id, path, deleteFile)
            if (!result.ok) showMessage(result.error.ifBlank { "文件操作失败" })
            refreshNow()
        }
    }

    fun resolveDuplicate(action: String) {
        val previous = duplicate ?: return
        val direct = duplicateDirect
        duplicate = null
        duplicateDirect = ""
        when (action) {
            "copy" -> if (direct.isNotBlank()) submitUrl(direct, forceCopy = true) else startSelectedParsedDownload(true)
            "existing" -> {
                if (previous.path.isNotBlank()) historyAction("open_file", previous.id, previous.path)
                else {
                    if (previous.status in listOf("paused", "error")) taskAction("resume", previous.id)
                    currentPage = NavPage.TASKS
                }
                editUrl("")
                nextTorrent()
            }
            else -> if (direct.isNotBlank()) nextTorrent()
        }
    }

    fun supplement(item: HistoryItem, kind: String) {
        if (item.id in supplementJobs) return
        supplementJobs[item.id] = kind
        scope.launch {
            try {
                val result = CoreClient.supplement(item.id, kind)
                showMessage(if (result.ok) result.msg else result.error.ifBlank { "未能保存附件" })
                refreshNow()
            } finally { supplementJobs.remove(item.id) }
        }
    }

    fun checkComponents() {
        if (checkingComponents) return
        checkingComponents = true
        scope.launch {
            try { checkReport = CoreClient.diagnostics() }
            finally { checkingComponents = false }
        }
    }

    fun redownload(url: String, historyId: String = "") {
        currentPage = NavPage.NEW
        if (selection != null || addingTask || magnetPreview != null || duplicate != null) {
            torrentQueue.addLast(IncomingLink(url, historyId))
            waitingLinks = torrentQueue.size
            return
        }
        if (isParsing) {
            if (url != urlInput || historyId.isNotBlank()) manualNext = IncomingLink(url, historyId)
            return
        }
        urlInput = url
        submitUrl(url, historyId)
    }

    fun updateSettings(transform: (AppSettings) -> AppSettings, silent: Boolean = false) {
        val next = transform(settings)
        val monitorChanged = next.clipboard_monitor != settings.clipboard_monitor
        if (monitorChanged && !next.clipboard_monitor) pendingClip = null
        settings = next
        saving++
        scope.launch {
            saveMutex.withLock {
                val saved = CoreClient.saveSettings(next)
                saving--
                if (saving == 0) {
                    if (saved != null) settings = saved
                    else CoreClient.fetchSettings()?.let { settings = it }
                }
                if (saved == null) showMessage("设置未能保存，请确认内核正在运行")
                else if (!silent) showMessage("设置已保存")
                if (monitorChanged) pollNow.trySend(Unit)
            }
        }
    }

    fun triggerExtensionAction(mode: String) {
        scope.launch {
            val r = CoreClient.installExtension(mode)
            if (r.ok) showMessage(r.msg) else showMessage(r.error.ifBlank { "操作失败" })
        }
    }

    private fun runCoreAction(label: String, action: suspend () -> Unit) {
        if (ytdlpAction.isNotEmpty()) return
        ytdlpAction = label
        scope.launch {
            try {
                action()
            } finally {
                ytdlpAction = ""
            }
        }
    }

    fun checkYtdlpCore(manual: Boolean = true) {
        if (ytdlpNeedRestart || !backendReady) return
        runCoreAction("检查中…") {
            val result = CoreClient.checkYtdlp()
            ytdlpCheck = result
            showYtdlpUpdate = result.ok && result.update_available && (manual || settings.check_ytdlp_updates)
            if (manual && !showYtdlpUpdate) {
                showMessage(if (result.ok) "解析内核已是最新版" else result.error.ifBlank { "暂时无法检查解析内核更新" })
            }
        }
    }

    fun updateYtdlpCore() {
        if (ytdlpNeedRestart || ytdlpCheck?.update_available != true) return
        runCoreAction("下载中…") {
            showYtdlpUpdate = false
            val r = CoreClient.updateYtdlp()
            if (r.ok) {
                ytdlpCheck = null
                showMessage(r.msg)
                if (r.need_restart) {
                    ytdlpStatusOverride = "已下载 yt-dlp ${r.version}，重载内核或重启软件后生效。"
                }
            } else {
                showMessage(r.error.ifBlank { "下载内核更新失败" })
            }
        }
    }

    fun resetYtdlpCore() {
        runCoreAction("还原中…") {
            val r = CoreClient.resetYtdlp()
            if (r.ok) {
                showMessage(r.msg)
                ytdlpCheck = null
                showYtdlpUpdate = false
                if (r.removed) ytdlpStatusOverride = "重载内核或重启软件后恢复内置版本。"
            } else {
                showMessage(r.error.ifBlank { "还原失败" })
            }
        }
    }

    fun reloadDaemonCore() {
        if (tasks.any { it.status in listOf("downloading", "processing", "queued") } || isParsing ||
            addingTask || submittingSelection || selection != null || duplicate != null || supplementJobs.isNotEmpty()) {
            showMessage("请先暂停下载并等待当前操作完成，再重载内核")
            return
        }
        runCoreAction("重载中…") {
            val state = runCatching { CoreClient.fetchState(revision = historyRevision) }.getOrNull()
            if (state != null && (state.importing > 0 || state.tasks.any { it.status in listOf("downloading", "processing", "queued") })) {
                showMessage("仍有下载或导入任务，请稍后再重载")
                return@runCoreAction
            }
            val old = parsedMedia
            val input = urlInput
            isParsing = true
            parsedMedia = null
            playlist = null
            loadingPlaylist = false
            try {
                showMessage("正在重载解析内核…")
                val ok = CoreClient.restartBackendCore()
                if (!ok) {
                    showMessage(CoreClient.startupError ?: "无法重载内核，请退出托盘中的旧实例后重启软件")
                    return@runCoreAction
                }
                ytdlpStatusOverride = ""
                eventAck = ""
                historyRevision = ""
                lastFocusSeq = 0
                CoreClient.fetchAppInfo()?.let { appInfo = it }
                if (old != null && urlInput == input) {
                    // Refresh the native preview without the auto-download branch of smart submission.
                    val result = CoreClient.refreshPreview(old.url)
                    if (urlInput != input) return@runCoreAction
                    val data = result.data
                    if (!result.ok || data == null || data.options.isEmpty()) {
                        showMessage("内核已重载，预览刷新失败。原链接已保留，请重新解析")
                        return@runCoreAction
                    }
                    val fresh = data.copy(playlist_url = old.playlist_url, playlist_known = old.playlist_known)
                    parsedMedia = fresh
                    previewSlideIdx = previewSlideIdx.coerceIn(0, maxOf(0, getSlideOptions(fresh).lastIndex))
                    if (fresh.playlist_url.isNotBlank() && !fresh.playlist_known) fetchPlaylist(fresh, open = false)
                    if (fresh.options.none { it.value == selectedQuality }) {
                        selectedQuality = ""
                        showMessage("原选项已不可用，请重新选择画质或媒体")
                        return@runCoreAction
                    }
                }
                showMessage(if (old == null) "解析内核已重载" else "解析内核和预览已刷新")
            } finally {
                isParsing = false
                pollNow.trySend(Unit)
                nextTorrent()
            }
        }
    }

    fun updateBtTrackers() {
        if (updatingTrackers) return
        updatingTrackers = true
        scope.launch {
            val r = CoreClient.updateTrackers()
            refreshTrackerStatus()
            updatingTrackers = false
            if (r.ok) {
                showMessage(r.msg)
            } else {
                showMessage(r.error.ifBlank { "更新 Tracker 失败" })
            }
        }
    }

    fun openExternalUrl(url: String) {
        scope.launch { CoreClient.openUrl(url) }
    }

    private fun applyHistory(state: StateResp) {
        if (!state.history_changed) return
        historyRevision = state.history_revision
        syncList(history, state.history)
    }

    suspend fun refreshNow() {
        runCatching {
            val s = CoreClient.fetchState(revision = historyRevision)
            if (s.ok) {
                syncList(tasks, s.tasks)
                applyHistory(s)
            }
        }
    }
}
