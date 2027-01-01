#!/usr/bin/env python3
"""Reproducible end-to-end demo & smoke verification script for SmartTourism Morocco V2.

Zero third-party dependencies (uses Python stdlib ``urllib`` only).
Exercises the full microservices flow through the Caddy API Gateway (default:
http://127.0.0.1:8000), measuring real wall-clock latency (ms) and verifying
``X-Request-ID`` propagation on every call.

Usage examples:
    python dev/demo_e2e.py --dry-run
    python dev/demo_e2e.py --base-url http://127.0.0.1:8000
    python dev/demo_e2e.py --base-url http://127.0.0.1:8000 --check-persistence --json
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import secrets
import sys
import time
from typing import Any
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest


ALLOWED_RAG_STATUSES = {
    "answer",
    "excerpt",
    "insufficient",
    "no_results",
    "no_evidence",
    "unsupported",
    "ambiguous",
}

DRY_RUN_PLAN = [
    ("gateway.live", "GET /api/v1/live (X-Request-ID echo)"),
    ("gateway.health", "GET /api/v1/health (db + microservices readiness)"),
    ("gateway.internal_blocked", "POST /internal/verify (must not be exposed by gateway -> 404)"),
    ("auth.nul_rejected", "POST /api/v1/auth/register with NUL byte -> 422"),
    ("auth.register_users", "POST /api/v1/auth/register for synthetic users A & B -> 201"),
    ("auth.login_users", "POST /api/v1/auth/login for synthetic users A & B -> 200"),
    ("auth.me", "GET /api/v1/auth/me (Bearer A) -> 200"),
    ("catalogue.search", "GET /api/v1/places?city=Marrakech&limit=5 -> 200"),
    ("catalogue.filters", "GET /api/v1/places/filters (no Ceuta/Melilla) -> 200"),
    ("catalogue.nearby_postgis", "GET /api/v1/places/nearby (Marrakech 5km PostGIS) -> 200"),
    ("catalogue.guides_anonymized", "GET /api/v1/travel/guides (TOURISM_PUBLISH_GUIDE_NAMES=0) -> 200"),
    ("planner.recommendations", "POST /api/v1/recommendations (Marrakech) -> 200"),
    ("planner.budget", "POST /api/v1/planner/budget (transparent MAD calculation) -> 200"),
    ("planner.generate", "POST /api/v1/planner/generate (2 days, 2 travelers) -> 200"),
    ("planner.corridor", "POST /api/v1/planner/generate (Casablanca -> Rabat corridor + weather) -> 200"),
    ("planner.trip_unauth_denied", "POST /api/v1/planner/trips without Bearer -> 401"),
    ("planner.trip_save_and_idor", "Save trip as A -> 201, read as B -> 404, read as A -> 200"),
    ("rag.delegate_planner", "POST /api/v1/assistant/conversation (trip prompt -> planner) -> 200"),
    ("rag.ticket_price", "POST /api/v1/assistant/conversation (Palais Bahia ticket -> rag) -> 200"),
    ("rag.documentary", "POST /api/v1/assistant/conversation (Koutoubia documentary -> rag, place_id=59) -> 200"),
    ("history.crud_and_idor", "POST /api/v1/history (A) -> 201, GET (A) -> 200, DELETE (B) -> 404"),
    ("feedback.submit_and_summary", "POST /api/v1/feedback (A👍, B👎), /mine (A), /summary -> 200"),
    ("persistence.verify", "Optional (--check-persistence): re-read saved trip, history, feedback"),
    ("cleanup", "Delete synthetic trip & history (A), logout refresh tokens (A & B)"),
]


@dataclass
class StepResult:
    step: str
    status: str  # PASS | FAIL | SKIP
    http_status: int | None
    latency_ms: float
    request_id: str | None
    request_id_echoed: bool | None
    detail: str


@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    body_text: str
    latency_ms: float
    request_id: str

    def json(self) -> Any:
        if not self.body_text:
            return None
        return json.loads(self.body_text)

    @property
    def echoed_request_id(self) -> str | None:
        return self.headers.get("x-request-id")

    @property
    def request_id_matches(self) -> bool:
        return self.echoed_request_id == self.request_id


class ApiError(RuntimeError):
    """Raised when an HTTP request cannot reach the gateway."""


def _make_request_id(step: str) -> str:
    slug = step.replace(".", "-")[:24]
    return f"demo-{slug}-{secrets.token_hex(4)}"


def _request(
    base_url: str,
    method: str,
    path: str,
    *,
    timeout: float,
    step: str,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
    bearer: str | None = None,
) -> HttpResponse:
    url = base_url.rstrip("/") + path
    if params:
        url = f"{url}?{urlparse.urlencode(params)}"
    req_id = _make_request_id(step)
    headers = {
        "Accept": "application/json",
        "X-Request-ID": req_id,
    }
    data = None
    if json_body is not None:
        data = json.dumps(json_body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"

    req = urlrequest.Request(url, data=data, headers=headers, method=method)
    parsed = urlparse.urlsplit(url)
    host = (parsed.hostname or "").lower()
    opener = (
        urlrequest.build_opener(urlrequest.ProxyHandler({}))
        if host in {"127.0.0.1", "localhost", "::1"}
        else urlrequest.build_opener()
    )
    start = time.perf_counter()
    try:
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            elapsed = (time.perf_counter() - start) * 1000.0
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return HttpResponse(resp.status, resp_headers, raw, elapsed, req_id)
    except urlerror.HTTPError as err:
        raw = err.read().decode("utf-8", errors="replace") if err.fp else ""
        elapsed = (time.perf_counter() - start) * 1000.0
        resp_headers = {k.lower(): v for k, v in err.headers.items()} if err.headers else {}
        return HttpResponse(err.code, resp_headers, raw, elapsed, req_id)
    except (urlerror.URLError, TimeoutError, OSError) as err:
        elapsed = (time.perf_counter() - start) * 1000.0
        raise ApiError(f"Connection error after {elapsed:.1f} ms for {method} {path}: {err}") from err


def _synthetic_user(tag: str, run_id: str) -> dict[str, str]:
    # Non-PII synthetic identity under RFC 2606 .invalid TLD + random runtime password
    return {
        "display_name": f"Demo User {tag.upper()} {run_id[:4]}",
        "email": f"demo_{tag}_{run_id}@example.com",
        "password": f"Sm@rt{secrets.token_urlsafe(14)}9!",
    }


def _check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_demo(
    base_url: str,
    *,
    timeout: float = 30.0,
    check_persistence: bool = False,
    keep_data: bool = False,
) -> tuple[list[StepResult], int]:
    results: list[StepResult] = []
    run_id = secrets.token_hex(4)
    user_a = _synthetic_user("a", run_id)
    user_b = _synthetic_user("b", run_id)
    state: dict[str, Any] = {
        "token_a": None,
        "token_b": None,
        "refresh_a": None,
        "refresh_b": None,
        "plan_id": None,
        "history_id": None,
        "feedback_ref_a": f"demo-rag-{run_id}",
        "feedback_ref_b": f"demo-planner-{run_id}",
    }

    def record(
        step: str,
        fn,
    ) -> bool:
        t0 = time.perf_counter()
        try:
            resp, detail = fn()
            ok_req_id = resp.request_id_matches if resp is not None else None
            results.append(
                StepResult(
                    step=step,
                    status="PASS",
                    http_status=resp.status if resp is not None else None,
                    latency_ms=round(resp.latency_ms if resp is not None else (time.perf_counter() - t0) * 1000.0, 2),
                    request_id=resp.request_id if resp is not None else None,
                    request_id_echoed=ok_req_id,
                    detail=detail,
                )
            )
            return True
        except Exception as exc:  # noqa: BLE001 — aggregate every step result cleanly
            elapsed = (time.perf_counter() - t0) * 1000.0
            results.append(
                StepResult(
                    step=step,
                    status="FAIL",
                    http_status=None,
                    latency_ms=round(elapsed, 2),
                    request_id=None,
                    request_id_echoed=None,
                    detail=str(exc),
                )
            )
            return False

    # 1. Gateway health & exposure checks
    def step_live():
        r = _request(base_url, "GET", "/api/v1/live", timeout=timeout, step="gateway.live")
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        return r, "live OK, X-Request-ID echoed"

    if not record("gateway.live", step_live):
        return results, 1

    def step_health():
        r = _request(base_url, "GET", "/api/v1/health", timeout=timeout, step="gateway.health")
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        data = r.json()
        _check(data.get("api") == "ok", f"api != ok: {data}")
        _check(data.get("postgresql") is True, f"postgresql not healthy: {data}")
        services = data.get("services") or {}
        for key in ("auth", "catalogue", "planner_ml", "ai_rag"):
            _check(services.get(key) is True, f"service {key!r} not ready: {services}")
        ollama_state = "up" if data.get("ollama") else "offline (optional)"
        return r, f"status={data.get('status')}, pg=ok, services=4/4, ollama={ollama_state}"

    record("gateway.health", step_health)

    def step_internal_blocked():
        r = _request(base_url, "POST", "/internal/verify", timeout=timeout, step="gateway.internal_blocked")
        _check(r.status in (403, 404), f"gateway must block /internal/verify (403/404), got {r.status}")
        return r, f"blocked with HTTP {r.status}"

    record("gateway.internal_blocked", step_internal_blocked)

    # 2. Auth service: validation, register, login, /me
    def step_auth_nul():
        r = _request(
            base_url,
            "POST",
            "/api/v1/auth/register",
            timeout=timeout,
            step="auth.nul_rejected",
            json_body={
                "display_name": "Bad\x00Name",
                "email": f"nul_{run_id}@example.com",
                "password": f"Sm@rt{secrets.token_urlsafe(14)}9!",
            },
        )
        _check(r.status == 422, f"expected 422 for NUL byte, got {r.status}")
        return r, "NUL byte rejected with HTTP 422"

    record("auth.nul_rejected", step_auth_nul)

    def step_register():
        r_a = _request(base_url, "POST", "/api/v1/auth/register", timeout=timeout, step="auth.reg_a", json_body=user_a)
        _check(r_a.status == 201, f"user A register failed: {r_a.status} {r_a.body_text[:160]}")
        _check("no-store" in r_a.headers.get("cache-control", ""), "missing cache-control: no-store")
        r_b = _request(base_url, "POST", "/api/v1/auth/register", timeout=timeout, step="auth.reg_b", json_body=user_b)
        _check(r_b.status == 201, f"user B register failed: {r_b.status} {r_b.body_text[:160]}")
        _check(r_a.request_id_matches and r_b.request_id_matches, "X-Request-ID not echoed on register")
        r_a.latency_ms += r_b.latency_ms
        return r_a, "registered synthetic users A & B (cache-control: no-store)"

    auth_ok = record("auth.register_users", step_register)

    def step_login():
        _check(auth_ok, "skipped because registration failed")
        r_a = _request(
            base_url,
            "POST",
            "/api/v1/auth/login",
            timeout=timeout,
            step="auth.login_a",
            json_body={"email": user_a["email"], "password": user_a["password"]},
        )
        _check(r_a.status == 200, f"user A login failed: {r_a.status}")
        d_a = r_a.json()
        state["token_a"] = d_a["access_token"]
        state["refresh_a"] = d_a["refresh_token"]

        r_b = _request(
            base_url,
            "POST",
            "/api/v1/auth/login",
            timeout=timeout,
            step="auth.login_b",
            json_body={"email": user_b["email"], "password": user_b["password"]},
        )
        _check(r_b.status == 200, f"user B login failed: {r_b.status}")
        d_b = r_b.json()
        state["token_b"] = d_b["access_token"]
        state["refresh_b"] = d_b["refresh_token"]
        r_a.latency_ms += r_b.latency_ms
        return r_a, "logged in synthetic users A & B (opaque Bearer tokens)"

    login_ok = record("auth.login_users", step_login)

    def step_me():
        _check(login_ok and state["token_a"], "missing user A bearer token")
        r = _request(base_url, "GET", "/api/v1/auth/me", timeout=timeout, step="auth.me", bearer=state["token_a"])
        _check(r.status == 200, f"expected 200, got {r.status}")
        _check(r.json().get("email") == user_a["email"].lower(), "profile email mismatch")
        _check(r.request_id_matches, "X-Request-ID not echoed on /auth/me")
        return r, f"verified profile for {user_a['email']}"

    record("auth.me", step_me)

    # 3. Catalogue service: search, PostGIS nearby, guide anonymization
    def step_cat_search():
        r = _request(
            base_url,
            "GET",
            "/api/v1/places",
            timeout=timeout,
            step="catalogue.search",
            params={"city": "Marrakech", "limit": 5},
        )
        _check(r.status == 200, f"expected 200, got {r.status}")
        data = r.json()
        _check(data.get("total", 0) > 0 and len(data.get("items", [])) > 0, "no Marrakech places returned")
        _check(r.request_id_matches, "X-Request-ID not echoed on /places")
        return r, f"total={data['total']} places in Marrakech"

    record("catalogue.search", step_cat_search)

    def step_cat_filters():
        r = _request(base_url, "GET", "/api/v1/places/filters", timeout=timeout, step="catalogue.filters")
        _check(r.status == 200, f"expected 200, got {r.status}")
        cities = r.json().get("cities") or []
        _check("Ceuta" not in cities and "Melilla" not in cities, "Ceuta/Melilla leaked into filters")
        return r, f"{len(cities)} cities, Ceuta/Melilla excluded"

    record("catalogue.filters", step_cat_filters)

    def step_cat_nearby():
        r = _request(
            base_url,
            "GET",
            "/api/v1/places/nearby",
            timeout=timeout,
            step="catalogue.nearby",
            params={"latitude": 31.6295, "longitude": -7.9811, "radius_km": 5, "limit": 5},
        )
        _check(r.status == 200, f"expected 200, got {r.status}")
        items = r.json()
        _check(isinstance(items, list) and len(items) > 0, "PostGIS nearby returned empty list")
        _check("distance_km" in items[0], "distance_km missing from nearby result")
        return r, f"{len(items)} nearby places (closest={items[0]['distance_km']:.2f} km)"

    record("catalogue.nearby_postgis", step_cat_nearby)

    def step_guides_privacy():
        r = _request(base_url, "GET", "/api/v1/travel/guides", timeout=timeout, step="catalogue.guides", params={"limit": 10})
        _check(r.status == 200, f"expected 200, got {r.status}")
        items = r.json().get("items") or []
        for row in items:
            _check(row.get("first_name") is None, f"guide first_name not anonymized: {row.get('id')}")
            _check(row.get("last_name") == "Guide", f"guide last_name not anonymized: {row.get('id')}")
        return r, f"checked {len(items)} guides (total={r.json().get('total', 0)}): anonymized=True"

    record("catalogue.guides_anonymized", step_guides_privacy)

    # 4. Planner-ML service: recommendations, budget, itinerary, saved trip + anti-IDOR
    def step_rec():
        r = _request(
            base_url,
            "POST",
            "/api/v1/recommendations",
            timeout=timeout,
            step="planner.rec",
            json_body={"city": "Marrakech", "limit": 5},
        )
        _check(r.status == 200, f"expected 200, got {r.status}")
        items = r.json().get("items") or []
        _check(len(items) > 0, "recommendations returned empty items")
        _check(r.request_id_matches, "X-Request-ID not echoed on /recommendations")
        return r, f"{len(items)} recommendations returned"

    record("planner.recommendations", step_rec)

    def step_budget():
        r = _request(
            base_url,
            "POST",
            "/api/v1/planner/budget",
            timeout=timeout,
            step="planner.budget",
            json_body={
                "budget": 3500,
                "travelers": 2,
                "days": 2,
                "costs": [
                    {"category": "accommodation", "amount": 1200, "pricing": "user_provided"},
                    {"category": "activities", "pricing": "unknown"},
                ],
            },
        )
        _check(r.status == 200, f"expected 200, got {r.status}")
        data = r.json()
        _check(data.get("status") == "indeterminate", f"expected indeterminate for unknown cost, got {data.get('status')}")
        return r, f"payable={data.get('payable_total')} MAD, status={data.get('status')}"

    record("planner.budget", step_budget)

    trip_payload = {
        "destination": "Marrakech",
        "days": 2,
        "travelers": 2,
        "budget": {"budget": 3500, "travelers": 2, "days": 2, "costs": []},
    }

    def step_generate():
        r = _request(base_url, "POST", "/api/v1/planner/generate", timeout=timeout, step="planner.gen", json_body=trip_payload)
        _check(r.status == 200, f"expected 200, got {r.status}")
        days = r.json().get("days") or []
        _check(len(days) == 2, f"expected 2 days, got {len(days)}")
        return r, f"generated {len(days)}-day itinerary for Marrakech"

    record("planner.generate", step_generate)

    def step_corridor():
        corridor_payload = {
            "origin": "Casablanca",
            "destination": "Rabat",
            "days": 2,
            "travelers": 2,
            "budget": {"budget": 2500, "travelers": 2, "days": 2, "costs": []},
        }
        r = _request(base_url, "POST", "/api/v1/planner/generate", timeout=timeout, step="planner.corridor", json_body=corridor_payload)
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        data = r.json()
        summary = data.get("route_summary") or {}
        _check(summary.get("origin") == "Casablanca", f"expected origin=Casablanca, got {summary.get('origin')}")
        _check(summary.get("destination") == "Rabat", f"expected destination=Rabat, got {summary.get('destination')}")
        stops = summary.get("en_route_stops", 0)
        _check(isinstance(stops, int) and stops >= 1, f"expected en_route_stops >= 1, got {stops}")
        days = data.get("days") or []
        day0_weather = days[0].get("weather") if days else None
        if isinstance(day0_weather, dict) and day0_weather.get("condition"):
            weather_note = (
                f"weather=open_meteo({day0_weather.get('condition')},"
                f"{day0_weather.get('temp_min_c')}..{day0_weather.get('temp_max_c')}C)"
            )
        else:
            weather_note = "weather=none (Open-Meteo unavailable or offline)"
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        return (
            r,
            f"Casablanca->Rabat ({summary.get('corridor_distance_km')} km, en_route_stops={stops}), {weather_note}",
        )

    record("planner.corridor", step_corridor)

    def step_trip_unauth():
        r = _request(base_url, "POST", "/api/v1/planner/trips", timeout=timeout, step="planner.unauth", json_body=trip_payload)
        _check(r.status == 401, f"expected 401 without Bearer, got {r.status}")
        return r, "unauthenticated trip save denied (401)"

    record("planner.trip_unauth_denied", step_trip_unauth)

    def step_trip_idor():
        _check(login_ok and state["token_a"] and state["token_b"], "missing auth tokens")
        r_save = _request(
            base_url,
            "POST",
            "/api/v1/planner/trips",
            timeout=timeout,
            step="planner.save",
            json_body=trip_payload,
            bearer=state["token_a"],
        )
        _check(r_save.status == 201, f"save trip failed: {r_save.status} {r_save.body_text[:160]}")
        plan_id = r_save.json()["plan_id"]
        state["plan_id"] = plan_id

        r_idor = _request(
            base_url,
            "GET",
            f"/api/v1/planner/trips/{plan_id}",
            timeout=timeout,
            step="planner.idor",
            bearer=state["token_b"],
        )
        _check(r_idor.status == 404, f"anti-IDOR failed: user B got {r_idor.status} on A's trip")

        r_own = _request(
            base_url,
            "GET",
            f"/api/v1/planner/trips/{plan_id}",
            timeout=timeout,
            step="planner.own",
            bearer=state["token_a"],
        )
        _check(r_own.status == 200, f"owner read failed: {r_own.status}")
        _check(r_save.request_id_matches and r_idor.request_id_matches and r_own.request_id_matches, "X-Request-ID mismatch")
        r_save.latency_ms += r_idor.latency_ms + r_own.latency_ms
        return r_save, f"saved plan_id={plan_id[:8]}…, B->404 (anti-IDOR), A->200"

    record("planner.trip_save_and_idor", step_trip_idor)

    # 5. AI-RAG service: delegation to planner + ticket-price routing + documentary query
    def step_rag_delegate():
        r = _request(
            base_url,
            "POST",
            "/api/v1/assistant/conversation",
            timeout=timeout,
            step="rag.delegate",
            json_body={"message": "Organise un voyage de 3 jours à Marrakech pour 2 personnes avec 3000 DH"},
        )
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        body = r.json()
        _check(body.get("kind") == "planner", f"expected kind=planner, got {body.get('kind')}")
        _check((body.get("planner") or {}).get("plan") is not None, "delegated planner plan is None")
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        return r, "delegated to planner-ml-service, plan returned, X-Request-ID echoed"

    record("rag.delegate_planner", step_rag_delegate)

    def step_rag_ticket():
        r = _request(
            base_url,
            "POST",
            "/api/v1/assistant/conversation",
            timeout=timeout,
            step="rag.ticket",
            json_body={"message": "Quel est le prix du billet d'entrée du Palais Bahia ?"},
        )
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        body = r.json()
        _check(body.get("kind") == "rag", f"ticket question should route to rag, got {body.get('kind')}")
        rag_status = (body.get("rag") or {}).get("status")
        _check(rag_status != "provider_error", f"provider_error returned: {body.get('rag')}")
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        return r, f"routed to rag, status={rag_status}, X-Request-ID echoed"

    record("rag.ticket_price", step_rag_ticket)

    def step_rag_doc():
        r = _request(
            base_url,
            "POST",
            "/api/v1/assistant/conversation",
            timeout=timeout,
            step="rag.doc",
            json_body={"message": "Parle-moi de la mosquée Koutoubia à Marrakech"},
        )
        _check(r.status == 200, f"expected 200, got {r.status}: {r.body_text[:160]}")
        body = r.json()
        _check(body.get("kind") == "rag", f"expected kind=rag, got {body.get('kind')}")
        rag = body.get("rag") or {}
        rag_status = rag.get("status")
        _check(rag_status in ALLOWED_RAG_STATUSES, f"unexpected rag status: {rag_status}")
        retrieved = rag.get("retrieved_places") or []
        _check(len(retrieved) >= 1, f"expected at least 1 retrieved place, got 0 (rag={rag})")
        top = retrieved[0]
        top_id = top.get("place_id")
        top_name = top.get("name") or top.get("title") or "?"
        _check(top_id != 21, f"regression: retrieved Synagogue Laazama (place_id=21) instead of Koutoubia")
        _check(top_id == 59, f"expected retrieved_places[0].place_id==59 (Koutoubia Gardens), got {top_id} ({top_name})")
        _check(r.request_id_matches, f"X-Request-ID mismatch: sent {r.request_id}, got {r.echoed_request_id}")
        return r, f"grounded rag response, status={rag_status}, top_place={top_id} ({top_name})"

    record("rag.documentary", step_rag_doc)

    # 6. History CRUD + anti-IDOR
    def step_history():
        _check(login_ok and state["token_a"] and state["token_b"], "missing auth tokens")
        r_post = _request(
            base_url,
            "POST",
            "/api/v1/history",
            timeout=timeout,
            step="history.post",
            json_body={"kind": "rag", "summary": f"Demo smoke query {run_id}", "metadata": {"lang": "fr"}},
            bearer=state["token_a"],
        )
        _check(r_post.status == 201, f"history POST failed: {r_post.status}")
        entry_id = r_post.json()["id"]
        state["history_id"] = entry_id

        r_list = _request(base_url, "GET", "/api/v1/history", timeout=timeout, step="history.list", bearer=state["token_a"])
        _check(r_list.status == 200, f"history GET failed: {r_list.status}")
        _check(any(item["id"] == entry_id for item in r_list.json()), "created history entry not found in list")

        r_idor = _request(
            base_url,
            "DELETE",
            f"/api/v1/history/{entry_id}",
            timeout=timeout,
            step="history.idor",
            bearer=state["token_b"],
        )
        _check(r_idor.status == 404, f"anti-IDOR failed: user B got {r_idor.status} deleting A's history")
        r_post.latency_ms += r_list.latency_ms + r_idor.latency_ms
        return r_post, f"created id={entry_id[:8]}…, A listed, B delete->404 (anti-IDOR)"

    record("history.crud_and_idor", step_history)

    # 7. Validation feedback (👍/👎) + anonymous summary
    def step_feedback():
        _check(login_ok and state["token_a"] and state["token_b"], "missing auth tokens")
        r_a = _request(
            base_url,
            "POST",
            "/api/v1/feedback",
            timeout=timeout,
            step="fb.post_a",
            json_body={
                "target_type": "rag",
                "target_ref": state["feedback_ref_a"],
                "verdict": "helpful",
                "rating": 5,
                "comment": "Demo E2E thumbs-up",
            },
            bearer=state["token_a"],
        )
        _check(r_a.status == 201, f"feedback A failed: {r_a.status}")

        r_b = _request(
            base_url,
            "POST",
            "/api/v1/feedback",
            timeout=timeout,
            step="fb.post_b",
            json_body={
                "target_type": "planner",
                "target_ref": state["feedback_ref_b"],
                "verdict": "incomplete",
                "rating": 3,
                "comment": "Demo E2E thumbs-down",
            },
            bearer=state["token_b"],
        )
        _check(r_b.status == 201, f"feedback B failed: {r_b.status}")

        r_mine = _request(base_url, "GET", "/api/v1/feedback/mine", timeout=timeout, step="fb.mine", bearer=state["token_a"])
        _check(r_mine.status == 200, f"feedback/mine failed: {r_mine.status}")
        _check(any(x["target_ref"] == state["feedback_ref_a"] for x in r_mine.json()), "user A feedback missing in /mine")

        r_sum = _request(base_url, "GET", "/api/v1/feedback/summary", timeout=timeout, step="fb.summary")
        _check(r_sum.status == 200, f"feedback/summary failed: {r_sum.status}")
        s = r_sum.json()
        _check(s.get("total", 0) >= 2, f"expected total >= 2, got {s}")
        _check(0.0 <= s.get("helpful_rate", -1) <= 1.0, f"invalid helpful_rate: {s}")
        r_a.latency_ms += r_b.latency_ms + r_mine.latency_ms + r_sum.latency_ms
        return r_a, f"summary total={s['total']}, helpful_rate={s['helpful_rate']}, avg_rating={s.get('average_rating')}"

    record("feedback.submit_and_summary", step_feedback)

    # 8. Optional persistence re-read
    if check_persistence:
        def step_persistence():
            _check(state["plan_id"] and state["history_id"], "missing saved IDs to verify persistence")
            r_trip = _request(
                base_url,
                "GET",
                f"/api/v1/planner/trips/{state['plan_id']}",
                timeout=timeout,
                step="persist.trip",
                bearer=state["token_a"],
            )
            _check(r_trip.status == 200, f"persisted trip missing: {r_trip.status}")
            r_hist = _request(base_url, "GET", "/api/v1/history", timeout=timeout, step="persist.hist", bearer=state["token_a"])
            _check(any(x["id"] == state["history_id"] for x in r_hist.json()), "persisted history missing")
            r_fb = _request(base_url, "GET", "/api/v1/feedback/mine", timeout=timeout, step="persist.fb", bearer=state["token_a"])
            _check(any(x["target_ref"] == state["feedback_ref_a"] for x in r_fb.json()), "persisted feedback missing")
            r_trip.latency_ms += r_hist.latency_ms + r_fb.latency_ms
            return r_trip, "trip, history, and feedback re-read OK (note: feedback rows are append-only)"

        record("persistence.verify", step_persistence)
    else:
        results.append(StepResult("persistence.verify", "SKIP", None, 0.0, None, None, "pass --check-persistence to enable"))

    # 9. Cleanup
    if keep_data:
        results.append(StepResult("cleanup", "SKIP", None, 0.0, None, None, "--keep-data set"))
    else:
        def step_cleanup():
            total_ms = 0.0
            notes: list[str] = []
            last_resp: HttpResponse | None = None
            if state["history_id"] and state["token_a"]:
                r = _request(
                    base_url,
                    "DELETE",
                    f"/api/v1/history/{state['history_id']}",
                    timeout=timeout,
                    step="clean.hist",
                    bearer=state["token_a"],
                )
                _check(r.status == 204, f"history cleanup failed: {r.status}")
                total_ms += r.latency_ms
                last_resp = r
                notes.append("history deleted")
            if state["plan_id"] and state["token_a"]:
                r = _request(
                    base_url,
                    "DELETE",
                    f"/api/v1/planner/trips/{state['plan_id']}",
                    timeout=timeout,
                    step="clean.trip",
                    bearer=state["token_a"],
                )
                _check(r.status == 204, f"trip cleanup failed: {r.status}")
                total_ms += r.latency_ms
                last_resp = r
                notes.append("trip deleted")
            for label, tok in (("A", state["refresh_a"]), ("B", state["refresh_b"])):
                if tok:
                    r = _request(
                        base_url,
                        "POST",
                        "/api/v1/auth/logout",
                        timeout=timeout,
                        step=f"clean.logout_{label.lower()}",
                        json_body={"refresh_token": tok},
                    )
                    _check(r.status == 204, f"logout {label} failed: {r.status}")
                    total_ms += r.latency_ms
                    last_resp = r
                    notes.append(f"logout {label}")
            if last_resp is not None:
                last_resp.latency_ms = total_ms
            notes.append("2 synthetic feedback rows kept (no DELETE endpoint)")
            return last_resp, ", ".join(notes)

        record("cleanup", step_cleanup)

    failed = sum(1 for r in results if r.status == "FAIL")
    return results, (1 if failed else 0)


def _print_table(base_url: str, results: list[StepResult]) -> None:
    print(f"SmartTourism Morocco V2 — E2E Demo ({base_url})")
    print("-" * 92)
    print(f"{'STEP':<30} {'STATUS':<6} {'HTTP':<5} {'MS':>8}  {'REQ-ID':<6}  DETAIL")
    print("-" * 92)
    for r in results:
        http_s = str(r.http_status) if r.http_status is not None else "-"
        rid_s = "echo" if r.request_id_echoed is True else ("MISS" if r.request_id_echoed is False else "-")
        print(f"{r.step:<30} {r.status:<6} {http_s:<5} {r.latency_ms:>8.1f}  {rid_s:<6}  {r.detail}")
    print("-" * 92)
    passed = sum(1 for r in results if r.status == "PASS")
    failed = sum(1 for r in results if r.status == "FAIL")
    skipped = sum(1 for r in results if r.status == "SKIP")
    total_ms = sum(r.latency_ms for r in results if r.status in ("PASS", "FAIL"))
    print(f"Summary: {passed} PASS, {failed} FAIL, {skipped} SKIP | Total measured latency: {total_ms:.1f} ms")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="End-to-end smoke & demo script for SmartTourism Morocco V2 microservices."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="API Gateway base URL (default: http://127.0.0.1:8000).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Per-request timeout in seconds (default: 30.0).",
    )
    parser.add_argument(
        "--check-persistence",
        action="store_true",
        help="Re-read created trip, history, and feedback entries after creation.",
    )
    parser.add_argument(
        "--keep-data",
        action="store_true",
        help="Do not delete synthetic trip/history or log out demo sessions.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit JSON output instead of a human-readable table.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned E2E steps without contacting any server.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.dry_run:
        payload = {
            "mode": "dry-run",
            "base_url": args.base_url,
            "check_persistence": args.check_persistence,
            "keep_data": args.keep_data,
            "steps": [{"step": s, "description": d} for s, d in DRY_RUN_PLAN],
        }
        if args.json:
            print(json.dumps(payload, indent=2, ensure_ascii=False))
        else:
            print(f"DRY-RUN (no HTTP requests sent) — target: {args.base_url}")
            for idx, (step, desc) in enumerate(DRY_RUN_PLAN, start=1):
                print(f"  {idx:>2}. {step:<30} {desc}")
        return 0

    results, exit_code = run_demo(
        args.base_url,
        timeout=args.timeout,
        check_persistence=args.check_persistence,
        keep_data=args.keep_data,
    )
    if args.json:
        summary = {
            "mode": "live",
            "base_url": args.base_url,
            "passed": sum(1 for r in results if r.status == "PASS"),
            "failed": sum(1 for r in results if r.status == "FAIL"),
            "skipped": sum(1 for r in results if r.status == "SKIP"),
            "total_latency_ms": round(sum(r.latency_ms for r in results if r.status in ("PASS", "FAIL")), 2),
            "steps": [asdict(r) for r in results],
        }
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        _print_table(args.base_url, results)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
