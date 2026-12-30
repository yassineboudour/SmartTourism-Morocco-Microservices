"""Metrics for ranked IDs and observed component durations."""
import math
import statistics


def ranking(ids, relevant):
    relevant = set(relevant)
    if not relevant:
        return None
    ids = list(dict.fromkeys(ids))
    hits = [pid in relevant for pid in ids[:10]]
    expected = sum(1 / math.log2(i + 2) for i in range(min(10, len(relevant))))
    return {"precision_at_5": sum(hits[:5]) / 5, "recall_at_5": sum(hits[:5]) / len(relevant),
            "hit_at_5": int(any(hits[:5])),
            "mrr_at_10": next((1 / i for i, match in enumerate(hits, 1) if match), 0),
            "ndcg_at_10": sum(hit / math.log2(i + 2) for i, hit in enumerate(hits)) / expected}


def durations(values):
    values = sorted(values)
    if not values:
        return None
    return {"n": len(values), "mean": statistics.mean(values), "median": statistics.median(values),
            "p95": values[math.ceil(.95 * len(values)) - 1], "max": values[-1]}


def average(rows):
    return {key: statistics.mean(r[key] for r in rows) for key in rows[0]} if rows else None
