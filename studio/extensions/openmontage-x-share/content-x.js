/**
 * Drive x.com compose UI: fill text, attach video, optional Post.
 */

if (globalThis.__omXShareContentBound) {
  /* already injected (scripting.executeScript retry) */
} else {
  globalThis.__omXShareContentBound = true;
  bind();
}

function bind() {
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg?.type !== "om-x-compose") return false;
  void (async () => {
    try {
      const fileData = await fetchJob(msg.jobId);
      await ensureComposeReady();
      await fillText(fileData.text || "");
      await attachVideo(fileData.buffer, fileData.filename, fileData.mime);
      if (msg.autoPost) {
        await clickPost();
      }
      chrome.runtime.sendMessage({ type: "om-x-job-done", jobId: msg.jobId });
      sendResponse({ ok: true });
    } catch (err) {
      sendResponse({ ok: false, error: String(err?.message || err) });
    }
  })();
  return true;
});

function fetchJob(jobId) {
  return new Promise((resolve, reject) => {
    const port = chrome.runtime.connect({ name: "om-x-job" });
    const chunks = [];
    let meta = null;
    let settled = false;

    const fail = (message) => {
      if (settled) return;
      settled = true;
      try {
        port.disconnect();
      } catch {
        /* ignore */
      }
      reject(new Error(message));
    };

    port.onMessage.addListener((m) => {
      if (m?.type === "error") {
        fail(m.message || "job error");
        return;
      }
      if (m?.type === "meta") {
        meta = m;
        return;
      }
      if (m?.type === "chunk" && m.data) {
        chunks.push(new Uint8Array(m.data));
        return;
      }
      if (m?.type === "done") {
        if (settled) return;
        settled = true;
        const total = chunks.reduce((n, c) => n + c.byteLength, 0);
        const out = new Uint8Array(total);
        let off = 0;
        for (const c of chunks) {
          out.set(c, off);
          off += c.byteLength;
        }
        resolve({
          text: meta?.text || "",
          filename: meta?.filename || "openmontage.mp4",
          mime: meta?.mime || "video/mp4",
          buffer: out.buffer,
        });
        try {
          port.disconnect();
        } catch {
          /* ignore */
        }
      }
    });

    port.onDisconnect.addListener(() => {
      if (!settled) fail(chrome.runtime.lastError?.message || "job port closed");
    });

    port.postMessage({ type: "meta-req", jobId });
  });
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

async function ensureComposeReady() {
  const deadline = Date.now() + 60_000;
  while (Date.now() < deadline) {
    const href = location.href || "";
    if (/\/i\/flow\/login|\/login/i.test(href)) {
      throw new Error("请先在此浏览器登录 X，再回到 Studio 重试分享");
    }
    const box = findTextbox();
    if (box) return;
    if (!/compose/i.test(location.pathname)) {
      const composeBtn =
        document.querySelector('[data-testid="SideNav_NewTweet_Button"]') ||
        document.querySelector('a[href="/compose/post"]');
      if (composeBtn) composeBtn.click();
      else location.assign("https://x.com/compose/post");
    }
    await sleep(600);
  }
  throw new Error("打不开发帖框（请手动打开 x.com/compose/post 确认能发帖）");
}

function findTextbox() {
  return (
    document.querySelector('[data-testid="tweetTextarea_0"]') ||
    document.querySelector('[data-testid="tweetTextarea_1"]') ||
    document.querySelector('[data-testid="tweetTextarea_0_label"]') ||
    document.querySelector('div[role="textbox"][contenteditable="true"]') ||
    document.querySelector('div.public-DraftEditor-content[contenteditable="true"]')
  );
}

async function fillText(text) {
  const box = findTextbox();
  if (!box) throw new Error("找不到发帖输入框");
  box.focus();
  await sleep(100);

  // Clear
  document.execCommand("selectAll", false, undefined);
  document.execCommand("delete", false, undefined);

  // Insert — Draft.js / Lexical need beforeinput + input
  const inserted = document.execCommand("insertText", false, text);
  if (!inserted) {
    try {
      box.textContent = "";
      const node = document.createTextNode(text);
      box.appendChild(node);
    } catch {
      /* ignore */
    }
    box.dispatchEvent(
      new InputEvent("beforeinput", {
        bubbles: true,
        cancelable: true,
        inputType: "insertText",
        data: text,
      }),
    );
    box.dispatchEvent(
      new InputEvent("input", { bubbles: true, data: text, inputType: "insertText" }),
    );
  }
  await sleep(400);
}

async function attachVideo(buffer, filename, mime) {
  const file = new File([buffer], filename || "openmontage.mp4", {
    type: mime || "video/mp4",
    lastModified: Date.now(),
  });

  // Reveal file input if needed
  let inputs = [...document.querySelectorAll('input[type="file"]')];
  if (!inputs.length) {
    const mediaBtn =
      document.querySelector('[data-testid="fileInput"]') ||
      document.querySelector('[aria-label="Add photos or video"]') ||
      document.querySelector('[aria-label="Media"]') ||
      document.querySelector('[aria-label="添加照片或视频"]') ||
      document.querySelector('[aria-label="媒体"]');
    if (mediaBtn) {
      mediaBtn.click();
      await sleep(500);
    }
    inputs = [...document.querySelectorAll('input[type="file"]')];
  }
  if (!inputs.length) throw new Error("找不到媒体上传控件");

  let attached = false;
  for (const input of inputs) {
    try {
      const accept = (input.getAttribute("accept") || "").toLowerCase();
      if (accept && !accept.includes("video") && !accept.includes("image") && !accept.includes("*")) {
        continue;
      }
      const dt = new DataTransfer();
      dt.items.add(file);
      input.files = dt.files;
      input.dispatchEvent(new Event("input", { bubbles: true }));
      input.dispatchEvent(new Event("change", { bubbles: true }));
      attached = true;
      break;
    } catch {
      continue;
    }
  }
  if (!attached) {
    const input = inputs[0];
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Wait for preview
  const deadline = Date.now() + 180_000;
  while (Date.now() < deadline) {
    const preview =
      document.querySelector('[data-testid="attachments"]') ||
      document.querySelector('[data-testid="videoPlayer"]') ||
      document.querySelector('[data-testid="tweetPhoto"]') ||
      document.querySelector('div[data-testid="toolBar"] video') ||
      document.querySelector("video");
    const busy =
      document.querySelector('[role="progressbar"]') ||
      document.querySelector('[data-testid="fileTreeProgress"]');
    if (preview && !busy) return;
    // Enable-state of post button also signals media ready
    const btn =
      document.querySelector('[data-testid="tweetButton"]') ||
      document.querySelector('[data-testid="tweetButtonInline"]');
    if (btn && btn.getAttribute("aria-disabled") !== "true" && !btn.disabled && preview) return;
    await sleep(800);
  }
}

async function clickPost() {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    const candidates = [
      ...document.querySelectorAll('[data-testid="tweetButton"]'),
      ...document.querySelectorAll('[data-testid="tweetButtonInline"]'),
    ];
    const btn = candidates.find((el) => {
      if (el.disabled) return false;
      if (el.getAttribute("aria-disabled") === "true") return false;
      return true;
    });
    if (btn) {
      btn.click();
      await sleep(2500);
      return;
    }
    await sleep(600);
  }
  throw new Error("发帖按钮不可用（视频可能仍在处理，或文案/媒体未就绪）");
}
} // end bind()
