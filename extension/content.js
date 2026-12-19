// 隔离环境 Content Script：仅负责在页面 MAIN world 与插件后台/Popup 之间实时同步当前播放的视频与原图（无任何页面悬浮窗）
(function () {
  if (window.__vd_content_ver === 7) return;
  window.__vd_content_ver = 7;

  window.addEventListener("click", event => {
    if (!event.isTrusted || !event.altKey) return;
    const link = event.target?.closest?.("a[href]");
    chrome.runtime.sendMessage({type:"WZ_ALT_BYPASS", url:link?.href || ""}).catch(()=>{});
  }, true);
  function removeLegacyFab() {
    try {
      const oldFab = document.getElementById("__vd_ext_fab_host");
      if (oldFab) oldFab.remove();
      const oldUs = document.getElementById("__vd_userscript_widget__");
      if (oldUs) oldUs.remove();
    } catch (e) {}
  }
  removeLegacyFab();

  let currentVideo = null;
  let currentVideoPageUrl = location.href;
  let pendingCallbacks = [];

  function flushCallbacks(data) {
    if (!pendingCallbacks.length) return;
    const cbs = pendingCallbacks.splice(0, pendingCallbacks.length);
    for (const cb of cbs) {
      try { cb({ ok: !!data, data: data || null }); } catch (e) {}
    }
  }

  window.addEventListener("message", function (ev) {
    if (ev.source !== window || !ev.data?.__vd_ext) return;
    const yt = window.__wzYouTube.target(location.href);
    const payload = ev.data.payload;
    if (payload && (yt || payload.site === "YouTube") &&
        (!yt || payload.videoId !== yt.videoId || payload.url !== yt.url)) return;
    removeLegacyFab();
    if (ev.data.type === "VD_VIDEO_DETECTED" && ev.data.payload) {
      currentVideo = ev.data.payload;
      currentVideoPageUrl = location.href;
      try {
        chrome.runtime.sendMessage({ type: "VD_CACHE_VIDEO", payload: currentVideo });
      } catch (e) {}
      flushCallbacks(currentVideo);
    } else if (ev.data.type === "VD_SCAN_DONE") {
      if (ev.data.payload) {
        currentVideo = ev.data.payload;
        currentVideoPageUrl = location.href;
      }
      flushCallbacks(ev.data.payload || (currentVideoPageUrl === location.href ? currentVideo : null));
    }
  });

  chrome.runtime.onMessage.addListener(function (msg, sender, sendResponse) {
    if (msg && (msg.type === "VD_GET_PAGE_VIDEO" || msg.type === "VD_FORCE_RESCAN")) {
      removeLegacyFab();
      // 如果页面 URL 已经发生 SPA 跳转（例如从首页跳到了 /stories/ 快拍），立即清空旧页面的过期缓存
      if (location.href !== currentVideoPageUrl) {
        currentVideo = null;
        currentVideoPageUrl = location.href;
      }
      let replied = false;
      const done = (res) => {
        if (replied) return;
        replied = true;
        sendResponse(res);
      };
      pendingCallbacks.push(done);
      window.postMessage({ __vd_ext: true, type: "VD_REQUEST_SCAN" }, "*");
      setTimeout(() => {
        const idx = pendingCallbacks.indexOf(done);
        if (idx !== -1) pendingCallbacks.splice(idx, 1);
        const data = currentVideoPageUrl === location.href ? currentVideo : null;
        done({ ok: !!data, data });
      }, 2200);
      return true;
    }
  });
})();
