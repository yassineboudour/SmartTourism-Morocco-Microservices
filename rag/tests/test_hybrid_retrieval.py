"""Unit and real-catalog tests for hybrid lexical + vector retrieval in Search."""
from __future__ import annotations

from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import sys
import types

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
RAG_SERVICE_PATH = ROOT / "services" / "ai-rag-service" / "rag_app" / "rag_service.py"


def _load_rag_service():
    """Load rag_service cleanly whether or not psycopg is installed locally."""
    injected: dict[str, types.ModuleType] = {}
    if importlib.util.find_spec("psycopg") is None:
        psycopg_stub = types.ModuleType("psycopg")
        psycopg_stub.Error = type("Error", (Exception,), {})
        injected["psycopg"] = psycopg_stub
    if importlib.util.find_spec("psycopg_pool") is None:
        pool_stub = types.ModuleType("psycopg_pool")
        pool_stub.ConnectionPool = type("ConnectionPool", (), {"check_connection": staticmethod(lambda *_: None)})
        injected["psycopg_pool"] = pool_stub

    previous = {name: sys.modules.get(name) for name in injected}
    sys.modules.update(injected)
    try:
        spec = importlib.util.spec_from_file_location("rag_service_hybrid_test", RAG_SERVICE_PATH)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        for name, old in previous.items():
            if old is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = old


rag_service = _load_rag_service()
Search = rag_service.Search


class FakePool:
    def connection(self):
        return nullcontext(object())


def _build_semantic_stub(rows: list[dict]):
    class StubSemanticSearch:
        def __init__(self, _conn, _model):
            pass

        def search(self, _question, **_filters):
            return [dict(r) for r in rows]

    return StubSemanticSearch


@pytest.fixture(scope="module")
def real_places() -> dict[int, dict]:
    corpus = json.loads((ROOT / "rag/data/processed/national_tourism_corpus_documentary.json").read_text(encoding="utf-8"))
    osm = json.loads((ROOT / "rag/data/processed/national_osm_tags.json").read_text(encoding="utf-8"))
    cities = rag_service.confirmed_cities(corpus, osm)
    osm_tags = {row["place_id"]: row for row in osm["places"]}
    for assignment in rag_service.commune_assignments():
        cities.setdefault(
            int(assignment["place_id"]),
            (assignment["commune"], f"OSM:relation/{assignment['osm_relation_id']}:PostGIS"),
        )
    places: dict[int, dict] = {}
    for row in sorted(corpus["places"], key=lambda r: r["place_id"]):
        pid = row["place_id"]
        city, source = cities.get(pid, (None, None))
        tags = osm_tags.get(pid, {})
        aliases = []
        if tags.get("external_id") == row.get("external_id"):
            aliases = [tags["tags"].get(key) for key in ("name:ar", "name:fr", "name:en", "alt_name")]
        if isinstance(row.get("wikipedia"), str) and ":" in row["wikipedia"]:
            aliases.append(row["wikipedia"].split(":", 1)[1])
        places[pid] = {
            **row,
            "city": city,
            "city_source": source,
            "search_aliases": [a for a in aliases if isinstance(a, str) and a.strip()],
        }
    return places


@pytest.fixture
def hybrid_search(real_places):
    engine = Search(FakePool(), real_places)
    engine.model = object()
    return engine


def test_koutoubia_outranks_semantic_drift_preserving_semantic_fields(hybrid_search, real_places, monkeypatch):
    laazama = real_places[21]
    koutoubia = real_places[59]
    semantic_rows = [
        {
            **laazama,
            "passage": "Semantic passage for Synagogue Laazama.",
            "score": 0.72,
            "documentary_status": "place_documented",
            "quality_flags": [],
        },
        {
            **koutoubia,
            "passage": "Semantic passage for Koutoubia Gardens.",
            "score": 0.52,
            "documentary_status": "place_documented",
            "quality_flags": ["from_semantic"],
        },
    ]
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub(semantic_rows))

    results = hybrid_search.search("Parle-moi de la mosquée Koutoubia à Marrakech", limit=5)

    assert results[0]["place_id"] == 59
    assert results[0]["name"] == "Koutoubia Gardens"
    assert results[0]["passage"] == "Semantic passage for Koutoubia Gardens."
    assert results[0]["quality_flags"] == ["from_semantic"]
    assert results[0]["score"] > 0.72
    assert results[1]["place_id"] == 21


