"""BHUVANADRISHTI — world intelligence via free no-key Open-Meteo APIs.

Real HTTP only; on network failure raises BhuvanaError (never fake data).
Responses cached with TTL. httpx is a declared backend dependency.
"""
from __future__ import annotations
import copy, threading, time
from typing import Any, Dict

import httpx

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"

class BhuvanaError(RuntimeError):
    pass

def validate_coordinates(lat: float, lon: float) -> None:
    if not (-90.0 <= float(lat) <= 90.0):
        raise BhuvanaError("latitude must be within [-90, 90]")
    if not (-180.0 <= float(lon) <= 180.0):
        raise BhuvanaError("longitude must be within [-180, 180]")

class Bhuvanadrishti:
    def __init__(self, timeout: float = 10.0, cache_ttl: float = 600.0,
                 cache_max: int = 256):
        self.timeout, self.cache_ttl = timeout, cache_ttl
        self.cache_max = max(1, int(cache_max))
        self._cache: Dict[str, Any] = {}
        self._lock = threading.Lock()

    def _get(self, url: str, params: Dict[str, Any]) -> Dict[str, Any]:
        key = url + "?" + "&".join(f"{k}={params[k]}" for k in sorted(params))
        with self._lock:
            hit = self._cache.get(key)
            if hit and time.time() - hit[0] < self.cache_ttl:
                return copy.deepcopy(hit[1])
        try:
            resp = httpx.get(url, params=params, timeout=self.timeout)
            resp.raise_for_status()
            data = resp.json()
        except BhuvanaError:
            raise
        except Exception as e:
            # Never echo the request URL (carries user coordinates).
            raise BhuvanaError(
                f"world-intelligence request failed: {type(e).__name__}") from None
        if not isinstance(data, dict):
            raise BhuvanaError("world-intelligence upstream returned invalid data")
        with self._lock:
            self._cache.pop(key, None)
            self._cache[key] = (time.time(), copy.deepcopy(data))
            while len(self._cache) > self.cache_max:
                self._cache.pop(next(iter(self._cache)))  # evict oldest
        return copy.deepcopy(data)

    def weather(self, lat: float, lon: float) -> Dict[str, Any]:
        validate_coordinates(lat, lon)
        data = self._get(FORECAST_URL, {
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "hourly": "temperature_2m,precipitation_probability",
            "forecast_days": 3, "timezone": "auto"})
        return {"source": "open-meteo", "latitude": data.get("latitude"),
                "longitude": data.get("longitude"), "timezone": data.get("timezone"),
                "current": data.get("current"), "hourly": data.get("hourly")}

    def geocode(self, name: str, count: int = 5) -> Dict[str, Any]:
        if not name or not name.strip():
            raise BhuvanaError("place name required")
        data = self._get(GEOCODE_URL, {"name": name.strip(), "count": max(1, min(count, 20)),
                                       "language": "en", "format": "json"})
        raw = data.get("results") or []
        if not isinstance(raw, list):
            raise BhuvanaError("world-intelligence upstream returned invalid data")
        results = [{"name": r.get("name"), "country": r.get("country"),
                    "admin1": r.get("admin1"), "latitude": r.get("latitude"),
                    "longitude": r.get("longitude"), "timezone": r.get("timezone")}
                   for r in raw if isinstance(r, dict)]
        return {"source": "open-meteo-geocoding", "query": name, "results": results}

    def weather_for_place(self, name: str) -> Dict[str, Any]:
        geo = self.geocode(name, count=1)
        if not geo["results"]:
            raise BhuvanaError(f"place not found: {name}")
        top = geo["results"][0]
        return {"place": top, **self.weather(top["latitude"], top["longitude"])}

bhuvanadrishti = Bhuvanadrishti()
