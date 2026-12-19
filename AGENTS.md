# AGENTS.md — Device TCO Tracker
Agent interface contract. Read this before using the CLI or API.

---

## 1. Purpose

This tool calculates the Total Cost of Ownership (TCO) for physical devices (currently cars and smartphones) in the Indian market. It computes depreciation, operating costs, the cheapest year to sell (Equivalent Uniform Annual Cost, EUAC), and a **keep-or-replace verdict** for devices you already own. Devices are stored in a local JSON file and can be managed via a CLI or a Flask HTTP API.

---

## 2. Two Interfaces

| Interface | When to use | Server needed? |
|-----------|-------------|----------------|
| **CLI** (`cli.py`) | Agentic scripts, CI, headless environments | No |
| **HTTP API** (`dashboard/app.py`) | Browser UI, REST clients | Yes — run `python dashboard/app.py` first |

The CLI and HTTP API share the same storage (`data/devices.json`) and model layer. Both interfaces are always in sync. (Exception: with `PUBLIC_MODE=1` the HTTP store endpoints `/api/devices*` return 404; the browser UI keeps each visitor's devices in their own browser and uses only the stateless endpoints.)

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

**Car flags:** `--type car`, `--brand`, `--model`, `--purchase-price`, `--age`, `--fuel petrol|diesel|cng|ev|hybrid`, `--monthly-km`, `--city`, `--km` (odometer; if omitted it is estimated as age × 12,000 km and flagged `km_estimated`)

Validation: `--purchase-price` must be > 0 and `--age` ≥ 0 (exit code 1 otherwise).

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

JSON output (abridged — the full AnalysisResult is in §5):
```json
{
  "device": {"id": "...", "device_type": "car", ...},
  "optimal_hold_year": 8,
  "optimal_euac": 250000,
  "optimal_hold_year_band": {"low": 6, "high": 13},
  "optimal_at_limit": false,
  "summary": {"plan_cost": 1173926, "plan_cost_per_year": 250016, "already_lost": 275142, ...},
  "decision": {"verdict": "keep", "reason": "cheaper_to_keep", "sell_in_years": 10, ...},
  "year_by_year": [...],
  "euac": [...]
}
```

`--years` is *your plan* (used for `summary.plan_cost`). The best year is always searched over the device's whole useful life, so `optimal_hold_year` does not depend on `--years`.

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
  "recommendation": "<id1>",
  "decision": { "<Decision: keep <id1> or switch to <id2>>" }
}
```

`<id1>` is the device you own; `<id2>` is what you might switch to. Both must be the same type (car vs car, phone vs phone) — mixed types exit with code 1.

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
| `GET` | `/api/devices/<id>` | Get one device record |
| `PATCH` | `/api/devices/<id>` | Update `fields` of a stored device |
| `POST` | `/api/devices/<id>/analyse` | Run TCO analysis (+ `decision` for owned devices) |
| `POST` | `/api/device/tco` | One-shot analysis from a body (no storage) |
| `POST` | `/api/device/alternatives` | Same money, different car: new and used cars costing about what keeping this owned car costs |
| `POST` | `/api/device/switch-plan` | Switch plan: every buy-sell-buy rhythm for a car (new or owned) over 5–15 years |
| `POST` | `/api/device/compare` | Keep-or-switch between two devices |
| `GET` | `/api/catalog` | Car picker: brands → models → variants with today's ex-showroom price, fuel, gearbox |
| `GET` | `/api/device/types` | Field schema for the add form |
| `GET` | `/api/assumptions` | Adjustable assumptions (slider specs, good/bad spreads), backtest calibration summary, value tiers |
| `POST` | `/api/plan/range` | Good / likely / bad numbers for one car (body: device fields + `assumptions`, `holding_years`) |
| `POST` | `/api/plan/budget` | "How much car can I afford?" sweep (body: `monthly_budget`, `years`, `monthly_km`, `fuel`, `city`, `tier`, `assumptions`) |
| `GET` | `/api/backtest` | Held-out backtest points (asking price vs. estimate) + accuracy summary |

`POST /api/device/tco` takes `"validate": true` to run the same input checks as `POST /api/devices` (400 on bad input), and a replacement inline as `"replacement": {...fields}` (`replacement_id` only works with the local store).

`POST /api/device/alternatives` takes an owned car's fields (+ optional `assumptions`) and returns `keep`
(`cost_per_year`, `sell_now`, `keep_from[s]` = best cost per year of keeping it from year s, `value_by_year`),
`car`, and `candidates` from -40% to +30% of that cost: every new catalogue variant (on-road for the owner's city)
and every real used listing (asking + ₹5,000 transfer + road tax again if registered in another state), each with
`cost_best`/`best_hold`, `cost_at["3"|"5"|"7"|"10"]` = `{cost, years, value_after}`, `cash_needed`, `life_years`.
Costs are per year (EUAC, today's rupees); the screen filters by band, holding period, fuel, body etc.

`POST /api/device/switch-plan` takes a car's fields (new or owned, + optional `assumptions`, `horizon` in
5/8/10/12/15, default 10) and returns `plans`: keep yours `start` years (owned only), then the same car new
(`kind: "new"`) or `age_bought` 1–3 years old (`kind: "used"`, dealer asking price + ₹5,000 transfer) every
`every` years until the horizon. Each plan has `cost_per_year`/`per_month` (EUAC over the horizon, today's
rupees, the car held at the end counted at its value), `range` (good/bad), `vs_base`, `within_all`, `cars`,
`average_age`, `legs` (`from`, `to`, `buy`, `sell`, `topup`, `running`, `values`) and `cumulative` (net cost so far
by year). Highlights: `base_id` (keep each car as long as it may be driven), `cheapest_id`, `newest_id` (lowest
average car age within +5% of base), `best_new_id` (cheapest brand-new rhythm switching more often than base).
The no-claim bonus moves to the next car (`start_claim_free` in insurance, `ncb_years` on the profile).

`POST /api/device/tco` and `/api/devices/<id>/analyse` accept an optional `assumptions` object
(`resale`, `sell_discount`, `maintenance`, `insurance`, `fuel_inflation`, `discount_rate`; out-of-range
values are clamped). `/api/device/tco` with `"with_range": true` adds `range` (same shape as `/api/plan/range`).

`POST /api/devices` validates input and returns `400 {"error": "..."}` for: missing brand/model, price ≤ 0, age outside 0–40, negative km.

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
{"holding_years": 7, "replacement_id": "<optional id of a stored device to compare against>"}
```
Without `replacement_id` the device is compared with a new one of the same model.

