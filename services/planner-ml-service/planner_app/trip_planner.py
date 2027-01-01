"""Deterministic itinerary orchestration with inter-city corridor stops,
balanced geographic day clustering, TSP/2-opt ordering, adaptive visit durations,
and OSM accessibility/free-entry preferences.
"""
from collections import Counter
from itertools import permutations
from math import asin, atan2, cos, radians, sin, sqrt
import re
from typing import Annotated, Literal
import unicodedata

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from shared.config import reject_nul
from shared.http_hardening import InvalidCriteria

from .budget import BudgetInput, BudgetResult, calculate
from .routing import (
    OSRM_DURATION_NOTE,
    STRAIGHT_LINE_DURATION_NOTE,
    fetch_route,
    merge_route_geometries,
)
from .weather import (
    HEAT_ADVISORY,
    INDOOR_CATEGORIES,
    OUTDOOR_EXPOSED_CATEGORIES,
    RAIN_ADVISORY,
    DayWeather,
    fetch_daily_weather,
    is_rainy,
    is_very_hot,
)

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), AfterValidator(reject_nul)]

CATEGORY_BASE_MINUTES = {
    "Montagne": 150,
    "Musée": 105,
    "Site archéologique": 105,
    "Plage": 90,
    "Château / fortification": 90,
    "Jardin": 75,
    "Attraction touristique": 75,
    "Monument historique": 60,
    "Galerie d'art": 60,
    "Parc": 60,
    "Point de vue": 45,
    "Porte historique": 45,
}
PACE_DURATION_FACTOR = {"slow": 1.25, "balanced": 1.0, "active": 0.75}
MAJOR_CORRIDOR_CATEGORIES = {
    "Monument historique",
    "Musée",
    "Site archéologique",
    "Château / fortification",
    "Plage",
    "Point de vue",
    "Attraction touristique",
    "Jardin",
    "Porte historique",
    "Montagne",
    "Galerie d'art",
}
STOP_WORDS = {
    "de", "du", "des", "la", "le", "les", "d", "l", "a", "au", "aux", "et", "en",
    "the", "of", "and", "in", "park", "parc", "jardin", "garden", "plage", "beach",
    "mini", "palais", "place",
}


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
    distance_kind: Literal["straight_line", "road"] = "straight_line"
    duration_minutes: int | None = None
    duration_note: str = STRAIGHT_LINE_DURATION_NOTE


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
    segment: Literal["en_route", "destination"] = "destination"
    time_slot: Literal["morning", "midday", "afternoon"] | None = None
    detour_km: float | None = None
    highlights: list[str] = Field(default_factory=list)


class DayPlan(BaseModel):
    day: int
    visits: list[PlannedVisit]
    straight_line_distance_km: float
    visit_minutes: int
    notes: list[str]
    theme: str | None = None
    weather: DayWeather | None = None


class TripPlan(BaseModel):
    plan_id: str | None = None
    request: TripRequest
    days: list[DayPlan]
    budget: BudgetResult
    alternatives: list[dict]
    warnings: list[str]
    methodology: dict
    en_route_alternatives: list[dict] = Field(default_factory=list)
    route_summary: dict | None = None
    route_geometry: list[list[float]] | None = None


def haversine(a: dict, b: dict) -> float:
    lat1, lon1, lat2, lon2 = map(radians, (a["latitude"], a["longitude"], b["latitude"], b["longitude"]))
    dlat, dlon = lat2 - lat1, lon2 - lon1
    value = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371 * 2 * asin(sqrt(min(1.0, max(0.0, value))))


def _norm_tokens(text: str) -> set[str]:
    folded = "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c))
    tokens = re.findall(r"[^\W_]+", folded.casefold())
    return {t for t in tokens if len(t) >= 3 and t not in STOP_WORDS}


def _is_valid_stop(place: dict, *, min_name_len: int = 3) -> bool:
    name = (place.get("name") or "").strip()
    if len(name) < min_name_len:
        return False
    if re.fullmatch(r"[\d\s.,/-]+", name):
        return False
    tags = place.get("osm_tags") or {}
    if tags.get("access") in {"private", "no"}:
        return False
    return True


