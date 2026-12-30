# SmartTourism Morocco — Phase 2 Completion Record

Verified on 2026-11-18 using the project's `.venv` and the real `places_ml.csv` catalogue.

## Delivered

- Strict catalogue validation with stable IDs, required-field checks, duplicate rejection, and WGS84 validation.
- Vectorized one-to-catalogue Haversine distance (no quadratic pairwise matrix) and radius filtering.
- Category-only similarity baseline and documented one-hot limitations.
- Configurable preference/category weights and category/proximity hybrid ranking.
- Deterministic novelty reranking, cold-start geographic ranking, and edge-case handling.
- Framework-neutral, typed, JSON-safe service interface ready for an existing FastAPI backend.
- Five-method evaluation across eight fixed Moroccan origins using the real 2,952-place catalogue.
- CSV/JSON metrics, comparison chart, technical evaluation report, and automated tests.
- Portable notebook import cells; module implementation and machine-specific paths were removed from Atelier 09 cells.

## Verification evidence

- Automated tests: **12 passed**.
- Real catalogue: **2,952 rows**, **12 categories**, unique IDs, no missing required fields, valid coordinates.
- Import/service smoke test: engine loaded 2,952 rows; hybrid returned 5 rows; service response serialized as JSON.
- Evaluation generated all five artifacts in `ml/reports/`.

Selected real-catalogue mean results at K=10:

| Method | Mean distance (km) | Preference alignment | Category diversity | Mean runtime (ms) |
|---|---:|---:|---:|---:|
| Category only | 259.238 | 1.000 | 0.290 | 0.844 |
| Category + geographic | 14.875 | 1.000 | 0.265 | 1.124 |
| Weighted hybrid | 14.875 | 1.000 | 0.265 | 1.043 |
| Hybrid diversified | 15.232 | 1.000 | 0.310 | 4.836 |
| Cold start | 2.638 | 0.175 | 0.873 | 4.987 |

Runtime values are specific to this execution and not deployment benchmarks. Category alignment is a declared-preference
proxy, not ground-truth relevance. Geographic improvement does not establish user satisfaction.

## Next phase

1. Connect `RecommendationService` to the established backend using its dependency lifecycle and request schemas.
2. Add city/region and trustworthy text descriptions before introducing richer content embeddings.
3. Instrument consented impressions, clicks, saves, and visits; define evaluation labels before reporting Precision/NDCG.
4. Add production observability, response caching, load testing, and catalogue-refresh/versioning policies.
5. Revisit weight tuning only after separating defensible tuning and holdout scenarios or obtaining interaction data.

No PostgreSQL records, Docker configuration, Airflow DAGs, ETL pipelines, or Phase 1 artifacts were changed.
