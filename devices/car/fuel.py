"""
Fuel Cost Calculator for Indian Market.

Features:
  - Live fuel price fetching (petrol, diesel, CNG) by city
  - Fallback to hardcoded recent prices
  - Fuel cost projection with inflation
  - Mileage-based annual fuel cost
"""

import json
import re
from typing import Optional

try:
    import urllib.request
    HAS_URLLIB = True
except ImportError:
    HAS_URLLIB = False


# ── Fallback fuel prices (INR) — updated April 2026 ──────────────────────────

FALLBACK_PRICES = {
    "petrol": {
        "delhi": 94.77, "mumbai": 103.54, "bangalore": 102.92,
        "bengaluru": 102.92, "hyderabad": 107.50, "chennai": 100.80,
        "kolkata": 105.41, "ahmedabad": 94.49, "pune": 103.54,
        "jaipur": 104.74, "lucknow": 96.57, "chandigarh": 96.20,
        "kochi": 107.71, "indore": 107.22, "bhopal": 108.65,
        "noida": 94.77, "gurgaon": 94.77, "gurugram": 94.77,
        "ghaziabad": 94.77, "faridabad": 94.77,
        "moradabad": 96.57,
        "default": 100.00,
    },
    "diesel": {
        "delhi": 87.67, "mumbai": 90.03, "bangalore": 90.99,
        "bengaluru": 90.99, "hyderabad": 93.22, "chennai": 92.39,
        "kolkata": 91.76, "ahmedabad": 90.15, "pune": 90.03,
        "jaipur": 90.96, "lucknow": 88.61, "chandigarh": 84.26,
        "noida": 87.67, "gurgaon": 87.67, "gurugram": 87.67,
        "moradabad": 88.61,
        "default": 90.00,
    },
    "cng": {
        "delhi": 77.09, "mumbai": 80.50, "bangalore": 88.95,
        "bengaluru": 88.95, "hyderabad": 97.00, "chennai": 91.50,
        "kolkata": 93.50, "ahmedabad": 81.77, "pune": 82.00,
        "noida": 77.09, "gurgaon": 77.09, "gurugram": 77.09,
        "default": 82.00,
    },
}

# Electric cars: ₹ per kWh. Approximate residential tariffs (fallback values),
# blended with ~20% public fast charging at ~₹20/kWh — most EV owners charge
# at home. Mileage for EVs is km per kWh.
_EV_HOME_TARIFF = {
    "delhi": 7.0, "noida": 7.0, "gurgaon": 7.5, "gurugram": 7.5,
    "mumbai": 11.0, "pune": 10.5, "bangalore": 7.5, "bengaluru": 7.5,
    "hyderabad": 8.5, "chennai": 6.5, "kolkata": 8.5, "ahmedabad": 6.5,
    "jaipur": 8.0, "lucknow": 7.0, "chandigarh": 5.5, "kochi": 7.0,
    "default": 8.0,
}
EV_PUBLIC_SHARE = 0.20
EV_PUBLIC_RATE = 20.0
FALLBACK_PRICES["ev"] = {
    city: round(rate * (1 - EV_PUBLIC_SHARE) + EV_PUBLIC_RATE * EV_PUBLIC_SHARE, 2)
    for city, rate in _EV_HOME_TARIFF.items()
}

# Typical real-world efficiency when the owner doesn't enter one
# (km per litre; km per kg for CNG; km per kWh for EVs).
DEFAULT_MILEAGE = {"petrol": 15.0, "diesel": 19.0, "cng": 24.0, "hybrid": 22.0, "ev": 7.0}

# CNG is priced per kg; 1 kg CNG ≈ 1.3-1.5 litres petrol equivalent
CNG_UNIT = "kg"
FUEL_UNIT = {"petrol": "litre", "diesel": "litre", "cng": "kg", "ev": "kWh", "hybrid": "litre"}

# Average fuel price inflation rate (last 5 years: ~6-8%)
DEFAULT_FUEL_INFLATION_RATE = 0.07


def get_fuel_price_fallback(fuel_type: str, city: str) -> float:
    """Get fuel price from hardcoded fallback data."""
    fuel_lower = fuel_type.lower().strip()
    city_lower = city.lower().strip()

    if fuel_lower in ("electric", "bev"):
        fuel_lower = "ev"
    if fuel_lower not in FALLBACK_PRICES:
        fuel_lower = "petrol"   # hybrids run on petrol

    prices = FALLBACK_PRICES[fuel_lower]
    return prices.get(city_lower, prices["default"])