def _visit_minutes(category: str, pace: str) -> int:
    base = CATEGORY_BASE_MINUTES.get(category, 75)
    factor = PACE_DURATION_FACTOR.get(pace, 1.0)
    rounded = int(round((base * factor) / 15.0) * 15)
    return max(30, min(240, rounded))


def _highlights(place: dict) -> list[str]:
    tags = place.get("osm_tags") or {}
    out: list[str] = []
    if tags.get("wheelchair") in {"yes", "limited"}:
        out.append("wheelchair_accessible")
    if tags.get("fee") == "no":
        out.append("free_entry")
    if place.get("documentary_status") == "trusted":
        out.append("trusted_source")
    return out


def _preference_bonus(place: dict, request: TripRequest) -> float:
    tags = place.get("osm_tags") or {}
    bonus = 0.0
    if place.get("documentary_status") == "trusted":
        bonus += 0.6
    if request.mobility == "reduced_mobility":
        wc = tags.get("wheelchair")
        if wc == "yes":
            bonus += 1.4
        elif wc == "limited":
            bonus += 0.7
        elif wc == "no":
            bonus -= 1.8
        if place.get("category") == "Montagne":
            bonus -= 1.5
    if request.budget.prefer_free:
        fee = tags.get("fee")
        if fee == "no":
            bonus += 1.2
        elif fee == "yes":
            bonus -= 0.7
    return bonus


def _is_duplicate_stop(candidate: dict, chosen: list[dict], *, dist_km: float = 1.5, name_dist_km: float = 5.0) -> bool:
    cand_tokens = _norm_tokens(candidate.get("name", ""))
    cand_norm = " ".join(sorted(cand_tokens))
    for existing in chosen:
        d = haversine(candidate, existing)
        if d < dist_km:
            return True
        if d < name_dist_km and cand_tokens:
            ex_tokens = _norm_tokens(existing.get("name", ""))
            if cand_norm and cand_norm == " ".join(sorted(ex_tokens)):
                return True
            if len(cand_tokens & ex_tokens) >= 2:
                return True
            if len(cand_tokens & ex_tokens) == 1 and candidate.get("category") == existing.get("category"):
                # Catch e.g. "Plage de Bouznika" vs "Plage Bouznika"
                if (len(cand_tokens) <= 2 or len(ex_tokens) <= 2) and d < 4.0:
                    return True
    return False


