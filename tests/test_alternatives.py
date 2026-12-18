"""Same money, different car: the alternatives finder."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "dashboard"))

from devices.alternatives import find_alternatives, reregistration_tax  # noqa: E402

COMPASS = dict(brand="Jeep", model="Compass", purchase_price=2300000, current_age_years=4.6,
               fuel_type="diesel", city="Noida", monthly_km=800, current_km=45000, num_owners=2,
               transmission="automatic", original_ex_showroom=3070000)


def _result():
    return find_alternatives(COMPASS)


def test_keep_side_matches_decision_engine():
    from devices.factory import build_profile
    from devices.decision import keep_or_replace
    r = _result()
    d = keep_or_replace(build_profile("car", COMPASS))
    assert r["keep"]["cost_per_year"] == d["current_cost_per_year"]
    assert r["keep"]["life_years"] == 5                    # NCR diesel: 10 years from 2022
    assert len(r["keep"]["keep_from"]) == r["keep"]["life_years"]
    assert len(r["keep"]["value_by_year"]) == r["keep"]["life_years"] + 1


def test_candidates_are_within_the_returned_band_and_costed_for_this_owner():
    r = _result()
    keep = r["keep"]["cost_per_year"]
    assert r["candidates"], "expected options for a ₹30L SUV"
    kinds = {c["kind"] for c in r["candidates"]}
    assert kinds == {"new", "used"}
    for c in r["candidates"]:
        costs = [c["cost_best"]] + [a["cost"] for a in c["cost_at"].values()]
        assert min(costs) <= keep * (1 + r["span"]) and max(costs) >= keep * r["floor"]
        assert c["cash_needed"] == c["price"] - r["keep"]["sell_now"]
        assert c["fuel"] not in ("ev", "electric")
        # Driven in Noida: NCR limits apply to every option.
        if c["fuel"] == "diesel":
            assert c["life_years"] <= 10
        else:
            assert c["life_years"] <= 15


def test_used_cars_from_another_state_pay_road_tax_again():
    assert reregistration_tax("UP16", "uttar_pradesh", 1_000_000, "petrol", 2) == 0
    assert reregistration_tax("23BH1234", "uttar_pradesh", 1_000_000, "petrol", 2) == 0
    t = reregistration_tax("KA03", "uttar_pradesh", 1_000_000, "petrol", 3)
    assert 0 < t < 1_000_000 * 0.15
    assert reregistration_tax("KA03", "uttar_pradesh", 1_000_000, "petrol", 16) == 0
    r = _result()
    for c in r["candidates"]:
        if c["kind"] == "used":
            assert c["price"] == c["asking"] + r["transfer_cost"] + c["rereg_tax"]


def test_new_car_cannot_earn_money():
    r = _result()
    assert all(c["cost_best"] > 0 for c in r["candidates"])


def test_hybrid_follows_the_petrol_limit_in_ncr():
    from devices.car.scrappage import end_of_life
    assert end_of_life("hybrid", "noida")[0] == 15


def test_api_endpoint(monkeypatch):
    import app as webapp
    c = webapp.app.test_client()
    res = c.post("/api/device/alternatives", json=dict(COMPASS, device_type="car"))
    assert res.status_code == 200
    body = res.get_json()
    assert body["candidates"] and body["keep"]["sell_now"] > 0
    bad = c.post("/api/device/alternatives", json=dict(COMPASS, current_age_years=0))
    assert bad.status_code == 400
    phone = c.post("/api/device/alternatives", json={"device_type": "phone"})
    assert phone.status_code == 400
