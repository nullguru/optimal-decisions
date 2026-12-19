"""
Insurance Cost Calculator for Indian Market.

Implements:
  - IRDAI IDV (Insured Declared Value) depreciation schedule
  - Own Damage (OD) premium calculation with zone factors
  - Third Party (TP) premium (IRDAI fixed rates)
  - NCB (No Claim Bonus) discount schedule
  - Common add-on costs
  - GST computation
"""

from typing import Optional


# ── IRDAI IDV Depreciation Schedule ──────────────────────────────────────────
# Official schedule for insurance valuation (different from market depreciation)

IRDAI_IDV_SCHEDULE = [
    # (max_age_months, depreciation_pct)
    (6, 0.00),
    (12, 0.05),
    (24, 0.10),
    (36, 0.15),
    (48, 0.25),
    (60, 0.35),
]
# Beyond 60 months: mutual agreement, typically 40-55%
IDV_BEYOND_5YR_DEFAULT = 0.45


def back_calculate_ex_showroom_from_idv(idv: float, age_months: int) -> float:
    """
    Reverse the IDV formula to estimate original ex-showroom price.
    ex_showroom = IDV / (1 - depreciation%)
    """
    for max_months, dep_pct in IRDAI_IDV_SCHEDULE:
        if age_months <= max_months:
            if dep_pct >= 1.0:
                return idv  # can't reverse 100% depreciation
            return idv / (1 - dep_pct)

    # Beyond 5 years: use default
    extra_years = (age_months - 60) / 12
    dep_pct = min(IDV_BEYOND_5YR_DEFAULT + extra_years * 0.05, 0.85)
    if dep_pct >= 1.0:
        return idv
    return idv / (1 - dep_pct)


def calculate_idv(ex_showroom_price: float, age_months: int) -> float:
    """
    Calculate IDV based on IRDAI depreciation schedule.
    IDV = Ex-showroom price * (1 - depreciation%)
    """
    for max_months, dep_pct in IRDAI_IDV_SCHEDULE:
        if age_months <= max_months:
            return ex_showroom_price * (1 - dep_pct)

    # Beyond 5 years: use default or age-based estimate
    extra_years = (age_months - 60) / 12
    dep_pct = min(IDV_BEYOND_5YR_DEFAULT + extra_years * 0.05, 0.85)
    return ex_showroom_price * (1 - dep_pct)


# ── OD Premium ────────────────────────────────────────────────────────────────

# Base OD rate as % of IDV (varies by engine CC and fuel type)
OD_BASE_RATES = {
    # (min_cc, max_cc): base_rate
    (0, 1000): 0.030,
    (1000, 1500): 0.035,
    (1500, 3000): 0.040,
    (3000, 99999): 0.045,
}

ZONE_FACTORS = {
    "a": 1.00,   # Metro (Delhi, Mumbai, Chennai, Kolkata, Bangalore, Hyderabad)
    "b": 0.90,   # Tier-1 cities
    "c": 0.80,   # Tier-2 and below
}

METRO_CITIES = [
    "delhi", "new delhi", "mumbai", "chennai", "kolkata",
    "bangalore", "bengaluru", "hyderabad",
]
TIER1_CITIES = [
    "pune", "ahmedabad", "jaipur", "lucknow", "chandigarh",
    "kochi", "indore", "nagpur", "bhopal", "visakhapatnam",
    "coimbatore", "surat", "vadodara", "noida", "gurgaon", "gurugram",
    "ghaziabad", "faridabad", "greater noida", "thane", "navi mumbai",
]

# Fuel type adjustment on OD
FUEL_TYPE_OD_FACTOR = {
    "petrol": 1.00,
    "diesel": 1.02,
    "cng": 1.05,
    "ev": 0.92,
    "electric": 0.92,
    "hybrid": 0.97,
}


def _get_zone(city: str) -> str:
    city_lower = city.lower().strip()
    if city_lower in METRO_CITIES:
        return "a"
    elif city_lower in TIER1_CITIES:
        return "b"
    return "c"


def _get_od_base_rate(engine_cc: int) -> float:
    for (min_cc, max_cc), rate in OD_BASE_RATES.items():
        if min_cc <= engine_cc < max_cc:
            return rate
    return 0.040  # default


def calculate_od_premium(
    idv: float,
    engine_cc: int,
    city: str = "",
    fuel_type: str = "petrol",
    ncb_pct: float = 0.0,
) -> float:
    """
    Calculate Own Damage premium.
    OD = IDV * base_rate * zone_factor * fuel_factor * (1 - NCB%)
    """
    base_rate = _get_od_base_rate(engine_cc)
    zone = _get_zone(city)
    zone_factor = ZONE_FACTORS.get(zone, 1.0)
    fuel_factor = FUEL_TYPE_OD_FACTOR.get(fuel_type.lower().strip(), 1.0)

    od = idv * base_rate * zone_factor * fuel_factor * (1 - ncb_pct)
    return max(od, 0)


# ── TP Premium (IRDAI fixed) ─────────────────────────────────────────────────

TP_PREMIUM_RATES = {
    # (min_cc, max_cc): annual_tp_premium (INR)
    (0, 1000): 2094,
    (1000, 1500): 3416,
    (1500, 99999): 7897,
}


