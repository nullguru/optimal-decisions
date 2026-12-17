"""
Adjustable assumptions ("thresholds") and the ranges they produce.

Every cost the app shows rests on a handful of assumptions: how resale prices
compare with the model, what servicing and insurance really cost you, how fast
fuel gets dearer, and what your money could earn elsewhere. Users can move each
one; the app then shows a *range* rather than a single number:

    good case   - every assumption a notch in your favour
    likely      - the settings you chose
    bad case    - every assumption a notch against you

The resale spread comes from the backtest against real listings
(validation/calibration.json) when one exists; the others are judgement calls,
documented below. This is a scenario range, not a statistical confidence
interval: it answers "how far off could this reasonably be?".
"""

import json
import os
from typing import Optional

from .base import calculate_device_tco, DEFAULT_DISCOUNT_RATE
from .factory import build_profile
from .car.profile import CarDeviceProfile

_CALIBRATION = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "validation", "calibration.json")

# Fallback resale spread when no backtest has been run: real resale prices land
# within roughly +-15% of the model for most cars.
_DEFAULT_RESALE_BAND = (0.85, 1.15)


def load_calibration() -> dict:
    """Backtest results that set the resale spread (empty dict if none yet)."""
    try:
        with open(_CALIBRATION, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def resale_band() -> tuple:
    """(low, high) multipliers on resale: from the backtest if available."""
    cal = load_calibration().get("resale_band") or {}
    lo, hi = cal.get("low"), cal.get("high")
    if lo and hi and 0 < lo < 1 < hi:
        return (float(lo), float(hi))
    return _DEFAULT_RESALE_BAND


# key, label, what it means, default, slider min/max/step, display unit, how the
# good / bad case moves it ("mult": multiply, "add": add) and by how much.
ASSUMPTIONS = [
    {"key": "resale", "label": "Resale prices", "unit": "x",
     "help": "What buyers will pay for your car vs. our estimate. 1.0 = our model; 0.9 = 10% less.",
     "default": 1.0, "min": 0.7, "max": 1.3, "step": 0.01, "spread": "resale"},
    {"key": "sell_discount", "label": "Selling below dealer price", "unit": "%",
     "help": ("Our resale estimate is fitted to dealer asking prices on Spinny and Cars24. "
              "Selling to a dealer or platform you get less than their sticker; reports put "
              "the spread around 10-12%, sometimes wider. Not measured by the backtest."),
     "default": CarDeviceProfile.SELL_DISCOUNT, "min": 0.0, "max": 0.30, "step": 0.01, "good": -0.04, "bad": 0.06, "how": "add"},
    {"key": "maintenance", "label": "Servicing & repairs", "unit": "x",
     "help": "Workshop bills vs. a typical car of this size. Authorised service, rough roads or an unlucky car push it up.",
     "default": 1.0, "min": 0.5, "max": 2.0, "step": 0.05, "good": 0.8, "bad": 1.3, "how": "mult"},
    {"key": "insurance", "label": "Insurance", "unit": "x",
     "help": "Premiums vs. our IRDAI-based estimate (with zero-dep cover). Claims and add-ons push it up.",
     "default": 1.0, "min": 0.6, "max": 1.6, "step": 0.05, "good": 0.9, "bad": 1.15, "how": "mult"},
    {"key": "fuel_inflation", "label": "Fuel price rise", "unit": "%/yr",
     "help": "How fast fuel/electricity gets dearer each year. The last decade averaged about 7% for petrol.",
     "default": 0.07, "min": 0.0, "max": 0.15, "step": 0.005, "good": -0.03, "bad": 0.03, "how": "add"},
    {"key": "discount_rate", "label": "Return on your money", "unit": "%/yr",
     "help": "What the cash could earn elsewhere after inflation (e.g. FD ~8.5% minus ~5% inflation = 3.5%).",
     "default": DEFAULT_DISCOUNT_RATE, "min": 0.0, "max": 0.08, "step": 0.005, "good": -0.01, "bad": 0.01, "how": "add"},
]
_SPEC = {a["key"]: a for a in ASSUMPTIONS}


def defaults() -> dict:
    return {a["key"]: a["default"] for a in ASSUMPTIONS}


def describe() -> dict:
    """Slider specs + the spreads used for the good/bad cases, for the UI."""
    lo, hi = resale_band()
    cal = load_calibration()
    specs = []
    for a in ASSUMPTIONS:
        s = dict(a)
        if a.get("spread") == "resale":
            s.update(good=hi, bad=lo, how="mult")
        specs.append(s)
    return {
        "assumptions": specs,
        "resale_band_source": (
            (f"backtest of {cal['n_listings']} real listings ({cal['n_test']} held out)"
             if cal.get("n_listings") else "default ±15% (no backtest yet)")),
        "calibration": cal or None,
    }


def clean(settings: Optional[dict]) -> dict:
    """Defaults, overridden by any valid values in `settings`, clamped to range."""
    out = defaults()
    for k, v in (settings or {}).items():
        if k not in _SPEC:
            continue
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        out[k] = min(max(v, _SPEC[k]["min"]), _SPEC[k]["max"])
    return out


def scenario(settings: dict, which: str) -> dict:
    """The settings for the 'good', 'likely' or 'bad' case."""
    s = clean(settings)
    if which == "likely":
        return s
    lo, hi = resale_band()
    out = dict(s)
    for a in ASSUMPTIONS:
        k = a["key"]
        if a.get("spread") == "resale":
            out[k] = s[k] * (hi if which == "good" else lo)
            continue
        delta = a["good"] if which == "good" else a["bad"]
        out[k] = s[k] * delta if a["how"] == "mult" else max(0.0, s[k] + delta)
    return out


def apply(profile, settings: dict):
    """Set a profile's adjustable assumptions (cars; other types ignore them)."""
    s = clean(settings)
    if hasattr(profile, "resale_mult"):
        profile.resale_mult = s["resale"]
        profile.maintenance_mult = s["maintenance"]
        profile.insurance_mult = s["insurance"]
        profile.fuel_inflation = s["fuel_inflation"]
        profile.sell_discount = s["sell_discount"]
    return profile


# ── Ranges for one car ────────────────────────────────────────────────────────

def _metrics(result: dict, years: int, monthly_km: float) -> dict:
    """Headline numbers for owning the car `years` more years, then selling."""
    yby = result["year_by_year"]
    n = min(years, len(yby))
    row = yby[n - 1]
    total = result["cumulative_tco"][n - 1]
    running = sum(r["annual_operating_cost"] for r in yby[:n])
    start = result["device"]["starting_value"]
    km = max(monthly_km, 1) * 12 * n
    return {
        "years": n,
        "upfront": round(start),
        "total_cost": round(total),
        "per_month": round(total / (12 * n)),
        "per_km": round(total / km, 2),
        "value_lost": round(start - row["resale_value"]),
        "running_costs": round(running),
        "resale_at_end": round(row["resale_value"]),
        "cost_per_year": round(result["euac"][n - 1]),
        "best_sell_year": result["optimal_hold_year"],
    }


def plan_range(device_type: str, data: dict, settings: Optional[dict] = None,
               holding_years: int = 5) -> dict:
    """
    Good / likely / bad numbers for one car (or other device) and the
    year-by-year cumulative cost band for charting.
    """
    out, cumulative = {}, {}
    for which in ("good", "likely", "bad"):
        s = scenario(settings, which)
        prof = apply(build_profile(device_type, data), s)
        res = calculate_device_tco(prof, holding_years, discount_rate=s["discount_rate"], with_ranges=False)
        out[which] = _metrics(res, holding_years, getattr(prof, "monthly_km", 1000))
        cumulative[which] = [round(v) for v in res["cumulative_tco"]]
        if which == "likely":
            likely_res = res
    return {
        "settings": clean(settings),
        "scenarios": out,
        "cumulative": cumulative,
        "years": [r["year"] for r in likely_res["year_by_year"]],
        "device": likely_res["device"],
    }


# ── "How much car can I afford?" ──────────────────────────────────────────────

# Representative brand for each resale tier (the depreciation curve follows the brand).
VALUE_TIERS = {
    "excellent": {"brand": "Toyota", "label": "Holds value very well", "examples": "Toyota, Maruti Suzuki"},
    "good": {"brand": "Hyundai", "label": "Holds value well", "examples": "Hyundai, Tata, Mahindra, Honda"},
    "average": {"brand": "Kia", "label": "Average", "examples": "Kia, MG, Renault, Nissan, Citroën"},
    "poor": {"brand": "Skoda", "label": "Loses value fast", "examples": "Skoda, VW, Jeep, BMW, Audi"},
}

# Ex-showroom price bands → typical segment, engine size and efficiency.
_SEGMENTS = [
    # upper price, segment, engine_cc, {fuel: efficiency}
    (650_000, "hatchback", 1197, {"petrol": 19, "diesel": 23, "cng": 27, "hybrid": 24, "ev": 7.5}),
    (1_300_000, "compact_suv", 1197, {"petrol": 16, "diesel": 20, "cng": 24, "hybrid": 22, "ev": 7.0}),
    (2_200_000, "mid_suv", 1497, {"petrol": 13.5, "diesel": 17, "cng": 20, "hybrid": 20, "ev": 6.5}),
    (4_500_000, "full_suv", 1998, {"petrol": 11, "diesel": 14, "cng": 16, "hybrid": 17, "ev": 6.0}),
    (float("inf"), "luxury", 1998, {"petrol": 10, "diesel": 13, "cng": 14, "hybrid": 15, "ev": 5.5}),
]


def typical_car(ex_showroom: float, fuel: str) -> dict:
    for upper, seg, cc, eff in _SEGMENTS:
        if ex_showroom < upper:
            return {"segment": seg, "engine_cc": cc, "mileage_kmpl": eff.get(fuel, eff["petrol"])}
    raise AssertionError("unreachable")


PRICE_STEPS = [400_000, 500_000, 600_000, 700_000, 800_000, 900_000, 1_000_000, 1_150_000,
               1_300_000, 1_500_000, 1_750_000, 2_000_000, 2_300_000, 2_600_000, 3_000_000,
               3_500_000, 4_000_000, 5_000_000, 6_000_000]


def _crossing(prices: list, costs: list, budget: float) -> Optional[float]:
    """Highest price whose monthly cost is within budget (linear interpolation)."""
    if not costs or costs[0] > budget:
        return None
    for i in range(1, len(costs)):
        if costs[i] > budget:
            p0, p1, c0, c1 = prices[i - 1], prices[i], costs[i - 1], costs[i]
            return p0 + (budget - c0) / (c1 - c0) * (p1 - p0) if c1 != c0 else p0
    return prices[-1]


def budget_sweep(fuel: str = "petrol", city: str = "delhi", monthly_km: float = 1000,
                 years: int = 7, tier: str = "good", monthly_budget: Optional[float] = None,
                 settings: Optional[dict] = None, state: str = "") -> dict:
    """
    For a range of new-car prices: the all-in monthly cost of owning one for
    `years` years (value lost + fuel + insurance + servicing), in good / likely /
    bad cases. With a monthly budget, also the price range that fits it.
    """
    tier = tier if tier in VALUE_TIERS else "good"
    brand = VALUE_TIERS[tier]["brand"]
    rows = []
    for price in PRICE_STEPS:
        car = typical_car(price, fuel)
        data = {"purchase_price": price, "brand": brand, "model": "", "fuel_type": fuel,
                "city": city, "state": state, "monthly_km": monthly_km, "compute_on_road": True,
                "current_age_years": 0, **car}
        row = {"ex_showroom": price, "segment": car["segment"]}
        for which in ("good", "likely", "bad"):
            s = scenario(settings, which)
            prof = apply(build_profile("car", data), s)
            res = calculate_device_tco(prof, years, discount_rate=s["discount_rate"], with_ranges=False)
            m = _metrics(res, years, monthly_km)
            row["on_road"] = m["upfront"]
            row[which] = m
        rows.append(row)

    out = {"tier": tier, "brand_used": brand, "years": years, "fuel": fuel, "city": city,
           "monthly_km": monthly_km, "rows": rows, "settings": clean(settings)}
    if monthly_budget:
        on_road = [r["on_road"] for r in rows]
        ex = [r["ex_showroom"] for r in rows]
        fit = {}
        for which in ("good", "likely", "bad"):
            costs = [r[which]["per_month"] for r in rows]
            fit[which] = {"on_road": _round_k(_crossing(on_road, costs, monthly_budget)),
                          "ex_showroom": _round_k(_crossing(ex, costs, monthly_budget))}
        out["budget"] = {"monthly": monthly_budget, "fits": fit}
    return out


def _round_k(v):
    return None if v is None else int(round(v / 10_000) * 10_000)
