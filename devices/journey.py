"""
Switch plan: can you keep driving a newer car for about the same money?

Over a horizon (default 10 years) every "buy, sell, buy again" rhythm is
costed in today's rupees:

  * new every k years (k = 1 .. the car's road life): buy the same car new,
    sell it after k years, buy the next one;
  * nearly new every k years: buy the same car u years old (u = 1..3) from a
    dealer at the asking price, sell it k years later, repeat;
  * for a car you already own, each plan can first keep yours for s more years.

A plan's cost per year = present value of everything you pay (prices, fuel,
insurance, servicing) minus everything you get back (each sale, and what the
car you hold at the end is worth), spread evenly over the horizon (EUAC at the
same real discount rate as the rest of the app). Every plan uses the same
horizon and ends holding a car, so they compare like for like.

Why it's not obviously more expensive to switch often: a car loses most value
early, but it is also cheapest to run early (under warranty, low repair bills,
insurance falls with age only slowly). The cost-per-year curve is flat around
its bottom, so several rhythms land within a few percent of each other.

What the model includes at each switch: on-road charges again (road tax,
registration, first-year insurance, which is why new-car switching costs
more); the dealer's margin when buying used (asking price) against the owner's
sale price; RC transfer for used cars; the no-claim bonus moving with you to
the next car. Not included: haggling, accessories you move over, price rises
of new cars above inflation (prices stay in today's rupees).
"""

from .assumptions import apply, clean, scenario
from .base import _capital_recovery_factor, _present_value
from .car.insurance import calculate_annual_insurance
from .car.specs import model_spec
from .factory import build_profile

HORIZONS = (5, 8, 10, 12, 15)
DEFAULT_HORIZON = 10
USED_AGES = (1, 2, 3)     # "nearly new" plans buy the same car this many years old
TRANSFER_COST = 5000      # RC transfer and paperwork when buying used (same as alternatives)
BAND = 0.05               # "about the same money": within this fraction of the base plan


class _Cars:
    """Profiles for one scenario: your car, and the repeat car new or u years old, by no-claim years."""

    def __init__(self, data, settings, owned, all_in_price):
        self.data, self.s, self.owned, self.all_in = data, settings, owned, all_in_price
        self._cache = {}
        self.ncb0 = min(5, int(float(data.get("current_age_years") or 0))) if owned else 0
        cur = build_profile("car", data)
        apply(cur, settings)
        cur.ncb_years = self.ncb0
        self.current = cur
        ex = float(data.get("original_ex_showroom") or 0) or float(data.get("purchase_price") or 0)
        self.ex = ex
        self.template = dict(data, current_age_years=0, current_km=0, num_owners=1, bs_norm="BS6",
                             original_ex_showroom=ex, purchase_price=ex,
                             compute_on_road=not all_in_price)

    def car(self, age, ncb):
        """The repeat car bought at `age` (0 = new) by an owner with `ncb` claim-free years."""
        key = (age, ncb)
        if key in self._cache:
            return self._cache[key]
        if age == 0:
            p = build_profile("car", self.template)
        else:
            km = float(self.data.get("monthly_km") or 1000) * 12 * age
            p = build_profile("car", dict(self.template, current_age_years=age, current_km=km,
                                          num_owners=2, compute_on_road=False))
        apply(p, self.s)
        p.ncb_years = ncb
        if age == 0:
            price = p.purchase_price
            if p.on_road_breakdown and ncb:
                # The on-road price includes first-year insurance; with your no-claim bonus it's lower.
                ins = calculate_annual_insurance(p.original_ex_showroom, 0, p.engine_cc, p.city,
                                                 p.fuel_type, claim_free_years=ncb, addons=p.insurance_addons)
                price += ins["total_premium"] - p.on_road_breakdown["insurance_first_year"]
        else:
            # Dealer asking price (the owner's sale value grossed up by the dealer margin) + paperwork.
            price = p.resale_value(0) / max(0.01, 1 - p.sell_discount) + TRANSFER_COST
        p.journey_price = price
        self._cache[key] = p
        return p


