"""Offline unit tests for planner weather, OSRM routing, and feedback re-ranking."""
from __future__ import annotations

from contextlib import contextmanager
import importlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import urllib.error

import pytest

ROOT = Path(__file__).resolve().parents[1]
for rel in ("", "services/planner-ml-service"):
    target = str(ROOT / rel) if rel else str(ROOT)
    if target not in sys.path:
        sys.path.insert(0, target)

from planner_app import feedback_ranker, routing, trip_planner, weather  # noqa: E402
from planner_app.budget import BudgetInput  # noqa: E402
from planner_app.trip_planner import RecommendationInput, TripRequest  # noqa: E402


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")
        self._offset = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self._body[self._offset :]
            self._offset = len(self._body)
            return chunk
        chunk = self._body[self._offset : self._offset + size]
        self._offset += len(chunk)
        return chunk

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _FakeOpener:
    def __init__(self, handler):
        self._handler = handler

    def open(self, request, timeout=None):
        return self._handler(request, timeout)


class _FakeResult:
    def __init__(self, rows):
        self._rows = list(rows)

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    def __init__(self, rows, calls):
        self._rows = rows
        self._calls = calls

    def execute(self, sql, params=()):
        self._calls.append((sql, params))
        if isinstance(self._rows, Exception):
            raise self._rows
        return _FakeResult(self._rows)


class _FakePool:
    def __init__(self, rows=(), *, closed: bool = False):
        self._rows = rows
        self.closed = closed
        self.calls: list[tuple[str, tuple]] = []

    @contextmanager
    def connection(self, timeout=None):
        if self.closed:
            raise RuntimeError("pool is closed")
        yield _FakeConn(self._rows, self.calls)


class _FakeEngine:
    """Minimal offline planner engine matching PlannerEngine's interface."""

    def __init__(self, places: list[dict], centers: dict[str, tuple[float, float]] | None = None):
        self.places = {p["place_id"]: dict(p) for p in places}
        self._centers = centers or {"Marrakech": (31.63, -8.00), "Casablanca": (33.57, -7.59), "Rabat": (34.02, -6.84)}
        self.pool = None

    def city_label(self, city: str | None) -> str | None:
        if city is None:
            return None
        for label in self._centers:
            if label.casefold() == city.strip().casefold():
                return label
        return city.strip()

    def city_center(self, city: str | None) -> tuple[float, float] | None:
        return self._centers.get(self.city_label(city))

    def recommend(self, payload: RecommendationInput) -> dict:
        city = self.city_label(payload.city)
        rows = []
        for idx, p in enumerate(self.places.values()):
            if city and p.get("city") != city:
                continue
            rows.append(
                {
                    **p,
                    "id": p["place_id"],
                    "rank": idx + 1,
                    "score": float(p.get("score", 1.0 - idx * 0.05)),
                    "ranking_score": float(p.get("score", 1.0 - idx * 0.05)),
                    "distance_km": 1.0,
                    "explanation": "mock",
                }
            )
        rows.sort(key=lambda r: (-r["score"], r["place_id"]))
        return {"items": rows[: payload.limit], "limitations": [], "reference": "mock"}


@pytest.fixture(autouse=True)
def _clean_caches_and_env(monkeypatch):
    weather.clear_weather_cache()
    routing.clear_routing_cache()
    feedback_ranker.clear_feedback_cache()
    monkeypatch.setenv("WEATHER_API_ENABLED", "false")
    monkeypatch.setenv("OSRM_BASE_URL", "")
    yield
    weather.clear_weather_cache()
    routing.clear_routing_cache()
    feedback_ranker.clear_feedback_cache()


def _sample_open_meteo_payload(codes=(0, 61), t_min=(12.0, 14.0), t_max=(24.0, 19.0), precip=(10, 80)) -> dict:
    return {
        "daily": {
            "time": [f"2027-05-0{i + 1}" for i in range(len(codes))],
            "weather_code": list(codes),
            "temperature_2m_min": list(t_min),
            "temperature_2m_max": list(t_max),
            "precipitation_probability_max": list(precip),
        }
    }


