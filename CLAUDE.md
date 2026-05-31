# CLAUDE.md — Developer Guide

---

## 1. Project Overview

**decisions** is a device Total Cost of Ownership (TCO) tracker for the Indian market. It answers: "What does owning this car or phone actually cost per year, and when is the best time to sell it?"

Key tech:
- **Flask** — browser UI server (`dashboard/app.py`, port 5050)
- **Click** — CLI for agentic/headless use (`cli.py`)
- **Plain JSON storage** — `data/devices.json`, no database
- **NumPy** — used only by visualisation helpers
- **Python venv** at `.venv/`

---

## 2. Directory Structure

```
decisions/
├── cli.py                     # Agentic CLI — entry point for agents and scripts
├── AGENTS.md                  # Machine-readable contract for AI agents
├── CLAUDE.md                  # This file — developer guide for Claude Code
├── data/
│   └── devices.json           # Persistent storage (all devices + analysis cache)
├── dashboard/
│   ├── app.py                 # Flask server — browser UI + REST API
│   ├── store.py               # JSON storage layer (load/save/CRUD)
│   └── templates/
│       └── index.html         # Single-page frontend (vanilla JS + Chart.js)
├── devices/
│   ├── __init__.py            # Exports CarDeviceProfile, PhoneDeviceProfile
│   ├── base.py                # DeviceProfile ABC + calculate_device_tco()
│   ├── registry.py            # DEVICE_REGISTRY dict mapping type → class + metadata
│   ├── car/
│   │   ├── profile.py         # CarDeviceProfile — wires car sub-modules together
│   │   ├── depreciation.py    # Resale value curves by brand/segment/city
│   │   ├── fuel.py            # City fuel prices + inflation projection
│   │   ├── insurance.py       # IRDAI IDV tables + add-on premiums
│   │   ├── maintenance.py     # Bathtub-curve maintenance cost by segment
│   │   ├── tco.py             # (legacy) standalone car TCO calculator
│   │   ├── comparison.py      # Compare two CarDeviceProfiles
│   │   └── visualizations.py  # Matplotlib charts
│   └── phone/
│       ├── profile.py         # PhoneDeviceProfile
│       └── depreciation.py    # Tier tables + repair cost data
├── charts/                    # Pre-generated PNG charts (static, not updated by CLI)
└── indian-car-market-data.json # Reference data used by depreciation models
```

---

## 3. Running the Server

```bash
.venv/bin/python dashboard/app.py
# Server starts on http://localhost:5050
```

The Flask server serves the browser UI and REST API. It does NOT need to be running for CLI commands.

---

## 4. Using the CLI

```bash
# Show all commands
.venv/bin/python cli.py --help

# Add a car
.venv/bin/python cli.py devices add \
  --type car --brand Hyundai --model Creta \
  --purchase-price 1200000 --age 2 \
  --fuel petrol --monthly-km 1200 --city delhi

# Add a phone
.venv/bin/python cli.py devices add \
  --type phone --brand Apple --model "iPhone 15" \
  --purchase-price 80000 --age 1

# List devices
.venv/bin/python cli.py devices list

# Run TCO analysis and cache it
.venv/bin/python cli.py devices analyse <id> --years 7

# One-shot TCO (no storage)
.venv/bin/python cli.py tco --type car --brand Hyundai --model Creta \
  --purchase-price 1200000 --years 5 --json

# Compare two stored devices
.venv/bin/python cli.py compare <id1> <id2> --years 7

# All commands support --json for machine-readable output
```

---

## 5. Adding a New Device Type

Follow these steps exactly to add, for example, a `laptop` type:

**Step 1 — Create the device module**

Create `devices/laptop/` with at minimum:
- `__init__.py` that exports `LaptopDeviceProfile`
- `profile.py` subclassing `DeviceProfile` from `devices/base.py`

```python
from ..base import DeviceProfile

class LaptopDeviceProfile(DeviceProfile):
    device_type = "laptop"

    def resale_value(self, year: int) -> float:
        # implement depreciation curve
        ...

    def annual_operating_costs(self, year: int) -> dict:
        # must include a "total" key
        return {"power": ..., "repairs": ..., "total": ...}
```

**Step 2 — Register in `devices/registry.py`**

