const $ = s => document.querySelector(s);
const DESKTOP_API = "http://127.0.0.1:17890";
const RES_NAMES = {
  4320: "8K", 2160: "4K", 1440: "2K", 1080: "1080P",
  720: "720P", 640: "640P", 576: "576P", 540: "540P", 480: "480P", 360: "360P", 240: "240P"
};
let currentVideo = null;
let selectedVal = null;
let desktopOnline = false;
let batchSubfolderOn = true;
let extThemeMode = "dark";
let extSeedColor = "indigo";

function fmtSize(n) {
  if (!n) return "";
  const u = ["B", "KB", "MB", "GB"];
  let i = 0;
  while (n >= 1024 && i < 3) { n /= 1024; i++; }
  return n.toFixed(i ? 1 : 0) + " " + u[i];
}
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function showMsg(text, isErr = false) {
  const el = $("#msg");
  el.style.color = isErr ? "var(--md-err)" : "var(--md-ok)";
  el.textContent = text;
}

function applyM3Theme() {
  const sysDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const effTheme = extThemeMode === "system" ? (sysDark ? "dark" : "light") : (extThemeMode === "light" ? "light" : "dark");
  document.documentElement.setAttribute("data-theme", effTheme);
  document.documentElement.setAttribute("data-seed", extSeedColor || "indigo");
}

function renderExtSettings() {
  applyM3Theme();
  const sw = $("#ext-batch-sub");
  if (sw) {
    sw.classList.toggle("on", batchSubfolderOn);
    sw.setAttribute("aria-checked", String(batchSubfolderOn));
  }
  document.querySelectorAll("#ext-theme-mode .seg-btn").forEach(b => {
    b.classList.toggle("on", b.dataset.mode === extThemeMode);
  });
  document.querySelectorAll("#ext-seed-color .swatch").forEach(b => {
    const active = b.dataset.seed === extSeedColor;
    b.classList.toggle("on", active);
    b.textContent = active ? "✓" : "";
  });
}

function syncSettingsToDesktop(patch) {
  if (!desktopOnline) return;
  fetch(`${DESKTOP_API}/api/settings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch)
  }).catch(() => {});
}

async function initExtSettings() {
  const st = await chrome.storage.local.get({ batchSubfolder: true, themeMode: "dark", seedColor: "indigo" });
  batchSubfolderOn = st.batchSubfolder !== false;
  extThemeMode = st.themeMode || "dark";
  extSeedColor = st.seedColor || "indigo";
  renderExtSettings();

  if (window.matchMedia) {
    window.matchMedia("(prefers-color-scheme: dark)").addEventListener("change", applyM3Theme);
  }

  const sw = $("#ext-batch-sub");
  if (sw) {
    sw.onclick = async () => {
      batchSubfolderOn = !batchSubfolderOn;
      renderExtSettings();
      await chrome.storage.local.set({ batchSubfolder: batchSubfolderOn });
      syncSettingsToDesktop({ batch_subfolder: batchSubfolderOn });
    };
  }
  document.querySelectorAll("#ext-theme-mode .seg-btn").forEach(b => {
    b.onclick = async () => {
      extThemeMode = b.dataset.mode;
      renderExtSettings();
      await chrome.storage.local.set({ themeMode: extThemeMode });
      syncSettingsToDesktop({ theme_mode: extThemeMode });
    };
  });
  document.querySelectorAll("#ext-seed-color .swatch").forEach(b => {
    b.onclick = async () => {
      extSeedColor = b.dataset.seed;
      renderExtSettings();
      await chrome.storage.local.set({ seedColor: extSeedColor });
      syncSettingsToDesktop({ seed_color: extSeedColor });
    };
  });
}

// 切换标签页
document.querySelectorAll(".tab").forEach(b => {
  b.onclick = () => {
    document.querySelectorAll(".tab").forEach(x => x.classList.toggle("active", x === b));
    document.querySelectorAll(".view").forEach(v => v.classList.toggle("active", v.id === "view-" + b.dataset.v));
    if (b.dataset.v === "records") renderRecords();
    if (b.dataset.v === "settings") renderExtSettings();
  };
});

async function checkDesktop() {
  try {
    const ctrl = new AbortController();
    setTimeout(() => ctrl.abort(), 700);
    const r = await fetch(DESKTOP_API + "/api/ping" + (
      chrome.runtime.getManifest?.().version ? "?extension_version=" + encodeURIComponent(chrome.runtime.getManifest().version) : ""
    ), { signal: ctrl.signal });
    desktopOnline = r.ok;
    if (r.ok) {
      const data = await r.json().catch(() => null);
      if (data && data.settings) {
        const s = data.settings;
        const patch = {};
        if (typeof s.batch_subfolder === "boolean") { batchSubfolderOn = s.batch_subfolder; patch.batchSubfolder = batchSubfolderOn; }
        if (s.theme_mode) { extThemeMode = s.theme_mode; patch.themeMode = extThemeMode; }
        if (s.seed_color) { extSeedColor = s.seed_color; patch.seedColor = extSeedColor; }
        chrome.storage.local.set(patch);
        renderExtSettings();
      }
    }
  } catch (e) {
    desktopOnline = false;
  }
  const pill = $("#desk-status");
  if (desktopOnline) {
    pill.classList.add("on");
    pill.querySelector("span").textContent = "独立 + 桌面端已连接";
  } else {
    pill.classList.remove("on");
    pill.querySelector("span").textContent = "独立模式运行中";
  }
  return desktopOnline;
}

// ---------------- X (Twitter) 免登录官方 Syndication 接口直解（支持视频 + 多图原图） ----------------
function toOrigTwimg(rawUrl) {
  if (!rawUrl || typeof rawUrl !== "string") return null;
  try {
    const u = new URL(rawUrl);
    if (!u.hostname.includes("twimg.com")) return null;
    let fmt = u.searchParams.get("format") || "";
    const pm = u.pathname.match(/\/media\/([A-Za-z0-9_-]+)(?:\.([a-zA-Z0-9]+))?/);
    if (pm) {
      const id = pm[1];
      if (!fmt && pm[2]) fmt = pm[2].toLowerCase();
      if (!fmt || fmt === "orig") fmt = "jpg";
      return {
        id,
        ext: fmt === "jpeg" ? "jpg" : fmt,
        url: `https://pbs.twimg.com/media/${id}?format=${fmt}&name=orig`,
        thumb: `https://pbs.twimg.com/media/${id}?format=${fmt}&name=small`
      };
    }
  } catch (e) {}
  return null;
}

