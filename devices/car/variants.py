"""
Variant value-for-money ranking.

Given a model with several variants (each with its own ex-showroom price,
mileage and features), build a CarDeviceProfile per variant with full on-road
pricing, run the TCO engine, and rank by Equivalent Uniform Annual Cost.

Reuses build_on_road_price (via the profile) and calculate_device_tco — no new
TCO math here.
"""

from typing import Optional

from .profile import CarDeviceProfile
from ..base import calculate_device_tco


def rank_variants(
    base_profile_kwargs: dict,
    variants: list,
    holding_years: int = 7,
    market: str = "india",
) -> dict:
    """
    Rank variants of a model by true cost of ownership.

    base_profile_kwargs: shared inputs (brand, model, fuel_type, city,
        monthly_km, engine_cc, etc.) applied to every variant.
    variants: list of dicts, each at minimum
        {"name": str, "ex_showroom": float, "mileage_kmpl": float,
         "engine_cc"?: int, "transmission"?: str, "key_features"?: [str]}

    Returns {ranked: [...], best, worst, holding_years} where each ranked entry
    carries on_road_price, optimal_euac (+band), optimal_hold_year and a
    value_score (1.0 = best value, lower EUAC variants score higher).
    """
    entries = []
    for v in variants:
        kwargs = dict(base_profile_kwargs)
        kwargs.update({
            "purchase_price": v["ex_showroom"],
            "variant": v.get("name", ""),
            "mileage_kmpl": v.get("mileage_kmpl", kwargs.get("mileage_kmpl", 15.0)),
            "compute_on_road": True,
            "current_age_years": 0,
            "market": market,
        })
        if "engine_cc" in v:
            kwargs["engine_cc"] = v["engine_cc"]
        if "transmission" in v:
            kwargs["transmission"] = v["transmission"]

        profile = CarDeviceProfile(**kwargs)
        result = calculate_device_tco(profile, holding_years=holding_years)

        entries.append({
            "variant": v.get("name", ""),
            "ex_showroom": round(v["ex_showroom"]),
            "on_road_price": profile.on_road_breakdown["on_road_price"],
            "on_road_breakdown": profile.on_road_breakdown["breakdown"],
            "optimal_euac": result["optimal_euac"],
            "euac_band": result.get("optimal_euac_band"),
            "optimal_hold_year": result["optimal_hold_year"],
            "key_features": v.get("key_features", []),
        })

    if not entries:
        return {"ranked": [], "best": None, "worst": None, "holding_years": holding_years}

    # Rank ascending by EUAC; value_score normalised so the cheapest = 1.0.
    entries.sort(key=lambda e: e["optimal_euac"])
    cheapest = entries[0]["optimal_euac"]
    for e in entries:
        e["value_score"] = round(cheapest / e["optimal_euac"], 3) if e["optimal_euac"] else 0.0

    return {
        "ranked": entries,
        "best": entries[0]["variant"],
        "worst": entries[-1]["variant"],
        "holding_years": holding_years,
    }