def _sample_marrakech_places() -> list[dict]:
    return [
        {
            "place_id": 1,
            "name": "Jardin Majorelle",
            "category": "Jardin",
            "latitude": 31.6417,
            "longitude": -8.0031,
            "city": "Marrakech",
            "score": 0.95,
            "osm_tags": {},
        },
        {
            "place_id": 2,
            "name": "Plage artificielle",
            "category": "Plage",
            "latitude": 31.6380,
            "longitude": -8.0100,
            "city": "Marrakech",
            "score": 0.92,
            "osm_tags": {},
        },
        {
            "place_id": 3,
            "name": "Parc Lalla Hasna",
            "category": "Parc",
            "latitude": 31.6250,
            "longitude": -7.9940,
            "city": "Marrakech",
            "score": 0.90,
            "osm_tags": {},
        },
        {
            "place_id": 4,
            "name": "Musée Yves Saint Laurent",
            "category": "Musée",
            "latitude": 31.6426,
            "longitude": -8.0039,
            "city": "Marrakech",
            "score": 0.72,
            "osm_tags": {},
        },
        {
            "place_id": 5,
            "name": "Galerie d'art Guéliz",
            "category": "Galerie d'art",
            "latitude": 31.6345,
            "longitude": -8.0110,
            "city": "Marrakech",
            "score": 0.70,
            "osm_tags": {},
        },
        {
            "place_id": 6,
            "name": "Palais de la Bahia",
            "category": "Monument historique",
            "latitude": 31.6216,
            "longitude": -7.9817,
            "city": "Marrakech",
            "score": 0.68,
            "osm_tags": {},
        },
    ]


def _make_trip_request(**overrides) -> TripRequest:
    days = overrides.get("days", 1)
    travelers = overrides.get("travelers", 2)
    payload = {
        "destination": "Marrakech",
        "days": days,
        "travelers": travelers,
        "pace": "balanced",
        "available_hours_per_day": 8,
        "budget": BudgetInput(budget=3000, travelers=travelers, days=days, costs=[]),
    }
    payload.update(overrides)
    return TripRequest(**payload)


def test_wmo_mapping_and_parsing():
    assert weather.map_wmo_code(0) == ("clear", "Ensoleillé")
    assert weather.map_wmo_code(1) == ("partly_cloudy", "Peu nuageux")
    assert weather.map_wmo_code(2) == ("partly_cloudy", "Peu nuageux")
    assert weather.map_wmo_code(3) == ("cloudy", "Nuageux")
    assert weather.map_wmo_code(45) == ("fog", "Brouillard")
    assert weather.map_wmo_code(48) == ("fog", "Brouillard")
    assert weather.map_wmo_code(51) == ("rain", "Pluie")
    assert weather.map_wmo_code(67) == ("rain", "Pluie")
    assert weather.map_wmo_code(82) == ("rain", "Pluie")
    assert weather.map_wmo_code(71) == ("snow", "Neige")
    assert weather.map_wmo_code(86) == ("snow", "Neige")
    assert weather.map_wmo_code(95) == ("storm", "Orage")
    assert weather.map_wmo_code(99) == ("storm", "Orage")

    parsed = weather.parse_daily_forecast(_sample_open_meteo_payload(), days=2)
    assert parsed is not None and len(parsed) == 2
    assert parsed[0].condition == "clear"
    assert parsed[1].condition == "rain"
    assert parsed[1].precipitation_probability_pct == 80
    assert parsed[1].source == "open-meteo"

    assert weather.parse_daily_forecast({}, days=2) is None
    assert weather.parse_daily_forecast({"daily": {"time": ["2027-05-01"]}}, days=2) is None


