// 插件后台 Service Worker：
// 1. 独立模式：直接调用浏览器 chrome.downloads API 下载视频/原图并维护插件自身的任务列表与历史记录
// 2. 联动模式（可选）：如果本地桌面端软件开启了 127.0.0.1:17890 服务，也可以发送给桌面端下载或合并 4K 音视频

importScripts("capture.js");
const DESKTOP_API = "http://127.0.0.1:17890";
const tabVideos = {}; // tabId -> payload
chrome.tabs?.onRemoved?.addListener(tabId => { delete tabVideos[tabId]; });
const dlRetryMap = new Map(); // downloadId -> { urls, idx, filename, ext, recId }
let storageLock = Promise.resolve();
let dlQueue = Promise.resolve();
let dnrReadyPromise = null;
let wakePromise = null;

// 桌面端未运行时，通过已注册的 wzdownloader:// 协议自动拉起 WZDownloader.exe 并等待本地桥接就绪
async function wakeDesktopAndWait(timeoutMs = 25000) {
  if (await checkDesktopOnline()) return true;
  if (wakePromise) return wakePromise;
  wakePromise = (async () => {
    let wakeTabId = null;
    try {
      const t = await chrome.tabs.create({ url: "wzdownloader://wake", active: true });
      if (t && t.id) wakeTabId = t.id;
    } catch (e) {}
    const deadline = Date.now() + timeoutMs;
    let ready = false;
    while (Date.now() < deadline) {
      await new Promise(r => setTimeout(r, 550));
      if (await checkDesktopOnline()) {
        ready = true;
        break;
      }
    }
    if (ready && wakeTabId != null) {
      chrome.tabs.remove(wakeTabId).catch(() => {});
    }
    return ready;
  })().finally(() => {
    wakePromise = null;
  });
  return wakePromise;
}

// 为插件发起的媒体下载自动注入对应平台 Referer（抖音/B站/IG CDN 缺少 Referer 会返回 403 没有权限）
function ensureRefererRules() {
  if (dnrReadyPromise) return dnrReadyPromise;
  dnrReadyPromise = (async () => {
    if (!chrome.declarativeNetRequest || !chrome.declarativeNetRequest.updateDynamicRules) return;
    const allTypes = ["main_frame", "sub_frame", "media", "image", "xmlhttprequest", "other"];
    const rules = [
      {
        id: 101,
        priority: 1,
        action: {
          type: "modifyHeaders",
          requestHeaders: [
            { header: "Referer", operation: "set", value: "https://www.douyin.com/" }
          ]
        },
        condition: {
          requestDomains: [
            "douyinvod.com", "douyincdn.com", "douyinpic.com", "bytecdn.cn",
            "ibytedtos.com", "zjcdn.com", "byteimg.com", "bytegoofy.com",
            "bytevcloud.com", "volccdn.com", "toutiaovod.com", "bdxiguavod.com",
            "ixiguavideo.com", "amemv.com", "snssdk.com", "ecombdimg.com"
          ],
          excludedInitiatorDomains: ["douyin.com", "iesdouyin.com"],
          resourceTypes: allTypes
        }
      },
      {
        id: 102,
        priority: 1,
        action: {
          type: "modifyHeaders",
          requestHeaders: [
            { header: "Referer", operation: "set", value: "https://www.douyin.com/" }
          ]
        },
        condition: {
          urlFilter: "||www.douyin.com/aweme/v1/play",
          excludedInitiatorDomains: ["douyin.com", "iesdouyin.com"],
          resourceTypes: allTypes
        }
      },
      {
        id: 103,
        priority: 1,
        action: {
          type: "modifyHeaders",
          requestHeaders: [
            { header: "Referer", operation: "set", value: "https://www.bilibili.com/" }
          ]
        },
        condition: {
          requestDomains: ["bilivideo.com", "bilivideo.cn", "hdslb.com", "akamaized.net"],
          excludedInitiatorDomains: ["bilibili.com"],
          resourceTypes: allTypes
        }
      },
      {
        id: 104,
        priority: 1,
        action: {
          type: "modifyHeaders",
          requestHeaders: [
            { header: "Referer", operation: "set", value: "https://www.instagram.com/" }
          ]
        },
        condition: {
          requestDomains: ["cdninstagram.com", "fbcdn.net"],
          excludedInitiatorDomains: ["instagram.com"],
          resourceTypes: allTypes
        }
      }
    ];
    try {
      await chrome.declarativeNetRequest.updateDynamicRules({
        removeRuleIds: [101, 102, 103, 104],
        addRules: rules
      });
    } catch (e) {
      dnrReadyPromise = null;
    }
  })();
  return dnrReadyPromise;
}

