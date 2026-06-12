"""
Market data layer.

A thin, cached loader over a market-keyed reference JSON. The engine reads
market-specific data (road tax, registration charges, fuel prices, IDV
schedule, scrappage cliffs, city->state map) through this module rather than
hardcoding India everywhere.

Today only `india` is implemented, backed by ``indian-car-market-data.json``.
Adding a second market is a data-file + city->state mapping addition, not a
code change. Where the JSON lacks a field, accessors fall back to the existing
hardcoded module constants (fuel.FALLBACK_PRICES, insurance.IRDAI_IDV_SCHEDULE)
so legacy code paths stay consistent.
"""

import json
import os
from typing import Optional

DEFAULT_MARKET = "india"

# market key -> reference data filename (relative to project root)
_MARKET_FILES = {
    "india": "indian-car-market-data.json",
}

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# cache of loaded MarketData instances, keyed by market
_CACHE: dict = {}


class MarketData:
    """Typed accessors over a single market's reference data."""

    def __init__(self, market: str = DEFAULT_MARKET):
        self.market = market
        self._raw = self._load(market)

    @staticmethod
    def _load(market: str) -> dict:
        fname = _MARKET_FILES.get(market)
        if not fname:
            return {}
        path = os.path.join(_PROJECT_ROOT, fname)
        try:
            with open(path, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    # ── On-road price components ─────────────────────────────────────────
    def _onroad(self) -> dict:
        return self._raw.get("6_on_road_price_components", {})

    def road_tax_schedule(self, state: str) -> dict:
        """Return the road-tax slab table for a state (falls back to default)."""
        onroad = self._onroad()
        states = onroad.get("road_tax_by_state", {})
        key = (state or "").lower().strip().replace(" ", "_")
        if key in states:
            return states[key]
        return onroad.get("default_road_tax", {"slabs": [
            {"max_ex_showroom": None, "petrol": 0.10, "diesel": 0.12, "cng": 0.10}
        ]})

    def ev_road_tax_waiver(self) -> dict:
        return self._onroad().get("ev_road_tax_waiver", {"applies": False})

    def registration_charges(self) -> dict:
        onroad = self._onroad()
        return {
            "registration": onroad.get("registration", {
                "private_vehicle_fee": 600, "hsrp_plate": 600, "smart_card": 200,
            }),
            "fastag": onroad.get("fastag", 500),
            "handling": onroad.get("handling_logistics", {}).get("typical", 6000),
            "tcs_above_10L_pct": onroad.get("tcs_above_10L_pct", 0.01),
        }

    def state_for_city(self, city: str) -> str:
        """Map a city to its state for road-tax lookup."""
        mapping = self._raw.get("7_city_to_state", {}).get("map", {})
        return mapping.get((city or "").lower().strip(), "")

    # ── Pass-through accessors (fall back to hardcoded module constants) ──
    def fuel_prices(self, fuel_type: str) -> dict:
        from .car.fuel import FALLBACK_PRICES
        return FALLBACK_PRICES.get((fuel_type or "petrol").lower(), FALLBACK_PRICES["petrol"])

    def idv_schedule(self) -> list:
        from .car.insurance import IRDAI_IDV_SCHEDULE
        return IRDAI_IDV_SCHEDULE


def get_market(market: str = DEFAULT_MARKET) -> MarketData:
    """Return a cached MarketData instance for the given market."""
    key = (market or DEFAULT_MARKET).lower().strip()
    if key not in _CACHE:
        _CACHE[key] = MarketData(key)
    return _CACHE[key]
