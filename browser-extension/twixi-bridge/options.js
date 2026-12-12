const api = globalThis.browser || globalThis.chrome;
const tokenInput = document.getElementById("token");
const portInput = document.getElementById("port");
const statusEl = document.getElementById("status");

api.storage.local.get({ twixiToken: "", twixiPort: 17499 }, (items) => {
  tokenInput.value = items.twixiToken || "";
  portInput.value = items.twixiPort || 17499;
});

document.getElementById("save").addEventListener("click", () => {
  const twixiToken = tokenInput.value.trim();
  const twixiPort = Number(portInput.value || 17499);
  api.storage.local.set({ twixiToken, twixiPort }, () => {
    statusEl.textContent = "Saved! Twixi will now receive your active tab context.";
  });
});
