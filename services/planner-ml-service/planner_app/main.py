"""FastAPI entry point for planner-ml-service."""
from contextlib import asynccontextmanager, contextmanager
from decimal import Decimal
from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Request
import psycopg
from pydantic import BaseModel, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse

from shared.auth_client import AuthClient, require_user
from shared.config import ServiceSettings
from shared.http_hardening import DependencyUnavailable, create_service_app

from .budget import BudgetInput, BudgetResult, calculate, scenario
from .feedback_routes import build_feedback_router
from .planner_conversation import PlannerAnswer, PlannerMessage, converse
from .recommender_adapter import PlannerEngine
from .routing import OSRM_DURATION_NOTE, fetch_route, merge_route_geometries
from .trip_planner import PlannedVisit, RecommendationInput, TravelLeg, TripPlan, TripRequest, generate, haversine


class Simulation(BaseModel):
    base: BudgetResult
    economy: BudgetResult
    cautious: BudgetResult


class ReorderRequest(BaseModel):
    day: int
    place_ids: list[int]


class ReplaceVisitRequest(BaseModel):
    old_place_id: int
    new_place_id: int


@contextmanager
def _db(request: Request):
    try:
        with request.app.state.engine.pool.connection() as conn:
            yield conn
    except psycopg.Error as error:
        raise DependencyUnavailable("Saved trip storage unavailable") from error


