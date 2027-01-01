"""Optional Open-Meteo daily forecast client with TTL cache and graceful fallback."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Literal
import urllib.error
import urllib.parse
import urllib.request

from pydantic import BaseModel

WeatherCondition = Literal["clear", "partly_cloudy", "cloudy", "fog", "rain", "storm", "snow"]

OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
DEFAULT_TIMEOUT_SECONDS = 2.5
CACHE_TTL_SECONDS = 30 * 60
MAX_RESPONSE_BYTES = 1024 * 1024
MAX_CACHE_ENTRIES = 256

INDOOR_CATEGORIES = frozenset({"Musée", "Galerie d'art", "Monument historique"})
OUTDOOR_EXPOSED_CATEGORIES = frozenset(
    {"Plage", "Jardin", "Parc", "Montagne", "Point de vue", "Site archéologique"}
)
RAIN_ADVISORY = "Pluie prévue : lieux couverts (musées, galeries) privilégiés."
HEAT_ADVISORY = "Forte chaleur prévue : visites extérieures placées le matin."

_CACHE_LOCK = threading.Lock()
_CACHE: dict[tuple[float, float, int], tuple[float, list["DayWeather"]]] = {}


class DayWeather(BaseModel):
    date: str  # ISO YYYY-MM-DD
    condition: WeatherCondition
    label_fr: str
    temp_min_c: float
    temp_max_c: float
    precipitation_probability_pct: int | None = None
    advisory: str | None = None
    source: Literal["open-meteo"] = "open-meteo"


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.URLError("HTTP redirects are disabled for weather requests")


def weather_api_enabled() -> bool:
    raw = os.getenv("WEATHER_API_ENABLED")
    if raw is None or not raw.strip():
        return not bool(os.getenv("PYTEST_CURRENT_TEST"))
    return raw.strip().lower() not in {"false", "0", "no", "off"}


def clear_weather_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _store_cache_entry(key: tuple[float, float, int], value: list[DayWeather]) -> None:
    now = time.monotonic()
    with _CACHE_LOCK:
        expired = [k for k, (expires_at, _) in _CACHE.items() if expires_at <= now]
        for k in expired:
            _CACHE.pop(k, None)
        while len(_CACHE) >= MAX_CACHE_ENTRIES:
            oldest_key = min(_CACHE, key=lambda k: _CACHE[k][0])
            _CACHE.pop(oldest_key, None)
        _CACHE[key] = (now + CACHE_TTL_SECONDS, value)


def map_wmo_code(code: int) -> tuple[WeatherCondition, str]:
    """Map an Open-Meteo WMO weather interpretation code to condition and French label."""
    if code == 0:
        return "clear", "Ensoleillé"
    if code in (1, 2):
        return "partly_cloudy", "Peu nuageux"
    if code == 3:
        return "cloudy", "Nuageux"
    if code in (45, 48):
        return "fog", "Brouillard"
    if (51 <= code <= 67) or (80 <= code <= 82):
        return "rain", "Pluie"
    if (71 <= code <= 77) or (85 <= code <= 86):
        return "snow", "Neige"
    if 95 <= code <= 99:
        return "storm", "Orage"
    return "cloudy", "Nuageux"


def is_rainy(weather: DayWeather | None) -> bool:
    if weather is None:
        return False
    return weather.condition in {"rain", "storm"} or (
        weather.precipitation_probability_pct is not None
        and weather.precipitation_probability_pct >= 60
    )


def is_very_hot(weather: DayWeather | None) -> bool:
    if weather is None:
        return False
    return weather.temp_max_c >= 35.0


def _build_url(latitude: float, longitude: float, days: int) -> str:
    params = urllib.parse.urlencode(
        {
            "latitude": f"{latitude:.4f}",
            "longitude": f"{longitude:.4f}",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "Africa/Casablanca",
            "forecast_days": str(days),
        }
    )
    return f"{OPEN_METEO_ENDPOINT}?{params}"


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
        raise ValueError("Open-Meteo response exceeds maximum allowed size")
    return json.loads(raw.decode("utf-8"))


def parse_daily_forecast(payload: dict, days: int) -> list[DayWeather] | None:
    """Parse an Open-Meteo daily forecast JSON payload into DayWeather items."""
    if not isinstance(payload, dict):
        return None
    daily = payload.get("daily")
    if not isinstance(daily, dict):
        return None

    dates = daily.get("time") or []
    codes = daily.get("weather_code") or []
    temp_max_list = daily.get("temperature_2m_max") or []
    temp_min_list = daily.get("temperature_2m_min") or []
    precip_list = daily.get("precipitation_probability_max") or []

    count = min(days, len(dates), len(codes), len(temp_max_list), len(temp_min_list))
    if count <= 0:
        return None

    results: list[DayWeather] = []
    for idx in range(count):
        date_val = dates[idx]
        code_val = codes[idx]
        t_max = temp_max_list[idx]
        t_min = temp_min_list[idx]
        if date_val is None or code_val is None or t_max is None or t_min is None:
            return None
        condition, label_fr = map_wmo_code(int(code_val))
        precip_raw = precip_list[idx] if idx < len(precip_list) else None
        precip_pct = int(round(float(precip_raw))) if precip_raw is not None else None
        if precip_pct is not None:
            precip_pct = max(0, min(100, precip_pct))
        results.append(
            DayWeather(
                date=str(date_val),
                condition=condition,
                label_fr=label_fr,
                temp_min_c=round(float(t_min), 1),
                temp_max_c=round(float(t_max), 1),
                precipitation_probability_pct=precip_pct,
                source="open-meteo",
            )
        )
    return results


def fetch_daily_weather(
    latitude: float,
    longitude: float,
    days: int,
    *,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> list[DayWeather] | None:
    """Fetch daily forecast from Open-Meteo with TTL cache and silent fallback to None."""
    if not weather_api_enabled():
        return None

    clamped_days = max(1, min(int(days), 10))
    clamped_timeout = max(0.1, min(float(timeout), DEFAULT_TIMEOUT_SECONDS))
    cache_key = (round(float(latitude), 2), round(float(longitude), 2), clamped_days)
    now = time.monotonic()

    with _CACHE_LOCK:
        cached = _CACHE.get(cache_key)
        if cached is not None and cached[0] > now:
            return [item.model_copy() for item in cached[1]]

    url = _build_url(float(latitude), float(longitude), clamped_days)
    try:
        payload = _fetch_json(url, timeout=clamped_timeout)
        parsed = parse_daily_forecast(payload, clamped_days)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, TypeError, KeyError):
        return None

    if not parsed:
        return None

    _store_cache_entry(cache_key, parsed)
    return [item.model_copy() for item in parsed]
