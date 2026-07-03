"""Free smart HTML extraction — no API key required.

Detects repeating page elements (product cards, list items, etc.)
and extracts titles, links, prices, and images automatically.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any
from urllib.parse import urljoin

from lxml import html as lxml_html
from parsel import Selector

# Known patterns for popular demo/training sites
KNOWN_PATTERNS: list[dict[str, Any]] = [
    {
        "item_container": "article.product_pod",
        "fields": {
            "title": "h3 a::attr(title)",
            "price": "p.price_color::text",
            "availability": "p.instock.availability ::text",
            "link": "h3 a::attr(href)",
            "image": "img::attr(src)",
        },
        "page_type": "product_listing",
        "summary": "Product catalog with books/items in a grid.",
    },
    {
        "item_container": "div.quote",
        "fields": {
            "text": "span.text::text",
            "author": "small.author::text",
            "tags": "div.tags a.tag::text",
        },
        "page_type": "quotes_page",
        "summary": "List of quotes with authors and tags.",
    },
    {
        "item_container": "li.item",
        "fields": {
            "title": "a::text",
            "link": "a::attr(href)",
        },
        "page_type": "list_items",
        "summary": "Simple list of linked items.",
    },
]

PRICE_RE = re.compile(
    r"[\$£€¥]\s?\d+[\d,.]*|\d+[\d,.]*\s?[\$£€¥]",
    re.IGNORECASE,
)
MIN_ITEMS = 2
MAX_ITEMS = 80


def _selector_for_element(tag: str, class_str: str) -> str:
    classes = [c for c in class_str.split() if c]
    if classes:
        return f"{tag}.{'.'.join(classes)}"
    return tag


def _discover_repeating_container(doc: lxml_html.HtmlElement) -> str | None:
    """Find the most likely repeating item wrapper on the page."""
    counts: Counter[tuple[str, str]] = Counter()

    for element in doc.iter():
        tag = str(element.tag) if isinstance(element.tag, str) else ""
        if tag in {"script", "style", "head", "html", "body", "meta", "link", "svg"}:
            continue
        class_str = (element.get("class") or "").strip()
        if not class_str:
            continue
        # Use first two classes max for stability
        parts = class_str.split()[:2]
        key = (tag, " ".join(parts))
        counts[key] += 1

    for (tag, class_str), count in counts.most_common(30):
        if MIN_ITEMS <= count <= MAX_ITEMS:
            return _selector_for_element(tag, class_str)
    return None


def _extract_from_node(node: lxml_html.HtmlElement, base_url: str) -> dict[str, Any]:
    """Pull common fields from a single item node."""
    fragment = lxml_html.tostring(node, encoding="unicode")
    sel = Selector(text=fragment)
    item: dict[str, Any] = {}

    title = (
        sel.css("h1::text").get()
        or sel.css("h2::text").get()
        or sel.css("h3 a::attr(title)").get()
        or sel.css("h3::text").get()
        or sel.css("h4::text").get()
        or sel.css("[class*='title']::text").get()
        or sel.css("a::attr(title)").get()
    )
    if title and title.strip():
        item["title"] = title.strip()

    for p in sel.css("p::text").getall():
        text = p.strip()
        if PRICE_RE.search(text):
            item["price"] = text
            break

    if "price" not in item:
        for text in sel.css("[class*='price']::text").getall():
            text = text.strip()
            if text:
                item["price"] = text
                break

    href = sel.css("a::attr(href)").get()
    if href:
        item["link"] = urljoin(base_url, href)

    src = sel.css("img::attr(src)").get()
    if src:
        item["image"] = urljoin(base_url, src)

    desc_parts = [
        t.strip()
        for t in sel.css("p::text").getall()
        if t.strip() and not PRICE_RE.search(t)
    ]
    if desc_parts:
        item["description"] = desc_parts[0][:200]

    author = sel.css("[class*='author']::text").get() or sel.css("small::text").get()
    if author and author.strip():
        item["author"] = author.strip()

    tags = [t.strip() for t in sel.css("[class*='tag']::text").getall() if t.strip()]
    if tags:
        item["tags"] = tags

    return item


def _build_dynamic_plan(html: str, base_url: str, goal: str) -> dict[str, Any]:
    doc = lxml_html.fromstring(html)
    container = _discover_repeating_container(doc)

    if not container:
        return {
            "page_type": "single_page",
            "summary": f"Could not find repeating items. Goal: {goal}",
            "item_container": None,
            "fields": {
                "title": "h1::text",
                "description": "p::text",
            },
        }

    # Build field map from what we extract in _extract_from_node
    fields = {
        "title": "h1::text, h2::text, h3 a::attr(title), h3::text",
        "price": "p.price_color::text, [class*='price']::text",
        "link": "a::attr(href)",
        "image": "img::attr(src)",
    }

    # Simpler fields for the plan display — actual extraction uses _extract_from_node
    display_fields = {
        "title": "h1::text, h2::text, or h3 a::attr(title)",
        "price": "price-like text or .price* classes",
        "link": "a::attr(href)",
        "image": "img::attr(src)",
    }

    count = len(Selector(text=html).css(container))
    return {
        "page_type": "auto_detected_listing",
        "summary": (
            f"Found {count} repeating items using '{container}'. "
            f"Extracting titles, prices, links, and images. Goal: {goal}"
        ),
        "item_container": container,
        "fields": display_fields,
        "_dynamic": True,
    }


from webapp.extraction import apply_extraction_plan


def _absolutize_item_urls(item: dict[str, Any], base_url: str) -> dict[str, Any]:
    for key in ("link", "image", "url"):
        value = item.get(key)
        if isinstance(value, str) and value and not value.startswith(("http://", "https://")):
            item[key] = urljoin(base_url, value)
    return item


def smart_analyze_html(*, html: str, url: str, goal: str) -> dict[str, Any]:
    """Analyze HTML without any external AI API."""
    root = Selector(text=html)

    for pattern in KNOWN_PATTERNS:
        container = pattern["item_container"]
        if len(root.css(container)) >= MIN_ITEMS:
            items = apply_extraction_plan(html, pattern)
            if items:
                items = [_absolutize_item_urls(i, url) for i in items]
                return {
                    **pattern,
                    "items": items,
                    "ai_provider": "smart",
                    "ai_model": "pattern-match",
                }

    plan = _build_dynamic_plan(html, url, goal)
    container = plan.get("item_container")
    items: list[dict[str, Any]] = []

    if container:
        sel = Selector(text=html)
        for node_sel in sel.css(container):
            node = node_sel.root
            item = _extract_from_node(node, url)
            if item:
                items.append(_absolutize_item_urls(item, url))

    if not items and not container:
        items = apply_extraction_plan(html, {
            "item_container": None,
            "fields": {"title": "h1::text", "description": "p::text"},
        })

    return {
        "page_type": plan.get("page_type"),
        "summary": plan.get("summary"),
        "item_container": plan.get("item_container"),
        "fields": plan.get("fields"),
        "items": items,
        "ai_provider": "smart",
        "ai_model": "heuristic-v1",
    }


async def scrape_with_smart(url: str, goal: str = "main structured content") -> dict[str, Any]:
    from webapp.fetcher import fetch_page

    page = await fetch_page(url)
    result = smart_analyze_html(html=page.html, url=page.final_url, goal=goal)

    sel = Selector(text=page.html)
    return {
        "mode": "ai",
        "url": page.final_url,
        "requested_url": page.requested_url,
        "status_code": page.status_code,
        "title": (sel.css("title::text").get() or "").strip(),
        "goal": goal,
        "page_type": result.get("page_type"),
        "summary": result.get("summary"),
        "ai_provider": result.get("ai_provider"),
        "ai_model": result.get("ai_model"),
        "extraction_plan": {
            "item_container": result.get("item_container"),
            "fields": result.get("fields"),
        },
        "items": result.get("items", []),
        "item_count": len(result.get("items", [])),
    }
