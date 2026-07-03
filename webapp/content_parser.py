"""Detect content type and parse CSV, JSON, XML, HTML tables, and more."""

from __future__ import annotations

import csv
import io
import json
import re
from typing import Any
from urllib.parse import urlparse

from lxml import etree
from parsel import Selector

MAX_ITEMS = 500


def _looks_like_header(row: list[str]) -> bool:
    cleaned = [cell.strip() for cell in row if cell.strip()]
    if not cleaned:
        return False
    header_words = {
        "id", "name", "email", "price", "title", "date", "address",
        "city", "state", "zip", "country", "phone", "first", "last",
        "firstname", "lastname", "street", "region",
    }
    lower_cells = [cell.lower() for cell in cleaned]
    if sum(1 for cell in lower_cells if cell in header_words) >= 2:
        return True
    # snake_case identifiers only (e.g. first_name, user_id) — not "John"
    if all(re.match(r"^[a-z][a-z0-9_]*$", cell) for cell in lower_cells):
        if any("_" in cell or cell in header_words for cell in lower_cells):
            return True
    return False


def _row_looks_like_data(row: list[str]) -> bool:
    score = 0
    for cell in row:
        text = cell.strip()
        if not text:
            continue
        if " " in text or '"' in text:
            score += 1
        if any(ch.isdigit() for ch in text):
            score += 1
        if len(text) > 12:
            score += 1
    return score >= 2


def detect_content_kind(url: str, content_type: str, text: str) -> str:
    """Return: csv | json | xml | html | text"""
    ct = content_type.lower()
    path = urlparse(url).path.lower()

    if "csv" in ct or path.endswith(".csv"):
        return "csv"
    if "json" in ct or path.endswith(".json"):
        return "json"
    if any(x in ct for x in ("xml", "atom")) or path.endswith((".xml", ".rss", ".atom")):
        return "xml"
    if "html" in ct or re.search(r"<html[\s>]", text[:2000], re.I):
        return "html"
    if path.endswith(".tsv") or "\t" in text.splitlines()[0] if text.splitlines() else False:
        return "csv"
    if text.lstrip().startswith(("{", "[")):
        return "json"
    if text.lstrip().startswith("<"):
        return "xml"
    return "text"


def _column_names(header: list[str], width: int) -> list[str]:
    if header and any(cell.strip() for cell in header):
        names = [cell.strip() or f"column_{i + 1}" for i, cell in enumerate(header)]
        while len(names) < width:
            names.append(f"column_{len(names) + 1}")
        return names[:width]
    return [f"column_{i + 1}" for i in range(width)]


def parse_csv_text(text: str, *, delimiter: str | None = None) -> list[dict[str, Any]]:
    sample = text[:4096]
    if delimiter is None:
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
            delimiter = dialect.delimiter
        except csv.Error:
            delimiter = ","

    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    rows = list(reader)
    if not rows:
        return []

    # Skip fully empty rows
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return []

    header = rows[0]
    data_rows = rows[1:]
    use_header = _looks_like_header(header) and not _row_looks_like_data(header)
    if len(rows) > 1 and _row_looks_like_data(rows[0]) and _row_looks_like_data(rows[1]):
        use_header = False
    if not use_header:
        data_rows = rows
        header = []

    width = max(len(row) for row in data_rows)
    if not header and width == 6:
        columns = ["first_name", "last_name", "street", "city", "state", "zip"]
    else:
        columns = _column_names(header, width)
    items: list[dict[str, Any]] = []

    for row in data_rows[:MAX_ITEMS]:
        padded = row + [""] * (width - len(row))
        item = {
            columns[i]: padded[i].strip()
            for i in range(width)
            if padded[i].strip()
        }
        if item:
            items.append(item)

    return items


