"""Web frontend API for AI-Scrapy."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from webapp.scraper import ScrapeError, scrape_url

STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(
    title="AI-Scrapy",
    description="Paste a URL, scrape the page. AI selector discovery coming soon.",
    version="0.1.0",
)

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class ScrapeRequest(BaseModel):
    url: str = Field(..., min_length=4, examples=["https://books.toscrape.com/"])
    selectors: dict[str, str] | None = Field(
        default=None,
        description="Optional CSS selectors, e.g. {'price': 'p.price_color::text'}",
    )


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/scrape")
async def scrape(request: ScrapeRequest) -> dict:
    try:
        return await scrape_url(request.url, request.selectors)
    except ScrapeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
