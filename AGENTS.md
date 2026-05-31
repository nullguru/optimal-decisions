# AGENTS.md — Device TCO Tracker
Agent interface contract. Read this before using the CLI or API.

---

## 1. Purpose

This tool calculates the Total Cost of Ownership (TCO) for physical devices (currently cars and smartphones) in the Indian market. It computes depreciation, operating costs, and the optimal year to sell/replace a device using Equivalent Uniform Annual Cost (EUAC). Devices are stored in a local JSON file and can be managed via a CLI or a Flask HTTP API.

---

## 2. Two Interfaces

| Interface | When to use | Server needed? |
|-----------|-------------|----------------|
| **CLI** (`cli.py`) | Agentic scripts, CI, headless environments | No |
| **HTTP API** (`dashboard/app.py`) | Browser UI, REST clients | Yes — run `python dashboard/app.py` first |

The CLI and HTTP API share the same storage (`data/devices.json`) and model layer. Both interfaces are always in sync.

---

## 3. CLI Reference

All commands run from the project root with the venv Python:
```
.venv/bin/python cli.py <command> [options]
```

Add `--json` to any command for machine-readable output. Exit codes: `0` = success, `1` = error, `2` = device not found.

### 3.1 `devices list`
List all stored devices.

```bash
.venv/bin/python cli.py devices list [--json]
```

Example JSON output:
```json
{
  "devices": [
    {
      "id": "738051dd-58bb-4cbc-bc16-07ce41dbd4f0",
      "device_type": "car",
      "brand": "Hyundai",
      "model": "Creta",
      "added_at": "2026-05-30T13:35:46.224499+00:00",
      "fields": {
        "purchase_price": 1200000.0,
        "current_age_years": 2.0,
        "fuel_type": "petrol",
        "monthly_km": 1200.0,
        "city": "delhi"
      },
      "analysis_cache": null
    }
  ]
}
```

### 3.2 `devices add`
Add a device. Supports flags (for agents) and interactive prompts (for humans in a TTY).

```bash
.venv/bin/python cli.py devices add \
  --type car \
  --brand Hyundai \
  --model Creta \
  --purchase-price 1200000 \
  --age 2 \
  --fuel petrol \
  --monthly-km 1200 \
  --city delhi \
  [--json]
```

```bash
.venv/bin/python cli.py devices add \
  --type phone \
  --brand Apple \
  --model "iPhone 15" \
  --purchase-price 80000 \
  --age 1 \
  --monthly-plan 299 \
  --accessories 2000 \
  [--json]
```

**Car flags:** `--type car`, `--brand`, `--model`, `--purchase-price`, `--age`, `--fuel petrol|diesel|cng|ev|hybrid`, `--monthly-km`, `--city`

**Phone flags:** `--type phone`, `--brand`, `--model`, `--purchase-price`, `--age`, `--monthly-plan` (carrier cost/mo), `--accessories` (annual spend ₹)

JSON output on success:
```json
{"success": true, "device": {"id": "<uuid>", "device_type": "car", ...}}
```

### 3.3 `devices show <id>`
Show a stored device including its cached analysis.

```bash
.venv/bin/python cli.py devices show <device_id> [--json]
```

### 3.4 `devices delete <id>`
Remove a device from storage permanently.

```bash
.venv/bin/python cli.py devices delete <device_id> [--json]
```

### 3.5 `devices analyse <id>`
Run TCO calculation, cache result on the record, and print it.

```bash
.venv/bin/python cli.py devices analyse <device_id> [--years 7] [--json]
```

JSON output:
```json
{
  "device": {"id": "...", "device_type": "car", ...},
  "optimal_hold_year": 5,
  "optimal_euac": 285000,
  "year_by_year": [
    {
      "year": 1,
      "age_years": 3.0,
      "resale_value": 872002,
      "depreciation_loss": 191585,
      "annual_operating_cost": 146366,
      "annual_total_cost": 337951,
      "cumulative_tco": 474364,
      "effective_annual_cost": 474364,
      "euac": 576364,
      "cost_breakdown": {"fuel": 90979, "insurance": 42787, "maintenance": 12600}
    }
  ],
  "euac": [576364, 450000, 390000, 375000, 366453, 370000, 366453]
}
```

