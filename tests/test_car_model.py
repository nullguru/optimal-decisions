"""Car-specific inputs: odometer default, end of life, replacement."""

from devices.car.depreciation import BRAND_TIERS, estimate_odometer
from devices.car.profile import CarDeviceProfile
from devices.car.scrappage import end_of_life, scrappage_outlook


def test_missing_odometer_is_estimated_not_zero():
    km, estimated = estimate_odometer(2, 0, 14400)
    assert (km, estimated) == (28800, True)
    assert estimate_odometer(2, 30000, 14400) == (30000, False)
    assert estimate_odometer(0, 0, 14400) == (0, False)


def test_missing_odometer_no_longer_inflates_value():
    blank = CarDeviceProfile(1200000, "Hyundai", "Creta", monthly_km=1000, current_age_years=3)
    typical = CarDeviceProfile(1200000, "Hyundai", "Creta", monthly_km=1000, current_age_years=3,
                               current_km=36000)
    assert blank.km_estimated is True
    assert blank.resale_value(0) == typical.resale_value(0)


def test_end_of_life_rules():
    assert end_of_life("diesel", "delhi")[0] == 10
    assert end_of_life("petrol", "gurugram")[0] == 15
    assert end_of_life("cng", "noida")[0] == 15
    assert end_of_life("petrol", "bangalore")[0] == 20
    assert end_of_life("ev", "delhi")[0] == 20


def test_life_years_counts_down_to_ban():
    car = CarDeviceProfile(1000000, "Tata", "Nexon", fuel_type="diesel", city="delhi",
                           current_age_years=7)
    assert car.life_years() == 3
    assert not car.past_end_of_life
    old = CarDeviceProfile(1000000, "Tata", "Nexon", fuel_type="diesel", city="delhi",
                           current_age_years=11)
    assert old.past_end_of_life


def test_default_replacement_is_same_model_new_on_road():
    car = CarDeviceProfile(1000000, "Tata", "Nexon", city="mumbai", current_age_years=4)
    new = car.default_replacement()
    assert (new.brand, new.model, new.current_age_years) == ("Tata", "Nexon", 0.0)
    assert new.purchase_price > 1000000  # on-road adds road tax, registration, insurance
    assert new.on_road_breakdown is not None


def test_scrappage_estimates_missing_odometer():
    out = scrappage_outlook(1000000, "Maruti", "Swift", fuel_type="diesel", city="delhi",
                            current_age_years=8)
    assert out["km_estimated"] is True
    assert out["km_used"] > 0
    assert out["ban_age"] == 10


def test_five_year_retention_labels_match_rates():
    for tier in BRAND_TIERS.values():
        r = tier["rates"]
        computed = (1 - r[0]) * (1 - r[1]) ** 2 * (1 - r[2]) ** 2
        assert abs(computed - tier["5yr_retention"]) < 0.01
