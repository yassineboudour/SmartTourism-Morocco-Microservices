"""RAG retrieval, extractive fallback, Ollama probe & semantic readiness."""
from contextlib import nullcontext
from math import cos, hypot, radians
import os
from pathlib import Path
import re
from threading import Lock
import unicodedata

import psycopg
from psycopg_pool import ConnectionPool
import requests

from ml.src.service import RecommendationService
from rag.src.llm import Ollama
from rag.src.national_enrichment import read_json
from rag.src.semantic import DIMENSION, MODEL, REVISION, SemanticSearch, load_model
from rag.src.targeted_retrieval import TargetedRetrieval
from rag.src.tourism_assistant import TourismAssistant, confirmed_cities
from rag.src.tourism_intent import commune_assignments
from rag.src.tourism_rag import TourismRAG, normalized
from shared.http_hardening import DependencyUnavailable, InvalidCriteria

ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / "data" / "processed").is_dir()),
    Path(__file__).resolve().parents[1],
)


def search_key(value: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    folded = folded.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return normalized(folded)


class Search:
    def __init__(self, pool, places=None):
        self.pool = pool
        self.places = places or {}
        self.model = None
        self.model_unavailable = False
        self.lock = Lock()
        self.alias_ids: dict[str, set[int]] = {}
        for place in self.places.values():
            for alias in place.get("search_aliases", []):
                key = search_key(alias)
                if len(key) >= 6 and len(key.split()) >= 2:
                    self.alias_ids.setdefault(key, set()).add(place["place_id"])

    def named_place(self, question: str) -> int | None:
        words = " " + search_key(question) + " "
        matches: set[int] = set()
        for alias, ids in self.alias_ids.items():
            if " " + alias + " " in words:
                matches.update(ids)
        return next(iter(matches)) if len(matches) == 1 else None

    def reviewed_location(self, question: str):
        prefix = r"(?:ou (?:se trouve|est|se situe)|where is|اين (?:يقع|يوجد)|فين كاين)"
        match = re.fullmatch(prefix + r" (?:le |the )?(.+)", search_key(question))
        if not match:
            return None
        target = self.named_place(question)
        place = self.places.get(target)
        if not place or not place.get("reviewed_context"):
            return None
        if match[1] not in {search_key(alias) for alias in place["search_aliases"]}:
            return None
        return place

    def attach_review(self, rows):
        for row in rows:
            place = self.places.get(row["place_id"])
            if place and place.get("reviewed_context") and row.get("name") == place["name"]:
                row["reviewed_context"] = place["reviewed_context"]
        return rows

    def search(self, question: str, **filters):
        if self.model_unavailable:
            return self.lexical(question, **filters)
        if self.model is None:
            with self.lock:
                if self.model_unavailable:
                    return self.lexical(question, **filters)
                if self.model is None:
                    try:
                        self.model = load_model()
                    except (OSError, RuntimeError, ImportError):
                        self.model_unavailable = True
                        return self.lexical(question, **filters)
        with self.pool.connection() as conn:
            results = SemanticSearch(conn, self.model).search(question, **filters)
        if not results:
            return self.lexical(question, **filters)
        target = self.named_place(question) if filters.get("match_names", True) else None
        if target is not None:
            results.sort(key=lambda result: result["place_id"] != target)
        return self.attach_review(results)

    def lexical(self, question: str, *, limit=5, category=None, city=None, near=None, **_):
        query = set(search_key(question).split())
        ranked = []
        for row in self.places.values():
            if category and category != row["category"] or city and search_key(city) != search_key(row.get("city") or ""):
                continue
            if near:
                lat, lon, meters = near
                distance = 111_195 * hypot(row["latitude"] - lat, (row["longitude"] - lon) * cos(radians(lat)))
                if distance > meters:
                    continue
            aliases = [row["name"], *row.get("search_aliases", [])]
            if re.search(r"[\u0600-\u06ff]", row["name"]) and re.search(r"[A-Za-z]", row["name"]):
                aliases.extend(
                    (
                        re.sub(r"[\u0600-\u06ff]+", " ", row["name"]),
                        " ".join(re.findall(r"[\u0600-\u06ff]+", row["name"])),
                    )
                )
            names = [set(search_key(alias).split()) for alias in aliases if alias]
            name = max((words for words in names if words and words <= query), key=len, default=set())
            if not name:
                continue
            ranked.append({**row, "passage": row["description"], "score": len(name) / max(len(query), 1)})
        return sorted(ranked, key=lambda row: (-row["score"], row["place_id"]))[:limit]


class Evidence:
    def __init__(self, pool, places=None):
        self.pool = pool
        self.places = places or {}

    def fetch(self, ids):
        with self.pool.connection() as conn:
            rows = TargetedRetrieval(conn).fetch(ids)
        found = {row["place_id"]: row for row in rows}
        return [
            found[pid] if pid in found else {**self.places[pid], "passage": self.places[pid]["description"]}
            for pid in ids
            if pid in found or pid in self.places
        ]


class RagEngine:
    def __init__(self, settings, root: Path = ROOT):
        directory = root / "rag/data/processed"
        corpus = read_json(directory / "national_tourism_corpus_documentary.json")
        osm = read_json(directory / "national_osm_tags.json")
        self.cities = confirmed_cities(corpus, osm)
        osm_tags = {row["place_id"]: row for row in osm["places"]}
        for assignment in commune_assignments():
            self.cities.setdefault(
                int(assignment["place_id"]),
                (assignment["commune"], f"OSM:relation/{assignment['osm_relation_id']}:PostGIS"),
            )
        self.places: dict[int, dict] = {}
        for row in sorted(corpus["places"], key=lambda r: r["place_id"]):
            pid = row["place_id"]
            city, source = self.cities.get(pid, (None, None))
            tags = osm_tags.get(pid, {})
            aliases = []
            if tags.get("external_id") == row.get("external_id"):
                aliases = [tags["tags"].get(key) for key in ("name:ar", "name:fr", "name:en", "alt_name")]
            if isinstance(row.get("wikipedia"), str) and ":" in row["wikipedia"]:
                aliases.append(row["wikipedia"].split(":", 1)[1])
            self.places[pid] = {
                **row,
                "city": city,
                "city_source": source,
                "search_aliases": [a for a in aliases if isinstance(a, str) and a.strip()],
            }
        reviewed_path = directory.parent / "reviewed_context.json"
        if reviewed_path.exists():
            for note in read_json(reviewed_path):
                place = self.places[note["place_id"]]
                if any(note[key] != place[key] for key in ("external_id", "wikidata_id", "name")):
                    raise ValueError("Reviewed source no longer matches its catalogue entity")
                place["reviewed_context"] = note

        self.ml = RecommendationService()
        self.pool = ConnectionPool(
            kwargs={
                "autocommit": True,
                "connect_timeout": 3,
                "options": "-c default_transaction_read_only=on -c statement_timeout=5000",
                "host": os.getenv("PGHOST", "127.0.0.1"),
                "port": os.getenv("PGPORT", "5433"),
                "dbname": os.getenv("PGDATABASE", "smarttourism"),
                "user": os.getenv("PGUSER", "svc_ai_rag"),
            },
            min_size=0,
            max_size=4,
            timeout=3,
            open=False,
            check=ConnectionPool.check_connection,
        )
        self.llm = Ollama(timeout=settings.timeout)
        self.search_service = Search(self.pool, self.places)
        self.assistant = TourismAssistant(
            self.ml,
            TourismRAG(self.search_service, self.llm),
            Evidence(self.pool, self.places),
            self.cities,
        )

    def open(self):
        self.pool.open()

    def close(self):
        self.pool.close()

    def ollama_ready(self) -> bool:
        try:
            with requests.Session() as session:
                session.trust_env = False
                response = session.get(f"{self.llm.base_url}/api/tags", timeout=(0.3, 0.5), allow_redirects=False)
                response.raise_for_status()
                return any(model.get("name") == self.llm.model for model in response.json().get("models", []))
        except (requests.RequestException, ValueError, TypeError, KeyError):
            return False

    def db_ready(self) -> bool:
        try:
            with self.pool.connection(timeout=1) as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except psycopg.Error:
            return False

    def semantic_ready(self) -> bool:
        if getattr(self.search_service, "model_unavailable", False):
            return False
        try:
            with self.pool.connection(timeout=1) as conn:
                indexed = conn.execute(
                    "SELECT EXISTS (SELECT 1 FROM rag.semantic_passages WHERE model=%s AND revision=%s)",
                    (MODEL, REVISION),
                ).fetchone()[0]
        except psycopg.Error:
            return False
        if not indexed:
            return False
        with self.search_service.lock:
            if self.search_service.model_unavailable:
                return False
            if self.search_service.model is None:
                try:
                    self.search_service.model = load_model()
                except (OSError, RuntimeError, ImportError):
                    self.search_service.model_unavailable = True
                    return False
            model = self.search_service.model
        dim = model.get_embedding_dimension() if hasattr(model, "get_embedding_dimension") else model.get_sentence_embedding_dimension()
        return dim == DIMENSION

    def chat(self, payload) -> dict:
        if set(payload.preferences) - set(self.ml.recommender.categories):
            raise InvalidCriteria("Unknown catalogue category")
        result = self.assistant.answer(
            payload.message,
            language=payload.language,
            latitude=payload.latitude,
            longitude=payload.longitude,
            radius_km=payload.radius_km,
            preferences=payload.preferences,
            limit=payload.limit,
        )
        if result["status"] == "provider_error" or "retrieval_unavailable" in result["limitations"]:
            raise DependencyUnavailable("Tourism assistant dependency unavailable")
        return result
