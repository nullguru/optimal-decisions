"""
Car Depreciation Calculator for Indian Market.

Multi-layer depreciation model:
  Layer 1: Brand-tier exponential decay (piecewise rates by age band)
  Layer 2: Km deviation adjustment
  Layer 3: India-specific hard cliffs (NCR diesel 10yr, NGT 15yr, brand exit, BS norms)
  Layer 4: Ownership & condition adjustments
  Layer 5: Market sentiment (new model launch, cult status, segment trend)
  Layer 6: Market calibration — an age curve and brand-tier factor fitted to
           real Spinny/Cars24 asking prices (validation/calibration.json,
           written by `python -m validation.backtest`). Output is DEALER RETAIL
           value; what an owner gets is lower by the dealer's spread, which the
           car profile applies (`sell_discount`).
"""

import json
import math
import os
from typing import Optional

_CALIBRATION_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..", "validation", "calibration.json")


def load_market_calibration(path: str = _CALIBRATION_PATH):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return {"age_factors": data["age_factors"], "tier_factors": data["tier_factors"],
                "model_factors": data.get("model_factors", {})}
    except (OSError, ValueError, KeyError):
        return None


_MARKET = load_market_calibration()


def set_market_calibration(cal) -> None:
    """Swap the calibration in use (None = raw model). Used by the backtest and tests."""
    global _MARKET
    _MARKET = cal


def market_factor(age_years: float, brand: str, model: str = "") -> float:
    """Layer 6: correction fitted to real listings (1.0 when no calibration exists)."""
    if not _MARKET:
        return 1.0
    pts = [[0.0, 1.0]] + [[k, f] for k, f, *_ in _MARKET["age_factors"]]
    if age_years <= 0:
        age_f = 1.0
    elif age_years >= pts[-1][0]:
        age_f = pts[-1][1]
    else:
        age_f = pts[-1][1]
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            if age_years <= x1:
                age_f = y0 + (y1 - y0) * (age_years - x0) / (x1 - x0)
                break
    tier = _MARKET["tier_factors"].get(get_brand_tier(brand))
    tier_f = tier[0] if tier else 1.0
    m = (_MARKET.get("model_factors") or {}).get(f"{_brand_key(brand)} {(model or '').lower().strip()}")
    brand_f = tier_f * (m[0] if m else 1.0)
    # A brand-new car is worth its price; phase the brand/model factor in over year 1.
    return age_f * (1 + (brand_f - 1) * min(1.0, max(0.0, age_years)))


# ── Brand depreciation tiers ──────────────────────────────────────────────────
# Annual depreciation rates by age band: (year_1, year_2_3, year_4_7, year_8_plus)
# 5-year retention % shown for reference

# "5yr_retention" is informational: the base-curve value left after 5 years
# from the rates (before km/ownership/model adjustments). Keep it in sync.
BRAND_TIERS = {
    "excellent": {
        "rates": (0.13, 0.11, 0.075, 0.045),
        "5yr_retention": 0.59,
        "brands": ["toyota", "maruti suzuki", "maruti"],
    },
    "good": {
        "rates": (0.19, 0.135, 0.09, 0.055),
        "5yr_retention": 0.50,
        "brands": ["hyundai", "honda", "tata", "tata motors", "mahindra"],
    },
    "average": {
        "rates": (0.21, 0.15, 0.11, 0.065),
        "5yr_retention": 0.45,
        "brands": ["kia", "mercedes", "mercedes-benz", "mg", "mg motor", "renault", "nissan", "citroen"],
    },
    "poor": {
        "rates": (0.27, 0.165, 0.13, 0.075),
        "5yr_retention": 0.39,
        "brands": ["skoda", "volkswagen", "vw", "jeep", "bmw", "audi", "ford", "chevrolet"],
    },
}

# Models that deviate significantly from their brand tier
MODEL_OVERRIDES = {
    # (brand, model): override_tier or retention_multiplier
    "mahindra thar": {"retention_multiplier": 1.35},       # cult classic, often sells above purchase
    "maruti jimny": {"retention_multiplier": 1.25},         # high demand, limited supply
    "toyota fortuner": {"retention_multiplier": 1.20},      # segment king
    "maruti swift": {"retention_multiplier": 1.10},         # mass favorite
    "maruti alto": {"retention_multiplier": 1.08},
    "hyundai creta": {"retention_multiplier": 1.10},
    "toyota innova": {"retention_multiplier": 1.20},
    "toyota innova crysta": {"retention_multiplier": 1.20},
    "toyota innova hycross": {"retention_multiplier": 1.15},
    "honda city": {"retention_multiplier": 1.08},
    "tata nexon": {"retention_multiplier": 1.05},
    # Poor holders
    "ford ecosport": {"retention_multiplier": 0.70},        # brand exited India
    "ford endeavour": {"retention_multiplier": 0.75},
    "chevrolet cruze": {"retention_multiplier": 0.60},
    "jeep compass": {"retention_multiplier": 0.85},
}

