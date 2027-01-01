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
from rag.src.tourism_intent import cities_in, commune_assignments
from rag.src.tourism_rag import TourismRAG, normalized
from shared.http_hardening import DependencyUnavailable, InvalidCriteria

ROOT = next(
    (p for p in Path(__file__).resolve().parents if (p / "data" / "processed").is_dir()),
    Path(__file__).resolve().parents[1],
)

MAX_DISTINCTIVE_DF = 15
_MIN_DISTINCTIVE_LEN = 5
_RAW_STOPWORDS = (
    # French generic tourism & query terms
    "mosquee", "mosquees", "jardin", "jardins", "palais", "musee", "musees",
    "plage", "plages", "place", "places", "porte", "portes", "monument", "monuments",
    "chateau", "fortification", "galerie", "galeries", "montagne", "montagnes",
    "parcs", "sites", "archeologique", "archeologiques", "attraction", "attractions",
    "touristique", "touristiques", "historique", "historiques", "medina", "kasbah",
    "mellah", "grotte", "grottes", "source", "sources", "gorges", "vallee", "foret",
    "dunes", "oasis", "village", "ville", "quartier", "centre", "espace", "maison",
    "point", "vue", "hotel", "royal", "royale", "grand", "grande", "petit", "petite",
    "ancien", "ancienne", "anciens", "anciennes", "nouveau", "nouvelle", "saint",
    "sainte", "municipal", "municipale", "national", "nationale", "regional",
    "public", "publique", "prive", "privee", "parle", "parler", "presente", "presenter",
    "histoire", "trouve", "trouver", "visiter", "visite", "propose", "proposer",
    "recommande", "recommander", "conseille", "conseiller", "cherche", "chercher",
    "meilleur", "meilleure", "meilleurs", "meilleures", "belle", "belles", "beaux",
    "endroit", "endroits", "lieux", "quels", "quelles", "quelle", "comment", "pourquoi",
    "quand", "avant", "apres", "entre", "cette", "autres", "autre", "comme", "aussi",
    "plusieurs", "toute", "toutes", "marocain", "marocaine", "marocains", "marocaines",
    "cascades", "cascade", "palmeraie", "residence", "square", "promenade", "avenue",
    "boulevard", "route", "march", "marche", "souks", "gravures", "rupestres", "koudia",
    "plaza", "playa", "parque", "museo", "fuerte", "mirador", "baluarte", "dunas",
    "rocks", "tower", "tours", "antique", "antiques", "famous", "great", "north",
    "south", "ouest", "sud", "nord",
    # English generic tourism & query terms
    "garde", "gardens", "garden", "palace", "palaces", "museum", "museums",
    "mosque", "mosques", "beach", "beaches", "castle", "castles", "gallery", "galleries",
    "mountain", "mountains", "parks", "archaeological", "historical", "historic",
    "tourist", "tourism", "attraction", "attractions", "ancient", "history", "about",
    "where", "which", "would", "could", "should", "there", "their", "these", "those",
    "please", "recommend", "suggest", "visit", "visiting", "places", "place",
    "things", "created", "create", "built", "build", "house", "mount", "royal",
    "national", "regional", "municipal", "water", "falls", "point", "square",
    "street", "centre", "center", "market", "gates", "walls", "fortress", "citadel",
    # Arabic generic tourism & query terms
    "مسجد", "المسجد", "جامع", "الجامع", "حديقة", "الحديقة", "حدائق", "الحدائق",
    "قصر", "القصر", "متحف", "المتحف", "متاحف", "المتاحف", "شاطئ", "الشاطئ",
    "شواطئ", "الشواطئ", "ساحة", "الساحة", "باب", "الباب", "معلمة", "المعلمة",
    "معالم", "المعالم", "قلعة", "القلعة", "قصبة", "القصبة", "موقع", "الموقع",
    "مواقع", "المواقع", "أثري", "الأثري", "أثرية", "الأثرية", "تاريخي", "التاريخي",
    "تاريخية", "التاريخية", "منتزه", "المنتزه", "منتزهات", "المنتزهات",
    "جبل", "الجبل", "جبال", "الجبال", "مدينة", "المدينة", "القديمة", "القديم",
    "جديد", "الجديد", "جديدة", "الجديدة", "كبير", "الكبير", "كبيرة", "الكبيرة",
    "صغير", "الصغير", "صغيرة", "الصغيرة", "صومعة", "الصومعة", "منظر", "شلالات",
    "الشلالات", "شلال", "قيسارية", "القيسارية", "الملكي", "الملكية", "الوطني",
    "الوطنية", "البلدي", "البلدية", "الثقافي", "الثقافية", "المائية", "مولاي",
    "سيدي", "أولاد", "حدثني", "تاريخ", "الموجود", "الموجودة", "توجد", "يوجد",
    "المعروف", "المعروفة", "أين", "ماذا", "نعرف", "اقترح", "أقترح", "أفضل",
    "زيارة", "أماكن", "الأماكن", "مكان", "المكان", "المغربي", "المغربية", "المغرب",
    # Moroccan Arabic / Amazigh prefixes & common honorifics / geographic nouns
    "moulay", "sidi", "lalla", "ouled", "hassan", "mohammed", "mohamed", "ahmed",
    "jbel", "djebel", "adrar", "guelb", "oued", "kissariat", "zenith",
    # Major cities & country / territory names (kept out of distinctive landmark tokens)
    "maroc", "morocco", "marrakech", "marrakesh", "rabat", "casablanca",
    "tanger", "tangier", "agadir", "meknes", "essaouira", "chefchaouen",
    "ouarzazate", "dakhla", "tetouan", "oujda", "ifrane", "nador", "kenitra",
    "mohammedia", "jadida", "taroudant", "errachidia", "tiznit", "merzouga",
    "ceuta", "melilla", "مراكش", "الرباط", "الدار", "البيضاء", "طنجة",
    "أكادير", "اكادير", "مكناس", "الصويرة", "شفشاون", "ورزازات", "الداخلة",
    "تطوان", "وجدة", "إفران", "الناظور", "القنيطرة", "المحمدية",
)
_RAW_CITY_STOPWORDS = (
    "marrakech", "marrakesh", "rabat", "casablanca", "tanger", "tangier",
    "agadir", "meknes", "essaouira", "chefchaouen", "ouarzazate", "dakhla",
    "tetouan", "oujda", "ifrane", "nador", "kenitra", "mohammedia", "jadida",
    "taroudant", "errachidia", "tiznit", "merzouga", "ceuta", "melilla",
    "fes", "fez", "مراكش", "الرباط", "الدار", "البيضاء", "طنجة", "أكادير",
    "اكادير", "مكناس", "الصويرة", "شفشاون", "ورزازات", "الداخلة", "تطوان",
    "وجدة", "إفران", "الناظور", "القنيطرة", "المحمدية", "فاس",
)
_RAW_HONORIFICS_NOT_GENERIC = (
    "hassan", "mohammed", "mohamed", "ahmed", "moulay", "sidi", "lalla",
    "حسان", "محمد", "احمد", "مولاي", "سيدي", "للا",
)
_FUNCTION_WORDS = frozenset({
    "de", "du", "des", "le", "la", "les", "un", "une", "et", "au", "aux", "en",
    "of", "the", "and", "in", "on", "to", "for", "at", "by", "sur", "dans",
    "pour", "al", "el", "ou", "a", "d", "l", "من", "في", "على", "عن", "الى",
})


