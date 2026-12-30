"""Non-regression tests for Lot 3: Data Engineering, ML, and MLOps quality."""
from __future__ import annotations

import csv
import json
from pathlib import Path
import py_compile
import time

import pytest

from ml.src.hybrid_recommender import (
    SmartTourismRecommender,
    _scalar_haversine_km,
    are_duplicate_places,
    build_name_signature,
)
from ml.validate_release import evaluate as validate_release_evaluate
from pipelines.sync_canonical_catalog import validate_all

ROOT = Path(__file__).resolve().parents[2]


def test_canonical_catalog_and_communes_are_synchronized():
    errors = validate_all(ROOT)
    assert errors == [], f"Canonical sync errors: {errors}"


def test_communes_normalize_meknes_and_coastal_places():
    with (ROOT / "data/processed/morocco_commune_assignments.csv").open(encoding="utf-8-sig", newline="") as handle:
        by_id = {int(row["place_id"]): row["commune"] for row in csv.DictReader(handle)}

    assert "Al Machouar Stinia" not in by_id.values()
    for pid in (487, 576, 1367, 1384):
        assert by_id[pid] == "Meknès"

    for pid, expected in (
        (555, "Rabat"),
        (1293, "El Argoub"),
        (1294, "Rouadi"),
        (1587, "Rouadi"),
        (1612, "Essaouira"),
        (1679, "Bouanane"),
        (1683, "Senada"),
        (1797, "Tamri"),
        (2049, "Rabat"),
        (2129, "Tarfaya"),
    ):
        assert by_id[pid] == expected


def test_ceuta_and_melilla_excluded_from_recommendations_while_preserving_ids():
    engine = SmartTourismRecommender()
    assert len(engine.places) == 2952
    assert len(engine.excluded_ids) == 141

    for lat, lon, cats, radius in (
        (35.7595, -5.8340, ("Point de vue", "Plage"), 100.0),
        (35.5785, -5.3684, ("Point de vue", "Plage"), 50.0),
        (35.1681, -2.9335, ("Plage", "Château / fortification"), 50.0),
    ):
        rows = engine.recommend(lat, lon, cats, radius_km=radius, top_n=20, diversity=True)
        assert not (set(rows["id"].astype(int).tolist()) & engine.excluded_ids)

    similar = engine.similar_to_place(1479, top_n=50)
    assert not (set(similar["id"].astype(int).tolist()) & engine.excluded_ids)


def test_bilingual_deduplication_ouzoud_and_bab_mansour_preserves_distinct_landmarks():
    engine = SmartTourismRecommender()

    ouzoud = engine.recommend(32.0152, -6.7193, ("Point de vue", "Attraction touristique"), radius_km=20, top_n=10, diversity=True)
    ouzoud_matches = [name for name in ouzoud["name"].tolist() if "ouzoud" in name.casefold() or "أوزود" in name]
    assert len(ouzoud_matches) == 1

    meknes = engine.recommend(33.8926, -5.5646, ("Porte historique", "Attraction touristique"), radius_km=5, top_n=15, diversity=True)
    mansour_matches = [name for name in meknes["name"].tolist() if "mansour" in name.casefold() or "منصور" in name]
    assert len(mansour_matches) == 1

    # Distinct gates in Meknès must not be considered duplicates of Bab Mansour.
    sig_mansour = build_name_signature("Bab Mansour باب المنصور لعلج")
    for distinct_name in ("Bab El Kasbah", "Bab Naoura", "Bab Marrah", "باب الحجر", "باب سيدي عمر"):
        assert not are_duplicate_places(sig_mansour, build_name_signature(distinct_name), 0.1)

    # Identical landmarks far apart (> 350 m) must remain distinct.
    assert not are_duplicate_places(build_name_signature("Palais Bahia"), build_name_signature("Palais Bahia"), 1.0)


def test_hybrid_diversified_is_deterministic_fast_and_improves_diversity():
    engine = SmartTourismRecommender()
    t0 = time.perf_counter()
    first = engine.recommend(31.6295, -7.9811, ("Musée", "Jardin"), radius_km=100, top_n=10, diversity=True)
    second = engine.recommend(31.6295, -7.9811, ("Musée", "Jardin"), radius_km=100, top_n=10, diversity=True)
    all_rows = engine.recommend(31.6295, -7.9811, ("Musée", "Jardin"), radius_km=100, top_n=2952, diversity=True)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    assert first["id"].tolist() == second["id"].tolist()
    assert first["ranking_score"].tolist() == second["ranking_score"].tolist()
    assert len(all_rows) > 10
    assert elapsed_ms < 500.0

    # Plain weighted hybrid on Marrakech tends to cluster one category; diversification raises variety.
    plain = engine.recommend(31.6295, -7.9811, ("Musée", "Jardin"), radius_km=100, top_n=10, diversity=False)
    assert first["category"].nunique() >= plain["category"].nunique()


def test_ml_reports_and_release_contract_are_up_to_date():
    metrics = json.loads((ROOT / "ml/reports/evaluation_metrics.json").read_text(encoding="utf-8"))
    assert metrics["model_type"] == "deterministic_heuristic_ranker"
    assert metrics["catalog_size"] == 2952
    assert metrics["excluded_territory_count"] == 141
    for entry in metrics["metrics"]:
        if entry["method"] != "category_only":
            assert entry["duplicate_pair_rate"] == pytest.approx(0.0)
        assert entry["excluded_territory_rate"] == pytest.approx(0.0)

    # Full artifact hash + quality threshold verification.
    validate_release_evaluate()


def test_pipelines_and_ci_validations(tmp_path: Path):
    pipeline_files = [
        ROOT / "pipelines/sync_canonical_catalog.py",
        ROOT / "pipelines/assign_osm_communes.py",
        ROOT / "pipelines/import_morocco_national.py",
    ]
    for path in pipeline_files:
        py_compile.compile(str(path), doraise=True, cfile=str(tmp_path / (path.name + ".pyc")))

    workflow = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "sync_canonical_catalog.py --check" in workflow
    assert "dev/check_guides.py" in workflow
    assert "ml.validate_release" in workflow
    assert "pytest tests ml/tests rag/tests" in workflow