# ── Brand exit penalties ──────────────────────────────────────────────────────
EXITED_BRANDS = {
    "ford": 0.35,        # 35% extra depreciation
    "chevrolet": 0.45,
    "fiat": 0.40,
    "opel": 0.50,
    "daewoo": 0.50,
}


_BRAND_ALIASES = {"maruti suzuki": "maruti", "tata motors": "tata", "mg motor": "mg",
                  "vw": "volkswagen", "mercedes-benz": "mercedes"}


def _brand_key(brand: str) -> str:
    b = (brand or "").lower().strip()
    return _BRAND_ALIASES.get(b, b)


def get_brand_tier(brand: str) -> str:
    brand_lower = _brand_key(brand)
    for tier_name, tier_data in BRAND_TIERS.items():
        if brand_lower in tier_data["brands"]:
            return tier_name
    return "average"  # default for unknown brands


def _get_annual_rate(tier: str, year: int) -> float:
    """Return the depreciation rate for a specific year based on brand tier."""
    rates = BRAND_TIERS[tier]["rates"]
    if year <= 1:
        return rates[0]
    elif year <= 3:
        return rates[1]
    elif year <= 7:
        return rates[2]
    else:
        return rates[3]


def base_depreciation(purchase_price: float, age_years: float, brand: str) -> float:
    """
    Layer 1: Compute residual value using brand-tier piecewise exponential decay.
    Returns the residual value (not the depreciation amount).
    """
    tier = get_brand_tier(brand)
    value = purchase_price

    # Apply year-by-year depreciation
    full_years = int(age_years)
    fractional = age_years - full_years

    for y in range(1, full_years + 1):
        rate = _get_annual_rate(tier, y)
        value *= (1 - rate)

    # Fractional year
    if fractional > 0:
        rate = _get_annual_rate(tier, full_years + 1)
        value *= (1 - rate * fractional)

    return max(value, 0)


def base_depreciation_steps(purchase_price: float, age_years: float, brand: str) -> list[dict]:
    """Return year-by-year depreciation trace for display."""
    tier = get_brand_tier(brand)
    rates = BRAND_TIERS[tier]["rates"]
    value = purchase_price
    steps = [{"year": 0, "rate": 0, "rate_band": "Start", "value_before": purchase_price, "value_after": purchase_price}]

    full_years = int(age_years)
    band_names = {0: "Year 1", 1: "Year 2-3", 2: "Year 4-7", 3: "Year 8+"}

    for y in range(1, full_years + 1):
        rate = _get_annual_rate(tier, y)
        before = value
        value *= (1 - rate)
        idx = 0 if y <= 1 else 1 if y <= 3 else 2 if y <= 7 else 3
        steps.append({
            "year": y, "rate": rate, "rate_band": band_names[idx],
            "value_before": round(before), "value_after": round(value),
        })

    fractional = age_years - full_years
    if fractional > 0:
        rate = _get_annual_rate(tier, full_years + 1)
        before = value
        value *= (1 - rate * fractional)
        idx = 0 if full_years + 1 <= 1 else 1 if full_years + 1 <= 3 else 2 if full_years + 1 <= 7 else 3
        steps.append({
            "year": age_years, "rate": round(rate * fractional, 4),
            "rate_band": band_names[idx] + " (partial)",
            "value_before": round(before), "value_after": round(value),
        })

    return steps


# Typical Indian driving, used when the odometer reading isn't known.
TYPICAL_ANNUAL_KM = 12000


def estimate_odometer(age_years: float, current_km: float = 0.0, annual_km: float = None) -> tuple:
    """
    (km, is_estimate). A used car with no odometer reading is assumed to have
    been driven at the owner's usual rate (or the national typical rate),
    not zero km. Zero would wrongly earn the maximum low-mileage bonus.
    """
    if current_km and current_km > 0:
        return float(current_km), False
    if age_years <= 0:
        return 0.0, False
    rate = annual_km if annual_km and annual_km > 0 else TYPICAL_ANNUAL_KM
    return float(rate * age_years), True


def km_adjustment_factor(age_years: float, km_driven: float) -> float:
    """
    Layer 2: Adjust value based on km deviation from expected.
    Average Indian driver: ~12,000 km/year.
    Each 1x deviation from expected adjusts value by ±15%.
    """
    if age_years <= 0:
        return 1.0
    expected_km = 12000 * age_years
    if expected_km == 0:
        return 1.0
    km_ratio = km_driven / expected_km
    # Cap the adjustment to avoid extreme values
    adjustment = 1 - 0.15 * (km_ratio - 1)
    return max(min(adjustment, 1.20), 0.60)