def test_koutoubia_injected_when_semantic_omits_it(hybrid_search, real_places, monkeypatch):
    laazama = real_places[21]
    semantic_rows = [
        {
            **laazama,
            "passage": "Semantic passage for Synagogue Laazama.",
            "score": 0.72,
        }
    ]
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub(semantic_rows))

    results = hybrid_search.search("Parle-moi de la mosquée Koutoubia à Marrakech", limit=5)

    assert results[0]["place_id"] == 59
    assert results[0]["passage"] == real_places[59]["description"]
    assert results[1]["place_id"] == 21
    assert len(results) == 2


@pytest.mark.parametrize("query,expected_id", [
    ("Chellah", 1165),
    ("Majorelle", 47),
    ("Volubilis", 2420),
    ("Oudayas", 2527),
    ("وليلي", 2420),
    ("ماجوريل", 47),
    ("قصر الباهية", 70),
    ("من أنشأ حديقة ماجوريل؟", 47),
    ("حدثني عن موقع وليلي الأثري.", 2420),
    ("متحف الأوداية", 2527),
    ("أوداية", 2527),
    ("باهية", 70),
])
def test_landmark_queries_rank_expected_place_first(hybrid_search, real_places, monkeypatch, query, expected_id):
    # Return a distracting higher-scoring unrelated entity from semantic search
    distractor = {**real_places[21], "passage": "Distractor passage", "score": 0.85}
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub([distractor]))

    results = hybrid_search.search(query, limit=5)

    assert results
    assert results[0]["place_id"] == expected_id


@pytest.mark.parametrize("query", [
    "musées à Rabat",
    "plages à Agadir",
    "plages près d'Agadir",
    "Quels musées trouve-t-on à Marrakech ?",
    "jardins à Marrakech",
    "monuments historiques à Meknès",
    "sites archéologiques au Maroc",
    "What museums are in Marrakech?",
    "ما المتاحف الموجودة في مراكش؟",
    "Où trouver un jardin public à Marrakech ?",
    "Point de vue sur la montagne à Chefchaouen",
])
def test_general_thematic_queries_preserve_semantic_order(hybrid_search, real_places, monkeypatch, query):
    semantic_rows = [
        {**real_places[42], "passage": "First semantic hit", "score": 0.78},
        {**real_places[63], "passage": "Second semantic hit", "score": 0.71},
        {**real_places[3], "passage": "Third semantic hit", "score": 0.65},
    ]
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub(semantic_rows))

    results = hybrid_search.search(query, limit=3)

    assert [r["place_id"] for r in results] == [42, 63, 3]
    assert [r["score"] for r in results] == [0.78, 0.71, 0.65]


def test_scores_capped_at_one_and_named_honoric_landmarks_preserved(hybrid_search, real_places, monkeypatch):
    # Multi-word named place with honorific ("Tour Hassan") stays indexed (matches duplicate nodes 1496 & 2503)
    assert "tour hassan" in hybrid_search.alias_ids
    assert 2503 in hybrid_search.alias_ids["tour hassan"]
    assert hybrid_search.named_place("Where is Tour Hassan?") is None  # genuinely ambiguous in catalog
    assert hybrid_search.named_place("Où se trouve le Palais Bahia ?") == 70
    assert hybrid_search.named_place("Où trouver un jardin public ?") is None
    assert "jardin public" not in hybrid_search.alias_ids
    assert "point de vue" not in hybrid_search.alias_ids

    # All emitted scores in search() and lexical() stay <= 1.0
    distractor = {**real_places[21], "passage": "Distractor", "score": 0.60}
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub([distractor]))
    fused = hybrid_search.search("Parle-moi du Palais Bahia à Marrakech", limit=5)
    assert fused[0]["place_id"] == 70
    assert all(0.0 <= r["score"] <= 1.0 for r in fused)

    lex_rows = hybrid_search.lexical("Parle-moi du Palais Bahia à Marrakech", limit=5)
    assert lex_rows[0]["place_id"] == 70
    assert all(0.0 <= r["score"] <= 1.0 for r in lex_rows)

    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub([]))
    empty_fallback = hybrid_search.search("Parle-moi du Palais Bahia à Marrakech", limit=5)
    assert empty_fallback[0]["place_id"] == 70
    assert all(0.0 <= r["score"] <= 1.0 for r in empty_fallback)


