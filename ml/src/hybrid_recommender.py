"""Deterministic, explainable recommendation engine for tourist places.

Scores are transparent heuristics in [0, 1], not learned probabilities.
"""
from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Collection, Mapping, Sequence
import unicodedata

import numpy as np
import pandas as pd

EARTH_RADIUS_KM = 6371.0088
REQUIRED_COLUMNS = ("id", "name", "category", "latitude", "longitude")
DEFAULT_DATASET_PATH = Path(__file__).resolve().parents[1] / "data" / "processed" / "places_ml.csv"
DEFAULT_COMMUNES_PATH = Path(__file__).resolve().parents[2] / "data" / "processed" / "morocco_commune_assignments.csv"
EXCLUDED_COMMUNES = frozenset({"Ceuta", "Melilla"})
COMMERCIAL_SPAM_RE = re.compile(
    r"(?:^|[a-z])appt\b|\bappartement\b|\bapartment\b|\bairbnb\b|en face mer\s+\d|"
    r"\b(?:quad|buggy|scooter|rental|rent a car|self\s+shop|garage|tours|excursion|"
    r"transfer|shuttle|pressing|pharmacie|dentiste|supermarch[eé]|carrefour|marjane|"
    r"whatsapp)\b|\+212\d{8}|https?://|www\.|شقة|للكراء|للبيع|كراء",
    re.I,
)


def is_commercial_spam_name(name: str) -> bool:
    """Detect commercial rental/tour/shop OSM spam without altering raw catalogue data."""
    return bool(COMMERCIAL_SPAM_RE.search(name or ""))

_LATIN_STOPWORDS = frozenset({
    "de", "du", "des", "la", "le", "les", "d", "l", "el", "al", "et", "en",
    "of", "the", "a", "au", "aux",
    "vue", "view", "viewpoint", "point", "mirador",
    "cascades", "cascade", "falls", "waterfall", "waterfalls",
    "bab", "porte", "gate",
})
_ARABIC_STOPWORDS = frozenset({"منظر", "شلالات", "شلال", "باب"})
_ARABIC_RE = re.compile(r"[\u0600-\u06ff]+")
_ARABIC_DIACRITICS_RE = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed]")


class DatasetValidationError(ValueError):
    """The place catalogue cannot safely be used."""


class RecommendationInputError(ValueError):
    """Recommendation parameters are invalid."""


@dataclass(frozen=True)
class RankingWeights:
    """Category relevance and proximity weights; values must sum to one."""
    category: float = 0.7
    proximity: float = 0.3

    def validate(self) -> None:
        values = (self.category, self.proximity)
        if any(not np.isfinite(value) or value < 0 for value in values):
            raise RecommendationInputError("Ranking weights must be finite and non-negative")
        if not np.isclose(sum(values), 1.0):
            raise RecommendationInputError("Ranking weights must sum to 1.0")


@dataclass(frozen=True)
class NameSignature:
    """Normalized bilingual name signature used for spatial deduplication."""
    exact_norm: str
    latin_tokens: frozenset[str]
    arabic_tokens: frozenset[str]


def build_name_signature(name: str) -> NameSignature:
    exact_norm = " ".join(name.casefold().split())

    latin_folded = unicodedata.normalize("NFKD", _ARABIC_RE.sub(" ", name))
    latin_ascii = "".join(ch for ch in latin_folded if not unicodedata.combining(ch)).lower()
    latin_tokens = frozenset(
        tok for tok in re.split(r"[^a-z0-9]+", latin_ascii)
        if tok and tok not in _LATIN_STOPWORDS
    )

    arabic_raw = " ".join(_ARABIC_RE.findall(name))
    arabic_norm = _ARABIC_DIACRITICS_RE.sub("", arabic_raw)
    arabic_norm = (
        arabic_norm.replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
        .replace("ى", "ي")
        .replace("ة", "ه")
    )
    arabic_tokens_set: set[str] = set()
    for tok in arabic_norm.split():
        if tok.startswith("ال") and len(tok) > 3:
            tok = tok[2:]
        if tok and tok not in _ARABIC_STOPWORDS:
            arabic_tokens_set.add(tok)

    return NameSignature(
        exact_norm=exact_norm,
        latin_tokens=latin_tokens,
        arabic_tokens=frozenset(arabic_tokens_set),
    )


