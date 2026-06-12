"""
Refresh orchestrator: fetch -> parse -> normalize -> merge -> write cache.

Each source runs through safe_parse so one broken source never takes down the
run. Results are merged into data/market_cache.json with timestamps; source
health is recorded for observability.
"""

from datetime import datetime, timezone

from . import cache as cache_mod
from . import config
from .base import safe_parse
from .http import PoliteFetcher
from .sources import load_parser


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run(sources=None, max_pages: int = 1) -> dict:
    """
    Refresh the reference cache.

    sources: optional list of source names to run (default: all enabled).
    Returns the updated source_health dict.
    """
    cache = cache_mod.load_cache()
    cache.setdefault("new_cars", {})
    cache.setdefault("used_listings", [])
    cache.setdefault("source_health", {})

    fetcher = PoliteFetcher()
    selected = sources or [k for k, v in config.SOURCES.items() if v.get("enabled")]

    # index existing used listings to dedupe on (source, url)
    seen = {(l.get("source"), l.get("listing_url")) for l in cache["used_listings"]}

    for name in selected:
        spec = config.SOURCES.get(name)
        if not spec:
            cache["source_health"][name] = {"last_ok": None, "last_error": "unknown source", "rows": 0}
            continue
        try:
            parser = load_parser(spec["parser"], fetcher)
        except Exception as e:  # import failure shouldn't kill the run
            cache["source_health"][name] = {"last_ok": None, "last_error": f"load failed: {e}", "rows": 0}
            continue

        outcome = safe_parse(parser, max_pages=max_pages)
        rows = outcome["rows"]
        if outcome["error"]:
            health = cache["source_health"].get(name, {})
            health.update({"last_error": outcome["error"], "rows": 0})
            cache["source_health"][name] = health
            continue

        kept = 0
        for r in rows:
            if r.kind == "new_car" and r.ex_showroom:
                key = cache_mod.new_car_key(r.brand, r.model, r.variant)
                ttl = config.TTL_NEW_CARS_DAYS
                cache["new_cars"][key] = {
                    "brand": r.brand, "model": r.model, "variant": r.variant,
                    "ex_showroom": r.ex_showroom, "on_road_price": r.on_road_price,
                    "city": r.city, "fuel_type": r.fuel_type,
                    "source": name, "fetched_at": _now(), "ttl_days": ttl,
                }
                kept += 1
            elif r.kind == "used" and r.asking_price:
                dedupe = (name, r.listing_url)
                if dedupe in seen and r.listing_url:
                    continue
                seen.add(dedupe)
                cache["used_listings"].append({
                    "brand": r.brand, "model": r.model, "variant": r.variant,
                    "age_years": r.age_years, "km_driven": r.km_driven,
                    "city": r.city, "fuel_type": r.fuel_type, "num_owners": r.num_owners,
                    "asking_price": r.asking_price,
                    "original_ex_showroom": r.original_ex_showroom,
                    "source": name, "listing_url": r.listing_url,
                    "fetched_at": _now(), "ttl_days": config.TTL_USED_LISTINGS_DAYS,
                })
                kept += 1

        cache["source_health"][name] = {"last_ok": _now(), "last_error": None, "rows": kept}

    cache_mod.save_cache(cache)
    return cache["source_health"]
