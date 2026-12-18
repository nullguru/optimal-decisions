"""
Same money, different car: what else could you drive for what keeping yours costs?

The owner's car has a cost per year of keeping it (best EUAC from today, the
same number keep_or_replace uses). Every other car has a cost per year too:
what it costs to buy, run and later sell, spread evenly over the years you'd
keep it, in today's rupees. Selling yours to buy it is the swap, and the swap
is "free" when the other car's cost per year is no higher than keeping yours.

Candidates:
  * new: every variant in the car catalogue (today's ex-showroom price, made
    on-road for the owner's city);
  * used: real listings (Cars24 / Spinny) at their asking price plus
    transfer paperwork. Each listing's value curve is anchored to its own
    asking price, so a listing priced below the model is not counted as a free
    gain (the price usually reflects the car), only as a cheaper car.

All candidates use the owner's city (NCR age limits apply to where the car is
driven), the owner's monthly km and the owner's assumptions. Used cars become
one owner further down the line. EVs are left out (no EV resale curve yet).

A used car registered in another state must be re-registered where you live,
paying that state's road tax again (pro-rata for its age, approximately); this
is added to its price. Bharat-series (BH) cars are exempt.

Results are returned from -40% to +30% of the cost of keeping, so the screen
can widen or narrow the band without asking again.
"""

import json
import os
from datetime import date

from .assumptions import apply, clean
from .base import euac_series
from .factory import build_profile
from .car.specs import model_spec
from .car.onroad import _road_tax_rate
from .market import get_market


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CATALOG = os.path.join(ROOT, "devices", "car", "catalog.json")
LISTINGS = os.path.join(ROOT, "validation", "fixtures", "market_listings.json")

TRANSFER_COST = 5000      # RC transfer, NOC and paperwork when buying used (₹, approximate)
HOLDS = (3, 5, 7, 10)     # holding periods the screen offers for the next car
SPAN = 0.30               # return candidates up to this much above the cost of keeping
MIN_LIFE = 2              # a used car with less road life left than this isn't an option
ANCHOR = (0.7, 1.4)       # a listing priced outside this x the model is likely mismatched: left out
FLOOR = 0.6               # ...and down to this much below it (the screen's "cheaper cars too")
_COLOUR_WORDS = ("white", "black", "grey", "gray", "red", "blue", "silver", "pearl",
                 "metallic", "tone", "bronze", "green", "orange", "yellow", "brown", "roof")

_cache = {}


def _year_now() -> float:
    """Today as a fractional year (2026.96 on 18 Dec 2026)."""
    t = date.today()
    return t.year + (t.timetuple().tm_yday - 0.5) / 365.0


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _catalog_names():
    """Model key -> (brand display name, model display name), from the catalogue."""
    cat = _load(CATALOG) or {"brands": []}
    out = {}
    for b in cat["brands"]:
        for m in b["models"]:
            out[m["key"]] = (b["name"], m["name"])
    return cat, out


def _new_variants(cat):
    """Catalogue variants without colour-only duplicates."""
    out = []
    for b in cat["brands"]:
        for m in b["models"]:
            kept = []
            for v in sorted(m["variants"], key=lambda v: v["price"]):
                if v["fuel"] in ("ev", "electric"):
                    continue
                name = v["name"].strip()
                dup = any(name.lower().startswith(k["name"].lower()) and
                          any(w in name.lower()[len(k["name"]):] for w in _COLOUR_WORDS) and
                          abs(v["price"] - k["price"]) <= 0.02 * k["price"] for k in kept)
                if not dup:
                    kept.append(v)
            out += [(b["name"], m["name"], m["key"], v) for v in kept]
    return out