Add to `DEVICE_REGISTRY`:
```python
"laptop": {
    "cls": LaptopDeviceProfile,
    "label": "Laptop",
    "icon": "💻",
    "fields": [
        {"key": "purchase_price", "label": "Purchase Price (₹)", "type": "number", "required": True},
        ...
    ],
    "cost_labels": {"power": "Power / Electricity", "repairs": "Repairs"},
}
```

**Step 3 — Wire up in `cli.py`**

In the `_build_profile()` function, add:
```python
elif device_type == "laptop":
    return LaptopDeviceProfile(
        purchase_price=fields["purchase_price"],
        brand=fields["brand"],
        model=fields.get("model", ""),
        current_age_years=fields.get("current_age_years", 0.0),
        # laptop-specific fields...
    )
```

The Flask API will automatically pick up the new type from the registry for listing and adding. The analysis endpoint may need a matching branch if your constructor signature differs from car/phone.

---

## 6. Key Design Decisions

**Why JSON not SQLite?**
Simplicity and replaceability. The data file is human-readable, trivially backed up, and can be replaced with a real database later by swapping only `dashboard/store.py`. No ORM, no migrations, no schema drift.

**Why a separate CLI and server?**
Agent access. An AI agent or CI script should not need to spin up a web server to query or update device data. The CLI provides a stable, scriptable interface using the same model layer.

**Why `DeviceProfile` ABC?**
Extensibility. The generic `calculate_device_tco()` engine in `devices/base.py` works with any device that implements `resale_value()` and `annual_operating_costs()`. Adding a new device type requires zero changes to the engine or the storage layer.

**Why EUAC over simple average cost?**
EUAC uses net present value to account for the time-value of money (discount rate ~8.5%, Indian FD rate). It gives the true cost per year of ownership for comparison across different holding periods.

---

## 7. Data File

- Path: `data/devices.json`
- Safe to read directly — plain UTF-8 JSON, always valid (atomic writes)
- Schema: `{"devices": [<DeviceRecord>, ...]}`
- Each `DeviceRecord` has: `id`, `device_type`, `brand`, `model`, `added_at`, `fields`, `analysis_cache`
- `fields` stores the device-specific inputs used to reconstruct the profile for re-analysis
- `analysis_cache` is `null` until `devices analyse` is run; then stores the full TCO result

---

## 8. Testing — Smoke Test

Run these commands in order to verify everything works end-to-end:

```bash
# 1. CLI loads correctly
.venv/bin/python cli.py --help

# 2. Add a car via flags
.venv/bin/python cli.py devices add \
  --type car --brand Hyundai --model Creta \
  --purchase-price 1200000 --age 2 \
  --fuel petrol --monthly-km 1200 --city delhi

# 3. List devices — should show the new car
.venv/bin/python cli.py devices list

# 4. Capture the ID, run analysis
ID=$(.venv/bin/python cli.py devices list --json | \
  python3 -c "import json,sys; print(json.load(sys.stdin)['devices'][-1]['id'])")
.venv/bin/python cli.py devices analyse $ID --years 7

# 5. One-shot TCO — car and phone
.venv/bin/python cli.py tco --type car --brand Hyundai --model Creta \
  --purchase-price 1200000 --years 5 --json
.venv/bin/python cli.py tco --type phone --brand Apple --model "iPhone 15" \
  --purchase-price 80000 --years 4 --json

# 6. Flask server starts (Ctrl-C to stop)
.venv/bin/python dashboard/app.py
```

All steps should complete without Python errors. The `tco --json` commands should return a JSON object with `optimal_hold_year` and `optimal_euac` keys.

---

## 9. Common Tasks

**Run analysis for a stored car:**
```bash
.venv/bin/python cli.py devices analyse <id> --years 7
```

**Compare two stored phones:**
```bash
.venv/bin/python cli.py compare <phone_id_1> <phone_id_2> --years 4 --json
```

**Wipe all devices (start fresh):**
```bash
echo '{"devices": []}' > data/devices.json
```

**Inspect raw storage:**
```bash
cat data/devices.json | python3 -m json.tool | head -50
```

**Get the ID of the most recently added device:**
```bash
.venv/bin/python cli.py devices list --json | \
  python3 -c "import json,sys; devs=json.load(sys.stdin)['devices']; print(devs[-1]['id'] if devs else 'none')"
```