async function fetchXTweetBySyndication(tweetId) {
  if (!tweetId || !/^\d{10,25}$/.test(String(tweetId))) return null;
  try {
    const token = ((Number(tweetId) / 1e15) * Math.PI).toString(36).replace(/(0+|\.)/g, "") || "0";
    const r = await fetch(`https://cdn.syndication.twimg.com/tweet-result?id=${tweetId}&token=${token}`);
    if (!r.ok) return null;
    const data = await r.json();
    if (!data || typeof data !== "object") return null;

    const mediaList = data.mediaDetails || (data.extended_entities && data.extended_entities.media) || [];
    const videoOptions = [];
    const photoItems = [];
    let thumb = "";
    let duration = 0;

    for (const [pos, m] of mediaList.entries()) {
      if (!m) continue;
      const mThumb = m.media_url_https || m.media_url || "";
      if (mThumb && !thumb) thumb = mThumb;

      const vInfo = m.video_info || m.videoInfo;
      if (vInfo && Array.isArray(vInfo.variants)) {
        const durMs = +(vInfo.duration_millis || 0);
        if (durMs > 0) duration = Math.round(durMs / 1000);
        const mp4s = vInfo.variants.filter(v => v && v.url && String(v.content_type || "").includes("mp4"));
        mp4s.sort((a, b) => (+(b.bitrate || 0)) - (+(a.bitrate || 0)));

        const seen = new Set();
        for (const v of mp4s) {
          const rm = v.url.match(/\/(\d{2,4})x(\d{2,4})\//);
          const w = rm ? +rm[1] : +(m.original_info?.width || 0);
          const h = rm ? +rm[2] : +(m.original_info?.height || 0);
          const shortSide = (w && h) ? Math.min(w, h) : 0;
          const br = +(v.bitrate || 0);
          const key = shortSide || br || v.url;
          if (seen.has(key)) continue;
          seen.add(key);

          const label = shortSide ? (RES_NAMES[shortSide] || `${shortSide}P`) : (m.type === "animated_gif" ? "GIF 视频" : "高清 MP4");
          const estSize = (br && durMs) ? Math.round((br / 8) * (durMs / 1000)) : 0;
          const dimTxt = (w && h) ? `${w}×${h}` : "MP4 直链";
          const brTxt = br ? ` · ${Math.round(br / 1000)}kbps` : "";
          videoOptions.push({
            value: "v:" + (shortSide || Math.floor(br / 1000) || 720) + (mediaList.length > 1 ? "_p" + (pos + 1) : ""),
            label: "🎬 " + (mediaList.length > 1 ? "P" + (pos + 1) + " · " : "") + label,
            thumbnail: mThumb,
            sub: `${dimTxt}${brTxt}`,
            size: estSize,
            url: v.url,
            ext: "mp4",
            kind: "video"
          });
        }
      } else if (m.type === "photo" || (mThumb && mThumb.includes("/media/"))) {
        const orig = toOrigTwimg(mThumb);
        if (orig) {
          photoItems.push({
            ...orig,
            w: +(m.original_info?.width || m.sizes?.large?.w || 0),
            h: +(m.original_info?.height || m.sizes?.large?.h || 0)
          });
        }
      }
    }

    // 兼容 data.photos 和 data.video 字段
    if (!photoItems.length && Array.isArray(data.photos)) {
      for (const p of data.photos) {
        const orig = toOrigTwimg(p.url);
        if (orig) photoItems.push({ ...orig, w: +(p.width || 0), h: +(p.height || 0) });
      }
    }

    const options = [...videoOptions];
    if (photoItems.length > 1) {
      options.push({
        value: "img:all",
        label: `📸 全部原图 (${photoItems.length}张)`,
        sub: `一键批量下载全部 ${photoItems.length} 张无损原图`,
        size: 0,
        url: photoItems[0].url,
        urls: photoItems.map(p => ({ url: p.url, ext: p.ext })),
        ext: photoItems[0].ext,
        kind: "image"
      });
    }
    photoItems.forEach((p, idx) => {
      const dim = (p.w && p.h) ? `${p.w}×${p.h} · ` : "";
      options.push({
        value: `img:${idx + 1}`,
        label: photoItems.length > 1 ? `🖼 原图 P${idx + 1}` : `🖼 原图最高画质`,
        sub: `${dim}${p.ext.toUpperCase()} 无损原图`,
        size: 0,
        url: p.url,
        ext: p.ext,
        kind: "image"
      });
    });

    if (videoOptions.length && thumb && !photoItems.length) {
      options.push({
        value: "img:cover",
        label: "🖼 视频封面图",
        sub: "JPG 高清封面",
        size: 0,
        url: thumb,
        ext: "jpg",
        kind: "image"
      });
    }

    if (!options.length) return null;
    const screenName = (data.user && data.user.screen_name) || "";
    const cleanText = String(data.text || "").replace(/https?:\/\/t\.co\/\S+/g, "").trim();

    return {
      site: "X (Twitter)",
      tweetId: String(tweetId),
      hasVideo: videoOptions.length > 0,
      url: screenName ? `https://x.com/${screenName}/status/${tweetId}` : `https://x.com/i/status/${tweetId}`,
      title: cleanText || `X_${screenName || "tweet"}_${tweetId}`,
      uploader: screenName || (data.user && data.user.name) || "",
      thumbnail: thumb || (data.video && data.video.poster) || "",
      duration,
      options
    };
  } catch (e) {
    return null;
  }
}

async function fetchBiliDynamicDetail(dynId) {
  try {
    const apiRes = await fetch(`https://api.bilibili.com/x/polymer/web-dynamic/v1/detail?id=${dynId}`, { credentials: "include" }).then(r => r.json());
    if (!apiRes || apiRes.code !== 0 || !apiRes.data || !apiRes.data.item) return null;
    const item = apiRes.data.item;
    const mods = item.modules || {};
    const authorMod = mods.module_author || {};
    const authorName = authorMod.name || "B站UP主";
    const authorFace = (authorMod.face || "").replace(/^http:/, "https:");

    const dynMod = mods.module_dynamic || {};
    const descObj = dynMod.desc || {};
    let dynText = descObj.text || "";
    const maj = dynMod.major || {};

    const rawPhotos = [];
    let archiveBvid = "";

    if (maj.type === "MAJOR_TYPE_DRAW" && maj.draw && Array.isArray(maj.draw.items)) {
      rawPhotos.push(...maj.draw.items);
    } else if (maj.type === "MAJOR_TYPE_OPUS" && maj.opus && Array.isArray(maj.opus.pics)) {
      rawPhotos.push(...maj.opus.pics);
      if (maj.opus.title) dynText = maj.opus.title;
    } else if (maj.type === "MAJOR_TYPE_ARCHIVE" && maj.archive) {
      archiveBvid = maj.archive.bvid || "";
      if (maj.archive.title) dynText = maj.archive.title;
    }

    const options = [];
    const photoItems = [];
    const seenUrls = new Set();
    for (const p of rawPhotos) {
      const rawUrl = (p.url || p.src || "").trim();
      if (!rawUrl) continue;
      const cleanUrl = rawUrl.replace(/^http:/, "https:").replace(/@.*$/, "");
      if (seenUrls.has(cleanUrl)) continue;
      seenUrls.add(cleanUrl);
      let ext = "jpg";
      if (/\.png(\?|$)/i.test(cleanUrl)) ext = "png";
      else if (/\.webp(\?|$)/i.test(cleanUrl)) ext = "webp";
      else if (/\.gif(\?|$)/i.test(cleanUrl)) ext = "gif";
      const w = p.width || p.w || 0;
      const h = p.height || p.h || 0;
      const size = p.size ? (p.size > 10000 ? Math.round(p.size) : Math.round(p.size * 1024)) : 0;
      photoItems.push({ url: cleanUrl, w, h, size, ext });
    }

    if (photoItems.length > 1) {
      options.push({
        value: "img:all",
        label: `📸 全部原图 (${photoItems.length}张)`,
        sub: `一键批量下载全部 ${photoItems.length} 张无损原图`,
        size: photoItems.reduce((acc, cur) => acc + (cur.size || 0), 0),
        url: photoItems[0].url,
        urls: photoItems.map(p => ({ url: p.url, ext: p.ext })),
        ext: photoItems[0].ext,
        kind: "image"
      });
    }
    photoItems.forEach((p, idx) => {
      const dim = (p.w && p.h) ? `${p.w}×${p.h} · ` : "";
      options.push({
        value: `img:${idx + 1}`,
        label: photoItems.length > 1 ? `🖼 原图 P${idx + 1}` : `🖼 原图最高画质`,
        sub: `${dim}${p.ext.toUpperCase()} 无损原图`,
        size: p.size,
        url: p.url,
        ext: p.ext,
        kind: "image"
      });
    });

    if (archiveBvid) {
      try {
        const vRes = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${archiveBvid}`, { credentials: "include" }).then(r => r.json());
        if (vRes && vRes.code === 0 && vRes.data) {
          const cid = vRes.data.cid;
          const qns = [
            { qn: 80, h: 1080, label: "1080P", sub: "1080p 高清 MP4" },
            { qn: 64, h: 720, label: "720P", sub: "720p 准高清 MP4" },
            { qn: 32, h: 480, label: "480P", sub: "480p 标清 MP4" },
            { qn: 16, h: 360, label: "360P", sub: "360p 流畅 MP4" }
          ];
          const seenQ = new Set();
          for (const q of qns) {
            try {
              const pRes = await fetch(`https://api.bilibili.com/x/player/playurl?bvid=${archiveBvid}&cid=${cid}&qn=${q.qn}&fnval=1&platform=html5&high_quality=1`, { credentials: "include" }).then(r => r.json());
              const d = pRes && pRes.data;
              const durl = d && d.durl && d.durl[0];
              if (durl && durl.url && !seenQ.has(d.quality)) {
                seenQ.add(d.quality);
                const mapQ = qns.find(x => x.qn === d.quality) || q;
                options.push({
                  value: "v:" + mapQ.h,
                  label: mapQ.label,
                  sub: mapQ.sub,
                  size: durl.size || 0,
                  url: durl.url,
                  ext: "mp4",
                  kind: "video"
                });
              }
            } catch (e) {}
          }
        }
      } catch (e) {}
    }

    if (!options.length) return null;
    const cleanTitle = (dynText.trim() ? dynText.trim().replace(/\s+/g, " ").slice(0, 50) : "") || `${authorName}的B站动态`;
    return {
      site: "Bilibili",
      bvid: `dyn_${dynId}`,
      url: `https://www.bilibili.com/opus/${dynId}`,
      title: cleanTitle,
      uploader: authorName,
      thumbnail: (photoItems[0] ? photoItems[0].url : authorFace) || "",
      duration: 0,
      options
    };
  } catch (e) {
    return null;
  }
}