ensureRefererRules();
chrome.runtime.onInstalled.addListener(() => { dnrReadyPromise = null; ensureRefererRules(); });
chrome.runtime.onStartup.addListener(() => { dnrReadyPromise = null; ensureRefererRules(); });

function withStorageLock(fn) {
  const next = storageLock.then(fn, fn);
  storageLock = next.catch(() => {});
  return next;
}

function cleanFilename(s) {
  const cleaned = String(s || "media")
    .replace(/https?:\/\/\S+/g, "")
    // 清理控制字符、零宽字符(ZWJ \u200d)、变体选择符(\ufe0f)、双向控制符及 emoji 代理对（避免 Chromium 报 Invalid filename）
    .replace(/[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202f\u2060-\u206f\ufeff\ufe00-\ufe0f\u2600-\u27bf]/g, "")
    .replace(/[\uD800-\uDFFF]/g, "")
    .replace(/[\\/:*?"<>|]+/g, "_")
    // Chromium downloads API 禁止文件名中出现 ".."（包括英文省略号 "..."），否则直接报 Invalid filename
    .replace(/\.{2,}/g, "_")
    .replace(/\s+/g, " ")
    .trim();
  let out = Array.from(cleaned).slice(0, 72).join("")
    .replace(/^[.\s_-]+|[.\s_-]+$/g, "");
  if (!out || /^(con|prn|aux|nul|com[1-9]|lpt[1-9])$/i.test(out)) {
    out = "media_" + Date.now().toString().slice(-6);
  }
  return out;
}

async function safeChromeDownload(url, filename, ext) {
  await ensureRefererRules();
  const safeExt = String(ext || "mp4").replace(/[^a-z0-9]/gi, "").toLowerCase() || "mp4";
  try {
    return await chrome.downloads.download({
      url,
      filename,
      conflictAction: "uniquify",
      saveAs: false
    });
  } catch (e) {
    if (/invalid filename/i.test(String((e && e.message) || e))) {
      return await chrome.downloads.download({
        url,
        filename: `WZ_${Date.now()}.${safeExt}`,
        conflictAction: "uniquify",
        saveAs: false
      });
    }
    throw e;
  }
}

function addRecord(rec) {
  return withStorageLock(async () => {
    const st = await chrome.storage.local.get({ history: [] });
    const list = st.history || [];
    const idx = list.findIndex(x => x.id === rec.id);
    if (idx >= 0) list[idx] = { ...list[idx], ...rec };
    else list.unshift(rec);
    await chrome.storage.local.set({ history: list.slice(0, 300) });
  });
}

// 监听浏览器下载状态变化，实时同步进度与完成状态到插件记录中（若抖音主节点 403/失败，自动切换备用 CDN 节点重试）
chrome.downloads.onChanged.addListener((delta) => {
  withStorageLock(async () => {
    const st = await chrome.storage.local.get({ history: [] });
    const list = st.history || [];
    const item = list.find(x => x.downloadId === delta.id);
    if (!item) return;
    const [dl] = await chrome.downloads.search({ id: delta.id });
    if (dl) {
      if (dl.state === "interrupted" && (dlRetryMap.has(delta.id) || item.retryValue)) {
        // A service worker can stop while Chrome is still receiving the file.
        // Recover from the page + choice only, never persist CDN URLs or cookies.
        const retry = dlRetryMap.get(delta.id) || {
          urls: [], idx: 0, video:{site:item.site, title:item.title, url:item.url, thumbnail:item.thumbnail},
          option:{value:item.retryValue, label:item.label}
        };
        dlRetryMap.delete(delta.id);
        if (dl.error !== "USER_CANCELED") {
          if (retry.idx + 1 < retry.urls.length) {
            const nextIdx = retry.idx + 1;
            try {
              const newId = await safeChromeDownload(retry.urls[nextIdx], retry.filename, retry.ext);
              dlRetryMap.set(newId, { ...retry, idx: nextIdx });
              item.downloadId = newId;
              item.status = "downloading";
              item.error = "";
              await chrome.storage.local.set({ history: list });
              return;
            } catch (e) {}
          }
          // 所有浏览器节点均被 403/401 拒绝且桌面端在线时，自动接力交由桌面端下载
          if ((dl.error === "SERVER_FORBIDDEN" || dl.error === "SERVER_UNAUTHORIZED") && retry.video && retry.option && await checkDesktopOnline()) {
            try {
              // Already holding the storage lock. Update the existing record
              // instead of waiting for addRecord to acquire that same lock.
              const result = await sendToDesktop(retry.video, retry.option, false, item.id);
              item.taskId = result?.task_id;
              delete item.retryValue;
              item.downloadId = null;
              item.status = "desktop_queued";
              item.mode = "desktop";
              item.error = "";
              await chrome.storage.local.set({ history: list });
              return;
            } catch (e) {}
          }
        }
      }
      if (dl.state === "complete" || dl.state === "interrupted") {
        dlRetryMap.delete(delta.id);
        delete item.retryValue;
      }
      item.status = dl.state === "complete" ? "completed" : dl.state === "interrupted" ? "error" : dl.paused ? "paused" : "downloading";
      item.downloaded = dl.bytesReceived || 0;
      item.total = dl.totalBytes || item.total || 0;
      item.filename = dl.filename || item.filename;
      item.error = dl.error || "";
      await chrome.storage.local.set({ history: list });
    }
  });
});

async function checkDesktopOnline() {
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 900);
    const r = await fetch(DESKTOP_API + "/api/ping" + (
      chrome.runtime.getManifest?.().version ? "?extension_version=" + encodeURIComponent(chrome.runtime.getManifest().version) : ""
    ), { signal: ctrl.signal });
    return r.ok;
  } catch (e) {
    return false;
  }
}