def _select_corridor_stops(
    engine,
    origin_label: str,
    dest_label: str,
    request: TripRequest,
    max_stops: int,
) -> tuple[list[dict], list[dict], float]:
    origin_pt = engine.city_center(origin_label)
    dest_pt = engine.city_center(dest_label)
    if not origin_pt or not dest_pt:
        return [], [], 0.0
    a = {"latitude": origin_pt[0], "longitude": origin_pt[1]}
    b = {"latitude": dest_pt[0], "longitude": dest_pt[1]}
    ab_km = haversine(a, b)
    if ab_km < 25.0:
        return [], [], round(ab_km, 2)

    max_detour = max(12.0, min(35.0, 0.22 * ab_km))
    mid_lat = radians((a["latitude"] + b["latitude"]) / 2.0)
    cos_lat = cos(mid_lat)
    vx = (b["longitude"] - a["longitude"]) * cos_lat
    vy = b["latitude"] - a["latitude"]
    denom = vx * vx + vy * vy
    if denom <= 1e-12:
        return [], [], round(ab_km, 2)

    excluded_cities = {origin_label, dest_label, "Ceuta", "Melilla", None}
    avoid_set = set(request.avoid_place_ids)
    interests = set(request.interests)

    candidates: list[dict] = []
    for place in engine.places.values():
        pid = place["place_id"]
        if pid in avoid_set or place.get("city") in excluded_cities:
            continue
        if not _is_valid_stop(place, min_name_len=4):
            continue
        da = haversine(a, place)
        db = haversine(place, b)
        if da < 10.0 or db < 10.0:
            continue
        detour = da + db - ab_km
        if detour > max_detour:
            continue
        px = (place["longitude"] - a["longitude"]) * cos_lat
        py = place["latitude"] - a["latitude"]
        progress = (px * vx + py * vy) / denom
        if not (0.12 <= progress <= 0.88):
            continue

        cat = place.get("category", "")
        cat_score = 1.0 if cat in MAJOR_CORRIDOR_CATEGORIES else 0.15
        if cat == "Parc":
            cat_score = 0.15
        interest_score = 0.8 if (interests and cat in interests) else 0.0
        doc_score = 1.5 if place.get("documentary_status") == "trusted" else 0.0
        score = cat_score + interest_score + doc_score + _preference_bonus(place, request) - (detour / 18.0)

        candidates.append(
            {
                **place,
                "progress": progress,
                "detour_km": round(detour, 2),
                "distance_from_origin_km": round(da, 2),
                "corridor_score": score,
            }
        )

    candidates.sort(key=lambda r: (-r["corridor_score"], r["detour_km"], r["place_id"]))
    deduped: list[dict] = []
    for cand in candidates:
        if _is_duplicate_stop(cand, deduped):
            continue
        deduped.append(cand)

    chosen = sorted(deduped[:max_stops], key=lambda r: r["progress"])
    alternatives = sorted(deduped[max_stops : max_stops + 3], key=lambda r: r["progress"])
    return chosen, alternatives, round(ab_km, 2)


def _route_length(seq: list[dict], anchor: dict | None = None) -> float:
    total = 0.0
    if anchor is not None and seq:
        total += haversine(anchor, seq[0])
    for i in range(1, len(seq)):
        total += haversine(seq[i - 1], seq[i])
    return total


def _nearest_order(rows: list[dict], anchor: dict | None = None) -> list[dict]:
    if len(rows) <= 1:
        return list(rows)
    if anchor is not None:
        start = min(rows, key=lambda r: haversine(anchor, r))
    else:
        start = rows[0]
    remaining = [r for r in rows if r["place_id"] != start["place_id"]]
    ordered = [start]
    while remaining:
        nxt = min(remaining, key=lambda row: haversine(ordered[-1], row))
        remaining.remove(nxt)
        ordered.append(nxt)
    return ordered


def _optimize_day_order(rows: list[dict], anchor: dict | None = None) -> list[dict]:
    """Exact TSP for small days (<= 7 visits), nearest-neighbor + 2-opt otherwise."""
    if len(rows) <= 1:
        return list(rows)
    if len(rows) <= 7:
        best_seq = min(permutations(rows), key=lambda p: _route_length(list(p), anchor))
        return list(best_seq)
    route = _nearest_order(rows, anchor)
    improved = True
    while improved:
        improved = False
        best_len = _route_length(route, anchor)
        for i in range(1, len(route) - 1):
            for j in range(i + 1, len(route)):
                candidate = route[:i] + list(reversed(route[i : j + 1])) + route[j + 1 :]
                cand_len = _route_length(candidate, anchor)
                if cand_len + 1e-6 < best_len:
                    route, best_len, improved = candidate, cand_len, True
    return route


def _cluster_by_day(rows: list[dict], num_days: int, sizes: list[int] | None = None) -> list[list[dict]]:
    """Split destination visits into compact geographic day-clusters via angular sweep."""
    if num_days <= 1 or not rows:
        return [list(rows)] + [[] for _ in range(max(0, num_days - 1))]
    if len(rows) <= num_days:
        return [[r] for r in rows] + [[] for _ in range(num_days - len(rows))]

    c_lat = sum(r["latitude"] for r in rows) / len(rows)
    c_lon = sum(r["longitude"] for r in rows) / len(rows)
    cos_lat = cos(radians(c_lat))
    ordered = sorted(
        rows,
        key=lambda r: (atan2(r["latitude"] - c_lat, (r["longitude"] - c_lon) * cos_lat), r["place_id"]),
    )

    if sizes is None:
        base, rem = divmod(len(ordered), num_days)
        sizes = [base + (1 if i < rem else 0) for i in range(num_days)]

    clusters: list[list[dict]] = []
    idx = 0
    for size in sizes:
        clusters.append(ordered[idx : idx + size])
        idx += size
    return clusters


