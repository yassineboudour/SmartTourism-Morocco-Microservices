"""Interaction history and validation feedback routes (app_feedback schema)."""
from contextlib import contextmanager
from datetime import datetime
import json
from typing import Annotated, Any, Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
import psycopg
from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from shared.auth_client import require_user
from shared.config import reject_nul
from shared.http_hardening import DependencyUnavailable

HistoryKind = Literal["search", "recommendation", "rag", "planner", "place"]
TargetType = Literal["rag", "recommendation", "planner", "place"]
Verdict = Literal["helpful", "inaccurate", "incomplete"]


@contextmanager
def _db(request: Request):
    try:
        with request.app.state.engine.pool.connection() as conn:
            yield conn
    except psycopg.Error as error:
        raise DependencyUnavailable("History and feedback storage unavailable") from error


class HistoryInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: HistoryKind
    summary: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300), AfterValidator(reject_nul)]
    metadata: dict[str, Any] = Field(default_factory=dict)


class HistoryItem(BaseModel):
    id: uuid.UUID
    kind: HistoryKind
    summary: str
    metadata: dict[str, Any]
    created_at: datetime


class FeedbackInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_type: TargetType
    target_ref: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120), AfterValidator(reject_nul)]
    verdict: Verdict
    rating: int | None = Field(None, ge=1, le=5)
    comment: Annotated[str, AfterValidator(reject_nul)] | None = Field(None, max_length=400)


class FeedbackItem(BaseModel):
    id: uuid.UUID
    target_type: TargetType
    target_ref: str
    verdict: Verdict
    rating: int | None = None
    comment: str | None = None
    created_at: datetime


class FeedbackSummary(BaseModel):
    total: int
    helpful_rate: float
    average_rating: float | None = None
    by_verdict: dict[str, int]
    by_target: dict[str, dict[str, int]]


def build_feedback_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["History & Validation Feedback"])

    @router.post("/history", response_model=HistoryItem, status_code=201)
    def record_history(request: Request, payload: HistoryInput, user=Depends(require_user)):
        entry_id = uuid.uuid4()
        meta_json = json.dumps(payload.metadata, ensure_ascii=False)
        if len(meta_json) > 2000:
            raise HTTPException(422, "History metadata too large")
        with _db(request) as conn:
            row = conn.execute(
                """
                INSERT INTO app_feedback.interaction_history (id, user_id, kind, summary, metadata)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                RETURNING id, kind, summary, metadata, created_at
                """,
                (entry_id, user["id"], payload.kind, payload.summary, meta_json),
            ).fetchone()
        return row

    @router.get("/history", response_model=list[HistoryItem])
    def list_history(
        request: Request,
        kind: HistoryKind | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
        user=Depends(require_user),
    ):
        with _db(request) as conn:
            if kind:
                rows = conn.execute(
                    """
                    SELECT id, kind, summary, metadata, created_at
                    FROM app_feedback.interaction_history
                    WHERE user_id=%s AND kind=%s
                    ORDER BY created_at DESC, id DESC LIMIT %s
                    """,
                    (user["id"], kind, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, kind, summary, metadata, created_at
                    FROM app_feedback.interaction_history
                    WHERE user_id=%s
                    ORDER BY created_at DESC, id DESC LIMIT %s
                    """,
                    (user["id"], limit),
                ).fetchall()
        return rows

    @router.delete("/history/{entry_id}", status_code=204)
    def delete_history(request: Request, entry_id: uuid.UUID, user=Depends(require_user)):
        with _db(request) as conn:
            deleted = conn.execute(
                "DELETE FROM app_feedback.interaction_history WHERE id=%s AND user_id=%s RETURNING id",
                (entry_id, user["id"]),
            ).fetchone()
        if deleted is None:
            raise HTTPException(404, "History entry not found")

    @router.post("/feedback", response_model=FeedbackItem, status_code=201)
    def submit_feedback(request: Request, payload: FeedbackInput, user=Depends(require_user)):
        feedback_id = uuid.uuid4()
        clean_comment = payload.comment.strip() if payload.comment else None
        with _db(request) as conn:
            row = conn.execute(
                """
                INSERT INTO app_feedback.validation_feedback
                    (id, user_id, target_type, target_ref, verdict, rating, comment)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, target_type, target_ref, verdict, rating, comment, created_at
                """,
                (
                    feedback_id,
                    user["id"],
                    payload.target_type,
                    payload.target_ref,
                    payload.verdict,
                    payload.rating,
                    clean_comment,
                ),
            ).fetchone()
        return row

    @router.get("/feedback/mine", response_model=list[FeedbackItem])
    def my_feedback(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=100)] = 30,
        user=Depends(require_user),
    ):
        with _db(request) as conn:
            rows = conn.execute(
                """
                SELECT id, target_type, target_ref, verdict, rating, comment, created_at
                FROM app_feedback.validation_feedback
                WHERE user_id=%s
                ORDER BY created_at DESC, id DESC LIMIT %s
                """,
                (user["id"], limit),
            ).fetchall()
        return rows

    @router.get("/feedback/summary", response_model=FeedbackSummary)
    def feedback_summary(request: Request):
        """Aggregate anonymous validation metrics across users for quality monitoring."""
        with _db(request) as conn:
            rows = conn.execute(
                """
                SELECT target_type, verdict, count(*)::int AS cnt, avg(rating)::float AS avg_rating
                FROM app_feedback.validation_feedback
                GROUP BY target_type, verdict
                """
            ).fetchall()
        total = 0
        helpful = 0
        by_verdict: dict[str, int] = {}
        by_target: dict[str, dict[str, int]] = {}
        weighted_rating_sum = 0.0
        rating_count = 0
        for row in rows:
            cnt = int(row["cnt"])
            total += cnt
            verdict = row["verdict"]
            target = row["target_type"]
            if verdict == "helpful":
                helpful += cnt
            by_verdict[verdict] = by_verdict.get(verdict, 0) + cnt
            bucket = by_target.setdefault(target, {})
            bucket[verdict] = bucket.get(verdict, 0) + cnt
            if row["avg_rating"] is not None:
                weighted_rating_sum += float(row["avg_rating"]) * cnt
                rating_count += cnt
        return FeedbackSummary(
            total=total,
            helpful_rate=round(helpful / total, 4) if total else 0.0,
            average_rating=round(weighted_rating_sum / rating_count, 2) if rating_count else None,
            by_verdict=by_verdict,
            by_target=by_target,
        )

    return router