def _leg(prof, t0, k, price, label, kind, r):
    """One car held from year t0 for k years. Returns the leg and its present-value cost."""
    ops = [float(prof.decision_operating_costs(j).get("total", 0)) for j in range(1, k + 1)]
    values = [prof.resale_value(j) for j in range(k + 1)]
    pv = _present_value(price, r, t0) - _present_value(values[k], r, t0 + k)
    pv += sum(_present_value(o, r, t0 + j) for j, o in enumerate(ops, 1))
    return {
        "car": label, "kind": kind, "from": t0, "to": t0 + k,
        "age_from": round(prof.current_age_years, 1), "age_to": round(prof.current_age_years + k, 1),
        "buy": round(price), "sell": round(values[k]), "running": [round(o) for o in ops],
        "values": [round(v) for v in values],
    }, pv


def _plan(cars, H, s, k, age, r):
    """Keep yours s years (owned only), then the repeat car bought at `age` every k years until H."""
    legs, pv, t = [], 0.0, 0
    if cars.owned and s > 0:
        cur = cars.current
        leg, v = _leg(cur, 0, s, cur.resale_value(0), "yours", "yours", r)
        legs.append(leg)
        pv += v
        t = s
    n = 0
    while t < H:
        kk = min(k, H - t)
        p = cars.car(age, min(5, cars.ncb0 + t))
        n += 1
        leg, v = _leg(p, t, kk, p.journey_price, "new" if age == 0 else f"{age} yr old",
                      "new" if age == 0 else "used", r)
        legs.append(leg)
        pv += v
        t += kk
    for a, b in zip(legs, legs[1:]):
        b["topup"] = b["buy"] - a["sell"]   # cash to add at the switch, after selling the last car
    if legs and cars.owned and legs[0]["kind"] != "yours":
        legs[0]["topup"] = legs[0]["buy"] - round(cars.current.resale_value(0))
    return legs, pv * _capital_recovery_factor(r, H), n


def _cumulative(legs, H):
    """Net cost so far at the end of each year (cash out minus what the car you hold is worth), today's rupees."""
    out, spent = [], 0.0
    by_start = {leg["from"]: leg for leg in legs}
    held = None
    for y in range(H + 1):
        if held is not None and y > held["from"]:
            spent += held["running"][y - held["from"] - 1]   # the year just ended
        if y in by_start:
            if held is not None:
                spent -= held["sell"]
            held = by_start[y]
            spent += held["buy"]
        out.append(round(spent - held["values"][y - held["from"]]))
    return out


def _plans_for(cars, H, r):
    """Every rhythm for one scenario: {id: (legs, cost_per_year, new_cars)}."""
    out = {}
    starts = range(0, min(cars.current.life_years(), H) + 1) if cars.owned else [0]
    if cars.owned and cars.current.past_end_of_life:
        starts = [0]
    new_life = int(cars.car(0, 0).end_of_life_age())

    def even(left, k):
        # The last car is kept at least half the rhythm (else "every 9 years in a 10-year plan").
        rest = left % k
        return rest == 0 or rest * 2 >= k or k == min(left, new_life)
    for s in starts:
        left = H - s
        if left <= 0:
            if s == H:
                out[f"k{s}-0-0"] = _plan(cars, H, s, 1, 0, r)
            continue
        for k in range(1, min(left, new_life) + 1):
            if even(left, k):
                out[f"k{s}-n{k}"] = _plan(cars, H, s, k, 0, r)
        for u in USED_AGES:
            for k in range(1, min(left, new_life - u) + 1):
                if even(left, k):
                    out[f"k{s}-u{u}-{k}"] = _plan(cars, H, s, k, u, r)
    return out


def _describe(pid):
    """id -> (start s, kind, every k, age bought)."""
    parts = pid.split("-")
    s = int(parts[0][1:])
    if parts[1].startswith("n"):
        return s, "new", int(parts[1][1:]), 0
    if parts[1].startswith("u"):
        return s, "used", int(parts[2]), int(parts[1][1:])
    return s, "keep", 0, 0


