"""Switch plan: buy, sell, buy again over a horizon."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dashboard"))

from devices.assumptions import apply, clean  # noqa: E402
from devices.base import euac_series  # noqa: E402
from devices.car.insurance import insurance_cost_over_years  # noqa: E402
from devices.factory import build_profile  # noqa: E402
from devices.journey import switch_plan  # noqa: E402

CRETA_NEW = dict(brand="Hyundai", model="Creta", variant="SX 1.5 Petrol", fuel_type="petrol",
                 transmission="manual", purchase_price=1500000, original_ex_showroom=1500000,
                 current_age_years=0, city="bangalore", monthly_km=1000, compute_on_road=True)
COMPASS = dict(brand="Jeep", model="Compass", purchase_price=2300000, current_age_years=4.6,
               fuel_type="diesel", city="Noida", monthly_km=800, current_km=45000, num_owners=2,
               transmission="automatic", original_ex_showroom=3070000)


def _plans(r):
    return {p["id"]: p for p in r["plans"]}


def test_keeping_one_new_car_matches_the_engine():
    r = switch_plan(CRETA_NEW)
    base = _plans(r)[r["base_id"]]
    assert r["base_id"] == "k0-n10" and base["cars"] == 1
    prof = apply(build_profile("car", CRETA_NEW), clean(None))
    assert abs(base["cost_per_year"] - euac_series(prof, 10)[9]) <= 1


def test_keeping_an_owned_car_matches_the_engine():
    owned = dict(CRETA_NEW, current_age_years=3, current_km=36000, compute_on_road=False)
    r = switch_plan(owned)
    keep = _plans(r)["k10-0-0"]
    prof = apply(build_profile("car", owned), clean(None))
    prof.ncb_years = 3      # the owner's no-claim bonus, as the plan assumes
    assert abs(keep["cost_per_year"] - euac_series(prof, 10)[9]) <= 1


def test_no_claim_bonus_moves_to_the_next_car():
    fresh = insurance_cost_over_years(1500000, 1500, "delhi", start_claim_free=0)[0]["total_premium"]
    carried = insurance_cost_over_years(1500000, 1500, "delhi", start_claim_free=4)[0]["total_premium"]
    assert carried < fresh


def test_plans_respect_age_limits_and_the_horizon():
    r = switch_plan(COMPASS, horizon=12)
    assert r["horizon"] == 12 and r["owned"]
    assert r["base_id"] == "k5-n7"          # keep the Compass to the NCR limit, then one new one
    for p in r["plans"]:
        assert p["legs"][0]["from"] == 0 and p["legs"][-1]["to"] == 12
        for a, b in zip(p["legs"], p["legs"][1:]):
            assert a["to"] == b["from"]
        for leg in p["legs"]:
            assert leg["age_to"] <= 10.0 + 0.05   # NCR diesel: 10 years
        assert len(p["cumulative"]) == 13
        assert p["cumulative"][0] == 0 or p["legs"][0]["kind"] != "yours"


def test_switching_to_new_every_few_years_costs_more_than_nearly_new():
    r = switch_plan(CRETA_NEW)
    P = _plans(r)
    assert P["k0-n5"]["vs_base"] > P["k0-u1-5"]["vs_base"]   # on-road charges paid again each time
    assert r["newest_id"] and P[r["newest_id"]]["vs_base"] <= r["band"]
    assert P[r["newest_id"]]["average_age"] < P[r["base_id"]]["average_age"]
    assert r["car"]["on_road_extra"] > 0
    lo, hi = P["k0-n5"]["vs_base_range"]
    assert lo <= P["k0-n5"]["vs_base"] <= hi


def test_unknown_horizon_falls_back_to_ten_years():
    assert switch_plan(CRETA_NEW, horizon=7)["horizon"] == 10


def test_switch_plan_endpoint():
    import app as appmod
    c = appmod.app.test_client()
    ok = c.post("/api/device/switch-plan", json=dict(COMPASS, horizon=8))
    assert ok.status_code == 200 and ok.get_json()["horizon"] == 8
    bad = c.post("/api/device/switch-plan", json={"device_type": "phone", "brand": "Apple"})
    assert bad.status_code == 400