def _assign_time_slots(visits: list[PlannedVisit], is_en_route_day: bool) -> list[PlannedVisit]:
    if not visits:
        return visits
    if is_en_route_day:
        en_route_count = sum(1 for v in visits if v.segment == "en_route")
        for i, v in enumerate(visits):
            if v.segment == "en_route":
                v.time_slot = "morning" if i == 0 else ("midday" if i < en_route_count - 1 or en_route_count >= 2 else "afternoon")
            else:
                v.time_slot = "afternoon" if i >= max(1, len(visits) - 1) else "midday"
        return visits

    n = len(visits)
    slots: list[Literal["morning", "midday", "afternoon"]] = ["morning", "midday", "afternoon"]
    if n == 1:
        visits[0].time_slot = "morning"
    elif n == 2:
        visits[0].time_slot = "morning"
        visits[1].time_slot = "afternoon"
    else:
        for i, v in enumerate(visits):
            if i == 0:
                v.time_slot = "morning"
            elif i == n - 1:
                v.time_slot = "afternoon"
            else:
                v.time_slot = slots[min(1, i)]
    return visits


def _day_theme(visits: list[PlannedVisit], origin_label: str | None, dest_label: str) -> str:
    if not visits:
        return dest_label
    if any(v.segment == "en_route" for v in visits) and origin_label:
        return f"Trajet {origin_label} → {dest_label}"
    cats = Counter(v.category for v in visits)
    top_cat, count = cats.most_common(1)[0]
    if count >= 2:
        return f"{dest_label} · {top_cat}"
    return f"{dest_label} · Découverte variée"


def _prioritize_outdoor_morning(raw_visits: list[dict]) -> list[dict]:
    """On very hot days, move outdoor-exposed destination stops into earlier slots."""
    en_route_rows = [r for r in raw_visits if r.get("segment") == "en_route"]
    dest_rows = [r for r in raw_visits if r.get("segment") != "en_route"]
    if len(dest_rows) <= 1:
        return list(raw_visits)
    outdoor = [r for r in dest_rows if r.get("category") in OUTDOOR_EXPOSED_CATEGORIES]
    other = [r for r in dest_rows if r.get("category") not in OUTDOOR_EXPOSED_CATEGORIES]
    if not outdoor or not other:
        return list(raw_visits)
    return en_route_rows + outdoor + other


def _apply_weather_advisory(day_weather: DayWeather | None) -> tuple[DayWeather | None, list[str]]:
    if day_weather is None:
        return None, []
    advisories: list[str] = []
    if is_rainy(day_weather):
        advisories.append(RAIN_ADVISORY)
    if is_very_hot(day_weather):
        advisories.append(HEAT_ADVISORY)
    if not advisories:
        return day_weather, []
    combined = " ".join(advisories)
    return day_weather.model_copy(update={"advisory": combined}), advisories


