"""
Scrappage / end-of-life outlook — the acquisition wedge.

Answers the urgent, geo-specific question: "Should I sell my car before it can
no longer be (re)registered — and what's it worth now vs. as scrap later?"

Rules modelled (India):
  - NCR (Delhi + satellite cities): diesel end-of-life at 10 years, petrol at 15.
  - Rest of India: NGT 15-year re-registration / green-tax pressure (softer).

Reuses the resale model (calculate_resale_value) for value-now and value-at-ban,
and the same NCR city list the cliff factor uses.
"""

from typing import Optional

from .depreciation import calculate_resale_value, estimate_odometer

# Same NCR set used by india_cliff_factor (kept in sync).
NCR_CITIES = {
    "delhi", "new delhi", "noida", "gurgaon", "gurugram",
    "faridabad", "ghaziabad", "greater noida",
}

# Typical scrap realisation by rough segment of original price (INR).
# Useful life from new where no hard ban applies: registration can be renewed
# after 15 years for 5 more (with a green tax), so plan on ~20 years at most.
UNRESTRICTED_LIFE_AGE = 20


def end_of_life(fuel_type: str = "petrol", city: str = "") -> tuple:
    """
    (age, rule) at which the car must leave the road where it's registered.

    NCR bans are hard limits. Elsewhere the 15-year NGT rule means
    re-registration with a green tax, so cars can stay on the road longer.
    """
    fuel = (fuel_type or "petrol").lower().strip()
    is_ncr = (city or "").lower().strip() in NCR_CITIES
    if is_ncr and fuel == "diesel":
        return 10, "NCR diesel 10-year ban"
    if is_ncr and fuel in ("petrol", "cng", "hybrid"):
        return 15, "NCR petrol/CNG 15-year ban"  # hybrids run on petrol: same rule
    return UNRESTRICTED_LIFE_AGE, "NGT 15-year re-registration rule (rest of India)"


def _scrap_value(original_price: float) -> float:
    # End-of-life scrap is weight-based, not value-based: ~15k-90k typical.
    if original_price >= 2_000_000:
        return 90_000.0
    if original_price >= 1_000_000:
        return 55_000.0
    if original_price >= 600_000:
        return 35_000.0
    return 20_000.0


def _resale_at(original_price, age, km, brand, model, fuel, owners, city) -> float:
    return calculate_resale_value(
        purchase_price=original_price, age_years=max(age, 0), km_driven=max(km, 0),
        brand=brand, model=model, fuel_type=fuel, num_owners=owners,
        registration_city=city,
    )["estimated_resale_value"]


def scrappage_outlook(
    original_price: float,
    brand: str,
    model: str = "",
    fuel_type: str = "petrol",
    city: str = "",
    current_age_years: float = 0.0,
    current_km: float = 0.0,
    num_owners: int = 1,
    annual_km: Optional[float] = None,
) -> dict:
    """
    Returns the end-of-life timeline + sell-now-vs-scrap economics.

    Keys: is_affected, rule, ban_age, years_to_ban, months_to_ban, expired,
          value_now, value_near_ban, scrap_value, monthly_bleed, urgency, verdict.
    """
    fuel = (fuel_type or "petrol").lower().strip()
    city_l = (city or "").lower().strip()
    is_ncr = city_l in NCR_CITIES
    current_km, km_estimated = estimate_odometer(current_age_years, current_km, annual_km)
    annual_km = annual_km if annual_km else (current_km / current_age_years if current_age_years > 0 else 12000.0)

    # Determine the binding end-of-life rule. Outside NCR the timeline is
    # measured to the 15-year re-registration point, where the pressure starts.
    ban_age, rule = end_of_life(fuel, city_l)
    if not is_ncr:
        ban_age = 15

    years_to_ban = round(ban_age - current_age_years, 1)
    months_to_ban = int(round(years_to_ban * 12))
    expired = years_to_ban <= 0

    value_now = _resale_at(original_price, current_age_years, current_km, brand, model, fuel, num_owners, city)
    scrap_value = _scrap_value(original_price)

    # Value if held until ~6 months before the ban (when the cliff is steep).
    near_age = max(ban_age - 0.5, current_age_years)
    near_km = current_km + annual_km * max(near_age - current_age_years, 0)
    value_near_ban = _resale_at(original_price, near_age, near_km, brand, model, fuel, num_owners, city)

    # How much value bleeds away per month if you wait, from now to near-ban.
    monthly_bleed = round((value_now - value_near_ban) / months_to_ban) if months_to_ban > 0 else 0

    # Urgency + plain-English verdict.
    if expired:
        urgency = "critical"
        verdict = (f"This car is at/past the {ban_age}-year limit under the {rule}. "
                   f"It likely can't be re-registered here — realistic options are scrap "
                   f"(~₹{scrap_value:,.0f}) or sale to a non-restricted state.")
    elif is_ncr and fuel == "diesel" and years_to_ban <= 2:
        urgency = "high"
        verdict = (f"Only ~{years_to_ban} years left before the {rule}. Value is falling ~"
                   f"₹{monthly_bleed:,.0f}/month from here. Selling now (~₹{value_now:,.0f}) likely beats "
                   f"waiting (~₹{value_near_ban:,.0f} near the ban, then ~₹{scrap_value:,.0f} scrap). Strongly consider selling.")
    elif years_to_ban <= 3:
        urgency = "medium"
        verdict = (f"~{years_to_ban} years to the {rule}. The resale cliff is approaching; "
                   f"plan your exit in the next 12–18 months to avoid the steep drop.")
    else:
        urgency = "low"
        verdict = (f"~{years_to_ban} years until the {rule} bites — no rush, but worth tracking. "
                   f"Worth ~₹{value_now:,.0f} today.")

    return {
        "is_affected": is_ncr or True,  # NGT applies nationwide; always show a timeline
        "is_ncr": is_ncr,
        "rule": rule,
        "ban_age": ban_age,
        "years_to_ban": years_to_ban,
        "months_to_ban": months_to_ban,
        "expired": expired,
        "value_now": round(value_now),
        "value_near_ban": round(value_near_ban),
        "scrap_value": round(scrap_value),
        "monthly_bleed": monthly_bleed,
        "urgency": urgency,
        "verdict": verdict,
        "km_used": round(current_km),
        "km_estimated": km_estimated,
    }
