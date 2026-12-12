(() => {
  const api = globalThis.browser || globalThis.chrome;
  let timer = null;

  function reportContext() {
    const selection = String(window.getSelection ? window.getSelection().toString() : "")
      .trim()
      .slice(0, 1500);
    const metaDesc = document.querySelector('meta[name="description"]');
    const excerpt = (metaDesc ? metaDesc.getAttribute("content") : "") || "";
    try {
      api.runtime.sendMessage({
        type: "twixi_page_context",
        selection,
        excerpt: excerpt.trim().slice(0, 1000),
      });
    } catch (_err) {
      // Extension reloaded or unavailable.
    }
  }

  document.addEventListener("selectionchange", () => {
    if (timer) clearTimeout(timer);
    timer = setTimeout(reportContext, 400);
  });

  reportContext();
})();
