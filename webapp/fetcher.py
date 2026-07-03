"""Shared HTTP fetch utilities for the webapp."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

import httpx

USER_AGENT = (
    "AI-Scrapy-WebApp/0.2 (+https://github.com/abedassi2001/scrapy-AI-Upgrade)"
)


class ScrapeError(Exception):
    pass


class FetchedPage:
    def __init__(
        self,
        *,
        requested_url: str,
        final_url: str,
        status_code: int,
        html: str,
        content_type: str,
    ) -> None:
        self.requested_url = requested_url
        self.final_url = final_url
        self.status_code = status_code
        self.html = html
        self.content_type = content_type


def validate_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise ScrapeError("URL must start with http:// or https://")
    if not parsed.netloc:
        raise ScrapeError("URL is missing a hostname")
    return url.strip()


def host_is_blocked(hostname: str) -> bool:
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


async def fetch_page(url: str) -> FetchedPage:
    url = validate_url(url)
    hostname = urlparse(url).hostname
    if hostname and host_is_blocked(hostname):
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
    preview = response.text[:500].lower()
    if "html" not in content_type.lower() and "<html" not in preview:
        raise ScrapeError(
            f"URL did not return HTML (content-type: {content_type or 'unknown'})"
        )

    return FetchedPage(
        requested_url=url,
        final_url=str(response.url),
        status_code=response.status_code,
        html=response.text,
        content_type=content_type,
    )
