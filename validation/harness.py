"""
Resale-accuracy harness.

For each scorable listing, run the model's resale estimate for the same
car/age/km/city and compare to the real asking price. Aggregate into MAPE,
median APE, fraction within +-20%, and signed bias, with breakdowns by brand,
brand-tier and age band.
"""

from statistics import median

from devices.car.depreciation import calculate_resale_value, get_brand_tier
from .sample import load_listings


def _age_band(age: float) -> str:
    if age <= 2:
        return "0-2y"
    if age <= 4:
        return "3-4y"
    if age <= 7:
        return "5-7y"
    return "8y+"


def score_listing(listing: dict) -> dict:
    rv = calculate_resale_value(
        purchase_price=listing["original_ex_showroom"],
        age_years=listing.get("age_years", 0),
        km_driven=listing.get("km_driven", 0) or 0,
        brand=listing.get("brand", ""),
        model=listing.get("model", ""),
        fuel_type=listing.get("fuel_type", "petrol"),
        num_owners=listing.get("num_owners", 1),
        registration_city=listing.get("registration_city", listing.get("city", "")),
    )
    predicted = rv["estimated_resale_value"]
    actual = listing["asking_price"]
    error_pct = (predicted - actual) / actual * 100.0
    return {
        "brand": listing.get("brand", ""),
        "model": listing.get("model", ""),
        "variant": listing.get("variant", ""),
        "age_years": listing.get("age_years"),
        "brand_tier": get_brand_tier(listing.get("brand", "")),
        "age_band": _age_band(listing.get("age_years", 0)),
        "predicted": predicted,
        "actual": actual,
        "error_pct": round(error_pct, 1),
        "abs_error_pct": round(abs(error_pct), 1),
        "within_20pct": abs(error_pct) <= 20.0,
    }


def _aggregate(scored: list) -> dict:
    if not scored:
        return {}
    apes = [s["abs_error_pct"] for s in scored]
    signed = [s["error_pct"] for s in scored]
    within = [s for s in scored if s["within_20pct"]]
    return {
        "n": len(scored),
        "mape": round(sum(apes) / len(apes), 1),
        "median_ape": round(median(apes), 1),
        "pct_within_20": round(len(within) / len(scored) * 100, 1),
        "signed_bias": round(sum(signed) / len(signed), 1),
    }


def _breakdown(scored: list, key: str) -> dict:
    groups: dict = {}
    for s in scored:
        groups.setdefault(s[key], []).append(s)
    return {k: _aggregate(v) for k, v in sorted(groups.items())}


def run(source: str = "seed", threshold: float = 0.8) -> dict:
    """
    Returns a full report dict including PASS/FAIL against the threshold
    fraction of listings within +-20%.
    """
    scorable, skipped = load_listings(source)
    scored = [score_listing(l) for l in scorable]
    overall = _aggregate(scored)

    passed = bool(scored) and (overall["pct_within_20"] / 100.0) >= threshold

    return {
        "source": source,
        "threshold_pct_within_20": round(threshold * 100, 1),
        "n_scored": len(scored),
        "n_skipped": len(skipped),
        "overall": overall,
        "by_brand_tier": _breakdown(scored, "brand_tier"),
        "by_age_band": _breakdown(scored, "age_band"),
        "by_brand": _breakdown(scored, "brand"),
        "listings": scored,
        "skipped": [
            {"brand": s.get("brand"), "model": s.get("model"), "reason": "no original_ex_showroom or asking_price"}
            for s in skipped
        ],
        "passed": passed,
    }
