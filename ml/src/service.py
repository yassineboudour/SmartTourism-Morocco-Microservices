"""Framework-neutral service boundary ready for a future FastAPI route."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from .hybrid_recommender import RankingWeights, SmartTourismRecommender


@dataclass(frozen=True)
class RecommendationRequest:
    latitude: float
    longitude: float
    preferred_categories: Sequence[str] = field(default_factory=tuple)
    radius_km: float = 50.0
    top_n: int = 10
    category_weights: Mapping[str, float] | None = None
    category_ranking_weight: float = 0.7
    proximity_ranking_weight: float = 0.3
    diversity: bool = False
    diversity_lambda: float = 0.15


class RecommendationService:
    """JSON-safe adapter; construct once and reuse in an API process."""
    def __init__(self, recommender: SmartTourismRecommender | None = None) -> None:
        self.recommender = recommender or SmartTourismRecommender()

    def recommend(self, request: RecommendationRequest) -> dict[str, Any]:
        frame = self.recommender.recommend(
            request.latitude, request.longitude, request.preferred_categories,
            radius_km=request.radius_km, top_n=request.top_n, category_weights=request.category_weights,
            ranking_weights=RankingWeights(request.category_ranking_weight, request.proximity_ranking_weight),
            diversity=request.diversity, diversity_lambda=request.diversity_lambda)
        records = []
        for row in frame.to_dict("records"):
            records.append({key: None if pd.isna(value) else (value.item() if isinstance(value, np.generic) else value)
                            for key, value in row.items()})
        return {"request": asdict(request), "count": len(records), "recommendations": records}
