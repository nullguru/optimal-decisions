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


# ── Tiering by model, not just brand ──────────────────────────────────────
# Samsung, Xiaomi, Realme etc. sell phones at every price point, so the brand
# alone is a poor guide. These rules look at the model name first.
# Each rule: (brand keywords, model regex, tier). First match wins.
import re

_MODEL_TIER_RULES = [
    # Samsung: S / Z / Note flagships; A5x/A7x mid; A0x/A1x/A2x, M, F budget-ish
    (("samsung",), r"\b(galaxy\s*)?(s\d{2}|z\s*(fold|flip)|note)", "android_premium"),
    (("samsung",), r"\b(galaxy\s*)?a[3-9]\d\b", "android_mid"),
    (("samsung",), r"\b(galaxy\s*)?(a[0-2]\d|m\d{2}|f\d{2})\b", "android_budget"),
    # Google Pixel: all premium-tier depreciation
    (("google", "pixel"), r".*", "android_premium"),
    # OnePlus: Nord is mid-range
    (("oneplus",), r"\bnord\b", "android_mid"),
    (("oneplus",), r".*", "android_premium"),
    # Xiaomi / Redmi / Poco: C/A series budget, "Xiaomi 14"/Ultra premium
    (("xiaomi", "redmi", "poco"), r"(\b\d{2}c\b|\bredmi\s*a\d|\bc\d{2}\b|\bpoco\s*[cm]\d)", "android_budget"),
    (("xiaomi",), r"\b(xiaomi\s*)?\d{2}(\s*(pro|ultra))?\b", "android_premium"),
    # Realme: C and Narzo N budget, GT premium-ish (mid depreciation)
    (("realme",), r"\b(c\d{2}|narzo\s*n)", "android_budget"),
    # Vivo / Oppo / iQOO: Y / A series budget, X / Find premium
    (("vivo",), r"\by\d{2}", "android_budget"),
    (("vivo",), r"\bx\s*(\d|fold)", "android_premium"),
    (("oppo",), r"\ba\d{1,2}\b", "android_budget"),
    (("oppo",), r"\bfind\b", "android_premium"),
    # Motorola: Edge mid, G/E budget
    (("motorola", "moto"), r"\b(e\d{1,2}|g\d{1,2})\b", "android_budget"),
]

_BRAND_DEFAULT_TIER = {
    "apple": "iphone", "iphone": "iphone",
    "samsung": "android_mid", "google": "android_premium", "oneplus": "android_premium",
    "xiaomi": "android_mid", "redmi": "android_mid", "realme": "android_mid",
    "poco": "android_mid", "motorola": "android_mid", "moto": "android_mid",
    "nothing": "android_mid", "vivo": "android_mid", "oppo": "android_mid",
    "iqoo": "android_mid",
    "itel": "android_budget", "tecno": "android_budget", "lava": "android_budget",
    "infinix": "android_budget",
}


def get_phone_tier(brand: str, model: str) -> str:
    brand_lower = (brand or "").lower().strip()
    model_lower = (model or "").lower().strip()

    if "apple" in brand_lower or "iphone" in brand_lower or "iphone" in model_lower:
        return "iphone"

    for brands, pattern, tier in _MODEL_TIER_RULES:
        if any(b in brand_lower for b in brands) and re.search(pattern, model_lower):
            return tier

    for b, tier in _BRAND_DEFAULT_TIER.items():
        if b in brand_lower:
            return tier
    return "android_mid"  # safe default


# ── Software support ──────────────────────────────────────────────────────
# Years of OS + security updates from launch. When updates stop, banking and
# payment apps start dropping support and resale buyers lose interest, so this
# is the phone's practical end of life. Recent promises: Apple ~6-7 yrs,
# Samsung Galaxy S / Pixel 8+ 7 yrs, Galaxy A5x 6 yrs, most others 3-4 yrs.
SUPPORT_YEARS_BY_TIER = {
    "iphone": 7,
    "android_premium": 6,
    "android_mid": 4,
    "android_budget": 3,
}

_SUPPORT_OVERRIDES = [
    # (brand keywords, model regex, years)
    (("samsung",), r"\b(galaxy\s*)?(s2[4-9]|z\s*(fold|flip)\s*[6-9])", 7),
    (("samsung",), r"\b(galaxy\s*)?a[5-7][5-9]\b", 6),
    (("google", "pixel"), r"\b(8|9|10)a?\b", 7),
    (("google", "pixel"), r"\b[6-7]a?\b", 5),
]


def phone_support_years(brand: str, model: str, tier: str = None) -> int:
    """Years of software updates from launch for this phone."""
    brand_lower = (brand or "").lower()
    model_lower = (model or "").lower()
    for brands, pattern, years in _SUPPORT_OVERRIDES:
        if any(b in brand_lower for b in brands) and re.search(pattern, model_lower):
            return years
    return SUPPORT_YEARS_BY_TIER[tier or get_phone_tier(brand, model)]


def support_resale_factor(years_left: float) -> float:
    """
    Resale multiplier as updates run out: buyers pay less for a phone that's
    about to lose support, and little once it has.
    """
    if years_left >= 2:
        return 1.0
    if years_left >= 1:
        return 0.85
    if years_left > 0:
        return 0.65
    return 0.40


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
