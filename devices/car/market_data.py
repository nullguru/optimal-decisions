"""
Reference-price lookup with hybrid fallback.

Mirrors the live->fallback contract in fuel.py (fetch_live -> get -> fallback).
The engine consults this to fill in a missing ex-showroom price from the
scraped reference cache. It reads the cache READ-ONLY and returns None when the
cache is absent, stale, or has no match — so the engine works fully with zero
scraped data (the scraper is never a hard dependency).
"""

from typing import Optional


def get_reference_price_fallback(brand: str, model: str, variant: str = "",
                                 city: str = "") -> Optional[float]:
    """Read ex-showroom from the curated cache (data/market_cache.json)."""
    try:
        from scrapers import cache as cache_mod
    except Exception:
        return None
    try:
        cache = cache_mod.load_cache()
    except Exception:
        return None

    new_cars = cache.get("new_cars", {})
    # exact key first, then brand|model with any variant
    key = cache_mod.new_car_key(brand, model, variant)
    entry = new_cars.get(key)
    if entry and cache_mod.is_fresh(entry, default_ttl_days=30):
        return entry.get("ex_showroom")

    prefix = cache_mod.new_car_key(brand, model, "")[:-1]  # 'brand|model|'
    for k, e in new_cars.items():
        if k.startswith(prefix) and cache_mod.is_fresh(e, default_ttl_days=30):
            return e.get("ex_showroom")
    return None


def fetch_live_reference_price(brand: str, model: str, variant: str = "",
                               city: str = "") -> Optional[float]:
    """
    Placeholder for an on-demand live fetch (the 'hybrid' path).
    Returns None today; a future implementation could trigger a targeted
    scrape. Kept symmetric with fuel.fetch_live_fuel_price.
    """
    return None


def get_reference_price(brand: str, model: str, variant: str = "",
                        city: str = "") -> Optional[float]:
    """Reference ex-showroom price: live first, then curated cache, else None."""
    live = fetch_live_reference_price(brand, model, variant, city)
    if live is not None:
        return live
    return get_reference_price_fallback(brand, model, variant, city)
