"""Web frontend API for AI-Scrapy."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from webapp.ai_extractor import AIExtractionError, scrape_with_ai
from webapp.scraper import ScrapeError, scrape_url

load_dotenv(Path(__file__).parent / ".env")
load_dotenv()

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="AI-Scrapy",
    description="Paste a URL — AI discovers selectors and extracts structured data.",
    version="0.2.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ScrapeRequest(BaseModel):
    url: str = Field(..., min_length=4, examples=["https://books.toscrape.com/"])
    selectors: dict[str, str] | None = Field(
        default=None,
        description="Optional CSS selectors, e.g. {'price': 'p.price_color::text'}",
    )


class AIScrapeRequest(BaseModel):
    url: str = Field(..., min_length=4, examples=["https://books.toscrape.com/"])
    goal: str = Field(
        default="products, titles, prices, and links",
        description="What the user wants to extract from the page",
    )


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict:
    from webapp.ai_extractor import _ollama_is_available, _resolve_provider

    provider = await _resolve_provider()
    labels = {
        "smart": "free smart extraction (no API key)",
        "ollama": "ollama local AI (free)",
        "openai": "openai",
        "groq": "groq",
        "gemini": "gemini",
    }
    return {
        "status": "ok",
        "ai_provider": provider,
        "ai_configured": True,
        "ai_mode": labels.get(provider, provider),
        "ollama_available": await _ollama_is_available(),
    }


@app.post("/api/scrape")
async def scrape(request: ScrapeRequest) -> dict:
    try:
        return await scrape_url(request.url, request.selectors)
    except ScrapeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/scrape-ai")
async def scrape_ai(request: AIScrapeRequest) -> dict:
    try:
        return await scrape_with_ai(request.url, request.goal)
    except ScrapeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except AIExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