def calculate_tp_premium(engine_cc: int) -> float:
    for (min_cc, max_cc), premium in TP_PREMIUM_RATES.items():
        if min_cc <= engine_cc < max_cc:
            return premium
    return 7897  # default to highest


# ── NCB Schedule ──────────────────────────────────────────────────────────────

NCB_SCHEDULE = {
    # claim_free_years: discount_pct
    0: 0.00,
    1: 0.20,
    2: 0.25,
    3: 0.35,
    4: 0.45,
    5: 0.50,  # max
}


def get_ncb_discount(claim_free_years: int) -> float:
    """Return NCB discount percentage. Max 50% after 5+ claim-free years."""
    return NCB_SCHEDULE.get(min(claim_free_years, 5), 0.0)


# ── Add-ons ───────────────────────────────────────────────────────────────────

# Typical add-on costs (INR per year)
ADDON_COSTS = {
    "zero_dep": {
        "description": "Zero Depreciation Cover",
        "cost_pct_of_od": 0.15,  # 15% of OD premium
        "min_cost": 2500,
        "max_age_years": 7,
    },
    "engine_protect": {
        "description": "Engine Protection",
        "flat_cost": 1500,
    },
    "rsa": {
        "description": "Roadside Assistance",
        "flat_cost": 1000,
    },
    "return_to_invoice": {
        "description": "Return to Invoice",
        "cost_pct_of_od": 0.08,
        "min_cost": 1500,
    },
    "consumables": {
        "description": "Consumables Cover",
        "flat_cost": 750,
    },
    "key_replacement": {
        "description": "Key Replacement",
        "flat_cost": 400,
    },
}


def calculate_addon_cost(addon_name: str, od_premium: float = 0, age_years: float = 0) -> float:
    """Calculate cost for a specific add-on."""
    if addon_name not in ADDON_COSTS:
        return 0

    addon = ADDON_COSTS[addon_name]

    # Check age eligibility
    if "max_age_years" in addon and age_years > addon["max_age_years"]:
        return 0

    if "flat_cost" in addon:
        return addon["flat_cost"]

    if "cost_pct_of_od" in addon:
        cost = od_premium * addon["cost_pct_of_od"]
        return max(cost, addon.get("min_cost", 0))

    return 0


# ── Total Insurance Premium ──────────────────────────────────────────────────

GST_RATE = 0.18


def calculate_annual_insurance(
    ex_showroom_price: float,
    age_years: float,
    engine_cc: int,
    city: str = "",
    fuel_type: str = "petrol",
    claim_free_years: int = 0,
    addons: Optional[list[str]] = None,
) -> dict:
    """
    Calculate total annual insurance premium with breakdown.

    Returns dict with:
      - idv, od_premium, tp_premium, ncb_discount, addon_total
      - subtotal, gst, total_premium
    """
    age_months = int(age_years * 12)
    idv = calculate_idv(ex_showroom_price, age_months)
    ncb_pct = get_ncb_discount(claim_free_years)
    od = calculate_od_premium(idv, engine_cc, city, fuel_type, ncb_pct)
    tp = calculate_tp_premium(engine_cc)

    addon_total = 0
    addon_breakdown = {}
    if addons:
        for addon_name in addons:
            cost = calculate_addon_cost(addon_name, od, age_years)
            if cost > 0:
                addon_total += cost
                addon_breakdown[addon_name] = round(cost)

    subtotal = od + tp + addon_total
    gst = subtotal * GST_RATE
    total = subtotal + gst

    return {
        "idv": round(idv),
        "od_premium": round(od),
        "tp_premium": round(tp),
        "ncb_discount_pct": ncb_pct,
        "addon_total": round(addon_total),
        "addon_breakdown": addon_breakdown,
        "subtotal": round(subtotal),
        "gst": round(gst),
        "total_premium": round(total),
    }


def insurance_cost_over_years(
    ex_showroom_price: float,
    engine_cc: int,
    city: str = "",
    fuel_type: str = "petrol",
    addons: Optional[list[str]] = None,
    max_years: int = 15,
    claims_in_years: Optional[list[int]] = None,
    start_age: float = 0,
    start_claim_free: int = 0,
) -> list[dict]:
    """
    Project insurance cost year-by-year.
    Holding year 1 corresponds to car age start_age + 1.
    Assumes no claims (max NCB buildup) unless claims_in_years specified.
    `start_claim_free`: claim-free years the owner already has (the no-claim
    bonus belongs to the owner and moves to their next car).
    """
    claims_set = set(claims_in_years) if claims_in_years else set()
    results = []
    claim_free_streak = max(0, min(int(start_claim_free), 5))

    for holding_year in range(1, max_years + 1):
        age = int(start_age + holding_year)
        if holding_year - 1 in claims_set:
            claim_free_streak = 0
        else:
            claim_free_streak = min(claim_free_streak + 1, 5)

        ins = calculate_annual_insurance(
            ex_showroom_price=ex_showroom_price,
            age_years=age,
            engine_cc=engine_cc,
            city=city,
            fuel_type=fuel_type,
            claim_free_years=claim_free_streak,
            addons=addons if age <= 7 else [a for a in (addons or []) if a != "zero_dep"],
        )
        results.append({"year": holding_year, "age_years": age, **ins})

    return results
