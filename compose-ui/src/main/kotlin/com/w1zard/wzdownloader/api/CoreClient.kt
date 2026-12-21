package com.w1zard.wzdownloader.api

import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.toComposeImageBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import org.jetbrains.skia.Image
import java.io.File
import java.net.ProxySelector
import java.net.URI
import java.net.URLEncoder
import java.net.http.HttpClient
import java.net.http.HttpRequest
import java.net.http.HttpResponse
import java.nio.charset.StandardCharsets
import java.time.Duration
import java.util.Collections
import java.util.LinkedHashMap

object CoreClient {
    private val regressionPort = System.getProperty("wz.testPort")?.toIntOrNull()?.takeIf { it in 1024..65535 }
    val BASE_URL = "http://127.0.0.1:" + (regressionPort ?: 17890)

    val json = Json {
        ignoreUnknownKeys = true
        coerceInputValues = true
        encodeDefaults = true
        isLenient = true
    }

    private val http: HttpClient = HttpClient.newBuilder()
        .proxy(ProxySelector.of(null)) // 强制本地直连，绝不经过系统 HTTP 代理
        .connectTimeout(Duration.ofSeconds(4))
        .build()

    private var coreProc: Process? = null

    private val imgCache: MutableMap<String, ImageBitmap> = Collections.synchronizedMap(
        object : LinkedHashMap<String, ImageBitmap>(120, 0.75f, true) {
            override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, ImageBitmap>?): Boolean = size > 110
        }
    )

    fun resolveCoreExecutable(): File? {
        val candidates = mutableListOf<File>()
        // 1. Compose jpackage app.resources.dir
        System.getProperty("compose.application.resources.dir")?.let { dir ->
            candidates.add(File(dir, "wzcore.exe"))
        }
        // 2. 当前运行 exe 所在目录及 app 子目录
        ProcessHandle.current().info().command().ifPresent { cmd ->
            val exeDir = File(cmd).parentFile
            if (exeDir != null) {
                candidates.add(File(exeDir, "wzcore.exe"))
                candidates.add(File(exeDir, "app/resources/wzcore.exe"))
                candidates.add(File(exeDir, "resources/wzcore.exe"))
            }
        }
        // 3. 开发调试模式目录回退
        val userDir = File(System.getProperty("user.dir") ?: ".")
        candidates.add(File(userDir, "../dist/wzcore.exe"))
        candidates.add(File(userDir, "dist/wzcore.exe"))
        candidates.add(File(userDir, "../compose-resources/common/wzcore.exe"))
        return candidates.firstOrNull { it.isFile }
    }

    suspend fun ensureBackendRunning(): Boolean = withContext(Dispatchers.IO) {
        if (ping()) return@withContext true
        if (startupError != null || regressionPort != null) return@withContext false
        val myPid = ProcessHandle.current().pid()
        val coreExe = resolveCoreExecutable()
        if (coreExe != null && coreExe.isFile) {
            val pb = ProcessBuilder(coreExe.absolutePath, "--parent-pid", myPid.toString())
            pb.directory(coreExe.parentFile)
            pb.redirectErrorStream(true)
            coreProc = pb.start()
        } else {
            // 源码调试回退：直接用 python 启动 core_daemon.py
            val userDir = File(System.getProperty("user.dir") ?: ".")
            val script = listOf(File(userDir, "../core_daemon.py"), File(userDir, "core_daemon.py")).firstOrNull { it.isFile }
            if (script != null) {
                val py = listOf(
                    File(System.getenv("LOCALAPPDATA") ?: "", "Python/pythoncore-3.14-64/pythonw.exe"),
                    File(System.getenv("LOCALAPPDATA") ?: "", "Python/pythoncore-3.14-64/python.exe")
                ).firstOrNull { it.isFile }?.absolutePath ?: "python"
                coreProc = ProcessBuilder(py, script.absolutePath, "--parent-pid", myPid.toString())
                    .directory(script.parentFile)
                    .start()
            }
        }
        repeat(45) {
            delay(220)
            if (ping()) return@withContext true
            if (startupError != null) return@withContext false
        }
        false
    }

    suspend fun restartBackendCore(): Boolean = withContext(Dispatchers.IO) {
        if (coreProc == null && regressionPort == null && ping()) return@withContext false
        shutdownSync()
        delay(450)
        ensureBackendRunning()
    }

    @Synchronized
    fun shutdownSync() {
        val owned = coreProc ?: return
        if (!owned.isAlive) { coreProc = null; return }
        runCatching {
            val req = HttpRequest.newBuilder(URI.create("$BASE_URL/api/shutdown"))
                .timeout(Duration.ofMillis(800))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString("{}"))
                .build()
            http.send(req, HttpResponse.BodyHandlers.discarding())
        }
        runCatching {
            if (!owned.waitFor(4, java.util.concurrent.TimeUnit.SECONDS)) owned.destroy()
        }
        coreProc = null
    }

    @Volatile var startupError: String? = null
        private set

    fun pingSync(): Boolean = runCatching {
        startupError = null
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL/api/ping"))
            .timeout(Duration.ofMillis(900))
            .GET()
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        val data = runCatching { json.parseToJsonElement(resp.body()).jsonObject }.getOrNull()
        val valid = runCatching {
            resp.statusCode() == 200 && data?.get("app")?.jsonPrimitive?.content == "WZDownloader" &&
                data["ok"]?.jsonPrimitive?.content == "true" &&
                data["version"]?.jsonPrimitive?.content == AppInfo().version &&
                data["protocol"]?.jsonPrimitive?.content == "2"
        }.getOrDefault(false)
        if (!valid) startupError = "本地端口已被其他程序或旧版内核占用。请退出旧版 WZ下载器（含托盘），再重新打开。"
        valid
    }.getOrDefault(false)

    suspend fun ping(): Boolean = withContext(Dispatchers.IO) { pingSync() }

    private suspend fun getRaw(path: String, timeoutSec: Long = 10): String = withContext(Dispatchers.IO) {
        check(startupError == null) { startupError.orEmpty() }
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL$path"))
            .timeout(Duration.ofSeconds(timeoutSec))
            .GET()
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        resp.body()
    }

    private suspend fun postRaw(path: String, bodyJson: String, timeoutSec: Long = 65): String = withContext(Dispatchers.IO) {
        check(startupError == null) { startupError.orEmpty() }
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL$path"))
            .timeout(Duration.ofSeconds(timeoutSec))
            .header("Content-Type", "application/json; charset=utf-8")
            .POST(HttpRequest.BodyPublishers.ofString(bodyJson, StandardCharsets.UTF_8))
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        resp.body()
    }

    suspend fun fetchState(ack: String = "", revision: String = ""): StateResp = json.decodeFromString(
        getRaw("/api/state?ack=" + URLEncoder.encode(ack, StandardCharsets.UTF_8) + "&history=" + revision, 6)
    )

    suspend fun fetchAppInfo(): AppInfo? =
        runCatching { json.decodeFromString<AppInfoResp>(getRaw("/api/app_info", 6)).info }.getOrNull()

    suspend fun fetchSettings(): AppSettings? =
        runCatching { json.decodeFromString<SettingsWrapResp>(getRaw("/api/settings", 6)).settings }.getOrNull()

    suspend fun saveSettings(settings: AppSettings): AppSettings? = runCatching {
        val raw = postRaw("/api/settings", json.encodeToString(settings), 8)
        json.decodeFromString<SettingsWrapResp>(raw).settings
    }.getOrNull()

    suspend fun saveSettingsPatch(patch: JsonObject): AppSettings? = runCatching {
        val raw = postRaw("/api/settings", json.encodeToString(JsonObject.serializer(), patch), 8)
        json.decodeFromString<SettingsWrapResp>(raw).settings
    }.getOrNull()

    suspend fun cancelMagnet(requestId: String): Boolean = runCatching {
        val body = buildJsonObject { put("request_id", JsonPrimitive(requestId)) }
        json.decodeFromString<GenericResp>(postRaw("/api/cancel_magnet", body.toString(), 5)).ok
    }.getOrDefault(false)

    suspend fun smartSubmit(url: String, requestId: String = "", historyId: String = "", forceCopy: Boolean = false, destination: String? = null): SmartSubmitResp = runCatching {
        val body = buildJsonObject {
            put("url", JsonPrimitive(url))
            put("request_id", JsonPrimitive(requestId))
            if (historyId.isNotBlank()) put("history_id", JsonPrimitive(historyId))
            put("force_copy", JsonPrimitive(forceCopy))
            destination?.let { put("destination", JsonPrimitive(it)) }
        }
        json.decodeFromString<SmartSubmitResp>(postRaw("/api/smart_submit", body.toString(), 110))
    }.getOrElse { SmartSubmitResp(ok = false, error = it.message ?: "请求异常") }

    suspend fun refreshPreview(url: String): SmartSubmitResp = runCatching {
        val body = buildJsonObject { put("url", JsonPrimitive(url)) }
        json.decodeFromString<SmartSubmitResp>(postRaw("/api/parse", body.toString(), 90))
    }.getOrElse { SmartSubmitResp(error = it.message ?: "预览刷新失败") }

    suspend fun playlist(url: String): SmartSubmitResp = runCatching {
        val body = buildJsonObject { put("url", JsonPrimitive(url)) }
        json.decodeFromString<SmartSubmitResp>(postRaw("/api/playlist", body.toString(), 110))
    }.getOrElse { SmartSubmitResp(error = it.message ?: "播放列表读取失败") }

    suspend fun confirmSelection(token: String, indices: Set<Int>, preset: String, destination: String?): GenericResp = runCatching {
        val body = buildJsonObject {
            put("token", JsonPrimitive(token))
            put("indices", buildJsonArray { indices.forEach { add(JsonPrimitive(it)) } })
            put("preset", JsonPrimitive(preset))
            destination?.let { put("destination", JsonPrimitive(it)) }
        }
        json.decodeFromString<GenericResp>(postRaw("/api/selection", body.toString(), 25))
    }.getOrElse { GenericResp(error = it.message ?: "提交失败") }

    suspend fun toolAction(action: String, key: String = ""): ToolReport = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            put("key", JsonPrimitive(key))
        }
        json.decodeFromString<ToolReport>(postRaw("/api/tools", body.toString(), if (action == "install") 900 else 45))
    }.getOrElse { ToolReport(msg = "无法连接工具更新服务，请稍后重试。") }

    suspend fun updateComponents(action: String, version: String): ComponentUpdate = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            put("version", JsonPrimitive(version))
        }
        json.decodeFromString<ComponentUpdate>(postRaw("/api/components", body.toString(), 6))
    }.getOrElse { ComponentUpdate(error = "暂时无法读取更新进度，请在关于页重新检查。") }

    suspend fun checkRelease(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/release", "{}", 18))
    }.getOrElse { GenericResp(error = it.message ?: "检查失败") }

    suspend fun addTask(url: String, value: String, label: String, filename: String,
                        start: String, end: String, transcode: Boolean, destination: String?, requestId: String, forceCopy: Boolean = false): GenericResp = runCatching {
        val body = buildJsonObject {
            put("url", JsonPrimitive(url))
            put("value", JsonPrimitive(value))
            put("label", JsonPrimitive(label))
            put("filename", JsonPrimitive(filename))
            put("clip_start", JsonPrimitive(start))
            put("clip_end", JsonPrimitive(end))
            put("transcode", JsonPrimitive(transcode))
            destination?.let { put("destination", JsonPrimitive(it)) }
            put("from_compose", JsonPrimitive(true))
            put("force_copy", JsonPrimitive(forceCopy))
            put("request_id", JsonPrimitive(requestId))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/add_task", body.toString(), 15))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "添加失败") }

    suspend fun addTorrents(paths: List<String>): GenericResp = runCatching {
        val body = buildJsonObject {
            put("paths", buildJsonArray { paths.forEach { add(JsonPrimitive(it)) } })
        }
        json.decodeFromString<GenericResp>(postRaw("/api/add_torrents", body.toString(), 15))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "添加种子失败") }

    suspend fun batchAdd(text: String, preset: String, destination: String? = null): GenericResp = runCatching {
        val body = buildJsonObject {
            put("text", JsonPrimitive(text))
            put("preset", JsonPrimitive(preset))
            destination?.let { put("destination", JsonPrimitive(it)) }
        }
        json.decodeFromString<GenericResp>(postRaw("/api/batch_add", body.toString(), 20))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "批量导入失败") }

    suspend fun diskReport(folder: String?, size: Long, choice: String, transcode: Boolean, clipping: Boolean): DiskReport =
        runCatching {
            val body = buildJsonObject {
                folder?.let { put("destination", JsonPrimitive(it)) }
                put("choice", JsonPrimitive(choice))
                put("size", JsonPrimitive(size))
                put("transcode", JsonPrimitive(transcode))
                put("clip", JsonPrimitive(clipping))
            }
            json.decodeFromString<DiskReport>(postRaw("/api/storage", body.toString(), 6))
        }.getOrElse { DiskReport(error = "暂时无法检查目录，请检查磁盘连接") }

    suspend fun diagnostics(): CheckReport = runCatching {
        json.decodeFromString<CheckReport>(postRaw("/api/diagnostics", "{}", 20))
    }.getOrDefault(CheckReport())

    suspend fun supplement(id: String, kind: String): GenericResp = runCatching {
        val body = buildJsonObject {
            put("id", JsonPrimitive(id))
            put("kind", JsonPrimitive(kind))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/supplement", body.toString(), 100))
    }.getOrElse { GenericResp(error = "附件请求超时，请先查看原文件目录。") }

    suspend fun taskAction(action: String, id: String = ""): Boolean = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            if (id.isNotEmpty()) put("id", JsonPrimitive(id))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/task_action", body.toString(), 8)).ok
    }.getOrDefault(false)

    suspend fun historyAction(action: String, id: String = "", path: String = "", deleteFile: Boolean = false): GenericResp = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            if (id.isNotEmpty()) put("id", JsonPrimitive(id))
            if (path.isNotEmpty()) put("path", JsonPrimitive(path))
            put("delete_file", JsonPrimitive(deleteFile))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/history_action", body.toString(), 8))
    }.getOrElse { GenericResp(error = "操作失败，请检查文件和下载内核。") }

    suspend fun dismissClip(ts: Double) {
        val body = buildJsonObject { put("ts", JsonPrimitive(ts)) }
        runCatching { postRaw("/api/dismiss_clip", body.toString(), 4) }
    }

    suspend fun readClipboard(): String = runCatching {
        json.decodeFromString<GenericResp>(getRaw("/api/clipboard", 3)).text
    }.getOrDefault("")

    suspend fun readTextFile(path: String): String = runCatching {
        val body = buildJsonObject { put("path", JsonPrimitive(path)) }
        json.decodeFromString<GenericResp>(postRaw("/api/read_text_file", body.toString(), 6)).text
    }.getOrDefault("")

    suspend fun openUrl(url: String) {
        runCatching {
            val body = buildJsonObject { put("url", JsonPrimitive(url)) }
            postRaw("/api/open_url", body.toString(), 5)
        }
    }

    suspend fun checkYtdlp(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/ytdlp_check", "{}", 12))
    }.getOrElse { GenericResp(error = "暂时无法检查解析内核更新，请稍后重试") }

    suspend fun updateYtdlp(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/ytdlp_update", "{}", 120))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "更新失败") }

    suspend fun resetYtdlp(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/ytdlp_reset", "{}", 10))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "还原失败") }

    suspend fun updateTrackers(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/trackers_update", "{}", 25))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "更新失败") }

    suspend fun installExtension(mode: String): GenericResp = runCatching {
        val body = buildJsonObject { put("mode", JsonPrimitive(mode)) }
        json.decodeFromString<GenericResp>(postRaw("/api/install_extension", body.toString(), 12))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "执行失败") }

    suspend fun loadRemoteImage(rawUrl: String): ImageBitmap? {
        if (rawUrl.isBlank() || !rawUrl.startsWith("http")) return null
        imgCache[rawUrl]?.let { return it }
        return withContext(Dispatchers.IO) {
            runCatching {
                val enc = URLEncoder.encode(rawUrl, StandardCharsets.UTF_8)
                val req = HttpRequest.newBuilder(URI.create("$BASE_URL/api/proxy_img?url=$enc"))
                    .timeout(Duration.ofSeconds(12))
                    .GET()
                    .build()
                val resp = http.send(req, HttpResponse.BodyHandlers.ofByteArray())
                if (resp.statusCode() == 200 && resp.body().isNotEmpty()) {
                    val bmp = Image.makeFromEncoded(resp.body()).toComposeImageBitmap()
                    imgCache[rawUrl] = bmp
                    bmp
                } else null
            }.getOrNull()
        }
    }
}
