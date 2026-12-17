"""Market calibration and the real-listing backtest."""

import json
import os

from devices.car import depreciation as dep
from devices.car.profile import CarDeviceProfile
from validation import backtest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_fixture_has_real_sourced_listings():
    data = backtest.load()
    assert data["n"] >= 50
    for l in data["listings"]:
        assert l["source"] in ("spinny", "cars24")
        assert l["url"].startswith("https://www.")
        assert l["new_price_source"].startswith("https://www.carwale.com/")
        assert l["asking_price"] > 0 and l["original_ex_showroom"] > 0


def test_calibration_beats_raw_model_on_holdout():
    res = backtest.run(write=False)
    before, after = res["before"]["overall"], res["after"]["overall"]
    assert after["mape"] < before["mape"]
    assert after["within_20"] > before["within_20"]
    assert abs(after["bias"]) < abs(before["bias"])


def test_calibration_file_matches_code():
    with open(os.path.join(ROOT, "validation", "calibration.json")) as f:
        cal = json.load(f)
    lo, hi = cal["resale_band"]["low"], cal["resale_band"]["high"]
    assert 0 < lo < 1 < hi
    assert dep.market_factor(0, "Hyundai") == 1.0   # a new car is worth its price


def test_brand_aliases_share_tier_and_overrides():
    assert dep.get_brand_tier("Maruti Suzuki") == dep.get_brand_tier("Maruti") == "excellent"
    assert dep.model_override_factor("Maruti Suzuki", "Swift") == dep.model_override_factor("Maruti", "Swift") > 1


def test_resale_never_rises_with_age():
    for brand, model, fuel, city in (("Hyundai", "Creta", "petrol", "delhi"),
                                     ("Toyota", "Innova Crysta", "diesel", "delhi"),
                                     ("Skoda", "Kushaq", "petrol", "mumbai")):
        values = [r["resale_value"] for r in dep.resale_value_over_years(
            1500000, brand, model, fuel, registration_city=city, max_years=15)]
        assert all(b <= a for a, b in zip(values, values[1:]))


def test_owner_gets_less_than_dealer_price():
    car = CarDeviceProfile(1200000, "Hyundai", "Creta", city="delhi", current_age_years=3)
    owner = car.resale_value(0)
    dealer = car._resale_cache[0]["resale_value"]
    assert round(owner) == round(dealer * (1 - CarDeviceProfile.SELL_DISCOUNT))
    car.sell_discount = 0.0
    assert car.resale_value(0) > owner