def switch_plan(data: dict, settings=None, horizon: int = DEFAULT_HORIZON) -> dict:
    """
    `data`: a car's stored fields (new: current_age_years 0; owned: above 0).
    Returns every plan with its cost per year (good / likely / bad), the base
    plan (keep each car as long as its road life allows), the cheapest plan,
    the plan with the newest car on average within BAND of the base, and the
    cheapest brand-new rhythm that switches more often than the base.
    """
    s0 = clean(settings)
    r = s0["discount_rate"]
    H = int(horizon) if int(horizon or 0) in HORIZONS else DEFAULT_HORIZON
    owned = float(data.get("current_age_years") or 0) > 0
    # A new car typed in without "work out on-road price" is taken as the all-in price you pay.
    all_in = not owned and not data.get("compute_on_road")
    cases = {w: _Cars(data, scenario(s0, w), owned, all_in) for w in ("good", "likely", "bad")}
    likely = cases["likely"]
    plans = {w: _plans_for(c, H, r) for w, c in cases.items()}

    cur = likely.current
    new_car = likely.car(0, 0)
    life_new = int(new_car.end_of_life_age())
    # Base plan: keep every car as long as it may be driven (within the horizon).
    if owned and not cur.past_end_of_life:
        s_base = min(cur.life_years(), H)
        left = H - s_base
        base_id = f"k{s_base}-n{min(left, life_new)}" if left > 0 else f"k{H}-0-0"
    else:
        base_id = f"k0-n{min(H, life_new)}"
    base = {w: plans[w][base_id][1] for w in plans}

    rows = []
    for pid, (legs, cost, n) in plans["likely"].items():
        s, kind, k, age = _describe(pid)
        good, bad = plans["good"][pid][1], plans["bad"][pid][1]
        vs = {w: (plans[w][pid][1] - base[w]) / abs(base[w]) if base[w] else 0.0 for w in plans}
        rows.append({
            "id": pid, "start": s, "kind": kind, "every": k, "age_bought": age, "cars": n,
            "cost_per_year": round(cost), "per_month": round(cost / 12),
            "range": {"good": round(good), "bad": round(bad)},
            "vs_base": round(vs["likely"], 4),
            "vs_base_range": [round(min(vs.values()), 4), round(max(vs.values()), 4)],
            "within_all": all(v <= BAND for v in vs.values()),
            "legs": legs, "cumulative": _cumulative(legs, H),
            "cash_out": round(sum(l["buy"] for l in legs if l["kind"] != "yours") -
                              sum(l["sell"] for l in legs[:-1])),
            "average_age": round(sum((l["age_from"] + l["age_to"]) / 2 * (l["to"] - l["from"]) for l in legs) / H, 1),
        })
    rows.sort(key=lambda x: x["cost_per_year"])
    cheapest = rows[0]["id"]
    # Newest car for about the base plan's money: lowest average car age within BAND (likely case).
    within = [x for x in rows if x["vs_base"] <= BAND and x["id"] != base_id]
    newest = min(within, key=lambda x: (x["average_age"], x["cost_per_year"]))["id"] if within else None
    # The cheapest brand-new rhythm that switches more often than the base plan (often well above it:
    # each new car pays road tax, registration and first-year insurance again).
    base_cars = next(x["cars"] for x in rows if x["id"] == base_id)
    more_new = [x for x in rows if x["kind"] == "new" and x["cars"] > base_cars]
    best_new = min(more_new, key=lambda x: x["cost_per_year"])["id"] if more_new else None

    spec = model_spec(cur.model)
    return {
        "horizon": H,
        "horizons": list(HORIZONS),
        "band": BAND,
        "owned": owned,
        "car": {"brand": cur.brand, "model": cur.model, "variant": cur.variant, "fuel": cur.fuel_type,
                "trans": cur.transmission, "city": cur.city, "monthly_km": cur.monthly_km,
                "age": round(cur.current_age_years, 1), "life_years": cur.life_years() if owned else life_new,
                "end_rule": cur.end_of_life_rule, "body": spec.get("body", ""),
                "sell_now": round(cur.resale_value(0)) if owned else None,
                "new_price": round(new_car.journey_price), "new_life": life_new,
                "ex_showroom": round(new_car.original_ex_showroom),
                # paid again with every new car: road tax, registration, first-year insurance...
                "on_road_extra": round(new_car.journey_price - new_car.original_ex_showroom) if not all_in else 0,
                "first_year_loss": round(new_car.journey_price - new_car.resale_value(1)),
                "all_in_price": all_in},
        "starts": sorted({x["start"] for x in rows}),
        "base_id": base_id,
        "cheapest_id": cheapest,
        "newest_id": newest,
        "best_new_id": best_new,
        "plans": rows,
        "assumptions": s0,
        "used_ages": list(USED_AGES),
        "transfer_cost": TRANSFER_COST,
    }
