"""
On-road price builder.

Constructs the true initial outflow for a NEW car in India:

    on_road = ex_showroom
            + road_tax (state-specific, slabbed by price band & fuel)
            + registration + fastag + smart card + HSRP plate
            + first-year insurance
            + dealer handling/logistics
            + TCS (1% if ex-showroom > Rs.10L)

Road tax is the largest variable and is genuinely state-specific (Karnataka
~13-18%, Delhi ~4-12%, EV waivers in several states). Rates come from the
market data layer (section 6 of indian-car-market-data.json).
"""

from typing import Optional

from ..market import get_market
from .insurance import calculate_annual_insurance


def _road_tax_rate(slabs: list, ex_showroom: float, fuel_type: str) -> float:
    """Pick the road-tax rate for the price band + fuel from a slab table."""
    fuel = (fuel_type or "petrol").lower()
    for slab in slabs:
        cap = slab.get("max_ex_showroom")
        if cap is None or ex_showroom <= cap:
            return slab.get(fuel, slab.get("petrol", 0.10))
    # past the last finite slab without a null catch-all: use the last slab
    last = slabs[-1] if slabs else {}
    return last.get(fuel, last.get("petrol", 0.10))


def build_on_road_price(
    ex_showroom: float,
    state: str = "",
    fuel_type: str = "petrol",
    engine_cc: int = 1200,
    city: str = "",
    first_year_insurance: float = 0.0,
    market: str = "india",
) -> dict:
    """
    Build the on-road price breakdown for a new car.

    If `state` is blank it is derived from `city`. If `first_year_insurance`
    is not supplied (<= 0) it is computed via the IRDAI insurance model at age 0.

    Returns a dict with each component, the on-road total, an ordered
    `breakdown` list (for a UI waterfall), the resolved state and tax rate.
    """
    md = get_market(market)

    resolved_state = state or md.state_for_city(city)
    schedule = md.road_tax_schedule(resolved_state)
    rate = _road_tax_rate(schedule.get("slabs", []), ex_showroom, fuel_type)

    # EV road-tax waiver
    if (fuel_type or "").lower() in ("ev", "electric"):
        waiver = md.ev_road_tax_waiver()
        if waiver.get("applies"):
            full = waiver.get("states_full_waiver", [])
            wkey = (resolved_state or "").lower()
            waiver_pct = waiver.get("default_waiver_pct", 1.0) if (not full or wkey in full) else 0.0
            rate = rate * (1 - waiver_pct)

    road_tax = ex_showroom * rate

    reg = md.registration_charges()
    rc = reg["registration"]
    registration = rc.get("private_vehicle_fee", 600) + rc.get("hsrp_plate", 600) + rc.get("smart_card", 200)
    fastag = reg["fastag"]
    handling = reg["handling"]
    tcs_rate = reg["tcs_above_10L_pct"]

    if first_year_insurance <= 0:
        ins = calculate_annual_insurance(
            ex_showroom_price=ex_showroom, age_years=0.0, engine_cc=engine_cc,
            city=city or resolved_state, fuel_type=fuel_type, claim_free_years=0,
            addons=["zero_dep"],
        )
        first_year_insurance = ins["total_premium"]

    tcs = ex_showroom * tcs_rate if ex_showroom > 1_000_000 else 0.0

    on_road = (ex_showroom + road_tax + registration + fastag
               + first_year_insurance + handling + tcs)

    breakdown = [
        {"label": "Ex-showroom price", "amount": round(ex_showroom)},
        {"label": f"Road tax ({resolved_state or 'default'}, {round(rate * 100, 1)}%)", "amount": round(road_tax)},
        {"label": "Registration + plate", "amount": round(registration)},
        {"label": "FASTag", "amount": round(fastag)},
        {"label": "Insurance (first year)", "amount": round(first_year_insurance)},
        {"label": "Dealer handling/logistics", "amount": round(handling)},
    ]
    if tcs > 0:
        breakdown.append({"label": "TCS (1% above Rs.10L)", "amount": round(tcs)})

    return {
        "ex_showroom": round(ex_showroom),
        "road_tax": round(road_tax),
        "road_tax_pct": round(rate * 100, 2),
        "registration": round(registration),
        "fastag": round(fastag),
        "insurance_first_year": round(first_year_insurance),
        "handling": round(handling),
        "tcs": round(tcs),
        "on_road_price": round(on_road),
        "state": resolved_state,
        "breakdown": breakdown,
    }
