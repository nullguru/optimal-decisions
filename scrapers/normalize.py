"""
Normalize scraped strings to the lowercase keys the engine expects.

Brand/model/city/fuel from listings come in mixed case and with noise; the
engine's lookup dicts (brand tiers, FALLBACK_PRICES, city->state map) are keyed
lowercase. Normalizing here lets scraped keys join with engine data.
"""

import re

_FUEL_MAP = {
    "petrol": "petrol", "gasoline": "petrol",
    "diesel": "diesel",
    "cng": "cng",
    "electric": "ev", "ev": "ev",
    "hybrid": "hybrid", "strong hybrid": "hybrid", "mild hybrid": "hybrid",
}


def norm_text(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def norm_brand(s: str) -> str:
    return norm_text(s)


def norm_model(s: str) -> str:
    return norm_text(s)


def norm_city(s: str) -> str:
    return norm_text(s)


def norm_fuel(s: str) -> str:
    return _FUEL_MAP.get(norm_text(s), "petrol")


def parse_price(s) -> float:
    """Parse '₹12.5 Lakh' / 'Rs. 12,50,000' / '12.5L' / number -> rupees float."""
    if isinstance(s, (int, float)):
        return float(s)
    if not s:
        return 0.0
    text = norm_text(str(s))
    mult = 1.0
    if "crore" in text or re.search(r"\bcr\b", text):
        mult = 1e7
    elif "lakh" in text or re.search(r"\bl\b", text):
        mult = 1e5
    # match a number with optional decimals (avoids lone '.' from 'Rs.')
    matches = re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))
    if not matches:
        return 0.0
    return float(matches[0]) * mult
