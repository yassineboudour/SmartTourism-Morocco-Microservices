"""Reproducible real-catalogue evaluation for the deterministic ranker.

No user relevance labels exist, so category alignment is an explicit proxy only;
Precision/NDCG are deliberately not reported.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

PROJECT_ML = Path(__file__).resolve().parent
ROOT = PROJECT_ML.parent
if str(PROJECT_ML) not in sys.path:
    sys.path.insert(0, str(PROJECT_ML))

from src.hybrid_recommender import (  # noqa: E402
    RankingWeights,
    SmartTourismRecommender,
    _scalar_haversine_km,
    are_duplicate_places,
    build_name_signature,
)

SCENARIOS = (
    ("Marrakech", 31.6295, -7.9811, ("Musée", "Jardin")),
    ("Casablanca", 33.5731, -7.5898, ("Monument historique", "Galerie d'art")),
    ("Rabat", 34.0209, -6.8416, ("Musée", "Porte historique")),
    ("Fès", 34.0181, -5.0078, ("Site archéologique", "Porte historique")),
    ("Tangier", 35.7595, -5.8340, ("Point de vue", "Plage")),
    ("Agadir", 30.4278, -9.5981, ("Plage", "Jardin")),
    ("Ouarzazate", 30.9335, -6.9370, ("Château / fortification", "Montagne")),
    ("Essaouira", 31.5085, -9.7595, ("Galerie d'art", "Plage")),
    ("Meknès", 33.8935, -5.5473, ("Porte historique", "Monument historique")),
    ("Nador", 35.1681, -2.9335, ("Plage", "Château / fortification")),
)

INPUT_ARTIFACTS = (
    "ml/data/processed/places_ml.csv",
    "rag/data/processed/national_tourism_corpus_documentary.json",
    "data/processed/morocco_commune_assignments.csv",
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _duplicate_pair_rate(result: pd.DataFrame) -> float:
    n = len(result)
    if n < 2:
        return 0.0
    sigs = [build_name_signature(str(name)) for name in result["name"].tolist()]
    lats = result["latitude"].to_numpy(float)
    lons = result["longitude"].to_numpy(float)
    dup_pairs = 0
    total_pairs = n * (n - 1) // 2
    for i in range(n):
        for j in range(i + 1, n):
            dist = _scalar_haversine_km(float(lats[i]), float(lons[i]), float(lats[j]), float(lons[j]))
            if are_duplicate_places(sigs[i], sigs[j], dist):
                dup_pairs += 1
    return dup_pairs / total_pairs


def _metrics(
    result: pd.DataFrame,
    preferences: tuple[str, ...],
    radius: float,
    runtime_ms: float,
    eligible_catalog_size: int,
    excluded_ids: frozenset[int],
) -> dict[str, float | int]:
    categories = result["category"] if not result.empty else pd.Series(dtype=str)
    doc_cov = (
        float(result["documentary_score"].gt(0).mean())
        if len(result) and "documentary_score" in result.columns
        else 0.0
    )
    excluded_rate = (
        float(result["id"].isin(excluded_ids).mean())
        if len(result)
        else 0.0
    )
    return {
        "recommendation_count": int(len(result)),
        "mean_distance_km": float(result["distance_km"].mean()) if len(result) else float("nan"),
        "median_distance_km": float(result["distance_km"].median()) if len(result) else float("nan"),
        "constraint_compliance": float(result["distance_km"].le(radius).mean()) if len(result) else 1.0,
        "category_alignment": float(categories.isin(preferences).mean()) if len(result) else 0.0,
        "category_coverage": int(categories.nunique()),
        "intra_list_category_diversity": float(1 - (categories.value_counts(normalize=True) ** 2).sum()) if len(result) else 0.0,
        "excluded_territory_rate": excluded_rate,
        "duplicate_pair_rate": _duplicate_pair_rate(result),
        "documentary_coverage": doc_cov,
        "catalog_coverage": float(result["id"].nunique() / eligible_catalog_size) if eligible_catalog_size else 0.0,
        "runtime_ms": float(runtime_ms),
    }


def _category_only(engine: SmartTourismRecommender, latitude: float, longitude: float,
                   preferences: tuple[str, ...], top_k: int) -> pd.DataFrame:
    """Historical one-hot baseline with stable ID ties and no geographic ranking."""
    result = engine.places.loc[engine._eligible_mask].copy()
    result["distance_km"] = engine.calculate_distances(latitude, longitude)[engine._eligible_mask]
    result["category_score"] = result["category"].isin(preferences).astype(float)
    result["proximity_score"] = 0.0
    result["ranking_score"] = result["category_score"]
    return result.sort_values(["ranking_score", "id"], ascending=[False, True], kind="mergesort").head(top_k)


def evaluate(output_dir: Path, top_k: int = 10, radius_km: float = 100.0) -> tuple[pd.DataFrame, dict]:
    engine = SmartTourismRecommender()
    total_catalog = len(engine.places)
    excluded_count = len(engine.excluded_ids & set(engine.places["id"].astype(int).tolist()))
    eligible_count = int(engine._eligible_mask.sum())
    excluded_quality_count = total_catalog - excluded_count - eligible_count

    rows, recommendation_sets = [], {}
    for city, latitude, longitude, preferences in SCENARIOS:
        methods = {
            "category_only": dict(radius_km=2500.0, ranking_weights=RankingWeights(1, 0)),
            "category_geographic": dict(radius_km=radius_km, ranking_weights=RankingWeights(1, 0)),
            "weighted_hybrid": dict(radius_km=radius_km, ranking_weights=RankingWeights(.7, .3)),
            "hybrid_diversified": dict(radius_km=radius_km, ranking_weights=RankingWeights(.7, .3), diversity=True),
            "cold_start": dict(radius_km=radius_km, ranking_weights=RankingWeights(.7, .3), diversity=True),
        }
        for method, kwargs in methods.items():
            active_preferences = () if method == "cold_start" else preferences
            started = time.perf_counter()
            if method == "category_only":
                result = _category_only(engine, latitude, longitude, preferences, top_k)
            else:
                result = engine.recommend(latitude, longitude, active_preferences, top_n=top_k, **kwargs)
            elapsed = (time.perf_counter() - started) * 1000
            effective_radius = float(kwargs["radius_km"])
            row = {
                "scenario": city,
                "method": method,
                **_metrics(result, preferences, effective_radius, elapsed, eligible_count, engine.excluded_ids),
            }
            rows.append(row)
            recommendation_sets[(city, method)] = set(result["id"].tolist())

    details = pd.DataFrame(rows)
    summary = details.groupby("method", sort=False).agg(
        mean_distance_km=("mean_distance_km", "mean"),
        median_distance_km=("median_distance_km", "mean"),
        constraint_compliance=("constraint_compliance", "mean"),
        category_alignment=("category_alignment", "mean"),
        category_coverage=("category_coverage", "mean"),
        intra_list_category_diversity=("intra_list_category_diversity", "mean"),
        excluded_territory_rate=("excluded_territory_rate", "mean"),
        duplicate_pair_rate=("duplicate_pair_rate", "mean"),
        documentary_coverage=("documentary_coverage", "mean"),
        runtime_ms=("runtime_ms", "mean"),
        mean_result_count=("recommendation_count", "mean"),
    ).reset_index()

    overall_coverage = {
        method: len(set().union(*(recommendation_sets[(city, method)] for city, *_ in SCENARIOS))) / eligible_count
        for method in methods
    }
    summary["catalog_coverage"] = summary["method"].map(overall_coverage)

    overlap = {}
    for city, *_ in SCENARIOS:
        baseline = recommendation_sets[(city, "weighted_hybrid")]
        for method in methods:
            other = recommendation_sets[(city, method)]
            union = baseline | other
            overlap.setdefault(method, []).append(len(baseline & other) / len(union) if union else 1.0)
    overlap_summary = {method: float(np.mean(values)) for method, values in overlap.items()}

    input_sha256 = {rel: _sha256(ROOT / rel) for rel in INPUT_ARTIFACTS if (ROOT / rel).is_file()}

    output_dir.mkdir(parents=True, exist_ok=True)
    details.to_csv(output_dir / "evaluation_details.csv", index=False)
    summary.to_csv(output_dir / "evaluation_summary.csv", index=False)
    payload = {
        "model_type": "deterministic_heuristic_ranker",
        "seed": 42,
        "top_k": top_k,
        "radius_km": radius_km,
        "scenario_count": len(SCENARIOS),
        "catalog_size": total_catalog,
        "eligible_catalog_size": eligible_count,
        "excluded_territory_count": excluded_count,
        "excluded_quality_count": excluded_quality_count,
        "input_sha256": input_sha256,
        "overlap_with_weighted_hybrid_jaccard": overlap_summary,
        "metrics": summary.to_dict("records"),
    }
    (output_dir / "evaluation_metrics.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    _plot(summary, output_dir / "evaluation_comparison.png")
    _report(
        summary,
        overlap_summary,
        output_dir / "PHASE2_EVALUATION.md",
        top_k,
        radius_km,
        total_catalog,
        eligible_count,
        excluded_count,
        excluded_quality_count,
    )
    return summary, payload


def _plot(summary: pd.DataFrame, target: Path) -> None:
    figure, axes = plt.subplots(1, 3, figsize=(15, 4.5))
    labels = summary["method"].str.replace("_", "\n")
    axes[0].bar(labels, summary["mean_distance_km"], color="#2563eb")
    axes[0].set_title("Mean distance @ K"); axes[0].set_ylabel("km")
    axes[1].bar(labels, summary["category_alignment"], color="#16a34a")
    axes[1].set_title("Preference alignment @ K"); axes[1].set_ylim(0, 1.05)
    axes[2].bar(labels, summary["intra_list_category_diversity"], color="#f59e0b")
    axes[2].set_title("Intra-list category diversity"); axes[2].set_ylim(0, 1.05)
    for axis in axes:
        axis.tick_params(axis="x", labelsize=8)
    figure.suptitle("SmartTourism — offline deterministic ranker evaluation")
    figure.tight_layout()
    figure.savefig(target, dpi=160)
    plt.close(figure)


def _report(
    summary: pd.DataFrame,
    overlap: dict[str, float],
    target: Path,
    top_k: int,
    radius: float,
    total_catalog: int,
    eligible_count: int,
    excluded_count: int,
    excluded_quality_count: int,
) -> None:
    table = summary.round(4).to_markdown(index=False)
    text = f"""# Offline Evaluation Report — Deterministic Heuristic Ranker