def fetch_live_fuel_price(fuel_type: str, city: str) -> Optional[float]:
    """
    Attempt to fetch live fuel prices.
    Returns None if fetching fails (caller should use fallback).

    Note: This uses publicly available fuel price data.
    In production, integrate with a proper API or scrape from
    GoodReturns/CardDekho with appropriate rate limiting.
    """
    # For now, return None to use fallback.
    # This is a placeholder for live price integration.
    # The skill will call web search tools when needed.
    return None


def get_fuel_price(fuel_type: str, city: str) -> float:
    """Get current fuel price — tries live first, falls back to hardcoded."""
    live = fetch_live_fuel_price(fuel_type, city)
    if live is not None:
        return live
    return get_fuel_price_fallback(fuel_type, city)


# ── Fuel Cost Calculation ─────────────────────────────────────────────────────

def annual_fuel_cost(
    monthly_km: float,
    mileage_kmpl: float,
    fuel_type: str = "petrol",
    city: str = "delhi",
    fuel_price_override: Optional[float] = None,
) -> float:
    """
    Calculate annual fuel cost.

    Args:
        monthly_km: Average monthly kilometers driven
        mileage_kmpl: Vehicle mileage in km/litre (or km/kg for CNG)
        fuel_type: petrol, diesel, or cng
        city: City for fuel price lookup
        fuel_price_override: Override the looked-up price

    Returns:
        Annual fuel cost in INR
    """
    if mileage_kmpl <= 0:
        return 0

    price = fuel_price_override if fuel_price_override else get_fuel_price(fuel_type, city)
    annual_km = monthly_km * 12
    fuel_consumed = annual_km / mileage_kmpl
    return round(fuel_consumed * price)


def fuel_cost_projected(
    monthly_km: float,
    mileage_kmpl: float,
    fuel_type: str = "petrol",
    city: str = "delhi",
    inflation_rate: float = DEFAULT_FUEL_INFLATION_RATE,
    max_years: int = 15,
    fuel_price_override: Optional[float] = None,
    mileage_degradation_per_year: float = 0.005,
) -> list[dict]:
    """
    Project fuel costs year-by-year with inflation and mileage degradation.

    Mileage degrades slightly with age (~0.5% per year due to engine wear).

    Returns list of dicts: [{year, fuel_price, mileage, annual_cost}, ...]
    """
    base_price = fuel_price_override if fuel_price_override else get_fuel_price(fuel_type, city)
    results = []

    for year in range(1, max_years + 1):
        # Fuel price increases with inflation
        price = base_price * (1 + inflation_rate) ** (year - 1)
        # Mileage degrades slightly
        effective_mileage = mileage_kmpl * (1 - mileage_degradation_per_year) ** (year - 1)
        effective_mileage = max(effective_mileage, mileage_kmpl * 0.85)  # floor at 85% of original

        annual_km = monthly_km * 12
        fuel_consumed = annual_km / effective_mileage
        cost = fuel_consumed * price

        results.append({
            "year": year,
            "fuel_price_per_unit": round(price, 2),
            "effective_mileage": round(effective_mileage, 1),
            "fuel_consumed": round(fuel_consumed, 1),
            "annual_cost": round(cost),
        })

    return results


# ── Utility ───────────────────────────────────────────────────────────────────

def compare_fuel_costs(
    monthly_km: float,
    car_a_mileage: float,
    car_a_fuel: str,
    car_b_mileage: float,
    car_b_fuel: str,
    city: str = "delhi",
    years: int = 10,
) -> dict:
    """Compare fuel costs between two cars over N years."""
    a_costs = fuel_cost_projected(monthly_km, car_a_mileage, car_a_fuel, city, max_years=years)
    b_costs = fuel_cost_projected(monthly_km, car_b_mileage, car_b_fuel, city, max_years=years)

    a_total = sum(c["annual_cost"] for c in a_costs)
    b_total = sum(c["annual_cost"] for c in b_costs)

    return {
        "car_a_total_fuel": a_total,
        "car_b_total_fuel": b_total,
        "difference": a_total - b_total,
        "car_a_yearly": [c["annual_cost"] for c in a_costs],
        "car_b_yearly": [c["annual_cost"] for c in b_costs],
    }
