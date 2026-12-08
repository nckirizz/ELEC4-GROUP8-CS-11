"""7-day weather for the barangay, from Open-Meteo (free, no API key).

The weather is a nice-to-have, so a failure here must never break the dashboard:
  - the request has a timeout,
  - the answer is cached for 30 minutes (fewer calls, faster page),
  - if Open-Meteo fails, the last good answer is reused (marked stale),
  - if there is no earlier answer, a friendly message is returned instead of an error.
"""
import logging
import os
import time

import requests

from pipeline.exceptions import DataSourceError

URL = "https://api.open-meteo.com/v1/forecast"
# Town center of Lingayen, Pangasinan. Change with the WEATHER_LAT / WEATHER_LON settings.
LATITUDE = float(os.environ.get("WEATHER_LAT", "16.0214"))
LONGITUDE = float(os.environ.get("WEATHER_LON", "120.2316"))
PLACE = os.environ.get("WEATHER_PLACE", "Lingayen, Pangasinan")
TIMEOUT_SECONDS = 5
CACHE_SECONDS = 30 * 60
RAIN_MM_WARNING = 5  # a day with this much rain or more is flagged for collection planning

FRIENDLY_MESSAGE = "Weather is not available right now. The rest of the system is not affected."

# WMO weather codes used by Open-Meteo, grouped into plain words.
_CODES = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy", 45: "Fog", 48: "Fog",
          51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain",
          65: "Heavy rain", 80: "Rain showers", 81: "Rain showers", 82: "Heavy showers",
          95: "Thunderstorm", 96: "Thunderstorm", 99: "Thunderstorm"}

log = logging.getLogger(__name__)
_cache = {"data": None, "at": 0.0}


def describe(code):
    return _CODES.get(code, "Mixed")


def _fetch():
    """One call to Open-Meteo. Raises DataSourceError on any failure."""
    params = {"latitude": LATITUDE, "longitude": LONGITUDE, "timezone": "Asia/Manila",
              "forecast_days": 7,
              "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum"}
    try:
        res = requests.get(URL, params=params, timeout=TIMEOUT_SECONDS)
        res.raise_for_status()
        body = res.json()
        daily = body["daily"]
        days = []
        for i, date in enumerate(daily["time"]):
            rain = daily["precipitation_sum"][i] or 0
            days.append({"date": date, "summary": describe(daily["weather_code"][i]),
                         "high_c": daily["temperature_2m_max"][i],
                         "low_c": daily["temperature_2m_min"][i],
                         "rain_mm": rain, "rainy": rain >= RAIN_MM_WARNING})
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
        raise DataSourceError(f"Open-Meteo request failed: {exc}") from exc
    return days


def get_forecast(now=None):
    """Return {"available": bool, ...}. Never raises."""
    now = time.time() if now is None else now
    if _cache["data"] is not None and now - _cache["at"] < CACHE_SECONDS:
        return {"available": True, "place": PLACE, "stale": False, "days": _cache["data"]}
    try:
        days = _fetch()
    except DataSourceError as exc:
        log.warning("weather unavailable: %s", exc)   # shows in the Render logs
        if _cache["data"] is not None:
            return {"available": True, "place": PLACE, "stale": True, "days": _cache["data"]}
        return {"available": False, "message": FRIENDLY_MESSAGE}
    _cache["data"], _cache["at"] = days, now
    return {"available": True, "place": PLACE, "stale": False, "days": days}


def clear_cache():
    _cache["data"], _cache["at"] = None, 0.0
