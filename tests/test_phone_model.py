"""Phones: model-based tiers, software support as end of life."""

import pytest

from devices.base import calculate_device_tco
from devices.phone.depreciation import get_phone_tier, phone_support_years
from devices.phone.profile import PhoneDeviceProfile


@pytest.mark.parametrize("brand,model,tier", [
    ("Apple", "iPhone 15", "iphone"),
    ("Samsung", "Galaxy S24 Ultra", "android_premium"),
    ("Samsung", "Galaxy Z Flip 6", "android_premium"),
    ("Samsung", "Galaxy A55", "android_mid"),
    ("Samsung", "Galaxy A15", "android_budget"),
    ("Google", "Pixel 8a", "android_premium"),
    ("OnePlus", "Nord CE 4", "android_mid"),
    ("OnePlus", "12", "android_premium"),
    ("Xiaomi", "Redmi 13C", "android_budget"),
    ("Redmi", "Note 13", "android_mid"),
    ("Realme", "C67", "android_budget"),
    ("Itel", "A60", "android_budget"),
    ("Unknown", "Phone", "android_mid"),
])
def test_tier_follows_model_not_just_brand(brand, model, tier):
    assert get_phone_tier(brand, model) == tier


def test_support_years():
    assert phone_support_years("Apple", "iPhone 15") == 7
    assert phone_support_years("Samsung", "Galaxy S24") == 7
    assert phone_support_years("Samsung", "Galaxy A15") == 3
    assert phone_support_years("Google", "Pixel 7") == 5


def test_phone_gets_a_real_sell_signal():
    """Before: the best year always equalled the horizon. Now it doesn't."""
    p = PhoneDeviceProfile(80000, "Apple", "iPhone 15", current_age_years=1)
    answers = {calculate_device_tco(p, h)["optimal_hold_year"] for h in (2, 4, 8, 12)}
    assert len(answers) == 1
    assert next(iter(answers)) <= p.life_years()


def test_resale_drops_as_support_ends():
    p = PhoneDeviceProfile(80000, "Apple", "iPhone 15", current_age_years=0)
    # value lost in the last year of support is a bigger share than mid-life
    mid = p.resale_value(3) / p.resale_value(2)
    end = p.resale_value(7) / p.resale_value(6)
    assert end < mid


def test_new_phone_is_worth_its_price_today():
    p = PhoneDeviceProfile(80000, "Apple", "iPhone 15 Pro", current_age_years=0)
    assert p.resale_value(0) == 80000
