"""
Car Maintenance Cost Calculator for Indian Market.

Models:
  - Segment-based annual service costs with bathtub escalation curve
  - Scheduled replacement events (tyres, brakes, battery, clutch, suspension)
  - Probabilistic major repair costs after warranty
  - Extended warranty cost estimation
"""

import math
from typing import Optional


# ── Car Segments ──────────────────────────────────────────────────────────────

SEGMENT_DATA = {
    "hatchback": {
        "examples": ["Swift", "i20", "Baleno", "Altroz", "Polo", "Glanza"],
        "base_service_cost": 5500,       # INR per service during warranty
        "services_per_year": 2,          # typical for 10-15K km/year
        "tyre_set_cost": 14000,          # set of 4
        "tyre_life_km": 45000,
        "brake_pad_cost": 2500,          # pair (front)
        "brake_pad_life_km": 40000,
        "brake_disc_cost": 5000,         # pair
        "brake_disc_life_km": 75000,
        "battery_cost": 5000,
        "battery_life_years": 3.5,
        "clutch_cost": 6000,
        "clutch_life_km": 80000,
        "suspension_overhaul_cost": 12000,
        "suspension_life_km": 70000,
        "ac_service_cost": 3000,
        "ac_service_interval_years": 2,
        "warranty_years": 2,
        "extended_warranty_cost_per_year": 6000,
    },
    "sedan": {
        "examples": ["City", "Verna", "Ciaz", "Virtus", "Slavia"],
        "base_service_cost": 7500,
        "services_per_year": 2,
        "tyre_set_cost": 20000,
        "tyre_life_km": 45000,
        "brake_pad_cost": 3500,
        "brake_pad_life_km": 40000,
        "brake_disc_cost": 7000,
        "brake_disc_life_km": 75000,
        "battery_cost": 6000,
        "battery_life_years": 3.5,
        "clutch_cost": 8000,
        "clutch_life_km": 80000,
        "suspension_overhaul_cost": 18000,
        "suspension_life_km": 70000,
        "ac_service_cost": 3500,
        "ac_service_interval_years": 2,
        "warranty_years": 2,
        "extended_warranty_cost_per_year": 8000,
    },
    "compact_suv": {
        "examples": ["Creta", "Nexon", "Seltos", "Brezza", "XUV300", "Venue"],
        "base_service_cost": 9000,
        "services_per_year": 2,
        "tyre_set_cost": 24000,
        "tyre_life_km": 50000,
        "brake_pad_cost": 4000,
        "brake_pad_life_km": 45000,
        "brake_disc_cost": 8000,
        "brake_disc_life_km": 80000,
        "battery_cost": 6500,
        "battery_life_years": 4,
        "clutch_cost": 10000,
        "clutch_life_km": 80000,
        "suspension_overhaul_cost": 22000,
        "suspension_life_km": 75000,
        "ac_service_cost": 4000,
        "ac_service_interval_years": 2,
        "warranty_years": 3,
        "extended_warranty_cost_per_year": 10000,
    },
    "mid_suv": {
        "examples": ["Hector", "Harrier", "XUV700", "Meridian", "Tucson"],
        "base_service_cost": 12000,
        "services_per_year": 2,
        "tyre_set_cost": 32000,
        "tyre_life_km": 50000,
        "brake_pad_cost": 5500,
        "brake_pad_life_km": 45000,
        "brake_disc_cost": 10000,
        "brake_disc_life_km": 80000,
        "battery_cost": 8000,
        "battery_life_years": 4,
        "clutch_cost": 14000,
        "clutch_life_km": 85000,
        "suspension_overhaul_cost": 28000,
        "suspension_life_km": 75000,
        "ac_service_cost": 5000,
        "ac_service_interval_years": 2,
        "warranty_years": 3,
        "extended_warranty_cost_per_year": 14000,
    },
    "full_suv": {
        "examples": ["Fortuner", "Endeavour", "Gloster", "Meridian"],
        "base_service_cost": 18000,
        "services_per_year": 2,
        "tyre_set_cost": 48000,
        "tyre_life_km": 55000,
        "brake_pad_cost": 8000,
        "brake_pad_life_km": 50000,
        "brake_disc_cost": 15000,
        "brake_disc_life_km": 85000,
        "battery_cost": 10000,
        "battery_life_years": 4,
        "clutch_cost": 18000,
        "clutch_life_km": 90000,
        "suspension_overhaul_cost": 40000,
        "suspension_life_km": 80000,
        "ac_service_cost": 6000,
        "ac_service_interval_years": 2,
        "warranty_years": 3,
        "extended_warranty_cost_per_year": 18000,
    },
    "luxury": {
        "examples": ["3 Series", "C-Class", "A4", "XE", "Camry"],
        "base_service_cost": 40000,
        "services_per_year": 2,
        "tyre_set_cost": 60000,
        "tyre_life_km": 40000,
        "brake_pad_cost": 15000,
        "brake_pad_life_km": 35000,
        "brake_disc_cost": 25000,
        "brake_disc_life_km": 70000,
        "battery_cost": 15000,
        "battery_life_years": 3,
        "clutch_cost": 25000,
        "clutch_life_km": 70000,
        "suspension_overhaul_cost": 60000,
        "suspension_life_km": 60000,
        "ac_service_cost": 10000,
        "ac_service_interval_years": 2,
        "warranty_years": 3,
        "extended_warranty_cost_per_year": 35000,
    },
}