def search_key(value: str) -> str:
    folded = "".join(c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c))
    folded = folded.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")
    return normalized(folded)


GENERIC_STOPWORDS: frozenset[str] = frozenset(search_key(word) for word in _RAW_STOPWORDS)
_CITY_TOKENS: frozenset[str] = frozenset(search_key(word) for word in _RAW_CITY_STOPWORDS)
_HONORIFIC_TOKENS: frozenset[str] = frozenset(search_key(word) for word in _RAW_HONORIFICS_NOT_GENERIC)
_GENERIC_ALIAS_WORDS: frozenset[str] = (GENERIC_STOPWORDS - _HONORIFIC_TOKENS) | _FUNCTION_WORDS


def _is_generic_alias(tokens: set[str], key: str, category_keys: frozenset[str]) -> bool:
    """Reject literal category labels and stopword-only multi-word aliases (e.g. 'Jardin Public')."""
    if key in category_keys:
        return True
    if not tokens:
        return True
    meaningful = [t for t in tokens if t not in _FUNCTION_WORDS and len(t) > 2]
    if not meaningful:
        return True
    if all(t in _GENERIC_ALIAS_WORDS for t in meaningful):
        # Allow "<Category> de <City>" only if there is also a city token (and caller checks city match),
        # reject pure category/adjective phrases and city-only aliases like "Agadir أكادير".
        has_city = any(t in _CITY_TOKENS for t in meaningful)
        has_non_city = any(t not in _CITY_TOKENS for t in meaningful)
        return not (has_city and has_non_city)
    return False


def _place_aliases(place: dict) -> list[str]:
    """Collect deduplicated name, bilingual split halves, and search_aliases."""
    raw: list[str] = []
    name = place.get("name")
    if isinstance(name, str) and name.strip():
        raw.append(name.strip())
        if re.search(r"[\u0600-\u06ff]", name) and re.search(r"[A-Za-z]", name):
            latin = re.sub(r"[\u0600-\u06ff\u2d30-\u2d7f]+", " ", name).strip()
            arabic = " ".join(re.findall(r"[\u0600-\u06ff]+", name)).strip()
            if latin:
                raw.append(latin)
            if arabic:
                raw.append(arabic)
    for alias in place.get("search_aliases", []):
        if isinstance(alias, str) and alias.strip():
            raw.append(alias.strip())
    seen: set[str] = set()
    aliases: list[str] = []
    for item in raw:
        key = search_key(item)
        if key and key not in seen:
            seen.add(key)
            aliases.append(item)
    return aliases


