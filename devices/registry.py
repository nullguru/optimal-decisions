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



# Field schema for the add-device form (and agents). Keys:
#   key, label, type (number | text | select | checkbox), required,
#   group ("basic" = always shown, "more" = optional details), placeholder,
#   hint, options, default.
DEVICE_REGISTRY = {
    "car": {
        "cls": CarDeviceProfile,
        "label": "Car / SUV",
        "icon": "🚗",
        "model_placeholder": "e.g. Creta SX",
        "fields": [
            {"key": "purchase_price", "label": "Price you paid (₹)", "type": "number", "required": True,
             "group": "basic", "placeholder": "e.g. 1200000",
             "hint": "Ex-showroom price. For a used car you bought, enter its original new price under More details."},
            {"key": "current_age_years", "label": "How old is it? (years)", "type": "number", "required": True,
             "group": "basic", "default": 0, "placeholder": "0 = brand new"},
            {"key": "fuel_type", "label": "Fuel", "type": "select", "group": "basic", "default": "petrol",
             "options": [{"value": "petrol", "label": "Petrol"}, {"value": "diesel", "label": "Diesel"},
                         {"value": "cng", "label": "CNG"}, {"value": "ev", "label": "Electric"},
                         {"value": "hybrid", "label": "Hybrid"}]},
            {"key": "city", "label": "City of registration", "type": "city", "group": "basic", "default": "Delhi",
             "hint": "Sets fuel prices, insurance zone and any NCR ban."},
            {"key": "current_km", "label": "Odometer (km)", "type": "number", "group": "basic",
             "placeholder": "e.g. 35000", "hint": "Leave blank to estimate from age and driving."},
            {"key": "monthly_km", "label": "Driving per month (km)", "type": "number", "group": "more",
             "default": 1000, "placeholder": "1000"},
            {"key": "mileage_kmpl", "label": "Mileage (km/l, km/kg or km/kWh)", "type": "number", "group": "more",
             "default": 15, "placeholder": "15"},
            {"key": "num_owners", "label": "Owner number", "type": "select", "group": "more", "default": 1,
             "options": [{"value": 1, "label": "1st owner"}, {"value": 2, "label": "2nd owner"},
                         {"value": 3, "label": "3rd owner"}, {"value": 4, "label": "4th or later"}]},
            {"key": "transmission", "label": "Transmission", "type": "select", "group": "more", "default": "manual",
             "options": [{"value": "manual", "label": "Manual"}, {"value": "automatic", "label": "Automatic"}]},
            {"key": "original_ex_showroom", "label": "Original new price (₹)", "type": "number", "group": "more",
             "placeholder": "Only if you bought it used",
             "hint": "Depreciation is measured from the car's price when new."},
            {"key": "state", "label": "State", "type": "text", "group": "more",
             "hint": "For road tax. Worked out from the city if blank."},
            {"key": "compute_on_road", "label": "Add road tax, registration & insurance (new cars)",
             "type": "checkbox", "group": "more", "default": False,
             "hint": "Treat the price as ex-showroom and add the on-road costs."},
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
        "model_placeholder": "e.g. Galaxy S24",
        "brand_suggestions": ["Apple", "Samsung", "Google", "OnePlus", "Xiaomi", "Redmi", "Poco",
                              "Realme", "Vivo", "Oppo", "iQOO", "Motorola", "Nothing", "Itel",
                              "Tecno", "Infinix", "Lava"],
        "fields": [
            {"key": "purchase_price", "label": "Price you paid (₹)", "type": "number", "required": True,
             "group": "basic", "placeholder": "e.g. 80000"},
            {"key": "current_age_years", "label": "How old is it? (years)", "type": "number", "required": True,
             "group": "basic", "default": 0, "placeholder": "0 = brand new"},
            {"key": "monthly_plan", "label": "Mobile plan per month (₹)", "type": "number", "group": "more",
             "default": 0, "placeholder": "0",
             "hint": "Optional. Adds the same amount whichever phone you use, so it doesn't change the advice."},
            {"key": "accessories_per_year", "label": "Accessories per year (₹)", "type": "number",
             "group": "more", "default": 1500, "placeholder": "1500"},
        ],
        "cost_labels": {
            "screen_repair_expected": "Screen repairs (expected)",
            "battery_replacement": "Battery",
            "plan": "Mobile plan",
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