### 3.6 `tco` (one-shot, no storage)
Compute TCO from flags without storing anything.

```bash
.venv/bin/python cli.py tco \
  --type car \
  --brand Hyundai \
  --model Creta \
  --purchase-price 1200000 \
  --years 5 \
  [--age 0] [--fuel petrol] [--monthly-km 1000] [--city delhi] \
  --json
```

```bash
.venv/bin/python cli.py tco \
  --type phone \
  --brand Apple \
  --model "iPhone 15" \
  --purchase-price 80000 \
  --years 4 \
  --json
```

Returns the full AnalysisResult schema (see §5).

### 3.7 `compare <id1> <id2>`
Side-by-side EUAC comparison of two stored devices.

```bash
.venv/bin/python cli.py compare <id1> <id2> [--years 7] [--json]
```

JSON output:
```json
{
  "device_a": {"id": "<id1>", "optimal_hold_year": 5, "optimal_euac": 285000, ...},
  "device_b": {"id": "<id2>", "optimal_hold_year": 4, "optimal_euac": 310000, ...},
  "recommendation": "<id1>"
}
```

---

## 4. HTTP API Reference

Start the server first:
```bash
.venv/bin/python dashboard/app.py
# Listening on http://localhost:5050
```

### Key endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/api/devices` | List all device records |
| `POST` | `/api/devices` | Add a device |
| `DELETE` | `/api/devices/<id>` | Delete a device |
| `POST` | `/api/devices/<id>/analyse` | Run TCO analysis |
| `GET` | `/api/devices/<id>/comparison` | Compare with another device (query param `?compare_id=<id2>`) |

**POST /api/devices** request body (car):
```json
{
  "device_type": "car",
  "brand": "Hyundai",
  "model": "Creta",
  "fields": {
    "purchase_price": 1200000,
    "fuel_type": "petrol",
    "monthly_km": 1200,
    "city": "delhi",
    "current_age_years": 2
  }
}
```

**POST /api/devices/<id>/analyse** request body:
```json
{"holding_years": 7}
```

---

## 5. Data Schemas

### DeviceRecord
```json
{
  "id": "<uuid4>",
  "device_type": "car | phone",
  "brand": "string",
  "model": "string",
  "added_at": "<ISO8601 UTC>",
  "fields": {
    "purchase_price": 1200000.0,
    "current_age_years": 2.0,
    "fuel_type": "petrol",
    "monthly_km": 1200.0,
    "city": "delhi"
  },
  "analysis_cache": null
}
```

When analysis has been run, `analysis_cache` is:
```json
{
  "run_at": "<ISO8601 UTC>",
  "holding_years": 7,
  "result": { "<AnalysisResult>" }
}
```

### AnalysisResult
```json
{
  "device": {
    "device_type": "car",
    "brand": "Hyundai",
    "model": "Creta",
    "purchase_price": 1200000,
    "current_age_years": 2.0,
    "market_value_now": 1063587
  },
  "year_by_year": [
    {
      "year": 1,
      "age_years": 3.0,
      "resale_value": 872002,
      "depreciation_loss": 191585,
      "annual_operating_cost": 146366,
      "annual_total_cost": 337951,
      "cumulative_tco": 474364,
      "effective_annual_cost": 474364,
      "euac": 576364,
      "cost_breakdown": {
        "fuel": 90979,
        "insurance": 42787,
        "maintenance": 12600
      }
    }
  ],
  "cumulative_tco": [474364, 850000, 1200000],
  "effective_annual_cost": [474364, 425000, 400000],
  "euac": [576364, 450000, 400000],
  "optimal_hold_year": 3,
  "optimal_euac": 400000,
  "summary": {
    "total_operating": 450000,
    "total_depreciation": 450000,
    "final_resale_value": 750000,
    "purchase_advantage": -136413
  }
}
```

---

## 6. Interpreting Results