def are_duplicate_places(sig_a: NameSignature, sig_b: NameSignature, distance_km: float) -> bool:
    """Detect likely OSM node/way duplicates without merging distinct nearby landmarks."""
    if distance_km <= 0.30 and sig_a.exact_norm == sig_b.exact_norm:
        return True
    if distance_km > 0.35:
        return False
    if sig_a.latin_tokens and sig_b.latin_tokens:
        if sig_a.latin_tokens <= sig_b.latin_tokens or sig_b.latin_tokens <= sig_a.latin_tokens:
            shared = sig_a.latin_tokens & sig_b.latin_tokens
            if any(len(tok) >= 4 for tok in shared):
                return True
    if sig_a.arabic_tokens and sig_b.arabic_tokens:
        if sig_a.arabic_tokens <= sig_b.arabic_tokens or sig_b.arabic_tokens <= sig_a.arabic_tokens:
            shared = sig_a.arabic_tokens & sig_b.arabic_tokens
            if any(len(tok) >= 3 for tok in shared):
                return True
    return False


def load_excluded_territory_ids(communes_path: Path = DEFAULT_COMMUNES_PATH) -> frozenset[int]:
    """Load place IDs located in excluded territories (Ceuta/Melilla) without mutating raw data."""
    if not communes_path.is_file():
        return frozenset()
    excluded: set[int] = set()
    with communes_path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            if row.get("commune") in EXCLUDED_COMMUNES:
                excluded.add(int(row["place_id"]))
    return frozenset(excluded)


def validate_coordinates(latitude: float, longitude: float) -> tuple[float, float]:
    """Validate and return a numeric WGS84 coordinate pair."""
    try:
        latitude, longitude = float(latitude), float(longitude)
    except (TypeError, ValueError) as exc:
        raise RecommendationInputError("Latitude and longitude must be numeric") from exc
    if not np.isfinite(latitude) or not -90 <= latitude <= 90:
        raise RecommendationInputError("Latitude must be between -90 and 90")
    if not np.isfinite(longitude) or not -180 <= longitude <= 180:
        raise RecommendationInputError("Longitude must be between -180 and 180")
    return latitude, longitude


def haversine_km(latitude: float, longitude: float, target_latitudes: np.ndarray,
                 target_longitudes: np.ndarray) -> np.ndarray:
    """Vectorized distances from one origin, without an NxN matrix."""
    latitude, longitude = validate_coordinates(latitude, longitude)
    lat1, lon1 = np.radians([latitude, longitude])
    lat2 = np.radians(np.asarray(target_latitudes, dtype=float))
    lon2 = np.radians(np.asarray(target_longitudes, dtype=float))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def _scalar_haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    rlat1, rlon1 = np.radians(lat1), np.radians(lon1)
    rlat2, rlon2 = np.radians(lat2), np.radians(lon2)
    dlat, dlon = rlat2 - rlat1, rlon2 - rlon1
    a = np.sin(dlat / 2) ** 2 + np.cos(rlat1) * np.cos(rlat2) * np.sin(dlon / 2) ** 2
    return float(2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(min(1.0, max(0.0, a)))))


def load_places(dataset_path: str | Path = DEFAULT_DATASET_PATH) -> pd.DataFrame:
    """Load and strictly validate the catalogue while preserving place IDs."""
    path = Path(dataset_path).expanduser().resolve()
    if not path.is_file():
        raise DatasetValidationError(f"Dataset not found: {path}")
    try:
        places = pd.read_csv(path)
    except (pd.errors.EmptyDataError, pd.errors.ParserError) as exc:
        raise DatasetValidationError(f"Dataset cannot be read: {path}") from exc
    missing = sorted(set(REQUIRED_COLUMNS) - set(places.columns))
    if missing:
        raise DatasetValidationError(f"Missing required columns: {', '.join(missing)}")
    places = places.loc[:, REQUIRED_COLUMNS].copy()
    if places.empty:
        raise DatasetValidationError("Dataset contains no tourist places")
    if places["id"].isna().any() or places["id"].duplicated().any():
        raise DatasetValidationError("Place IDs must be present and unique")
    for column in ("name", "category"):
        places[column] = places[column].astype("string").str.strip()
        if places[column].isna().any() or places[column].eq("").any():
            raise DatasetValidationError(f"Column '{column}' contains missing or blank values")
    for column in ("latitude", "longitude"):
        places[column] = pd.to_numeric(places[column], errors="coerce")
    coordinates = places[["latitude", "longitude"]].to_numpy()
    if pd.isna(coordinates).any() or not np.isfinite(coordinates).all():
        raise DatasetValidationError("Coordinates must be numeric, finite and complete")
    if not places["latitude"].between(-90, 90).all() or not places["longitude"].between(-180, 180).all():
        raise DatasetValidationError("Coordinates fall outside valid WGS84 ranges")
    return places.reset_index(drop=True)


