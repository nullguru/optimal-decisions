"""
Reference cache read/write — data/market_cache.json.

Mirrors dashboard/store.py: atomic write (.tmp + os.replace) and a loader that
swallows missing/corrupt files and returns an empty default. The file is
git-ignored (data/*.json) since scraped data is volatile.

Schema:
{
  "schema_version": 1,
  "generated_at": ISO8601,
  "new_cars":   { "<brand>|<model>|<variant>": {ex_showroom, on_road_*, city,
                  fuel_type, source, fetched_at, ttl_days} },
  "used_listings": [ {brand, model, variant, age_years, km_driven, city,
                  fuel_type, num_owners, asking_price, original_ex_showroom,
                  source, listing_url, fetched_at} ],
  "source_health": { "<source>": {last_ok, last_error, rows} }
}
"""

import json
import os
from datetime import datetime, timezone

from . import config

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CACHE_PATH = os.path.join(_PROJECT_ROOT, "data", "market_cache.json")
_TMP_PATH = _CACHE_PATH + ".tmp"

_EMPTY = {
    "schema_version": 1,
    "generated_at": None,
    "new_cars": {},
    "used_listings": [],
    "source_health": {},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def load_cache() -> dict:
    try:
        with open(_CACHE_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return dict(_EMPTY)
    # ensure all keys present
    merged = dict(_EMPTY)
    merged.update(data)
    return merged


def save_cache(cache: dict) -> None:
    cache["generated_at"] = _now()
    os.makedirs(os.path.dirname(_CACHE_PATH), exist_ok=True)
    with open(_TMP_PATH, "w", encoding="utf-8") as f:
        json.dump(cache, f, indent=2, ensure_ascii=False)
    os.replace(_TMP_PATH, _CACHE_PATH)


def _age_days(iso_ts: str) -> float:
    try:
        ts = datetime.fromisoformat(iso_ts)
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return float("inf")
    return (datetime.now(timezone.utc) - ts).total_seconds() / 86400.0


def is_fresh(entry: dict, default_ttl_days: float) -> bool:
    """An entry is fresh if its age is within its ttl_days (or the default)."""
    ttl = entry.get("ttl_days", default_ttl_days)
    return _age_days(entry.get("fetched_at", "")) <= ttl


def new_car_key(brand: str, model: str, variant: str = "") -> str:
    return "|".join([(brand or "").lower().strip(),
                     (model or "").lower().strip(),
                     (variant or "").lower().strip()])
