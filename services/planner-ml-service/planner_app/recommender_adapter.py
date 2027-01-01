"""ML recommender adapter + PostgreSQL pool for saved plans, history & feedback."""
import csv
import json
import os
from pathlib import Path
import re
from statistics import median
import unicodedata

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from ml.src.service import RecommendationRequest, RecommendationService
from shared.http_hardening import InvalidCriteria

from .feedback_ranker import get_feedback_adjustments

ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / "data" / "processed").is_dir()),
    Path(__file__).resolve().parents[1],
)

BASE_CITIES = {
    "Marrakech": ("marrakech", "marrakesh", "مراكش"),
    "Rabat": ("rabat", "الرباط"),
    "Casablanca": ("casablanca", "الدار البيضاء"),
    "Fès": ("fès", "fes", "fez", "فاس"),
    "Tanger": ("tanger", "tangier", "طنجة"),
    "Agadir": ("agadir", "أكادير", "اكادير"),
    "Meknès": ("meknès", "meknes", "مكناس"),
}


def _normalized(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def search_key(value: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    folded = folded.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return _normalized(folded)


class PlannerEngine:
    def __init__(self, root: Path = ROOT):
        self.ml = RecommendationService()
        self.city_aliases_map = {k: tuple(v) for k, v in BASE_CITIES.items()}
        self.cities: dict[int, tuple[str, str]] = {}
        communes_path = root / "data/processed/morocco_commune_assignments.csv"
        if communes_path.exists():
            with communes_path.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    if row["commune"] in {"Ceuta", "Melilla"}:
                        continue
                    label = row["commune"]
                    aliases = tuple(filter(None, (_normalized(label), _normalized(row.get("name_ar", "")))))
                    self.city_aliases_map[label] = tuple(dict.fromkeys((*self.city_aliases_map.get(label, ()), *aliases)))
                    self.cities[int(row["place_id"])] = (label, f"OSM:relation/{row['osm_relation_id']}:PostGIS")

        osm_tags_by_id: dict[int, tuple[str | None, dict]] = {}
        osm_path = root / "rag/data/processed/national_osm_tags.json"
        if osm_path.exists():
            osm_data = json.loads(osm_path.read_text(encoding="utf-8"))
            for row in osm_data.get("places", []):
                tags = row.get("tags") or {}
                filtered = {
                    key: str(tags[key]).strip().lower()
                    for key in ("fee", "wheelchair", "access", "toilets:wheelchair")
                    if key in tags and tags[key] is not None
                }
                if filtered:
                    osm_tags_by_id[int(row["place_id"])] = (row.get("external_id"), filtered)

        corpus = json.loads((root / "rag/data/processed/national_tourism_corpus_documentary.json").read_text(encoding="utf-8"))
        self.places: dict[int, dict] = {}
        for row in sorted(corpus["places"], key=lambda r: r["place_id"]):
            pid = row["place_id"]
            city, src = self.cities.get(pid, (None, None))
            desc = " ".join((row.get("description") or "").split())
            excerpt = desc if len(desc) <= 150 else (desc[:150].rsplit(" ", 1)[0] + "…")
            osm_ext, osm_tags = osm_tags_by_id.get(pid, (None, {}))
            matched_tags = osm_tags if (osm_ext and osm_ext == row.get("external_id")) else {}
            self.places[pid] = {
                **row,
                "city": city,
                "city_source": src,
                "description_excerpt": excerpt or None,
                "osm_tags": matched_tags,
            }

        self.pool = ConnectionPool(
            open=False,
            min_size=0,
            max_size=4,
            timeout=3,
            check=ConnectionPool.check_connection,
            kwargs={
                "row_factory": dict_row,
                "connect_timeout": 3,
                "options": "-c statement_timeout=5000",
                "host": os.getenv("PGHOST", "127.0.0.1"),
                "port": os.getenv("PGPORT", "5433"),
                "dbname": os.getenv("PGDATABASE", "smarttourism"),
                "user": os.getenv("PGUSER", "svc_planner_ml"),
            },
        )

    def open(self):
        self.pool.open()

    def close(self):
        self.pool.close()

    def db_healthy(self) -> bool:
        try:
            with self.pool.connection(timeout=1) as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except psycopg.Error:
            return False

    def city_label(self, city: str | None) -> str | None:
        if city is None:
            return None
        if "\x00" in city:
            raise InvalidCriteria("Invalid search text")
        target = search_key(city)
        for label, aliases in self.city_aliases_map.items():
            if any(target == search_key(alias) for alias in aliases):
                return label
        raise InvalidCriteria("City filter has no confirmed mapping")

    def city_center(self, city_name: str | None) -> tuple[float, float] | None:
        if not city_name:
            return None
        try:
            label = self.city_label(city_name)
        except InvalidCriteria:
            return None
        rows = [p for p in self.places.values() if label and p.get("city") == label]
        if not rows:
            return None
        return (
            median(float(p["latitude"]) for p in rows),
            median(float(p["longitude"]) for p in rows),
        )

    def check_categories(self, categories):
        if set(categories) - set(self.ml.recommender.categories):
            raise InvalidCriteria("Unknown catalogue category")

    def recommend(self, payload) -> dict:
        self.check_categories([*payload.categories, *(payload.category_weights or {})])
        city = self.city_label(payload.city)
        latitude, longitude = payload.latitude, payload.longitude
        reference = "user_coordinates"
        if latitude is None:
            city_rows = [p for p in self.places.values() if city and p["city"] == city]
            if not city_rows:
                raise InvalidCriteria("Provide coordinates or a city with confirmed catalogue places")
            latitude = median(p["latitude"] for p in city_rows)
            longitude = median(p["longitude"] for p in city_rows)
            reference = "median_of_confirmed_city_records"
        ranked = self.ml.recommend(
            RecommendationRequest(
                latitude,
                longitude,
                payload.categories,
                radius_km=payload.radius_km,
                top_n=len(self.places) if city else payload.limit,
                category_weights=payload.category_weights,
                diversity=payload.diversity,
            )
        )["recommendations"]
        if city:
            ranked = [row for row in ranked if self.cities.get(row["id"], (None,))[0] == city]
        adjustments = get_feedback_adjustments(self.pool)
        adjusted_scores: dict[int, tuple[float, float]] = {}
        any_feedback_applied = False
        if adjustments:
            for row in ranked:
                adj = float(adjustments.get(row["id"], 0.0))
                if adj != 0.0:
                    any_feedback_applied = True
                raw_score = float(row["ranking_score"])
                adjusted_scores[row["id"]] = (round(raw_score + adj, 6), adj)
            if any_feedback_applied:
                ranked = sorted(
                    ranked,
                    key=lambda r: (-adjusted_scores[r["id"]][0], r["id"]),
                )
        items = []
        for rank, row in enumerate(ranked[: payload.limit], 1):
            city_data = self.cities.get(row["id"], (None, None))
            catalogue = self.places.get(row["id"], {})
            score, feedback_adj = adjusted_scores.get(row["id"], (row["ranking_score"], 0.0))
            explanation_parts = [
                f"Catégorie du catalogue : {row['category']}.",
                f"Distance à vol d’oiseau depuis la référence : {row['distance_km']:.2f} km.",
            ]
            if row.get("documentary_score"):
                explanation_parts.append("Documentation de référence disponible.")
            if feedback_adj != 0.0:
                explanation_parts.append(f"Ajustement retours utilisateurs : {feedback_adj:+.3f}.")
            item = {
                **row,
                "place_id": row["id"],
                "rank": rank,
                "score": score,
                "city": city_data[0],
                "city_source": city_data[1],
                "description_excerpt": catalogue.get("description_excerpt"),
                "explanation": " ".join(explanation_parts),
            }
            if feedback_adj != 0.0:
                item["feedback_adjustment"] = feedback_adj
            items.append(item)
        limitations = ["city_limited_to_confirmed_catalogue_records"] if city else []
        if len(items) < payload.limit:
            limitations.append("fewer_matches_than_requested")
        return {"items": items, "limitations": limitations, "reference": reference}