def _build_day(
    day_number: int,
    raw_visits: list[dict],
    pace: str,
    request: TripRequest,
    origin_label: str | None,
    dest_label: str,
    day_weather: DayWeather | None = None,
) -> tuple[DayPlan, int, list[list[float]] | None, bool]:
    ordered_rows = _prioritize_outdoor_morning(raw_visits) if is_very_hot(day_weather) else list(raw_visits)
    annotated_weather, weather_notes = _apply_weather_advisory(day_weather)

    route = fetch_route(ordered_rows, transport=request.transport) if len(ordered_rows) >= 2 else None
    used_osrm = route is not None and len(route.legs) == len(ordered_rows) - 1

    visits: list[PlannedVisit] = []
    straight_distance = 0.0
    road_travel_minutes = 0
    for position, row in enumerate(ordered_rows):
        leg = None
        if position:
            hv_value = haversine(ordered_rows[position - 1], row)
            straight_distance += hv_value
            if used_osrm and route is not None:
                leg_km, leg_min = route.legs[position - 1]
                road_travel_minutes += leg_min
                leg = TravelLeg(
                    distance_km=leg_km,
                    distance_kind="road",
                    duration_minutes=leg_min,
                    duration_note=OSRM_DURATION_NOTE,
                )
            else:
                leg = TravelLeg(distance_km=round(hv_value, 2))
        segment: Literal["en_route", "destination"] = row.get("segment", "destination")
        detour_val = row.get("detour_km") if segment == "en_route" else None
        visits.append(
            PlannedVisit(
                place_id=row["place_id"],
                name=row["name"],
                category=row["category"],
                latitude=row["latitude"],
                longitude=row["longitude"],
                city=row.get("city"),
                visit_minutes=_visit_minutes(row["category"], pace),
                from_previous=leg,
                segment=segment,
                detour_km=detour_val,
                highlights=_highlights(row),
            )
        )
    has_en_route = any(v.segment == "en_route" for v in visits)
    _assign_time_slots(visits, is_en_route_day=has_en_route)

    notes = ["Prévoir une pause repas; aucun restaurant ni horaire n’est inventé."]
    if has_en_route and origin_label:
        en_route_cities = list(dict.fromkeys(v.city for v in visits if v.segment == "en_route" and v.city))
        if en_route_cities:
            notes.append(f"Haltes recommandées entre {origin_label} et {dest_label} : {', '.join(en_route_cities)}.")
    notes.extend(weather_notes)
    if request.mobility == "reduced_mobility":
        notes.append("Accessibilité priorisée selon les tags OSM; à confirmer directement auprès de chaque lieu.")
    if request.budget.prefer_free:
        notes.append("Lieux gratuits (OSM fee=no) priorisés lorsqu’ils sont renseignés.")

    day_plan = DayPlan(
        day=day_number,
        visits=visits,
        straight_line_distance_km=round(straight_distance, 2),
        visit_minutes=sum(v.visit_minutes for v in visits),
        notes=notes,
        theme=_day_theme(visits, origin_label, dest_label),
        weather=annotated_weather,
    )
    return day_plan, road_travel_minutes, (route.geometry if used_osrm and route is not None else None), used_osrm