# Brand → typical segment mapping (for auto-detection)
BRAND_DEFAULT_SEGMENT = {
    "bmw": "luxury",
    "mercedes": "luxury",
    "mercedes-benz": "luxury",
    "audi": "luxury",
    "jaguar": "luxury",
    "volvo": "luxury",
    "lexus": "luxury",
}


def get_segment_data(segment: str) -> dict:
    """Get maintenance data for a car segment."""
    segment_lower = segment.lower().strip().replace(" ", "_").replace("-", "_")
    if segment_lower in SEGMENT_DATA:
        return SEGMENT_DATA[segment_lower]
    return SEGMENT_DATA["compact_suv"]  # default


def guess_segment(brand: str, model: str = "") -> str:
    """Attempt to guess segment from brand/model. Returns segment key."""
    from .specs import model_spec
    brand_lower = brand.lower().strip()
    if brand_lower not in BRAND_DEFAULT_SEGMENT and model_spec(model).get("segment"):
        return model_spec(model)["segment"]
    if brand_lower in BRAND_DEFAULT_SEGMENT:
        return BRAND_DEFAULT_SEGMENT[brand_lower]
    return "compact_suv"  # most common segment in India now


# ── Service Cost with Bathtub Escalation ──────────────────────────────────────

def annual_service_cost(segment: str, age_years: int, transmission: str = "manual") -> float:
    """
    Annual routine service cost with bathtub curve escalation.

    - Warranty period: base cost (often subsidized)
    - Post-warranty to year 7: gradual increase
    - Year 7+: steeper increase (aging components, harder-to-find parts)

    service_cost(t) = base * (1 + alpha * max(t - warranty, 0)) ^ beta

    alpha = 0.12, beta = 1.4 (tuned to match real-world cost escalation)
    """
    data = get_segment_data(segment)
    base = data["base_service_cost"] * data["services_per_year"]
    warranty = data["warranty_years"]

    if age_years <= warranty:
        # During warranty: base cost, maybe even less
        cost = base * 0.7
    else:
        years_post_warranty = age_years - warranty
        alpha = 0.12
        beta = 1.4
        escalation = (1 + alpha * years_post_warranty) ** beta
        cost = base * escalation

    # Automatic transmission costs ~15% more to service
    if transmission.lower() in ("automatic", "at", "amt", "cvt", "dct", "torque converter"):
        cost *= 1.15

    return round(cost)


# ── Scheduled Replacement Costs ───────────────────────────────────────────────