**EUAC (Equivalent Uniform Annual Cost):** The NPV-adjusted cost you would pay each year if you owned the device for exactly N years. Lower is better. Use this to compare devices with different holding periods.

**optimal_hold_year:** The year N at which EUAC is minimised — the sweet spot where you get the best value per year. Selling earlier or later than this year costs more per year on average.

**cost_breakdown:** Device-specific cost components for each year:
- Car: `fuel`, `insurance`, `maintenance`
- Phone: `screen_repair_expected`, `battery_replacement`, `plan`, `accessories`

**cumulative_tco:** Total money spent (purchase minus current resale + all operating costs) if you sold on the last day of year N. This is the actual cash outflow, not NPV-adjusted.

**effective_annual_cost:** `cumulative_tco / years` — a simple average, not NPV-adjusted. EUAC is more accurate for comparison.

**purchase_advantage:** How much the current resale value exceeds (or is below) the original purchase price. Negative means depreciation has occurred.

---

## 7. Adding a Device Programmatically

Step-by-step for an agent:

```bash
# Step 1: Add the device, capture the ID
RESULT=$(.venv/bin/python cli.py devices add \
  --type car --brand Toyota --model Camry \
  --purchase-price 3500000 --age 1 \
  --fuel hybrid --monthly-km 1500 --city mumbai \
  --json)
DEVICE_ID=$(echo $RESULT | python3 -c "import json,sys; print(json.load(sys.stdin)['device']['id'])")

# Step 2: Run analysis
.venv/bin/python cli.py devices analyse $DEVICE_ID --years 7 --json

# Step 3: Read the cached result later
.venv/bin/python cli.py devices show $DEVICE_ID --json
```

The `analysis_cache.result` field in the record contains the full AnalysisResult.

---

## 8. Storage

- File path: `data/devices.json` (relative to project root)
- Format: JSON with a top-level `"devices"` array of DeviceRecord objects
- Safe to read directly: yes — the file is plain UTF-8 JSON
- Writes are atomic (write to `.tmp` then `os.replace`) so the file is never corrupt mid-write
- No database, no migrations required

---

## 9. Supported Device Types

### Car (`device_type: "car"`)
Indian market model. Key inputs: `purchase_price`, `fuel_type`, `monthly_km`, `city`, `current_age_years`.

- **Depreciation:** Tiered by brand/segment with city multipliers. Accounts for age, km, number of owners, service history.
- **Fuel:** City-specific prices with 7% annual inflation. Covers petrol, diesel, CNG, EV (electricity), hybrid.
- **Insurance:** IRDAI-based IDV depreciation tables. Covers own-damage + third-party. Optional zero-dep add-on included by default.
- **Maintenance:** Bathtub-curve model by segment (hatchback / sedan / suv / luxury). Includes scheduled service + expected repairs.

### Phone (`device_type: "phone"`)
Four depreciation tiers based on Indian resale market:

| Tier | Brands |
|------|--------|
| `iphone` | Apple |
| `android_premium` | Samsung Galaxy S/Z, OnePlus, Pixel |
| `android_mid` | Realme, Xiaomi, Redmi mid-range |
| `android_budget` | Budget Android devices |

Operating costs: expected screen repair (probability-weighted by age), battery replacement (year 2-3), carrier plan (optional), accessories.

---

## 10. Extending

To add a new device type (e.g., `laptop`):

1. **Create `devices/laptop/`** with `profile.py` subclassing `DeviceProfile` from `devices/base.py`. Implement `resale_value(year)` and `annual_operating_costs(year)`.

2. **Register in `devices/registry.py`**: add a `"laptop"` entry to `DEVICE_REGISTRY` with `cls`, `label`, `fields`, and `cost_labels`.

3. **Wire up in `cli.py`**: add an `elif device_type == "laptop":` branch in `_build_profile()` to construct your new `LaptopDeviceProfile` from the fields dict.

The HTTP API in `dashboard/app.py` reads from the registry automatically and requires no changes for the device list or add endpoints — only the analysis branch may need updating if your field names differ from the defaults.
