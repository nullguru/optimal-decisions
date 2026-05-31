"""
Smartphone depreciation tiers and repair cost tables for Indian market.
"""

# ── Depreciation tiers ────────────────────────────────────────────────────────
# Retention factor at end of each year (cumulative from purchase price)
# year 0 = purchase price, year 1 = after 1 year of ownership, etc.

PHONE_DEPRECIATION_TIERS = {
    "iphone": {
        # Apple retains value well; flagship iPhones ~50% after 2 yrs
        "annual_rates": (0.25, 0.18, 0.15, 0.12, 0.10),
        "brands": ["apple", "iphone"],
        "examples": ["iPhone 15", "iPhone 14", "iPhone SE"],
    },
    "android_premium": {
        # Samsung Galaxy S, Google Pixel, OnePlus flagship
        "annual_rates": (0.35, 0.22, 0.18, 0.14, 0.10),
        "brands": ["samsung", "google", "oneplus"],
        "examples": ["Galaxy S24", "Pixel 8", "OnePlus 12"],
    },
    "android_mid": {
        # Samsung Galaxy A, Xiaomi, Realme mid-range
        "annual_rates": (0.40, 0.28, 0.22, 0.15, 0.08),
        "brands": ["xiaomi", "redmi", "realme", "poco", "motorola", "nothing"],
        "examples": ["Galaxy A55", "Redmi Note 13", "Realme 12"],
    },
    "android_budget": {
        # Sub-₹15k phones: near-zero resale after 3 years
        "annual_rates": (0.50, 0.35, 0.25, 0.15, 0.10),
        "brands": ["itel", "tecno", "lava", "infinix"],
        "examples": ["Redmi 13C", "Realme C67", "Itel A60"],
    },
}

# Model-level overrides (brand + model substring -> retention multiplier)
PHONE_MODEL_OVERRIDES = {
    "iphone 15 pro": {"retention_multiplier": 1.08},
    "iphone 14 pro": {"retention_multiplier": 1.06},
    "samsung galaxy s24 ultra": {"retention_multiplier": 1.05},
    "pixel 8 pro": {"retention_multiplier": 1.04},
}

# ── Repair cost tables (INR) ──────────────────────────────────────────────────

REPAIR_COSTS = {
    "iphone": {
        "screen_repair": 12000,
        "battery_replacement": 5000,
        "screen_repair_probability_by_year": (0.05, 0.10, 0.12, 0.15, 0.15),
        "battery_replacement_year": 2,   # typically needed in year 2-3
    },
    "android_premium": {
        "screen_repair": 8000,
        "battery_replacement": 2500,
        "screen_repair_probability_by_year": (0.06, 0.11, 0.13, 0.15, 0.15),
        "battery_replacement_year": 2,
    },
    "android_mid": {
        "screen_repair": 4000,
        "battery_replacement": 1500,
        "screen_repair_probability_by_year": (0.07, 0.12, 0.15, 0.18, 0.18),
        "battery_replacement_year": 2,
    },
    "android_budget": {
        "screen_repair": 2000,
        "battery_replacement": 800,
        "screen_repair_probability_by_year": (0.08, 0.14, 0.18, 0.20, 0.20),
        "battery_replacement_year": 2,
    },
}


def get_phone_tier(brand: str, model: str) -> str:
    brand_lower = brand.lower()
    model_lower = model.lower()

    # Tier detection by brand
    for tier, data in PHONE_DEPRECIATION_TIERS.items():
        if any(b in brand_lower for b in data["brands"]):
            return tier
    # Apple catch-all (brand field might say "Apple")
    if "apple" in brand_lower or "iphone" in model_lower:
        return "iphone"
    return "android_mid"  # safe default


def retention_at_year(tier: str, year: int, retention_multiplier: float = 1.0) -> float:
    """Cumulative retention fraction at end of `year` (0 = purchase price)."""
    if year == 0:
        return 1.0
    rates = PHONE_DEPRECIATION_TIERS[tier]["annual_rates"]
    retention = 1.0
    for i in range(min(year, len(rates))):
        retention *= (1 - rates[i])
    # Beyond defined rates, apply the last rate
    if year > len(rates):
        last_rate = rates[-1]
        for _ in range(year - len(rates)):
            retention *= (1 - last_rate)
    return max(retention * retention_multiplier, 0.02)  # floor at 2% scrap value
