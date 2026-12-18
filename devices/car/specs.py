"""Per-model defaults (segment, body, seats, real-world fuel economy) from model_specs.json."""

import json
import os

_PATH = os.path.join(os.path.dirname(__file__), "model_specs.json")
_SPECS = None


def _all() -> dict:
    global _SPECS
    if _SPECS is None:
        try:
            with open(_PATH, encoding="utf-8") as f:
                _SPECS = json.load(f)["models"]
        except (OSError, ValueError, KeyError):
            _SPECS = {}
    return _SPECS


def model_spec(model: str) -> dict:
    """The spec for a model name ("Creta", "XUV 3XO", "Urban Cruiser Hyryder"), or {}."""
    key = " ".join((model or "").lower().replace("-", " ").split())
    specs = _all()
    return specs.get(key) or specs.get(key.replace(" ", "")) or {}


def model_kmpl(model: str, fuel: str):
    """Typical real-world km/l (km/kg for CNG) for this model and fuel, or None."""
    f = (fuel or "").lower()
    return (model_spec(model).get("kmpl") or {}).get(f)
