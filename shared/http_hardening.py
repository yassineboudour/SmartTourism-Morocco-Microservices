"""Shared HTTP hardening, structured JSON logging, request IDs and metrics."""
from collections import Counter, OrderedDict
import hmac
import ipaddress
import json
import logging
import re
from threading import Lock
from time import monotonic, perf_counter
import uuid

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from .config import ServiceSettings, parse_trusted_proxies, resolve_client_ip

logger = logging.getLogger("uvicorn.error")
_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class DependencyUnavailable(Exception):
    """Raised when an upstream microservice or database is unavailable."""


class InvalidCriteria(ValueError):
    """Raised when caller filter criteria are invalid."""


class TrafficLimiter:
    def __init__(self):
        self.rows: OrderedDict[tuple[str, str], tuple[float, int]] = OrderedDict()
        self.lock = Lock()

    def allowed(self, key: tuple[str, str], limit: int) -> bool:
        now = monotonic()
        with self.lock:
            start, count = self.rows.get(key, (now, 0))
            if now - start >= 60:
                start, count = now, 0
            self.rows[key] = (start, count + 1)
            self.rows.move_to_end(key)
            if len(self.rows) > 4096:
                self.rows.popitem(last=False)
            return count < limit


class BodyLimit:
    def __init__(self, app, limit: int):
        self.app = app
        self.limit = limit

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            chunk = event.get("body", b"")
            if len(body) + len(chunk) > self.limit:
                return await JSONResponse({"detail": "Request body too large"}, status_code=413)(
                    scope, receive, send
                )
            body.extend(chunk)
            if not event.get("more_body", False):
                break
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        return await self.app(scope, replay, send)


def _is_loopback(host: str) -> bool:
    if host in {"local", "testclient"}:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _extract_metrics_token(request: Request) -> str:
    header_token = request.headers.get("x-metrics-token", "").strip()
    if header_token:
        return header_token
    authorization = request.headers.get("authorization", "").strip()
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return ""


def _resolve_request_id(request: Request) -> str:
    incoming = request.headers.get("x-request-id", "").strip()
    if incoming and _REQ_ID_RE.match(incoming):
        return incoming
    return uuid.uuid4().hex


def create_service_app(
    *,
    service_name: str,
    title: str,
    version: str = "2.0.0",
    settings: ServiceSettings | None = None,
    lifespan=None,
    rate_limits: tuple[tuple[str, int], ...] = (),
) -> FastAPI:
    """Create a hardened FastAPI microservice with shared middleware and observability."""
    cfg = settings or ServiceSettings.from_env()
    trusted_networks = parse_trusted_proxies(cfg.trusted_proxies)

    app = FastAPI(
        title=title,
        version=version,
        lifespan=lifespan,
        docs_url="/docs" if cfg.enable_docs else None,
        redoc_url="/redoc" if cfg.enable_docs else None,
        openapi_url="/openapi.json" if cfg.enable_docs else None,
    )
    app.state.service_name = service_name
    app.state.settings = cfg
    app.state.trusted_proxies = trusted_networks
    app.state.traffic_limiter = TrafficLimiter()
    app.add_middleware(BodyLimit, limit=cfg.body_limit)

    totals: Counter[str] = Counter()
    routes: dict[str, dict[str, float | int]] = {}

    @app.exception_handler(DependencyUnavailable)
    async def unavailable(_, error: DependencyUnavailable):
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.exception_handler(InvalidCriteria)
    async def invalid(_, error: InvalidCriteria):
        return JSONResponse({"detail": str(error)}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_, error: RequestValidationError):
        return JSONResponse(
            {"detail": [{"loc": entry["loc"], "type": entry["type"]} for entry in error.errors()]},
            status_code=422,
        )

    @app.get("/live", include_in_schema=False)
    def live_probe():
        return {"service": service_name, "api": "ok"}

    @app.get("/metrics", include_in_schema=False)
    async def metrics(request: Request):
        if cfg.metrics_loopback_only:
            client_ip = resolve_client_ip(request, trusted_networks)
            if not _is_loopback(client_ip):
                raise HTTPException(403, "Metrics endpoint restricted")
        if cfg.metrics_token:
            provided = _extract_metrics_token(request)
            if not provided or not hmac.compare_digest(provided, cfg.metrics_token):
                raise HTTPException(
                    401, "Metrics authentication required", headers={"WWW-Authenticate": "Bearer"}
                )
        return JSONResponse(
            {"service": service_name, "totals": dict(totals), "routes": routes},
            headers={"Cache-Control": "no-store"},
        )

    @app.middleware("http")
    async def harden_and_observe(request: Request, call_next):
        start = perf_counter()
        request_id = _resolve_request_id(request)
        request.state.request_id = request_id
        path = request.url.path
        status = 500
        bucket, limit = None, None
        for prefix, max_per_min in rate_limits:
            if path.startswith(prefix):
                bucket, limit = prefix, max_per_min
                break
        client_ip = resolve_client_ip(request, trusted_networks)
        try:
            if any("\x00" in k or "\x00" in v for k, v in request.query_params.multi_items()):
                response = JSONResponse({"detail": "Invalid NUL character in query parameter"}, status_code=422)
            elif limit and not request.app.state.traffic_limiter.allowed((client_ip, bucket), limit):
                response = JSONResponse(
                    {"detail": "Too many requests"}, status_code=429, headers={"Retry-After": "60"}
                )
            else:
                try:
                    response = await call_next(request)
                except Exception as error:
                    route_obj = request.scope.get("route")
                    logger.error(
                        "Unhandled %s in %s (%s)",
                        type(error).__name__,
                        getattr(route_obj, "path", "unmatched"),
                        request_id,
                    )
                    response = JSONResponse({"detail": "Internal server error"}, status_code=500)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Referrer-Policy"] = "no-referrer"
            if (
                path.startswith(
                    (
                        "/api/v1/auth/",
                        "/api/v1/planner/",
                        "/api/v1/assistant/",
                        "/api/v1/travel/",
                        "/api/v1/places/nearby",
                        "/api/v1/history",
                        "/api/v1/feedback",
                        "/internal/",
                        "/metrics",
                    )
                )
                or "authorization" in request.headers
            ):
                response.headers["Cache-Control"] = "no-store"
            return response
        finally:
            elapsed = round((perf_counter() - start) * 1000, 2)
            route_path = getattr(request.scope.get("route"), "path", "unmatched")
            totals["requests"] += 1
            totals[f"{status // 100}xx"] += 1
            rec = routes.setdefault(route_path, {"count": 0, "errors_5xx": 0, "sum_ms": 0.0, "max_ms": 0.0})
            rec["count"] += 1
            rec["errors_5xx"] += int(status >= 500)
            rec["sum_ms"] = round(float(rec["sum_ms"]) + elapsed, 2)
            rec["max_ms"] = max(float(rec["max_ms"]), elapsed)
            logger.info(
                json.dumps(
                    {
                        "service": service_name,
                        "request_id": request_id,
                        "route": route_path,
                        "status": status,
                        "latency_ms": elapsed,
                    }
                )
            )

    if cfg.origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(cfg.origins),
            allow_credentials=False,
            allow_methods=["GET", "POST", "PUT", "DELETE"],
            allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
        )

    return app
