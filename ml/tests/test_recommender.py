import json

import numpy as np
import pandas as pd
import pytest

from src.hybrid_recommender import (DatasetValidationError, RankingWeights, RecommendationInputError,
                                    SmartTourismRecommender, haversine_km, load_places)
from src.service import RecommendationRequest, RecommendationService


@pytest.fixture()
def dataset(tmp_path):
    frame = pd.DataFrame([
        (1, "Museum A", "Museum", 31.6300, -7.9800), (2, "Museum B", "Museum", 31.6400, -7.9800),
        (3, "Garden A", "Garden", 31.6310, -7.9810), (4, "Beach A", "Beach", 33.0, -8.0),
        (5, "Fort A", "Fort", 31.6320, -7.9820)], columns=["id", "name", "category", "latitude", "longitude"])
    path = tmp_path / "places.csv"; frame.to_csv(path, index=False)
    return path


def test_load_and_required_columns(dataset, tmp_path):
    assert len(load_places(dataset)) == 5
    bad = tmp_path / "bad.csv"; pd.DataFrame({"id": [1]}).to_csv(bad, index=False)
    with pytest.raises(DatasetValidationError, match="Missing required"):
        load_places(bad)


@pytest.mark.parametrize("mutation", ["duplicate", "coordinate", "blank", "empty"])
def test_dataset_validation(dataset, tmp_path, mutation):
    frame = pd.read_csv(dataset)
    if mutation == "duplicate": frame.loc[1, "id"] = frame.loc[0, "id"]
    elif mutation == "coordinate": frame.loc[0, "latitude"] = 100
    elif mutation == "blank": frame.loc[0, "name"] = " "
    elif mutation == "empty": frame = frame.iloc[0:0]
    path = tmp_path / f"{mutation}.csv"; frame.to_csv(path, index=False)
    with pytest.raises(DatasetValidationError): load_places(path)


def test_haversine_known_distance():
    distance = haversine_km(0, 0, np.array([0]), np.array([1]))[0]
    assert distance == pytest.approx(111.195, rel=1e-4)


def test_category_relevance_and_geographic_filter(dataset):
    result = SmartTourismRecommender(dataset).recommend(31.63, -7.98, ["Garden"], radius_km=5, top_n=3)
    assert result.iloc[0]["category"] == "Garden"
    assert result["distance_km"].le(5).all()
    assert result["category_score"].between(0, 1).all()


def test_invalid_inputs_and_weights(dataset):
    engine = SmartTourismRecommender(dataset)
    for args in [(91, 0), (0, 181), (float("nan"), 0)]:
        with pytest.raises(RecommendationInputError): engine.recommend(*args)
    with pytest.raises(RecommendationInputError): engine.recommend(0, 0, ranking_weights=RankingWeights(.7, .4))
    with pytest.raises(RecommendationInputError): engine.recommend(0, 0, category_weights={"Museum": -1})


def test_deterministic_and_top_n_larger_than_pool(dataset):
    engine = SmartTourismRecommender(dataset)
    first = engine.recommend(31.63, -7.98, ["Museum"], radius_km=5, top_n=99)
    second = engine.recommend(31.63, -7.98, ["Museum"], radius_km=5, top_n=99)
    assert first["id"].tolist() == second["id"].tolist()
    assert len(first) == 4


def test_duplicate_preferences_and_category_weights(dataset):
    engine = SmartTourismRecommender(dataset)
    result = engine.recommend(31.63, -7.98, ["Museum", "Museum", "Garden"], radius_km=5,
                              category_weights={"Museum": 2, "Garden": 1})
    museum = result.loc[result["category"] == "Museum", "category_score"]
    garden = result.loc[result["category"] == "Garden", "category_score"]
    assert museum.eq(1.0).all()
    assert garden.eq(0.5).all()


def test_diversity_and_cold_start(dataset):
    engine = SmartTourismRecommender(dataset)
    plain = engine.recommend(31.63, -7.98, ["Museum"], radius_km=5, top_n=3)
    diverse = engine.recommend(31.63, -7.98, ["Museum"], radius_km=5, top_n=3, diversity=True, diversity_lambda=1)
    assert diverse["category"].nunique() >= plain["category"].nunique()
    cold = engine.recommend(31.63, -7.98, radius_km=5, top_n=2)
    assert cold.iloc[0]["distance_km"] <= cold.iloc[1]["distance_km"]


def test_empty_unknown_and_similar(dataset):
    engine = SmartTourismRecommender(dataset)
    assert engine.recommend(-50, 100, radius_km=1).empty
    unknown = engine.recommend(31.63, -7.98, ["Unknown"], radius_km=5)
    assert unknown["category_score"].eq(0).all()
    similar = engine.similar_to_place(1, top_n=2)
    assert similar.iloc[0]["category"] == "Museum"


def test_json_serialization_and_import(dataset):
    service = RecommendationService(SmartTourismRecommender(dataset))
    response = service.recommend(RecommendationRequest(31.63, -7.98, ["Museum"], radius_km=5, top_n=2))
    assert response["count"] == 2
    json.dumps(response)


def test_documentary_quality_filter_and_spatial_deduplication(tmp_path):
    frame = pd.DataFrame([
        (1, "12345", "Museum", 31.6300, -7.9800),
        (2, "Palais Bahia", "Monument historique", 31.6300, -7.9800),
        (3, "palais  bahia", "Monument historique", 31.6305, -7.9800),
        (4, "Palais Bahia", "Monument historique", 31.6400, -7.9800),
        (5, "Autre Lieu", "Monument historique", 31.6300, -7.9800),
    ], columns=["id", "name", "category", "latitude", "longitude"])
    path = tmp_path / "doc.csv"
    frame.to_csv(path, index=False)
    engine = SmartTourismRecommender(path, documentary_scores={1: 1.0, 2: 0.0, 3: 1.0, 4: 0.6, 5: 0.0})
    result = engine.recommend(31.6300, -7.9800, ["Monument historique"], radius_km=5, top_n=10)
    assert 1 not in result["id"].tolist()
    assert 3 in result["id"].tolist() and 2 not in result["id"].tolist()
    assert 4 in result["id"].tolist()
    assert result.iloc[0]["id"] == 3
    assert result.iloc[0]["documentary_score"] == pytest.approx(1.0)
    expected_base = 0.7 * 1.0 + 0.3 * float(result.iloc[0]["proximity_score"])
    assert result.iloc[0]["ranking_score"] == pytest.approx(0.85 * expected_base + 0.15 * 1.0)