# First letters of a registration number -> state (road-tax tables use these keys).
RTO_STATE = {"DL": "delhi", "HR": "haryana", "UP": "uttar_pradesh", "MH": "maharashtra",
             "KA": "karnataka", "TN": "tamil_nadu", "TS": "telangana", "TG": "telangana",
             "AP": "andhra_pradesh", "KL": "kerala", "WB": "west_bengal", "GJ": "gujarat",
             "RJ": "rajasthan", "CH": "chandigarh", "PB": "punjab", "MP": "madhya_pradesh",
             "BR": "bihar", "OD": "odisha", "OR": "odisha", "UK": "uttarakhand", "HP": "himachal_pradesh",
             "JH": "jharkhand", "CG": "chhattisgarh", "GA": "goa", "AS": "assam", "JK": "jammu_kashmir"}


def reregistration_tax(rto: str, home_state: str, value: float, fuel: str, age: float) -> float:
    """Road tax paid again when a car from another state is registered where you live (approximate)."""
    rto = (rto or "").upper()
    if not rto or "BH" in rto[:4] or not home_state:
        return 0.0
    if RTO_STATE.get(rto[:2]) == home_state:
        return 0.0
    rate = _road_tax_rate(get_market().road_tax_schedule(home_state).get("slabs", []), value, fuel)
    return value * rate * max(0.0, 1 - age / 15.0)


def _series(prof, r):
    s = euac_series(prof, prof.life_years(), r)
    best = min(s)
    return s, best, s.index(best) + 1


def _row(prof, r, base):
    s, best, hold = _series(prof, r)
    spec = model_spec(prof.model)
    at = {}
    for h in HOLDS:
        k = min(h, len(s))
        at[str(h)] = {"cost": round(s[k - 1]), "years": k, "value_after": round(prof.resale_value(k))}
    return dict(base, **{
        "body": spec.get("body", ""), "seats": spec.get("seats"), "segment": prof.segment,
        "kmpl": prof.mileage_kmpl,
        "price": round(prof.starting_value()),
        "cost_best": round(best), "best_hold": hold,
        "cost_at": at,
        "life_years": prof.life_years(),
        "end_rule": prof.end_of_life_rule,
        "running_year1": round(float(prof.decision_operating_costs(1).get("total", 0))),
    })


def keep_view(current, r) -> dict:
    """What keeping the owner's car costs, year by year from today."""
    life = current.life_years()
    keep_from = [min(euac_series(current, life - s, r, start_year=s)) for s in range(life)]
    values = [current.resale_value(y) for y in range(life + 1)]
    marginal = [values[s] * (1 + r) - values[s + 1] + float(current.decision_operating_costs(s + 1).get("total", 0))
                for s in range(life)]
    series = euac_series(current, life, r)
    best = min(series)
    return {
        "sell_now": round(current.starting_value()),
        "cost_per_year": round(best),
        "best_hold": series.index(best) + 1,
        "life_years": life,
        "end_rule": current.end_of_life_rule,
        "past_end_of_life": current.past_end_of_life,
        "age_years": current.current_age_years,
        "keep_from": [round(x) for x in keep_from],          # best cost per year if you keep it from year s
        "next_year_cost": [round(x) for x in marginal],      # cost of keeping it exactly one more year, from year s
        "value_by_year": [round(v) for v in values],
    }