let activeTabId = null;
let scanRevision = 0;

// The same reel can arrive through both a scan reply and a push event.
// Keep a single short-lived check per URL, scoped to this popup.
const shortChecks = new Map();
function setPageVideo(video) {
  if (currentVideo?.url !== video.url) selectedVal = null;
  currentVideo = video;
  if (video.isShort && video.options?.length) {
    for (const opt of video.options) {
      if (!opt.url || opt.desktopOnly) continue;
      if (!shortChecks.has(opt.url)) {
        if (shortChecks.size >= 12) shortChecks.delete(shortChecks.keys().next().value);
        shortChecks.set(opt.url, window.__wzYouTube.canDownload(opt.url));
      }
      const sub = opt.sub;
      opt.desktopOnly = true;
      opt.sub = sub.replace("直链", "正在检查直链");
      shortChecks.get(opt.url).then(ok => {
        if (currentVideo !== video) return;
        opt.desktopOnly = !ok;
        opt.sub = ok ? sub : sub.replace("直链", "请使用桌面端");
        if (!ok) opt.url = "";
        renderVideoBox();
      });
    }
  }
  renderVideoBox();
}

// A Shorts swipe can finish between the scan and the button click.
async function matchesVisiblePage(video) {
  if (!video?.videoId || video.site !== "YouTube") return true;
  const tab = await chrome.tabs.get(activeTabId).catch(() => null);
  if (currentVideo === video && tab?.active && window.__wzYouTube.target(tab.url)?.videoId === video.videoId) return true;
  showMsg("视频已切换，请确认刷新后的内容再下载", true);
  refreshCurrentTabVideo();
  return false;
}