Server settings come from environment variables: `PORT` (default 5050), `HOST` (default 127.0.0.1), `FLASK_DEBUG=1` to enable debug mode (off by default).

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
    "market_value_now": 924858,
    "starting_value": 924858,
    "is_owned": true,
    "life_years": 13,
    "end_of_life_age": 15.0,
    "past_end_of_life": false,
    "end_of_life_rule": "NCR petrol/CNG 15-year ban",
    "current_km": 24000,
    "km_estimated": true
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
  "optimal_hold_year_band": {"low": 2, "high": 5},
  "optimal_at_limit": false,
  "plan_exceeds_life": false,
  "holding_years": 7,
  "analysis_years": 13,
  "basis": "...",
  "summary": {
    "holding_years": 7,
    "plan_cost": 1173926,
    "plan_cost_per_year": 250016,
    "total_operating": 450000,
    "total_depreciation": 450000,
    "final_resale_value": 750000,
    "already_lost": 275142,
    "purchase_advantage": -275142
  },
  "decision": {
    "verdict": "keep | replace_now",
    "reason": "cheaper_to_keep | keep_to_end_of_life | cheaper_to_replace | end_of_life",
    "sell_in_years": 10,
    "life_years": 13,
    "current_cost_per_year": 232773,
    "replacement_cost_per_year": 269145,
    "replacement_best_hold": 12,
    "yearly_saving_by_keeping": 36372,
    "next_year_cost": 288429,
    "keep_from_year": [{"year": 0, "cost_per_year": 232773}, ...],
    "replacement": {"label": "a new Hyundai Creta", "price": 1400925, "is_new": true, "is_default": true, ...}
  }
}