def ownership_factor(num_owners: int) -> float:
    """
    Layer 4a: Each additional owner reduces value.
    1st owner: 1.0 (no penalty)
    2nd owner: -10%
    3rd owner: -18%
    4th+: -25%
    """
    if num_owners <= 1:
        return 1.0
    elif num_owners == 2:
        return 0.90
    elif num_owners == 3:
        return 0.82
    else:
        return 0.75


def condition_factor(
    accident_history: bool = False,
    major_accident: bool = False,
    repainted_panels: int = 0,
    flood_damage: bool = False,
    service_history: str = "authorized",  # "authorized", "local", "none"
) -> float:
    """Layer 4b: Condition-based adjustments."""
    factor = 1.0

    if flood_damage:
        factor *= 0.60
    elif major_accident:
        factor *= 0.78
    elif accident_history:
        factor *= 0.90

    # Repainted panels: ~3% deduction per panel, max ~15%
    panel_deduction = min(repainted_panels * 0.03, 0.15)
    factor *= (1 - panel_deduction)

    if service_history == "local":
        factor *= 0.95
    elif service_history == "none":
        factor *= 0.88

    return factor


def india_cliff_factor(
    age_years: float,
    fuel_type: str = "petrol",
    registration_city: str = "",
    bs_norm: str = "BS6",
) -> float:
    """
    Layer 3: India-specific hard value cliffs.

    - NCR diesel 10-year ban: diesel vehicles lose massive value approaching 10 years
    - NGT 15-year rule: re-registration costs, green tax, fitness cert
    - BS-IV cutoff: increasing restrictions on non-BS6 vehicles
    """
    factor = 1.0
    ncr_cities = [
        "delhi", "new delhi", "noida", "gurgaon", "gurugram",
        "faridabad", "ghaziabad", "greater noida",
    ]
    is_ncr = registration_city.lower().strip() in ncr_cities

    fuel_lower = fuel_type.lower().strip()

    # NCR diesel 10-year cliff
    if is_ncr and fuel_lower == "diesel" and age_years > 6:
        # The market prices in the approaching 10-year limit gradually: such cars
        # still sell (moved out of NCR on an NOC). Fitted to 13 NCR-registered
        # diesels aged 7-10.5 on Cars24 (Dec 2026, mostly Innova Crysta) — thin
        # evidence; the old steep cliff (x0.26 at 10.5y) under-priced them ~2x.
        factor *= max(0.50, 1 - 0.06 * (age_years - 6))

    # NCR petrol 15-year cliff
    if is_ncr and fuel_lower in ("petrol", "cng", "hybrid"):  # all on the same 15-year limit
        if age_years >= 14:
            factor *= max(0.10, 1 - 0.25 * (age_years - 13))
        elif age_years >= 12:
            factor *= max(0.60, 1 - 0.08 * (age_years - 11))

    # General NGT 15-year cliff (all India)
    if age_years >= 14:
        factor *= 0.85  # re-registration uncertainty discount
    elif age_years >= 13:
        factor *= 0.92

    # BS norm penalty (non-NCR — NCR already handled above)
    bs_norm_upper = bs_norm.upper().replace("-", "").replace(" ", "")
    if bs_norm_upper in ("BS4", "BSIV", "BS3", "BSIII"):
        if age_years >= 8:
            factor *= 0.80  # increasing difficulty selling BS4 vehicles
        else:
            factor *= 0.90

    return factor


def model_override_factor(brand: str, model: str) -> float:
    """Layer 5a: Apply model-specific retention overrides."""
    key = f"{_brand_key(brand)} {model.lower().strip()}"
    if key in MODEL_OVERRIDES:
        return MODEL_OVERRIDES[key].get("retention_multiplier", 1.0)
    return 1.0


def brand_exit_penalty(brand: str) -> float:
    """Layer 3b: Extra depreciation for brands that exited India."""
    brand_lower = brand.lower().strip()
    if brand_lower in EXITED_BRANDS:
        return 1 - EXITED_BRANDS[brand_lower]
    return 1.0


def new_model_launch_impact(is_new_model_planned: bool = False, launch_within_months: int = 24) -> float:
    """
    Layer 5b: Impact of upcoming new model/facelift launch.
    If a new gen or major facelift is within 12 months: -15%
    If within 12-24 months: -8%
    """
    if not is_new_model_planned:
        return 1.0
    if launch_within_months <= 12:
        return 0.85
    elif launch_within_months <= 24:
        return 0.92
    return 1.0


