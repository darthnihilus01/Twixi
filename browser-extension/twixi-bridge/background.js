const api = globalThis.browser || globalThis.chrome;
let lastSentKey = "";
let pushTimer = null;

async function getSettings() {
  return new Promise((resolve) => {
    api.storage.local.get({ twixiToken: "", twixiPort: 17499 }, (items) => {
      resolve({
        token: String(items.twixiToken || "").trim(),
        port: Number(items.twixiPort || 17499),
      });
    });
  });
}

async function sendContext(payload) {
  if (!payload || !payload.url || !/^https?:\/\//i.test(payload.url)) {
    return;
  }
  const { token, port } = await getSettings();
  if (!token) {
    return;
  }
  const key = `${payload.url}|${payload.title}|${payload.selection}`;
  if (key === lastSentKey) {
    return;
  }
  lastSentKey = key;

  try {
    await fetch(`http://127.0.0.1:${port}/context`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Twixi-Token": token,
      },
      body: JSON.stringify(payload),
    });
  } catch (_err) {
    // Twixi daemon may not be running yet; ignore silently.
  }
}

function scheduleTabPush(tab, extra = {}) {
  if (!tab || !tab.url) return;
  if (pushTimer) clearTimeout(pushTimer);
  pushTimer = setTimeout(() => {
    sendContext({
      url: tab.url,
      title: tab.title || "",
      selection: extra.selection || "",
      excerpt: extra.excerpt || "",
    });
  }, 250);
}

api.tabs.onActivated.addListener(({ tabId }) => {
  api.tabs.get(tabId, (tab) => {
    if (!api.runtime.lastError && tab) {
      scheduleTabPush(tab);
    }
  });
});

api.tabs.onUpdated.addListener((_tabId, changeInfo, tab) => {
  if (!tab.active) return;
  if (changeInfo.url || changeInfo.title || changeInfo.status === "complete") {
    scheduleTabPush(tab);
  }
});

api.runtime.onMessage.addListener((msg, sender) => {
  if (msg && msg.type === "twixi_page_context" && sender.tab && sender.tab.active) {
    scheduleTabPush(sender.tab, {
      selection: msg.selection || "",
      excerpt: msg.excerpt || "",
    });
  }
});