def _documentary_bonus(row: dict) -> float:
    kind = row.get("description_type")
    if kind in {"encyclopedic", "documentary_synthesis"} or row.get("documentary_status") == "place_documented":
        return 0.03
    if kind == "osm_description":
        return 0.01
    return 0.0


class Search:
    def __init__(self, pool, places=None):
        self.pool = pool
        self.places = places or {}
        self.model = None
        self.model_unavailable = False
        self.lock = Lock()
        self.alias_ids: dict[str, set[int]] = {}
        self.distinctive_token_ids: dict[str, set[int]] = {}
        self._place_alias_tokens: dict[int, list[set[str]]] = {}
        self._place_distinctive_tokens: dict[int, set[str]] = {}
        self._category_keys: frozenset[str] = frozenset(
            k for p in self.places.values() if isinstance(p.get("category"), str) and (k := search_key(p["category"]))
        )

        token_places: dict[str, set[int]] = {}
        for place in self.places.values():
            pid = place["place_id"]
            aliases = _place_aliases(place)
            alias_token_sets: list[set[str]] = []
            candidate_tokens: set[str] = set()
            for alias in aliases:
                key = search_key(alias)
                tokens = set(key.split())
                if tokens:
                    alias_token_sets.append(tokens)
                if (
                    len(key) >= 6
                    and len(tokens) >= 2
                    and not _is_generic_alias(tokens, key, self._category_keys)
                ):
                    self.alias_ids.setdefault(key, set()).add(pid)
                for token in tokens:
                    if len(token) >= _MIN_DISTINCTIVE_LEN and token not in GENERIC_STOPWORDS:
                        candidate_tokens.add(token)
            self._place_alias_tokens[pid] = alias_token_sets
            for token in candidate_tokens:
                token_places.setdefault(token, set()).add(pid)

        self.distinctive_token_ids = {
            token: pids
            for token, pids in token_places.items()
            if 1 <= len(pids) <= MAX_DISTINCTIVE_DF
        }
        for token, pids in self.distinctive_token_ids.items():
            for pid in pids:
                self._place_distinctive_tokens.setdefault(pid, set()).add(token)

    def _match_distinctive_tokens(self, query_tokens: set[str]) -> set[str]:
        matched: set[str] = set()
        for token in query_tokens:
            if token in self.distinctive_token_ids:
                matched.add(token)
            elif re.fullmatch(r"[\u0600-\u06ff]+", token):
                if token.startswith("ال") and len(token) >= 7:
                    stem = token[2:]
                    if stem in self.distinctive_token_ids:
                        matched.add(stem)
                elif len(token) >= 5 and ("ال" + token) in self.distinctive_token_ids:
                    matched.add("ال" + token)
        return matched

    def _passes_filters(self, row: dict, *, category=None, city=None, near=None) -> bool:
        if category and category != row.get("category"):
            return False
        if city and search_key(city) != search_key(row.get("city") or ""):
            return False
        if near:
            lat, lon, meters = near
            distance = 111_195 * hypot(row["latitude"] - lat, (row["longitude"] - lon) * cos(radians(lat)))
            if distance > meters:
                return False
        return True

    def _lexical_matches(
        self,
        question: str,
        *,
        limit: int = 5,
        category=None,
        city=None,
        near=None,
        **_,
    ) -> list[tuple[dict, int, float]]:
        """Return (place_row, tier, score) sorted by tier then score.

        tier 0: full multi-word alias/name match or exact single-word distinctive name match.
        tier 1: distinctive proper-noun token match.
        """
        query_key = search_key(question)
        query_tokens = set(query_key.split())
        if not query_tokens:
            return []

        query_cities = {search_key(c) for c in cities_in(question)} if not city else set()
        matched_distinctive = self._match_distinctive_tokens(query_tokens)

        candidate_ids: set[int] = set()
        for token in matched_distinctive:
            candidate_ids.update(self.distinctive_token_ids[token])
        query_padded = " " + query_key + " "
        for alias, pids in self.alias_ids.items():
            if " " + alias + " " in query_padded:
                candidate_ids.update(pids)
        # Also catch non-contiguous multi-word alias containment inside short queries
        if len(candidate_ids) < len(self.places):
            for pid, alias_sets in self._place_alias_tokens.items():
                if pid in candidate_ids:
                    continue
                for words in alias_sets:
                    if (
                        len(words) >= 2
                        and words <= query_tokens
                        and not _is_generic_alias(words, " ".join(sorted(words)), self._category_keys)
                    ):
                        candidate_ids.add(pid)
                        break

        ranked: list[tuple[dict, int, float]] = []
        for pid in candidate_ids:
            row = self.places.get(pid)
            if not row or not self._passes_filters(row, category=category, city=city, near=near):
                continue

            city_bonus = (
                0.08
                if query_cities and search_key(row.get("city") or "") in query_cities
                else 0.0
            )
            doc_bonus = _documentary_bonus(row)

            # Check full alias/name match (skip generic category/stopword-only aliases like "Jardin Public")
            best_full: set[str] = set()
            for words in self._place_alias_tokens.get(pid, ()):
                if not words or not (words <= query_tokens):
                    continue
                if len(words) >= 2:
                    alias_key = " ".join(sorted(words))
                    if (
                        len(alias_key) >= 6
                        and len(words) > len(best_full)
                        and not _is_generic_alias(words, alias_key, self._category_keys)
                        and not (
                            # Guard "<Category> de <City>" against cross-city hijacking
                            query_cities
                            and all(t in _GENERIC_ALIAS_WORDS for t in words if len(t) > 2)
                            and search_key(row.get("city") or "") not in query_cities
                        )
                    ):
                        best_full = words
                else:
                    single = next(iter(words))
                    if single in matched_distinctive and not best_full:
                        best_full = words

            if best_full:
                if len(best_full) >= 2:
                    coverage = len(best_full) / max(len(query_tokens), 1)
                    score = 1.0 + 0.05 * coverage + city_bonus + doc_bonus
                else:
                    exact_single = 0.05 if len(query_tokens) == 1 else 0.0
                    score = 0.94 + exact_single + city_bonus + doc_bonus
                ranked.append((row, 0, score))
                continue

            overlap = self._place_distinctive_tokens.get(pid, set()) & matched_distinctive
            if not overlap:
                continue
            idf_sum = sum(
                1.0 - (len(self.distinctive_token_ids[token]) - 1) / (2.0 * MAX_DISTINCTIVE_DF)
                for token in overlap
            )
            token_strength = min(1.0, idf_sum)
            score = 0.68 + 0.16 * token_strength + city_bonus + doc_bonus
            ranked.append((row, 1, score))

        ranked.sort(key=lambda item: (item[1], -item[2], item[0]["place_id"]))
        return ranked[:limit]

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
        limit = filters.get("limit", 5)
        match_names = filters.get("match_names", True)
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
        if not match_names:
            return self.attach_review(results[:limit]) if results else []

        lexical_hits = self._lexical_matches(
            question,
            limit=max(limit, 10),
            category=filters.get("category"),
            city=filters.get("city"),
            near=filters.get("near"),
        )
        if not results:
            rows = [
                {**row, "passage": row["description"], "score": round(min(1.0, score), 6)}
                for row, _tier, score in lexical_hits[:limit]
            ]
            return self.attach_review(rows)
        if not lexical_hits:
            return self.attach_review(results[:limit])

        target = self.named_place(question)
        by_id: dict[int, dict] = {}
        sem_scores: dict[int, float] = {}
        for row in results:
            pid = row["place_id"]
            if pid not in by_id:
                by_id[pid] = row
                sem_scores[pid] = float(row.get("score") or 0.0)

        lex_info: dict[int, tuple[int, float]] = {}
        for row, tier, lex_score in lexical_hits:
            pid = row["place_id"]
            lex_info[pid] = (tier, lex_score)
            capped_lex = round(min(1.0, lex_score), 6)
            if pid not in by_id:
                by_id[pid] = {**row, "passage": row["description"], "score": capped_lex}
            else:
                fused_score = max(sem_scores.get(pid, 0.0), min(1.0, lex_score))
                by_id[pid] = {**by_id[pid], "score": round(min(1.0, fused_score), 6)}

        def rank_key(pid: int):
            is_target = 0 if pid == target else 1
            if pid in lex_info:
                tier, lex_score = lex_info[pid]
                combined = lex_score + 0.15 * sem_scores.get(pid, 0.0)
                return (is_target, tier, -combined, pid)
            return (is_target, 2, -sem_scores.get(pid, 0.0), pid)

        ordered_ids = sorted(by_id, key=rank_key)[:limit]
        return self.attach_review([by_id[pid] for pid in ordered_ids])

    def lexical(self, question: str, *, limit=5, category=None, city=None, near=None, **_):
        hits = self._lexical_matches(
            question,
            limit=limit,
            category=category,
            city=city,
            near=near,
        )
        rows = [
            {**row, "passage": row["description"], "score": round(min(1.0, score), 6)}
            for row, _tier, score in hits
        ]
        return self.attach_review(rows)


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