def test_weather_ttl_cache_and_fallback(monkeypatch):
    monkeypatch.setenv("WEATHER_API_ENABLED", "true")
    calls = {"count": 0, "timeout": None, "proxy_bypassed": False}

    def fake_build_opener(*handlers):
        if any(getattr(h, "proxies", None) == {} for h in handlers):
            calls["proxy_bypassed"] = True

        def open_handler(req, timeout):
            calls["count"] += 1
            calls["timeout"] = timeout
            return _FakeHttpResponse(_sample_open_meteo_payload(codes=(0,), t_min=(15.0,), t_max=(27.0,), precip=(5,)))

        return _FakeOpener(open_handler)

    monkeypatch.setattr(weather.urllib.request, "build_opener", fake_build_opener)

    first = weather.fetch_daily_weather(31.6301, -8.0001, 1)
    second = weather.fetch_daily_weather(31.6312, -8.0012, 1)  # rounds to same 0.01 deg key
    assert first is not None and second is not None
    assert calls["count"] == 1
    assert calls["proxy_bypassed"] is True
    assert calls["timeout"] is not None and calls["timeout"] <= 2.5

    # Timeout/offline fallback never raises
    weather.clear_weather_cache()

    def failing_opener(*handlers):
        def open_handler(req, timeout):
            raise urllib.error.URLError("offline")

        return _FakeOpener(open_handler)

    monkeypatch.setattr(weather.urllib.request, "build_opener", failing_opener)
    assert weather.fetch_daily_weather(31.63, -8.00, 2) is None


def test_trip_planner_rain_prefers_indoor_and_heat_orders_outdoor_morning(monkeypatch):
    monkeypatch.setenv("WEATHER_API_ENABLED", "true")
    engine = _FakeEngine(_sample_marrakech_places())

    # Rainy forecast boosts indoor museums/galleries/monuments into selection
    rainy = [
        weather.DayWeather(
            date="2027-05-01",
            condition="rain",
            label_fr="Pluie",
            temp_min_c=13.0,
            temp_max_c=19.0,
            precipitation_probability_pct=85,
        )
    ]
    monkeypatch.setattr(trip_planner, "fetch_daily_weather", lambda lat, lon, days: rainy)
    rain_plan = trip_planner.generate(engine, _make_trip_request(days=1))
    rain_day = rain_plan.days[0]
    assert rain_day.weather is not None
    assert rain_day.weather.advisory == weather.RAIN_ADVISORY
    assert weather.RAIN_ADVISORY in rain_day.notes
    assert rain_plan.methodology["weather_source"] == "open_meteo"
    indoor_count = sum(1 for v in rain_day.visits if v.category in weather.INDOOR_CATEGORIES)
    assert indoor_count >= 2

    # Very hot forecast puts outdoor exposed visit in morning slot
    mixed_engine = _FakeEngine(
        [
            {
                "place_id": 10,
                "name": "Musée de Marrakech",
                "category": "Musée",
                "latitude": 31.6310,
                "longitude": -7.9865,
                "city": "Marrakech",
                "score": 0.99,
                "osm_tags": {},
            },
            {
                "place_id": 11,
                "name": "Palais Bahia",
                "category": "Monument historique",
                "latitude": 31.6216,
                "longitude": -7.9817,
                "city": "Marrakech",
                "score": 0.98,
                "osm_tags": {},
            },
            {
                "place_id": 12,
                "name": "Jardin Majorelle",
                "category": "Jardin",
                "latitude": 31.6417,
                "longitude": -8.0031,
                "city": "Marrakech",
                "score": 0.95,
                "osm_tags": {},
            },
        ]
    )
    hot = [
        weather.DayWeather(
            date="2027-07-15",
            condition="clear",
            label_fr="Ensoleillé",
            temp_min_c=23.0,
            temp_max_c=39.0,
            precipitation_probability_pct=0,
        )
    ]
    monkeypatch.setattr(trip_planner, "fetch_daily_weather", lambda lat, lon, days: hot)
    hot_plan = trip_planner.generate(mixed_engine, _make_trip_request(days=1))
    hot_day = hot_plan.days[0]
    assert hot_day.weather is not None
    assert hot_day.weather.advisory == weather.HEAT_ADVISORY
    assert weather.HEAT_ADVISORY in hot_day.notes
    assert hot_day.visits[0].time_slot == "morning"
    assert hot_day.visits[0].category in weather.OUTDOOR_EXPOSED_CATEGORIES


