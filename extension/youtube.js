// Shared by the page hook and the extension popup. Never assume the first
// player belongs to the URL: Shorts preloads adjacent reels in the same tab.
(() => {
  function target(href) {
    let u;
    try { u = new URL(href); } catch { return null; }
    if (!/^https?:$/.test(u.protocol) || !/(^|\.)youtube\.com$/i.test(u.hostname)) return null;
    const shorts = u.pathname.match(/^\/shorts\/([a-zA-Z0-9_-]{11})\/?$/);
    const id = shorts ? shorts[1] : u.pathname === "/watch" && u.searchParams.get("v");
    if (!id || !/^[a-zA-Z0-9_-]{11}$/.test(id)) return null;
    const url = "https://www.youtube.com/watch?v=" + id;
    const playlist = new URL(url);
    if (u.searchParams.get("list")) {
      playlist.searchParams.set("list", u.searchParams.get("list"));
      if (u.searchParams.get("index")) playlist.searchParams.set("index", u.searchParams.get("index"));
    }
    return {videoId:id, isShort:!!shorts, url, pageUrl:playlist.href};
  }

  function fallback(video) {
    return {
      ...video, site: "YouTube", title: (video.isShort ? "YouTube Shorts · " : "YouTube · ") + video.videoId,
      thumbnail: "https://i.ytimg.com/vi/" + video.videoId + "/hqdefault.jpg",
      uploader: "", duration: 0, hasVideo: true, options: [], needsYouTubeParse: true
    };
  }

  function formats(data, names) {
    const options = new Map();
    function add(f, progressive) {
      const h = Number(f?.height), w = Number(f?.width) || h;
      const side = Math.min(w, h);
      if (!Number.isSafeInteger(side) || side <= 0 || !Number.isSafeInteger(Math.max(w, h))) return;
      const url = progressive && /^https?:\/\//i.test(f.url) ? f.url : "";
      const prev = options.get(side);
      if (prev && (prev.url || !url)) return;
      const dims = f.width ? w + "×" + h : h + "p";
      const fps = Number(f.fps) > 0 ? " · " + Number(f.fps) + "fps" : "";
      options.set(side, {
        value: "v:" + side, label: names[side] || side + "P",
        sub: dims + fps + (url ? " · 直链" : " · 桌面端下载"),
        size: url ? Number(f.contentLength) || 0 : 0, url, desktopOnly: !url,
        ext: url && f.mimeType?.startsWith("video/webm") ? "webm" : "mp4", kind: "video"
      });
    }
    for (const f of data?.formats || []) add(f, true);
    for (const f of data?.adaptiveFormats || []) add(f, false);
    return Array.from(options.keys()).sort((a,b) => b-a).map(side => options.get(side));
  }

  function scan(video, names) {
    const result = fallback(video);
    const id = video.videoId;
    const main = document.getElementById(video.isShort ? "shorts-player" : "movie_player");
    const players = new Set([main, ...document.querySelectorAll(
      "#shorts-player, #movie_player, .html5-video-player, ytd-player"
    )]);
    function accept(pr) {
      const vd = pr?.videoDetails;
      if (vd?.videoId !== id) return false;
      result.title = vd.title || result.title;
      result.uploader = vd.author || result.uploader;
      result.thumbnail = vd.thumbnail?.thumbnails?.at(-1)?.url || result.thumbnail;
      result.duration = Number(vd.lengthSeconds) || 0;
      result.options = formats(pr.streamingData, names);
      result.needsYouTubeParse = !result.options.length;
      return !result.needsYouTubeParse;
    }
    for (const player of players) {
      try {
        if (accept(player?.getPlayerResponse?.())) return result;
      } catch { /* player may be detaching during navigation */ }
    }
    try { accept(window.ytInitialPlayerResponse); } catch {}
    return result;
  }

  // Called only in an open popup. A URL returned by the player can still
  // reject browser downloads. Read at most the start of the response.
  async function canDownload(url) {
    try {
      const u = new URL(url);
      if (u.protocol !== "https:" || !/(^|\.)googlevideo\.com$/i.test(u.hostname) ||
          u.pathname !== "/videoplayback" || u.port || u.username || u.password) return false;
      const response = await fetch(u, {
        headers: { Range: "bytes=0-0" }, signal: AbortSignal.timeout(2500),
        cache: "no-store", credentials: "omit", redirect: "error"
      });
      response.body?.cancel().catch(() => {});
      return response.ok && /^video\//i.test(response.headers.get("content-type") || "");
    } catch { return false; }
  }

  globalThis.__wzYouTube = { target, fallback, scan, canDownload };
})();
