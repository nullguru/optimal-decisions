"""
Build a DeviceProfile from a flat dict of stored fields or request data.

One place for this, so the CLI, the HTTP API and stored-device analysis all
construct devices the same way (and coerce form values the same way).
"""

from .registry import get_device_class
from .car.fuel import DEFAULT_MILEAGE
from .car.specs import model_kmpl


def default_mileage(fuel_type: str, model: str = "") -> float:
    """Typical efficiency when the owner didn't enter one: the model's real-world figure, else the fuel's."""
    f = (fuel_type or "petrol").lower()
    return model_kmpl(model, f) or DEFAULT_MILEAGE.get("ev" if f in ("electric", "bev") else f, 15.0)

_TRUE = {"1", "true", "yes", "on"}


def _num(data: dict, key: str, default: float = 0.0) -> float:
    value = data.get(key)
    if value is None or value == "":
        return float(default)
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f"'{key}' must be a number, got {value!r}")


def _int(data: dict, key: str, default: int = 0) -> int:
    return int(round(_num(data, key, default)))


def _bool(data: dict, key: str, default: bool = False) -> bool:
    value = data.get(key, default)
    if isinstance(value, str):
        return value.strip().lower() in _TRUE
    return bool(value)


def _str(data: dict, key: str, default: str = "") -> str:
    value = data.get(key)
    return default if value is None or value == "" else str(value).strip()


def build_profile(device_type: str, data: dict):
    """Construct the DeviceProfile for `device_type` from `data`."""
    cls = get_device_class(device_type)  # raises ValueError for unknown types

    if device_type == "car":
        city = _str(data, "city", "delhi").lower()
        addons = data.get("insurance_addons")
        return cls(
            purchase_price=_num(data, "purchase_price"),
            brand=_str(data, "brand"),
            model=_str(data, "model"),
            variant=_str(data, "variant"),
            fuel_type=_str(data, "fuel_type", "petrol").lower(),
            engine_cc=_int(data, "engine_cc", 1200),
            segment=_str(data, "segment"),
            transmission=_str(data, "transmission", "manual").lower(),
            mileage_kmpl=_num(data, "mileage_kmpl") or default_mileage(_str(data, "fuel_type", "petrol"), _str(data, "model")),
            monthly_km=_num(data, "monthly_km", 1000.0) or 1000.0,
            city=city,
            registration_city=_str(data, "registration_city", city).lower(),
            bs_norm=_str(data, "bs_norm", "BS6"),
            num_owners=_int(data, "num_owners", 1) or 1,
            current_age_years=_num(data, "current_age_years"),
            current_km=_num(data, "current_km"),
            service_history=_str(data, "service_history", "authorized"),
            has_extended_warranty=_bool(data, "has_extended_warranty"),
            insurance_addons=addons if isinstance(addons, list) else None,
            original_ex_showroom=_num(data, "original_ex_showroom"),
            current_idv=_num(data, "current_idv"),
            market=_str(data, "market", "india"),
            state=_str(data, "state"),
            compute_on_road=_bool(data, "compute_on_road"),
        )

    if device_type == "phone":
        return cls(
            purchase_price=_num(data, "purchase_price"),
            brand=_str(data, "brand"),
            model=_str(data, "model"),
            current_age_years=_num(data, "current_age_years"),
            monthly_plan=_num(data, "monthly_plan"),
            accessories_per_year=_num(data, "accessories_per_year", 1500.0),
        )

    # Future simple device types: pass fields straight through.
    return cls(**data)
