"""Shared selector application logic."""

from __future__ import annotations

from typing import Any

from parsel import Selector


def normalize_field_value(values: list[str]) -> str | list[str] | None:
    cleaned = [value.strip() for value in values if value and str(value).strip()]
    if not cleaned:
        return None
    if len(cleaned) == 1:
        return cleaned[0]
    return cleaned


def apply_extraction_plan(html: str, plan: dict[str, Any]) -> list[dict[str, Any]]:
    selector = Selector(text=html)
    fields: dict[str, str] = plan.get("fields") or {}
    container = plan.get("item_container")
    items: list[dict[str, Any]] = []

    if container:
        nodes = selector.css(container)
        for node in nodes:
            item: dict[str, Any] = {}
            for name, css in fields.items():
                value = normalize_field_value(node.css(css).getall())
                if value is not None:
                    item[name] = value
            if item:
                items.append(item)
    else:
        item: dict[str, Any] = {}
        for name, css in fields.items():
            value = normalize_field_value(selector.css(css).getall())
            if value is not None:
                item[name] = value
        if item:
            items.append(item)

    return items