async function startBrowserDownload(video, option) {
  const safe = cleanFilename(video.title);
  const st = await chrome.storage.local.get({ batchSubfolder: true });
  const useSub = option.batchSubfolder !== undefined ? !!option.batchSubfolder : (st.batchSubfolder !== false);

  // 支持多图一键批量下载
  if (Array.isArray(option.urls) && option.urls.length > 1) {
    const ids = [];
    for (let i = 0; i < option.urls.length; i++) {
      const item = option.urls[i];
      const u = typeof item === "string" ? item : item.url;
      const ext = (typeof item === "object" && item.ext) || option.ext || "jpg";
      const filename = useSub ? `${safe}/P${i + 1}.${ext}` : `${safe} [P${i + 1}].${ext}`;
      const dlId = await safeChromeDownload(u, filename, ext);
      ids.push(dlId);
      await addRecord({
        id: `ext_${Date.now()}_${i}_${Math.random().toString(36).slice(2, 5)}`,
        downloadId: dlId,
        mode: "browser",
        site: video.site || "",
        url: video.url,
        title: `${video.title} (P${i + 1}/${option.urls.length})`,
        thumbnail: video.thumbnail || "",
        label: `P${i + 1}`,
        size: 0,
        downloaded: 0,
        total: 0,
        status: "downloading",
        createdAt: Date.now()
      });
    }
    return ids[0];
  }

  const ext = option.ext || "mp4";
  const bIdx = +(option.batchIndex || 0);
  let filename;
  if (bIdx > 0) {
    filename = useSub ? `${safe}/P${bIdx}.${ext}` : `${safe} [P${bIdx}].${ext}`;
  } else {
    const safeLabel = cleanFilename(String(option.label || "").replace(/^[^\w\u4e00-\u9fff]+/, ""));
    filename = `${safe} [${safeLabel || "高清"}].${ext}`;
  }
  const downloadId = await safeChromeDownload(option.url, filename, ext);
  const candUrls = Array.from(new Set([option.url, ...(Array.isArray(option.fallback_urls) ? option.fallback_urls : [])].filter(Boolean)));
  dlRetryMap.set(downloadId, { urls: candUrls, idx: 0, filename, ext, video, option });
  await addRecord({
    id: "ext_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6),
    downloadId,
    retryValue: /^(?:YouTube|Bilibili|Douyin|抖音)$/i.test(video.site || "") ? option.value : undefined,
    mode: "browser",
    site: video.site || "",
    url: video.url,
    title: bIdx > 0 && option.batchTotal ? `${video.title} (P${bIdx}/${option.batchTotal})` : video.title,
    thumbnail: video.thumbnail || "",
    label: bIdx > 0 ? `P${bIdx}` : option.label,
    size: option.size || 0,
    downloaded: 0,
    total: option.size || 0,
    status: "downloading",
    createdAt: Date.now()
  });
  return downloadId;
}

