/** OpenMontage → X: fetch video by URL, open compose, stream to content-x. */

const jobs = new Map();

chrome.runtime.onInstalled.addListener(() => {
  chrome.storage.sync.get({ autoPost: true }, (v) => {
    if (typeof v.autoPost !== "boolean") chrome.storage.sync.set({ autoPost: true });
  });
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (msg?.type === "om-x-ping") {
    sendResponse({ ok: true, name: "openmontage-x-share", version: "1.1.0" });
    return false;
  }

  if (msg?.type === "om-x-share-url") {
    void (async () => {
      try {
        const result = await shareFromUrl(msg);
        sendResponse(result);
      } catch (err) {
        sendResponse({ ok: false, mode: "extension", message: String(err?.message || err) });
      }
    })();
    return true;
  }

  if (msg?.type === "om-x-job-done") {
    jobs.delete(msg.jobId);
    sendResponse({ ok: true });
    return false;
  }

  return false;
});

chrome.runtime.onConnect.addListener((port) => {
  if (port.name === "om-x-share-blob") {
    handleStudioBlobPort(port);
    return;
  }
  if (port.name !== "om-x-job") return;
  port.onMessage.addListener(async (msg) => {
    if (msg?.type !== "meta-req") return;
    const jobId = String(msg.jobId || "");
    const job = jobs.get(jobId);
    if (!job) {
      port.postMessage({ type: "error", message: "job expired" });
      return;
    }
    try {
      port.postMessage({
        type: "meta",
        text: job.text,
        filename: job.filename,
        mime: job.mime,
        total: job.blob.size,
      });
      const buf = new Uint8Array(await job.blob.arrayBuffer());
      const CHUNK = 2 * 1024 * 1024;
      for (let offset = 0; offset < buf.byteLength; offset += CHUNK) {
        const slice = buf.slice(offset, Math.min(offset + CHUNK, buf.byteLength));
        port.postMessage({ type: "chunk", offset, data: slice.buffer });
      }
      port.postMessage({ type: "done" });
    } catch (err) {
      port.postMessage({ type: "error", message: String(err?.message || err) });
    }
  });
});

function handleStudioBlobPort(port) {
  const acc = {
    text: "",
    filename: "openmontage.mp4",
    mime: "video/mp4",
    chunks: [],
  };
  port.onMessage.addListener(async (msg) => {
    try {
      if (msg?.type === "meta") {
        acc.text = String(msg.text || "");
        acc.filename = String(msg.filename || "openmontage.mp4");
        acc.mime = String(msg.mime || "video/mp4");
        return;
      }
      if (msg?.type === "chunk" && msg.data != null) {
        const raw = msg.data;
        const u8 =
          raw instanceof ArrayBuffer
            ? new Uint8Array(raw)
            : raw instanceof Uint8Array
              ? raw
              : new Uint8Array(raw);
        acc.chunks.push(u8);
        return;
      }
      if (msg?.type === "done") {
        const blob = new Blob(acc.chunks, { type: acc.mime });
        acc.chunks = [];
        if (blob.size < 1000) {
          port.postMessage({ type: "error", message: "视频数据为空" });
          return;
        }
        const jobId = `job_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
        const text = acc.text.length > 280 ? `${acc.text.slice(0, 277)}…` : acc.text;
        jobs.set(jobId, {
          text,
          filename: acc.filename,
          mime: acc.mime,
          blob,
          createdAt: Date.now(),
        });
        const result = await runCompose(jobId);
        port.postMessage({ type: "result", ...result });
      }
    } catch (err) {
      port.postMessage({ type: "error", message: String(err?.message || err) });
    }
  });
}

async function shareFromUrl(msg) {
  const text = String(msg.text || "").trim();
  const videoUrl = String(msg.videoUrl || "").trim();
  const filename = String(msg.filename || "openmontage.mp4");
  if (!text) throw new Error("缺少文案");
  if (!videoUrl) throw new Error("缺少视频地址");

  const blob = await fetchVideoBlob(videoUrl, msg.pageOrigin || "");
  if (!blob || blob.size < 1000) throw new Error("下载成片失败或文件为空");

  const jobId = `job_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
  jobs.set(jobId, {
    text: text.length > 280 ? `${text.slice(0, 277)}…` : text,
    filename,
    mime: blob.type || "video/mp4",
    blob,
    createdAt: Date.now(),
  });

  return runCompose(jobId);
}

async function fetchVideoBlob(videoUrl, pageOrigin) {
  // Prefer absolute URL; if relative, join page origin.
  let url = videoUrl;
  if (url.startsWith("/") && pageOrigin) {
    url = `${String(pageOrigin).replace(/\/$/, "")}${url}`;
  }
  const res = await fetch(url, { credentials: "omit", cache: "no-store" });
  if (!res.ok) {
    // Retry with include in case cookie-gated (extension may still omit site cookies)
    const res2 = await fetch(url, { credentials: "include", cache: "no-store" });
    if (!res2.ok) throw new Error(`下载成片失败 HTTP ${res.status}`);
    return res2.blob();
  }
  return res.blob();
}

async function getAutoPost() {
  const v = await chrome.storage.sync.get({ autoPost: true });
  return v.autoPost !== false;
}

async function runCompose(jobId) {
  const autoPost = await getAutoPost();
  const tab = await chrome.tabs.create({ url: "https://x.com/compose/post", active: true });
  await waitTabComplete(tab.id, 90_000);
  await sleep(2000);

  // Ensure content script is present (reload / SPA race)
  try {
    await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content-x.js"],
    });
  } catch {
    /* already injected or restricted */
  }
  await sleep(500);

  let lastErr = "";
  for (let attempt = 0; attempt < 12; attempt++) {
    try {
      const res = await chrome.tabs.sendMessage(tab.id, {
        type: "om-x-compose",
        jobId,
        autoPost,
      });
      if (res?.ok) {
        return {
          ok: true,
          mode: "extension",
          message: autoPost
            ? "已通过 Chrome 扩展在 X 发帖页发布"
            : "已填好文案并挂上视频，请在 X 确认后点 Post",
        };
      }
      lastErr = res?.error || "未知错误";
    } catch (err) {
      lastErr = String(err?.message || err || "content script 未就绪");
      await sleep(1000);
      continue;
    }
    // Got a response with error — don't spin forever on hard failures
    if (/登录|找不到|不可用|失败/.test(lastErr)) break;
    await sleep(800);
  }
  return {
    ok: false,
    mode: "extension",
    message: lastErr || "无法驱动 X 发帖页（请确认已登录 x.com，刷新 Studio 后重试）",
  };
}

function waitTabComplete(tabId, timeoutMs) {
  return new Promise((resolve, reject) => {
    const t0 = Date.now();
    const done = () => {
      chrome.tabs.onUpdated.removeListener(onUpdated);
      clearInterval(timer);
    };
    const onUpdated = (id, info) => {
      if (id === tabId && info.status === "complete") {
        done();
        resolve();
      }
    };
    chrome.tabs.onUpdated.addListener(onUpdated);
    const timer = setInterval(async () => {
      if (Date.now() - t0 > timeoutMs) {
        done();
        reject(new Error("打开 X 超时"));
        return;
      }
      try {
        const tab = await chrome.tabs.get(tabId);
        if (tab.status === "complete") {
          done();
          resolve();
        }
      } catch {
        done();
        reject(new Error("标签页已关闭"));
      }
    }, 400);
  });
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

setInterval(() => {
  const now = Date.now();
  for (const [id, job] of jobs) {
    if (now - (job.createdAt || 0) > 15 * 60_000) jobs.delete(id);
  }
}, 60_000);
