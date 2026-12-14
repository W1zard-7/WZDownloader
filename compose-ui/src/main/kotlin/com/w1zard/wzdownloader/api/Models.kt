package com.w1zard.wzdownloader.api

import kotlinx.serialization.Serializable

@Serializable
data class WinBounds(
    val x: Int? = null,
    val y: Int? = null,
    val w: Int = 1120,
    val h: Int = 760,
    val maximized: Boolean = false
)

@Serializable
data class AppSettings(
    val save_dir: String = "",
    val proxy_mode: String = "auto",
    val proxy_custom: String = "http://127.0.0.1:7890",
    val max_concurrent: Int = 2,
    val batch_subfolder: Boolean = true,
    val cookie_source: String = "none",
    val cookie_file: String = "",
    val download_subs: String = "none",
    val sub_langs: String = "zh-Hans,zh-CN,zh,en",
    val save_thumbnail: Boolean = false,
    val audio_format: String = "mp3",
    val embed_metadata: Boolean = true,
    val filename_template: String = "title",
    val clipboard_monitor: Boolean = false,
    val close_to_tray: Boolean = false,
    val notify_on_complete: Boolean = true,
    val bt_stop_seeding: Boolean = true,
    val theme_mode: String = "dark",
    val seed_color: String = "indigo",
    val win_bounds: WinBounds? = null
)

@Serializable
data class TaskItem(
    val id: String = "",
    val url: String = "",
    val title: String = "",
    val thumbnail: String = "",
    val uploader: String = "",
    val label: String = "",
    val status: String = "queued",
    val progress: Double = 0.0,
    val downloaded: Long = 0L,
    val total: Long = 0L,
    val speed: Double = 0.0,
    val eta: Long? = null,
    val error: String = "",
    val phase: String = "",
    val out_dir: String = ""
)

@Serializable
data class HistoryItem(
    val id: String = "",
    val url: String = "",
    val title: String = "",
    val thumbnail: String = "",
    val uploader: String = "",
    val label: String = "",
    val path: String = "",
    val size: Long = 0L,
    val finished_at: Double = 0.0,
    val exists: Boolean = false
)

@Serializable
data class ToastItem(
    val text: String = "",
    val kind: String = "info"
)

@Serializable
data class NotifItem(
    val title: String = "",
    val body: String = "",
    val ts: Double = 0.0
)

@Serializable
data class ClipItem(
    val url: String = "",
    val direct: Boolean = false,
    val ts: Double = 0.0
)

@Serializable
data class StateResp(
    val ok: Boolean = false,
    val tasks: List<TaskItem> = emptyList(),
    val history: List<HistoryItem> = emptyList(),
    val toasts: List<ToastItem> = emptyList(),
    val notifications: List<NotifItem> = emptyList(),
    val pending_clip: ClipItem? = null,
    val pending_parse_url: String = "",
    val focus_seq: Int = 0,
    val settings: AppSettings? = null
)

@Serializable
data class MediaOption(
    val value: String = "",
    val label: String = "",
    val sub: String = "",
    val size: Long = 0L,
    val kind: String = "video",
    val direct_url: String = "",
    val thumbnail: String = "",
    val ext: String = ""
)

@Serializable
data class ParsedMedia(
    val url: String = "",
    val title: String = "",
    val thumbnail: String = "",
    val uploader: String = "",
    val duration: Double = 0.0,
    val extractor: String = "",
    val options: List<MediaOption> = emptyList()
)

@Serializable
data class SmartSubmitResp(
    val ok: Boolean = false,
    val mode: String = "",
    val kind: String = "",
    val task_id: String = "",
    val title: String = "",
    val label: String = "",
    val data: ParsedMedia? = null,
    val error: String = ""
)

@Serializable
data class AppInfo(
    val name: String = "WZ下载器",
    val version: String = "2.0.0",
    val updated: String = "2026-12-15",
    val author: String = "W1zard",
    val author_url: String = "https://github.com/W1zard-7",
    val repo_url: String = "https://github.com/W1zard-7/WZDownloader",
    val releases_url: String = "https://github.com/W1zard-7/WZDownloader/releases",
    val ytdlp_version: String = "",
    val ytdlp_override: Boolean = false,
    val aria2_version: String = "",
    val tracker_count: Int = 0,
    val data_dir: String = "",
    val ext_path: String = "",
    val ext_browser: String = "Edge / Chrome"
)

@Serializable
data class AppInfoResp(
    val ok: Boolean = false,
    val info: AppInfo? = null
)

@Serializable
data class GenericResp(
    val ok: Boolean = false,
    val msg: String = "",
    val error: String = "",
    val count: Int = 0,
    val titles: List<String> = emptyList(),
    val version: String = "",
    val updated: Boolean = false,
    val need_restart: Boolean = false,
    val removed: Boolean = false,
    val text: String = "",
    val path: String = ""
)

@Serializable
data class SettingsWrapResp(
    val ok: Boolean = false,
    val settings: AppSettings? = null,
    val error: String = ""
)