def generate(engine, request: TripRequest) -> TripPlan:
    base_per_day = {"slow": 2, "balanced": 3, "active": 4}[request.pace]
    avg_visit_min = {"slow": 110, "balanced": 85, "active": 60}[request.pace]
    max_visits_by_hours = max(1, (request.available_hours_per_day * 60) // avg_visit_min)
    per_day = min(base_per_day, max_visits_by_hours)

    dest_label = engine.city_label(request.destination)
    warnings = [
        "Distances à vol d’oiseau uniquement; elles ne sont pas des distances routières.",
        "Horaires, jours d’ouverture, accessibilité et temps de trajet doivent être vérifiés.",
    ]

    # Resolve optional origin city for inter-city corridor planning
    origin_label: str | None = None
    en_route_chosen: list[dict] = []
    en_route_alts: list[dict] = []
    corridor_km = 0.0
    if request.origin and request.origin.strip():
        try:
            candidate_origin = engine.city_label(request.origin)
        except InvalidCriteria:
            candidate_origin = None
            warnings.append(f"Ville de départ « {request.origin.strip()} » non confirmée dans le catalogue; trajet calculé à destination uniquement.")
        if candidate_origin and candidate_origin != dest_label:
            origin_label = candidate_origin
            desired_stops = {"slow": 1, "balanced": 2, "active": 3}[request.pace]
            max_stops = min(desired_stops, max(1, per_day - 1) if request.days == 1 else per_day)
            en_route_chosen, en_route_alts, corridor_km = _select_corridor_stops(
                engine, origin_label, dest_label, request, max_stops
            )

    dest_capacity = max(1, request.days * per_day - len(en_route_chosen))
    wanted = min(50, dest_capacity + 12)
    result = engine.recommend(
        RecommendationInput(city=request.destination, categories=request.interests, limit=wanted, diversity=True, radius_km=200)
    )

    avoid_set = set(request.avoid_place_ids)
    en_route_ids = {p["place_id"] for p in en_route_chosen}
    selected: list[dict] = []
    for pid in request.include_place_ids:
        if pid in avoid_set or pid in en_route_ids:
            continue
        place = engine.places.get(pid)
        if place and place.get("city") == dest_label:
            selected.append({**place, "place_id": pid, "segment": "destination"})

    # Fetch optional daily destination weather forecast once per generate()
    dest_center = engine.city_center(dest_label)
    forecast: list[DayWeather] | None = (
        fetch_daily_weather(dest_center[0], dest_center[1], min(request.days, 10))
        if dest_center is not None
        else None
    )
    has_rainy_day = bool(forecast and any(is_rainy(w) for w in forecast))

    # Re-rank recommendation candidates gently using OSM mobility/free-entry and weather preferences
    ranked_dest: list[dict] = []
    for row in result["items"]:
        pid = row["place_id"]
        if pid in avoid_set or pid in en_route_ids or pid in {p["place_id"] for p in selected}:
            continue
        full_place = engine.places.get(pid, row)
        merged = {**full_place, **row, "osm_tags": full_place.get("osm_tags", {}), "segment": "destination"}
        if not _is_valid_stop(merged, min_name_len=2):
            continue
        indoor_bonus = 0.35 if (has_rainy_day and merged.get("category") in INDOOR_CATEGORIES) else 0.0
        ranked_dest.append((float(row.get("score", 0.0)) + _preference_bonus(merged, request) * 0.25 + indoor_bonus, merged))
    ranked_dest.sort(key=lambda pair: (-pair[0], pair[1]["place_id"]))

    for _, row in ranked_dest:
        if len(selected) >= dest_capacity + 5:
            break
        selected.append(row)

    chosen_dest = selected[:dest_capacity]
    alternatives = selected[dest_capacity : dest_capacity + 5]

    # Build day buckets: Day 1 holds en-route stops + remaining day-1 destination capacity
    day_buckets: list[list[dict]] = []
    if en_route_chosen:
        tagged_en_route = [{**p, "segment": "en_route"} for p in en_route_chosen]
        day1_dest_cap = max(0, per_day - len(tagged_en_route))
        other_days = request.days - 1
        if other_days <= 0:
            day1_dest = _optimize_day_order(chosen_dest[:day1_dest_cap], anchor=tagged_en_route[-1])
            day_buckets = [tagged_en_route + day1_dest]
        else:
            sizes = [day1_dest_cap]
            rem = len(chosen_dest) - day1_dest_cap
            if rem < 0:
                sizes[0] = len(chosen_dest)
                sizes.extend([0] * other_days)
            else:
                b, r = divmod(rem, other_days)
                sizes.extend(b + (1 if i < r else 0) for i in range(other_days))
            clusters = _cluster_by_day(chosen_dest, request.days, sizes=sizes)
            day1_dest = _optimize_day_order(clusters[0], anchor=tagged_en_route[-1])
            day_buckets.append(tagged_en_route + day1_dest)
            prev_anchor = day1_dest[-1] if day1_dest else tagged_en_route[-1]
            for cl in clusters[1:]:
                ordered_cl = _optimize_day_order(cl, anchor=prev_anchor)
                day_buckets.append(ordered_cl)
                if ordered_cl:
                    prev_anchor = ordered_cl[-1]
    else:
        clusters = _cluster_by_day(chosen_dest, request.days)
        origin_anchor = None
        if origin_label:
            pt = engine.city_center(origin_label)
            if pt:
                origin_anchor = {"latitude": pt[0], "longitude": pt[1]}
        prev_anchor = origin_anchor
        for cl in clusters:
            ordered_cl = _optimize_day_order(cl, anchor=prev_anchor)
            day_buckets.append(ordered_cl)
            if ordered_cl:
                prev_anchor = ordered_cl[-1]

    # Enforce declared per-day visit-minute cap (keep at least 1 visit per non-empty day).
    max_visit_minutes = request.available_hours_per_day * 60
    trimmed_for_hours = False
    for bucket in day_buckets:
        while len(bucket) > 1 and sum(_visit_minutes(row["category"], request.pace) for row in bucket) > max_visit_minutes:
            bucket.pop()
            trimmed_for_hours = True

    days: list[DayPlan] = []
    day_geometries: list[list[list[float]] | None] = []
    osrm_days_used = 0
    multi_stop_days = 0
    weather_attached = False
    for index, bucket in enumerate(day_buckets):
        day_weather = forecast[index] if (forecast and index < len(forecast)) else None
        if day_weather is not None:
            weather_attached = True
        day_plan, road_minutes, day_geom, used_osrm = _build_day(
            index + 1,
            bucket,
            request.pace,
            request,
            origin_label,
            dest_label,
            day_weather=day_weather,
        )
        days.append(day_plan)
        day_geometries.append(day_geom)
        if len(bucket) >= 2:
            multi_stop_days += 1
        if used_osrm:
            osrm_days_used += 1
            total_day_minutes = day_plan.visit_minutes + road_minutes
            if total_day_minutes > request.available_hours_per_day * 60:
                warnings.append(
                    f"Jour {day_plan.day} : visites ({day_plan.visit_minutes} min) et trajets routiers OSRM "
                    f"({road_minutes} min) dépassent les {request.available_hours_per_day} h déclarées."
                )

    any_osrm_used = osrm_days_used > 0
    if any_osrm_used:
        if multi_stop_days > 0 and osrm_days_used == multi_stop_days:
            warnings[0] = "Distances et durées routières estimées via OSRM (hors trafic temps réel)."
        else:
            warnings[0] = "Distances routières estimées via OSRM lorsque disponibles; les autres tronçons restent à vol d’oiseau."
    route_geometry = merge_route_geometries(day_geometries) if any_osrm_used else None

    if per_day < base_per_day or trimmed_for_hours:
        warnings.append("Le nombre de visites par jour a été adapté au temps disponible déclaré.")
    if any(not day.visits for day in days):
        warnings.append("Le catalogue ne fournit pas assez de lieux correspondants pour remplir toutes les journées.")

    route_summary = None
    if origin_label and corridor_km > 0:
        route_summary = {
            "origin": origin_label,
            "destination": dest_label,
            "corridor_distance_km": corridor_km,
            "en_route_stops": len(en_route_chosen),
            "destination_stops": len(chosen_dest),
        }

    return TripPlan(
        request=request,
        days=days,
        budget=calculate(request.budget),
        alternatives=[{"place_id": r["place_id"], "name": r["name"], "category": r["category"]} for r in alternatives],
        en_route_alternatives=[
            {
                "place_id": r["place_id"],
                "name": r["name"],
                "category": r["category"],
                "city": r.get("city"),
                "detour_km": r.get("detour_km"),
            }
            for r in en_route_alts
        ],
        route_summary=route_summary,
        route_geometry=route_geometry,
        warnings=warnings,
        methodology={
            "selection": "hybrid_ml_recommender_v1_2_osm_preferences",
            "ordering": "angular_day_clustering_tsp_2opt",
            "corridor_routing": "monotone_projection_deduplicated" if en_route_chosen else None,
            "distance": "osrm_road_routing" if any_osrm_used else "haversine_straight_line",
            "duration_policy": "category_and_pace_estimate",
            "routing_engine": "osrm" if any_osrm_used else None,
            "weather_source": "open_meteo" if weather_attached else None,
            "price_policy": "verified/user/indicative/unknown",
        },
    )