def test_osrm_conversion_downsampling_and_trip_integration(monkeypatch):
    # Reject invalid URL schemes
    monkeypatch.setenv("OSRM_BASE_URL", "file:///etc/passwd")
    assert routing.osrm_base_url() == ""

    # GeoJSON [lon, lat] -> [lat, lon] and capped at <= 250 points
    dense_coords = [[-8.0 + i * 0.001, 31.6 + i * 0.001] for i in range(400)]
    converted = routing.convert_geojson_geometry({"type": "LineString", "coordinates": dense_coords})
    assert converted is not None
    assert len(converted) == 250
    assert converted[0] == [31.6, -8.0]
    assert converted[-1] == [round(31.6 + 399 * 0.001, 6), round(-8.0 + 399 * 0.001, 6)]

    # Enable OSRM with mocked HTTP
    monkeypatch.setenv("OSRM_BASE_URL", "https://osrm.example.test/")
    calls = {"count": 0, "url": ""}

    def fake_build_opener(*handlers):
        def open_handler(req, timeout):
            calls["count"] += 1
            calls["url"] = req.full_url
            return _FakeHttpResponse(
                {
                    "code": "Ok",
                    "routes": [
                        {
                            "legs": [
                                {"distance": 4200.0, "duration": 2100.0},
                                {"distance": 12500.0, "duration": 3600.0},
                            ],
                            "geometry": {
                                "type": "LineString",
                                "coordinates": [[-8.0031, 31.6417], [-7.9940, 31.6250], [-7.9817, 31.6216]],
                            },
                        }
                    ],
                }
            )

        return _FakeOpener(open_handler)

    monkeypatch.setattr(routing.urllib.request, "build_opener", fake_build_opener)

    engine = _FakeEngine(_sample_marrakech_places()[:3])
    req = _make_trip_request(days=1, transport="walking", available_hours_per_day=5)
    plan = trip_planner.generate(engine, req)
    assert calls["count"] == 1
    assert "/route/v1/foot/" in calls["url"]
    assert plan.methodology["distance"] == "osrm_road_routing"
    assert plan.methodology["routing_engine"] == "osrm"
    assert plan.route_geometry is not None
    assert plan.route_geometry[0] == [31.6417, -8.0031]
    assert plan.days[0].visits[1].from_previous.distance_kind == "road"
    assert plan.days[0].visits[1].from_previous.duration_minutes == 35
    assert plan.days[0].visits[1].from_previous.duration_note == routing.OSRM_DURATION_NOTE
    assert any("OSRM" in w and "dépassent" in w for w in plan.warnings)

    # Repeat call hits 30-min cache
    routing.fetch_route(
        [v.model_dump() for v in plan.days[0].visits],
        transport="walking",
    )
    assert calls["count"] == 1

    # Failure falls back cleanly to Haversine
    routing.clear_routing_cache()

    def failing_opener(*handlers):
        def open_handler(req, timeout):
            raise TimeoutError("timed out")

        return _FakeOpener(open_handler)

    monkeypatch.setattr(routing.urllib.request, "build_opener", failing_opener)
    fallback_plan = trip_planner.generate(engine, req)
    leg = fallback_plan.days[0].visits[1].from_previous
    assert leg.distance_kind == "straight_line"
    assert leg.duration_minutes is None
    assert leg.duration_note == routing.STRAIGHT_LINE_DURATION_NOTE
    assert fallback_plan.route_geometry is None
    assert fallback_plan.methodology["distance"] == "haversine_straight_line"
    assert fallback_plan.methodology["routing_engine"] is None


