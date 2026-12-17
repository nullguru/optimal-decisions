"""
Load listings to validate against.

Two sources:
  - "seed": the hand-built fixture (runs fully offline, has original_ex_showroom)
  - "market": real Spinny/Cars24 listings priced against today's CarWale
              ex-showroom (validation/market.py builds it; validation/backtest.py fits on it)
  - "cache": scraped used_listings from data/market_cache.json

Each listing must yield an ORIGINAL ex-showroom price (the model's input). When
a listing lacks it, we try to derive it from the new-car cache; if that fails
the listing is marked unscorable and reported as skipped — never guessed.
"""

import json
import os

_DIR = os.path.dirname(os.path.abspath(__file__))
_SEED = os.path.join(_DIR, "fixtures", "seed_listings.json")
_MARKET = os.path.join(_DIR, "fixtures", "market_listings.json")


def _derive_ex_showroom(listing: dict):
    """Try to fill original_ex_showroom from the new-car cache."""
    try:
        from scrapers import cache as cache_mod
        cache = cache_mod.load_cache()
        key = cache_mod.new_car_key(listing.get("brand", ""),
                                    listing.get("model", ""),
                                    listing.get("variant", ""))
        entry = cache.get("new_cars", {}).get(key)
        if entry and entry.get("ex_showroom"):
            return entry["ex_showroom"]
    except Exception:
        pass
    return None


def load_listings(source: str = "seed") -> list:
    """Return (scorable, skipped) lists of listing dicts."""
    if source == "seed":
        with open(_SEED, "r", encoding="utf-8") as f:
            raw = json.load(f)["listings"]
    elif source == "market":
        with open(_MARKET, "r", encoding="utf-8") as f:
            raw = json.load(f)["listings"]
    elif source == "cache":
        from scrapers import cache as cache_mod
        raw = cache_mod.load_cache().get("used_listings", [])
    else:
        raise ValueError(f"unknown source: {source}")

    scorable, skipped = [], []
    for l in raw:
        ex = l.get("original_ex_showroom") or _derive_ex_showroom(l)
        if not ex or not l.get("asking_price"):
            skipped.append(l)
            continue
        row = dict(l)
        row["original_ex_showroom"] = ex
        scorable.append(row)
    return scorable, skipped