class SmartTourismRecommender:
    """Catalogue recommender combining category relevance, distance, and documentary availability."""
    def __init__(self, dataset_path: str | Path = DEFAULT_DATASET_PATH,
                 documentary_scores: Mapping[int, float] | None = None,
                 excluded_ids: Collection[int] | None = None) -> None:
        self.dataset_path = Path(dataset_path).expanduser().resolve()
        self.places = load_places(self.dataset_path)
        self.categories = tuple(sorted(self.places["category"].unique().tolist()))
        self._ids = self.places["id"].to_numpy()
        self._id_list = self.places["id"].tolist()
        self._categories_list = self.places["category"].tolist()
        self._latitudes = self.places["latitude"].to_numpy(float)
        self._longitudes = self.places["longitude"].to_numpy(float)
        # Precompute radians and cosine(latitude) once to avoid repeating trig per request.
        self._lat_rad = np.radians(self._latitudes)
        self._lon_rad = np.radians(self._longitudes)
        self._cos_lat = np.cos(self._lat_rad)
        self._valid_name_mask = (~self.places["name"].str.fullmatch(r"[\d\W]+")).to_numpy(dtype=bool)
        self._signatures = [build_name_signature(str(name)) for name in self.places["name"].tolist()]

        is_default = self.dataset_path == DEFAULT_DATASET_PATH.resolve()
        if excluded_ids is not None:
            self.excluded_ids = frozenset(int(pid) for pid in excluded_ids)
        elif is_default:
            self.excluded_ids = load_excluded_territory_ids()
        else:
            self.excluded_ids = frozenset()
        self.commercial_spam_ids = frozenset(
            int(pid) for pid, name in zip(self._id_list, self.places["name"].tolist())
            if is_commercial_spam_name(str(name))
        )
        self._eligible_mask = np.array(
            [int(pid) not in self.excluded_ids and int(pid) not in self.commercial_spam_ids
             for pid in self._id_list],
            dtype=bool,
        )

        self.documentary_scores: dict[int, float] = {}
        corpus_path = Path(__file__).resolve().parents[2] / "rag/data/processed/national_tourism_corpus_documentary.json"
        if documentary_scores is not None:
            self.documentary_scores = {int(pid): float(score) for pid, score in documentary_scores.items()}
        elif is_default and corpus_path.is_file():
            corpus = json.loads(corpus_path.read_text(encoding="utf-8"))["places"]
            self.documentary_scores = {
                row["place_id"]: 1.0 if row.get("documentary_status") == "place_documented" and row.get("wikidata_id") else
                0.6 if row.get("documentary_status") == "place_documented" else 0.0 for row in corpus
            }
        self._doc_scores = (
            np.array([self.documentary_scores.get(int(pid), 0.0) for pid in self._id_list], dtype=float)
            if self.documentary_scores else None
        )

    def calculate_distances(self, latitude: float, longitude: float) -> np.ndarray:
        latitude, longitude = validate_coordinates(latitude, longitude)
        lat1 = np.radians(latitude)
        lon1 = np.radians(longitude)
        dlat = self._lat_rad - lat1
        dlon = self._lon_rad - lon1
        a = np.sin(dlat / 2) ** 2 + np.cos(lat1) * self._cos_lat * np.sin(dlon / 2) ** 2
        return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))

    @staticmethod
    def _preferences(preferred_categories: Sequence[str] | None,
                     category_weights: Mapping[str, float] | None) -> tuple[list[str], dict[str, float]]:
        preferences = list(dict.fromkeys(str(x).strip() for x in (preferred_categories or ()) if str(x).strip()))
        supplied = {str(key).strip(): value for key, value in dict(category_weights or {}).items() if str(key).strip()}
        preferences.extend(key for key in supplied if key not in preferences)
        weights: dict[str, float] = {}
        for category in preferences:
            try:
                value = float(supplied.get(category, 1.0))
            except (TypeError, ValueError) as exc:
                raise RecommendationInputError("Category weights must be numeric") from exc
            if not np.isfinite(value) or value < 0:
                raise RecommendationInputError("Category weights must be finite and non-negative")
            weights[category] = value
        maximum = max(weights.values(), default=0.0)
        return preferences, ({key: value / maximum for key, value in weights.items()} if maximum else weights)

    def _deduplicate_indices(self, ordered_indices: np.ndarray) -> list[int]:
        """Keep the highest-ranked representative among spatial/bilingual duplicates."""
        retained: list[int] = []
        by_exact: dict[str, list[int]] = defaultdict(list)
        by_latin_tok: dict[str, list[int]] = defaultdict(list)
        by_arabic_tok: dict[str, list[int]] = defaultdict(list)

        for raw_idx in ordered_indices.tolist():
            idx = int(raw_idx)
            sig = self._signatures[idx]
            lat = float(self._latitudes[idx])
            lon = float(self._longitudes[idx])

            candidates_to_check: set[int] = set(by_exact.get(sig.exact_norm, ()))
            for tok in sig.latin_tokens:
                if len(tok) >= 4 and tok in by_latin_tok:
                    candidates_to_check.update(by_latin_tok[tok])
            for tok in sig.arabic_tokens:
                if len(tok) >= 3 and tok in by_arabic_tok:
                    candidates_to_check.update(by_arabic_tok[tok])

            is_dup = False
            for prior_idx in candidates_to_check:
                dist = _scalar_haversine_km(lat, lon, float(self._latitudes[prior_idx]), float(self._longitudes[prior_idx]))
                if are_duplicate_places(sig, self._signatures[prior_idx], dist):
                    is_dup = True
                    break

            if is_dup:
                continue

            retained.append(idx)
            by_exact[sig.exact_norm].append(idx)
            for tok in sig.latin_tokens:
                if len(tok) >= 4:
                    by_latin_tok[tok].append(idx)
            for tok in sig.arabic_tokens:
                if len(tok) >= 3:
                    by_arabic_tok[tok].append(idx)

        return retained

    def _diversify_order(
        self,
        positions: list[int],
        categories: list[str],
        scores: list[float],
        distances: list[float],
        ids: list[object],
        top_n: int,
        strength: float,
    ) -> list[int]:
        """O(N + K * C) greedy diminishing-novelty reranking with deterministic ties."""
        if not positions or top_n <= 0:
            return []
        buckets: dict[str, list[int]] = defaultdict(list)
        for pos in positions:
            buckets[categories[pos]].append(pos)
        heads: dict[str, int] = {cat: 0 for cat in buckets}
        counts: dict[str, int] = {cat: 0 for cat in buckets}

        selected: list[int] = []
        limit = min(top_n, len(positions))
        while len(selected) < limit:
            best_key = None
            best_cat = None
            best_pos = -1
            for cat, queue in buckets.items():
                head = heads[cat]
                if head >= len(queue):
                    continue
                pos = queue[head]
                novelty_bonus = strength / (1.0 + counts[cat])
                rerank = scores[pos] + novelty_bonus
                key = (-rerank, -scores[pos], distances[pos], ids[pos])
                if best_key is None or key < best_key:
                    best_key = key
                    best_cat = cat
                    best_pos = pos
            if best_cat is None:
                break
            selected.append(best_pos)
            heads[best_cat] += 1
            counts[best_cat] += 1
        return selected

    def recommend(self, latitude: float, longitude: float,
                  preferred_categories: Sequence[str] | None = None, *, radius_km: float = 50.0,
                  top_n: int = 10, category_weights: Mapping[str, float] | None = None,
                  ranking_weights: RankingWeights | Mapping[str, float] | None = None,
                  diversity: bool = False, diversity_lambda: float = 0.15,
                  deduplicate: bool | None = None) -> pd.DataFrame:
        """Rank in-radius places; unknown categories are valid and score zero."""
        latitude, longitude = validate_coordinates(latitude, longitude)
        if isinstance(top_n, bool) or not isinstance(top_n, (int, np.integer)) or top_n < 1:
            raise RecommendationInputError("top_n must be a positive integer")
        try:
            radius_km = float(radius_km)
        except (TypeError, ValueError) as exc:
            raise RecommendationInputError("radius_km must be numeric") from exc
        if not np.isfinite(radius_km) or radius_km <= 0:
            raise RecommendationInputError("radius_km must be finite and positive")
        if ranking_weights is None:
            weights = RankingWeights()
        elif isinstance(ranking_weights, RankingWeights):
            weights = ranking_weights
        else:
            try:
                weights = RankingWeights(**dict(ranking_weights))
            except (TypeError, ValueError) as exc:
                raise RecommendationInputError("Ranking weights require category and proximity") from exc
        weights.validate()
        if not np.isfinite(diversity_lambda) or not 0 <= diversity_lambda <= 1:
            raise RecommendationInputError("diversity_lambda must be between 0 and 1")

        preferences, preference_weights = self._preferences(preferred_categories, category_weights)
        distances_all = self.calculate_distances(latitude, longitude)
        mask = (distances_all <= radius_km) & self._eligible_mask
        if self._doc_scores is not None:
            mask &= self._valid_name_mask

        cand_indices = np.flatnonzero(mask)
        if cand_indices.size == 0:
            cols = [*REQUIRED_COLUMNS, "distance_km", "category_score", "proximity_score", "ranking_score"]
            if self._doc_scores is not None:
                cols.append("documentary_score")
            return pd.DataFrame(columns=cols)

        cand_distances = distances_all[cand_indices]
        cand_cats = [self._categories_list[int(i)] for i in cand_indices]
        cand_cat_scores = np.array([preference_weights.get(cat, 0.0) for cat in cand_cats], dtype=float)
        cand_prox_scores = np.clip(1.0 - cand_distances / radius_km, 0.0, 1.0)
        category_weight = weights.category if preferences else 0.0
        proximity_weight = weights.proximity if preferences else 1.0
        cand_scores = category_weight * cand_cat_scores + proximity_weight * cand_prox_scores

        cand_doc_scores = None
        if self._doc_scores is not None:
            cand_doc_scores = self._doc_scores[cand_indices]
            cand_scores = 0.85 * cand_scores + 0.15 * cand_doc_scores

        cand_ids = self._ids[cand_indices]
        order = np.lexsort((cand_ids, cand_distances, -cand_scores))

        should_dedup = (self._doc_scores is not None) if deduplicate is None else deduplicate
        if should_dedup:
            ordered_global = cand_indices[order]
            kept_global = self._deduplicate_indices(ordered_global)
            global_to_local = {int(g): pos for pos, g in enumerate(cand_indices.tolist())}
            ordered_local = [global_to_local[g] for g in kept_global]
        else:
            ordered_local = [int(p) for p in order.tolist()]

        if diversity and top_n > 1:
            selected_local = self._diversify_order(
                ordered_local,
                cand_cats,
                cand_scores.tolist(),
                cand_distances.tolist(),
                cand_ids.tolist(),
                int(top_n),
                float(diversity_lambda),
            )
        else:
            selected_local = ordered_local[:int(top_n)]

        selected_global = [int(cand_indices[p]) for p in selected_local]
        result = self.places.iloc[selected_global].copy().reset_index(drop=True)
        result["distance_km"] = cand_distances[selected_local]
        result["category_score"] = cand_cat_scores[selected_local]
        result["proximity_score"] = cand_prox_scores[selected_local]
        result["ranking_score"] = cand_scores[selected_local]
        if cand_doc_scores is not None:
            result["documentary_score"] = cand_doc_scores[selected_local]
        return result

    def similar_to_place(self, place_id: object, *, top_n: int = 10) -> pd.DataFrame:
        """One-hot category baseline (binary similarity, with limited nuance)."""
        if top_n < 1:
            raise RecommendationInputError("top_n must be positive")
        matches = self.places.loc[self.places["id"] == place_id]
        if matches.empty:
            raise RecommendationInputError(f"Unknown place ID: {place_id}")
        source = matches.iloc[0]
        mask = (self._ids != place_id) & self._eligible_mask
        result = self.places.loc[mask].copy()
        result["category_score"] = result["category"].eq(source["category"]).astype(float)
        result["distance_km"] = self.calculate_distances(float(source["latitude"]), float(source["longitude"]))[mask]
        result["proximity_score"] = np.nan
        result["ranking_score"] = result["category_score"]
        return result.sort_values(["category_score", "distance_km", "id"],
                                  ascending=[False, True, True], kind="mergesort").head(top_n).reset_index(drop=True)