def test_feedback_ranker_laplace_bounds_threshold_and_noop():
    rows = [
        {"target_ref": "1", "helpful_count": 1, "total_count": 1},  # below threshold
        {"target_ref": "2", "helpful_count": 2, "total_count": 2},  # positive
        {"target_ref": "3", "helpful_count": 0, "total_count": 2},  # negative
        {"target_ref": "4", "helpful_count": 1000, "total_count": 1000},  # clamped <= +0.12
        {"target_ref": "5", "helpful_count": 0, "total_count": 1000},  # clamped >= -0.12
        {"target_ref": "6", "helpful_count": 5, "total_count": 10},  # neutral 0.0 omitted
        {"target_ref": "not-an-id", "helpful_count": 10, "total_count": 10},  # ignored
    ]
    adj = feedback_ranker.compute_feedback_adjustments(rows)
    assert 1 not in adj
    assert 6 not in adj
    assert 0.0 < adj[2] <= 0.12
    assert -0.12 <= adj[3] < 0.0
    assert 0.0 < adj[4] <= 0.12
    assert -0.12 <= adj[5] < 0.0
    assert adj[4] > adj[2]
    assert adj[5] < adj[3]

    # Closed or missing pool -> instant graceful no-op
    assert feedback_ranker.get_feedback_adjustments(None) == {}
    assert feedback_ranker.get_feedback_adjustments(_FakePool(rows, closed=True)) == {}
    assert feedback_ranker.get_feedback_adjustments(_FakePool(RuntimeError("relation missing"))) == {}

    # Healthy pool caches result for 5 min
    pool = _FakePool(rows)
    first = feedback_ranker.get_feedback_adjustments(pool)
    second = feedback_ranker.get_feedback_adjustments(pool)
    assert first == second
    assert len(pool.calls) == 1
    assert "app_feedback.validation_feedback" in pool.calls[0][0]


def test_recommender_adapter_applies_feedback_and_explains_only_when_nonzero():
    injected_stubs = {}
    adapter_was_loaded = "planner_app.recommender_adapter" in sys.modules
    if importlib.util.find_spec("psycopg") is None:
        fake_psycopg = types.ModuleType("psycopg")
        fake_psycopg.Error = Exception
        fake_rows = types.ModuleType("psycopg.rows")
        fake_rows.dict_row = object()
        fake_psycopg.rows = fake_rows
        sys.modules["psycopg"] = fake_psycopg
        sys.modules["psycopg.rows"] = fake_rows
        injected_stubs["psycopg"] = fake_psycopg
        injected_stubs["psycopg.rows"] = fake_rows
    if importlib.util.find_spec("psycopg_pool") is None:
        fake_pool_mod = types.ModuleType("psycopg_pool")
        fake_pool_mod.ConnectionPool = type(
            "ConnectionPool",
            (),
            {"check_connection": staticmethod(lambda conn: None), "__init__": lambda self, *a, **kw: None},
        )
        sys.modules["psycopg_pool"] = fake_pool_mod
        injected_stubs["psycopg_pool"] = fake_pool_mod

    try:
        adapter = importlib.import_module("planner_app.recommender_adapter")
        engine = object.__new__(adapter.PlannerEngine)
        engine.city_aliases_map = {"Marrakech": ("marrakech",)}
        engine.cities = {101: ("Marrakech", "OSM"), 102: ("Marrakech", "OSM"), 103: ("Marrakech", "OSM")}
        engine.places = {
            101: {"place_id": 101, "city": "Marrakech", "latitude": 31.63, "longitude": -8.00, "description_excerpt": "A"},
            102: {"place_id": 102, "city": "Marrakech", "latitude": 31.63, "longitude": -8.00, "description_excerpt": "B"},
            103: {"place_id": 103, "city": "Marrakech", "latitude": 31.63, "longitude": -8.00, "description_excerpt": "C"},
        }

        class _FakeML:
            def __init__(self):
                self.recommender = types.SimpleNamespace(categories={"Musée", "Jardin"})

            def recommend(self, req):
                return {
                    "recommendations": [
                        {"id": 101, "name": "Lieu A", "category": "Musée", "ranking_score": 0.80, "distance_km": 1.0},
                        {"id": 102, "name": "Lieu B", "category": "Jardin", "ranking_score": 0.75, "distance_km": 1.2},
                        {"id": 103, "name": "Lieu C", "category": "Musée", "ranking_score": 0.50, "distance_km": 2.0},
                    ]
                }

        engine.ml = _FakeML()
        # 102 gets strong positive feedback (~+0.096), 101 gets negative (~-0.096), 103 has none
        engine.pool = _FakePool(
            [
                {"target_ref": "101", "helpful_count": 0, "total_count": 20},
                {"target_ref": "102", "helpful_count": 20, "total_count": 20},
            ]
        )
        res = engine.recommend(RecommendationInput(city="Marrakech", limit=3))
        ids = [i["place_id"] for i in res["items"]]
        assert ids == [102, 101, 103]
        assert "retours utilisateurs" in res["items"][0]["explanation"]
        assert "feedback_adjustment" in res["items"][0]
        assert "retours utilisateurs" in res["items"][1]["explanation"]
        assert "retours utilisateurs" not in res["items"][2]["explanation"]
        assert "feedback_adjustment" not in res["items"][2]
    finally:
        if injected_stubs and not adapter_was_loaded:
            sys.modules.pop("planner_app.recommender_adapter", None)
        for name in injected_stubs:
            sys.modules.pop(name, None)


