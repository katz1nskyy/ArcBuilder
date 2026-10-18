"""Submit-only address search using Photon, with a bounded local cache."""
from __future__ import annotations

import math
import os
import threading
import time
from collections import OrderedDict

import httpx

DEFAULT_ENDPOINT = "https://photon.komoot.io/api/"
_lock = threading.Lock()
_cache: OrderedDict = OrderedDict()
_last_request = 0.0


class GeocodingUnavailable(RuntimeError):
    pass


def _results(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("features"), list):
        raise ValueError("Invalid geocoder response")
    results = []
    seen = set()
    for feature in payload["features"]:
        if not isinstance(feature, dict):
            continue
        geometry, props = feature.get("geometry"), feature.get("properties")
        if not isinstance(geometry, dict) or not isinstance(props, dict) or geometry.get("type") != "Point":
            continue
        coordinates = geometry.get("coordinates")
        if not isinstance(coordinates, list) or len(coordinates) < 2:
            continue
        try:
            lon, lat = map(float, coordinates[:2])
        except (ValueError, TypeError):
            continue
        if not math.isfinite(lat) or not math.isfinite(lon) or abs(lat) > 85 or abs(lon) > 180:
            continue
        def field(key):
            value = props.get(key)
            return " ".join(value.split())[:160] if isinstance(value, str) else ""
        street = " ".join(filter(None, [field("housenumber"), field("street")]))
        parts = [field("name"), street, field("district"), field("city"), field("state"), field("postcode"), field("country")]
        label = ", ".join(dict.fromkeys(part for part in parts if part))
        if not label or (label, lat, lon) in seen:
            continue
        seen.add((label, lat, lon))
        results.append({"label": label, "lat": lat, "lon": lon})
        if len(results) == 5:
            break
    return results


def search_addresses(query: str) -> list[dict]:
    global _last_request
    query = " ".join(query.split())
    if not 3 <= len(query) <= 250:
        raise ValueError("Enter an address or place with 3 to 250 characters.")
    endpoint = os.environ.get("REALITYFORGE_GEOCODER_URL", DEFAULT_ENDPOINT)
    key = (endpoint, query.casefold())
    # Serialize requests and leave at least a second between provider calls.
    # Only successful responses (including no matches) are cached for one hour.
    with _lock:
        cached = _cache.get(key)
        if cached and time.monotonic() - cached[0] < 3600:
            _cache.move_to_end(key)
            return [dict(result) for result in cached[1]]
        delay = 1 - (time.monotonic() - _last_request)
        if delay > 0:
            time.sleep(delay)
        _last_request = time.monotonic()
        try:
            response = httpx.get(endpoint, params={"q": query, "limit": 5, "lang": "en"},
                                 headers={"User-Agent": "RealityForge/0.2 (https://github.com/katz1nskyy/ArcBuilder)"},
                                 timeout=12)
            response.raise_for_status()
            results = _results(response.json())
        except (httpx.HTTPError, ValueError) as exc:
            raise GeocodingUnavailable("Address search is unavailable. Try again, or use coordinates or a Google Maps link.") from exc
        _cache[key] = (time.monotonic(), results)
        _cache.move_to_end(key)
        while len(_cache) > 128:
            _cache.popitem(last=False)
        return [dict(result) for result in results]
