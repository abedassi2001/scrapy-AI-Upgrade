"""AI-powered HTML analysis and selector extraction."""

from __future__ import annotations

import json
import os
import re
from typing import Any

import httpx
from parsel import Selector

from webapp.extraction import apply_extraction_plan
from webapp.fetcher import fetch_page

MAX_HTML_FOR_AI = 14_000


class AIExtractionError(Exception):
    pass


EXTRACTION_PROMPT = """You are a web scraping expert. Analyze the HTML from {url} and return JSON only.

User wants to extract: {goal}

Identify the main repeating content on the page (products, articles, quotes, listings, etc.)
and provide CSS selectors compatible with Parsel/Scrapy.

Return this exact JSON shape:
{{
  "page_type": "short label e.g. product_listing, article, quotes_page",
  "summary": "one sentence about what this page contains",
  "item_container": "CSS selector for each repeating item wrapper, or null if single item page",
  "fields": {{
    "field_name": "CSS selector using ::text or ::attr(href) or ::attr(src) etc"
  }}
}}

Rules:
- Use real class names and tags from the HTML provided.
- Prefer stable selectors (classes, semantic tags) over brittle ones.
- Include 3-8 useful fields (title, price, link, image, author, date, description, etc.) when present.
- item_container should match each logical row/card/article on the page.
- Field selectors are relative to item_container when it is set.
- Return valid JSON only, no markdown fences.

HTML:
{html}
"""


def _strip_html_for_ai(html: str) -> str:
    cleaned = re.sub(r"<script[\s\S]*?</script>", "", html, flags=re.IGNORECASE)
    cleaned = re.sub(r"<style[\s\S]*?</style>", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"<!--[\s\S]*?-->", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:MAX_HTML_FOR_AI]


def _parse_json_response(text: str) -> dict[str, Any]:
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence:
        text = fence.group(1).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise AIExtractionError(f"AI returned invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise AIExtractionError("AI response must be a JSON object")
    return data


def _provider_config() -> tuple[str, dict[str, str]]:
    provider = os.getenv("AI_PROVIDER", "openai").strip().lower()
    configs = {
        "openai": {
            "api_key_env": "OPENAI_API_KEY",
            "base_url": os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        },
        "groq": {
            "api_key_env": "GROQ_API_KEY",
            "base_url": "https://api.groq.com/openai/v1",
            "model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
        },
        "gemini": {
            "api_key_env": "GEMINI_API_KEY",
            "base_url": "https://generativelanguage.googleapis.com/v1beta",
            "model": os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
        },
        "ollama": {
            "api_key_env": "",
            "base_url": os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            "model": os.getenv("OLLAMA_MODEL", "llama3.2"),
        },
    }
    if provider not in configs:
        raise AIExtractionError(
            f"Unknown AI_PROVIDER '{provider}'. Use: openai, groq, gemini, ollama"
        )
    return provider, configs[provider]


async def _call_openai_compatible(
    *,
    api_key: str,
    base_url: str,
    model: str,
    prompt: str,
) -> str:
    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(
            f"{base_url.rstrip('/')}/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.1,
                "response_format": {"type": "json_object"},
            },
        )
    if response.status_code != 200:
        raise AIExtractionError(
            f"AI API error ({response.status_code}): {response.text[:300]}"
        )
    payload = response.json()
    return payload["choices"][0]["message"]["content"]


async def _call_gemini(*, api_key: str, model: str, prompt: str) -> str:
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent?key={api_key}"
    )
    async with httpx.AsyncClient(timeout=90.0) as client:
        response = await client.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            },
        )
    if response.status_code != 200:
        raise AIExtractionError(
            f"Gemini API error ({response.status_code}): {response.text[:300]}"
        )
    payload = response.json()
    try:
        return payload["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError) as exc:
        raise AIExtractionError("Unexpected Gemini response format") from exc


async def _call_ollama(*, base_url: str, model: str, prompt: str) -> str:
    async with httpx.AsyncClient(timeout=120.0) as client:
        response = await client.post(
            f"{base_url.rstrip('/')}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "format": "json",
            },
        )
    if response.status_code != 200:
        raise AIExtractionError(
            f"Ollama error ({response.status_code}): {response.text[:300]}"
        )
    payload = response.json()
    return payload["message"]["content"]


