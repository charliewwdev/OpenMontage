/**
 * Bridge: OpenMontage page ↔ extension.
 * Page only sends text + videoUrl (no giant ArrayBuffer over postMessage).
 */

const SOURCE_PAGE = "openmontage-studio";
const SOURCE_EXT = "openmontage-x-share";

function reply(requestId, payload) {
  window.postMessage({ source: SOURCE_EXT, requestId, ...payload }, "*");
}

window.addEventListener("message", (event) => {
  if (event.source !== window) return;
  const data = event.data;
  if (!data || data.source !== SOURCE_PAGE) return;

  if (data.type === "om-x-ping") {
    try {
      chrome.runtime.sendMessage({ type: "om-x-ping" }, (res) => {
        const err = chrome.runtime.lastError;
        reply(data.requestId, {
          type: "om-x-pong",
          ok: !err && Boolean(res?.ok),
          version: res?.version || "",
          error: err?.message || "",
        });
      });
    } catch (e) {
      reply(data.requestId, { type: "om-x-pong", ok: false, error: String(e) });
    }
    return;
  }

  if (data.type === "om-x-share") {
    void handleShare(data);
  }
});

async function handleShare(data) {
  const requestId = data.requestId;
  const text = String(data.text || "");
  const filename = String(data.filename || "openmontage.mp4");
  let videoUrl = String(data.videoUrl || "").trim();

  // Prefer URL path (reliable). Fallback: page-provided buffer (legacy).
  if (!videoUrl && data.buffer instanceof ArrayBuffer) {
    reply(requestId, {
      type: "om-x-share-result",
      ok: false,
      message: "请升级扩展到 1.1+（改为传视频链接）",
    });
    return;
  }

  if (!videoUrl) {
    reply(requestId, { type: "om-x-share-result", ok: false, message: "缺少视频地址" });
    return;
  }

  if (videoUrl.startsWith("/")) {
    videoUrl = `${location.origin}${videoUrl}`;
  }

  try {
    // Try fetch in page context first (has cookies), then hand blob URL… 
    // Background fetches public /api/media; if that fails, content script fetches and chunk-uploads.
    const pageBlob = await fetchInPage(videoUrl);
    if (pageBlob) {
      const result = await sendBlobViaBackground(pageBlob, text, filename);
      reply(requestId, { type: "om-x-share-result", ...result });
      return;
    }

    chrome.runtime.sendMessage(
      {
        type: "om-x-share-url",
        text,
        videoUrl,
        filename,
        pageOrigin: location.origin,
      },
      (res) => {
        const err = chrome.runtime.lastError;
        if (err) {
          reply(requestId, {
            type: "om-x-share-result",
            ok: false,
            message: err.message || "扩展后台无响应",
          });
          return;
        }
        reply(requestId, {
          type: "om-x-share-result",
          ok: Boolean(res?.ok),
          message: res?.message || (res?.ok ? "已发送到 X" : "发布失败"),
          mode: "extension",
        });
      },
    );
  } catch (err) {
    reply(requestId, {
      type: "om-x-share-result",
      ok: false,
      message: String(err?.message || err),
    });
  }
}

async function fetchInPage(videoUrl) {
  try {
    const res = await fetch(videoUrl, { credentials: "include", cache: "no-store" });
    if (!res.ok) return null;
    const blob = await res.blob();
    if (!blob || blob.size < 1000) return null;
    return blob;
  } catch {
    return null;
  }
}

/** Stream page-fetched blob to SW via Port, then let SW open X. */
function sendBlobViaBackground(blob, text, filename) {
  return new Promise((resolve) => {
    const port = chrome.runtime.connect({ name: "om-x-share-blob" });
    let settled = false;
    const finish = (payload) => {
      if (settled) return;
      settled = true;
      try {
        port.disconnect();
      } catch {
        /* ignore */
      }
      resolve(payload);
    };

    port.onMessage.addListener((msg) => {
      if (msg?.type === "result") {
        finish({
          ok: Boolean(msg.ok),
          mode: "extension",
          message: msg.message || (msg.ok ? "已发送到 X" : "发布失败"),
        });
      } else if (msg?.type === "error") {
        finish({ ok: false, mode: "extension", message: String(msg.message || "扩展错误") });
      }
    });
    port.onDisconnect.addListener(() => {
      if (!settled) {
        finish({
          ok: false,
          mode: "extension",
          message: chrome.runtime.lastError?.message || "与扩展断开（请到 chrome://extensions 重载扩展）",
        });
      }
    });

    void (async () => {
      try {
        const buf = new Uint8Array(await blob.arrayBuffer());
        port.postMessage({
          type: "meta",
          text,
          filename,
          mime: blob.type || "video/mp4",
          total: buf.byteLength,
        });
        const CHUNK = 2 * 1024 * 1024;
        for (let offset = 0; offset < buf.byteLength; offset += CHUNK) {
          const slice = buf.slice(offset, Math.min(offset + CHUNK, buf.byteLength));
          port.postMessage({ type: "chunk", offset, data: slice.buffer });
        }
        port.postMessage({ type: "done" });
      } catch (e) {
        finish({ ok: false, mode: "extension", message: String(e?.message || e) });
      }
    })();
  });
}

try {
  window.postMessage({ source: SOURCE_EXT, type: "om-x-ready", version: "1.1.0" }, "*");
} catch {
  /* ignore */
}
