// 运行在页面 MAIN world，实时捕获当前正在播放/浏览的 抖音 / X(Twitter) / Instagram / B站 / YouTube / 网页视频与原图（无页面悬浮窗）
(function () {
  try {
    const oldFab = document.getElementById("__vd_ext_fab_host");
    if (oldFab) oldFab.remove();
    const oldUs = document.getElementById("__vd_userscript_widget__");
    if (oldUs) oldUs.remove();
  } catch (e) {}

  if (window.__vd_hook_ver === 7) {
    if (typeof window.__vd_force_scan === "function") window.__vd_force_scan();
    return;
  }
  window.__vd_hook_ver = 7;

  const RES_NAMES = {
    4320: "8K", 2160: "4K", 1440: "2K", 1080: "1080P",
    720: "720P", 640: "640P", 576: "576P", 540: "540P", 480: "480P", 360: "360P", 240: "240P"
  };

  let lastPayload = null;
  let lastEmitKey = "";

  // 抖音视频全量缓存
  const douyinById = new Map();
  const douyinByToken = new Map();
  const douyinOrder = [];

  // X (Twitter) 推文全量缓存
  const xTweetById = new Map();

  // Instagram 贴文/Reels/Stories 全量缓存：code/pk -> parsedPayload
  const igByCode = new Map();
  const igByPk = new Map();
  const igStoriesByUser = new Map(); // username -> Map(pk -> payload)
  const igFetchingCodes = new Set();

  function emit(payload, force) {
    if (!payload || (!payload.options?.length && !payload.needsXSyndication && !payload.needsIgBackend)) return;
    const firstUrl = (payload.options && payload.options[0] && payload.options[0].url) || "";
    const key = `${payload.site || ""}|${payload.igCode || payload.igPk || payload.tweetId || payload.awemeId || payload.bvid || payload.videoId || payload.url}|${payload.hasVideo ? 1 : 0}|${payload.options ? payload.options.length : 0}|${firstUrl}`;
    lastPayload = payload;
    if (!force && key === lastEmitKey) return;
    lastEmitKey = key;
    window.postMessage({ __vd_ext: true, type: "VD_VIDEO_DETECTED", payload }, "*");
  }

  function normUrl(u) {
    if (!u || typeof u !== "string") return "";
    if (u.startsWith("//")) return "https:" + u;
    return u;
  }

  function extractUrlToken(u) {
    if (!u || typeof u !== "string") return "";
    try {
      const parsed = new URL(normUrl(u), location.origin);
      const vid = parsed.searchParams.get("video_id");
      if (vid) return vid;
      const parts = parsed.pathname.split("/").filter(Boolean);
      return parts.slice(-2).join("/");
    } catch (e) {
      return "";
    }
  }

  function extractUrlsFromAddr(pa, playApi) {
    const out = [];
    if (typeof playApi === "string" && playApi) out.push(normUrl(playApi));
    if (!pa) return out.filter(Boolean);
    if (Array.isArray(pa)) {
      for (const it of pa) {
        if (typeof it === "string") out.push(normUrl(it));
        else if (it && typeof it.src === "string") out.push(normUrl(it.src));
        else if (it && typeof it.url === "string") out.push(normUrl(it.url));
      }
    } else if (typeof pa === "object") {
      const list = pa.url_list || pa.urlList || pa.urls || [];
      if (Array.isArray(list)) {
        for (const it of list) {
          if (typeof it === "string") out.push(normUrl(it));
          else if (it && typeof it.src === "string") out.push(normUrl(it.src));
        }
      }
      if (typeof pa.src === "string") out.push(normUrl(pa.src));
    }
    return out.filter(u => /^https?:\/\//i.test(u) && !u.includes("uuu_265.mp4"));
  }

  // ==================== 1. 抖音无水印详情构建与激活卡片检测 ====================
  function buildDouyinPayload(ad) {
    if (!ad || !ad.video) return null;
    const awemeId = String(ad.aweme_id || ad.awemeId || "");
    const vid = ad.video;
    const best = {};
    const allTokens = new Set();

    if (vid.play_addr && vid.play_addr.uri) allTokens.add(String(vid.play_addr.uri));
    if (vid.playAddrUri) allTokens.add(String(vid.playAddrUri));
    if (vid.vid) allTokens.add(String(vid.vid));

    const bitRates = vid.bit_rate || vid.bitRateList || [];
    for (const b of bitRates) {
      if (!b) continue;
      const pa = b.play_addr || b.playAddr;
      if (pa && pa.uri) allTokens.add(String(pa.uri));
      if (b.uri) allTokens.add(String(b.uri));
      const urls = extractUrlsFromAddr(pa, b.playApi);
      for (const u of urls) {
        const tk = extractUrlToken(u);
        if (tk) allTokens.add(tk);
      }
      if (String(b.format || "").toLowerCase() === "dash") continue;
      const w = +(b.width || (pa && pa.width) || vid.width || 0);
      const h = +(b.height || (pa && pa.height) || vid.height || 0);
      if (!urls.length || !w || !h) continue;
      const short = Math.min(w, h);
      const size = +(b.dataSize || b.data_size || (pa && (pa.data_size || pa.dataSize)) || 0);
      const fps = +(b.FPS || b.fps || 30);
      const h264 = (b.is_h265 || b.isH265 || b.is_bytevc1 || b.isBytevc1) ? 0 : 1;
      const cur = best[short];
      if (!cur || h264 > cur.h264 || (h264 === cur.h264 && size > cur.size)) {
        best[short] = { size, fps, url: urls[0], urls, w, h, h264 };
      }
    }

    for (const pa of [vid.play_addr_h264, vid.play_addr, vid.playAddr, vid.download_addr]) {
      const urls = extractUrlsFromAddr(pa, vid.playApi);
      for (const u of urls) {
        const tk = extractUrlToken(u);
        if (tk) allTokens.add(tk);
      }
    }

    if (!Object.keys(best).length) {
      const urls = extractUrlsFromAddr(vid.play_addr_h264 || vid.play_addr || vid.playAddr, vid.playApi);
      if (urls.length) {
        const w = +(vid.width || 1080), h = +(vid.height || 1920);
        const short = Math.min(w, h);
        best[short] = { size: +(vid.dataSize || 0), fps: 30, url: urls[0], urls, w, h, h264: 1 };
      }
    }

    const shorts = Object.keys(best).map(Number).sort((a, b) => b - a);
    if (!shorts.length) return null;

    const options = shorts.map(s => {
      const it = best[s];
      const label = RES_NAMES[s] || (s + "P");
      return {
        value: "v:" + s,
        label,
        sub: `${it.w}×${it.h} · ${it.fps}fps`,
        size: it.size,
        url: it.url,
        fallback_urls: it.urls,
        ext: "mp4",
        kind: "video"
      };
    });

    const coverList = (vid.cover && (vid.cover.url_list || vid.cover.urlList))
      || (vid.origin_cover && (vid.origin_cover.url_list || vid.origin_cover.urlList))
      || vid.coverUrlList || [];
    let thumb = (Array.isArray(coverList) ? coverList[0] : (typeof vid.cover === "string" ? vid.cover : "")) || "";
    thumb = normUrl(thumb).replace(/^http:\/\//i, "https://");

    const authorObj = ad.author || ad.authorInfo || {};
    const payload = {
      site: "Douyin",
      awemeId,
      url: awemeId ? `https://www.douyin.com/video/${awemeId}` : location.href,
      title: (ad.desc || "").trim() || document.title || ("抖音视频_" + awemeId),
      uploader: authorObj.nickname || "",
      thumbnail: thumb,
      duration: vid.duration > 1000 ? Math.round(vid.duration / 1000) : (vid.duration || 0),
      options
    };

    if (awemeId) {
      douyinById.set(awemeId, payload);
      if (!douyinOrder.includes(awemeId)) douyinOrder.push(awemeId);
      for (const tk of allTokens) {
        if (tk && tk.length >= 6) douyinByToken.set(tk, awemeId);
      }
    }
    return payload;
  }

  function extractAwemeFromReactFiber(domEl) {
    if (!domEl) return null;
    const candidates = [domEl, ...Array.from(domEl.querySelectorAll("*")).slice(0, 40)];
    for (const el of candidates) {
      const key = Object.keys(el).find(k => k.startsWith("__reactFiber$") || k.startsWith("__reactProps$"));
      if (!key) continue;
      let curr = el[key];
      let steps = 0;
      while (curr && steps < 25) {
        steps++;
        const props = curr.memoizedProps || curr.pendingProps || curr;
        if (props && typeof props === "object") {
          const aweme = props.awemeInfo || props.aweme || props.videoData || props.item || (props.data && props.data.awemeInfo);
          if (aweme && (aweme.awemeId || aweme.aweme_id) && aweme.video) {
            const built = buildDouyinPayload(aweme);
            if (built) return built;
          }
          if ((props.awemeId || props.aweme_id) && props.video) {
            const built = buildDouyinPayload(props);
            if (built) return built;
          }
        }
        curr = curr.return;
      }
    }
    return null;
  }

  function collectAwemesFromJson(obj, depth = 0) {
    if (!obj || typeof obj !== "object" || depth > 5) return;
    if ((obj.aweme_id || obj.awemeId) && obj.video) {
      buildDouyinPayload(obj);
      return;
    }
    if (obj.aweme_detail && obj.aweme_detail.video) buildDouyinPayload(obj.aweme_detail);
    if (obj.aweme_info && obj.aweme_info.video) buildDouyinPayload(obj.aweme_info);
    if (obj.awemeInfo && obj.awemeInfo.video) buildDouyinPayload(obj.awemeInfo);
    for (const k of ["aweme_list", "data", "cards", "aweme_mix_info", "awemeList", "list"]) {
      if (Array.isArray(obj[k])) {
        for (const it of obj[k]) collectAwemesFromJson(it, depth + 1);
      }
    }
  }

  function detectActiveDouyinVideo() {
    if (!location.hostname.includes("douyin.com")) return null;
    const pathMatch = location.pathname.match(/\/(?:video|note)\/(\d{15,22})/);
    const modalId = new URLSearchParams(location.search).get("modal_id");
    const explicitId = (modalId && /^\d{15,22}$/.test(modalId)) ? modalId : (pathMatch ? pathMatch[1] : null);
    if (explicitId && douyinById.has(explicitId)) return douyinById.get(explicitId);

    const activeSlides = Array.from(document.querySelectorAll('[data-e2e="feed-active-video"]'));
    const activeSlide = activeSlides[activeSlides.length - 1] || null;
    if (activeSlide) {
      const fiberPayload = extractAwemeFromReactFiber(activeSlide);
      if (fiberPayload) return fiberPayload;

      const idAttr = activeSlide.getAttribute("data-e2e-aweme-id")
        || activeSlide.getAttribute("data-aweme-id")
        || (activeSlide.querySelector("[data-e2e-aweme-id]") && activeSlide.querySelector("[data-e2e-aweme-id]").getAttribute("data-e2e-aweme-id"));
      if (idAttr && douyinById.has(idAttr)) return douyinById.get(idAttr);

      const activeVid = activeSlide.querySelector("video");
      if (activeVid) {
        const matched = matchVideoElementToDouyin(activeVid);
        if (matched) return matched;
      }

      const descEl = activeSlide.querySelector('[data-e2e="video-desc"]');
      const authorEl = activeSlide.querySelector('[data-e2e="feed-video-nickname"]');
      const descTxt = descEl ? (descEl.innerText || "").trim().slice(0, 20) : "";
      const authorTxt = authorEl ? (authorEl.innerText || "").replace(/^@/, "").trim() : "";
      if (descTxt || authorTxt) {
        for (const [, item] of douyinById) {
          if (descTxt && item.title && item.title.includes(descTxt)) return item;
          if (authorTxt && item.uploader === authorTxt && (!descTxt || item.title.includes(descTxt.slice(0, 8)))) return item;
        }
      }
    }

    const bestVid = findPrimaryVideoElement();
    if (bestVid) {
      const vidFiber = extractAwemeFromReactFiber(bestVid.parentElement || bestVid);
      if (vidFiber) return vidFiber;
      const matched = matchVideoElementToDouyin(bestVid);
      if (matched) return matched;
      const fallback = buildVideoElementFallback(bestVid, explicitId);
      if (fallback) return fallback;
    }

    if (explicitId && douyinById.has(explicitId)) return douyinById.get(explicitId);
    if (douyinOrder.length) return douyinById.get(douyinOrder[douyinOrder.length - 1]);
    return null;
  }

  function matchVideoElementToDouyin(videoEl) {
    if (!videoEl) return null;
    const urls = [
      videoEl.currentSrc,
      videoEl.src,
      ...Array.from(videoEl.querySelectorAll("source")).map(s => s.src)
    ].filter(Boolean);
    for (const u of urls) {
      const tk = extractUrlToken(u);
      if (tk && douyinByToken.has(tk)) {
        const aid = douyinByToken.get(tk);
        if (douyinById.has(aid)) return douyinById.get(aid);
      }
      for (const [, item] of douyinById) {
        if (item.options.some(o => o.url && tk && o.url.includes(tk))) return item;
      }
    }
    return null;
  }

  // ==================== 2. X (Twitter) 推文视频与高清原图嗅探 ====================
  function toOrigTwimgUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== "string") return null;
    try {
      const u = new URL(rawUrl, location.origin);
      if (!u.hostname.includes("twimg.com")) return null;
      let fmt = u.searchParams.get("format") || "";
      const pathMatch = u.pathname.match(/\/media\/([A-Za-z0-9_-]+)(?:\.([a-zA-Z0-9]+))?/);
      if (pathMatch) {
        const id = pathMatch[1];
        if (!fmt && pathMatch[2]) fmt = pathMatch[2].toLowerCase();
        if (!fmt || fmt === "orig") fmt = "jpg";
        return {
          id,
          ext: fmt === "jpeg" ? "jpg" : fmt,
          url: `https://pbs.twimg.com/media/${id}?format=${fmt}&name=orig`,
          thumb: `https://pbs.twimg.com/media/${id}?format=${fmt}&name=small`
        };
      }
      return { id: "", ext: "jpg", url: rawUrl, thumb: rawUrl };
    } catch (e) {
      return null;
    }
  }

  function buildXOptionsFromMediaList(mediaList) {
    const videoOptions = [];
    const photoItems = [];
    let thumb = "";
    let duration = 0;

    for (const m of (mediaList || [])) {
      if (!m || typeof m !== "object") continue;
      const mThumb = m.media_url_https || m.media_url || "";
      if (mThumb && !thumb) thumb = mThumb;

      const vInfo = m.video_info || m.videoInfo;
      if (vInfo && Array.isArray(vInfo.variants)) {
        const durMs = +(vInfo.duration_millis || vInfo.durationMillis || 0);
        if (durMs > 0) duration = Math.round(durMs / 1000);
        const mp4s = vInfo.variants.filter(v => v && v.url && String(v.content_type || v.contentType || "").includes("mp4"));
        mp4s.sort((a, b) => (+(b.bitrate || 0)) - (+(a.bitrate || 0)));

        const seenRes = new Set();
        for (const v of mp4s) {
          const rm = v.url.match(/\/(\d{2,4})x(\d{2,4})\//);
          const w = rm ? +rm[1] : +(m.original_info?.width || 0);
          const h = rm ? +rm[2] : +(m.original_info?.height || 0);
          const shortSide = (w && h) ? Math.min(w, h) : 0;
          const br = +(v.bitrate || 0);
          const dedupKey = shortSide || br || v.url;
          if (seenRes.has(dedupKey)) continue;
          seenRes.add(dedupKey);

          const label = shortSide ? (RES_NAMES[shortSide] || `${shortSide}P`) : (m.type === "animated_gif" ? "GIF 视频" : "高清 MP4");
          const estSize = (br && durMs) ? Math.round((br / 8) * (durMs / 1000)) : 0;
          const dimTxt = (w && h) ? `${w}×${h}` : "MP4 直链";
          const brTxt = br ? ` · ${Math.round(br / 1000)}kbps` : "";
          videoOptions.push({
            value: `v:${shortSide || br || 720}`,
            label: `🎬 ${label}`,
            sub: `${dimTxt}${brTxt}`,
            size: estSize,
            url: v.url,
            ext: "mp4",
            kind: "video"
          });
        }
      } else if (m.type === "photo" || (mThumb && mThumb.includes("/media/"))) {
        const orig = toOrigTwimgUrl(mThumb);
        if (orig) {
          const w = +(m.original_info?.width || m.sizes?.large?.w || 0);
          const h = +(m.original_info?.height || m.sizes?.large?.h || 0);
          photoItems.push({ ...orig, w, h });
        }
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

    return { options, thumb, duration, hasVideo: videoOptions.length > 0 };
  }

  function parseXTweetObject(tweetObj) {
    if (!tweetObj || typeof tweetObj !== "object") return null;
    const raw = tweetObj.tweet || tweetObj;
    const legacy = raw.legacy || raw;
    const tweetId = String(raw.rest_id || legacy.id_str || raw.id_str || "");
    if (!tweetId || !/^\d{10,25}$/.test(tweetId)) return null;

    const mediaList = (legacy.extended_entities && legacy.extended_entities.media)
      || (legacy.entities && legacy.entities.media)
      || raw.mediaDetails
      || [];
    if (!Array.isArray(mediaList) || !mediaList.length) return null;

    const { options, thumb, duration, hasVideo } = buildXOptionsFromMediaList(mediaList);
    if (!options.length) return null;

    const userLegacy = (raw.core && raw.core.user_results && raw.core.user_results.result && raw.core.user_results.result.legacy)
      || raw.user
      || legacy.user
      || {};
    const screenName = userLegacy.screen_name || (raw.core?.user_results?.result?.core?.screen_name) || "";
    const rawText = (legacy.full_text || legacy.text || raw.text || "").replace(/https?:\/\/t\.co\/\S+/g, "").trim();

    const payload = {
      site: "X (Twitter)",
      tweetId,
      hasVideo,
      url: screenName ? `https://x.com/${screenName}/status/${tweetId}` : `https://x.com/i/status/${tweetId}`,
      title: rawText || `X_${screenName || "tweet"}_${tweetId}`,
      uploader: screenName || userLegacy.name || "",
      thumbnail: thumb,
      duration,
      options
    };
    xTweetById.set(tweetId, payload);
    return payload;
  }

  function collectXTweetsFromJson(obj, depth = 0, seen = new Set()) {
    if (!obj || typeof obj !== "object" || depth > 14 || seen.has(obj)) return;
    seen.add(obj);
    if ((obj.rest_id || obj.id_str) && (obj.legacy || obj.mediaDetails || obj.extended_entities)) {
      parseXTweetObject(obj);
    }
    if (Array.isArray(obj)) {
      for (const it of obj) collectXTweetsFromJson(it, depth + 1, seen);
      return;
    }
    for (const k of Object.keys(obj)) {
      const val = obj[k];
      if (val && typeof val === "object") {
        collectXTweetsFromJson(val, depth + 1, seen);
      }
    }
  }

  function extractXFromArticleFiber(articleEl) {
    if (!articleEl) return null;
    const nodes = [articleEl, ...Array.from(articleEl.querySelectorAll('[data-testid="videoPlayer"], [data-testid="tweetPhoto"], video, div')).slice(0, 60)];
    const foundMedia = [];
    let foundText = "";
    let foundUser = "";
    let foundId = "";

    const visited = new Set();
    function walkObj(o, depth) {
      if (!o || typeof o !== "object" || depth > 7 || visited.has(o)) return;
      visited.add(o);
      if ((o.rest_id || o.id_str) && (o.legacy || o.extended_entities || o.mediaDetails)) {
        const p = parseXTweetObject(o);
        if (p && p.options.length) {
          foundId = p.tweetId;
          foundText = p.title;
          foundUser = p.uploader;
          for (const m of (o.legacy?.extended_entities?.media || o.extended_entities?.media || o.mediaDetails || [])) {
            foundMedia.push(m);
          }
          return;
        }
      }
      if (o.video_info && Array.isArray(o.video_info.variants)) {
        foundMedia.push(o);
        return;
      }
      if (Array.isArray(o.variants) && o.variants.some(v => v && v.url && String(v.url).includes("twimg.com"))) {
        foundMedia.push({ type: "video", video_info: { variants: o.variants, duration_millis: o.duration_millis || o.durationMillis || 0 } });
        return;
      }
      if (Array.isArray(o.extended_entities?.media)) {
        for (const m of o.extended_entities.media) foundMedia.push(m);
      }
      if (typeof o.full_text === "string" && !foundText) foundText = o.full_text;
      if (typeof o.screen_name === "string" && !foundUser) foundUser = o.screen_name;

      for (const k of Object.keys(o)) {
        if (k.startsWith("_") || k === "children" || k === "stateNode" || k === "return" || k === "sibling" || k === "child") continue;
        const v = o[k];
        if (v && typeof v === "object") walkObj(v, depth + 1);
      }
    }

    for (const el of nodes) {
      const rKey = Object.keys(el).find(k => k.startsWith("__reactFiber$") || k.startsWith("__reactProps$"));
      if (!rKey) continue;
      let curr = el[rKey];
      let steps = 0;
      while (curr && steps < 20) {
        steps++;
        const props = curr.memoizedProps || curr.pendingProps || curr;
        if (props && typeof props === "object") walkObj(props, 0);
        if (foundMedia.length && foundId) break;
        curr = curr.return;
      }
      if (foundMedia.length && foundId) break;
    }

    if (foundMedia.length) {
      const { options, thumb, duration, hasVideo } = buildXOptionsFromMediaList(foundMedia);
      if (options.length) {
        return {
          site: "X (Twitter)",
          tweetId: foundId,
          hasVideo,
          url: foundId ? `https://x.com/${foundUser || "i"}/status/${foundId}` : location.href,
          title: (foundText || "").replace(/https?:\/\/t\.co\/\S+/g, "").trim(),
          uploader: foundUser,
          thumbnail: thumb,
          duration,
          options
        };
      }
    }
    return null;
  }

  function detectActiveXTweet() {
    const host = location.hostname;
    if (host !== "x.com" && !host.endsWith(".x.com") && !host.includes("twitter.com")) return null;

    const statusMatch = location.pathname.match(/\/([^/]+)\/status\/(\d{10,25})/);
    const urlUser = statusMatch ? statusMatch[1] : "";
    const urlTweetId = statusMatch ? statusMatch[2] : "";

    if (urlTweetId && xTweetById.has(urlTweetId)) return xTweetById.get(urlTweetId);

    const articles = Array.from(document.querySelectorAll('article[data-testid="tweet"]'));
    let targetArticle = null;

    if (urlTweetId && articles.length) {
      targetArticle = articles.find(a => {
        const links = Array.from(a.querySelectorAll('a[href*="/status/"]'));
        return links.some(l => l.getAttribute("href")?.includes(`/status/${urlTweetId}`));
      }) || articles[0];
    } else if (articles.length) {
      const vh = window.innerHeight || 800;
      let bestScore = -1e9;
      for (const a of articles) {
        const hasVid = !!a.querySelector('video, [data-testid="videoPlayer"], [data-testid="videoComponent"]');
        const hasImg = !!a.querySelector('[data-testid="tweetPhoto"] img, img[src*="pbs.twimg.com/media/"]');
        if (!hasVid && !hasImg) continue;
        const r = a.getBoundingClientRect();
        if (r.bottom < 40 || r.top > vh - 40) continue;
        const centerY = r.top + r.height / 2;
        let score = -Math.abs(centerY - vh / 2);
        const v = a.querySelector("video");
        if (v && !v.paused && v.readyState >= 2) score += 5000;
        if (score > bestScore) {
          bestScore = score;
          targetArticle = a;
        }
      }
    }

    let articleTweetId = urlTweetId;
    let articleUser = urlUser;
    let articleText = "";
    let hasDomVideo = false;
    let domThumb = "";
    const domPhotos = [];
    const seenPhotoIds = new Set();

    if (targetArticle) {
      if (!articleTweetId) {
        const timeLink = targetArticle.querySelector('a[href*="/status/"] time')?.closest("a")
          || targetArticle.querySelector('a[href*="/status/"]');
        const href = timeLink ? (timeLink.getAttribute("href") || "") : "";
        const m = href.match(/\/([^/]+)\/status\/(\d{10,25})/);
        if (m) {
          articleUser = m[1];
          articleTweetId = m[2];
        }
      }

      if (articleTweetId && xTweetById.has(articleTweetId)) return xTweetById.get(articleTweetId);

      const fiberResult = extractXFromArticleFiber(targetArticle);
      if (fiberResult && (fiberResult.hasVideo || !targetArticle.querySelector("video"))) {
        if (articleTweetId && !fiberResult.tweetId) fiberResult.tweetId = articleTweetId;
        if (fiberResult.tweetId) xTweetById.set(fiberResult.tweetId, fiberResult);
        return fiberResult;
      }

      const txtEl = targetArticle.querySelector('[data-testid="tweetText"]');
      articleText = txtEl ? (txtEl.innerText || "").replace(/\s+/g, " ").trim() : "";

      if (!articleUser) {
        const uEl = targetArticle.querySelector('[data-testid="User-Name"]');
        const uMatch = uEl ? (uEl.innerText || "").match(/@([A-Za-z0-9_]+)/) : null;
        if (uMatch) articleUser = uMatch[1];
      }

      const vidEl = targetArticle.querySelector("video");
      if (vidEl || targetArticle.querySelector('[data-testid="videoPlayer"], [data-testid="videoComponent"]')) {
        hasDomVideo = true;
        if (vidEl && vidEl.poster) domThumb = vidEl.poster;
      }

      const imgs = Array.from(targetArticle.querySelectorAll('[data-testid="tweetPhoto"] img, img[src*="pbs.twimg.com/media/"]'));
      for (const img of imgs) {
        const orig = toOrigTwimgUrl(img.src);
        if (orig && orig.id && !seenPhotoIds.has(orig.id)) {
          seenPhotoIds.add(orig.id);
          domPhotos.push({ ...orig, w: img.naturalWidth || 0, h: img.naturalHeight || 0 });
          if (!domThumb) domThumb = orig.thumb;
        }
      }
    }

    const modalImgs = Array.from(document.querySelectorAll('[aria-modal="true"] img[src*="pbs.twimg.com/media/"]'));
    for (const img of modalImgs) {
      const orig = toOrigTwimgUrl(img.src);
      if (orig && orig.id && !seenPhotoIds.has(orig.id)) {
        seenPhotoIds.add(orig.id);
        domPhotos.push({ ...orig, w: img.naturalWidth || 0, h: img.naturalHeight || 0 });
        if (!domThumb) domThumb = orig.thumb;
      }
    }

    const options = [];
    if (domPhotos.length > 1) {
      options.push({
        value: "img:all",
        label: `📸 全部原图 (${domPhotos.length}张)`,
        sub: `一键批量下载全部 ${domPhotos.length} 张无损原图`,
        size: 0,
        url: domPhotos[0].url,
        urls: domPhotos.map(p => ({ url: p.url, ext: p.ext })),
        ext: domPhotos[0].ext,
        kind: "image"
      });
    }
    domPhotos.forEach((p, idx) => {
      const dim = (p.w && p.h) ? `${p.w}×${p.h} · ` : "";
      options.push({
        value: `img:${idx + 1}`,
        label: domPhotos.length > 1 ? `🖼 原图 P${idx + 1}` : `🖼 原图最高画质`,
        sub: `${dim}${p.ext.toUpperCase()} 无损原图`,
        size: 0,
        url: p.url,
        ext: p.ext,
        kind: "image"
      });
    });

    if (articleTweetId || options.length || hasDomVideo) {
      return {
        site: "X (Twitter)",
        tweetId: articleTweetId,
        hasVideo: false,
        needsXSyndication: hasDomVideo || (!options.length && !!articleTweetId),
        url: articleTweetId ? `https://x.com/${articleUser || "i"}/status/${articleTweetId}` : location.href,
        title: articleText || document.title.replace(/\s*\/\s*X$/, "") || `X_${articleTweetId || "tweet"}`,
        uploader: articleUser,
        thumbnail: domThumb,
        duration: 0,
        options
      };
    }
    return null;
  }

  // ==================== 3. Instagram 贴文 / Reels 视频与多图无损原图嗅探 ====================
  function igShortcodeToMediaId(code) {
    if (!code || typeof code !== "string") return "";
    const alpha = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_";
    let id = 0n;
    for (const ch of code) {
      const idx = alpha.indexOf(ch);
      if (idx < 0) return "";
      id = id * 64n + BigInt(idx);
    }
    return id > 0n ? id.toString() : "";
  }

  function isIgVideoObject(m) {
    if (!m || typeof m !== "object") return false;
    if (m.media_type === 2 || m.is_video === true) return true;
    if (m.product_type === "clips" || m.product_type === "igtv") return true;
    if (typeof m.__typename === "string" && /Video|Clip/i.test(m.__typename)) return true;
    if (Array.isArray(m.video_versions) && m.video_versions.length > 0) return true;
    if (typeof m.video_url === "string" && m.video_url) return true;
    if (typeof m.video_dash_manifest === "string" && m.video_dash_manifest) return true;
    if (m.video_duration && +m.video_duration > 0) return true;
    if (m.clips_metadata && typeof m.clips_metadata === "object") return true;
    return false;
  }

  function parseIgVideoDim(v, node) {
    let w = +(v?.width || node?.original_width || node?.dimensions?.width || 0);
    let h = +(v?.height || node?.original_height || node?.dimensions?.height || 0);
    const vUrl = (v && typeof v === "object") ? v.url : (typeof v === "string" ? v : "");
    if ((!w || !h) && vUrl) {
      try {
        const u = new URL(vUrl);
        const efg = u.searchParams.get("efg");
        if (efg) {
          const dec = atob(efg.replace(/-/g, "+").replace(/_/g, "/"));
          const m = dec.match(/\.(\d{3,4})\./);
          if (m) {
            const short = +m[1];
            return { w: short, h: Math.round(short * 16 / 9), short };
          }
        }
      } catch (e) {}
    }
    const short = (w && h) ? Math.min(w, h) : (w || h || 720);
    return { w, h, short };
  }

  function pickBestIgImage(node) {
    if (!node || typeof node !== "object") return null;
    const cands = (node.image_versions2 && Array.isArray(node.image_versions2.candidates))
      ? node.image_versions2.candidates
      : (Array.isArray(node.display_resources) ? node.display_resources.map(r => ({ url: r.src, width: r.config_width, height: r.config_height })) : []);
    if (cands.length) {
      const sorted = [...cands].filter(c => c && c.url).sort((a, b) => ((b.width || 0) * (b.height || 0)) - ((a.width || 0) * (a.height || 0)));
      if (sorted[0]) {
        return { url: sorted[0].url, w: +(sorted[0].width || 0), h: +(sorted[0].height || 0) };
      }
    }
    if (typeof node.display_url === "string" && node.display_url) {
      return { url: node.display_url, w: +(node.dimensions?.width || node.original_width || 0), h: +(node.dimensions?.height || node.original_height || 0) };
    }
    return null;
  }

  function extractIgVideoOptions(node, slidePrefix = "") {
    if (!node || typeof node !== "object") return [];
    const out = [];
    const versions = Array.isArray(node.video_versions) ? [...node.video_versions] : [];
    const directCandidates = [
      node.video_url,
      node.playable_url_quality_hd,
      node.hd_src,
      node.playable_url,
      node.sd_src
    ].filter(u => typeof u === "string" && /^https?:\/\//i.test(u));

    for (const u of directCandidates) {
      if (!versions.some(v => v && v.url === u)) {
        versions.push({ url: u, width: node.original_width || node.dimensions?.width || 0, height: node.original_height || node.dimensions?.height || 0 });
      }
    }

    if (versions.length) {
      const seen = new Set();
      const sorted = versions.filter(v => v && v.url && /^https?:\/\//i.test(v.url)).sort((a, b) => {
        const da = parseIgVideoDim(a, node);
        const db = parseIgVideoDim(b, node);
        return (db.short || 0) - (da.short || 0);
      });
      for (const v of sorted) {
        const { w, h, short } = parseIgVideoDim(v, node);
        const key = `${slidePrefix}_${short}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const tag = RES_NAMES[short] || `${short}P`;
        out.push({
          value: `v:${slidePrefix ? slidePrefix + "_" : ""}${short}`,
          label: slidePrefix ? `🎬 视频 ${slidePrefix} (${tag})` : `🎬 ${tag}`,
          sub: (w && h) ? `${w}×${h} · MP4 音画合一` : "MP4 音画合一视频",
          size: 0,
          url: v.url,
          ext: "mp4",
          kind: "video"
        });
      }
    }
    return out;
  }

  function parseIgMediaObject(raw) {
    if (!raw || typeof raw !== "object") return null;
    const m = raw.media || raw.node || raw;
    let code = String(m.code || m.shortcode || "");
    let pk = String(m.pk || m.id || "").split("_")[0];
    if (pk && !/^\d{10,25}$/.test(pk)) pk = "";
    if (!code && !pk) return null;

    const prev = (code && igByCode.get(code)) || (pk && igByPk.get(pk)) || null;
    if (prev) {
      if (!code && prev.igCode) code = prev.igCode;
      if (!pk && prev.igPk) pk = prev.igPk;
    }

    const carousel = Array.isArray(m.carousel_media)
      ? m.carousel_media
      : (m.edge_sidecar_to_children && Array.isArray(m.edge_sidecar_to_children.edges)
        ? m.edge_sidecar_to_children.edges.map(e => e && e.node).filter(Boolean)
        : []);

    const options = [];
    const batchItems = [];
    let thumb = "";
    let hasVideo = false;
    const isVideoNode = isIgVideoObject(m);

    const coverImg = pickBestIgImage(m);
    if (coverImg) thumb = coverImg.url;

    if (carousel.length > 0) {
      carousel.forEach((slide, idx) => {
        const tag = `P${idx + 1}`;
        const vOpts = extractIgVideoOptions(slide, tag);
        const bestImg = pickBestIgImage(slide);
        if (bestImg && !thumb) thumb = bestImg.url;
        if (vOpts.length) {
          hasVideo = true;
          options.push(...vOpts);
          batchItems.push({ url: vOpts[0].url, ext: "mp4" });
        } else if (bestImg) {
          const dim = (bestImg.w && bestImg.h) ? `${bestImg.w}×${bestImg.h} · ` : "";
          options.push({
            value: `img:${idx + 1}`,
            label: `🖼 原图 ${tag}`,
            sub: `${dim}JPG 无损原图`,
            size: 0,
            url: bestImg.url,
            ext: "jpg",
            kind: "image"
          });
          batchItems.push({ url: bestImg.url, ext: "jpg" });
        }
      });

      if (batchItems.length > 1) {
        options.unshift({
          value: "img:all",
          label: `📦 一键下载全部 (${batchItems.length}项)`,
          sub: `批量下载该贴文全部 ${batchItems.length} 个视频/原图`,
          size: 0,
          url: batchItems[0].url,
          urls: batchItems,
          ext: batchItems[0].ext,
          kind: "image"
        });
      }
    } else {
      const vOpts = extractIgVideoOptions(m, "");
      if (vOpts.length) {
        hasVideo = true;
        options.push(...vOpts);
        if (coverImg) {
          options.push({
            value: "img:cover",
            label: "🖼 视频封面原图",
            sub: (coverImg.w && coverImg.h) ? `${coverImg.w}×${coverImg.h} · JPG 原图` : "JPG 高清封面",
            size: 0,
            url: coverImg.url,
            ext: "jpg",
            kind: "image"
          });
        }
      } else if (isVideoNode) {
        // 明确为视频/Reels 贴文，但当前 Relay 片段未包含 video_versions（切勿误标为“原图最高画质”）
        if (coverImg) {
          options.push({
            value: "img:cover",
            label: "🖼 视频封面原图",
            sub: (coverImg.w && coverImg.h) ? `${coverImg.w}×${coverImg.h} · JPG 封面` : "JPG 视频封面",
            size: 0,
            url: coverImg.url,
            ext: "jpg",
            kind: "image"
          });
        }
      } else if (coverImg) {
        const dim = (coverImg.w && coverImg.h) ? `${coverImg.w}×${coverImg.h} · ` : "";
        options.push({
          value: "img:1",
          label: "🖼 原图最高画质",
          sub: `${dim}JPG 无损原图`,
          size: 0,
          url: coverImg.url,
          ext: "jpg",
          kind: "image"
        });
      }
    }

    if (!options.length && !isVideoNode) return prev || null;

    const userObj = m.user || m.owner || {};
    const username = userObj.username || (prev && prev.uploader) || "";
    const captionText = (m.caption && typeof m.caption.text === "string" && m.caption.text)
      || (m.edge_media_to_caption?.edges?.[0]?.node?.text)
      || "";
    let cleanTitle = captionText.replace(/\s+/g, " ").trim().slice(0, 90);
    if (!cleanTitle && prev && prev.title && !prev.title.startsWith("Instagram_")) {
      cleanTitle = prev.title;
    }
    if (!cleanTitle) {
      cleanTitle = username ? `Instagram_@${username}_${code || pk}` : `Instagram_${code || pk}`;
    }

    // 检查是否为仅含缩略图的残缺 Relay 子片段（无 media_type、无 user、无 caption、无 video_versions）
    const isBareThumbnailFragment = !hasVideo && !carousel.length && !m.media_type && m.is_video === undefined && !userObj.username && !captionText;

    // 关键保护：如果缓存中已有完整数据（特别是已包含视频流或多图），绝不允许被残缺缩略图片段覆盖！
    if (prev) {
      if ((prev.hasVideo && !hasVideo) || (prev.options && prev.options.length > options.length && !hasVideo)) {
        if (cleanTitle && prev.title.startsWith("Instagram_")) prev.title = cleanTitle;
        if (username && !prev.uploader) prev.uploader = username;
        if (thumb && !prev.thumbnail) prev.thumbnail = thumb;
        if (code) igByCode.set(code, prev);
        if (pk) igByPk.set(pk, prev);
        return prev;
      }
    }

    const payload = {
      site: "Instagram",
      igCode: code,
      igPk: pk,
      hasVideo,
      isVideoNode: hasVideo || isVideoNode || Boolean(prev && prev.isVideoNode),
      needsIgBackend: (isVideoNode && !hasVideo) || isBareThumbnailFragment,
      url: code ? `https://www.instagram.com/p/${code}/` : location.href,
      title: cleanTitle,
      uploader: username || userObj.full_name || "",
      thumbnail: thumb || (prev && prev.thumbnail) || "",
      duration: Math.round(+(m.video_duration || (prev && prev.duration) || 0)),
      options
    };

    if (code) igByCode.set(code, payload);
    if (pk) {
      igByPk.set(pk, payload);
      if (username && (m.product_type === "story" || (!code && pk))) {
        if (!igStoriesByUser.has(username)) igStoriesByUser.set(username, new Map());
        igStoriesByUser.get(username).set(pk, payload);
      }
    }
    return payload;
  }

  function collectIgFromJson(obj, depth = 0, seen = new Set()) {
    if (!obj || typeof obj !== "object" || depth > 14 || seen.has(obj)) return;
    seen.add(obj);

    // 针对 Instagram Stories 快拍列表结构：{ user: { username: "..." }, items: [ { pk: "...", image_versions2: ..., video_versions: ... } ] }
    if (Array.isArray(obj.items) && obj.user && typeof obj.user === "object") {
      for (const it of obj.items) {
        if (it && typeof it === "object") {
          if (!it.user && obj.user.username) it.user = obj.user;
          parseIgMediaObject(it);
        }
      }
    }

    if ((obj.code || obj.shortcode || obj.pk) && (obj.video_versions || obj.image_versions2 || obj.carousel_media || obj.video_url || obj.display_url || obj.edge_sidecar_to_children || obj.video_dash_manifest)) {
      parseIgMediaObject(obj);
    }
    if (Array.isArray(obj)) {
      for (const it of obj) collectIgFromJson(it, depth + 1, seen);
      return;
    }
    for (const k of Object.keys(obj)) {
      if (k.startsWith("_") || k === "children" || k === "stateNode" || k === "return" || k === "sibling" || k === "child") continue;
      const val = obj[k];
      if (val && typeof val === "object") {
        collectIgFromJson(val, depth + 1, seen);
      }
    }
  }

  function scanIgHtmlScripts(htmlText) {
    if (!htmlText || typeof htmlText !== "string") return;
    const re = /<script[^>]*type="application\/json"[^>]*>([\s\S]*?)<\/script>/gi;
    let m;
    while ((m = re.exec(htmlText)) !== null) {
      const txt = m[1] || "";
      if (txt.includes("video_versions") || txt.includes("image_versions2") || txt.includes("carousel_media") || txt.includes("video_url")) {
        try {
          collectIgFromJson(JSON.parse(txt));
        } catch (e) {}
      }
    }
  }

  // 扫描 Instagram 页面初始内嵌的 <script type="application/json"> 数据包
  let igScriptsScanned = false;
  function scanIgEmbeddedScripts() {
    if (igScriptsScanned || !location.hostname.includes("instagram.com")) return;
    igScriptsScanned = true;
    try {
      const scripts = document.querySelectorAll('script[type="application/json"]');
      for (const s of scripts) {
        const txt = s.textContent || "";
        if (txt.includes("video_versions") || txt.includes("image_versions2") || txt.includes("carousel_media") || txt.includes("video_url")) {
          try {
            collectIgFromJson(JSON.parse(txt));
          } catch (e) {}
        }
      }
    } catch (e) {}
  }

  // 通过 shortcode 调用 Instagram 同源接口或页面 JSON 获取完整高清视频与多图列表
  async function fetchIgByShortcodeApi(code, needVideo = false) {
    if (!code || igFetchingCodes.has(code)) return igByCode.get(code) || null;
    igFetchingCodes.add(code);
    try {
      const existing = igByCode.get(code);
      const mediaId = (existing && existing.igPk) || igShortcodeToMediaId(code);
      if (mediaId) {
        try {
          const r = await origFetch(`https://www.instagram.com/api/v1/media/${mediaId}/info/`, {
            credentials: "include",
            headers: {
              "X-IG-App-ID": "936619743392459",
              "X-Requested-With": "XMLHttpRequest"
            }
          });
          if (r.ok) {
            const json = await r.json();
            collectIgFromJson(json);
            const cur = igByCode.get(code);
            if (cur && (!needVideo || cur.hasVideo)) return cur;
          }
        } catch (e) {}
      }

      // 回退：请求同源贴文/Reel 页面 HTML，解析其内嵌的 Relay <script type="application/json">
      for (const path of [`/reel/${code}/`, `/p/${code}/`]) {
        try {
          const r = await origFetch(`https://www.instagram.com${path}`, {
            credentials: "include",
            headers: { "Accept": "text/html,application/xhtml+xml" }
          });
          if (r.ok) {
            const html = await r.text();
            scanIgHtmlScripts(html);
            const cur = igByCode.get(code);
            if (cur && (!needVideo || cur.hasVideo)) return cur;
          }
        } catch (e) {}
      }
    } catch (e) {}
    finally {
      igFetchingCodes.delete(code);
    }
    return igByCode.get(code) || null;
  }

  function extractIgFromDomFiber(rootEl, fallbackCode = "") {
    if (!rootEl) return null;
    const els = [
      ...Array.from(rootEl.querySelectorAll("video")),
      rootEl,
      ...Array.from(rootEl.querySelectorAll("img, a, div")).slice(0, 75)
    ];
    const visited = new Set();
    const synth = {
      code: fallbackCode,
      pk: "",
      video_versions: [],
      video_url: "",
      image_candidates: [],
      carousel_media: [],
      username: "",
      caption: "",
      is_video: false
    };

    function inspectProps(obj, depth = 0) {
      if (!obj || typeof obj !== "object" || depth > 8 || visited.has(obj)) return;
      visited.add(obj);

      if ((obj.code || obj.shortcode || obj.pk) && (obj.video_versions || obj.image_versions2 || obj.carousel_media || obj.video_url || obj.display_url || obj.edge_sidecar_to_children || obj.video_dash_manifest)) {
        parseIgMediaObject(obj);
      }

      if (!synth.code && typeof (obj.code || obj.shortcode) === "string" && /^[A-Za-z0-9_-]{6,20}$/.test(obj.code || obj.shortcode)) {
        synth.code = obj.code || obj.shortcode;
      }
      if (!synth.pk && (obj.pk || obj.media_id) && /^\d{10,25}/.test(String(obj.pk || obj.media_id))) {
        synth.pk = String(obj.pk || obj.media_id).split("_")[0];
      }
      if (Array.isArray(obj.video_versions) && obj.video_versions.length > synth.video_versions.length) {
        synth.video_versions = obj.video_versions;
        synth.is_video = true;
      }
      if (!synth.video_url) {
        const vu = obj.video_url || obj.playable_url_quality_hd || obj.hd_src || obj.playable_url || obj.videoUrl;
        if (typeof vu === "string" && /^https?:\/\//i.test(vu)) {
          synth.video_url = vu;
          synth.is_video = true;
        }
      }
      if (obj.video_dash_manifest || obj.is_video === true || obj.media_type === 2 || obj.product_type === "clips") {
        synth.is_video = true;
      }
      if (Array.isArray(obj.carousel_media) && obj.carousel_media.length > synth.carousel_media.length) {
        synth.carousel_media = obj.carousel_media;
      }
      if (obj.image_versions2 && Array.isArray(obj.image_versions2.candidates) && obj.image_versions2.candidates.length > synth.image_candidates.length) {
        synth.image_candidates = obj.image_versions2.candidates;
      }
      if (!synth.username && obj.user && typeof obj.user.username === "string") {
        synth.username = obj.user.username;
      }
      if (!synth.caption && obj.caption && typeof obj.caption.text === "string") {
        synth.caption = obj.caption.text;
      }

      if (Array.isArray(obj)) {
        for (const it of obj) inspectProps(it, depth + 1);
        return;
      }
      for (const k of Object.keys(obj)) {
        if (k.startsWith("_") || k === "children" || k === "stateNode" || k === "return" || k === "sibling" || k === "child") continue;
        const val = obj[k];
        if (val && typeof val === "object") inspectProps(val, depth + 1);
      }
    }

    for (const el of els) {
      const keys = Object.keys(el).filter(k => k.startsWith("__reactFiber$") || k.startsWith("__reactProps$"));
      for (const rKey of keys) {
        let curr = el[rKey];
        let steps = 0;
        while (curr && steps < 28) {
          steps++;
          const props = curr.memoizedProps || curr.pendingProps || curr;
          if (props && typeof props === "object") inspectProps(props, 0);
          curr = curr.return;
        }
      }
    }

    const finalCode = synth.code || fallbackCode;
    const finalPk = synth.pk;
    if ((finalCode || finalPk) && (synth.video_versions.length || synth.video_url || synth.carousel_media.length || synth.image_candidates.length)) {
      return parseIgMediaObject({
        code: finalCode,
        pk: finalPk,
        is_video: synth.is_video,
        media_type: synth.carousel_media.length ? 8 : (synth.is_video ? 2 : 1),
        video_versions: synth.video_versions,
        video_url: synth.video_url,
        carousel_media: synth.carousel_media.length ? synth.carousel_media : undefined,
        image_versions2: synth.image_candidates.length ? { candidates: synth.image_candidates } : undefined,
        user: synth.username ? { username: synth.username } : undefined,
        caption: synth.caption ? { text: synth.caption } : undefined
      });
    }
    if (finalCode && igByCode.has(finalCode)) return igByCode.get(finalCode);
    if (finalPk && igByPk.has(finalPk)) return igByPk.get(finalPk);
    return null;
  }

  function parseBestSrcsetUrl(imgEl) {
    if (!imgEl) return null;
    const srcset = imgEl.getAttribute("srcset") || "";
    if (srcset) {
      const parts = srcset.split(",").map(s => s.trim()).filter(Boolean);
      let bestUrl = "";
      let maxW = 0;
      for (const p of parts) {
        const [u, wStr] = p.split(/\s+/);
        const w = parseInt(wStr || "0", 10) || 0;
        if (u && w >= maxW) {
          maxW = w;
          bestUrl = u;
        }
      }
      if (bestUrl) return { url: bestUrl, w: maxW || imgEl.naturalWidth || 0, h: imgEl.naturalHeight || 0 };
    }
    const src = imgEl.currentSrc || imgEl.src || "";
    if (/^https?:\/\//i.test(src) && !src.startsWith("data:")) {
      return { url: src, w: imgEl.naturalWidth || 0, h: imgEl.naturalHeight || 0 };
    }
    return null;
  }

  // 通过数字 mediaId (pk) 调用 Instagram 同源接口获取快拍 (Stories) 或贴文的完整视频与原图
  async function fetchIgByMediaPkApi(pk, storyUser = "", needVideo = false) {
    if (!pk || !/^\d{10,25}$/.test(pk) || igFetchingCodes.has(pk)) return igByPk.get(pk) || null;
    igFetchingCodes.add(pk);
    try {
      try {
        const r = await origFetch(`https://www.instagram.com/api/v1/media/${pk}/info/`, {
          credentials: "include",
          headers: {
            "X-IG-App-ID": "936619743392459",
            "X-Requested-With": "XMLHttpRequest"
          }
        });
        if (r.ok) {
          const json = await r.json();
          collectIgFromJson(json);
          const cur = igByPk.get(pk);
          if (cur && (!needVideo || cur.hasVideo)) return cur;
        }
      } catch (e) {}

      if (storyUser && storyUser !== "highlights") {
        try {
          const r = await origFetch(`https://www.instagram.com/stories/${storyUser}/${pk}/`, {
            credentials: "include",
            headers: { "Accept": "text/html,application/xhtml+xml" }
          });
          if (r.ok) {
            const html = await r.text();
            scanIgHtmlScripts(html);
            const cur = igByPk.get(pk);
            if (cur && (!needVideo || cur.hasVideo)) return cur;
          }
        } catch (e) {}
      }
    } catch (e) {}
    finally {
      igFetchingCodes.delete(pk);
    }
    return igByPk.get(pk) || null;
  }

  // 专门检测 Instagram 快拍页面 (/stories/{username}/{pk}/ 或 /stories/highlights/{id}/)
  async function detectActiveInstagramStory() {
    if (!location.pathname.startsWith("/stories/")) return null;
    scanIgEmbeddedScripts();

    const hlMatch = location.pathname.match(/^\/stories\/highlights\/(\d+)/i);
    const stMatch = location.pathname.match(/^\/stories\/([^/]+)(?:\/(\d{10,25}))?/i);
    let storyUser = hlMatch ? "highlights" : (stMatch ? stMatch[1] : "");
    let storyPk = (!hlMatch && stMatch && stMatch[2]) ? stMatch[2] : "";

    // 在视口正中央定位当前激活的主快拍卡片（排除左右两侧较小的前后快拍预览卡片和头像）
    const vw = window.innerWidth || 1200;
    const maxCenterOffset = Math.max(200, vw * 0.22);

    let centerVideo = null;
    let bestVidScore = -1e9;
    for (const v of document.querySelectorAll("video")) {
      const r = v.getBoundingClientRect();
      if (r.width < 180 || r.height < 260) continue;
      const distCenterX = Math.abs((r.left + r.width / 2) - vw / 2);
      if (distCenterX > maxCenterOffset) continue;
      const score = r.height * 10 - distCenterX * 15 + (!v.paused ? 2000 : 0);
      if (score > bestVidScore) {
        bestVidScore = score;
        centerVideo = v;
      }
    }

    let centerImg = null;
    let bestImgScore = -1e9;
    for (const img of document.querySelectorAll("img")) {
      const r = img.getBoundingClientRect();
      if (r.width < 180 || r.height < 260) continue;
      const alt = (img.getAttribute("alt") || "").toLowerCase();
      if (alt.includes("头像") || alt.includes("profile picture")) continue;
      const distCenterX = Math.abs((r.left + r.width / 2) - vw / 2);
      if (distCenterX > maxCenterOffset) continue;
      const score = r.height * 10 - distCenterX * 15;
      if (score > bestImgScore) {
        bestImgScore = score;
        centerImg = img;
      }
    }

    // 从中央激活的快拍元素向父级回溯提取 React Fiber 数据
    const mediaTarget = centerVideo || centerImg;
    if (mediaTarget) {
      let fiberRoot = mediaTarget;
      for (let i = 0; i < 4 && fiberRoot.parentElement; i++) {
        const pr = fiberRoot.parentElement.getBoundingClientRect();
        if (pr.width > vw * 0.55) break;
        fiberRoot = fiberRoot.parentElement;
      }
      const fiberRes = extractIgFromDomFiber(fiberRoot, "");
      if (fiberRes) {
        if (!storyPk && fiberRes.igPk) storyPk = fiberRes.igPk;
        if ((!storyUser || storyUser === "highlights") && fiberRes.uploader) storyUser = fiberRes.uploader;
      }
    }

    // 尝试从快拍顶栏链接提取当前用户名
    if (!storyUser || storyUser === "highlights") {
      const headerLinks = Array.from(document.querySelectorAll('a[href^="/"]'));
      for (const a of headerLinks) {
        const r = a.getBoundingClientRect();
        if (r.top < 0 || r.top > 180 || Math.abs((r.left + r.width / 2) - vw / 2) > 260) continue;
        const m = (a.getAttribute("href") || "").match(/^\/([A-Za-z0-9._]+)\/?$/);
        if (m && !["stories", "p", "reel", "reels", "explore"].includes(m[1])) {
          storyUser = m[1];
          break;
        }
      }
    }

    const hasDomVideo = !!centerVideo;
    let cached = storyPk ? igByPk.get(storyPk) : null;

    // 如果有 storyPk 但尚未缓存，或当前快拍是视频但缓存里还没有视频流，调用同源 /api/v1/media/{pk}/info/ 接口补全
    if (storyPk && (!cached || (hasDomVideo && !cached.hasVideo))) {
      cached = await fetchIgByMediaPkApi(storyPk, storyUser, hasDomVideo);
    }

    const options = [];
    if (cached && Array.isArray(cached.options) && cached.options.length && (!hasDomVideo || cached.hasVideo)) {
      options.push(...cached.options.filter(o => o.value !== "img:all"));
    } else {
      if (centerVideo && /^https?:\/\//i.test(centerVideo.currentSrc || centerVideo.src || "")) {
        const vUrl = centerVideo.currentSrc || centerVideo.src;
        const vwVid = centerVideo.videoWidth || 1080;
        const vhVid = centerVideo.videoHeight || 1920;
        const short = Math.min(vwVid, vhVid) || 1080;
        options.push({
          value: `v:${short}`,
          label: `🎬 快拍视频 (${RES_NAMES[short] || short + "P"})`,
          sub: `${vwVid}×${vhVid} · MP4 音画合一`,
          size: 0,
          url: vUrl,
          ext: "mp4",
          kind: "video"
        });
      }
      if (centerImg) {
        const bestImg = parseBestSrcsetUrl(centerImg);
        if (bestImg && bestImg.url) {
          const dim = (bestImg.w && bestImg.h) ? `${bestImg.w}×${bestImg.h} · ` : "";
          options.push({
            value: hasDomVideo ? "img:cover" : "img:1",
            label: hasDomVideo ? "🖼 快拍视频封面图" : "🖼 快拍原图最高画质",
            sub: `${dim}JPG 无损${hasDomVideo ? "封面" : "原图"}`,
            size: 0,
            url: bestImg.url,
            ext: "jpg",
            kind: "image"
          });
        }
      }
    }

    // 如果缓存中已收集到该用户的多条快拍（Stories Reel），额外提供「📦 一键下载该用户全部快拍」选项
    if (storyUser && igStoriesByUser.has(storyUser)) {
      const userMap = igStoriesByUser.get(storyUser);
      if (userMap && userMap.size > 1) {
        const batchUrls = [];
        for (const [, stItem] of userMap) {
          const firstOpt = (stItem.options || []).find(o => o.url && o.value !== "img:all");
          if (firstOpt && firstOpt.url) {
            batchUrls.push({ url: firstOpt.url, ext: firstOpt.ext || (firstOpt.kind === "video" ? "mp4" : "jpg") });
          }
        }
        if (batchUrls.length > 1) {
          options.push({
            value: "img:all",
            label: `📦 一键下载全部快拍 (${batchUrls.length}项)`,
            sub: `批量下载 @${storyUser} 已加载的全部 ${batchUrls.length} 条快拍`,
            size: 0,
            url: batchUrls[0].url,
            urls: batchUrls,
            ext: batchUrls[0].ext,
            kind: "image"
          });
        }
      }
    }

    const hasVideoOpt = options.some(o => o.kind === "video");
    const thumbUrl = (cached && cached.thumbnail)
      || (centerImg && parseBestSrcsetUrl(centerImg)?.url)
      || "";

    if (options.length || hasDomVideo || storyPk) {
      return {
        site: "Instagram Stories",
        igCode: "",
        igPk: storyPk,
        isStory: true,
        hasVideo: hasVideoOpt,
        isVideoNode: hasDomVideo || hasVideoOpt,
        needsIgBackend: (hasDomVideo && !hasVideoOpt) || (!options.length && !!storyPk),
        url: location.href,
        title: `Instagram快拍_${storyUser ? "@" + storyUser : ""}${storyPk ? "_" + storyPk : ""}`,
        uploader: storyUser || (cached && cached.uploader) || "",
        thumbnail: thumbUrl,
        duration: (cached && cached.duration) || 0,
        options
      };
    }
    return null;
  }

  async function detectActiveInstagramPost() {
    if (!location.hostname.includes("instagram.com")) return null;
    scanIgEmbeddedScripts();

    // 0. 如果当前处于 Instagram 快拍页面 (/stories/...)，走专门的快拍检测逻辑，绝不读取底层背景信息流的 <article>
    if (location.pathname.startsWith("/stories/")) {
      return await detectActiveInstagramStory();
    }

    // 1. 检查当前 URL 是否直接为 /p/CODE 或 /reel/CODE 或 /reels/CODE
    const urlMatch = location.pathname.match(/\/(?:p|reel|reels|tv)\/([A-Za-z0-9_-]{6,20})/);
    const urlCode = urlMatch ? urlMatch[1] : "";
    const isUrlReel = /\/(?:reel|reels|tv)\//i.test(location.pathname);

    // 2. 在 DOM 中定位当前正在浏览的贴文容器 (<article> 或弹窗 [role="dialog"])
    const dialogArticle = document.querySelector('[role="dialog"] article');
    let targetContainer = dialogArticle;

    if (!targetContainer) {
      const articles = Array.from(document.querySelectorAll("article"));
      const vh = window.innerHeight || 800;
      let bestScore = -1e9;
      for (const a of articles) {
        const r = a.getBoundingClientRect();
        const visTop = Math.max(0, r.top);
        const visBot = Math.min(vh, r.bottom);
        const visH = Math.max(0, visBot - visTop);
        if (visH < 120) continue;
        let score = visH * 10 - Math.abs((r.top + r.height / 2) - vh / 2);
        const v = a.querySelector("video");
        if (v && !v.paused && v.readyState >= 2 && visH >= Math.min(300, r.height * 0.45)) {
          score += 5000;
        }
        if (score > bestScore) {
          bestScore = score;
          targetContainer = a;
        }
      }
    }

    if (!targetContainer && (location.pathname.startsWith("/reels/") || location.pathname.startsWith("/reel/") || location.pathname.startsWith("/p/"))) {
      targetContainer = document.querySelector("main") || document.body;
    }

    let postCode = urlCode;
    let postUser = "";
    let postCaption = "";
    let hasDomVideo = isUrlReel;
    let vidEl = null;

    if (targetContainer) {
      vidEl = targetContainer.querySelector("video");
      if (vidEl) hasDomVideo = true;

      if (!postCode) {
        const links = Array.from(targetContainer.querySelectorAll('a[href*="/p/"], a[href*="/reel/"]'));
        for (const a of links) {
          const href = a.getAttribute("href") || "";
          const m = href.match(/\/(?:p|reel)\/([A-Za-z0-9_-]{6,20})/);
          if (m) {
            postCode = m[1];
            if (href.includes("/reel/")) hasDomVideo = true;
            break;
          }
        }
      }

      const userLinks = Array.from(targetContainer.querySelectorAll('header a[href^="/"], a[role="link"][href^="/"]'));
      for (const uLink of userLinks) {
        const um = (uLink.getAttribute("href") || "").match(/^\/([A-Za-z0-9._]+)\/?$/);
        if (um && !["p", "reel", "reels", "explore", "stories", "audio"].includes(um[1])) {
          postUser = um[1];
          break;
        }
      }

      const h1 = targetContainer.querySelector("h1");
      if (h1 && h1.innerText) {
        postCaption = h1.innerText.replace(/\s+/g, " ").trim();
      } else {
        const spans = Array.from(targetContainer.querySelectorAll('span[dir="auto"]'));
        for (const sp of spans) {
          const t = (sp.innerText || "").trim();
          if (t.length > 6 && t !== postUser && !/^\d+\s*(周|天|小时|分钟|秒|w|d|h|m|s)/i.test(t) && !t.includes("为你推荐")) {
            postCaption = t.replace(/\s+/g, " ").slice(0, 90);
            break;
          }
        }
      }

      // 先从当前贴文容器的 React Fiber 聚合提取（可将分散在 <video> 与 <article> 的 video_versions + code 拼接完整）
      extractIgFromDomFiber(targetContainer, postCode);

      // 检查缓存是否已具备完整媒体（若 DOM 含 <video> 但缓存中无视频流，说明缓存仅为封面残片，必须继续请求完整数据！）
      let cached = postCode ? igByCode.get(postCode) : null;
      if (cached && (!hasDomVideo || cached.hasVideo) && !cached.needsIgBackend) {
        if (postUser && !cached.uploader) cached.uploader = postUser;
        if (postCaption && cached.title.startsWith("Instagram_")) cached.title = postCaption;
        return cached;
      }

      // 若尚未获取到视频流或缓存残缺，调用同源接口 / 页面 JSON 提取完整 video_versions
      if (postCode) {
        cached = await fetchIgByShortcodeApi(postCode, hasDomVideo);
        if (cached && (!hasDomVideo || cached.hasVideo)) {
          if (postUser && !cached.uploader) cached.uploader = postUser;
          if (postCaption && cached.title.startsWith("Instagram_")) cached.title = postCaption;
          return cached;
        }
      }

      // 提取容器内的高清大图 (排除头像小图)
      const imgs = Array.from(targetContainer.querySelectorAll("img")).filter(img => {
        const r = img.getBoundingClientRect();
        const w = Math.max(r.width, img.naturalWidth || 0);
        const h = Math.max(r.height, img.naturalHeight || 0);
        if (w < 160 || h < 160) return false;
        const alt = (img.getAttribute("alt") || "").toLowerCase();
        if (alt.includes("头像") || alt.includes("profile picture")) return false;
        return true;
      });

      const domPhotos = [];
      const seenUrls = new Set();
      for (const img of imgs) {
        const best = parseBestSrcsetUrl(img);
        if (best && best.url && !seenUrls.has(best.url)) {
          seenUrls.add(best.url);
          domPhotos.push(best);
        }
      }

      const options = [];
      if (vidEl && /^https?:\/\//i.test(vidEl.currentSrc || vidEl.src || "")) {
        const vUrl = vidEl.currentSrc || vidEl.src;
        const vw = vidEl.videoWidth || 1080;
        const vh = vidEl.videoHeight || 1920;
        const short = Math.min(vw, vh) || 1080;
        options.push({
          value: `v:${short}`,
          label: `🎬 ${RES_NAMES[short] || short + "P"}`,
          sub: `${vw}×${vh} · MP4 视频直链`,
          size: 0,
          url: vUrl,
          ext: "mp4",
          kind: "video"
        });
      }

      if (!hasDomVideo && domPhotos.length > 1) {
        options.push({
          value: "img:all",
          label: `📸 全部原图 (${domPhotos.length}张)`,
          sub: `一键批量下载当前可见的 ${domPhotos.length} 张高清原图`,
          size: 0,
          url: domPhotos[0].url,
          urls: domPhotos.map(p => ({ url: p.url, ext: "jpg" })),
          ext: "jpg",
          kind: "image"
        });
      }
      domPhotos.forEach((p, idx) => {
        const dim = (p.w && p.h) ? `${p.w}×${p.h} · ` : "";
        options.push({
          value: hasDomVideo ? "img:cover" : `img:${idx + 1}`,
          label: hasDomVideo ? "🖼 视频封面原图" : (domPhotos.length > 1 ? `🖼 原图 P${idx + 1}` : "🖼 原图最高画质"),
          sub: `${dim}JPG 高清${hasDomVideo ? "封面" : "原图"}`,
          size: 0,
          url: p.url,
          ext: "jpg",
          kind: "image"
        });
      });

      const hasVideoOpt = options.some(o => o.kind === "video");
      if (options.length || hasDomVideo || postCode) {
        return {
          site: "Instagram",
          igCode: postCode,
          hasVideo: hasVideoOpt,
          isVideoNode: hasDomVideo || hasVideoOpt,
          needsIgBackend: (hasDomVideo && !hasVideoOpt) || (!options.length && !!postCode),
          url: postCode ? `https://www.instagram.com/${hasDomVideo ? "reel" : "p"}/${postCode}/` : location.href,
          title: postCaption || (cached && !cached.title.startsWith("Instagram_") ? cached.title : "") || (postUser ? `Instagram_@${postUser}_${postCode}` : `Instagram_${postCode || "media"}`),
          uploader: postUser || (cached && cached.uploader) || "",
          thumbnail: (domPhotos[0] && domPhotos[0].url) || (cached && cached.thumbnail) || "",
          duration: (cached && cached.duration) || 0,
          options
        };
      }
    }

    if (urlCode && igByCode.has(urlCode)) {
      return igByCode.get(urlCode);
    }

    return null;
  }

  function findPrimaryVideoElement() {
    const videos = Array.from(document.querySelectorAll("video")).filter(v => {
      const srcs = [v.currentSrc, v.src, ...Array.from(v.querySelectorAll("source")).map(s => s.src)].filter(Boolean);
      if (!srcs.length || srcs.some(s => s.includes("uuu_265.mp4"))) return false;
      const r = v.getBoundingClientRect();
      return r.width > 120 && r.height > 120;
    });
    if (!videos.length) return null;

    const vh = window.innerHeight || 800;
    const vw = window.innerWidth || 1200;
    let best = null;
    let bestScore = -1e9;

    for (const v of videos) {
      const r = v.getBoundingClientRect();
      const centerY = r.top + r.height / 2;
      const centerX = r.left + r.width / 2;
      const inView = centerY >= 0 && centerY <= vh && centerX >= 0 && centerX <= vw;
      const distFromCenter = Math.abs(centerY - vh / 2);
      let score = -distFromCenter;
      if (inView) score += 2000;
      if (!v.paused && v.readyState >= 2) score += 3000;
      if (v.closest('[data-e2e="feed-active-video"]')) score += 5000;
      if (score > bestScore) {
        bestScore = score;
        best = v;
      }
    }
    return best;
  }

  function buildVideoElementFallback(videoEl, explicitId) {
    const srcs = [
      videoEl.currentSrc,
      videoEl.src,
      ...Array.from(videoEl.querySelectorAll("source")).map(s => s.src)
    ].filter(s => s && /^https?:\/\//i.test(s) && !s.includes("uuu_265.mp4"));
    if (!srcs.length) return null;

    const slide = videoEl.closest('[data-e2e="feed-active-video"]') || document;
    const descEl = slide.querySelector('[data-e2e="video-desc"]');
    const authorEl = slide.querySelector('[data-e2e="feed-video-nickname"]');
    const title = (descEl && (descEl.innerText || "").trim()) || document.title || "网页视频";
    const uploader = (authorEl && (authorEl.innerText || "").replace(/^@/, "").trim()) || "";
    const w = videoEl.videoWidth || 1080;
    const h = videoEl.videoHeight || 1920;
    const short = Math.min(w, h) || 1080;

    return {
      site: location.hostname.includes("douyin.com") ? "Douyin" : location.hostname.replace(/^www\./, ""),
      awemeId: explicitId || "",
      url: explicitId ? `https://www.douyin.com/video/${explicitId}` : location.href,
      title,
      uploader,
      thumbnail: videoEl.poster || "",
      duration: Math.round(videoEl.duration || 0),
      options: [{
        value: "v:" + short,
        label: RES_NAMES[short] || (short + "P"),
        sub: `${w}×${h} · 当前播放直链`,
        size: 0,
        url: srcs[0],
        ext: "mp4",
        kind: "video"
      }]
    };
  }

  // 拦截抖音、X (Twitter)、Instagram 的接口响应
  const DOUYIN_API_RE = /\/aweme\/v[12]\/web\//i;
  const X_API_RE = /\/i\/api\/(graphql|1\.1|2)\//i;
  const IG_API_RE = /(\/api\/v1\/|\/graphql\/query|\/ajax\/bz)/i;

  const origOpen = XMLHttpRequest.prototype.open;
  const origSend = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u) {
    this.__vd_url = typeof u === "string" ? u : "";
    return origOpen.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function () {
    this.addEventListener("load", function () {
      const u = this.__vd_url || "";
      if (DOUYIN_API_RE.test(u)) {
        try {
          collectAwemesFromJson(JSON.parse(this.responseText));
          setTimeout(() => scanPage(false), 100);
        } catch (e) {}
      } else if (X_API_RE.test(u)) {
        try {
          collectXTweetsFromJson(JSON.parse(this.responseText));
          setTimeout(() => scanPage(false), 100);
        } catch (e) {}
      } else if (location.hostname.includes("instagram.com") && IG_API_RE.test(u)) {
        try {
          collectIgFromJson(JSON.parse(this.responseText));
          setTimeout(() => scanPage(false), 100);
        } catch (e) {}
      }
    });
    return origSend.apply(this, arguments);
  };

  const origFetch = window.fetch;
  window.fetch = function (input, init) {
    const u = typeof input === "string" ? input : (input && input.url) || "";
    return origFetch.apply(this, arguments).then(function (resp) {
      if (DOUYIN_API_RE.test(u)) {
        try {
          resp.clone().json().then(function (data) {
            collectAwemesFromJson(data);
            setTimeout(() => scanPage(false), 100);
          }).catch(function () {});
        } catch (e) {}
      } else if (X_API_RE.test(u)) {
        try {
          resp.clone().json().then(function (data) {
            collectXTweetsFromJson(data);
            setTimeout(() => scanPage(false), 100);
          }).catch(function () {});
        } catch (e) {}
      } else if (location.hostname.includes("instagram.com") && IG_API_RE.test(u)) {
        try {
          resp.clone().json().then(function (data) {
            collectIgFromJson(data);
            setTimeout(() => scanPage(false), 100);
          }).catch(function () {});
        } catch (e) {}
      }
      return resp;
    });
  };

  // ==================== 4. 综合扫描调度 ====================
  const biliCache = new Map();

  async function scanPage(force = false) {
    const host = location.hostname;

    // (A) 抖音
    if (host.includes("douyin.com")) {
      const activeDy = detectActiveDouyinVideo();
      if (activeDy) {
        emit(activeDy, force);
        return activeDy;
      }
    }

    // (B) X (Twitter)
    if (host === "x.com" || host.endsWith(".x.com") || host.includes("twitter.com")) {
      const activeX = detectActiveXTweet();
      if (activeX) {
        emit(activeX, force);
        return activeX;
      }
    }

    // (C) Instagram
    if (host.includes("instagram.com")) {
      const activeIg = await detectActiveInstagramPost();
      if (activeIg) {
        emit(activeIg, force);
        return activeIg;
      }
    }

    // (D) B站
    function pickOfficialBiliUrl(item) {
      if (!item) return "";
      const cands = [];
      if (item.baseUrl) cands.push(item.baseUrl);
      if (item.base_url) cands.push(item.base_url);
      if (Array.isArray(item.backupUrl)) cands.push(...item.backupUrl);
      if (Array.isArray(item.backup_url)) cands.push(...item.backup_url);
      const isPcdn = u => {
        try {
          const p = new URL(u);
          if (p.port && p.port !== "80" && p.port !== "443") return true;
          if (/mountaintoys|mcdn\.|szbdyd|xycdn|pcdn/i.test(p.hostname)) return true;
          return !(p.hostname.endsWith(".bilivideo.com") || p.hostname.endsWith(".akamaized.net"));
        } catch (e) { return false; }
      };
      const clean = cands.find(u => u && !isPcdn(u));
      if (clean) return clean;
      const first = cands.find(Boolean) || "";
      if (first && first.includes("/upgcxcode/")) {
        try {
          const p = new URL(first);
          p.hostname = "upos-sz-mirrorcos.bilivideo.com";
          p.port = "";
          return p.toString();
        } catch (e) {}
      }
      return first;
    }

    async function fetchBiliVideoOptions(bvid, pageNum = 1) {
      try {
        const vRes = await origFetch(`https://api.bilibili.com/x/web-interface/view?bvid=${bvid}`, { credentials: "include" }).then(r => r.json());
        if (!vRes || vRes.code !== 0 || !vRes.data) return null;
        const v = vRes.data;
        const pages = Array.isArray(v.pages) ? v.pages : [];
        const pageObj = pages[pageNum - 1] || pages[0];
        const cid = (pageObj && pageObj.cid) || v.cid;
        const duration = (pageObj && pageObj.duration) || v.duration || 0;
        const partTitle = (pages.length > 1 && pageObj && pageObj.part) ? `${v.title} - P${pageNum} ${pageObj.part}` : (v.title || document.title);

        const qnMeta = {
          127: { val: "v:4320", label: "8K", sub: "8K 超高清 (桌面端合并)" },
          120: { val: "v:2160", label: "4K", sub: "4K 超清 (桌面端合并)" },
          116: { val: "v:1080_60", label: "1080P60", sub: "1080p 60帧 (桌面端合并)" },
          112: { val: "v:1080_plus", label: "1080P+", sub: "1080p 高码率 (桌面端合并)" },
          80:  { val: "v:1080", label: "1080P", sub: "1080p 高清 (桌面端合并)" },
          64:  { val: "v:720", label: "720P", sub: "720p 准高清 MP4" },
          32:  { val: "v:480", label: "480P", sub: "480p 标清 (桌面端合并)" },
          16:  { val: "v:360", label: "360P", sub: "360p 流畅 MP4" }
        };

        // 1. 优先读取 DASH 高画质流 (1080P / 1080P60 / 4K 等)：先读页面内置 __playinfo__，再请求 wbi/playurl
        let dash = null;
        try {
          const pi = window.__playinfo__;
          const initSt = window.__INITIAL_STATE__;
          const initBvid = initSt && (initSt.bvid || (initSt.videoData && initSt.videoData.bvid));
          const initCid = initSt && ((initSt.videoData && initSt.videoData.cid) || initSt.cid);
          const piDash = pi && pi.data && pi.data.dash;
          if (piDash && Array.isArray(piDash.video) && piDash.video.length && (!initBvid || initBvid === bvid) && (pageNum === 1 || !initCid || initCid === cid)) {
            dash = piDash;
          }
        } catch (e) {}

        if (!dash) {
          for (const ep of [
            `https://api.bilibili.com/x/player/wbi/playurl?bvid=${bvid}&cid=${cid}&qn=120&fnval=4048&fourk=1`,
            `https://api.bilibili.com/x/player/playurl?bvid=${bvid}&cid=${cid}&qn=120&fnval=4048&fourk=1`
          ]) {
            try {
              const pr = await origFetch(ep, { credentials: "include" }).then(r => r.json());
              if (pr && pr.code === 0 && pr.data && pr.data.dash && Array.isArray(pr.data.dash.video) && pr.data.dash.video.length) {
                dash = pr.data.dash;
                break;
              }
            } catch (e) {}
          }
        }

        const dashByQn = new Map();
        let bestAudioUrl = "";
        let bestAudioBw = 0;
        if (dash) {
          const audios = Array.isArray(dash.audio) ? [...dash.audio].sort((a, b) => (b.bandwidth || 0) - (a.bandwidth || 0)) : [];
          if (audios.length) {
            bestAudioUrl = pickOfficialBiliUrl(audios[0]);
            bestAudioBw = audios[0].bandwidth || 0;
          }
          const videos = Array.isArray(dash.video) ? dash.video : [];
          for (const item of videos) {
            const qid = Number(item.id || 0);
            if (!qid) continue;
            const prev = dashByQn.get(qid);
            // 同分辨率优先选 AVC (codecid=7) 保证全播放器兼容，否则选码率更高者
            const isBetter = !prev
              || (item.codecid === 7 && prev.codecid !== 7)
              || (item.codecid === prev.codecid && (item.bandwidth || 0) > (prev.bandwidth || 0));
            if (isBetter) dashByQn.set(qid, item);
          }
        }

        // 2. 拉取音画合一的 html5 durl 直链（用于浏览器无需合并直接下载，常见为 720P / 360P）
        const durlByQn = new Map();
        for (const qn of [80, 64, 32, 16]) {
          try {
            const pRes = await origFetch(`https://api.bilibili.com/x/player/playurl?bvid=${bvid}&cid=${cid}&qn=${qn}&fnval=1&platform=html5&high_quality=1`, { credentials: "include" }).then(r => r.json());
            const d = pRes && pRes.data;
            const durl = d && d.durl && d.durl[0];
            if (durl && durl.url && !durlByQn.has(d.quality)) {
              durlByQn.set(d.quality, {
                url: pickOfficialBiliUrl({ baseUrl: durl.url, backupUrl: durl.backup_url }),
                size: durl.size || 0
              });
            }
          } catch (e) {}
        }

        // 3. 合并 DASH 与 durl 列表，按画质从高到低排序
        const allQns = Array.from(new Set([...dashByQn.keys(), ...durlByQn.keys()])).sort((a, b) => b - a);
        const options = [];
        for (const qn of allQns) {
          const meta = qnMeta[qn] || { val: "v:" + qn, label: qn + "P", sub: "高清视频" };
          const dItem = durlByQn.get(qn);
          const vItem = dashByQn.get(qn);
          const dashVUrl = vItem ? pickOfficialBiliUrl(vItem) : "";
          const estSize = (vItem && duration)
            ? Math.round(((vItem.bandwidth || 0) + bestAudioBw) * duration / 8)
            : 0;

          if (dItem && dItem.url) {
            options.push({
              value: meta.val,
              label: meta.label,
              sub: `${meta.label} 音画合一 MP4`,
              size: dItem.size || estSize,
              url: dItem.url,
              dash_video_url: dashVUrl,
              dash_audio_url: bestAudioUrl,
              desktopOnly: false,
              ext: "mp4",
              kind: "video"
            });
          } else if (dashVUrl && bestAudioUrl) {
            const dim = (vItem.width && vItem.height) ? `${vItem.width}×${vItem.height} · ` : "";
            options.push({
              value: meta.val,
              label: meta.label,
              sub: `${dim}桌面端无损合并`,
              size: estSize,
              url: "",
              dash_video_url: dashVUrl,
              dash_audio_url: bestAudioUrl,
              desktopOnly: true,
              ext: "mp4",
              kind: "video"
            });
          }
        }
        if (!options.length) return null;
        return {
          title: partTitle,
          uploader: (v.owner && v.owner.name) || "",
          thumbnail: (v.pic || "").replace(/^http:/, "https:"),
          duration,
          options
        };
      } catch (e) {
        return null;
      }
    }

    if (host.includes("bilibili.com") || host.includes("t.bilibili.com")) {
      // 1. 传统视频播放页 (/video/BV...)
      const bm = location.pathname.match(/\/video\/(BV[0-9A-Za-z]+)/i);
      if (bm) {
        const bvid = bm[1];
        const pageNum = Math.max(1, parseInt(new URLSearchParams(location.search).get("p") || "1", 10));
        const cacheKey = `${bvid}_p${pageNum}`;
        if (!force && biliCache.has(cacheKey)) {
          const cached = biliCache.get(cacheKey);
          emit(cached, false);
          return cached;
        }
        const vInfo = await fetchBiliVideoOptions(bvid, pageNum);
        if (vInfo && vInfo.options && vInfo.options.length) {
          const payload = {
            site: "Bilibili",
            bvid: cacheKey,
            url: location.href,
            title: vInfo.title,
            uploader: vInfo.uploader,
            thumbnail: vInfo.thumbnail,
            duration: vInfo.duration,
            options: vInfo.options
          };
          biliCache.set(cacheKey, payload);
          emit(payload, force);
          return payload;
        }
      }

      // 2. B站动态专栏 / 图文动态 / 视频动态 (/opus/:id, /dynamic/:id, t.bilibili.com/:id)
      const dm = location.pathname.match(/\/(?:opus|dynamic)\/(\d+)/i)
        || (host.includes("t.bilibili.com") && location.pathname.match(/\/(?:detail\/)?(\d+)/i))
        || (location.search.match(/[?&]id=(\d+)/i));
      if (dm) {
        const dynId = dm[1];
        const cacheKey = `dyn_${dynId}`;
        if (!force && biliCache.has(cacheKey)) {
          const cached = biliCache.get(cacheKey);
          emit(cached, false);
          return cached;
        }

        let authorName = "";
        let authorFace = "";
        let dynText = "";
        const rawPhotos = [];
        let archiveBvid = "";

        // (2.1) 优先读取页面内存中的原生 __INITIAL_STATE__ (极速无延迟，防跨域)
        try {
          const st = window.__INITIAL_STATE__;
          if (st && st.detail) {
            const mods = st.detail.modules;
            if (Array.isArray(mods)) {
              for (const m of mods) {
                if (m.module_author) {
                  authorName = m.module_author.name || authorName;
                  authorFace = (m.module_author.face || "").replace(/^http:/, "https:");
                }
                if (m.module_content && Array.isArray(m.module_content.paragraphs)) {
                  for (const p of m.module_content.paragraphs) {
                    if (p.text && Array.isArray(p.text.nodes)) {
                      for (const n of p.text.nodes) {
                        if (n.word && n.word.words) dynText += n.word.words;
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
            } else if (mods && typeof mods === "object") {
              if (mods.module_author) {
                authorName = mods.module_author.name || authorName;
                authorFace = (mods.module_author.face || "").replace(/^http:/, "https:");
              }
              const maj = mods.module_dynamic && mods.module_dynamic.major;
              if (maj) {
                if (maj.type === "MAJOR_TYPE_DRAW" && maj.draw && Array.isArray(maj.draw.items)) {
                  rawPhotos.push(...maj.draw.items);
                } else if (maj.type === "MAJOR_TYPE_OPUS" && maj.opus && Array.isArray(maj.opus.pics)) {
                  rawPhotos.push(...maj.opus.pics);
                } else if (maj.type === "MAJOR_TYPE_ARCHIVE" && maj.archive) {
                  archiveBvid = maj.archive.bvid || "";
                }
              }
            }
          }
        } catch (e) {}

        // (2.2) 若内存中未提取到图片且无视频，请求 B 站官方免登接口 detail 补全
        if (!rawPhotos.length && !archiveBvid) {
          try {
            const apiRes = await origFetch(`https://api.bilibili.com/x/polymer/web-dynamic/v1/detail?id=${dynId}`, { credentials: "include" }).then(r => r.json());
            if (apiRes && apiRes.code === 0 && apiRes.data && apiRes.data.item) {
              const item = apiRes.data.item;
              const mods = item.modules || {};
              if (mods.module_author) {
                authorName = authorName || mods.module_author.name || "";
                authorFace = authorFace || (mods.module_author.face || "").replace(/^http:/, "https:");
              }
              if (mods.module_dynamic) {
                const descObj = mods.module_dynamic.desc;
                if (descObj && descObj.text) dynText = dynText || descObj.text;
                const maj = mods.module_dynamic.major || {};
                if (maj.type === "MAJOR_TYPE_DRAW" && maj.draw && Array.isArray(maj.draw.items)) {
                  rawPhotos.push(...maj.draw.items);
                } else if (maj.type === "MAJOR_TYPE_OPUS" && maj.opus && Array.isArray(maj.opus.pics)) {
                  rawPhotos.push(...maj.opus.pics);
                } else if (maj.type === "MAJOR_TYPE_ARCHIVE" && maj.archive) {
                  archiveBvid = maj.archive.bvid || "";
                }
              }
            }
          } catch (e) {}
        }

        // (2.3) DOM 兜底读取动态图片
        if (!rawPhotos.length && !archiveBvid) {
          try {
            const domImgs = Array.from(document.querySelectorAll(".opus-module-content img, .bili-dyn-item img, .bili-album__preview__picture__img, img[src*='bfs/new_dyn'], img[src*='bfs/album']"));
            for (const img of domImgs) {
              const src = img.currentSrc || img.src || img.getAttribute("src") || "";
              if (src && !src.includes("face") && !src.includes("garb") && !src.includes("avatar")) {
                rawPhotos.push({ url: src, width: img.naturalWidth || 0, height: img.naturalHeight || 0 });
              }
            }
          } catch (e) {}
        }

        const options = [];
        const photoItems = [];
        const seenUrls = new Set();
        for (const p of rawPhotos) {
          const rawUrl = (p.url || p.src || "").trim();
          if (!rawUrl) continue;
          // 彻底去除 @ 缩略参数（如 @518w.webp），还原 100% 无损高清大图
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

        // 构造原图选项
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

        // 若为视频动态，补充视频高清画质选项
        if (archiveBvid) {
          try {
            const vInfo = await fetchBiliVideoOptions(archiveBvid, 1);
            if (vInfo && Array.isArray(vInfo.options)) {
              options.push(...vInfo.options);
            }
          } catch (e) {}
        }

        if (options.length) {
          const cleanTitle = (dynText.trim() ? dynText.trim().replace(/\s+/g, " ").slice(0, 50) : "") || (authorName ? `${authorName}的B站动态` : document.title);
          const payload = {
            site: "Bilibili",
            bvid: cacheKey,
            url: location.href,
            title: cleanTitle,
            uploader: authorName || "B站UP主",
            thumbnail: (photoItems[0] ? photoItems[0].url : authorFace) || "",
            duration: 0,
            options
          };
          biliCache.set(cacheKey, payload);
          emit(payload, force);
          return payload;
        }
      }
    }

    // (E) YouTube
    if (host.includes("youtube.com") && (location.pathname === "/watch" || location.pathname.startsWith("/shorts/"))) {
      try {
        const urlVid = new URLSearchParams(location.search).get("v")
          || (location.pathname.match(/\/shorts\/([0-9A-Za-z_-]{11})/) || [])[1];
        const player = document.getElementById("movie_player");
        let pr = null;
        if (player && typeof player.getPlayerResponse === "function") {
          pr = player.getPlayerResponse();
        }
        if (!pr || (urlVid && pr.videoDetails && pr.videoDetails.videoId !== urlVid)) {
          pr = window.ytInitialPlayerResponse;
        }
        const vd = pr && pr.videoDetails;
        if (vd && vd.videoId && (!urlVid || vd.videoId === urlVid)) {
          const fmts = ((pr.streamingData && pr.streamingData.formats) || []).filter(f => f.url && f.height);
          const options = fmts.sort((a, b) => (b.height || 0) - (a.height || 0)).map(f => ({
            value: "v:" + f.height,
            label: RES_NAMES[f.height] || (f.height + "P"),
            sub: `${f.width}×${f.height} · ${f.fps || 30}fps (直链)`,
            size: +(f.contentLength || 0),
            url: f.url,
            ext: "mp4",
            kind: "video"
          }));
          const adaptiveHeights = [...new Set(((pr.streamingData && pr.streamingData.adaptiveFormats) || []).map(f => f.height).filter(Boolean))].sort((a, b) => b - a);
          for (const h of adaptiveHeights) {
            if (!options.some(o => o.value === "v:" + h)) {
              options.push({
                value: "v:" + h,
                label: RES_NAMES[h] || (h + "P"),
                sub: `${h}p · 需桌面端合并音画`,
                size: 0,
                url: "",
                desktopOnly: true,
                ext: "mp4",
                kind: "video"
              });
            }
          }
          options.sort((a, b) => parseInt(b.value.slice(2)) - parseInt(a.value.slice(2)));
          const thumbs = (vd.thumbnail && vd.thumbnail.thumbnails) || [];
          const payload = {
            site: "YouTube",
            videoId: vd.videoId,
            url: `https://www.youtube.com/watch?v=${vd.videoId}`,
            title: vd.title || document.title,
            uploader: vd.author || "",
            thumbnail: thumbs.length ? thumbs[thumbs.length - 1].url : "",
            duration: +(vd.lengthSeconds || 0),
            options
          };
          emit(payload, force);
          return payload;
        }
      } catch (e) {}
    }

    // (F) 通用网页 <video> 标签嗅探
    const primaryVid = findPrimaryVideoElement();
    if (primaryVid) {
      const fb = buildVideoElementFallback(primaryVid, "");
      if (fb) {
        emit(fb, force);
        return fb;
      }
    }
    return null;
  }

  window.__vd_force_scan = () => scanPage(true);

  window.addEventListener("message", async function (ev) {
    if (ev.data && ev.data.__vd_ext && ev.data.type === "VD_REQUEST_SCAN") {
      const res = await scanPage(true);
      window.postMessage({ __vd_ext: true, type: "VD_SCAN_DONE", payload: res || null }, "*");
    }
  });

  document.addEventListener("play", function () {
    setTimeout(() => scanPage(false), 120);
  }, true);
  document.addEventListener("loadeddata", function () {
    setTimeout(() => scanPage(false), 120);
  }, true);
  window.addEventListener("popstate", function () {
    setTimeout(() => scanPage(true), 180);
  });
  const origPushState = history.pushState;
  history.pushState = function () {
    const ret = origPushState.apply(this, arguments);
    setTimeout(() => scanPage(true), 200);
    return ret;
  };
  const origReplaceState = history.replaceState;
  history.replaceState = function () {
    const ret = origReplaceState.apply(this, arguments);
    setTimeout(() => scanPage(true), 200);
    return ret;
  };
  window.addEventListener("yt-navigate-finish", function () {
    setTimeout(() => scanPage(true), 250);
  });

  setInterval(() => scanPage(false), 1000);
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => scanPage(true));
  } else {
    scanPage(true);
  }
})();