def _candidates(city, monthly_km, settings, r):
    """Every new and used option, costed for this owner. Cached per (city, km, assumptions)."""
    key = json.dumps([city.lower(), round(monthly_km), settings], sort_keys=True)
    if key in _cache:
        return _cache[key]
    cat, names = _catalog_names()
    year_now = date.today().year
    rows = []
    for brand, model, mkey, v in _new_variants(cat):
        prof = build_profile("car", {
            "brand": brand, "model": model, "variant": v["name"], "purchase_price": v["price"],
            "original_ex_showroom": v["price"], "fuel_type": v["fuel"], "transmission": v["trans"],
            "current_age_years": 0, "city": city, "monthly_km": monthly_km, "compute_on_road": True})
        apply(prof, settings)
        rows.append(_row(prof, r, {
            "kind": "new", "brand": brand, "model": model, "variant": v["name"], "fuel": v["fuel"],
            "trans": v["trans"], "year": year_now, "age": 0, "km": 0, "owners": 0,
            "new_price": v["price"], "on_road": True}))

    data = _load(LISTINGS) or {"listings": []}
    home_state = get_market().state_for_city(city)
    for l in data["listings"]:
        if l.get("fuel_type") in ("ev", "electric") or l.get("model") not in names:
            continue
        brand, model = names[l["model"]]
        prof = build_profile("car", {
            "brand": brand, "model": model, "variant": l.get("variant", ""),
            "purchase_price": l["asking_price"], "original_ex_showroom": l["new_ex_showroom_today"],
            "fuel_type": l["fuel_type"], "transmission": l["transmission"],
            "current_age_years": l["age_years"], "current_km": l["km_driven"],
            "num_owners": int(l.get("num_owners") or 1) + 1, "city": city, "monthly_km": monthly_km,
            "bs_norm": l.get("bs_norm", "BS6")})
        apply(prof, settings)
        if prof.past_end_of_life or prof.end_of_life_age() - prof.current_age_years < MIN_LIFE:
            continue
        # Anchor this car's value curve to its own asking price.
        model_ask = prof.resale_value(0) / prof._sale_factor()
        ratio = l["asking_price"] / model_ask if model_ask > 0 else 0
        if not ANCHOR[0] <= ratio <= ANCHOR[1]:
            continue
        prof.resale_mult *= ratio  # applied when values are read, so no recalculation
        rereg = reregistration_tax(l.get("rto", ""), home_state, l["asking_price"], l["fuel_type"], l["age_years"])
        prof.buy_price = l["asking_price"] + TRANSFER_COST + rereg
        rows.append(_row(prof, r, {
            "kind": "used", "brand": brand, "model": model, "variant": l.get("variant", ""),
            "fuel": l["fuel_type"], "trans": l["transmission"], "year": l["year"],
            "age": l["age_years"], "km": l["km_driven"], "owners": int(l.get("num_owners") or 1),
            "listed_in": l.get("city", ""), "rto": l.get("rto", ""), "url": l.get("url", ""),
            "source": l.get("source", ""), "asking": l["asking_price"], "rereg_tax": round(rereg),
            "new_price": l["new_ex_showroom_today"], "on_road": False}))
    out = (rows, {"catalog": cat.get("as_of"), "listings": data.get("as_of"),
                  "n_new": sum(1 for x in rows if x["kind"] == "new"),
                  "n_used": sum(1 for x in rows if x["kind"] == "used")})
    if len(_cache) > 4:
        _cache.clear()
    _cache[key] = out
    return out


def find_alternatives(data: dict, settings=None) -> dict:
    """
    `data`: the owner's car as stored fields (brand, model, fuel_type, current_age_years, city, ...).
    Returns the cost of keeping it and every option within +SPAN of that cost per year.
    """
    s = clean(settings)
    r = s["discount_rate"]
    current = build_profile("car", data)
    if not current.is_owned:
        raise ValueError("Alternatives are for a car you own (age above 0).")
    apply(current, s)
    keep = keep_view(current, r)
    rows, meta = _candidates(current.city, current.monthly_km, s, r)
    limit = keep["cost_per_year"] * (1 + SPAN)
    floor = keep["cost_per_year"] * FLOOR
    sell = keep["sell_now"]
    picked = []
    for row in rows:
        costs = [row["cost_best"]] + [a["cost"] for a in row["cost_at"].values()]
        if min(costs) <= limit and max(costs) >= floor:
            picked.append(dict(row, cash_needed=round(row["price"] - sell)))
    return {
        "keep": keep,
        "car": {"brand": current.brand, "model": current.model, "variant": current.variant,
                "fuel": current.fuel_type, "trans": current.transmission, "city": current.city,
                "monthly_km": current.monthly_km, "seats": model_spec(current.model).get("seats", 5),
                "body": model_spec(current.model).get("body", ""),
                "year": int(_year_now() - current.current_age_years),
                "new_price": round(current.original_ex_showroom or 0)},
        "holds": list(HOLDS),
        "span": SPAN,
        "floor": FLOOR,
        "transfer_cost": TRANSFER_COST,
        "candidates": picked,
        "sources": meta,
        "assumptions": s,
    }