async function openDesktopParse() {
  const video = currentVideo;
  if (!video || !await matchesVisiblePage(video)) return;
  showMsg(desktopOnline ? "正在发送到桌面端解析..." : "🚀 桌面端未启动，正在自动拉起 WZ下载器并解析...");
  let pageUrl = video.pageUrl || video.url;
  if (video.site === "YouTube" && video.videoId) {
    const current = await chrome.tabs.get(activeTabId).catch(() => null);
    const target = window.__wzYouTube.target(current?.url);
    if (target?.videoId !== video.videoId || currentVideo !== video) return;
    pageUrl = target.pageUrl;
  }
  chrome.runtime.sendMessage({ type: "VD_OPEN_DESKTOP_PARSE", url: pageUrl }, (res) => {
    if (res && res.ok) showMsg(res.msg || "✅ 已发送到桌面端解析！");
    else showMsg((res && res.error) || "拉起桌面端失败", true);
  });
}

function renderVideoBox() {
  const box = $("#video-box");
  if (currentVideo?.needsYouTubeParse) {
    box.innerHTML = `<div class="card">
      <div class="v-head">
        <img class="thumb" src="${esc(currentVideo.thumbnail)}" referrerpolicy="no-referrer" style="object-fit:contain">
        <div class="v-meta"><div class="v-title">${esc(currentVideo.title)}</div>
          <div class="v-sub">已识别当前视频，网页暂未提供可用画质</div></div>
      </div>
      <div class="btn-row">
        <button class="btn btn-primary" id="btn-dl-desk">桌面端解析画质</button>
        <button class="btn btn-ghost" id="btn-refresh-sniff">刷新嗅探</button>
      </div></div>`;
    $("#btn-dl-desk").onclick = openDesktopParse;
    $("#btn-refresh-sniff").onclick = () => refreshCurrentTabVideo(true);
    return;
  }
  if (!currentVideo || !currentVideo.options || !currentVideo.options.length) {
    box.innerHTML = `<div class="card empty">
      <div style="font-size:14px;color:var(--text);margin-bottom:6px">当前页面暂未嗅探到视频或图片</div>
      <div style="margin-bottom:12px">支持抖音、X (Twitter)、Instagram、B站、YouTube 等视频与原图自动识别，切换内容后可点下方按钮刷新。</div>
      <button class="btn-refresh" id="btn-refresh-sniff" style="margin:0 auto;padding:6px 14px;font-size:12px">🔄 刷新当前页面嗅探</button>
    </div>`;
    $("#btn-refresh-sniff").onclick = () => refreshCurrentTabVideo(true);
    return;
  }
  if (!selectedVal || !currentVideo.options.some(o => o.value === selectedVal)) {
    selectedVal = desktopOnline
      ? currentVideo.options[0].value
      : (currentVideo.options.find(o => !o.desktopOnly) || currentVideo.options[0]).value;
  }
  const qHtml = currentVideo.options.map(o => {
    const sz = o.size ? ` · ~${fmtSize(o.size)}` : "";
    const badge = o.desktopOnly
      ? `<span class="badge desk">桌面端</span>`
      : `<span class="badge direct">直下</span>`;
    return `<button class="q-item ${o.value === selectedVal ? "sel" : ""}" data-v="${esc(o.value)}">
      <b><span>${o.value === selectedVal ? "✓ " : ""}${esc(o.label)}</span>${badge}</b>
      <span class="q-sub">${esc(o.sub)}${sz}</span>
    </button>`;
  }).join("");

  const curOpt = currentVideo.options.find(o => o.value === selectedVal) || currentVideo.options[0];
  const isImageOpt = curOpt && curOpt.kind === "image";
  const batchList = resolveBatchItems(currentVideo, curOpt);
  const dlBtnText = batchList.length > 1
    ? `一键批量下载全部 (${batchList.length}项)`
    : (curOpt && curOpt.desktopOnly
      ? (currentVideo.isShort ? "桌面端下载" : "桌面端合并下载")
      : (isImageOpt ? "一键下载原图" : "浏览器独立下载"));
  const activeThumb = (curOpt && curOpt.value !== "img:all" && (curOpt.thumbnail || (curOpt.kind === "image" ? curOpt.url : ""))) || currentVideo.thumbnail || "";

  box.innerHTML = `<div class="card">
    <div class="v-head">
      ${activeThumb ? `<img class="thumb" src="${esc(activeThumb)}" referrerpolicy="no-referrer" style="object-fit:contain;background:#0a0c12">` : ""}
      <div class="v-meta">
        <div class="v-title" title="${esc(currentVideo.title)}">${esc(currentVideo.title)}</div>
        <div class="v-sub">${esc(currentVideo.site || "")}${currentVideo.uploader ? " · @" + esc(currentVideo.uploader) : ""}</div>
      </div>
    </div>
    <div class="q-bar">
      <span style="color:var(--muted);font-size:11px">选择下载画质 / 媒体：</span>
      <button class="btn-refresh" id="btn-refresh-sniff" title="切换视频或推文后点击重新抓取">🔄 刷新嗅探</button>
    </div>
    <div class="q-grid">${qHtml}</div>
    <div class="btn-row">
      <button class="btn btn-primary" id="btn-dl-browser">${curOpt && curOpt.desktopOnly ? "🖥" : "⬇"} ${dlBtnText}</button>
      <button class="btn btn-ghost" id="btn-dl-desk" title="${curOpt && curOpt.desktopOnly ? "自动拉起桌面端并填入当前链接进行解析选画质" : "发送到桌面端软件进行高速下载或 4K 音视频合并"}">${curOpt && curOpt.desktopOnly ? "🔍 桌面端解析" : "🖥 发送到桌面端"}</button>
    </div>
  </div>`;

  box.querySelectorAll(".q-item").forEach(b => {
    b.onclick = () => { selectedVal = b.dataset.v; renderVideoBox(); };
  });

  $("#btn-refresh-sniff").onclick = () => refreshCurrentTabVideo(true);
  $("#btn-dl-browser").onclick = () => triggerDownload(!!(curOpt && curOpt.desktopOnly));
  $("#btn-dl-desk").onclick = () => {
    if (curOpt && curOpt.desktopOnly) {
      openDesktopParse();
    } else {
      triggerDownload(true);
    }
  };
}

