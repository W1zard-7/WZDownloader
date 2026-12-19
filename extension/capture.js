// Auto handoff is opt-in. An offline desktop must never interrupt a browser download.
const wzCaptureApi = "http://127.0.0.1:17890/api";
const wzBypass = new Map();

function wzExcluded(url, rules) {
  let host;
  try { host = new URL(url).hostname.toLowerCase(); } catch { return false; }
  return String(rules || "").toLowerCase().split(/[,，;\s]+/).some(rule => {
    const domain = rule.replace(/^https?:\/\//, "").split("/")[0].replace(/^\*\./, "");
    return domain && (host === domain || host.endsWith("." + domain));
  });
}

function wzEligible(item, settings) {
  if (settings?.capture_enabled !== true || item.incognito || item.byExtensionId ||
      item.paused || item.state !== "in_progress" || item.danger && item.danger !== "safe") return false;
  const url = item.finalUrl || item.url;
  if (!/^https?:\/\//i.test(url) || !/^https?:\/\//i.test(item.url)) return false;
  if ([url, item.url, item.referrer].some(u => wzExcluded(u, settings.capture_exclude))) return false;
  const min = Math.max(0, Number(settings.capture_min_mb ?? 5)) * 1048576;
  return (min === 0 || item.totalBytes >= min) && !!item.filename && !/\.torrent$/i.test(item.filename);
}

async function wzHandoff(start) {
  if (start.byExtensionId || start.incognito || start.paused || start.state !== "in_progress") return;
  let paused = false;
  try {
    const {settings, capture_protocol} = await fetch(wzCaptureApi + "/ping" + (chrome.runtime.getManifest?.().version ? "?extension_version=" + encodeURIComponent(chrome.runtime.getManifest().version) : ""), {cache:"no-store", signal:AbortSignal.timeout(1000)}).then(r=>r.json());
    if (capture_protocol !== 2 || !settings?.capture_enabled) return;
    // Chrome may deliver onCreated before it knows the filename and size.
    for (let attempt = 0; attempt < 12; attempt++) {
      const [item] = await chrome.downloads.search({id:start.id});
      if (!item || item.state !== "in_progress" || item.paused) return;
      const now = Date.now();
      for (const [link, until] of wzBypass) if (until < now) wzBypass.delete(link);
      if ([item.url, item.finalUrl, item.referrer].some(link => link && wzBypass.has(link))) return;
      if (wzEligible(item, settings)) {
        await chrome.downloads.pause(item.id);
        paused = true;
        const result = await fetch(wzCaptureApi + "/capture", {
          method:"POST", headers:{"Content-Type":"application/json"}, signal:AbortSignal.timeout(7000),
          body:JSON.stringify({protocol:2, url:item.finalUrl || item.url, name:item.filename.split(/[\\/]/).pop(), size:item.totalBytes})
        }).then(r=>r.json());
        if (result?.ok && result.ready === true && result.task_id && result.token) {
          const [current] = await chrome.downloads.search({id:item.id});
          const accept = current?.state === "in_progress" && current.paused === true;
          if (!accept) paused = false;
          const confirmed = await fetch(wzCaptureApi + "/capture_decision", {
            method:"POST", headers:{"Content-Type":"application/json"}, signal:AbortSignal.timeout(2000),
            body:JSON.stringify({task_id:result.task_id, token:result.token, accept})
          }).then(r=>r.json());
          if (accept && confirmed?.ok) {
            await chrome.downloads.cancel(item.id);
            paused = false;
          }
        }
        return;
      }
      if (item.filename && item.totalBytes > 0) return;
      await new Promise(resolve=>setTimeout(resolve, 160));
    }
  } catch { /* Keep the original download if the local app cannot accept it. */ }
  finally {
    if (paused) await chrome.downloads.resume(start.id).catch(()=>{});
  }
}

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message?.type === "WZ_ALT_BYPASS" && sender.tab) {
    for (const url of [message.url, sender.tab.url]) if (url) wzBypass.set(url, Date.now()+4000);
  }
});
chrome.downloads.onCreated.addListener(wzHandoff);
