"""Place search via Photon (OpenStreetMap data, no API key required)."""

from __future__ import annotations

import requests
from django.conf import settings
from django.core.cache import cache

from .errors import UpstreamError
from .http import session

CACHE_SECONDS = 24 * 60 * 60
MAX_RESULTS = 6


def search(query: str) -> list[dict]:
    key = f"geo:{query.lower()}"
    cached = cache.get(key)
    if cached is not None:
        return cached

    try:
        response = session.get(
            settings.PHOTON_URL,
            params={"q": query, "limit": MAX_RESULTS, "lang": "en"},
            timeout=settings.UPSTREAM_TIMEOUT,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise UpstreamError(f"Place search unavailable: {exc}") from exc

    results = []
    for feature in response.json().get("features", []):
        lon, lat = feature["geometry"]["coordinates"]
        label = _label(feature["properties"])
        if label and all(label != seen["label"] for seen in results):
            results.append({"label": label, "lat": lat, "lon": lon})
    cache.set(key, results, CACHE_SECONDS)
    return results


def _label(properties: dict) -> str:
    """e.g. "Denver, Colorado, United States"."""
    street = " ".join(
        part for part in (properties.get("housenumber"), properties.get("street")) if part
    )
    parts = [
        properties.get("name"),
        street,
        properties.get("city"),
        properties.get("state"),
        properties.get("country"),
    ]
    unique = list(dict.fromkeys(part for part in parts if part))
    return ", ".join(unique)