function cleanSafeFilename(s) {
  const cleaned = String(s || "media")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202f\u2060-\u206f\ufeff\ufe00-\ufe0f\u2600-\u27bf]/g, "")
    .replace(/[\uD800-\uDFFF]/g, "")
    .replace(/[\\/:*?"<>|]+/g, "_")
    .replace(/\.{2,}/g, "_")
    .replace(/\s+/g, " ")
    .trim();
  return Array.from(cleaned).slice(0, 72).join("").replace(/^[.\s_-]+|[.\s_-]+$/g, "") || "media";
}

function resolveBatchItems(video, opt) {
  if (!opt) return [];
  if (Array.isArray(opt.urls) && opt.urls.length > 1) {
    return opt.urls.map((it, idx) => {
      const u = typeof it === "string" ? it : it.url;
      const ext = (typeof it === "object" && it.ext) || (/\.mp4(\?|$)/i.test(u) ? "mp4" : (opt.ext || "jpg"));
      return { url: u, ext, index: idx + 1 };
    }).filter(x => x.url);
  }
  if (opt.value === "img:all" && video && Array.isArray(video.options)) {
    const others = video.options.filter(o => o.value !== "img:all" && o.url && !o.desktopOnly);
    if (others.length > 1) {
      return others.map((o, idx) => ({
        url: o.url,
        ext: o.ext || (o.kind === "video" || /\.mp4(\?|$)/i.test(o.url) ? "mp4" : "jpg"),
        index: idx + 1
      }));
    }
  }
  return [];
}

async function triggerDownload(forceDesktop) {
  if (!currentVideo || !await matchesVisiblePage(currentVideo)) return;
  const opt = currentVideo.options.find(o => o.value === selectedVal) || currentVideo.options[0];
  if (!opt) return;

  const batchItems = resolveBatchItems(currentVideo, opt);

  // 批量下载（多图/多视频）：在点击瞬间以同步循环（耗时 < 1ms）将全部独立子任务一次性派发给后台常驻 Service Worker (background.js)。
  // 这样即使点击后立即关闭弹窗或切换到网页其它区域，后台 Service Worker 也会在后台完整下载全部 10 项，绝不中断！
  if (batchItems.length > 1) {
    showMsg(`🚀 已在后台发起全部 ${batchItems.length} 项批量下载（关闭弹窗也会继续下载）...`);
    let doneCount = 0;
    let firstErr = "";
    for (let i = 0; i < batchItems.length; i++) {
      const item = batchItems[i];
      const tag = batchSubfolderOn ? `P${item.index}` : (item.ext === "mp4" ? `视频P${item.index}` : `原图P${item.index}`);
      chrome.runtime.sendMessage({
        type: "VD_START_DOWNLOAD",
        video: {
          ...currentVideo,
          title: `${currentVideo.title}`
        },
        option: {
          value: `${item.ext === "mp4" ? "v" : "img"}:${item.index}`,
          label: tag,
          url: item.url,
          ext: item.ext,
          kind: item.ext === "mp4" ? "video" : "image",
          size: 0,
          batchIndex: item.index,
          batchTotal: batchItems.length,
          batchSubfolder: batchSubfolderOn
        },
        forceDesktop
      }, (res) => {
        doneCount++;
        if (res && !res.ok && res.error && !firstErr) {
          firstErr = res.error;
        }
        renderRecords();
        if (doneCount === batchItems.length) {
          if (firstErr) {
            showMsg(firstErr, true);
          } else {
            showMsg(forceDesktop
              ? `✅ 已将全部 ${batchItems.length} 项发送到桌面端下载队列！`
              : `✅ 已在后台启动全部 ${batchItems.length} 项下载！`);
          }
        }
      });
    }
    return;
  }

  // 单个视频或单张原图下载：同样立即派发给后台常驻 Service Worker 执行
  const cleanLbl = cleanSafeFilename(String(opt.label || "").replace(/^[^\w\u4e00-\u9fff]+/, "")) || "高清";
  const willUseDesk = forceDesktop || opt.desktopOnly || !opt.url;
  showMsg(willUseDesk && !desktopOnline
    ? "🚀 桌面端未启动，正在自动拉起 WZ下载器并发送任务..."
    : "正在发起下载...");
  chrome.runtime.sendMessage({
    type: "VD_START_DOWNLOAD",
    video: currentVideo,
    option: {
      ...opt,
      label: cleanLbl
    },
    forceDesktop
  }, (res) => {
    if (res && res.ok) {
      showMsg(res.msg || "✅ 已开始下载！");
      renderRecords();
    } else {
      showMsg((res && res.error) || "下载失败", true);
    }
  });
}

// 强制实时重新扫描当前活动标签页正在播放的视频或 X 推文
async function refreshCurrentTabVideo(isManualClick = false) {
  const revision = ++scanRevision;
  if (isManualClick) showMsg("正在刷新当前页面媒体...");
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id || !tab.url || !/^https?:/i.test(tab.url)) {
      renderVideoBox();
      if (isManualClick) showMsg("当前页面不是可嗅探的网页", true);
      return;
    }

    if (revision !== scanRevision) return;
    activeTabId = tab.id;
    // 动态注入最新版 page_hook.js 与 content.js
    try {
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        world: "MAIN",
        files: ["youtube.js", "page_hook.js"]
      });
      await chrome.scripting.executeScript({
        target: { tabId: tab.id },
        files: ["youtube.js", "content.js"]
      });
    } catch (e) {}

    // 检查当前标签页 URL 是否为 X (Twitter) 推文链接、Instagram 贴文链接或 B站动态链接
    const xUrlMatch = tab.url.match(/(?:x\.com|twitter\.com)\/[^/]+\/status\/(\d{10,25})/i);
    const igUrlMatch = tab.url.match(/instagram\.com\/(?:[^/]+\/)?(?:p|reel|reels|tv)\/([A-Za-z0-9_-]{6,20})/i);
    const biliDynMatch = tab.url.match(/(?:bilibili\.com\/(?:opus|dynamic)\/|t\.bilibili\.com\/(?:detail\/)?)(\d+)/i);

    chrome.tabs.sendMessage(tab.id, { type: "VD_FORCE_RESCAN" }, async (res) => {
      let pageData = (!chrome.runtime.lastError && res && res.ok && res.data) ? res.data : null;

      if (revision !== scanRevision) return;
      const original = window.__wzYouTube.target(tab.url);
      if (original || pageData?.site === "YouTube") {
        const latest = await chrome.tabs.get(tab.id).catch(() => null);
        if (revision !== scanRevision || !latest?.active) return;
        const yt = window.__wzYouTube.target(latest.url);
        if (!yt) {
          pageData = null;
        } else if (pageData?.videoId !== yt.videoId || pageData?.url !== yt.url || !pageData.options?.length) {
          pageData = currentVideo?.videoId === yt.videoId && currentVideo.options?.length
            ? currentVideo : window.__wzYouTube.fallback(yt);
        }
      }

      // 如果是 B站 动态页面且页面内未及时返回数据，使用插件独立权限直调官方 API 补全
      const biliDynId = (pageData && pageData.bvid && pageData.bvid.startsWith("dyn_") ? pageData.bvid.slice(4) : "") || (biliDynMatch ? biliDynMatch[1] : "");
      if (biliDynId && (!pageData || !pageData.options || !pageData.options.length)) {
        showMsg("正在深度读取 B站动态图集...");
        const dynData = await fetchBiliDynamicDetail(biliDynId);
        if (dynData && dynData.options && dynData.options.length) {
          pageData = dynData;
          chrome.runtime.sendMessage({ type: "VD_CACHE_VIDEO", tabId: tab.id, payload: pageData });
        }
      }

      // 如果是 X (Twitter) 页面，且需要补全视频流或 URL 带有 statusId，立即用 Syndication 接口补全高清 MP4 与原图
      const xTweetId = (pageData && pageData.tweetId) || (xUrlMatch ? xUrlMatch[1] : "");
      if (xTweetId && (!pageData || pageData.needsXSyndication || !pageData.options || !pageData.options.length)) {
        const synData = await fetchXTweetBySyndication(xTweetId);
        if (synData && synData.options && synData.options.length) {
          pageData = synData;
          chrome.runtime.sendMessage({ type: "VD_CACHE_VIDEO", tabId: tab.id, payload: pageData });
        }
      }

      // 如果是 Instagram 视频贴文/Reels，且页面内仅拿到了封面或需要补全高清视频流，联动桌面端 yt-dlp 引擎秒级补全 2K/1080P/720P 视频直链
      const igCode = (pageData && pageData.igCode) || (igUrlMatch ? igUrlMatch[1] : "");
      if (igCode && (!pageData || pageData.needsIgBackend || (pageData.isVideoNode && !pageData.hasVideo) || !pageData.options || !pageData.options.length)) {
        if (desktopOnline || await checkDesktop()) {
          try {
            showMsg("正在深度解析 Instagram 高清视频流...");
            const igTargetUrl = `https://www.instagram.com/reel/${igCode}/`;
            const r = await fetch(`${DESKTOP_API}/api/parse`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ url: igTargetUrl })
            }).then(x => x.json());
            if (r && r.ok && r.data && Array.isArray(r.data.options) && r.data.options.length) {
              const deskOpts = r.data.options
                .filter(o => !o.value.startsWith("a:"))
                .map(o => ({
                  ...o,
                  label: o.kind === "video" && !o.label.startsWith("🎬") ? `🎬 ${o.label}` : o.label,
                  url: o.direct_url || "",
                  desktopOnly: !o.direct_url,
                  ext: o.ext || "mp4"
                }));
              const coverOpts = (pageData && Array.isArray(pageData.options))
                ? pageData.options.filter(o => o.kind === "image").map(o => ({
                    ...o,
                    value: "img:cover",
                    label: "🖼 视频封面原图"
                  }))
                : [];
              pageData = {
                site: "Instagram",
                igCode,
                hasVideo: deskOpts.some(o => o.kind === "video"),
                url: r.data.url || igTargetUrl,
                title: (pageData && pageData.title && !pageData.title.startsWith("Instagram_")) ? pageData.title : (r.data.title || `Instagram_${igCode}`),
                uploader: (pageData && pageData.uploader) || r.data.uploader || "",
                thumbnail: (pageData && pageData.thumbnail) || r.data.thumbnail || "",
                duration: r.data.duration || 0,
                options: [...deskOpts, ...coverOpts]
              };
              chrome.runtime.sendMessage({ type: "VD_CACHE_VIDEO", tabId: tab.id, payload: pageData });
            }
          } catch (e) {}
        }
      }

      if (revision !== scanRevision) return;
      if (pageData?.options?.length || pageData?.needsYouTubeParse) {
        setPageVideo(pageData);
        if (isManualClick) showMsg(`✅ 已刷新：${currentVideo.title.slice(0, 22)}`);
      } else {
        currentVideo = null;
        selectedVal = null;
        renderVideoBox();
        if (isManualClick) showMsg("未检测到新的视频或推文图片", true);
      }
    });
  } catch (e) {
    renderVideoBox();
  }
}

