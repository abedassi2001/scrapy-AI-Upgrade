const urlInput = document.getElementById("url-input");
const selectorsInput = document.getElementById("selectors-input");
const scrapeBtn = document.getElementById("scrape-btn");
const errorMsg = document.getElementById("error-msg");
const loading = document.getElementById("loading");
const results = document.getElementById("results");
const downloadBtn = document.getElementById("download-json");

let lastResult = null;

function showError(message) {
  errorMsg.textContent = message;
  errorMsg.classList.remove("hidden");
}

function clearError() {
  errorMsg.textContent = "";
  errorMsg.classList.add("hidden");
}

function setLoading(isLoading) {
  loading.classList.toggle("hidden", !isLoading);
  scrapeBtn.disabled = isLoading;
}

function parseSelectors(raw) {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  try {
    const parsed = JSON.parse(trimmed);
    if (typeof parsed !== "object" || Array.isArray(parsed) || parsed === null) {
      throw new Error("Selectors must be a JSON object");
    }
    return parsed;
  } catch (err) {
    throw new Error(`Invalid selectors JSON: ${err.message}`);
  }
}

function renderList(container, items, tag = null) {
  container.innerHTML = "";
  if (!items.length) {
    container.innerHTML = '<p class="empty">Nothing found</p>';
    return;
  }
  for (const item of items) {
    const el = document.createElement("div");
    el.className = "content-item";
    if (tag) {
      el.innerHTML = `<span class="tag">${tag}</span>${escapeHtml(item)}`;
    } else {
      el.textContent = item;
    }
    container.appendChild(el);
  }
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text;
  return div.innerHTML;
}

function renderResults(data) {
  document.getElementById("result-title").textContent = data.title || "(no title)";
  document.getElementById("result-meta").textContent = data.url;
  document.getElementById("result-description").textContent =
    data.meta_description || "No meta description found.";
  document.getElementById("stat-links").textContent = data.link_count;
  document.getElementById("stat-images").textContent = data.image_count;
  document.getElementById("stat-status").textContent = data.status_code;

  const headingItems = [];
  for (const [level, texts] of Object.entries(data.headings || {})) {
    for (const text of texts) {
      headingItems.push({ level, text });
    }
  }

  const headingsList = document.getElementById("headings-list");
  headingsList.innerHTML = "";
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

  renderList(document.getElementById("paragraphs-list"), data.paragraphs || []);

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
  const customOutput = document.getElementById("custom-output");
  if (data.custom && Object.keys(data.custom).length) {
    customSection.classList.remove("hidden");
    customOutput.textContent = JSON.stringify(data.custom, null, 2);
  } else {
    customSection.classList.add("hidden");
  }

  results.classList.remove("hidden");
}

async function scrape() {
  clearError();
  const url = urlInput.value.trim();
  if (!url) {
    showError("Please enter a URL.");
    return;
  }

  let selectors = null;
  try {
    selectors = parseSelectors(selectorsInput.value);
  } catch (err) {
    showError(err.message);
    return;
  }

  setLoading(true);
  results.classList.add("hidden");

  try {
    const response = await fetch("/api/scrape", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url, selectors }),
    });

    const payload = await response.json();
    if (!response.ok) {
      throw new Error(payload.detail || "Scrape failed");
    }

    lastResult = payload;
    renderResults(payload);
  } catch (err) {
    showError(err.message);
  } finally {
    setLoading(false);
  }
}

scrapeBtn.addEventListener("click", scrape);
urlInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter") scrape();
});

downloadBtn.addEventListener("click", () => {
  if (!lastResult) return;
  const blob = new Blob([JSON.stringify(lastResult, null, 2)], { type: "application/json" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "scrape-result.json";
  link.click();
  URL.revokeObjectURL(link.href);
});

urlInput.value = "https://books.toscrape.com/";
