"""Generic single-page scraper. AI-powered selector discovery can plug in here later."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx
from parsel import Selector

USER_AGENT = (
    "AI-Scrapy-WebApp/0.1 (+https://github.com/abedassi2001/scrapy-AI-Upgrade)"
)
MAX_LINKS = 100
MAX_IMAGES = 50
MAX_PARAGRAPHS = 30
MAX_HEADINGS_PER_LEVEL = 20


class ScrapeError(Exception):
    pass


def _validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ScrapeError("URL must start with http:// or https://")
    if not parsed.netloc:
        raise ScrapeError("URL is missing a hostname")
    return url.strip()


def _host_is_blocked(hostname: str) -> bool:
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror as exc:
        raise ScrapeError(f"Could not resolve hostname: {hostname}") from exc

    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
        ):
            return True
    return False


async def scrape_url(url: str, custom_selectors: dict[str, str] | None = None) -> dict:
    """Fetch a URL and extract common page elements."""
    url = _validate_url(url)
    hostname = urlparse(url).hostname
    if hostname and _host_is_blocked(hostname):
        raise ScrapeError("Scraping local or private network URLs is not allowed")

    headers = {"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"}

    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=30.0,
            headers=headers,
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException as exc:
        raise ScrapeError("Request timed out after 30 seconds") from exc
    except httpx.RequestError as exc:
        raise ScrapeError(f"Could not fetch URL: {exc}") from exc

    content_type = response.headers.get("content-type", "")
    if "html" not in content_type.lower() and response.text[:15].lower().find("<html") == -1:
        raise ScrapeError(
            f"URL did not return HTML (content-type: {content_type or 'unknown'})"
        )

    base_url = str(response.url)
    sel = Selector(text=response.text)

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
        "url": base_url,
        "requested_url": url,
        "status_code": response.status_code,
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