// 手动粘贴链接下载或解析（支持磁力 magnet:、迅雷链、任意直链文件、X/Twitter、抖音口令、B站、YouTube 等）
function isDirectOrMagnetUrl(s) {
  const u = String(s || "").trim();
  if (/^(?:magnet:\?|thunder:\/\/|flashget:\/\/|qqdl:\/\/|ftps?:\/\/)/i.test(u)) return true;
  try {
    const p = new URL(u).pathname.toLowerCase();
    if (/\.(?:glb|gltf|obj|stl|fbx|blend|svg|png|jpe?g|webp|gif|bmp|ico|tiff?|avif|zip|7z|rar|tar|gz|tgz|bz2|xz|zst|iso|img|dmg|exe|msi|apk|deb|rpm|pdf|docx?|xlsx?|pptx?|epub|csv|ttf|otf|woff2?|onnx|safetensors|gguf|bin|torrent)$/i.test(p)) return true;
  } catch (e) {}
  return false;
}

$("#manual-url").addEventListener("keydown", (e) => {
  if (e.key === "Enter") $("#btn-manual").click();
});

$("#btn-manual").onclick = async () => {
  const raw = $("#manual-url").value.trim();
  if (!raw) { showMsg("请先粘贴链接", true); return; }
  const m = raw.match(/(?:magnet:\?xt=urn:[^\s"'<>，。！？、）】\]]+|(?:thunder|flashget|qqdl):\/\/[A-Za-z0-9+/=%&_=-]+\/?|(?:https?|ftps?):\/\/[^\s"'<>，。！？、】]+)/i);
  let url = m ? m[0].replace(/[，。！？、,.;!）】]+$/, "") : raw;
  while (url.endsWith(")") && url.split(")").length > url.split("(").length) url = url.slice(0, -1);

  // 0. 磁力链接、迅雷专用链或静态文件直链：直接唤起桌面端 aria2 高速引擎开始下载
  if (isDirectOrMagnetUrl(url)) {
    showMsg(desktopOnline ? "⚡ 正在发送至桌面端高速下载..." : "🚀 正在自动拉起 WZ下载器 并开始下载...");
    chrome.runtime.sendMessage({ type: "VD_SMART_DESKTOP_ADD", url, forceDirect: false }, (res) => {
      if (res && res.ok) {
        $("#manual-url").value = "";
        showMsg(res.msg || "⚡ 已在桌面端开始下载！");
        renderRecords();
      } else {
        showMsg((res && res.error) || "发送至桌面端失败", true);
      }
    });
    return;
  }

  showMsg("正在解析链接...");

  // 1. 优先独立秒解 X (Twitter) 推文视频与原图
  const xm = url.match(/(?:x\.com|twitter\.com)\/[^/]+\/status\/(\d{10,25})/i);
  if (xm) {
    const synData = await fetchXTweetBySyndication(xm[1]);
    if (synData && synData.options && synData.options.length) {
      currentVideo = synData;
      selectedVal = synData.options[0].value;
      renderVideoBox();
      showMsg("✅ X 推文解析成功！可一键下载视频或原图");
      return;
    }
  }

  // 1.5 独立秒解 B站动态专栏 / 图文原图与视频
  const bdm = url.match(/(?:bilibili\.com\/(?:opus|dynamic)\/|t\.bilibili\.com\/(?:detail\/)?)(\d+)/i);
  if (bdm) {
    const dynData = await fetchBiliDynamicDetail(bdm[1]);
    if (dynData && dynData.options && dynData.options.length) {
      currentVideo = dynData;
      selectedVal = dynData.options[0].value;
      renderVideoBox();
      showMsg("✅ B站动态解析成功！可一键下载原图或视频");
      return;
    }
  }

  // 2. 若桌面端在线，可解析任意平台（含抖音短链、YouTube 4K、B站等）
  if (await checkDesktop() || desktopOnline) {
    try {
      const r = await fetch(`${DESKTOP_API}/api/parse`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url })
      }).then(x => x.json());
      if (r && r.ok && r.data) {
        currentVideo = {
          site: r.data.extractor || "Web",
          url: r.data.url,
          title: r.data.title,
          uploader: r.data.uploader,
          thumbnail: r.data.thumbnail,
          options: (r.data.options || []).map(o => ({
            ...o,
            url: o.direct_url || "",
            desktopOnly: !o.direct_url,
            ext: o.ext || (o.value.startsWith("a:") ? o.value.slice(2) : "mp4")
          }))
        };
        selectedVal = currentVideo.options[0]?.value;
        renderVideoBox();
        showMsg("✅ 解析成功！请选择画质下载");
        return;
      }
    } catch (e) {}
  }

  // 3. 纯独立模式解析 B站 BV 号
  const bm = url.match(/(BV[0-9A-Za-z]{10})/i);
  if (bm) {
    try {
      const bvid = bm[1];
      const vRes = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${bvid}`).then(r => r.json());
      if (vRes && vRes.code === 0 && vRes.data) {
        const v = vRes.data;
        const partArg = url.match(/[?&]p=([^&#]*)/i);
        const part = partArg ? Number(partArg[1]) : 1;
        const page = (v.pages || []).find((p, idx) => Number(p.page || idx + 1) === part);
        const cid = page?.cid || (part === 1 ? v.cid : null);
        if (!cid) { showMsg("分 P 不存在，请检查链接中的集数", true); return; }
        const pRes = await fetch(`https://api.bilibili.com/x/player/playurl?bvid=${bvid}&cid=${cid}&qn=80&fnval=1&platform=html5&high_quality=1`).then(r => r.json());
        const durl = pRes?.data?.durl?.[0];
        if (durl?.url) {
          currentVideo = {
            site: "Bilibili",
            url: "https://www.bilibili.com/video/" + bvid + (partArg ? "?p=" + part : ""),
            title: v.title + (page?.part && v.pages.length > 1 ? " · P" + part + " " + page.part : ""),
            uploader: v.owner?.name || "",
            thumbnail: (v.pic || "").replace(/^http:/, "https:"),
            options: [{ value: "v:720", label: "高清 MP4", sub: "音画合一渐进流", size: durl.size || 0, url: durl.url, ext: "mp4" }]
          };
          selectedVal = "v:720";
          renderVideoBox();
          showMsg("✅ 独立解析成功！");
          return;
        }
      }
    } catch (e) {}
  }

  showMsg("🚀 正在自动拉起桌面端处理该链接...");
  chrome.runtime.sendMessage({ type: "VD_SMART_DESKTOP_ADD", url, forceDirect: false }, (res) => {
    if (res && res.ok) {
      if (res.mode === "direct_started") $("#manual-url").value = "";
      showMsg(res.msg || "✅ 已移交桌面端处理！");
      renderRecords();
    } else {
      showMsg("桌面端未响应，正在打开网页进行自动嗅探...");
      if (/^https?:\/\//i.test(url)) chrome.tabs.create({ url });
    }
  });
};

