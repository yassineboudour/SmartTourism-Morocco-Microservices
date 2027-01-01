"""Optional OSRM road routing client with TTL cache and graceful fallback."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_TIMEOUT_SECONDS = 2.5
CACHE_TTL_SECONDS = 30 * 60
MAX_GEOMETRY_POINTS = 250
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_CACHE_ENTRIES = 256

STRAIGHT_LINE_DURATION_NOTE = "Durée non calculée : aucun moteur d’itinéraire routier n’est connecté."
OSRM_DURATION_NOTE = "Distance et durée routières estimées via OSRM (hors trafic temps réel)."

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[str, str, tuple[tuple[float, float], ...]], tuple[float, "RouteResult"]] = {}


@dataclass(frozen=True)
class RouteResult:
    legs: list[tuple[float, int]]  # (distance_km, duration_minutes)
    geometry: list[list[float]] | None  # [[lat, lon], ...]


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("HTTP redirects are disabled for OSRM requests")


def osrm_base_url() -> str:
    raw = os.getenv("OSRM_BASE_URL", "").strip().rstrip("/")
    if not raw or any(ch.isspace() or ord(ch) < 32 for ch in raw):
        return ""
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return ""
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return ""
    try:
        ip = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        return raw
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
        return ""
    return raw


def _store_cache_entry(
    key: tuple[str, str, tuple[tuple[float, float], ...]],
    value: RouteResult,
) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        expired = [k for k, (expires_at, _) in _CACHE.items() if expires_at <= now]
        for k in expired:
            _CACHE.pop(k, None)
        while len(_CACHE) >= MAX_CACHE_ENTRIES:
            oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(oldest_key, None)
        _CACHE[key] = (now + CACHE_TTL_SECONDS, value)


def osrm_profile(transport: str | None) -> str:
    return "foot" if transport == "walking" else "driving"


def clear_routing_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _downsample_coords(coords: list[list[float]], max_points: int = MAX_GEOMETRY_POINTS) -> list[list[float]]:
    n = len(coords)
    if n <= max_points:
        return coords
    if max_points <= 1:
        return [coords[0]]
    return [coords[round(i * (n - 1) / (max_points - 1))] for i in range(max_points)]


def convert_geojson_geometry(
    geometry: dict | None,
    *,
    max_points: int = MAX_GEOMETRY_POINTS,
) -> list[list[float]] | None:
    """Convert GeoJSON LineString [lon, lat] coordinates into [[lat, lon], ...]."""
    if not isinstance(geometry, dict):
        return None
    raw_coords = geometry.get("coordinates")
    if not isinstance(raw_coords, list) or len(raw_coords) < 2:
        return None

    lat_lon: list[list[float]] = []
    for pair in raw_coords:
        if not isinstance(pair, (list, tuple)) or len(pair) < 2:
            continue
        lon, lat = float(pair[0]), float(pair[1])
        lat_lon.append([round(lat, 6), round(lon, 6)])

    if len(lat_lon) < 2:
        return None
    return _downsample_coords(lat_lon, max_points=max_points)


def merge_route_geometries(
    segments: list[list[list[float]] | None],
    *,
    max_points: int = MAX_GEOMETRY_POINTS,
) -> list[list[float]] | None:
    merged: list[list[float]] = []
    for seg in segments:
        if not seg:
            continue
        for point in seg:
            if not merged or merged[-1] != point:
                merged.append(point)
    if len(merged) < 2:
        return None
    return _downsample_coords(merged, max_points=max_points)


def _fetch_json(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS) -> dict:
    # Bypass local Windows/system proxies and block redirects using stdlib only.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())
    request = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "SmartTourismMorocco-V2/1.2"},
    )
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("OSRM response exceeds maximum allowed size")
    return json.loads(raw.decode("utf-8"))


def parse_osrm_response(payload: dict, expected_legs: int) -> RouteResult | None:
    if not isinstance(payload, dict) or payload.get("code") != "Ok":
        return None
    routes = payload.get("routes")
    if not isinstance(routes, list) or not routes:
        return None
    first = routes[0]
    if not isinstance(first, dict):
        return None
    raw_legs = first.get("legs")
    if not isinstance(raw_legs, list) or len(raw_legs) != expected_legs:
        return None

    legs: list[tuple[float, int]] = []
    for leg in raw_legs:
        if not isinstance(leg, dict):
            return None
        dist_m = float(leg["distance"])
        dur_s = float(leg["duration"])
        legs.append((round(max(0.0, dist_m) / 1000.0, 2), max(1, round(max(0.0, dur_s) / 60.0))))

    geometry = convert_geojson_geometry(first.get("geometry"), max_points=MAX_GEOMETRY_POINTS)
    return RouteResult(legs=legs, geometry=geometry)


def fetch_route(
    points: list[dict],
    *,
    transport: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> RouteResult | None:
    """Fetch road legs and simplified geometry from OSRM, or return None on fallback."""
    base = osrm_base_url()
    if not base or len(points) < 2:
        return None

    profile = osrm_profile(transport)
    clamped_timeout = max(0.1, min(float(timeout), DEFAULT_TIMEOUT_SECONDS))
    coord_key = tuple((round(float(p["latitude"]), 5), round(float(p["longitude"]), 5)) for p in points)
    cache_key = (base, profile, coord_key)
    now = time.monotonic()

    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached is not None and cached[0] > now:
            data = cached[1]
            return RouteResult(
                legs=list(data.legs),
                geometry=[list(pt) for pt in data.geometry] if data.geometry is not None else None,
            )

    coords_str = ";".join(f"{float(p['longitude']):.6f},{float(p['latitude']):.6f}" for p in points)
    url = f"{base}/route/v1/{profile}/{coords_str}?overview=simplified&geometries=geojson&steps=false"
    try:
        payload = _fetch_json(url, timeout=clamped_timeout)
        parsed = parse_osrm_response(payload, expected_legs=len(points) - 1)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError, KeyError):
        return None

    if parsed is None:
        return None

    _store_cache_entry(cache_key, parsed)
    return RouteResult(
        legs=list(parsed.legs),
        geometry=[list(pt) for pt in parsed.geometry] if parsed.geometry is not None else None,
    )
