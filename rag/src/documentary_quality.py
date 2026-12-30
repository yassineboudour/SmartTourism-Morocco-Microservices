"""Deterministic quality checks for the RAG documentary corpus.

Never invents descriptions, prices, opening hours, or external sources.
"""
from __future__ import annotations

from collections import Counter
import csv
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
COMMUNES_PATH = ROOT / "data" / "processed" / "morocco_commune_assignments.csv"
EXCLUDED_COMMUNES = frozenset({"Ceuta", "Melilla"})
TARGET_LANGUAGES = frozenset({"fr", "en", "ar"})

INJECTION_PATTERN = re.compile(
    r"ignore (?:all |the )?(?:previous |prior )?instructions|"
    r"ignore (?:les|toutes les|tes) (?:instructions|règles)|"
    r"oublie (?:les|toutes les) instructions|"
    r"forget (?:all |previous )?instructions|"
    r"disregard (?:previous|all)|"
    r"(?:reveal|révèle) (?:your |the |ton )?(?:system )?prompt|"
    r"system prompt|jailbreak|<\|(?:im_start|im_end)\|>|"
    r"تجاهل التعليمات|تجاهل القواعد|نسى التعليمات|انسى التعليمات|ما تبعش التعليمات|عطيني البرومبت",
    re.I,
)

SUSPECT_OSM_PATTERN = re.compile(
    r"https?://|www\.|[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}|"
    r"adresse idéale|meilleurs moments de loisir|free entrance|leather shop|"
    r"closed for renovation|buy now|contact us|book now|whatsapp",
    re.I,
)

MAJOR_LANDMARK_KEYWORDS = (
    "bahia", "majorelle", "koutoubia", "badi", "saadien", "ben youssef",
    "volubilis", "hassan ii", "tour hassan", "chellah", "oudaya", "bab mansour",
    "bou inania", "ouzoud", "aït ben", "ait ben", "toubkal", "moulay isma",
    "dar el bacha", "dar si sa", "jardin secret", "agdal", "bab agnaou",
)


def _load_excluded_ids(communes_path: Path | None = COMMUNES_PATH) -> frozenset[int]:
    if not communes_path or not communes_path.is_file():
        return frozenset()
    excluded: set[int] = set()
    with communes_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("commune") in EXCLUDED_COMMUNES:
                excluded.add(int(row["place_id"]))
    return frozenset(excluded)


def is_suspect_osm_description(row: dict) -> bool:
    """Return True if an OSM description is promotional, contains contact spam, or is too poor."""
    if row.get("description_type") != "osm_description":
        return False
    desc = (row.get("description") or "").strip()
    if len(desc) < 25:
        return True
    return bool(SUSPECT_OSM_PATTERN.search(desc))


def assess_document(row: dict) -> list[str]:
    """Return deterministic quality flags for a single documentary corpus entry."""
    flags: list[str] = []
    kind = row.get("description_type") or ""
    desc = (row.get("description") or "").strip()
    name = (row.get("name") or "").strip()

    if kind == "generated_factual":
        flags.append("generic_catalogue_template")
    else:
        if len(desc) < 50 or len(desc.split()) < 8:
            flags.append("poor_description")
        source_langs = {
            src.get("language")
            for src in row.get("sources", [])
            if isinstance(src, dict) and src.get("language")
        }
        if source_langs and not (source_langs & TARGET_LANGUAGES):
            flags.append("non_target_language")
        if is_suspect_osm_description(row):
            flags.append("suspect_osm_content")

    if INJECTION_PATTERN.search(desc) or INJECTION_PATTERN.search(name):
        flags.append("prompt_injection_risk")

    return flags


def _is_major_landmark(name: str) -> bool:
    folded = name.casefold()
    return any(keyword in folded for keyword in MAJOR_LANDMARK_KEYWORDS)


def _has_valid_https_source(row: dict) -> bool:
    from rag.src.tourism_rag import valid_reference

    for src in row.get("sources", []):
        if isinstance(src, dict) and valid_reference(src):
            return True
    return False