function m3ProgressHTML(pct, isActive, uid) {
  const clamped = Math.max(0, Math.min(100, Number(pct) || 0));
  if (!isActive) {
    return `<div class="wavy-wrap"><div class="bar-flat"><i style="width:${clamped}%"></i></div></div>`;
  }
  // M3 Expressive LinearWavyProgressIndicator: animated sine wave active portion + flat track + stop dot
  const cid = "wc_" + String(uid || "").replace(/[^a-zA-Z0-9_]/g, "");
  let d = "M 0 6";
  for (let x = 0; x <= 400; x += 10) {
    const y = (x / 10) % 2 === 0 ? 2.2 : 9.8;
    d += ` Q ${x + 5} ${y}, ${x + 10} 6`;
  }
  const remStart = Math.min(356, Math.round(clamped * 3.6) + 8);
  return `<div class="wavy-wrap">
    <svg viewBox="0 0 360 12" preserveAspectRatio="none">
      <defs><clipPath id="${cid}"><rect x="0" y="0" width="${Math.max(6, clamped * 3.6)}" height="12"/></clipPath></defs>
      ${remStart < 354 ? `<line x1="${remStart}" y1="6" x2="354" y2="6" stroke="var(--md-surf-highest)" stroke-width="4" stroke-linecap="round"/>` : ""}
      <circle cx="356" cy="6" r="2.2" fill="var(--md-primary)"/>
      <g clip-path="url(#${cid})">
        <path class="wave-anim" d="${d}" fill="none" stroke="var(--md-primary)" stroke-width="3.6" stroke-linecap="round"/>
      </g>
    </svg>
  </div>`;
}

