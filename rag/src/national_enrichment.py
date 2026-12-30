"""Reusable helpers for the national RAG documentation pipeline."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

LANGUAGE_PRIORITY = ("fr", "en", "ar")
WIKIPEDIA_LICENSE = {
    "name": "CC BY-SA 4.0",
    "url": "https://creativecommons.org/licenses/by-sa/4.0/",
    "attribution": "Contributeurs de Wikipédia",
}
WIKIDATA_LICENSE = {
    "name": "CC0 1.0",
    "url": "https://creativecommons.org/publicdomain/zero/1.0/",
    "attribution": "Contributeurs de Wikidata",
}
OSM_LICENSE = {
    "name": "ODbL 1.0",
    "url": "https://opendatacommons.org/licenses/odbl/1-0/",
    "attribution": "© contributeurs OpenStreetMap",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json_atomic(path: Path, value: Any) -> None:
    """Write JSON without leaving a truncated checkpoint after interruption."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(path)


def chunks(values: Iterable[Any], size: int) -> Iterable[list[Any]]:
    batch: list[Any] = []
    for value in values:
        batch.append(value)
        if len(batch) == size:
            yield batch
            batch = []
    if batch:
        yield batch


def parse_wikipedia_tag(value: str | None) -> tuple[str, str] | None:
    """Parse the documented OSM ``language:title`` wikipedia tag."""
    if value and value.startswith(("https://", "http://")):
        from urllib.parse import unquote, urlparse

        parsed = urlparse(value)
        match = re.fullmatch(r"([a-z][a-z0-9-]{1,11})\.wikipedia\.org", parsed.netloc.lower())
        if match and parsed.path.startswith("/wiki/"):
            title = unquote(parsed.path.removeprefix("/wiki/")).replace("_", " ").strip()
            return (match.group(1), title) if title else None
    if not value or ":" not in value:
        return None
    language, title = value.split(":", 1)
    language = language.strip().lower()
    title = title.strip().replace("_", " ")
    if not re.fullmatch(r"[a-z][a-z0-9-]{1,11}", language) or not title:
        return None
    return language, title


def preferred_wikidata_text(entity: dict[str, Any], field: str) -> tuple[str | None, str | None]:
    values = entity.get(field) or {}
    for language in LANGUAGE_PRIORITY:
        value = (values.get(language) or {}).get("value")
        if value and value.strip():
            return value.strip(), language
    return None, None


def preferred_sitelink(entity: dict[str, Any]) -> tuple[str, str] | None:
    sitelinks = entity.get("sitelinks") or {}
    for language in LANGUAGE_PRIORITY:
        title = (sitelinks.get(f"{language}wiki") or {}).get("title")
        if title:
            return language, title
    return None


def osm_description(tags: dict[str, str]) -> tuple[str | None, str | None]:
    for key, language in (("description:fr", "fr"), ("description", None),
                          ("description:en", "en"), ("description:ar", "ar")):
        value = tags.get(key)
        if value and value.strip():
            return value.strip(), language
    return None, None


def wikipedia_url(language: str, title: str) -> str:
    from urllib.parse import quote

    return f"https://{language}.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}"


def factual_osm_summary(tags: dict[str, str]) -> dict[str, Any]:
    """Return factual metadata, never generated promotional prose."""
    allowed = (
        "historic", "tourism", "amenity", "natural", "heritage", "religion",
        "denomination", "architect", "start_date", "opening_hours", "fee",
        "wheelchair", "website", "operator", "addr:city", "addr:street",
    )
    return {key: tags[key] for key in allowed if tags.get(key)}