async def ask_ai_for_selectors(
    *,
    url: str,
    html: str,
    goal: str,
) -> dict[str, Any]:
    provider, config = _provider_config()
    prompt = EXTRACTION_PROMPT.format(
        url=url,
        goal=goal,
        html=_strip_html_for_ai(html),
    )

    if provider in ("openai", "groq"):
        api_key = os.getenv(config["api_key_env"], "").strip()
        if not api_key:
            raise AIExtractionError(
                f"Set {config['api_key_env']} in your environment or .env file"
            )
        raw = await _call_openai_compatible(
            api_key=api_key,
            base_url=config["base_url"],
            model=config["model"],
            prompt=prompt,
        )
    elif provider == "gemini":
        api_key = os.getenv(config["api_key_env"], "").strip()
        if not api_key:
            raise AIExtractionError("Set GEMINI_API_KEY in your environment or .env file")
        raw = await _call_gemini(
            api_key=api_key,
            model=config["model"],
            prompt=prompt,
        )
    else:
        raw = await _call_ollama(
            base_url=config["base_url"],
            model=config["model"],
            prompt=prompt,
        )

    plan = _parse_json_response(raw)
    plan["ai_provider"] = provider
    plan["ai_model"] = config["model"]
    return plan


async def _ollama_is_available() -> bool:
    import os

    base = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            response = await client.get(f"{base.rstrip('/')}/api/tags")
            return response.status_code == 200
    except httpx.HTTPError:
        return False


def _has_paid_api_key(provider: str) -> bool:
    keys = {
        "openai": "OPENAI_API_KEY",
        "groq": "GROQ_API_KEY",
        "gemini": "GEMINI_API_KEY",
    }
    env_name = keys.get(provider)
    return bool(env_name and os.getenv(env_name, "").strip())


async def _resolve_provider() -> str:
    provider = os.getenv("AI_PROVIDER", "smart").strip().lower()
    if provider in ("smart", "free", "heuristic"):
        return "smart"
    if provider == "auto":
        if await _ollama_is_available():
            return "ollama"
        return "smart"
    if provider == "ollama":
        return "ollama"
    if provider in ("openai", "groq", "gemini") and _has_paid_api_key(provider):
        return provider
    return "smart"


async def scrape_with_ai(url: str, goal: str = "main structured content") -> dict[str, Any]:
    from urllib.parse import urlparse

    from webapp.content_parser import parse_content

    page = await fetch_page(url)
    provider = await _resolve_provider()

    parsed = parse_content(
        url=page.final_url,
        content_type=page.content_type,
        text=page.text,
        goal=goal,
    )

    if parsed and parsed.get("items"):
        plan_meta = parsed
        items = parsed["items"]
    elif provider == "smart":
        from webapp.smart_extractor import smart_analyze_html

        plan_meta = smart_analyze_html(
            html=page.text,
            url=page.final_url,
            goal=goal,
        )
        items = plan_meta.get("items", [])
    else:
        os.environ["AI_PROVIDER"] = provider
        plan_meta = await ask_ai_for_selectors(
            url=page.final_url,
            html=page.text,
            goal=goal,
        )
        items = apply_extraction_plan(page.text, plan_meta)

    sel = Selector(text=page.text)
    title = (sel.css("title::text").get() or "").strip()
    if not title:
        title = urlparse(page.final_url).path.rsplit("/", 1)[-1] or page.final_url

    return {
        "mode": "ai",
        "url": page.final_url,
        "requested_url": page.requested_url,
        "status_code": page.status_code,
        "title": title,
        "goal": goal,
        "page_type": plan_meta.get("page_type"),
        "summary": plan_meta.get("summary"),
        "ai_provider": plan_meta.get("ai_provider"),
        "ai_model": plan_meta.get("ai_model"),
        "content_kind": plan_meta.get("content_kind", "html"),
        "extraction_plan": {
            "item_container": plan_meta.get("item_container"),
            "fields": plan_meta.get("fields"),
        },
        "items": items,
        "item_count": len(items),
    }
