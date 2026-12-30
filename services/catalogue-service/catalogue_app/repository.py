"""Lightweight read-only catalogue & PostGIS repository (no PyTorch, no pandas)."""
import csv
import json
import os
from pathlib import Path
import re
import unicodedata

import httpx
import psycopg
from psycopg_pool import ConnectionPool

from shared.http_hardening import DependencyUnavailable, InvalidCriteria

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


def normalized(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def search_key(value: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    folded = folded.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return normalized(folded)


def _load_communes(root: Path) -> tuple[list[dict], dict[str, tuple[str, ...]]]:
    cities = {k: tuple(v) for k, v in BASE_CITIES.items()}
    path = root / "data/processed/morocco_commune_assignments.csv"
    assignments: list[dict] = []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                if row["commune"] in {"Ceuta", "Melilla"}:
                    continue
                assignments.append(row)
                label = row["commune"]
                aliases = tuple(filter(None, (normalized(label), normalized(row.get("name_ar", "")))))
                cities[label] = tuple(dict.fromkeys((*cities.get(label, ()), *aliases)))
    return assignments, cities


def _extract_observations(corpus: dict, osm: dict) -> dict[int, dict]:
    """Extract verified OSM factual tags (fee, access, wheelchair)."""
    osm_by_id = {row["place_id"]: row for row in osm.get("places", [])}
    allowed = {
        "fee": {"yes", "no"},
        "access": {"yes", "no", "limited", "private", "permissive"},
        "wheelchair": {"yes", "no", "limited"},
        "toilets:wheelchair": {"yes", "no", "limited"},
    }
    out: dict[int, dict] = {}
    extracted_at = osm.get("extracted_at") or osm.get("updated_at") or "unknown"
    for row in corpus.get("places", []):
        pid = row["place_id"]
        osm_row = osm_by_id.get(pid)
        if not osm_row or osm_row.get("external_id") != row.get("external_id"):
            continue
        tags = osm_row.get("tags") or {}
        facts = []
        for key, valid_values in allowed.items():
            val = str(tags.get(key, "")).strip().lower()
            if val in valid_values:
                facts.append({"key": key, "value": val})
        if facts and row.get("external_id"):
            out[pid] = {
                "facts": facts,
                "extracted": str(extracted_at),
                "url": f"https://www.openstreetmap.org/{row['external_id']}",
            }
    return out


class CatalogueRepository:
    def __init__(self, settings, root: Path = ROOT):
        self.settings = settings
        directory = root / "rag/data/processed"
        corpus = json.loads((directory / "national_tourism_corpus_documentary.json").read_text(encoding="utf-8"))
        osm = json.loads((directory / "national_osm_tags.json").read_text(encoding="utf-8"))
        assignments, self.city_aliases_map = _load_communes(root)
        observed = _extract_observations(corpus, osm)

        self.cities: dict[int, tuple[str, str]] = {}
        osm_tags = {row["place_id"]: row for row in osm.get("places", [])}
        for row in corpus["places"]:
            pid = row["place_id"]
            locality = (row.get("description_facts") or {}).get("locality", {})
            values = [(locality.get("value"), locality.get("source"))]
            osm_row = osm_tags.get(pid, {})
            if osm_row.get("external_id") == row.get("external_id") and row.get("external_id"):
                values.append((osm_row.get("tags", {}).get("addr:city"), "OSM:addr:city"))
            candidates: dict[str, str] = {}
            conflicting = False
            for val, src in values:
                if not val:
                    continue
                lbl = normalized(val)
                latin = normalized(re.sub(r"[^A-Za-zÀ-ÖØ-öø-ÿ ]", " ", val))
                matches = {
                    city
                    for city, aliases in self.city_aliases_map.items()
                    if lbl in aliases or (latin in aliases and re.search(r"[\u0600-\u06ff\u2d30-\u2d7f]", val))
                }
                if not matches:
                    conflicting = True
                for city in matches:
                    candidates.setdefault(city, src or "catalogue")
            if len(candidates) == 1 and not conflicting:
                self.cities[pid] = next(iter(candidates.items()))

        for a in assignments:
            self.cities.setdefault(
                int(a["place_id"]),
                (a["commune"], f"OSM:relation/{a['osm_relation_id']}:PostGIS"),
            )

        self.places: dict[int, dict] = {}
        self.search_names: dict[int, str] = {}
        for row in sorted(corpus["places"], key=lambda r: r["place_id"]):
            pid = row["place_id"]
            city, source = self.cities.get(pid, (None, None))
            desc = " ".join((row.get("description") or "").split())
            excerpt = desc if len(desc) <= 150 else (desc[:150].rsplit(" ", 1)[0] + "…")
            self.places[pid] = {
                **row,
                "osm_observation": observed.get(pid),
                "city": city,
                "city_source": source,
                "description_excerpt": excerpt or None,
            }
            self.search_names[pid] = search_key(row["name"])

        reviewed_path = directory.parent / "reviewed_context.json"
        if reviewed_path.exists():
            for note in json.loads(reviewed_path.read_text(encoding="utf-8")):
                place = self.places.get(note["place_id"])
                if place and all(note[k] == place[k] for k in ("external_id", "wikidata_id", "name")):
                    place["reviewed_context"] = note

        self.pool = ConnectionPool(
            kwargs={
                "autocommit": True,
                "connect_timeout": 3,
                "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
                "host": os.getenv("PGHOST", "127.0.0.1"),
                "port": os.getenv("PGPORT", "5433"),
                "dbname": os.getenv("PGDATABASE", "smarttourism"),
                "user": os.getenv("PGUSER", "svc_catalogue"),
            },
            min_size=0,
            max_size=4,
            timeout=3,
            open=False,
            check=ConnectionPool.check_connection,
        )

    def open(self):
        self.pool.open()

    def close(self):
        self.pool.close()

    @staticmethod
    def _check_text(*values):
        for value in values:
            if value and "\x00" in value:
                raise InvalidCriteria("Invalid search text")

    def city_label(self, city: str | None) -> str | None:
        if city is None:
            return None
        self._check_text(city)
        target = search_key(city)
        for label, aliases in self.city_aliases_map.items():
            if any(target == search_key(alias) for alias in aliases):
                return label
        raise InvalidCriteria("City filter has no confirmed mapping")

    def catalogue(self, *, q: str | None, category: str | None, city: str | None, limit: int, offset: int) -> dict:
        self._check_text(q, category)
        city = self.city_label(city)
        raw_q = (q or "").strip()
        query = search_key(raw_q)
        if raw_q and not query:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}
        matches = [
            p
            for pid, p in self.places.items()
            if (not query or query in self.search_names[pid])
            and (not category or category.casefold() == p["category"].casefold())
            and (not city or city == p["city"])
        ]
        return {"items": matches[offset : offset + limit], "total": len(matches), "limit": limit, "offset": offset}

    def catalogue_filters(self) -> dict:
        cities = sorted({p["city"] for p in self.places.values() if p["city"]})
        return {
            "categories": sorted({p["category"] for p in self.places.values()}),
            "cities": cities,
            "city_aliases": {
                city: list(self.city_aliases_map[city]) for city in cities if city in self.city_aliases_map
            },
        }

    def map_places(self, south: float, west: float, north: float, east: float, category: str | None, limit: int):
        self._check_text(category)
        try:
            with self.pool.connection() as conn:
                rows = conn.execute(
                    """
                    SELECT t.id, t.latitude, t.longitude FROM tourist_places t
                    LEFT JOIN place_categories c ON c.id = t.category_id
                    WHERE t.latitude BETWEEN %s AND %s AND t.longitude BETWEEN %s AND %s
                      AND (%s::text IS NULL OR lower(c.name) = lower(%s))
                    ORDER BY ST_Distance(t.location,
                       ST_SetSRID(ST_MakePoint(%s,%s),4326)::geography) NULLS LAST, t.id
                    LIMIT %s
                    """,
                    (south, north, west, east, category, category, (west + east) / 2, (south + north) / 2, limit),
                ).fetchall()
        except psycopg.Error as error:
            raise DependencyUnavailable("PostGIS unavailable") from error
        return [
            {**self.places[pid], "latitude": lat, "longitude": lon}
            for pid, lat, lon in rows
            if pid in self.places
        ]

    def nearby(self, latitude: float, longitude: float, radius_km: float, limit: int):
        try:
            with self.pool.connection() as conn:
                rows = conn.execute(
                    """
                    WITH ref AS (
                      SELECT ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography AS pos
                    )
                    SELECT id, ST_Distance(location, ref.pos) / 1000 AS distance_km
                    FROM tourist_places CROSS JOIN ref
                    WHERE ST_DWithin(location, ref.pos, %s)
                    ORDER BY distance_km, id LIMIT %s
                    """,
                    (longitude, latitude, radius_km * 1000, limit),
                ).fetchall()
        except psycopg.Error as error:
            raise DependencyUnavailable("PostGIS unavailable") from error
        return [{**self.places[pid], "distance_km": distance} for pid, distance in rows if pid in self.places]

    @staticmethod
    def _historical(table: str, row: dict) -> dict:
        data = dict(row)
        data["historical"] = True
        if table == "government_hotels":
            data["freshness_note"] = f"Annuaire officiel de {data['reference_year']}; ouverture et coordonnées actuelles à vérifier."
        elif table == "government_travel_agencies":
            year = data.get("recorded_year") or "date non renseignée"
            data["freshness_note"] = f"Annuaire officiel historique ({year}); activité et coordonnées actuelles à vérifier."
        elif table == "government_tourist_guides":
            data["freshness_note"] = "Annuaire officiel historique sans date fiable; activité actuelle à vérifier."
        else:
            date = data.get("year") or data.get("period") or "date historique"
            data["value"] = float(data["value"])
            data["freshness_note"] = f"Valeur statistique historique ({date}); ne décrit pas la fréquentation actuelle."
        return data

    @staticmethod
    def _like(value: str) -> str:
        CatalogueRepository._check_text(value)
        return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

    def _government_page(self, table, columns, where, params, limit, offset, order):
        clause = " AND ".join(where) if where else "TRUE"
        try:
            with self.pool.connection() as conn:
                total = conn.execute(f"SELECT count(*) FROM {table} WHERE {clause}", params).fetchone()[0]
                rows = conn.execute(
                    f"SELECT {', '.join(columns)} FROM {table} WHERE {clause} "
                    f"ORDER BY {order} LIMIT %s OFFSET %s",
                    (*params, limit, offset),
                ).fetchall()
        except psycopg.Error as error:
            raise DependencyUnavailable("Government directory unavailable") from error
        return {
            "items": [self._historical(table, dict(zip(columns, row))) for row in rows],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    def government_hotels(self, q, province, classification, limit, offset):
        self._check_text(q, province, classification)
        where, params = [], []
        if q:
            where.append("(name ILIKE %s ESCAPE '\\' OR COALESCE(address, '') ILIKE %s ESCAPE '\\')")
            params.extend([self._like(q), self._like(q)])
        if province:
            where.append("province = %s")
            params.append(province)
        if classification:
            where.append("classification = %s")
            params.append(classification)
        columns = ["id", "province", "name", "classification", "email", "phone", "fax", "address", "reference_year", "source_file"]
        return self._government_page("government_hotels", columns, where, params, limit, offset, "name, id")

    def government_agencies(self, q, city, limit, offset):
        self._check_text(q, city)
        where, params = [], []
        if q:
            where.append("(name ILIKE %s ESCAPE '\\' OR address ILIKE %s ESCAPE '\\')")
            params.extend([self._like(q), self._like(q)])
        if city:
            where.append("city = %s")
            params.append(city)
        columns = ["id", "name", "address", "city", "contact_details", "approval", "recorded_year", "source_file"]
        return self._government_page("government_travel_agencies", columns, where, params, limit, offset, "name, id")

    def government_guides(self, q, city, category, limit, offset):
        self._check_text(q, city, category)
        where, params = [], []
        publish = bool(self.settings.publish_guide_names)
        if publish and q:
            where.append("(last_name ILIKE %s ESCAPE '\\' OR COALESCE(first_name, '') ILIKE %s ESCAPE '\\')")
            params.extend([self._like(q), self._like(q)])
        if city:
            where.append("city = %s")
            params.append(city)
        if category:
            where.append("category = %s")
            params.append(category)
        if publish:
            columns = ["id", "last_name", "first_name", "city", "category", "working_language", "source_file"]
            return self._government_page("government_tourist_guides", columns, where, params, limit, offset, "last_name, first_name, id")
        columns = ["id", "city", "category", "working_language"]
        page = self._government_page("government_tourist_guides", columns, where, params, limit, offset, "city, category, id")
        page["items"] = [{**row, "first_name": None, "last_name": "Guide", "source_file": "historical"} for row in page["items"]]
        return page

    def government_statistics(self, indicator, dimension, year, limit, offset):
        self._check_text(indicator, dimension)
        where, params = [], []
        if indicator:
            where.append("indicator = %s")
            params.append(indicator)
        if dimension:
            where.append("dimension_value ILIKE %s ESCAPE '\\'")
            params.append(self._like(dimension))
        if year is not None:
            where.append("year = %s")
            params.append(year)
        columns = ["id", "indicator", "dimension_value", "year", "period", "value", "unit", "is_aggregate", "source_file"]
        return self._government_page("government_tourism_statistics", columns, where, params, limit, offset, "indicator, year DESC NULLS LAST, period DESC NULLS LAST, id")

    def government_record(self, table: str, record_id: int):
        publish = bool(self.settings.publish_guide_names)
        columns = {
            "government_hotels": ["id", "province", "name", "classification", "email", "phone", "fax", "address", "reference_year", "source_file"],
            "government_travel_agencies": ["id", "name", "address", "city", "contact_details", "approval", "recorded_year", "source_file"],
            "government_tourist_guides": (
                ["id", "last_name", "first_name", "city", "category", "working_language", "source_file"]
                if publish else ["id", "city", "category", "working_language"]
            ),
            "government_tourism_statistics": ["id", "indicator", "dimension_value", "year", "period", "value", "unit", "is_aggregate", "source_file"],
        }.get(table)
        if columns is None:
            raise ValueError("Unknown government dataset")
        try:
            with self.pool.connection() as conn:
                row = conn.execute(f"SELECT {', '.join(columns)} FROM {table} WHERE id = %s", (record_id,)).fetchone()
        except psycopg.Error as error:
            raise DependencyUnavailable("Government directory unavailable") from error
        if not row:
            return None
        record = self._historical(table, dict(zip(columns, row)))
        if table == "government_tourist_guides" and not publish:
            record.update({"first_name": None, "last_name": "Guide", "source_file": "historical"})
        return record

    def travel_filters(self):
        queries = {
            "hotel_provinces": "SELECT DISTINCT province FROM government_hotels WHERE province IS NOT NULL ORDER BY 1",
            "hotel_classifications": "SELECT DISTINCT classification FROM government_hotels WHERE classification IS NOT NULL ORDER BY 1",
            "agency_cities": "SELECT DISTINCT city FROM government_travel_agencies ORDER BY 1",
            "guide_cities": "SELECT DISTINCT city FROM government_tourist_guides ORDER BY 1",
            "guide_categories": "SELECT DISTINCT category FROM government_tourist_guides ORDER BY 1",
            "statistic_indicators": "SELECT DISTINCT indicator FROM government_tourism_statistics ORDER BY 1",
        }
        try:
            with self.pool.connection() as conn:
                return {key: [row[0] for row in conn.execute(query).fetchall()] for key, query in queries.items()}
        except psycopg.Error as error:
            raise DependencyUnavailable("Government directory unavailable") from error

    def _probe_peer(self, url: str) -> dict | None:
        if not url:
            return None
        try:
            with httpx.Client(timeout=1.5) as client:
                r = client.get(f"{url}/ready")
                return {"ok": r.status_code == 200, "body": r.json() if r.headers.get("content-type", "").startswith("application/json") else {}}
        except (httpx.HTTPError, ValueError):
            return {"ok": False, "body": {}}

    def health(self) -> dict:
        try:
            with self.pool.connection(timeout=1) as conn:
                conn.execute("SELECT 1").fetchone()
            db = True
        except psycopg.Error:
            db = False

        planner_probe = self._probe_peer(self.settings.planner_ml_url)
        rag_probe = self._probe_peer(self.settings.ai_rag_url)
        auth_probe = self._probe_peer(self.settings.auth_service_url)

        recommender_ok = bool(planner_probe["ok"]) if planner_probe is not None else False
        ollama_ok = bool(rag_probe["body"].get("ollama", False)) if rag_probe is not None else False
        return {
            "api": "ok",
            "postgresql": db,
            "ollama": ollama_ok,
            "recommender": recommender_ok,
            "status": "ok" if db and ollama_ok else "degraded",
            "services": {
                "auth": auth_probe["ok"] if auth_probe is not None else None,
                "catalogue": db,
                "planner_ml": recommender_ok if planner_probe is not None else None,
                "ai_rag": rag_probe["ok"] if rag_probe is not None else None,
            },
        }
