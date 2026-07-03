const urlInput = document.getElementById("url-input");
const goalInput = document.getElementById("goal-input");
const goalSection = document.getElementById("goal-section");
const selectorsInput = document.getElementById("selectors-input");
const advancedSection = document.getElementById("advanced-section");
const scrapeBtn = document.getElementById("scrape-btn");
const errorMsg = document.getElementById("error-msg");
const loading = document.getElementById("loading");
const loadingText = document.getElementById("loading-text");
const aiResults = document.getElementById("ai-results");
const basicResults = document.getElementById("basic-results");
const downloadBtn = document.getElementById("download-json");
const downloadBtnBasic = document.getElementById("download-json-basic");
const modeAiBtn = document.getElementById("mode-ai");
const modeBasicBtn = document.getElementById("mode-basic");
const aiStatus = document.getElementById("ai-status");

let lastResult = null;
let scrapeMode = "ai";

function showError(message) {
  errorMsg.textContent = message;
  errorMsg.classList.remove("hidden");
}

function clearError() {
  errorMsg.textContent = "";
  errorMsg.classList.add("hidden");
}

function setLoading(isLoading, text = "Loading…") {
  loading.classList.toggle("hidden", !isLoading);
  loadingText.textContent = text;
  scrapeBtn.disabled = isLoading;
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = String(text ?? "");
  return div.innerHTML;
}

function setMode(mode) {
  scrapeMode = mode;
  modeAiBtn.classList.toggle("active", mode === "ai");
  modeBasicBtn.classList.toggle("active", mode === "basic");
  goalSection.classList.toggle("hidden", mode !== "ai");
  advancedSection.classList.toggle("hidden", mode !== "basic");
  scrapeBtn.textContent = mode === "ai" ? "Scrape with AI" : "Basic Scrape";
}

function parseSelectors(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const parsed = JSON.parse(trimmed);
  if (typeof parsed !== "object" || Array.isArray(parsed) || parsed === null) {
    throw new Error("Selectors must be a JSON object");
  }
  return parsed;
}

function renderAiResults(data) {
  document.getElementById("ai-result-title").textContent = data.title || "(no title)";
  document.getElementById("ai-result-meta").textContent = data.url;
  document.getElementById("ai-summary").textContent =
    data.summary || "No summary from AI.";
  document.getElementById("ai-stat-items").textContent = data.item_count ?? 0;
  document.getElementById("ai-stat-type").textContent = data.page_type || "unknown";
  document.getElementById("ai-stat-provider").textContent =
    `${data.ai_provider || "?"} / ${data.ai_model || "?"}`;

  document.getElementById("ai-plan").textContent = JSON.stringify(
    data.extraction_plan || {},
    null,
    2
  );

  const itemsEl = document.getElementById("ai-items");
  itemsEl.innerHTML = "";
  const items = data.items || [];

  if (!items.length) {
    itemsEl.innerHTML =
      '<p class="empty">No items extracted. Try a different goal or check your API key.</p>';
  } else {
    for (const [index, item] of items.entries()) {
      const card = document.createElement("div");
      card.className = "item-card";
      const rows = Object.entries(item)
        .map(
          ([key, value]) =>
            `<div class="item-row"><span class="item-key">${escapeHtml(key)}</span><span class="item-value">${escapeHtml(Array.isArray(value) ? value.join(", ") : value)}</span></div>`
        )
        .join("");
      card.innerHTML = `<div class="item-index">#${index + 1}</div>${rows}`;
      itemsEl.appendChild(card);
    }
  }

  aiResults.classList.remove("hidden");
}

