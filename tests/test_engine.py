"""The generic cost engine: EUAC maths, horizon independence, sunk cost."""

import pytest

from devices.base import (
    DeviceProfile, _capital_recovery_factor, _present_value, calculate_device_tco, euac_series,
)
from devices.car.profile import CarDeviceProfile


class FlatDevice(DeviceProfile):
    """Loses a fixed amount per year, fixed running cost: easy to check by hand."""
    device_type = "test"
    max_life_years = 10

    def __init__(self, price=1000.0, loss=100.0, running=50.0, age=0.0):
        super().__init__(price, "Test", "Flat", age)
        self.loss, self.running = loss, running

    def resale_value(self, year):
        return max(self.purchase_price - self.loss * (self.current_age_years + year), 0)

    def annual_operating_costs(self, year):
        return {"running": self.running, "total": self.running}


def creta(age=2.0, km=0.0, **kw):
    return CarDeviceProfile(1200000, "Hyundai", "Creta", fuel_type="petrol",
                            monthly_km=1200, city="delhi", current_age_years=age,
                            current_km=km, **kw)


def test_euac_matches_hand_calculation():
    d = FlatDevice()
    r = 0.035
    euac = euac_series(d, 3, r)[2]
    pv_ops = sum(_present_value(50, r, k) for k in (1, 2, 3))
    expected = (1000 - _present_value(700, r, 3) + pv_ops) * _capital_recovery_factor(r, 3)
    assert euac == pytest.approx(expected)


def test_zero_discount_rate_is_simple_average():
    d = FlatDevice()
    # 3 years: lose 300, pay 150 -> 150/yr
    assert euac_series(d, 3, 0.0)[2] == pytest.approx(150.0)


@pytest.mark.parametrize("age", [0, 2, 5])
def test_best_year_does_not_depend_on_chosen_horizon(age):
    answers = {calculate_device_tco(creta(age), h)["optimal_hold_year"] for h in (1, 3, 7, 15)}
    assert len(answers) == 1, answers


def test_best_year_searches_whole_life_and_reports_limit():
    r = calculate_device_tco(creta(2, segment="compact_suv"), holding_years=3)  # pinned: tests the search, not the data
    assert r["analysis_years"] >= 13
    assert r["optimal_hold_year"] > 3
    assert r["optimal_at_limit"] is False
    assert r["holding_years"] == 3
    assert len(r["year_by_year"]) == r["analysis_years"]


def test_best_year_never_past_end_of_life():
    # NCR diesel: 10-year ban. A 6-year-old car has 4 years left.
    car = CarDeviceProfile(1000000, "Maruti", "Brezza", fuel_type="diesel",
                           city="delhi", current_age_years=6)
    r = calculate_device_tco(car, holding_years=10)
    assert car.life_years() == 4
    assert r["optimal_hold_year"] <= 4


def test_owned_device_starts_from_market_value_not_purchase_price():
    car = creta(2)
    r = calculate_device_tco(car, 5)
    assert r["device"]["starting_value"] == r["device"]["market_value_now"]
    assert r["device"]["starting_value"] < car.purchase_price
    assert r["summary"]["already_lost"] == car.purchase_price - r["device"]["market_value_now"]
    # Year 1 depreciation is from today's value, not the original price.
    y1 = r["year_by_year"][0]
    assert abs(y1["depreciation_loss"] - (r["device"]["market_value_now"] - y1["resale_value"])) <= 1


def test_new_device_starts_from_purchase_price():
    r = calculate_device_tco(creta(0), 5)
    assert r["device"]["starting_value"] == 1200000
    assert r["summary"]["already_lost"] == 0


def test_fuel_inflation_shows_in_cash_but_not_in_decision():
    car = creta(2)
    cash = [car.annual_operating_costs(y)["fuel"] for y in (1, 5)]
    today = [car.decision_operating_costs(y)["fuel"] for y in (1, 5)]
    assert cash[1] > cash[0] * 1.2     # 7%/yr inflation in the cash view
    assert today[1] < today[0] * 1.05  # flat (only slight mileage wear) for decisions


def test_sweet_spot_band_contains_best_year():
    r = calculate_device_tco(creta(2), 7)
    b = r["optimal_hold_year_band"]
    assert b["low"] <= r["optimal_hold_year"] <= b["high"]


def test_ranges_bracket_expected_values():
    r = calculate_device_tco(creta(2), 7)
    for row in r["year_by_year"]:
        assert row["euac_band"]["low"] <= row["euac"] <= row["euac_band"]["high"]
        assert row["resale_value_band"]["low"] <= row["resale_value"] <= row["resale_value_band"]["high"]