def _owned(request: Request, plan_id: uuid.UUID, user: dict) -> TripPlan:
    with _db(request) as conn:
        row = conn.execute(
            "SELECT plan FROM app_travel.saved_plans WHERE id=%s AND user_id=%s",
            (plan_id, user["id"]),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Saved trip not found")
    return TripPlan.model_validate(row["plan"])


def _store(request: Request, plan_id: uuid.UUID, user: dict, plan: TripPlan) -> TripPlan:
    with _db(request) as conn:
        updated = conn.execute(
            "UPDATE app_travel.saved_plans SET title=%s,request=%s,plan=%s,updated_at=now() "
            "WHERE id=%s AND user_id=%s RETURNING id",
            (plan.request.destination, plan.request.model_dump_json(), plan.model_dump_json(), plan_id, user["id"]),
        ).fetchone()
    if updated is None:
        raise HTTPException(404, "Saved trip not found")
    return plan


def create_app(
    settings: ServiceSettings | None = None,
    engine_factory=PlannerEngine,
    auth_client_factory=None,
):
    cfg = settings or ServiceSettings.from_env()

    @asynccontextmanager
    async def lifespan(app):
        engine = await run_in_threadpool(engine_factory)
        app.state.engine = engine
        app.state.auth_client = (
            auth_client_factory(cfg)
            if auth_client_factory is not None
            else AuthClient(cfg.auth_service_url, cfg.internal_service_token)
        )
        await run_in_threadpool(engine.open)
        try:
            yield
        finally:
            await run_in_threadpool(engine.close)

    app = create_service_app(
        service_name="planner-ml-service",
        title="SmartTourism Morocco — Planner & ML Service",
        settings=cfg,
        lifespan=lifespan,
        rate_limits=(
            ("/api/v1/recommendations", 60),
            ("/api/v1/planner/", 60),
            ("/api/v1/history", 120),
            ("/api/v1/feedback", 60),
        ),
    )

    @app.get("/ready", include_in_schema=False)
    def ready(request: Request):
        rec_ok = bool(request.app.state.engine.ml.recommender.categories)
        db_ok = request.app.state.engine.db_healthy()
        return JSONResponse(
            {"service": "planner-ml-service", "recommender": rec_ok, "postgresql": db_ok},
            status_code=200 if rec_ok and db_ok else 503,
        )

    @app.post("/api/v1/recommendations", tags=["Recommendations"])
    def recommendations(request: Request, payload: RecommendationInput):
        return request.app.state.engine.recommend(payload)

    router = APIRouter(prefix="/api/v1/planner", tags=["AI travel planner"])

    @router.post("/budget", response_model=BudgetResult)
    def budget(payload: BudgetInput):
        return calculate(payload)

    @router.post("/budget/simulate", response_model=Simulation)
    def simulate(
        payload: BudgetInput,
        economy_factor: Annotated[Decimal, Query(ge=Decimal("0.5"), le=Decimal("1"))] = Decimal("0.9"),
        cautious_factor: Annotated[Decimal, Query(ge=Decimal("1"), le=Decimal("2"))] = Decimal("1.15"),
    ):
        return {
            "base": calculate(payload),
            "economy": scenario(payload, economy_factor),
            "cautious": scenario(payload, cautious_factor),
        }

    @router.post("/generate", response_model=TripPlan)
    def generate_plan(request: Request, payload: TripRequest):
        return generate(request.app.state.engine, payload)

    @router.post("/conversation", response_model=PlannerAnswer)
    def planner_conversation(request: Request, payload: PlannerMessage):
        return converse(request.app.state.engine, payload)

    @router.post("/trips", response_model=TripPlan, status_code=201)
    def save_plan(request: Request, payload: TripPlan | TripRequest, user=Depends(require_user)):
        plan_id = uuid.uuid4()
        trip_request = payload.request if isinstance(payload, TripPlan) else payload
        stored = generate(request.app.state.engine, trip_request).model_copy(update={"plan_id": str(plan_id)})
        with _db(request) as conn:
            conn.execute(
                """
                INSERT INTO app_travel.saved_plans (id,user_id,title,request,plan)
                VALUES (%s,%s,%s,%s,%s)
                """,
                (plan_id, user["id"], trip_request.destination, trip_request.model_dump_json(), stored.model_dump_json()),
            )
        return stored

    @router.get("/trips", response_model=list[TripPlan])
    def list_plans(
        request: Request,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
        user=Depends(require_user),
    ):
        with _db(request) as conn:
            rows = conn.execute(
                """
                SELECT plan FROM app_travel.saved_plans
                WHERE user_id=%s ORDER BY updated_at DESC, id DESC LIMIT %s
                """,
                (user["id"], limit),
            ).fetchall()
        return [TripPlan.model_validate(row["plan"]) for row in rows]

    @router.get("/trips/{plan_id}", response_model=TripPlan)
    def read_plan(request: Request, plan_id: uuid.UUID, user=Depends(require_user)):
        return _owned(request, plan_id, user)

    @router.delete("/trips/{plan_id}", status_code=204)
    def delete_plan(request: Request, plan_id: uuid.UUID, user=Depends(require_user)):
        with _db(request) as conn:
            deleted = conn.execute(
                "DELETE FROM app_travel.saved_plans WHERE id=%s AND user_id=%s RETURNING id",
                (plan_id, user["id"]),
            ).fetchone()
        if deleted is None:
            raise HTTPException(404, "Saved trip not found")

    @router.put("/trips/{plan_id}", response_model=TripPlan)
    def replace_plan(request: Request, plan_id: uuid.UUID, payload: TripRequest, user=Depends(require_user)):
        _owned(request, plan_id, user)
        plan = generate(request.app.state.engine, payload).model_copy(update={"plan_id": str(plan_id)})
        return _store(request, plan_id, user, plan)

    @router.post("/trips/{plan_id}/recalculate", response_model=TripPlan)
    def recalculate_plan(request: Request, plan_id: uuid.UUID, user=Depends(require_user)):
        old = _owned(request, plan_id, user)
        return replace_plan(request, plan_id, old.request, user)

    @router.post("/trips/{plan_id}/reorder", response_model=TripPlan)
    def reorder_day(request: Request, plan_id: uuid.UUID, payload: ReorderRequest, user=Depends(require_user)):
        plan = _owned(request, plan_id, user)
        if payload.day < 1 or payload.day > len(plan.days):
            raise HTTPException(422, "Invalid day")
        day = plan.days[payload.day - 1]
        if sorted(payload.place_ids) != sorted(visit.place_id for visit in day.visits):
            raise HTTPException(422, "Reorder must contain exactly the day's places")
        visits = {visit.place_id: visit for visit in day.visits}
        day.visits = [visits[pid] for pid in payload.place_ids]
        ordered_points = [visit.model_dump() for visit in day.visits]
        route = fetch_route(ordered_points, transport=plan.request.transport) if len(ordered_points) >= 2 else None
        used_osrm = route is not None and len(route.legs) == len(ordered_points) - 1
        straight_distance = 0.0
        for index, visit in enumerate(day.visits):
            visit.from_previous = None
            if index:
                hv_value = haversine(ordered_points[index - 1], ordered_points[index])
                straight_distance += hv_value
                if used_osrm and route is not None:
                    leg_km, leg_min = route.legs[index - 1]
                    visit.from_previous = TravelLeg(
                        distance_km=leg_km,
                        distance_kind="road",
                        duration_minutes=leg_min,
                        duration_note=OSRM_DURATION_NOTE,
                    )
                else:
                    visit.from_previous = TravelLeg(distance_km=round(hv_value, 2))
        day.straight_line_distance_km = round(straight_distance, 2)
        if used_osrm and route is not None:
            if len(plan.days) == 1:
                plan.route_geometry = route.geometry
            else:
                segments: list[list[list[float]] | None] = []
                for other_day in plan.days:
                    if other_day.day == day.day:
                        segments.append(route.geometry)
                    elif len(other_day.visits) >= 2:
                        other_route = fetch_route(
                            [v.model_dump() for v in other_day.visits],
                            transport=plan.request.transport,
                        )
                        segments.append(other_route.geometry if other_route is not None else None)
                plan.route_geometry = merge_route_geometries(segments)
            plan.methodology["distance"] = "osrm_road_routing"
            plan.methodology["routing_engine"] = "osrm"
        else:
            # Invalidate stale combined polyline when the reordered day falls back to straight-line legs.
            plan.route_geometry = None
            has_any_road_leg = any(
                v.from_previous is not None and v.from_previous.distance_kind == "road"
                for other_day in plan.days
                for v in other_day.visits
            )
            if has_any_road_leg:
                plan.methodology["distance"] = "osrm_road_routing"
                plan.methodology["routing_engine"] = "osrm"
            else:
                plan.methodology["distance"] = "haversine_straight_line"
                plan.methodology["routing_engine"] = None
                if plan.warnings:
                    plan.warnings[0] = "Distances à vol d’oiseau uniquement; elles ne sont pas des distances routières."
        return _store(request, plan_id, user, plan)

    @router.post("/trips/{plan_id}/replace-visit", response_model=TripPlan)
    def replace_visit(request: Request, plan_id: uuid.UUID, payload: ReplaceVisitRequest, user=Depends(require_user)):
        plan = _owned(request, plan_id, user)
        if payload.new_place_id == payload.old_place_id:
            raise HTTPException(422, "Replacement place must differ from the replaced visit")
        existing_ids = {visit.place_id for day in plan.days for visit in day.visits}
        if payload.new_place_id in existing_ids:
            raise HTTPException(422, "Replacement place is already in the saved trip")
        if payload.new_place_id in plan.request.avoid_place_ids:
            raise HTTPException(422, "Replacement is explicitly avoided")
        place = request.app.state.engine.places.get(payload.new_place_id)
        if not place or place.get("city") != request.app.state.engine.city_label(plan.request.destination):
            raise HTTPException(422, "Replacement is not a confirmed destination place")
        found = False
        for day in plan.days:
            for index, visit in enumerate(day.visits):
                if visit.place_id == payload.old_place_id:
                    day.visits[index] = PlannedVisit(
                        place_id=payload.new_place_id,
                        name=place["name"],
                        category=place["category"],
                        latitude=place["latitude"],
                        longitude=place["longitude"],
                        city=place.get("city"),
                        visit_minutes=visit.visit_minutes,
                    )
                    found = True
        if not found:
            raise HTTPException(404, "Visit not found in saved trip")
        include_ids = list(
            dict.fromkeys([payload.new_place_id, *(pid for pid in plan.request.include_place_ids if pid != payload.old_place_id)])
        )
        avoid_ids = list(dict.fromkeys([*plan.request.avoid_place_ids, payload.old_place_id]))
        try:
            updated_request = TripRequest.model_validate(
                {**plan.request.model_dump(), "include_place_ids": include_ids, "avoid_place_ids": avoid_ids}
            )
        except ValidationError as error:
            raise HTTPException(422, "Trip place constraints limit exceeded") from error
        regenerated = generate(request.app.state.engine, updated_request).model_copy(update={"plan_id": str(plan_id)})
        return _store(request, plan_id, user, regenerated)

    app.include_router(router)
    app.include_router(build_feedback_router())
    return app


app = create_app()
