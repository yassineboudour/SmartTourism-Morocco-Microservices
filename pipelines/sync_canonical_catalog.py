"""Synchronize derived catalogue CSVs from the canonical documentary corpus.

Canonical sources (already aligned on 2,952 IDs with PostgreSQL and reviewed_context.json):
- rag/data/processed/national_tourism_corpus_documentary.json
- rag/data/processed/national_osm_ids.csv
- ml/data/processed/places_ml.csv

Derived files rewritten atomically in --apply mode (without touching data/raw/):
- data/processed/morocco_tourist_catalog.csv
- data/processed/morocco_tourist_places.csv (nodes)
- data/processed/morocco_tourist_areas.csv (ways and relations)
"""
from __future__ import annotations

import argparse
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORPUS_PATH = ROOT / "rag" / "data" / "processed" / "national_tourism_corpus_documentary.json"
OSM_IDS_PATH = ROOT / "rag" / "data" / "processed" / "national_osm_ids.csv"
PLACES_ML_PATH = ROOT / "ml" / "data" / "processed" / "places_ml.csv"
CATALOG_PATH = ROOT / "data" / "processed" / "morocco_tourist_catalog.csv"
PLACES_PATH = ROOT / "data" / "processed" / "morocco_tourist_places.csv"
AREAS_PATH = ROOT / "data" / "processed" / "morocco_tourist_areas.csv"
COMMUNES_PATH = ROOT / "data" / "processed" / "morocco_commune_assignments.csv"

CATALOG_COLUMNS = ("external_id", "name", "category", "latitude", "longitude", "source")
COORD_TOLERANCE = 1e-6


def _load_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [
            {k: v.replace("\r\n", "\n") if isinstance(v, str) else v for k, v in row.items()}
            for row in csv.DictReader(handle)
        ]


def _write_csv_atomic(path: Path, columns: tuple[str, ...], rows: list[dict[str, object]]) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)


def _coords_close(a_lat: float, a_lon: float, b_lat: float, b_lon: float) -> bool:
    return (
        math.isfinite(a_lat)
        and math.isfinite(a_lon)
        and math.isfinite(b_lat)
        and math.isfinite(b_lon)
        and abs(a_lat - b_lat) <= COORD_TOLERANCE
        and abs(a_lon - b_lon) <= COORD_TOLERANCE
    )


def load_canonical_records(root: Path = ROOT) -> tuple[list[dict[str, object]], list[str]]:
    errors: list[str] = []
    corpus_data = json.loads((root / "rag/data/processed/national_tourism_corpus_documentary.json").read_text(encoding="utf-8"))
    corpus_rows = corpus_data["places"]
    osm_rows = _load_csv(root / "rag/data/processed/national_osm_ids.csv")
    ml_rows = _load_csv(root / "ml/data/processed/places_ml.csv")

    if len(corpus_rows) != len(osm_rows) or len(corpus_rows) != len(ml_rows):
        errors.append(
            f"Tailles canoniques incohérentes: corpus={len(corpus_rows)}, osm={len(osm_rows)}, ml={len(ml_rows)}"
        )

    corpus_by_id = {int(r["place_id"]): r for r in corpus_rows}
    osm_by_id = {int(r["id"]): r for r in osm_rows}
    ml_by_id = {int(r["id"]): r for r in ml_rows}

    if len(corpus_by_id) != len(corpus_rows):
        errors.append("Doublons place_id dans le corpus documentaire")
    if len(osm_by_id) != len(osm_rows):
        errors.append("Doublons id dans national_osm_ids.csv")
    if len(ml_by_id) != len(ml_rows):
        errors.append("Doublons id dans places_ml.csv")
    if set(corpus_by_id) != set(osm_by_id) or set(corpus_by_id) != set(ml_by_id):
        errors.append("Ensembles d'identifiants divergents entre corpus, osm et ml")
        return [], errors

    records: list[dict[str, object]] = []
    seen_ext: set[str] = set()
    for pid in sorted(corpus_by_id):
        c = corpus_by_id[pid]
        o = osm_by_id[pid]
        m = ml_by_id[pid]
        ext = str(o["external_id"]).strip()
        if c.get("external_id") and str(c["external_id"]).strip() != ext:
            errors.append(f"external_id divergent pour place_id={pid}")
        if ext in seen_ext:
            errors.append(f"external_id dupliqué: {ext}")
        seen_ext.add(ext)

        name_c, name_o, name_m = str(c["name"]).strip(), str(o["name"]).strip(), str(m["name"]).strip()
        if not (name_c == name_o == name_m):
            errors.append(f"Nom divergent entre sources canoniques pour id={pid}")
        if str(c["category"]).strip() != str(m["category"]).strip():
            errors.append(f"Catégorie divergente entre sources canoniques pour id={pid}")

        c_lat, c_lon = float(c["latitude"]), float(c["longitude"])
        m_lat, m_lon = float(m["latitude"]), float(m["longitude"])
        if not _coords_close(c_lat, c_lon, m_lat, m_lon):
            errors.append(f"Coordonnées divergentes entre corpus et ml pour id={pid}")
        if not (-90.0 <= m_lat <= 90.0 and -180.0 <= m_lon <= 180.0):
            errors.append(f"Coordonnées hors WGS84 pour id={pid}")

        records.append({
            "id": pid,
            "external_id": ext,
            "name": name_m,
            "category": str(m["category"]).strip(),
            "latitude": m["latitude"].strip(),
            "longitude": m["longitude"].strip(),
            "source": "OpenStreetMap",
        })

    return records, errors


