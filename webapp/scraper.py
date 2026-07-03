"""Generic single-page scraper."""

from __future__ import annotations

from urllib.parse import urljoin

from parsel import Selector

from webapp.fetcher import ScrapeError, fetch_page

MAX_LINKS = 100
MAX_IMAGES = 50
MAX_PARAGRAPHS = 30
MAX_HEADINGS_PER_LEVEL = 20

__all__ = ["ScrapeError", "scrape_url"]


async def scrape_url(url: str, custom_selectors: dict[str, str] | None = None) -> dict:
    """Fetch a URL and extract common page elements."""
    page = await fetch_page(url)
    base_url = page.final_url
    sel = Selector(text=page.text)

    headings: dict[str, list[str]] = {}
    for level in ("h1", "h2", "h3"):
        headings[level] = [
            text.strip()
            for text in sel.css(f"{level}::text").getall()[:MAX_HEADINGS_PER_LEVEL]
            if text.strip()
        ]

    links: list[dict[str, str]] = []
    seen_links: set[str] = set()
    for anchor in sel.css("a[href]"):
        href = anchor.attrib.get("href", "").strip()
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen_links:
            continue
        seen_links.add(absolute)
        text = " ".join(anchor.css("::text").getall()).strip()
        links.append({"url": absolute, "text": text or absolute})
        if len(links) >= MAX_LINKS:
            break

    images: list[dict[str, str]] = []
    seen_images: set[str] = set()
    for img in sel.css("img[src]"):
        src = img.attrib.get("src", "").strip()
        if not src:
            continue
        absolute = urljoin(base_url, src)
        if absolute in seen_images:
            continue
        seen_images.add(absolute)
        images.append(
            {
                "url": absolute,
                "alt": (img.attrib.get("alt") or "").strip(),
            }
        )
        if len(images) >= MAX_IMAGES:
            break

    paragraphs = [
        text.strip()
        for text in sel.css("p::text").getall()[:MAX_PARAGRAPHS]
        if text.strip()
    ]

    result: dict = {
        "mode": "basic",
        "url": base_url,
        "requested_url": page.requested_url,
        "status_code": page.status_code,
        "title": (sel.css("title::text").get() or "").strip(),
        "meta_description": (
            sel.css('meta[name="description"]::attr(content)').get()
            or sel.css('meta[property="og:description"]::attr(content)').get()
            or ""
        ).strip(),
        "headings": headings,
        "links": links,
        "images": images,
        "paragraphs": paragraphs,
        "link_count": len(links),
        "image_count": len(images),
    }

    if custom_selectors:
        result["custom"] = {}
        for name, css in custom_selectors.items():
            result["custom"][name] = [
                value.strip()
                for value in sel.css(css).getall()
                if value and str(value).strip()
            ]

    return result