async function renderRecords() {
  const st = await chrome.storage.local.get({ history: [] });
  const list = st.history || [];
  $("#cnt-rec").textContent = list.length;
  const box = $("#rec-list");
  if (!list.length) {
    box.innerHTML = `<div class="empty">还没有下载记录</div>`;
    return;
  }
  const stMap = {
    downloading: "下载中",
    paused: "已暂停",
    completed: "✅ 已完成",
    desktop_queued: "🖥 已移交桌面端",
    error: "❌ 失败"
  };
  box.innerHTML = list.map(r => {
    const pct = r.status === "completed"
      ? 100
      : (r.total ? Math.min(100, Math.round((r.downloaded || 0) / r.total * 100)) : 0);
    let ops = "";
    if (r.downloadId && r.status === "downloading") {
      ops += `<button data-act="pause" data-dl="${r.downloadId}" data-id="${r.id}">暂停</button>`;
    }
    if (r.downloadId && r.status === "paused") {
      ops += `<button data-act="resume" data-dl="${r.downloadId}" data-id="${r.id}">继续</button>`;
    }
    if (r.downloadId && r.status === "completed") {
      ops += `<button data-act="open" data-dl="${r.downloadId}" data-id="${r.id}">打开</button>`;
      ops += `<button data-act="show" data-dl="${r.downloadId}" data-id="${r.id}">文件夹</button>`;
    }
    ops += `<button data-act="${r.status === "downloading" ? "cancel" : "remove"}" data-dl="${r.downloadId || ""}" data-id="${r.id}">删除</button>`;
    return `<div class="rec-item">
      <div class="rec-top">
        <span class="rec-title" title="${esc(r.title)}">${esc(r.title)}</span>
        <span class="badge ${r.mode === "desktop" ? "desk" : "direct"}">${esc(r.label)}</span>
      </div>
      ${r.status === "desktop_queued" ? "" : m3ProgressHTML(pct, r.status === "downloading", r.id)}
      <div class="rec-foot">
        <span>${stMap[r.status] || r.status} ${r.status !== "desktop_queued" && r.total ? `· ${fmtSize(r.downloaded || 0)} / ${fmtSize(r.total)}` : ""}</span>
        <div class="ops">${ops}</div>
      </div>
    </div>`;
  }).join("");

  box.querySelectorAll(".ops button").forEach(b => {
    b.onclick = () => {
      chrome.runtime.sendMessage({
        type: "VD_CONTROL_DOWNLOAD",
        action: b.dataset.act,
        downloadId: b.dataset.dl ? +b.dataset.dl : null,
        recordId: b.dataset.id
      }, () => renderRecords());
    };
  });
}

$("#btn-clear").onclick = async () => {
  await chrome.storage.local.set({ history: [] });
  renderRecords();
};

chrome.runtime.onMessage.addListener((msg, sender) => {
  if (msg?.type !== "VD_CACHE_VIDEO" || (sender.tab?.id ?? msg.tabId) !== activeTabId) return;
  const video = msg.payload;
  if (!video?.options?.length && !video?.needsYouTubeParse) return;
  if (video.site === "YouTube") {
    const yt = window.__wzYouTube.target(sender.tab?.url);
    if (!yt || yt.videoId !== video.videoId || yt.url !== video.url) return;
    if (video.needsYouTubeParse && currentVideo?.videoId === yt.videoId && currentVideo.options?.length) return;
  }
  setPageVideo(video);
});

// 初始化：每次点开插件弹窗都立即强制重新扫描当前页面正在播放的视频或贴文
(async function init() {
  await initExtSettings();
  checkDesktop();
  renderRecords();
  await refreshCurrentTabVideo(false);
  setInterval(renderRecords, 1000);
})();
