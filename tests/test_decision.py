"""Keep-or-replace decisions."""

from devices.car.profile import CarDeviceProfile
from devices.decision import keep_or_replace
from devices.phone.profile import PhoneDeviceProfile


def test_ncr_diesel_is_never_kept_past_its_limit():
    """The 10-year NCR diesel limit caps the plan, whatever the verdict."""
    for age in (6, 8, 9.5):
        car = CarDeviceProfile(900000, "Maruti", "Swift", fuel_type="diesel", city="delhi",
                               current_age_years=age)
        d = keep_or_replace(car)
        assert d["life_years"] <= 10 - age + 1
        assert d["sell_in_years"] is None or d["sell_in_years"] <= d["life_years"]


def test_past_end_of_life_is_always_replace():
    car = CarDeviceProfile(900000, "Maruti", "Swift", fuel_type="diesel", city="delhi",
                           current_age_years=11)
    d = keep_or_replace(car)
    assert (d["verdict"], d["reason"]) == ("replace_now", "end_of_life")
    phone = PhoneDeviceProfile(15000, "Samsung", "Galaxy A15", current_age_years=5)
    assert keep_or_replace(phone)["reason"] == "end_of_life"


def test_young_car_is_worth_keeping():
    car = CarDeviceProfile(1200000, "Hyundai", "Creta", city="delhi", current_age_years=2)
    d = keep_or_replace(car)
    assert d["verdict"] == "keep"
    assert d["current_cost_per_year"] < d["replacement_cost_per_year"]
    assert d["replacement"]["is_default"] is True


def test_sell_in_years_is_within_life():
    car = CarDeviceProfile(1000000, "Hyundai", "Creta", fuel_type="petrol", city="delhi",
                           current_age_years=8)
    d = keep_or_replace(car)
    assert d["sell_in_years"] is not None
    assert 0 < d["sell_in_years"] < d["life_years"]


def test_cheaper_replacement_wins():
    """Switching to a much cheaper car makes replacing worthwhile."""
    current = CarDeviceProfile(3000000, "Toyota", "Fortuner", fuel_type="diesel",
                               city="mumbai", current_age_years=6, monthly_km=2000)
    cheap = CarDeviceProfile(600000, "Maruti", "Swift", fuel_type="petrol", city="mumbai",
                             current_age_years=0, monthly_km=2000, mileage_kmpl=22)
    assert keep_or_replace(current, cheap)["verdict"] == "replace_now"


def test_iphone_sold_before_updates_end():
    p = PhoneDeviceProfile(80000, "Apple", "iPhone 15", current_age_years=3)
    d = keep_or_replace(p)
    assert d["verdict"] == "keep"
    assert d["sell_in_years"] is not None and d["sell_in_years"] < d["life_years"] + 1