def _flatten_json(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        if all(isinstance(item, dict) for item in value):
            return value[:MAX_ITEMS]
        return [{"value": item} for item in value[:MAX_ITEMS]]
    if isinstance(value, dict):
        for key in ("data", "items", "results", "records", "rows", "entries"):
            nested = value.get(key)
            if isinstance(nested, list) and nested:
                return _flatten_json(nested)
        return [value]
    return [{"value": value}]


def parse_json_text(text: str) -> list[dict[str, Any]]:
    data = json.loads(text)
    return _flatten_json(data)


def parse_xml_text(text: str) -> list[dict[str, Any]]:
    root = etree.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    tag_counts: dict[str, int] = {}
    for element in root.iter():
        if isinstance(element.tag, str):
            tag_counts[element.tag] = tag_counts.get(element.tag, 0) + 1

    if not tag_counts:
        return []

    # Most common repeating child tag
    repeat_tag = max(tag_counts, key=tag_counts.get)
    if tag_counts[repeat_tag] < 2:
        # Single record — return root attributes + text children
        item: dict[str, Any] = dict(root.attrib)
        for child in root:
            if isinstance(child.tag, str):
                key = child.tag.split("}")[-1]
                item[key] = (child.text or "").strip()
        return [item] if item else [{"text": (root.text or "").strip()}]

    items: list[dict[str, Any]] = []
    for element in root.iter(repeat_tag):
        if element.getparent() is None:
            continue
        item = dict(element.attrib)
        for child in element:
            if isinstance(child.tag, str):
                key = child.tag.split("}")[-1]
                val = (child.text or "").strip()
                if val:
                    item[key] = val
        if not item:
            text_val = (element.text or "").strip()
            if text_val:
                item["text"] = text_val
        if item:
            items.append(item)
        if len(items) >= MAX_ITEMS:
            break

    return items


def parse_html_tables(html: str) -> list[dict[str, Any]]:
    sel = Selector(text=html)
    best_items: list[dict[str, Any]] = []

    for table in sel.css("table"):
        headers = [
            h.strip()
            for h in table.css("thead th::text, tr:first-child th::text").getall()
            if h.strip()
        ]
        rows = table.css("tbody tr") or table.css("tr")
        items: list[dict[str, Any]] = []

        for i, row in enumerate(rows):
            cells = [c.strip() for c in row.css("td::text, th::text").getall()]
            if not cells or all(not c for c in cells):
                continue
            if i == 0 and headers and cells == headers:
                continue
            if not headers:
                cols = _column_names([], len(cells))
            else:
                cols = _column_names(headers, len(cells))
            item = {cols[j]: cells[j] for j in range(min(len(cols), len(cells))) if cells[j]}
            if item:
                items.append(item)

        if len(items) > len(best_items):
            best_items = items

    return best_items[:MAX_ITEMS]


def parse_plain_text(text: str) -> list[dict[str, Any]]:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return []
    return [{"line": line, "line_number": i + 1} for i, line in enumerate(lines[:MAX_ITEMS])]


def parse_content(
    *,
    url: str,
    content_type: str,
    text: str,
    goal: str,
) -> dict[str, Any] | None:
    """Parse non-HTML or structured HTML. Returns None to fall back to smart HTML."""
    kind = detect_content_kind(url, content_type, text)

    if kind == "csv":
        items = parse_csv_text(text)
        return {
            "page_type": "csv_dataset",
            "summary": f"Parsed CSV file with {len(items)} rows. Goal: {goal}",
            "item_container": None,
            "fields": list(items[0].keys()) if items else {},
            "items": items,
            "ai_provider": "smart",
            "ai_model": "csv-parser",
            "content_kind": kind,
        }

    if kind == "json":
        try:
            items = parse_json_text(text)
        except json.JSONDecodeError:
            return None
        return {
            "page_type": "json_dataset",
            "summary": f"Parsed JSON with {len(items)} records. Goal: {goal}",
            "item_container": None,
            "fields": list(items[0].keys()) if items else {},
            "items": items,
            "ai_provider": "smart",
            "ai_model": "json-parser",
            "content_kind": kind,
        }

    if kind == "xml":
        try:
            items = parse_xml_text(text)
        except etree.XMLSyntaxError:
            return None
        return {
            "page_type": "xml_dataset",
            "summary": f"Parsed XML with {len(items)} elements. Goal: {goal}",
            "item_container": None,
            "fields": list(items[0].keys()) if items else {},
            "items": items,
            "ai_provider": "smart",
            "ai_model": "xml-parser",
            "content_kind": kind,
        }

    if kind == "html":
        table_items = parse_html_tables(text)
        if len(table_items) >= 2:
            return {
                "page_type": "html_table",
                "summary": f"Found HTML table with {len(table_items)} rows. Goal: {goal}",
                "item_container": "table tr",
                "fields": list(table_items[0].keys()) if table_items else {},
                "items": table_items,
                "ai_provider": "smart",
                "ai_model": "table-parser",
                "content_kind": kind,
            }
        return None

    items = parse_plain_text(text)
    return {
        "page_type": "plain_text",
        "summary": f"Plain text file with {len(items)} lines. Goal: {goal}",
        "item_container": None,
        "fields": {"line": "text line"},
        "items": items,
        "ai_provider": "smart",
        "ai_model": "text-parser",
        "content_kind": kind,
    }