def calculate_resale_value(
    purchase_price: float,
    age_years: float,
    km_driven: float,
    brand: str,
    model: str = "",
    fuel_type: str = "petrol",
    num_owners: int = 1,
    registration_city: str = "",
    bs_norm: str = "BS6",
    accident_history: bool = False,
    major_accident: bool = False,
    repainted_panels: int = 0,
    flood_damage: bool = False,
    service_history: str = "authorized",
    is_new_model_planned: bool = False,
    new_model_launch_months: int = 24,
    calibrated: bool = True,
) -> dict:
    """
    Calculate the estimated resale value using all layers.
    With calibrated=True (default) the market calibration (layer 6) is applied.

    Returns a dict with breakdown of each factor's contribution.
    """
    # Layer 1: Base depreciation
    base_value = base_depreciation(purchase_price, age_years, brand)

    # Layer 2: Km adjustment
    km_factor = km_adjustment_factor(age_years, km_driven)

    # Layer 3: India cliffs + brand exit
    cliff_factor = india_cliff_factor(age_years, fuel_type, registration_city, bs_norm)
    exit_factor = brand_exit_penalty(brand)

    # Layer 4: Ownership & condition
    owner_factor = ownership_factor(num_owners)
    cond_factor = condition_factor(
        accident_history, major_accident, repainted_panels, flood_damage, service_history
    )

    # Layer 5: Market sentiment
    model_factor = model_override_factor(brand, model)
    launch_factor = new_model_launch_impact(is_new_model_planned, new_model_launch_months)

    # Layer 6: Market calibration
    market_f = market_factor(age_years, brand, model) if calibrated else 1.0

    # Combine all factors
    combined_factor = (km_factor * cliff_factor * exit_factor * owner_factor * cond_factor
                       * model_factor * launch_factor * market_f)

    estimated_value = base_value * combined_factor
    estimated_value = max(estimated_value, purchase_price * 0.03)  # floor at 3% scrap value

    # Build depreciation trace for UI display
    dep_steps = base_depreciation_steps(purchase_price, age_years, brand)
    tier = get_brand_tier(brand)
    tier_rates = BRAND_TIERS[tier]["rates"]

    return {
        "estimated_resale_value": round(estimated_value),
        "base_value_after_depreciation": round(base_value),
        "depreciation_pct": round((1 - base_value / purchase_price) * 100, 1) if purchase_price > 0 else 0,
        "factors": {
            "km_adjustment": round(km_factor, 3),
            "india_cliff": round(cliff_factor, 3),
            "brand_exit": round(exit_factor, 3),
            "ownership": round(owner_factor, 3),
            "condition": round(cond_factor, 3),
            "model_override": round(model_factor, 3),
            "new_model_launch": round(launch_factor, 3),
            "market_calibration": round(market_f, 3),
            "combined_multiplier": round(combined_factor, 3),
        },
        "brand_tier": tier,
        "tier_rates": {
            "year_1": tier_rates[0],
            "year_2_3": tier_rates[1],
            "year_4_7": tier_rates[2],
            "year_8_plus": tier_rates[3],
        },
        "depreciation_steps": dep_steps,
        "retention_pct": round(estimated_value / purchase_price * 100, 1) if purchase_price > 0 else 0,
    }


def resale_value_over_years(
    purchase_price: float,
    brand: str,
    model: str = "",
    fuel_type: str = "petrol",
    annual_km: float = 12000,
    num_owners: int = 1,
    registration_city: str = "",
    bs_norm: str = "BS6",
    service_history: str = "authorized",
    max_years: int = 15,
    start_age: float = 0,
    start_km: float = 0,
) -> list[dict]:
    """
    Project resale value year-by-year for charting.
    year 0 = current state (at start_age), year N = start_age + N.
    Returns a list of dicts: [{year, resale_value, retention_pct}, ...]
    """
    results = []
    for year in range(0, max_years + 1):
        age = start_age + year
        km = start_km + annual_km * year
        rv = calculate_resale_value(
            purchase_price=purchase_price,
            age_years=age,
            km_driven=km,
            brand=brand,
            model=model,
            fuel_type=fuel_type,
            num_owners=num_owners,
            registration_city=registration_city,
            bs_norm=bs_norm,
            service_history=service_history,
        )
        value = rv["estimated_resale_value"]
        if results:
            # A car never gains value by getting older (the market calibration
            # is fitted band by band, so guard against small upticks).
            value = min(value, results[-1]["resale_value"])
        results.append({
            "year": year,
            "age_years": age,
            "resale_value": value,
            "retention_pct": rv["retention_pct"],
            "km_driven": km,
        })
    return results
