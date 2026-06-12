"""
Device type registry.

Add new device types here. Each entry maps a string key to:
  - cls        : the DeviceProfile subclass
  - label      : human-readable name
  - fields     : minimum input fields for the UI
  - cost_labels: human-readable labels for cost breakdown keys
"""

from .car import CarDeviceProfile
from .phone import PhoneDeviceProfile



DEVICE_REGISTRY = {
    "car": {
        "cls": CarDeviceProfile,
        "label": "Car / SUV",
        "icon": "🚗",
        "fields": [
            {"key": "purchase_price",    "label": "Purchase Price (₹)",   "type": "number", "required": True},
            {"key": "brand",             "label": "Brand",                 "type": "text",   "required": True},
            {"key": "model",             "label": "Model",                 "type": "text",   "required": True},
            {"key": "fuel_type",         "label": "Fuel Type",             "type": "select", "options": ["petrol", "diesel", "cng", "ev", "hybrid"]},
            {"key": "monthly_km",        "label": "Monthly KM driven",     "type": "number", "default": 1000},
            {"key": "city",              "label": "City",                  "type": "text",   "default": "Delhi"},
            {"key": "current_age_years", "label": "Current Age (years)",   "type": "number", "default": 0},
            {"key": "current_km",        "label": "Current KM on odometer","type": "number", "default": 0},
            {"key": "market",            "label": "Market",                "type": "select", "options": ["india"], "default": "india"},
            {"key": "state",             "label": "State (optional)",      "type": "text",   "hint": "Auto-derived from city if blank (for road tax)"},
            {"key": "compute_on_road",   "label": "Compute on-road price",  "type": "checkbox", "default": False,
             "hint": "For new cars: treat purchase price as ex-showroom and add tax/registration/insurance"},
            {"key": "original_ex_showroom", "label": "Original Ex-showroom (₹, optional)", "type": "number", "default": 0,
             "hint": "For used cars — improves depreciation baseline"},
        ],
        "cost_labels": {
            "fuel": "Fuel",
            "insurance": "Insurance",
            "maintenance": "Maintenance & Repairs",
        },
    },
    "phone": {
        "cls": PhoneDeviceProfile,
        "label": "Smartphone",
        "icon": "📱",
        "fields": [
            {"key": "purchase_price",       "label": "Purchase Price (₹)",     "type": "number", "required": True},
            {"key": "brand",                "label": "Brand",                   "type": "text",   "required": True},
            {"key": "model",                "label": "Model",                   "type": "text",   "required": True},
            {"key": "current_age_years",    "label": "Current Age (years)",     "type": "number", "default": 0},
            {"key": "monthly_plan",         "label": "Monthly Plan Cost (₹)",   "type": "number", "default": 0,
             "hint": "Include carrier plan if you want it in TCO"},
            {"key": "accessories_per_year", "label": "Annual Accessories (₹)",  "type": "number", "default": 1500},
        ],
        "cost_labels": {
            "screen_repair_expected": "Expected Screen Repair",
            "battery_replacement": "Battery Replacement",
            "plan": "Carrier Plan",
            "accessories": "Accessories",
        },
    },
    # Future: add "laptop", "tv", "bike", etc. following the same pattern
}


def get_device_class(device_type: str):
    entry = DEVICE_REGISTRY.get(device_type)
    if not entry:
        raise ValueError(f"Unknown device type: '{device_type}'. Available: {list(DEVICE_REGISTRY)}")
    return entry["cls"]