async function sendToDesktop(video, option, record = true, requestId = "") {
  const st = await chrome.storage.local.get({ batchSubfolder: true });
  const useSub = option.batchSubfolder !== undefined ? !!option.batchSubfolder : (st.batchSubfolder !== false);
  const items = Array.isArray(option.urls) && option.urls.length > 1
    ? option.urls.map((x, idx) => (typeof x === "string" ? { url: x, ext: "jpg", kind: "image", idx: idx + 1 } : { ...x, idx: idx + 1 }))
    : [{ url: option.url || "", ext: option.ext || "mp4", kind: option.kind || (String(option.value || "").startsWith("img:") ? "image" : "video"), label: option.label, idx: +(option.batchIndex || 0) }];

  let lastRes = null;
  for (let i = 0; i < items.length; i++) {
    const it = items[i];
    const u = it.url || "";
    const isImg = it.kind === "image" || it.ext === "jpg" || it.ext === "png";
    const bIdx = items.length > 1 ? (i + 1) : (it.idx || 0);
    const itemVal = items.length > 1 ? (isImg ? `img:${i + 1}` : `v:p${i + 1}`) : option.value;
    const lbl = bIdx > 0 ? `P${bIdx}` : option.label;
    const r = await fetch(`${DESKTOP_API}/api/add_task`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        url: video.url,
        title: video.title,
        thumbnail: video.thumbnail || "",
        uploader: video.uploader || "",
        value: itemVal,
        label: lbl,
        direct_url: video.site === "YouTube" ? "" : u,
        dash_video_url: option.dash_video_url || "",
        dash_audio_url: option.dash_audio_url || "",
        ext: it.ext || option.ext || (isImg ? "jpg" : "mp4"),
        request_id: requestId ? "ext:" + requestId + "/" + i : "",
        batch_index: bIdx,
        batch_subfolder: useSub
      })
    }).then(x => x.json());
    if (!r || !r.ok) throw new Error((r && r.error) || "桌面端未响应");
    lastRes = r;
    if (!record) continue;
    await addRecord({
      id: "desk_" + (r.task_id || Date.now()) + "_" + i,
      downloadId: null,
      mode: "desktop",
      site: video.site || "",
      url: video.url,
      title: bIdx > 0 ? `${video.title} (P${bIdx})` : video.title,
      thumbnail: video.thumbnail || "",
      label: lbl,
      size: option.size || 0,
      downloaded: option.size || 0,
      total: option.size || 0,
      status: "desktop_queued",
      createdAt: Date.now()
    });
  }
  return lastRes;
}

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (!msg || !msg.type) return;

  if (msg.type === "VD_CACHE_VIDEO") {
    const tid = msg.tabId || (sender.tab && sender.tab.id);
    if (tid && msg.payload) {
      tabVideos[tid] = msg.payload;
      const cnt = msg.payload.needsYouTubeParse ? "YT" : msg.payload.options?.length || 0;
      chrome.action.setBadgeText({ tabId: tid, text: cnt ? String(cnt) : "" });
      chrome.action.setBadgeBackgroundColor({ tabId: tid, color: "#7c5cff" });
      if (!msg.payload.needsYouTubeParse) fetch(`${DESKTOP_API}/api/cache_media`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(msg.payload)
      }).catch(() => {});
    }
    sendResponse({ ok: true });
    return;
  }

  if (msg.type === "VD_GET_CACHED_VIDEO") {
    sendResponse({ ok: !!tabVideos[msg.tabId], data: tabVideos[msg.tabId] || null });
    return;
  }

  if (msg.type === "VD_OPEN_DESKTOP_PARSE") {
    (async () => {
      try {
        const targetUrl = String(msg.url || "").trim();
        let online = await checkDesktopOnline();
        if (!online) online = await wakeDesktopAndWait(25000);
        if (!online) {
          sendResponse({ ok: false, error: "未能自动拉起桌面端，请先手动打开一次 WZDownloader.exe（启动一次后即自动支持一键唤起）" });
          return;
        }
        await fetch(`${DESKTOP_API}/api/open_parse`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: targetUrl })
        });
        sendResponse({ ok: true, msg: "✅ 已拉起桌面端并开始解析！" });
      } catch (e) {
        sendResponse({ ok: false, error: String(e.message || e) });
      }
    })();
    return true;
  }

  if (msg.type === "VD_SMART_DESKTOP_ADD") {
    (async () => {
      try {
        const r = await sendSmartToDesktop(msg.url, !!msg.forceDirect);
        sendResponse(r);
      } catch (e) {
        sendResponse({ ok: false, error: String(e.message || e) });
      }
    })();
    return true;
  }

  if (msg.type === "VD_START_DOWNLOAD") {
    const runTask = async () => {
      try {
        const { video, option, forceDesktop } = msg;
        const hasDirect = option && (option.url || (Array.isArray(option.urls) && option.urls.length));
        if (!forceDesktop && hasDirect && !option.desktopOnly) {
          await startBrowserDownload(video, option);
          const isMulti = Array.isArray(option.urls) && option.urls.length > 1;
          sendResponse({
            ok: true,
            msg: isMulti ? `✅ 已开始批量下载全部 ${option.urls.length} 张原图！` : "✅ 已通过浏览器独立下载！"
          });
          return;
        }
        // 需要桌面端合并或用户主动选择发送到桌面端：若未启动则自动通过 wzdownloader:// 协议拉起并等待就绪
        let online = await checkDesktopOnline();
        if (!online) {
          online = await wakeDesktopAndWait(25000);
        }
        if (!online) {
          if (!forceDesktop && hasDirect) {
            await startBrowserDownload(video, option);
            sendResponse({ ok: true, msg: "✅ 已通过浏览器直接下载！" });
          } else {
            sendResponse({ ok: false, error: "未能自动拉起桌面端，请先手动打开一次 WZDownloader.exe（启动一次后即自动支持一键唤起）" });
          }
          return;
        }
        await sendToDesktop(video, option);
        fetch(`${DESKTOP_API}/api/focus`, { method: "POST" }).catch(() => {});
        sendResponse({ ok: true, msg: "✅ 已发送到桌面端下载队列！" });
      } catch (e) {
        sendResponse({ ok: false, error: String(e.message || e) });
      }
    };
    dlQueue = dlQueue.then(runTask, runTask);
    return true;
  }

  if (msg.type === "VD_CONTROL_DOWNLOAD") {
    (async () => {
      try {
        const { action, downloadId, recordId } = msg;
        if (action === "pause" && downloadId) await chrome.downloads.pause(downloadId);
        if (action === "resume" && downloadId) await chrome.downloads.resume(downloadId);
        if (action === "cancel" && downloadId) await chrome.downloads.cancel(downloadId);
        if (action === "show" && downloadId) chrome.downloads.show(downloadId);
        if (action === "open" && downloadId) chrome.downloads.open(downloadId);
        if (action === "remove" || action === "cancel") {
          const st = await chrome.storage.local.get({ history: [] });
          const next = (st.history || []).filter(x => x.id !== recordId);
          await chrome.storage.local.set({ history: next });
        }
        sendResponse({ ok: true });
      } catch (e) {
        sendResponse({ ok: false, error: String(e.message || e) });
      }
    })();
    return true;
  }
});