`year_by_year` runs to `analysis_years` = max(your plan, remaining useful life). `decision` is present only for devices you already own (age > 0).
```

---

## 6. Interpreting Results

**EUAC / cost per year:** What owning the device costs per year if you sell after N years, in today's money (real discount rate 3.5%). Lower is better. For a device you already own, the starting point is what it is worth today, not what you paid: money already lost (`summary.already_lost`) is sunk and does not affect the advice.

**optimal_hold_year:** The N with the lowest cost per year, searched over the device's whole useful life. `optimal_hold_year_band` is the range within 5% of that minimum — the cost curve is usually flat there, so any year in the band is fine.

**Useful life:** A car's ends at its registration limit (NCR: diesel 10 years, petrol/CNG 15; otherwise 20). A phone's ends when software updates stop (by tier: iPhone 7 years, premium Android 6, mid 4, budget 3). Resale value drops as updates run out.

**decision:** Keep-or-replace. The current device's cost per year if kept from now (`keep_from_year`) is compared with the best cost per year of the replacement (default: the same model, new). `sell_in_years` is the first year keeping becomes dearer than replacing; `0` means replace now. Past end of life always means replace now.

**Resale values** are calibrated on real Spinny/Cars24 asking prices (`validation/calibration.json`), so the model predicts *dealer retail*; the owner's sale price is that minus `sell_discount` (default 12%, an assumption — not measured). On a held-out 30% of 1,127 listings (Dec 2026) the estimate was within ±20% of the asking price 76% of the time. Ranges (`range.scenarios.good/likely/bad`) are scenarios built from the assumptions, not statistical confidence intervals; the resale part of the spread is the backtest's p10–p90 error.

**Fuel:** Cash figures (`year_by_year`, `cumulative_tco`) include 7% a year fuel inflation. Cost per year and the decision use today's prices so inflation does not bias the answer.

**cost_breakdown:** Device-specific cost components for each year:
- Car: `fuel`, `insurance`, `maintenance`
- Phone: `screen_repair_expected`, `battery_replacement`, `plan`, `accessories`

**cumulative_tco:** Cash out (starting value minus resale, plus operating costs) if you sold at the end of year N. Not discounted.

**effective_annual_cost:** `cumulative_tco / years` — a simple average, not discounted.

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
- **Fuel:** City-specific prices; 7% annual inflation in cash figures only (decisions use today's prices). Covers petrol, diesel, CNG, EV (electricity), hybrid.
- **Insurance:** IRDAI-based IDV depreciation tables. Covers own-damage + third-party. Optional zero-dep add-on included by default.
- **Maintenance:** Bathtub-curve model by segment (hatchback / sedan / suv / luxury). Includes scheduled service + expected repairs.

### Phone (`device_type: "phone"`)
Four depreciation tiers based on the Indian resale market. The tier is picked from the **model name** (e.g. Galaxy S24 → premium, Galaxy A15 → budget, Redmi Note → mid), falling back to the brand:

| Tier | Examples | Software support |
|------|----------|------------------|
| `iphone` | Apple iPhone | 7 years |
| `android_premium` | Galaxy S/Z, Pixel, OnePlus numbered | 6 years |
| `android_mid` | Galaxy A5x, Redmi Note, Nord, Pixel a | 4 years |
| `android_budget` | Galaxy A0x/A1x/M, Redmi number series | 3 years |

Operating costs: expected screen repair (probability-weighted by age), battery replacement (year 2-3), carrier plan (optional), accessories.

---

## 10. Extending

To add a new device type (e.g., `laptop`):

1. **Create `devices/laptop/`** with `profile.py` subclassing `DeviceProfile` from `devices/base.py`. Implement `resale_value(year)` and `annual_operating_costs(year)`.

2. **Register in `devices/registry.py`**: add a `"laptop"` entry to `DEVICE_REGISTRY` with `cls`, `label`, `fields`, and `cost_labels`.

3. **Wire up in `devices/factory.py`**: add a branch to `build_profile()` that constructs your profile from the stored `fields` dict. The CLI and HTTP API both use this one function.

4. Optionally override `end_of_life_age()` (useful life) and `default_replacement()` (what "replace" means) so the keep-or-replace decision works for the new type.

The HTTP API reads from the registry automatically, so the add form and device list need no changes.
