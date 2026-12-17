"""Adjustable assumptions, good/likely/bad ranges and the budget planner."""

from devices import assumptions as A
from devices.factory import build_profile
from devices.base import calculate_device_tco

CRETA = {"brand": "Hyundai", "model": "Creta", "purchase_price": 1200000, "fuel_type": "petrol",
         "city": "delhi", "monthly_km": 1000, "compute_on_road": True}


def test_defaults_reproduce_the_plain_model():
    plain = calculate_device_tco(build_profile("car", CRETA), 5)
    tuned = calculate_device_tco(A.apply(build_profile("car", CRETA), A.defaults()), 5)
    assert plain["euac"] == tuned["euac"]


def test_range_is_ordered_good_likely_bad():
    r = A.plan_range("car", CRETA, None, 7)["scenarios"]
    for key in ("total_cost", "per_month", "per_km", "cost_per_year"):
        assert r["good"][key] < r["likely"][key] < r["bad"][key], key
    assert r["good"]["resale_at_end"] > r["likely"]["resale_at_end"] > r["bad"]["resale_at_end"]
    assert r["good"]["upfront"] == r["likely"]["upfront"]      # the price you pay is known


def test_each_assumption_moves_costs_the_right_way():
    base = A.plan_range("car", CRETA, None, 5)["scenarios"]["likely"]["total_cost"]
    worse = [{"maintenance": 1.5}, {"insurance": 1.4}, {"fuel_inflation": 0.12}, {"resale": 0.8}]
    for s in worse:
        assert A.plan_range("car", CRETA, s, 5)["scenarios"]["likely"]["total_cost"] > base, s


def test_settings_are_clamped_and_junk_ignored():
    s = A.clean({"maintenance": 99, "resale": "abc", "bogus": 1})
    assert s["maintenance"] == 2.0 and s["resale"] == 1.0 and "bogus" not in s


def test_ev_running_cost_uses_electricity_not_petrol():
    ev = build_profile("car", {**CRETA, "fuel_type": "ev"})
    petrol = build_profile("car", CRETA)
    fuel_ev = ev.annual_operating_costs(1)["fuel"]
    assert fuel_ev < petrol.annual_operating_costs(1)["fuel"] / 3
    assert 0.8 < fuel_ev / 12000 < 2.5          # ₹ per km for an EV charged mostly at home


def test_budget_sweep_costs_rise_with_price_and_budget_fits():
    b = A.budget_sweep("petrol", "delhi", 1000, 7, "good", monthly_budget=30000)
    likely = [r["likely"]["per_month"] for r in b["rows"]]
    assert likely == sorted(likely)
    fits = b["budget"]["fits"]
    assert fits["bad"]["on_road"] < fits["likely"]["on_road"] < fits["good"]["on_road"]
    # the affordable car really costs about the budget per month
    assert 25000 < A.budget_sweep("petrol", "delhi", 1000, 7, "good")["rows"][9]["likely"]["per_month"] < 35000


def test_budget_too_small_fits_nothing():
    b = A.budget_sweep("petrol", "delhi", 1000, 7, "good", monthly_budget=2000)
    assert b["budget"]["fits"]["likely"]["on_road"] is None


def test_api(client):
    spec = client.get("/api/assumptions").get_json()
    assert {a["key"] for a in spec["assumptions"]} >= {"resale", "maintenance", "fuel_inflation"}
    r = client.post("/api/plan/range", json={**CRETA, "device_type": "car", "holding_years": 5,
                                             "assumptions": {"maintenance": 1.2}})
    assert r.status_code == 200 and r.get_json()["settings"]["maintenance"] == 1.2
    assert client.post("/api/plan/range", json={**CRETA, "purchase_price": 0}).status_code == 400
    b = client.post("/api/plan/budget", json={"fuel_type": "diesel", "monthly_budget": 25000, "years": 6})
    assert b.status_code == 200 and b.get_json()["budget"]["fits"]["likely"]["on_road"]
    assert client.post("/api/plan/budget", json={"fuel_type": "steam"}).status_code == 400
    t = client.post("/api/device/tco", json={**CRETA, "device_type": "car", "current_age_years": 3,
                                             "with_range": True, "assumptions": {"resale": 0.9}}).get_json()
    assert t["assumptions"]["resale"] == 0.9 and "range" in t and t["decision"]