function renderBasicResults(data) {
  document.getElementById("result-title").textContent = data.title || "(no title)";
  document.getElementById("result-meta").textContent = data.url;
  document.getElementById("result-description").textContent =
    data.meta_description || "No meta description found.";
  document.getElementById("stat-links").textContent = data.link_count;
  document.getElementById("stat-images").textContent = data.image_count;
  document.getElementById("stat-status").textContent = data.status_code;

  const headingsList = document.getElementById("headings-list");
  headingsList.innerHTML = "";
  const headingItems = [];
  for (const [level, texts] of Object.entries(data.headings || {})) {
    for (const text of texts) headingItems.push({ level, text });
  }
  if (!headingItems.length) {
    headingsList.innerHTML = '<p class="empty">No headings found</p>';
  } else {
    for (const { level, text } of headingItems) {
      const el = document.createElement("div");
      el.className = "content-item";
      el.innerHTML = `<span class="tag">${level.toUpperCase()}</span>${escapeHtml(text)}`;
      headingsList.appendChild(el);
    }
  }

  const paragraphsList = document.getElementById("paragraphs-list");
  paragraphsList.innerHTML = "";
  if (!(data.paragraphs || []).length) {
    paragraphsList.innerHTML = '<p class="empty">Nothing found</p>';
  } else {
    for (const p of data.paragraphs) {
      const el = document.createElement("div");
      el.className = "content-item";
      el.textContent = p;
      paragraphsList.appendChild(el);
    }
  }

  const linksWrap = document.getElementById("links-table-wrap");
  if (!data.links?.length) {
    linksWrap.innerHTML = '<p class="empty">No links found</p>';
  } else {
    const rows = data.links
      .map(
        (link) =>
          `<tr><td>${escapeHtml(link.text)}</td><td><a href="${escapeHtml(link.url)}" target="_blank" rel="noopener">${escapeHtml(link.url)}</a></td></tr>`
      )
      .join("");
    linksWrap.innerHTML = `<table><thead><tr><th>Text</th><th>URL</th></tr></thead><tbody>${rows}</tbody></table>`;
  }

  const imagesGrid = document.getElementById("images-grid");
  imagesGrid.innerHTML = "";
  if (!data.images?.length) {
    imagesGrid.innerHTML = '<p class="empty">No images found</p>';
  } else {
    for (const image of data.images) {
      const card = document.createElement("div");
      card.className = "image-card";
      card.innerHTML = `
        <img src="${escapeHtml(image.url)}" alt="${escapeHtml(image.alt)}" loading="lazy" onerror="this.style.display='none'" />
        <p>${escapeHtml(image.alt || image.url)}</p>
      `;
      imagesGrid.appendChild(card);
    }
  }

  const customSection = document.getElementById("custom-section");
  if (data.custom && Object.keys(data.custom).length) {
    customSection.classList.remove("hidden");
    document.getElementById("custom-output").textContent = JSON.stringify(
      data.custom,
      null,
      2
    );
  } else {
    customSection.classList.add("hidden");
  }

  basicResults.classList.remove("hidden");
}

async function scrape() {
  clearError();
  const url = urlInput.value.trim();
  if (!url) {
    showError("Please enter a URL.");
    return;
  }

  aiResults.classList.add("hidden");
  basicResults.classList.add("hidden");

  try {
    if (scrapeMode === "ai") {
      setLoading(true, "Fetching page, then AI is analyzing HTML and picking selectors…");
      const response = await fetch("/api/scrape-ai", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url,
          goal: goalInput.value.trim() || "main structured content on the page",
        }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "AI scrape failed");
      lastResult = payload;
      renderAiResults(payload);
    } else {
      let selectors = null;
      selectors = parseSelectors(selectorsInput.value);
      setLoading(true, "Fetching and parsing page…");
      const response = await fetch("/api/scrape", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url, selectors }),
      });
      const payload = await response.json();
      if (!response.ok) throw new Error(payload.detail || "Scrape failed");
      lastResult = payload;
      renderBasicResults(payload);
    }
  } catch (err) {
    showError(err.message);
  } finally {
    setLoading(false);
  }
}

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    if (data.ai_configured) {
      aiStatus.textContent = `AI: ${data.ai_provider} ready`;
      aiStatus.classList.add("badge-ok");
    } else {
      aiStatus.textContent = "AI: set API key in .env";
      aiStatus.classList.add("badge-warn");
    }
  } catch {
    aiStatus.textContent = "API offline";
    aiStatus.classList.add("badge-warn");
  }
}

function downloadJson() {
  if (!lastResult) return;
  const blob = new Blob([JSON.stringify(lastResult, null, 2)], {
    type: "application/json",
  });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "scrape-result.json";
  link.click();
  URL.revokeObjectURL(link.href);
}

modeAiBtn.addEventListener("click", () => setMode("ai"));
modeBasicBtn.addEventListener("click", () => setMode("basic"));
scrapeBtn.addEventListener("click", scrape);
urlInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") scrape();
});
goalInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") scrape();
});
downloadBtn.addEventListener("click", downloadJson);
downloadBtnBasic.addEventListener("click", downloadJson);

urlInput.value = "https://books.toscrape.com/";
goalInput.value = "book titles, prices, availability, and product links";
setMode("ai");
checkHealth();
