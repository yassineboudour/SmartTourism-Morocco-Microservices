# Offline Evaluation Report — Deterministic Heuristic Ranker

This controlled offline evaluation uses the real 2,952-place catalogue
(2,801 eligible Moroccan places; 141 places in excluded territories Ceuta/Melilla;
10 additional entries excluded by quality/spam/name filters),
10 fixed Moroccan origins, K=10, and a 100 km radius for geographic methods.
Category-only uses a national 2,500 km radius.

> Note: This recommender is a **deterministic heuristic ranker** (`category`, `proximity`, `documentary_score` +
> diminishing-novelty diversification). It is **not** a trained ML model.

| method              |   mean_distance_km |   median_distance_km |   constraint_compliance |   category_alignment |   category_coverage |   intra_list_category_diversity |   excluded_territory_rate |   duplicate_pair_rate |   documentary_coverage |   runtime_ms |   mean_result_count |   catalog_coverage |
|:--------------------|-------------------:|---------------------:|------------------------:|---------------------:|--------------------:|--------------------------------:|--------------------------:|----------------------:|-----------------------:|-------------:|--------------------:|-------------------:|
| category_only       |           303.729  |             286.346  |                       1 |                 1    |                 1.7 |                           0.264 |                         0 |                0.0022 |                   0    |       3.3868 |                  10 |             0.025  |
| category_geographic |            27.0557 |              24.462  |                       1 |                 1    |                 2   |                           0.366 |                         0 |                0      |                   0.54 |       5.6389 |                  10 |             0.0339 |
| weighted_hybrid     |            22.1785 |              23.4839 |                       1 |                 1    |                 2   |                           0.362 |                         0 |                0      |                   0.48 |       5.2421 |                  10 |             0.0343 |
| hybrid_diversified  |            22.3805 |              23.0131 |                       1 |                 1    |                 2   |                           0.41  |                         0 |                0      |                   0.48 |       5.6575 |                  10 |             0.0343 |
| cold_start          |             3.1482 |               3.1273 |                       1 |                 0.18 |                 7.3 |                           0.832 |                         0 |                0      |                   0.55 |       5.7465 |                  10 |             0.0357 |

## Methodology and interpretation

- `category_alignment` is a transparent preference-match proxy, not a relevance judgment.
- `intra_list_category_diversity` is 1 minus category concentration (Simpson index). Higher means more category variety.
- `constraint_compliance` measures whether returned items obey each method's configured radius.
- `excluded_territory_rate` verifies that Ceuta/Melilla entries never leak into Moroccan recommendations (target `0.0`).
- `duplicate_pair_rate` measures likely OSM bilingual/spatial duplicate pairs within 350 m inside the top-K (target `0.0`).
- `documentary_coverage` reports the fraction of recommended items with documentary provenance (`documentary_score > 0`).
- `runtime_ms` is wall-clock query time on this run; it is not a deployment benchmark.
- Mean Jaccard overlap with weighted hybrid: `{"category_geographic": 0.8575757575757577, "category_only": 0.048120300751879695, "cold_start": 0.1020639834881321, "hybrid_diversified": 0.8939393939393939, "weighted_hybrid": 1.0}`.
- Precision@K and NDCG are omitted: there are no ratings, clicks, bookings, or defensible relevance labels.

## Limitations

The catalogue has only category, coordinates, and documentary status. Results cannot demonstrate user satisfaction,
popularity, semantic quality, or causal improvement. City origins and preferences are hand-defined evaluation scenarios,
so the report measures engineering behavior, territorial/deduplication guarantees, and proxy trade-offs rather than
learned recommendation quality.