def test_filters_strictly_exclude_non_matching_lexical_hits(hybrid_search, real_places, monkeypatch):
    semantic_rows = [{**real_places[21], "passage": "Museum hit", "score": 0.68}]
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub(semantic_rows))

    # Koutoubia Gardens (59) is a Jardin in Marrakech (~31.63, -7.99)
    by_category = hybrid_search.search(
        "Parle-moi de la mosquée Koutoubia à Marrakech",
        category="Musée",
        limit=5,
    )
    assert all(r["place_id"] != 59 for r in by_category)

    by_city = hybrid_search.search(
        "Parle-moi de la mosquée Koutoubia à Marrakech",
        city="Rabat",
        limit=5,
    )
    assert all(r["place_id"] != 59 for r in by_city)

    by_near = hybrid_search.search(
        "Parle-moi de la mosquée Koutoubia à Marrakech",
        near=(34.0209, -6.8416, 5000),  # Rabat, 5 km
        limit=5,
    )
    assert all(r["place_id"] != 59 for r in by_near)

    matching_filter = hybrid_search.search(
        "Parle-moi de la mosquée Koutoubia à Marrakech",
        city="Marrakech",
        category="Jardin",
        limit=5,
    )
    assert matching_filter[0]["place_id"] == 59


def test_alias_and_distinctive_index_invariants(hybrid_search):
    # Places with empty search_aliases (like Koutoubia Gardens) must still be indexed via name
    assert hybrid_search.named_place("Where is Koutoubia Gardens?") == 59
    # Bilingual split halves should avoid Tifinagh pollution
    assert "volubilis" in hybrid_search.distinctive_token_ids
    assert "وليلي" in hybrid_search.distinctive_token_ids

    # All distinctive tokens satisfy length and DF bounds
    for token, pids in hybrid_search.distinctive_token_ids.items():
        assert len(token) >= 5
        assert 1 <= len(pids) <= 15

    # Stopwords and major cities must NOT be indexed as distinctive tokens
    for blocked in (
        "marrakech", "rabat", "casablanca", "agadir", "tanger", "meknes", "maroc", "morocco",
        "mosquee", "jardin", "jardins", "palais", "musee", "plage", "history", "ancient",
        "tower", "palace", "garden", "gardens", "مراكش", "الرباط", "صومعه", "الاثري",
    ):
        assert blocked not in hybrid_search.distinctive_token_ids, f"Unexpected stopword indexed: {blocked}"

    # Key distinctive landmarks MUST be indexed
    for landmark in ("koutoubia", "chellah", "majorelle", "volubilis", "oudayas", "bahia", "laazama", "ouzoud", "toubkal"):
        assert landmark in hybrid_search.distinctive_token_ids, f"Missing landmark token: {landmark}"


def test_limit_match_names_city_preference_and_review_attachment(monkeypatch):
    places = {
        1: {
            "place_id": 1,
            "name": "Jardin Alkarama",
            "category": "Jardin",
            "city": "Rabat",
            "latitude": 34.02,
            "longitude": -6.84,
            "description": "Un jardin à Rabat.",
            "description_type": "encyclopedic",
            "search_aliases": [],
        },
        2: {
            "place_id": 2,
            "name": "Jardin Alkarama",
            "category": "Jardin",
            "city": "Marrakech",
            "latitude": 31.63,
            "longitude": -7.98,
            "description": "Un jardin à Marrakech.",
            "description_type": "encyclopedic",
            "search_aliases": [],
            "reviewed_context": {"context": {"fr": "Note vérifiée"}, "title": "Ref", "url": "https://www.openstreetmap.org/node/2"},
        },
        3: {
            "place_id": 3,
            "name": "Musée National",
            "category": "Musée",
            "city": "Rabat",
            "latitude": 34.02,
            "longitude": -6.84,
            "description": "Musée de Rabat.",
            "description_type": "encyclopedic",
            "search_aliases": [],
        },
    }
    search = Search(FakePool(), places)
    search.model = object()
    monkeypatch.setattr(
        rag_service,
        "SemanticSearch",
        _build_semantic_stub([{**places[3], "passage": "Semantic museum", "score": 0.90}]),
    )

    # Prefer Marrakech when question mentions Marrakech even without explicit city filter
    fused = search.search("Parle-moi d'Alkarama à Marrakech", limit=2)
    assert len(fused) == 2
    assert fused[0]["place_id"] == 2
    assert fused[0]["reviewed_context"]["title"] == "Ref"
    assert fused[1]["place_id"] == 1

    # match_names=False disables lexical injection/boosting
    semantic_only = search.search("Parle-moi d'Alkarama à Marrakech", limit=2, match_names=False)
    assert [r["place_id"] for r in semantic_only] == [3]

    # Empty semantic results fall back to lexical cleanly
    monkeypatch.setattr(rag_service, "SemanticSearch", _build_semantic_stub([]))
    fallback = search.search("Alkarama Marrakech", limit=1)
    assert [r["place_id"] for r in fallback] == [2]

    # model_unavailable=True falls back to lexical cleanly
    search.model_unavailable = True
    lex_only = search.search("Alkarama Marrakech", limit=2)
    assert lex_only[0]["place_id"] == 2