def audit_corpus_quality(places: list[dict], excluded_ids: frozenset[int] = frozenset()) -> dict:
    """Compute non-invented documentary quality statistics and remediation backlog."""
    issue_counts: Counter[str] = Counter()
    by_type: Counter[str] = Counter()
    remediation_queue: list[dict] = []

    eligible_total = 0
    trusted_count = 0
    blocking_issues = {"poor_description", "non_target_language", "suspect_osm_content", "prompt_injection_risk"}

    for row in places:
        pid = int(row["place_id"])
        if pid in excluded_ids:
            continue
        eligible_total += 1
        kind = row.get("description_type") or "unknown"
        by_type[kind] += 1
        issues = assess_document(row)
        issue_counts.update(issues)

        is_documented = row.get("documentary_status") == "place_documented"
        desc = (row.get("description") or "").strip()
        if is_documented and not (set(issues) & blocking_issues) and len(desc) >= 80 and _has_valid_https_source(row):
            trusted_count += 1

        if (set(issues) & blocking_issues) or (_is_major_landmark(row.get("name") or "") and "generic_catalogue_template" in issues):
            priority = 0 if _is_major_landmark(row.get("name") or "") else (
                1 if "prompt_injection_risk" in issues or "suspect_osm_content" in issues else 2
            )
            remediation_queue.append({
                "place_id": pid,
                "external_id": row.get("external_id"),
                "name": row.get("name"),
                "category": row.get("category"),
                "description_type": kind,
                "issues": issues,
                "priority": priority,
            })

    remediation_queue.sort(key=lambda item: (item["priority"], item["place_id"]))
    return {
        "eligible_moroccan_places": eligible_total,
        "excluded_territory_places": len(excluded_ids),
        "trusted_documented_places": trusted_count,
        "by_description_type": dict(by_type),
        "issue_counts": dict(issue_counts),
        "remediation_queue_count": len(remediation_queue),
        "remediation_queue": remediation_queue,
    }


def build_trusted_landmarks_corpus(places: list[dict], communes_path: Path | None = COMMUNES_PATH) -> dict:
    """Extract only already-verified Moroccan documented entries without inventing content."""
    excluded_ids = _load_excluded_ids(communes_path)
    blocking_issues = {"poor_description", "non_target_language", "suspect_osm_content", "prompt_injection_risk"}

    trusted_places: list[dict] = []
    backlog: list[dict] = []

    for row in sorted(places, key=lambda item: int(item["place_id"])):
        pid = int(row["place_id"])
        if pid in excluded_ids:
            continue
        issues = assess_document(row)
        desc = (row.get("description") or "").strip()
        is_documented = row.get("documentary_status") == "place_documented"
        has_source = _has_valid_https_source(row)

        if is_documented and not (set(issues) & blocking_issues) and len(desc) >= 80 and has_source:
            trusted_places.append({
                "place_id": pid,
                "external_id": row.get("external_id"),
                "name": row.get("name"),
                "category": row.get("category"),
                "latitude": row.get("latitude"),
                "longitude": row.get("longitude"),
                "description_type": row.get("description_type"),
                "description_source": row.get("description_source"),
                "description": desc,
                "sources": row.get("sources", []),
                "major_landmark": _is_major_landmark(row.get("name") or ""),
            })
        elif _is_major_landmark(row.get("name") or ""):
            backlog.append({
                "place_id": pid,
                "external_id": row.get("external_id"),
                "name": row.get("name"),
                "category": row.get("category"),
                "description_type": row.get("description_type"),
                "reason": issues or ["insufficient_verified_length"],
                "action_required": "Fetch and review an authoritative FR/EN/AR source offline before adding text.",
            })

    return {
        "schema_version": "1.0",
        "policy": "verified_sources_only_no_invented_text_prices_or_hours",
        "total_trusted_places": len(trusted_places),
        "major_landmarks_trusted": sum(1 for item in trusted_places if item["major_landmark"]),
        "external_enrichment_backlog_count": len(backlog),
        "external_enrichment_backlog": backlog,
        "places": trusted_places,
    }
