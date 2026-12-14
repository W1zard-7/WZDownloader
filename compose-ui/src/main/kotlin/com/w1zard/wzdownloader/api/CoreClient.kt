package com.w1zard.wzdownloader.api

import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.toComposeImageBitmap
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonObject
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
    const val BASE_URL = "http://127.0.0.1:17890"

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
        }
        false
    }

    suspend fun restartBackendCore(): Boolean = withContext(Dispatchers.IO) {
        runCatching { postRaw("/api/shutdown", "{}") }
        coreProc?.destroy()
        coreProc = null
        delay(450)
        ensureBackendRunning()
    }

    fun shutdownSync() {
        runCatching {
            val req = HttpRequest.newBuilder(URI.create("$BASE_URL/api/shutdown"))
                .timeout(Duration.ofMillis(800))
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString("{}"))
                .build()
            http.send(req, HttpResponse.BodyHandlers.discarding())
        }
        runCatching { coreProc?.destroy() }
        coreProc = null
    }

    fun pingSync(): Boolean = runCatching {
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL/api/ping"))
            .timeout(Duration.ofMillis(900))
            .GET()
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        resp.statusCode() == 200
    }.getOrDefault(false)

    suspend fun ping(): Boolean = withContext(Dispatchers.IO) { pingSync() }

    private suspend fun getRaw(path: String, timeoutSec: Long = 10): String = withContext(Dispatchers.IO) {
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL$path"))
            .timeout(Duration.ofSeconds(timeoutSec))
            .GET()
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        resp.body()
    }

    private suspend fun postRaw(path: String, bodyJson: String, timeoutSec: Long = 65): String = withContext(Dispatchers.IO) {
        val req = HttpRequest.newBuilder(URI.create("$BASE_URL$path"))
            .timeout(Duration.ofSeconds(timeoutSec))
            .header("Content-Type", "application/json; charset=utf-8")
            .POST(HttpRequest.BodyPublishers.ofString(bodyJson, StandardCharsets.UTF_8))
            .build()
        val resp = http.send(req, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8))
        resp.body()
    }

    suspend fun fetchState(): StateResp = json.decodeFromString(getRaw("/api/state", 6))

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

    suspend fun smartSubmit(url: String): SmartSubmitResp = runCatching {
        val body = buildJsonObject { put("url", JsonPrimitive(url)) }
        json.decodeFromString<SmartSubmitResp>(postRaw("/api/smart_submit", body.toString(), 45))
    }.getOrElse { SmartSubmitResp(ok = false, error = it.message ?: "请求异常") }

    suspend fun addTask(url: String, value: String, label: String): GenericResp = runCatching {
        val body = buildJsonObject {
            put("url", JsonPrimitive(url))
            put("value", JsonPrimitive(value))
            put("label", JsonPrimitive(label))
            put("from_compose", JsonPrimitive(true))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/add_task", body.toString(), 15))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "添加失败") }

    suspend fun addTorrents(paths: List<String>): GenericResp = runCatching {
        val body = buildJsonObject {
            put("paths", buildJsonArray { paths.forEach { add(JsonPrimitive(it)) } })
        }
        json.decodeFromString<GenericResp>(postRaw("/api/add_torrents", body.toString(), 15))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "添加种子失败") }

    suspend fun batchAdd(text: String, preset: String): GenericResp = runCatching {
        val body = buildJsonObject {
            put("text", JsonPrimitive(text))
            put("preset", JsonPrimitive(preset))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/batch_add", body.toString(), 20))
    }.getOrElse { GenericResp(ok = false, error = it.message ?: "批量导入失败") }

    suspend fun taskAction(action: String, id: String = ""): Boolean = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            if (id.isNotEmpty()) put("id", JsonPrimitive(id))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/task_action", body.toString(), 8)).ok
    }.getOrDefault(false)

    suspend fun historyAction(action: String, id: String = "", path: String = "", deleteFile: Boolean = false): Boolean = runCatching {
        val body = buildJsonObject {
            put("action", JsonPrimitive(action))
            if (id.isNotEmpty()) put("id", JsonPrimitive(id))
            if (path.isNotEmpty()) put("path", JsonPrimitive(path))
            put("delete_file", JsonPrimitive(deleteFile))
        }
        json.decodeFromString<GenericResp>(postRaw("/api/history_action", body.toString(), 8)).ok
    }.getOrDefault(false)

    suspend fun dismissClip() {
        runCatching { postRaw("/api/dismiss_clip", "{}", 4) }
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

    suspend fun updateYtdlp(): GenericResp = runCatching {
        json.decodeFromString<GenericResp>(postRaw("/api/ytdlp_update", "{}", 90))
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