def apply_sync(root: Path = ROOT) -> int:
    records, errors = load_canonical_records(root)
    if errors:
        for err in errors:
            print(f"ERREUR: {err}")
        return 1

    def strip_id(row: dict[str, object]) -> dict[str, object]:
        return {col: row[col] for col in CATALOG_COLUMNS}

    catalog_rows = sorted(
        (strip_id(r) for r in records),
        key=lambda r: str(r["external_id"]),
    )
    node_rows = [r for r in catalog_rows if str(r["external_id"]).startswith("node/")]
    area_rows = [r for r in catalog_rows if not str(r["external_id"]).startswith("node/")]

    if len(node_rows) + len(area_rows) != len(catalog_rows):
        print("ERREUR: partition node/area incohérente")
        return 1

    _write_csv_atomic(root / "data/processed/morocco_tourist_catalog.csv", CATALOG_COLUMNS, catalog_rows)
    _write_csv_atomic(root / "data/processed/morocco_tourist_places.csv", CATALOG_COLUMNS, node_rows)
    _write_csv_atomic(root / "data/processed/morocco_tourist_areas.csv", CATALOG_COLUMNS, area_rows)
    print(
        f"Synchronisation canonique appliquée: catalog={len(catalog_rows)}, "
        f"places(nodes)={len(node_rows)}, areas(ways/relations)={len(area_rows)}"
    )
    return 0


def validate_all(root: Path = ROOT) -> list[str]:
    records, errors = load_canonical_records(root)
    if errors:
        return errors

    expected_by_ext = {str(r["external_id"]): r for r in records}
    valid_ids = {int(r["id"]) for r in records}

    catalog = _load_csv(root / "data/processed/morocco_tourist_catalog.csv")
    places = _load_csv(root / "data/processed/morocco_tourist_places.csv")
    areas = _load_csv(root / "data/processed/morocco_tourist_areas.csv")
    communes = _load_csv(root / "data/processed/morocco_commune_assignments.csv")

    for label, rows in (("catalog", catalog), ("places", places), ("areas", areas)):
        exts = [r["external_id"].strip() for r in rows]
        if len(exts) != len(set(exts)):
            errors.append(f"Doublons external_id dans {label}")

    cat_by_ext = {r["external_id"].strip(): r for r in catalog}
    pa_by_ext = {r["external_id"].strip(): r for r in places + areas}

    if set(cat_by_ext) != set(expected_by_ext):
        missing = sorted(set(expected_by_ext) - set(cat_by_ext))
        extra = sorted(set(cat_by_ext) - set(expected_by_ext))
        errors.append(f"catalog external_id désynchronisé (manquants={len(missing)}, en trop={len(extra)})")

    if set(pa_by_ext) != set(cat_by_ext):
        missing = sorted(set(cat_by_ext) - set(pa_by_ext))
        extra = sorted(set(pa_by_ext) - set(cat_by_ext))
        errors.append(f"places+areas désynchronisé vs catalog (manquants={len(missing)}, en trop={len(extra)})")

    name_diffs = cat_diffs = coord_diffs = 0
    for ext, exp in expected_by_ext.items():
        actual = cat_by_ext.get(ext)
        if not actual:
            continue
        if actual["name"].strip() != str(exp["name"]):
            name_diffs += 1
        if actual["category"].strip() != str(exp["category"]):
            cat_diffs += 1
        if not _coords_close(
            float(actual["latitude"]),
            float(actual["longitude"]),
            float(exp["latitude"]),
            float(exp["longitude"]),
        ):
            coord_diffs += 1

    if name_diffs or cat_diffs or coord_diffs:
        errors.append(
            f"Divergences catalog vs canonique: name={name_diffs}, category={cat_diffs}, coord={coord_diffs}"
        )

    # Check commune assignments integrity
    comm_by_id: dict[int, dict[str, str]] = {}
    for row in communes:
        pid = int(row["place_id"])
        if pid in comm_by_id:
            errors.append(f"Doublon place_id dans commune_assignments: {pid}")
        if pid not in valid_ids:
            errors.append(f"place_id orphelin dans commune_assignments: {pid}")
        if row["commune"] == "Al Machouar Stinia":
            errors.append(f"Commune non normalisée Al Machouar Stinia pour place_id={pid}")
        comm_by_id[pid] = row

    for pid in (487, 576, 1367, 1384):
        if comm_by_id.get(pid, {}).get("commune") != "Meknès":
            errors.append(f"Monument majeur de Meknès (id={pid}) non rattaché à Meknès")

    for pid, expected_city in ((555, "Rabat"), (2049, "Rabat"), (1612, "Essaouira"), (2129, "Tarfaya")):
        if comm_by_id.get(pid, {}).get("commune") != expected_city:
            errors.append(f"Lieu côtier (id={pid}) non rattaché à {expected_city}")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Synchronise et vérifie le catalogue canonique SmartTourism.")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Vérifie l'alignement canonique sans écrire.")
    group.add_argument("--apply", action="store_true", help="Réécrit atomiquement les CSV dérivés.")
    args = parser.parse_args()

    if args.apply:
        return apply_sync()

    errors = validate_all()
    if errors:
        for err in errors:
            print(f"ERREUR: {err}")
        return 1
    print("Catalogue canonique synchronisé (2 952 lieux, 0 divergence, communes cohérentes).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