def test_backward_compatibility_when_external_apis_disabled():
    engine = _FakeEngine(_sample_marrakech_places()[:3])
    plan = trip_planner.generate(engine, _make_trip_request(days=1))
    assert plan.route_geometry is None
    assert plan.days[0].weather is None
    assert plan.methodology["weather_source"] is None
    assert plan.methodology["routing_engine"] is None
    assert plan.methodology["distance"] == "haversine_straight_line"
    assert plan.warnings[0] == "Distances à vol d’oiseau uniquement; elles ne sont pas des distances routières."
    leg = plan.days[0].visits[1].from_previous
    assert leg is not None
    assert leg.distance_kind == "straight_line"
    assert leg.duration_minutes is None
    assert leg.duration_note == "Durée non calculée : aucun moteur d’itinéraire routier n’est connecté."


def test_weather_default_disabled_under_pytest(monkeypatch):
    monkeypatch.delenv("WEATHER_API_ENABLED", raising=False)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/test_planner_upgrades.py::test_x (call)")
    assert weather.weather_api_enabled() is False

    monkeypatch.setenv("WEATHER_API_ENABLED", "true")
    assert weather.weather_api_enabled() is True

    monkeypatch.delenv("WEATHER_API_ENABLED", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert weather.weather_api_enabled() is True


def test_ssrf_redirects_response_size_and_cache_bounds(monkeypatch):
    for bad_url in (
        "https://osrm.example.com\r\nX-Injected: 1",
        "https://user:pass@osrm.example.com",
        "https://osrm.example.com?foo=bar",
        "https://osrm.example.com#frag",
        "http://169.254.169.254/latest/meta-data",
        "http://0.0.0.0:5000",
        "http://224.0.0.1:5000",
    ):
        monkeypatch.setenv("OSRM_BASE_URL", bad_url)
        assert routing.osrm_base_url() == "", f"Expected rejected URL: {bad_url!r}"

    for allowed_url in ("http://127.0.0.1:5000", "http://osrm:5000", "https://router.project-osrm.org"):
        monkeypatch.setenv("OSRM_BASE_URL", allowed_url)
        assert routing.osrm_base_url() == allowed_url

    # Redirect handlers refuse HTTP redirects explicitly
    with pytest.raises(urllib.error.URLError):
        weather._NoRedirectHandler().redirect_request(None, None, 302, "Found", {}, "http://169.254.169.254")
    with pytest.raises(urllib.error.URLError):
        routing._NoRedirectHandler().redirect_request(None, None, 302, "Found", {}, "http://169.254.169.254")

    # Oversized JSON responses are rejected cleanly (return None via fetch_*)
    class _OversizedResponse:
        def read(self, size=-1):
            return b"x" * (weather.MAX_RESPONSE_BYTES + 1 if size < 0 else size)

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    monkeypatch.setenv("WEATHER_API_ENABLED", "true")
    monkeypatch.setattr(weather.urllib.request, "build_opener", lambda *h: _FakeOpener(lambda r, t: _OversizedResponse()))
    assert weather.fetch_daily_weather(31.63, -8.00, 1) is None

    monkeypatch.setenv("OSRM_BASE_URL", "https://osrm.example.test")
    monkeypatch.setattr(routing.urllib.request, "build_opener", lambda *h: _FakeOpener(lambda r, t: _OversizedResponse()))
    assert routing.fetch_route([{"latitude": 31.6, "longitude": -8.0}, {"latitude": 31.7, "longitude": -8.1}]) is None

    # Cache stays bounded at MAX_CACHE_ENTRIES
    sample_day = [
        weather.DayWeather(date="2027-05-01", condition="clear", label_fr="Ensoleillé", temp_min_c=15.0, temp_max_c=25.0)
    ]
    for i in range(weather.MAX_CACHE_ENTRIES + 20):
        weather._store_cache_entry((round(i * 0.01, 2), -8.0, 1), sample_day)
    assert len(weather._CACHE) == weather.MAX_CACHE_ENTRIES

    sample_route = routing.RouteResult(legs=[(1.0, 5)], geometry=[[31.6, -8.0], [31.7, -8.1]])
    for i in range(routing.MAX_CACHE_ENTRIES + 20):
        routing._store_cache_entry(("https://osrm.example.test", "driving", ((i, -8.0), (i + 1, -8.0))), sample_route)
    assert len(routing._CACHE) == routing.MAX_CACHE_ENTRIES


def test_visit_minutes_cap_enforced_for_two_hour_day(monkeypatch):
    monkeypatch.setenv("WEATHER_API_ENABLED", "false")
    museum_engine = _FakeEngine(
        [
            {
                "place_id": 20,
                "name": "Musée A",
                "category": "Musée",
                "latitude": 31.631,
                "longitude": -7.991,
                "city": "Marrakech",
                "score": 0.99,
                "osm_tags": {},
            },
            {
                "place_id": 21,
                "name": "Musée B",
                "category": "Musée",
                "latitude": 31.632,
                "longitude": -7.992,
                "city": "Marrakech",
                "score": 0.95,
                "osm_tags": {},
            },
            {
                "place_id": 22,
                "name": "Musée C",
                "category": "Musée",
                "latitude": 31.633,
                "longitude": -7.993,
                "city": "Marrakech",
                "score": 0.92,
                "osm_tags": {},
            },
            {
                "place_id": 23,
                "name": "Musée D",
                "category": "Musée",
                "latitude": 31.634,
                "longitude": -7.994,
                "city": "Marrakech",
                "score": 0.90,
                "osm_tags": {},
            },
        ]
    )
    req = _make_trip_request(days=2, available_hours_per_day=2, pace="active")
    plan = trip_planner.generate(museum_engine, req)
    assert all(day.visit_minutes <= 120 for day in plan.days)
    assert any("adapté au temps disponible" in w for w in plan.warnings)


def test_reorder_day_clears_stale_osrm_geometry_on_fallback(monkeypatch):
    injected_stubs = {}
    mods_before = set(sys.modules)
    if importlib.util.find_spec("psycopg") is None:
        fake_psycopg = types.ModuleType("psycopg")
        fake_psycopg.Error = Exception
        fake_rows = types.ModuleType("psycopg.rows")
        fake_rows.dict_row = object()
        fake_psycopg.rows = fake_rows
        sys.modules["psycopg"] = fake_psycopg
        sys.modules["psycopg.rows"] = fake_rows
        injected_stubs["psycopg"] = fake_psycopg
        injected_stubs["psycopg.rows"] = fake_rows
    if importlib.util.find_spec("psycopg_pool") is None:
        fake_pool_mod = types.ModuleType("psycopg_pool")
        fake_pool_mod.ConnectionPool = type(
            "ConnectionPool",
            (),
            {"check_connection": staticmethod(lambda conn: None), "__init__": lambda self, *a, **kw: None},
        )
        sys.modules["psycopg_pool"] = fake_pool_mod
        injected_stubs["psycopg_pool"] = fake_pool_mod

    try:
        from fastapi.testclient import TestClient
        import uuid as _uuid

        from planner_app import main as planner_main
        from shared.auth_client import require_user
        from shared.config import ServiceSettings

        plan_id = _uuid.uuid4()
        user_id = "00000000-0000-0000-0000-000000000001"
        base_engine = _FakeEngine(_sample_marrakech_places()[:2])
        initial_plan = trip_planner.generate(base_engine, _make_trip_request(days=1)).model_copy(
            update={
                "plan_id": str(plan_id),
                "route_geometry": [[31.6417, -8.0031], [31.6380, -8.0100]],
                "methodology": {"distance": "osrm_road_routing", "routing_engine": "osrm"},
                "warnings": ["Distances et durées routières estimées via OSRM (hors trafic temps réel)."],
            }
        )
        # Mark initial leg as road to confirm reorder replaces it cleanly on fallback
        initial_plan.days[0].visits[1].from_previous = trip_planner.TravelLeg(
            distance_km=2.0,
            distance_kind="road",
            duration_minutes=10,
            duration_note=routing.OSRM_DURATION_NOTE,
        )

        saved_store = {str(plan_id): initial_plan.model_dump(mode="json")}

        class _StoreResult:
            def __init__(self, rows):
                self._rows = rows

            def fetchone(self):
                return self._rows[0] if self._rows else None

        class _StoreConn:
            def execute(self, sql, params=()):
                q = " ".join(sql.split()).upper()
                if q.startswith("SELECT PLAN FROM APP_TRAVEL.SAVED_PLANS"):
                    pid = str(params[0])
                    return _StoreResult([{"plan": json.loads(json.dumps(saved_store[pid]))}] if pid in saved_store else [])
                if q.startswith("UPDATE APP_TRAVEL.SAVED_PLANS"):
                    pid = str(params[3])
                    saved_store[pid] = json.loads(params[2])
                    return _StoreResult([{"id": pid}])
                return _StoreResult([])

        class _StorePool:
            closed = False

            def open(self):
                pass

            def close(self):
                pass

            @contextmanager
            def connection(self, timeout=None):
                yield _StoreConn()

        base_engine.pool = _StorePool()
        base_engine.open = lambda: None
        base_engine.close = lambda: None
        base_engine.db_healthy = lambda: True

        app = planner_main.create_app(
            ServiceSettings(origins=("http://localhost:8081",)),
            engine_factory=lambda: base_engine,
        )
        app.dependency_overrides[require_user] = lambda: {"id": user_id, "email": "alice@example.com"}

        monkeypatch.setenv("OSRM_BASE_URL", "")
        with TestClient(app) as client:
            ids = [v.place_id for v in initial_plan.days[0].visits]
            resp = client.post(
                f"/api/v1/planner/trips/{plan_id}/reorder",
                json={"day": 1, "place_ids": list(reversed(ids))},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["route_geometry"] is None
            assert body["methodology"]["distance"] == "haversine_straight_line"
            assert body["methodology"]["routing_engine"] is None
            assert body["days"][0]["visits"][1]["from_previous"]["distance_kind"] == "straight_line"
            assert body["days"][0]["visits"][1]["from_previous"]["duration_minutes"] is None
            assert body["warnings"][0] == "Distances à vol d’oiseau uniquement; elles ne sont pas des distances routières."
    finally:
        if injected_stubs:
            for mod_name in ("planner_app.main", "planner_app.recommender_adapter", "planner_app.feedback_routes"):
                if mod_name not in mods_before:
                    sys.modules.pop(mod_name, None)
            for name in injected_stubs:
                sys.modules.pop(name, None)
