"""Feedback-aware bounded re-ranking hook reading app_feedback.validation_feedback."""
from __future__ import annotations

import threading
import time
import weakref

CACHE_TTL_SECONDS = 5 * 60
MIN_FEEDBACK_COUNT = 2
MAX_ADJUSTMENT = 0.12
LAPLACE_ALPHA = 2.0

_FEEDBACK_SQL = """
SELECT target_ref,
       COUNT(*) FILTER (WHERE verdict = 'helpful')::int AS helpful_count,
       COUNT(*)::int AS total_count
FROM app_feedback.validation_feedback
WHERE target_type IN ('place', 'recommendation')
  AND target_ref ~ '^[0-9]+$'
GROUP BY target_ref
"""

_CACHE_LOCK = threading.Lock()
_CACHE_EXPIRES_AT: float = 0.0
_CACHE_POOL_REF: weakref.ReferenceType | None = None
_CACHE_DATA: dict[int, float] = {}


def clear_feedback_cache() -> None:
    global _CACHE_EXPIRES_AT, _CACHE_POOL_REF, _CACHE_DATA
    with _CACHE_LOCK:
        _CACHE_EXPIRES_AT = 0.0
        _CACHE_POOL_REF = None
        _CACHE_DATA = {}


def compute_feedback_adjustments(rows: list[dict]) -> dict[int, float]:
    """Compute bounded Laplace-smoothed ranking adjustments in [-0.12, +0.12]."""
    adjustments: dict[int, float] = {}
    for row in rows:
        try:
            ref = str(row.get("target_ref", "")).strip()
            if not ref.isdigit():
                continue
            place_id = int(ref)
            total = int(row.get("total_count", 0))
            helpful = int(row.get("helpful_count", 0))
        except (TypeError, ValueError, AttributeError):
            continue

        if total < MIN_FEEDBACK_COUNT:
            continue
        helpful = max(0, min(helpful, total))
        smoothed_rate = (helpful + LAPLACE_ALPHA) / (total + 2.0 * LAPLACE_ALPHA)
        raw_delta = (smoothed_rate - 0.5) * (2.0 * MAX_ADJUSTMENT)
        bounded = max(-MAX_ADJUSTMENT, min(MAX_ADJUSTMENT, round(raw_delta, 4)))
        if bounded != 0.0:
            adjustments[place_id] = bounded
    return adjustments


def get_feedback_adjustments(pool, *, ttl_seconds: float = CACHE_TTL_SECONDS) -> dict[int, float]:
    """Fetch cached per-place feedback adjustments, returning {} cleanly when DB is unavailable."""
    global _CACHE_EXPIRES_AT, _CACHE_POOL_REF, _CACHE_DATA

    if pool is None or getattr(pool, "closed", False):
        return {}

    now = time.monotonic()
    with _CACHE_LOCK:
        cached_pool = _CACHE_POOL_REF() if _CACHE_POOL_REF is not None else None
        if cached_pool is pool and _CACHE_EXPIRES_AT > now:
            return dict(_CACHE_DATA)

    try:
        with pool.connection(timeout=1.0) as conn:
            rows = conn.execute(_FEEDBACK_SQL).fetchall()
        adjustments = compute_feedback_adjustments(rows or [])
    except Exception:
        return {}

    with _CACHE_LOCK:
        try:
            _CACHE_POOL_REF = weakref.ref(pool)
        except TypeError:
            _CACHE_POOL_REF = None
        _CACHE_EXPIRES_AT = time.monotonic() + max(0.0, float(ttl_seconds))
        _CACHE_DATA = adjustments
    return dict(adjustments)