// 智能移交链接到桌面端（磁力/迅雷链/文件直链直接入队开下；视频网页链接拉起解析选画质）
async function sendSmartToDesktop(rawUrl, forceDirect = false) {
  const targetUrl = String(rawUrl || "").trim();
  if (!targetUrl) return { ok: false, error: "未识别到有效链接" };
  let online = await checkDesktopOnline();
  if (!online) online = await wakeDesktopAndWait(25000);
  if (!online) {
    return { ok: false, error: "未能自动拉起桌面端，请先手动打开一次 WZDownloader.exe（启动一次后即自动支持一键唤起）" };
  }
  const resp = await fetch(`${DESKTOP_API}/api/smart_add`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url: targetUrl, force_direct: !!forceDirect })
  }).then(r => r.json());
  if (!resp || !resp.ok) {
    return { ok: false, error: (resp && resp.error) || "桌面端处理失败" };
  }
  if (resp.mode === "direct_started") {
    await addRecord({
      id: "desk_" + Date.now() + "_" + Math.random().toString(36).slice(2, 6),
      title: resp.title || targetUrl,
      label: resp.label || "直链/BT",
      mode: "desktop",
      status: "desktop_queued",
      createdAt: Date.now()
    });
    return { ok: true, mode: "direct_started", title: resp.title, msg: `⚡ 已在桌面端开始下载：${resp.title}` };
  }
  return { ok: true, mode: "open_parse", msg: "✅ 已拉起桌面端并填入链接解析！" };
}

