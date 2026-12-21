// ==UserScript==
// @name         WZ下载器 - 网页悬浮一键下载 (抖音无水印 / B站 / YouTube)
// @namespace    https://github.com/W1zard-7/WZDownloader
// @version      3.0.1
// @description  在抖音、B站、YouTube等视频网页右下角显示「下载此视频」悬浮按钮，支持画质选择、无水印直链下载及发送至桌面端合并4K。安装于微软商店版篡改猴/脚本猫后可关闭Edge开发人员模式，彻底告别“关闭开发人员模式下的扩展”弹窗！
// @author       W1zard
// @match        *://*.douyin.com/*
// @match        *://*.iesdouyin.com/*
// @match        *://*.bilibili.com/video/*
// @match        *://*.bilibili.com/bangumi/*
// @match        *://*.bilibili.com/opus/*
// @match        *://*.bilibili.com/dynamic/*
// @match        *://t.bilibili.com/*
// @match        *://space.bilibili.com/*
// @match        *://*.youtube.com/*
// @run-at       document-start
// @grant        GM_download
// @grant        GM_xmlhttpRequest
// @grant        unsafeWindow
// @connect      127.0.0.1
// @connect      localhost
// ==/UserScript==

(function () {
  "use strict";

  const pageWin = typeof unsafeWindow !== "undefined" ? unsafeWindow : window;
  const LOCAL_BRIDGE = "http://127.0.0.1:17890";
  const RES_NAMES = { 2160: "4K", 1440: "2K", 1080: "1080P", 720: "720P", 540: "540P", 480: "480P", 360: "360P" };
  const awemeCache = new Map();
  let currentVideo = null;
  let panelOpen = false;
  let desktopOnline = false;

  function fmtSize(bytes) {
    if (!bytes || bytes <= 0) return "";
    const u = ["B", "KB", "MB", "GB"];
    let i = 0, v = Number(bytes);
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return v.toFixed(i > 1 ? 1 : 0) + " " + u[i];
  }

  function safeFilename(name) {
    return (name || "video").replace(/[\\/:*?"<>|\r\n]+/g, "_").trim().slice(0, 90) || "video";
  }

  // ==================== 1. 抖音无水印流提取 ====================
  function parseAwemeItem(item) {
    if (!item || !item.aweme_id || !item.video) return null;
    const aid = String(item.aweme_id);
    const desc = (item.desc || "").trim() || `抖音视频_${aid}`;
    const author = (item.author && item.author.nickname) || "抖音创作者";
    const duration = Math.round(((item.video && item.video.duration) || 0) / 1000);
    let cover = "";
    try {
      cover = item.video.cover.url_list[0] || "";
    } catch (_) {}

    const streams = [];
    const seenRes = new Set();
    const bitRates = Array.isArray(item.video.bit_rate) ? item.video.bit_rate : [];
    const candidates = [];

    for (const br of bitRates) {
      const pa = br && br.play_addr;
      if (!pa || !Array.isArray(pa.url_list) || !pa.url_list.length) continue;
      if (String(br.format || "").toLowerCase() === "dash") continue;
      const w = Number(pa.width || 0);
      const h = Number(pa.height || 0);
      const shortSide = w && h ? Math.min(w, h) : 720;
      const isBytevc1 = Number(br.is_bytevc1 || br.is_h265 || 0);
      const urls = pa.url_list.filter(u => typeof u === "string" && u.startsWith("http"));
      if (!urls.length) continue;
      candidates.push({
        shortSide,
        isBytevc1,
        tbr: Number(br.bit_rate || 0),
        size: Number(pa.data_size || 0),
        urls,
        fps: Number(br.FPS || 30)
      });
    }

    candidates.sort((a, b) => {
      if (b.shortSide !== a.shortSide) return b.shortSide - a.shortSide;
      if (a.isBytevc1 !== b.isBytevc1) return a.isBytevc1 - b.isBytevc1;
      return b.tbr - a.tbr;
    });

    for (const c of candidates) {
      if (seenRes.has(c.shortSide)) continue;
      seenRes.add(c.shortSide);
      const tag = RES_NAMES[c.shortSide] || `${c.shortSide}P`;
      const sizeTxt = c.size ? ` · 约 ${fmtSize(c.size)}` : "";
      const codecTxt = c.isBytevc1 ? " · H.265" : " · MP4";
      streams.push({
        id: `dy_${c.shortSide}`,
        label: `${tag} 高清无水印${ c.fps > 30 ? ` ${c.fps}fps` : "" }${codecTxt}${sizeTxt}`,
        shortLabel: `${tag}`,
        url: c.urls[0],
        backupUrls: c.urls,
        size: c.size,
        ext: "mp4",
        height: c.shortSide
      });
    }

    if (!streams.length && item.video.play_addr && Array.isArray(item.video.play_addr.url_list)) {
      const urls = item.video.play_addr.url_list
        .filter(u => typeof u === "string" && u.startsWith("http"))
        .map(u => u.replace("/playwm/", "/play/"));
      if (urls.length) {
        streams.push({
          id: "dy_1080",
          label: "1080P 默认无水印 · MP4",
          shortLabel: "1080P",
          url: urls[0],
          backupUrls: urls,
          size: Number(item.video.play_addr.data_size || 0),
          ext: "mp4",
          height: 1080
        });
      }
    }

    if (!streams.length) return null;
    const info = {
      platform: "douyin",
      id: aid,
      url: `https://www.douyin.com/video/${aid}`,
      title: desc,
      uploader: author,
      duration,
      thumbnail: cover,
      streams
    };
    awemeCache.set(aid, info);
    return info;
  }

  function scanDouyinJson(data) {
    if (!data || typeof data !== "object") return;
    if (data.aweme_detail) {
      const info = parseAwemeItem(data.aweme_detail);
      if (info) setDetectedVideo(info);
    }
    if (Array.isArray(data.aweme_list)) {
      for (const it of data.aweme_list) {
        parseAwemeItem(it);
      }
      syncActiveDouyinVideo();
    }
  }

  function getActiveDouyinId() {
    const m = location.pathname.match(/\/(?:video|note)\/(\d{15,22})/);
    if (m) return m[1];
    const p = new URLSearchParams(location.search);
    if (p.get("modal_id") && /^\d{15,22}$/.test(p.get("modal_id"))) return p.get("modal_id");
    const activeEl = document.querySelector('[data-e2e="feed-active-video"] [data-e2e-aweme-id], [data-e2e="feed-active-video"]');
    if (activeEl) {
      const id = activeEl.getAttribute("data-e2e-aweme-id") ||
        (activeEl.innerHTML.match(/(\d{19})/) || [])[1];
      if (id && awemeCache.has(id)) return id;
    }
    if (awemeCache.size > 0) return Array.from(awemeCache.keys()).pop();
    return null;
  }

  function syncActiveDouyinVideo() {
    const id = getActiveDouyinId();
    if (id && awemeCache.has(id)) {
      setDetectedVideo(awemeCache.get(id));
    }
  }

  if (location.hostname.includes("douyin.com")) {
    const origOpen = pageWin.XMLHttpRequest.prototype.open;
    const origSend = pageWin.XMLHttpRequest.prototype.send;
    pageWin.XMLHttpRequest.prototype.open = function (method, url) {
      this._vd_url = typeof url === "string" ? url : "";
      return origOpen.apply(this, arguments);
    };
    pageWin.XMLHttpRequest.prototype.send = function () {
      this.addEventListener("load", function () {
        try {
          if (this._vd_url && /\/aweme\/v[12]\/web\/(aweme\/detail|tab\/feed|feed|general\/search|aweme\/post)/.test(this._vd_url)) {
            const json = JSON.parse(this.responseText);
            scanDouyinJson(json);
          }
        } catch (_) {}
      });
      return origSend.apply(this, arguments);
    };

    const origFetch = pageWin.fetch;
    if (origFetch) {
      pageWin.fetch = async function (...args) {
        const resp = await origFetch.apply(this, args);
        try {
          const url = typeof args[0] === "string" ? args[0] : (args[0] && args[0].url) || "";
          if (/\/aweme\/v[12]\/web\/(aweme\/detail|tab\/feed|feed|general\/search|aweme\/post)/.test(url)) {
            resp.clone().json().then(scanDouyinJson).catch(() => {});
          }
        } catch (_) {}
        return resp;
      };
    }

    setInterval(syncActiveDouyinVideo, 1200);
  }

  // ==================== 2. B站 & YouTube 解析 ====================
  let lastParsedUrl = "";
  async function checkBilibiliOrYoutube() {
    if (location.href === lastParsedUrl) return;
    if (location.hostname.includes("bilibili.com") && /\/video\/(BV[0-9A-Za-z]+|av\d+)/.test(location.pathname)) {
      lastParsedUrl = location.href;
      try {
        const bvidMatch = location.pathname.match(/\/(BV[0-9A-Za-z]+)/);
        if (!bvidMatch) return;
        const bvid = bvidMatch[1];
        const viewRes = await fetch(`https://api.bilibili.com/x/web-interface/view?bvid=${bvid}`, { credentials: "include" }).then(r => r.json());
        if (!viewRes || viewRes.code !== 0 || !viewRes.data) return;
        const vdata = viewRes.data;
        const cid = vdata.cid;
        const playRes = await fetch(
          `https://api.bilibili.com/x/player/playurl?bvid=${bvid}&cid=${cid}&qn=80&fnval=1&platform=html5&high_quality=1`,
          { credentials: "include" }
        ).then(r => r.json());
        const streams = [];
        try {
          const piDash = pageWin.__playinfo__ && pageWin.__playinfo__.data && pageWin.__playinfo__.data.dash;
          if (piDash && Array.isArray(piDash.video) && piDash.video.length && Array.isArray(piDash.audio) && piDash.audio.length) {
            const bestA = [...piDash.audio].sort((a, b) => (b.bandwidth || 0) - (a.bandwidth || 0))[0];
            const bestAUrl = (bestA.backupUrl && bestA.backupUrl.find(u => /\.bilivideo\.com\//.test(u))) || bestA.baseUrl || "";
            const qMap = { 120: ["4K", 2160], 116: ["1080P60", 1080], 112: ["1080P+", 1080], 80: ["1080P", 1080] };
            const seenQ = new Set();
            for (const v of piDash.video) {
              if (!qMap[v.id] || seenQ.has(v.id)) continue;
              seenQ.add(v.id);
              const vUrl = (v.backupUrl && v.backupUrl.find(u => /\.bilivideo\.com\//.test(u))) || v.baseUrl || "";
              const [qLbl, qH] = qMap[v.id];
              streams.push({
                id: `bili_dash_${v.id}`,
                label: `${qLbl} 高清 (桌面端无损合并)`,
                shortLabel: qLbl,
                url: "",
                dash_video_url: vUrl,
                dash_audio_url: bestAUrl,
                desktopOnly: true,
                ext: "mp4",
                height: qH
              });
            }
          }
        } catch (_) {}
        if (playRes && playRes.data && Array.isArray(playRes.data.durl) && playRes.data.durl.length) {
          const d = playRes.data.durl[0];
          streams.push({
            id: "bili_mp4",
            label: `720P MP4 直链 (音画合一)${d.size ? " · 约 " + fmtSize(d.size) : ""}`,
            shortLabel: "720P",
            url: d.url,
            size: d.size || 0,
            ext: "mp4",
            height: 720
          });
        }
        if (streams.length) {
          setDetectedVideo({
            platform: "bilibili",
            id: bvid,
            url: location.href.split("?")[0],
            title: vdata.title || document.title,
            uploader: (vdata.owner && vdata.owner.name) || "B站UP主",
            duration: vdata.duration || 0,
            thumbnail: (vdata.pic || "").replace(/^http:/, "https:"),
            streams
          });
        }
      } catch (_) {}
    } else if (location.hostname.includes("bilibili.com") && (/\/opus\/\d+/.test(location.pathname) || /\/dynamic\/\d+/.test(location.pathname) || (location.hostname.includes("t.bilibili.com") && /\/\d+/.test(location.pathname)))) {
      lastParsedUrl = location.href;
      try {
        const dynMatch = location.pathname.match(/\/(?:opus|dynamic)\/(\d+)/) || (location.hostname.includes("t.bilibili.com") && location.pathname.match(/\/(?:detail\/)?(\d+)/));
        if (!dynMatch) return;
        const dynId = dynMatch[1];
        let rawPhotos = [];
        let authorName = "B站UP主";
        let dynTitle = "";
        let dynThumb = "";

        const st = pageWin.__INITIAL_STATE__;
        if (st && st.detail && Array.isArray(st.detail.modules)) {
          for (const m of st.detail.modules) {
            if (m.module_author) {
              authorName = m.module_author.name || authorName;
              dynThumb = (m.module_author.face || "").replace(/^http:/, "https:");
            }
            if (m.module_content && Array.isArray(m.module_content.paragraphs)) {
              for (const p of m.module_content.paragraphs) {
                if (p.text && Array.isArray(p.text.nodes)) {
                  for (const n of p.text.nodes) {
                    if (n.word && n.word.words) dynTitle += n.word.words;
                  }
                }
                if (p.pic && Array.isArray(p.pic.pics)) {
                  for (const pic of p.pic.pics) {
                    if (pic && pic.url) rawPhotos.push(pic);
                  }
                }
              }
            }
          }
        }

        if (!rawPhotos.length) {
          const apiRes = await fetch(`https://api.bilibili.com/x/polymer/web-dynamic/v1/detail?id=${dynId}`, { credentials: "include" }).then(r => r.json());
          if (apiRes && apiRes.code === 0 && apiRes.data && apiRes.data.item) {
            const item = apiRes.data.item;
            const mods = item.modules || {};
            if (mods.module_author) {
              authorName = mods.module_author.name || authorName;
              dynThumb = (mods.module_author.face || "").replace(/^http:/, "https:");
            }
            if (mods.module_dynamic) {
              if (mods.module_dynamic.desc && mods.module_dynamic.desc.text) dynTitle = dynTitle || mods.module_dynamic.desc.text;
              const maj = mods.module_dynamic.major || {};
              if (maj.type === "MAJOR_TYPE_DRAW" && maj.draw && Array.isArray(maj.draw.items)) {
                rawPhotos.push(...maj.draw.items);
              } else if (maj.type === "MAJOR_TYPE_OPUS" && maj.opus && Array.isArray(maj.opus.pics)) {
                rawPhotos.push(...maj.opus.pics);
              }
            }
          }
        }

        const streams = [];
        const photoItems = [];
        const seenUrls = new Set();
        for (const p of rawPhotos) {
          const rawUrl = (p.url || p.src || "").trim();
          if (!rawUrl) continue;
          const cleanUrl = rawUrl.replace(/^http:/, "https:").replace(/@.*$/, "");
          if (seenUrls.has(cleanUrl)) continue;
          seenUrls.add(cleanUrl);
          let ext = "jpg";
          if (/\.png/i.test(cleanUrl)) ext = "png";
          else if (/\.webp/i.test(cleanUrl)) ext = "webp";
          photoItems.push({ url: cleanUrl, ext });
        }

        if (photoItems.length > 1) {
          streams.push({
            id: "bili_all_pics",
            label: `📸 一键打包下载全部原图 (${photoItems.length}张)`,
            shortLabel: `全部原图(${photoItems.length})`,
            url: photoItems[0].url,
            urls: photoItems,
            ext: photoItems[0].ext,
            isImage: true,
            isBatch: true
          });
        }
        photoItems.forEach((p, idx) => {
          streams.push({
            id: `bili_pic_${idx + 1}`,
            label: `🖼 原图 P${idx + 1} (${p.ext.toUpperCase()} 无损)`,
            shortLabel: `原图 P${idx + 1}`,
            url: p.url,
            ext: p.ext,
            isImage: true
          });
        });

        if (streams.length) {
          setDetectedVideo({
            platform: "bilibili",
            id: `dyn_${dynId}`,
            url: location.href.split("?")[0],
            title: (dynTitle.trim() ? dynTitle.trim().slice(0, 40) : "") || `${authorName}的动态`,
            uploader: authorName,
            duration: 0,
            thumbnail: photoItems[0] ? photoItems[0].url : dynThumb,
            streams
          });
        }
      } catch (_) {}
    }
  }
  setInterval(checkBilibiliOrYoutube, 1800);

  // Shorts reuses a player across swipes; the initial response belongs to
  // the first reel. Keep checking until this URL's player becomes ready.
  function youtubeId() {
    const id = location.pathname === "/watch" ? new URLSearchParams(location.search).get("v")
      : location.pathname.match(/^\/shorts\/([A-Za-z0-9_-]{11})\/?$/)?.[1];
    return id && /^[A-Za-z0-9_-]{11}$/.test(id) ? id : "";
  }

  function syncYouTube() {
    const id = youtubeId();
    if (currentVideo && currentVideo.id !== id) {
      currentVideo = null;
      if (shadowRoot) renderWidget();
    }
    if (!id) return;
    let response;
    const players = pageWin.document.querySelectorAll("#shorts-player, #movie_player, .html5-video-player, ytd-player");
    for (const player of players) {
      try {
        const candidate = player.getPlayerResponse?.();
        if (candidate?.videoDetails?.videoId === id && candidate.streamingData) {
          response = candidate;
          break;
        }
      } catch {}
    }
    if (!response && pageWin.ytInitialPlayerResponse?.videoDetails?.videoId === id) {
      response = pageWin.ytInitialPlayerResponse;
    }
    const vd = response?.videoDetails;
    const sd = response?.streamingData;
    const qualities = new Map();
    function add(f, progressive) {
      const height = Math.min(Number(f.width || f.height), Number(f.height));
      if (!Number.isSafeInteger(height) || height < 1 || qualities.has(height)) return;
      const url = progressive && /^https?:\/\//.test(f.url) ? f.url : "";
      const shortLabel = RES_NAMES[height] || height + "P";
      qualities.set(height, {
        id: "yt_" + height, shortLabel, label: shortLabel, url, desktopOnly: !url,
        size: Number(f.contentLength || 0), ext: "mp4", height
      });
    }
    for (const f of sd?.formats || []) add(f, true);
    for (const f of sd?.adaptiveFormats || []) add(f, false);
    const streams = [...qualities.values()].sort((a, b) => b.height - a.height);
    if (!streams.length) {
      if (currentVideo) return;
      streams.push({id: "yt_auto", height: 1080, label: "桌面端优先 1080P", shortLabel: "自动", desktopOnly: true});
    }
    if (currentVideo && currentVideo.title === vd?.title && currentVideo.streams.length === streams.length &&
        streams.every((st, i) => currentVideo.streams[i].id === st.id && currentVideo.streams[i].url === st.url)) return;
    setDetectedVideo({
      platform: "youtube", id, url: "https://www.youtube.com/watch?v=" + id,
      title: vd?.title || "YouTube · " + id, uploader: vd?.author || "YouTube",
      duration: Number(vd?.lengthSeconds || 0),
      thumbnail: vd?.thumbnail?.thumbnails?.at(-1)?.url || "https://i.ytimg.com/vi/" + id + "/hqdefault.jpg",
      streams
    });
  }
  if (/(^|\.)youtube\.com$/i.test(location.hostname)) {
    window.addEventListener("yt-navigate-finish", syncYouTube);
    document.addEventListener("play", syncYouTube, true);
    setInterval(syncYouTube, 900);
  }

  // ==================== 3. 悬浮下载胶囊 UI ====================
  let shadowRoot = null;
  function addNode(parent, tag, className = "", id = "", text = "") {
    const child = document.createElement(tag);
    if (className) child.className = className;
    if (id) child.id = id;
    if (text) child.textContent = text;
    parent.appendChild(child);
    return child;
  }

  function ensureWidget() {
    if (shadowRoot || !document.body) return;
    const host = document.createElement("div");
    host.id = "__vd_userscript_widget__";
    host.style.cssText = "all:initial;position:fixed;right:20px;bottom:26px;z-index:2147483647;font-family:'Segoe UI','Microsoft YaHei',sans-serif;";
    document.body.appendChild(host);
    shadowRoot = host.attachShadow({ mode: "open" });
    // Build the widget with DOM nodes on pages requiring TrustedHTML.
    addNode(shadowRoot, "style").textContent = `
        * { box-sizing: border-box; margin: 0; padding: 0; }
        .wrap { position: relative; display: none; flex-direction: column; align-items: flex-end; gap: 10px; }
        .wrap.show { display: flex; }
        .fab {
          display: inline-flex; align-items: center; gap: 9px;
          height: 46px; padding: 0 18px; border-radius: 16px;
          background: #3B4279; color: #DFE0FF;
          font-size: 13.5px; font-weight: 700;
          border: 1px solid rgba(189,194,255,.28);
          box-shadow: 0 8px 24px rgba(18,19,24,.45);
          cursor: pointer; user-select: none;
          transition: border-radius .24s cubic-bezier(.34,1.38,.64,1), transform .15s, background-color .15s;
        }
        .fab:hover { background: #49518F; transform: translateY(-1px); }
        .fab:active { border-radius: 999px; transform: scale(.96); }
        .fab svg { width: 17px; height: 17px; stroke: currentColor; fill: none; stroke-width: 2.2; }
        .badge { background: #BDC2FF; color: #242B61; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }
        .panel {
          width: 320px; background: #1E1F26;
          border: 1px solid #45464F; border-radius: 24px;
          padding: 16px; color: #E3E1E9; box-shadow: 0 18px 42px rgba(0,0,0,.55);
          display: none; flex-direction: column; gap: 10px;
        }
        .panel.open { display: flex; }
        .p-head { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
        .p-title { font-size: 13px; font-weight: 700; color: #E3E1E9; line-height: 1.4; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
        .p-close { background: #282A31; border: none; color: #C6C5D0; cursor: pointer; font-size: 13px; width: 28px; height: 28px; border-radius: 999px; }
        .p-close:hover { background: #33343C; color: #fff; }
        .p-sub { font-size: 11.5px; color: #C6C5D0; }
        .q-list { display: flex; flex-direction: column; gap: 7px; max-height: 220px; overflow-y: auto; }
        .q-btn {
          display: flex; align-items: center; justify-content: space-between;
          width: 100%; padding: 10px 14px; border-radius: 16px;
          background: #282A31; border: 1.5px solid transparent;
          color: #E3E1E9; font-size: 12.5px; font-weight: 600; cursor: pointer; text-align: left;
          transition: border-radius .22s cubic-bezier(.34,1.38,.64,1), background-color .15s, transform .14s;
        }
        .q-btn:hover { background: #3B4279; color: #DFE0FF; }
        .q-btn:active { border-radius: 10px; transform: scale(.98); }
        .q-btn.desk { background: #24332C; border-color: rgba(131,217,150,.3); color: #C8F5D4; }
        .q-btn.desk:hover { background: #2E453A; }
        .q-tag { font-size: 11px; color: #BDC2FF; font-weight: 700; flex-shrink: 0; margin-left: 6px; }
        .toast { font-size: 12px; font-weight: 600; color: #83D996; text-align: center; display: none; padding-top: 2px; }
        .toast.show { display: block; }
    `;
    const wrap = addNode(shadowRoot, "div", "wrap", "wrap");
    const panel = addNode(wrap, "div", "panel", "panel");
    const heading = addNode(panel, "div", "p-head");
    addNode(heading, "div", "p-title", "pTitle", "检测到视频");
    addNode(heading, "button", "p-close", "pClose", "✕");
    addNode(panel, "div", "p-sub", "pSub", "选择画质");
    addNode(panel, "div", "q-list", "qList");
    addNode(panel, "div", "toast", "toast", "✓ 已开始下载");
    const fab = addNode(wrap, "div", "fab", "fab");
    const ns = "http://www.w3.org/2000/svg";
    const icon = document.createElementNS(ns, "svg");
    icon.setAttribute("viewBox", "0 0 24 24");
    const arrow = document.createElementNS(ns, "path");
    arrow.setAttribute("d", "M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4 M7 10l5 5 5-5 M12 15V3");
    icon.appendChild(arrow);
    fab.appendChild(icon);
    addNode(fab, "span", "", "", "下载此视频");
    addNode(fab, "span", "badge", "badge", "HD");
    shadowRoot.getElementById("fab").addEventListener("click", () => {
      panelOpen = !panelOpen;
      checkDesktopBridge();
      renderWidget();
    });
    shadowRoot.getElementById("pClose").addEventListener("click", (e) => {
      e.stopPropagation();
      panelOpen = false;
      renderWidget();
    });
  }

  function showToast(msg) {
    if (!shadowRoot) return;
    const t = shadowRoot.getElementById("toast");
    t.textContent = msg;
    t.classList.add("show");
    setTimeout(() => t.classList.remove("show"), 3000);
  }

  function staleYouTube(video) {
    if (video?.platform !== "youtube" || youtubeId() === video.id) return false;
    syncYouTube();
    showToast("视频已切换，请重新选择画质");
    return true;
  }

  function triggerBrowserDownload(stream, video) {
    if (staleYouTube(video)) return;
    if (stream.isBatch && Array.isArray(stream.urls) && stream.urls.length) {
      const base = safeFilename(video.title);
      showToast(`⏳ 正在批量下载全部 ${stream.urls.length} 张原图...`);
      stream.urls.forEach((it, idx) => {
        const fn = `${base}_P${idx + 1}.${it.ext || "jpg"}`;
        setTimeout(() => {
          if (typeof GM_download === "function") {
            GM_download({ url: it.url, name: fn });
          } else {
            const a = document.createElement("a");
            a.href = it.url; a.download = fn; a.target = "_blank";
            document.body.appendChild(a); a.click(); a.remove();
          }
        }, idx * 180);
      });
      return;
    }
    const filename = `${safeFilename(video.title)}_${stream.shortLabel || "HD"}.${stream.ext || "mp4"}`;
    showToast("⏳ 正在拉起浏览器下载...");
    if (typeof GM_download === "function") {
      GM_download({
        url: stream.url,
        name: filename,
        onload: () => showToast("✓ 下载完成：" + filename),
        onerror: () => {
          if (video.platform !== "youtube") return window.open(stream.url, "_blank");
          if (currentVideo?.id !== video.id) return;
          if (desktopOnline) sendToDesktop(stream, video);
          else showToast("此直链不可用，请启动桌面端后选择桌面端下载");
        }
      });
    } else {
      const a = document.createElement("a");
      a.href = stream.url;
      a.download = filename;
      a.target = "_blank";
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
  }

  function sendToDesktop(stream, video) {
    if (staleYouTube(video)) return;
    const val = stream.isBatch ? "img:all" : (stream.isImage ? "img:1" : `v:${stream.height || 1080}`);
    const payload = JSON.stringify({
      url: video.url || location.href,
      title: video.title,
      thumbnail: video.thumbnail,
      uploader: video.uploader,
      value: val,
      label: stream.shortLabel || stream.label,
      direct_url: stream.isBatch || video.platform === "youtube" ? "" : (stream.url || ""),
      dash_video_url: stream.dash_video_url || "",
      dash_audio_url: stream.dash_audio_url || ""
    });
    if (typeof GM_xmlhttpRequest === "function") {
      GM_xmlhttpRequest({
        method: "POST",
        url: `${LOCAL_BRIDGE}/api/add_task`,
        headers: { "Content-Type": "application/json" },
        data: payload,
        onload: r => {
          try {
            const result = JSON.parse(r.responseText);
            showToast(result.ok ? "✓ 已发送到桌面端下载队列" : result.error || "提交失败");
          } catch { showToast("桌面端响应异常，请检查下载队列"); }
        },
        onerror: () => showToast("桌面端未启动，请先打开 WZDownloader.exe")
      });
    } else {
      fetch(`${LOCAL_BRIDGE}/api/add_task`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: payload
      }).then(() => showToast("✓ 已发送至桌面端 WZ下载器 下载！"));
    }
  }

  function checkDesktopBridge() {
    if (typeof GM_xmlhttpRequest === "function") {
      GM_xmlhttpRequest({
        method: "GET",
        url: `${LOCAL_BRIDGE}/api/ping`,
        timeout: 1500,
        onload: (r) => {
          desktopOnline = r.status === 200;
          if (panelOpen) renderWidget();
        },
        onerror: () => { desktopOnline = false; }
      });
    }
  }

  function renderWidget() {
    ensureWidget();
    if (!shadowRoot) return;
    const wrap = shadowRoot.getElementById("wrap");
    const panel = shadowRoot.getElementById("panel");
    const badge = shadowRoot.getElementById("badge");
    const pTitle = shadowRoot.getElementById("pTitle");
    const pSub = shadowRoot.getElementById("pSub");
    const qList = shadowRoot.getElementById("qList");

    if (!currentVideo || !currentVideo.streams || !currentVideo.streams.length) {
      wrap.classList.remove("show");
      return;
    }
    wrap.classList.add("show");
    badge.textContent = currentVideo.streams[0].shortLabel || "HD";
    pTitle.textContent = currentVideo.title || document.title;
    pSub.textContent = `${currentVideo.uploader ? "@" + currentVideo.uploader + " · " : ""}共 ${currentVideo.streams.length} 种无水印画质`;
    panel.classList.toggle("open", panelOpen);

    qList.replaceChildren();
    currentVideo.streams.forEach((st) => {
      const btn = document.createElement("button");
      btn.className = "q-btn";
      addNode(btn, "span", "", "", st.label);
      addNode(btn, "span", "q-tag", "", st.desktopOnly ? "桌面端下载" : "直接下载 ↓");
      btn.addEventListener("click", () => st.desktopOnly ? sendToDesktop(st, currentVideo) : triggerBrowserDownload(st, currentVideo));
      qList.appendChild(btn);
    });

    if (desktopOnline) {
      const dbtn = document.createElement("button");
      dbtn.className = "q-btn desk";
      addNode(dbtn, "span", "", "", "发送到桌面端下载（支持4K混流/音频转码）");
      addNode(dbtn, "span", "q-tag", "", "桌面端 ⚡").style.color = "#6ee7b7";
      dbtn.addEventListener("click", () => sendToDesktop(currentVideo.streams[0], currentVideo));
      qList.appendChild(dbtn);
    }
  }

  function setDetectedVideo(info) {
    if (!info || !info.streams || !info.streams.length) return;
    currentVideo = info;
    if (document.body) {
      renderWidget();
    } else {
      window.addEventListener("DOMContentLoaded", renderWidget, { once: true });
    }
  }
})();