def scheduled_replacements_for_year(
    segment: str,
    year: int,
    annual_km: float = 12000,
    transmission: str = "manual",
) -> dict:
    """
    Calculate scheduled replacement costs that fall in a given year.
    Returns dict of {component: cost} for replacements due that year.
    """
    data = get_segment_data(segment)
    km_at_year_end = annual_km * year
    km_at_year_start = annual_km * (year - 1)
    replacements = {}

    # Tyres
    tyre_interval = data["tyre_life_km"]
    if tyre_interval > 0:
        tyres_by_end = km_at_year_end // tyre_interval
        tyres_by_start = km_at_year_start // tyre_interval
        if tyres_by_end > tyres_by_start:
            replacements["tyres"] = data["tyre_set_cost"]

    # Brake pads
    bp_interval = data["brake_pad_life_km"]
    if bp_interval > 0:
        bp_by_end = km_at_year_end // bp_interval
        bp_by_start = km_at_year_start // bp_interval
        if bp_by_end > bp_by_start:
            replacements["brake_pads"] = data["brake_pad_cost"]

    # Brake discs
    bd_interval = data["brake_disc_life_km"]
    if bd_interval > 0:
        bd_by_end = km_at_year_end // bd_interval
        bd_by_start = km_at_year_start // bd_interval
        if bd_by_end > bd_by_start:
            replacements["brake_discs"] = data["brake_disc_cost"]

    # Battery
    batt_interval_km = data["battery_life_years"] * annual_km
    if batt_interval_km > 0 and year > 0:
        batt_by_end = year // data["battery_life_years"] if data["battery_life_years"] > 0 else 0
        batt_by_start = (year - 1) // data["battery_life_years"] if data["battery_life_years"] > 0 else 0
        # Use integer check: battery replaced every N years
        batt_year = data["battery_life_years"]
        if batt_year > 0:
            # Check if a battery replacement falls within this year
            replacement_num_end = int(year / batt_year)
            replacement_num_start = int((year - 1) / batt_year)
            if replacement_num_end > replacement_num_start and year > 0:
                replacements["battery"] = data["battery_cost"]

    # Clutch (only manual/AMT)
    if transmission.lower() in ("manual", "mt", "amt"):
        clutch_interval = data["clutch_life_km"]
        if clutch_interval > 0:
            cl_by_end = km_at_year_end // clutch_interval
            cl_by_start = km_at_year_start // clutch_interval
            if cl_by_end > cl_by_start:
                replacements["clutch"] = data["clutch_cost"]

    # Suspension overhaul
    susp_interval = data["suspension_life_km"]
    if susp_interval > 0:
        susp_by_end = km_at_year_end // susp_interval
        susp_by_start = km_at_year_start // susp_interval
        if susp_by_end > susp_by_start:
            replacements["suspension"] = data["suspension_overhaul_cost"]

    # AC service
    ac_interval = data["ac_service_interval_years"]
    if ac_interval > 0 and year > 0:
        if year % ac_interval == 0:
            replacements["ac_service"] = data["ac_service_cost"]

    return replacements


# ── Probabilistic Major Repair Costs ──────────────────────────────────────────

def expected_major_repair_cost(segment: str, age_years: int) -> float:
    """
    After warranty, there's an increasing probability of major repairs.
    This returns the expected value (probability * cost) for a given year.

    Major repairs: engine issues, transmission problems, electrical faults,
    turbo replacement (if applicable), etc.

    Modeled as:
      probability = min(0.05 * max(age - warranty - 2, 0)^1.2, 0.35)
      cost = 3x to 5x annual service cost
    """
    data = get_segment_data(segment)
    warranty = data["warranty_years"]
    base_service = data["base_service_cost"] * data["services_per_year"]

    if age_years <= warranty + 2:
        return 0  # very unlikely during/shortly after warranty

    years_past = age_years - warranty - 2
    probability = min(0.05 * (years_past ** 1.2), 0.35)
    avg_repair_cost = base_service * 4  # ~4x annual service as major repair

    return round(probability * avg_repair_cost)


# ── Total Annual Maintenance ──────────────────────────────────────────────────

def total_annual_maintenance(
    segment: str,
    year: int,
    annual_km: float = 12000,
    transmission: str = "manual",
    has_extended_warranty: bool = False,
) -> dict:
    """
    Calculate total maintenance cost for a specific year.

    Returns dict with:
      - service_cost: routine servicing
      - replacements: dict of {component: cost}
      - replacement_total: sum of replacement costs
      - major_repair_expected: expected value of major repairs
      - extended_warranty_cost: if applicable
      - total: grand total
    """
    data = get_segment_data(segment)
    service = annual_service_cost(segment, year, transmission)
    replacements = scheduled_replacements_for_year(segment, year, annual_km, transmission)
    replacement_total = sum(replacements.values())
    major_repair = expected_major_repair_cost(segment, year)

    ext_warranty = 0
    warranty_years = data["warranty_years"]
    if has_extended_warranty and warranty_years < year <= warranty_years + 2:
        ext_warranty = data["extended_warranty_cost_per_year"]
        # Extended warranty covers major repairs during its period
        major_repair = 0

    total = service + replacement_total + major_repair + ext_warranty

    return {
        "year": year,
        "service_cost": service,
        "replacements": replacements,
        "replacement_total": replacement_total,
        "major_repair_expected": major_repair,
        "extended_warranty_cost": ext_warranty,
        "total": round(total),
    }


def maintenance_cost_over_years(
    segment: str,
    annual_km: float = 12000,
    transmission: str = "manual",
    has_extended_warranty: bool = False,
    max_years: int = 15,
    start_age: float = 0,
) -> list[dict]:
    """Project maintenance costs year-by-year. Year 1 = car age start_age+1."""
    results = []
    for holding_year in range(1, max_years + 1):
        age = int(start_age + holding_year)
        m = total_annual_maintenance(segment, age, annual_km, transmission, has_extended_warranty)
        results.append(m)
    return results