// 注册浏览器右键快捷菜单（链接 / 图片媒体 / 选中的磁力或直链文本）
function setupContextMenus() {
  if (!chrome.contextMenus) return;
  chrome.contextMenus.removeAll(() => {
    chrome.contextMenus.create({
      id: "wz_dl_link",
      title: "⚡ 使用 WZ下载器 下载此链接",
      contexts: ["link"]
    });
    chrome.contextMenus.create({
      id: "wz_dl_media",
      title: "⚡ 使用 WZ下载器 下载此文件/媒体",
      contexts: ["image", "video", "audio"]
    });
    chrome.contextMenus.create({
      id: "wz_dl_selection",
      title: "⚡ 使用 WZ下载器 下载选中的磁力/链接",
      contexts: ["selection"]
    });
  });
}

chrome.runtime.onInstalled.addListener(() => setupContextMenus());
chrome.runtime.onStartup.addListener(() => setupContextMenus());
setupContextMenus();

if (chrome.contextMenus && chrome.contextMenus.onClicked) {
  chrome.contextMenus.onClicked.addListener((info) => {
    if (info.menuItemId === "wz_dl_link" && info.linkUrl) {
      sendSmartToDesktop(info.linkUrl, false).catch(() => {});
    } else if (info.menuItemId === "wz_dl_media" && info.srcUrl) {
      sendSmartToDesktop(info.srcUrl, true).catch(() => {});
    } else if (info.menuItemId === "wz_dl_selection" && info.selectionText) {
      sendSmartToDesktop(info.selectionText, false).catch(() => {});
    }
  });
}
