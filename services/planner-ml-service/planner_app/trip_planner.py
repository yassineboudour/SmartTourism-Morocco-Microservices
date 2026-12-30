"""Deterministic itinerary orchestration over the ML recommender."""
from math import asin, cos, radians, sin, sqrt
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from shared.config import reject_nul

from .budget import BudgetInput, BudgetResult, calculate

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), AfterValidator(reject_nul)]


class RecommendationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)
    radius_km: float = Field(50, gt=0, le=200)
    city: Label | None = None
    categories: list[Label] = Field(default_factory=list, max_length=20)
    category_weights: dict[Label, Annotated[float, Field(ge=0, le=100)]] | None = Field(None, max_length=20)
    limit: int = Field(5, ge=1, le=50)
    diversity: bool = False

    @model_validator(mode="after")
    def paired_coordinates(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("Provide both coordinates or neither")
        return self


class TripRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destination: Label
    origin: Annotated[str, AfterValidator(reject_nul)] | None = Field(None, max_length=100)
    days: int = Field(2, ge=1, le=10)
    travelers: int = Field(1, ge=1, le=50)
    interests: list[Label] = Field(default_factory=list, max_length=20)
    pace: Literal["slow", "balanced", "active"] = "balanced"
    mobility: Literal["standard", "reduced_mobility"] = "standard"
    transport: Literal["walking", "public_transport", "car", "mixed", "unknown"] = "unknown"
    available_hours_per_day: int = Field(8, ge=2, le=14)
    include_place_ids: list[int] = Field(default_factory=list, max_length=20)
    avoid_place_ids: list[int] = Field(default_factory=list, max_length=50)
    budget: BudgetInput

    @model_validator(mode="after")
    def sync_and_validate_budget(self):
        explicit = self.budget.model_fields_set
        if "days" in explicit and self.budget.days != self.days:
            raise ValueError("budget.days must match trip days")
        if "travelers" in explicit and self.budget.travelers != self.travelers:
            raise ValueError("budget.travelers must match trip travelers")
        if self.budget.days != self.days or self.budget.travelers != self.travelers:
            self.budget = self.budget.model_copy(update={"days": self.days, "travelers": self.travelers})
        return self


class TravelLeg(BaseModel):
    distance_km: float
    distance_kind: Literal["straight_line"] = "straight_line"
    duration_minutes: None = None
    duration_note: str = "Durée non calculée : aucun moteur d’itinéraire routier n’est connecté."


class PlannedVisit(BaseModel):
    place_id: int
    name: str
    category: str
    latitude: float
    longitude: float
    city: str | None = None
    visit_minutes: int
    visit_duration_kind: Literal["planning_assumption"] = "planning_assumption"
    from_previous: TravelLeg | None = None


class DayPlan(BaseModel):
    day: int
    visits: list[PlannedVisit]
    straight_line_distance_km: float
    visit_minutes: int
    notes: list[str]


class TripPlan(BaseModel):
    plan_id: str | None = None
    request: TripRequest
    days: list[DayPlan]
    budget: BudgetResult
    alternatives: list[dict]
    warnings: list[str]
    methodology: dict


def haversine(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    value = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371 * 2 * asin(sqrt(min(1.0, max(0.0, value))))


def _nearest_order(rows):
    if not rows:
        return []
    remaining, ordered = list(rows[1:]), [rows[0]]
    while remaining:
        nxt = min(remaining, key=lambda row: haversine(ordered[-1], row))
        remaining.remove(nxt)
        ordered.append(nxt)
    return ordered


def generate(engine, request: TripRequest) -> TripPlan:
    visit_minutes = {"slow": 120, "balanced": 90, "active": 60}[request.pace]
    base_per_day = {"slow": 2, "balanced": 3, "active": 4}[request.pace]
    max_visits_by_hours = max(1, (request.available_hours_per_day * 60) // visit_minutes)
    per_day = min(base_per_day, max_visits_by_hours)
    wanted = min(50, request.days * per_day + 5)
    result = engine.recommend(
        RecommendationInput(city=request.destination, categories=request.interests, limit=wanted, diversity=True, radius_km=200)
    )
    selected = []
    for pid in request.include_place_ids:
        if pid in request.avoid_place_ids:
            continue
        place = engine.places.get(pid)
        if place and place.get("city") == engine.city_label(request.destination):
            selected.append({**place, "place_id": pid})
    for row in result["items"]:
        if row["place_id"] not in request.avoid_place_ids and row["place_id"] not in {p["place_id"] for p in selected}:
            selected.append(row)
    capacity = request.days * per_day
    chosen, alternatives = _nearest_order(selected[:capacity]), selected[capacity : capacity + 5]
    days = []
    for index in range(request.days):
        chunk = chosen[index * per_day : (index + 1) * per_day]
        visits, distance = [], 0.0
        for position, row in enumerate(chunk):
            leg = None
            if position:
                value = haversine(chunk[position - 1], row)
                distance += value
                leg = TravelLeg(distance_km=round(value, 2))
            visits.append(
                PlannedVisit(
                    place_id=row["place_id"],
                    name=row["name"],
                    category=row["category"],
                    latitude=row["latitude"],
                    longitude=row["longitude"],
                    city=row.get("city"),
                    visit_minutes=visit_minutes,
                    from_previous=leg,
                )
            )
        notes = ["Prévoir une pause repas; aucun restaurant ni horaire n’est inventé."]
        if request.mobility == "reduced_mobility":
            notes.append("Accessibilité à confirmer directement auprès de chaque lieu.")
        days.append(
            DayPlan(
                day=index + 1,
                visits=visits,
                straight_line_distance_km=round(distance, 2),
                visit_minutes=len(visits) * visit_minutes,
                notes=notes,
            )
        )
    warnings = [
        "Distances à vol d’oiseau uniquement; elles ne sont pas des distances routières.",
        "Horaires, jours d’ouverture, accessibilité et temps de trajet doivent être vérifiés.",
    ]
    if per_day < base_per_day:
        warnings.append("Le nombre de visites par jour a été adapté au temps disponible déclaré.")
    if any(not day.visits for day in days):
        warnings.append("Le catalogue ne fournit pas assez de lieux correspondants pour remplir toutes les journées.")
    return TripPlan(
        request=request,
        days=days,
        budget=calculate(request.budget),
        alternatives=[{"place_id": r["place_id"], "name": r["name"], "category": r["category"]} for r in alternatives],
        warnings=warnings,
        methodology={
            "selection": "hybrid_ml_recommender_v1_2",
            "ordering": "nearest_neighbour",
            "distance": "haversine_straight_line",
            "routing_engine": None,
            "price_policy": "verified/user/indicative/unknown",
        },
    )
