"""Offline release checks for the deterministic catalogue ranker."""
import hashlib
import json
from collections import Counter
from pathlib import Path

from ml.src.hybrid_recommender import (
    RankingWeights,
    SmartTourismRecommender,
    _scalar_haversine_km,
    are_duplicate_places,
    build_name_signature,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = Path(__file__).with_name("release.json")

TERRITORY_PROBES = (
    ("Tangier", 35.7595, -5.8340, ["Point de vue", "Plage"], 100),
    ("Tétouan", 35.5785, -5.3684, ["Point de vue", "Plage"], 50),
    ("Nador", 35.1681, -2.9335, ["Plage", "Château / fortification"], 50),
)

DEDUP_PROBES = (
    ("Ouzoud", 32.0152, -6.7193, ["Point de vue", "Attraction touristique"], 20),
    ("Bab Mansour", 33.8926, -5.5646, ["Porte historique", "Attraction touristique"], 5),
)

SPAM_PROBES = (
    ("Belyounech", 35.906, -5.388, None, 15),
    ("Marrakech", 31.6295, -7.9811, None, 20),
    ("Dakhla", 23.714, -15.936, None, 20),
)


def _check_no_duplicates(frame, label: str) -> None:
    sigs = [build_name_signature(str(name)) for name in frame["name"].tolist()]
    lats = frame["latitude"].to_numpy(float)
    lons = frame["longitude"].to_numpy(float)
    for i in range(len(frame)):
        for j in range(i + 1, len(frame)):
            dist = _scalar_haversine_km(float(lats[i]), float(lons[i]), float(lats[j]), float(lons[j]))
            if are_duplicate_places(sigs[i], sigs[j], dist):
                raise SystemExit(
                    f"Duplicate leaked in {label}: {int(frame.iloc[i]['id'])} vs {int(frame.iloc[j]['id'])}"
                )


def evaluate():
    spec = json.loads(CONFIG.read_text(encoding="utf-8"))
    model = SmartTourismRecommender()
    counts = Counter(model.places.category)
    baseline = spec["categories"]
    drift = sum(abs(counts[k] / len(model.places) - baseline.get(k, 0) / sum(baseline.values()))
                for k in counts.keys() | baseline.keys()) / 2
    precision = []
    for lat, lon, category in spec["cases"]:
        rows = model.recommend(lat, lon, [category], radius_km=50, top_n=5)
        repeat = model.recommend(lat, lon, [category], radius_km=50, top_n=5)
        assert rows.id.is_unique and rows.distance_km.le(50).all()
        assert rows["id"].tolist() == repeat["id"].tolist()
        assert rows["ranking_score"].tolist() == repeat["ranking_score"].tolist()
        precision.append(int(rows.category.eq(category).sum()) / 5)

    for label, lat, lon, cats, radius in TERRITORY_PROBES:
        rows = model.recommend(lat, lon, cats, radius_km=radius, top_n=10, diversity=True)
        leaked = set(rows["id"].astype(int).tolist()) & model.excluded_ids
        if leaked:
            raise SystemExit(f"Excluded territory leaked in {label}: {sorted(leaked)}")

    for label, lat, lon, cats, radius in DEDUP_PROBES:
        rows = model.recommend(lat, lon, cats, radius_km=radius, top_n=10, diversity=True)
        _check_no_duplicates(rows, label)

    for label, lat, lon, cats, radius in SPAM_PROBES:
        rows = model.recommend(lat, lon, cats, radius_km=radius, top_n=25, diversity=True)
        leaked_spam = set(rows["id"].astype(int).tolist()) & model.commercial_spam_ids
        if leaked_spam:
            raise SystemExit(f"Commercial spam leaked in {label}: {sorted(leaked_spam)}")

    metrics = dict(
        version=spec["version"],
        rows=len(model.places),
        eligible_rows=int(model._eligible_mask.sum()),
        excluded_territories=len(model.excluded_ids),
        excluded_commercial_spam=len(model.commercial_spam_ids),
        category_tv=drift,
        precision_at_5=sum(precision) / len(precision),
        per_case=precision,
    )
    print(json.dumps(metrics))
    if drift > spec["max_tv"] or min(precision) < spec["min_precision"]:
        raise SystemExit("Quality threshold failed")
    if vars(RankingWeights()) != spec["weights"]:
        raise SystemExit("Ranking weights changed")
    for name, digest in spec["sha256"].items():
        if hashlib.sha256((ROOT / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest() != digest:
            raise SystemExit(f"Artifact changed: {name}")


if __name__ == "__main__":
    evaluate()