This controlled offline evaluation uses the real {total_catalog:,}-place catalogue
({eligible_count:,} eligible Moroccan places; {excluded_count:,} places in excluded territories Ceuta/Melilla;
{excluded_quality_count:,} additional entries excluded by quality/spam/name filters),
{len(SCENARIOS)} fixed Moroccan origins, K={top_k}, and a {radius:g} km radius for geographic methods.
Category-only uses a national 2,500 km radius.

> Note: This recommender is a **deterministic heuristic ranker** (`category`, `proximity`, `documentary_score` +
> diminishing-novelty diversification). It is **not** a trained ML model.

{table}

## Methodology and interpretation

- `category_alignment` is a transparent preference-match proxy, not a relevance judgment.
- `intra_list_category_diversity` is 1 minus category concentration (Simpson index). Higher means more category variety.
- `constraint_compliance` measures whether returned items obey each method's configured radius.
- `excluded_territory_rate` verifies that Ceuta/Melilla entries never leak into Moroccan recommendations (target `0.0`).
- `duplicate_pair_rate` measures likely OSM bilingual/spatial duplicate pairs within 350 m inside the top-K (target `0.0`).
- `documentary_coverage` reports the fraction of recommended items with documentary provenance (`documentary_score > 0`).
- `runtime_ms` is wall-clock query time on this run; it is not a deployment benchmark.
- Mean Jaccard overlap with weighted hybrid: `{json.dumps(overlap, sort_keys=True)}`.
- Precision@K and NDCG are omitted: there are no ratings, clicks, bookings, or defensible relevance labels.

## Limitations

The catalogue has only category, coordinates, and documentary status. Results cannot demonstrate user satisfaction,
popularity, semantic quality, or causal improvement. City origins and preferences are hand-defined evaluation scenarios,
so the report measures engineering behavior, territorial/deduplication guarantees, and proxy trade-offs rather than
learned recommendation quality.
"""
    target.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", type=Path, default=PROJECT_ML / "reports")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--radius-km", type=float, default=100.0)
    args = parser.parse_args()
    frame, _ = evaluate(args.output_dir, args.top_k, args.radius_km)
    print(frame.to_string(index=False))
