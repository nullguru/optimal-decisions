# CLAUDE.md — Developer Guide

---

## 1. Project Overview

**decisions** is a device Total Cost of Ownership (TCO) tracker for the Indian market. It answers: "What does owning this car or phone actually cost per year, should I keep it or replace it, and when is the best time to sell?"

Key tech:
- **Flask** — browser UI server (`dashboard/app.py`, port 5050)
- **Click** — CLI for agentic/headless use (`cli.py`)
- **Plain JSON storage** — `data/devices.json`, no database
- **NumPy** — used only by visualisation helpers
- **Python venv** at `.venv/` — set up with `python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt`
- **pytest** — tests in `tests/`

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
│   ├── templates/index.html   # Single-page frontend markup
│   └── static/
│       ├── js/app.js          # Vanilla JS app (desktop + mobile)
│       ├── js/sw.js           # Service worker (served at /sw.js) — offline app shell
│       ├── css/style.css      # Styles; phone layout is the `max-width: 760px` block
│       ├── manifest.webmanifest # Makes the app installable on a phone's home screen
│       ├── icons/             # App icons (home screen, favicon)
│       └── vendor/            # Chart.js, bundled so no CDN is needed
├── devices/
│   ├── __init__.py            # Exports CarDeviceProfile, PhoneDeviceProfile
│   ├── base.py                # DeviceProfile ABC + calculate_device_tco() + euac_series()
│   ├── decision.py            # keep_or_replace(): the keep/replace verdict
│   ├── assumptions.py         # adjustable assumptions, good/likely/bad ranges, budget planner
│   ├── alternatives.py        # "same money, different car": new + used options vs. keeping yours
│   ├── journey.py             # switch plan: buy-sell-buy rhythms over 5–15 years vs. keeping each car
│   ├── factory.py             # build_profile(): stored fields → profile (used by CLI + API)
│   ├── registry.py            # DEVICE_REGISTRY dict mapping type → class + form schema
│   ├── car/
│   │   ├── catalog.json       # car picker: brands, models, variants with today's new price (CarWale)
│   │   ├── model_specs.json   # per model: segment, body, seats, real-world km/l (defaults; specs.py reads it)
│   │   ├── profile.py         # CarDeviceProfile — wires car sub-modules together
│   │   ├── depreciation.py    # Resale value curves by brand/segment/city (+ market calibration layer)
│   │   ├── fuel.py            # City fuel prices + inflation projection
│   │   ├── insurance.py       # IRDAI IDV tables + add-on premiums
│   │   ├── maintenance.py     # Bathtub-curve maintenance cost by segment
│   │   ├── scrappage.py       # NCR age bans, end_of_life(), scrappage outlook
│   │   ├── tco.py             # (legacy) old car TCO calculator — only /api/tco uses it
│   │   ├── comparison.py      # (legacy) old comparison — only /api/compare uses it
│   │   └── visualizations.py  # Matplotlib charts
│   └── phone/
│       ├── profile.py         # PhoneDeviceProfile
│       └── depreciation.py    # Tier tables, model→tier rules, software support years
├── validation/
│   ├── market.py              # fetch + parse real listings (Spinny API, Cars24) + CarWale new prices
│   ├── backtest.py            # fit calibration on 70%, score on held-out 30%, write report
│   ├── calibration.json       # fitted factors + resale band (read by the model and the UI)
│   ├── fixtures/market_listings.json  # the real listings used (with URLs and matched new price)
│   ├── BACKTEST.md            # latest backtest report (dated copies go to reports/, git-ignored)
│   └── reports/
├── tests/                     # pytest suite (engine, car, phone, decision, API, assumptions, backtest)
├── charts/                    # Pre-generated PNG charts (static, not updated by CLI)
└── indian-car-market-data.json # Reference data used by depreciation models
```

---

## 3. Running the Server

```bash
.venv/bin/python dashboard/app.py
# Server starts on http://localhost:5050
```

Environment variables: `PORT` (default 5050), `HOST` (default 127.0.0.1; use 0.0.0.0 to reach it from another device), `FLASK_DEBUG=1` for debug mode (off by default), `PUBLIC_MODE=1` for a public website (see below).

### Public website: each visitor's devices stay in their browser

The browser UI keeps devices in `localStorage` (`Devices` in `app.js`, key `od.devices.v1`, same record shape as
`data/devices.json`) and only sends inputs to the stateless calculators (`/api/device/tco` etc.). A saved
replacement goes inline as `replacement: {...}`, never as an id. With `PUBLIC_MODE=1` the shared store endpoints
(`/api/devices*`) return 404 and `replacement_id` is refused, so visitors can't see or change each other's data.
Without it (local use), the UI imports the server's devices into the browser once, and the CLI keeps using
`data/devices.json`.

### Car picker and shareable links

- **Car picker** (Add a car): brand → model → variant → year, from `devices/car/catalog.json` (served at
  `/api/catalog`): 41 models (incl. Jeep Compass), ~930 variants with today's ex-showroom price, fuel and gearbox from CarWale. It fills
  price paid, original new price, fuel, gearbox and age; "Not listed? Type it in" goes back to free text.
  Rebuild with `python -m validation.market catalog <raw_dir>` after a `fetch`.
- **Share**: the device page's Share button makes a link like `/#car?b=Hyundai&m=Creta&v=…&a=5.5&p=…&c=Delhi&h=5`
  (keys in `SHARE_KEYS`; `x` = changed assumptions as JSON). Everything is after the `#`, so it never reaches the
  server. Opening it recalculates the same answer for anyone, with no login; "Save to my list" keeps it. Phones use
  the system share sheet; desktop gets copy link + WhatsApp.

### In-browser beta (Claude artifact)

`beta/` builds the same app to run entirely in the browser, with no server: `cd beta && npm install && node build.mjs
--url <artifact link>` writes `beta/dist/` (git-ignored), which is uploaded as the artifact's files.
- The engine runs in **Pyodide 314.0.8** (Python 3.14 compiled to WebAssembly). `build.mjs` compiles `devices/`,
  `dashboard/app.py` and the calibration to bytecode *inside Pyodide* (optimize=2: no source, no docstrings) into
  `engine.json`, checks the compiled engine answers, and leaves out the raw market listings.
- `beta/flask_shim.py` stands in for Flask (Pyodide has none) so `app.py`'s routes run unchanged; `beta/bridge.py`
  dispatches them; `app.js` sends `api()` calls there when `window.PY_API` exists (`beta/beta.js`).
- Artifact pages may only fetch their own files and the host won't serve `.zip`, so Pyodide's files ship with the
  page and its standard library travels as base64 JSON, handed over as a `blob:` URL.
- Each signed-in person's cars go to the artifact database (`data/users/<id>/dev-*`); people who can't write there
  (outside the organisation, unless invited as Editor) keep them in their browser. Share = a `shares/<id>` snapshot
  opened with `#s-<id>`.

The Flask server serves the browser UI and REST API. It does NOT need to be running for CLI commands.

### Using it on a phone

The dashboard has a mobile layout (≤760px wide) and can be installed as an app:

1. Run the server so your phone can reach it: `HOST=0.0.0.0 .venv/bin/python dashboard/app.py`
2. On the phone (same Wi-Fi), open `http://<your-computer's-IP>:5050`
3. **iPhone/iPad:** Safari → Share → *Add to Home Screen*. **Android:** Chrome → ⋮ → *Install app* / *Add to Home screen*.

It then opens full-screen with its own icon. Offline caching (the service worker) and Android's install prompt need HTTPS, or `localhost`; over plain `http://` on your LAN the home-screen icon still works but needs the server to be reachable.

### Mobile design notes

- Phone layout = everything inside `@media (max-width: 760px)` in `style.css`. Above that width (iPad, desktop) the sidebar layout is used.
- On phones the page scrolls as a whole; the title bar (back arrow + screen title) and the bottom tab bar are sticky/fixed and respect safe areas (notches).
- Screens push browser history (`#device/<id>`, `#compare`, `#ban-check`, `#plan`, shared `#car?…`), so the phone's back gesture works and links open the right screen.
- Device page = answer first: the verdict card (`headlineHTML`) holds the advice plus three tiles (owned: sell today /
  keeping it per month / a new one per month; new: all-in per month / on-road price / worth at the end). Ranges come
  from the scenarios, sorted low–high (`scenarioSpan`): for an owned car the "good" resale case also raises today's
  value, so it isn't always the cheaper one. Everything else sits in the folded "Show the working" (`#device-working`);
  charts draw when it opens.
- **Same money, different car** (`#alternatives/<id>`, teaser on an owned car's page): `devices/alternatives.py`
  costs every new catalogue variant and every real used listing *for this owner* (their city's age limits, km,
  assumptions) and compares each one's cost per year with keeping their car (`keep_or_replace`'s
  `current_cost_per_year`). Used listings: value curve anchored to the asking price (listings 0.7–1.4× the model are
  dropped as mismatched), +₹5,000 transfer, + road tax again if registered in another state, one more owner. The
  screen filters client-side (band −10%…+5% by default, keep the next one 3/5/7/10 yrs or best, switch now or in a
  later year using `keep_from[s]`), hides used cars older than yours and your own model unless newer, and charts
  "keeping yours from year s" against the picked car to show when a switch pays. Model defaults (segment, body,
  seats, real-world km/l) come from `devices/car/model_specs.json`. EVs are left out (no EV resale curve).
- **Switch plan** (`#switch-plan/<id>`, teaser on every car's page): `devices/journey.py` costs every rhythm over a
  horizon (default 10 yrs): the same car new every k years, or 1–3 years old every k years, after keeping an owned
  car s years. Cost per year = EUAC over the horizon (car held at the end counted at its value), compared with the
  base plan (keep each car as long as it may be driven). Plans whose last car would be kept under half the rhythm
  are left out. Brand-new switching pays on-road charges again each time, so it usually costs +10–30%; a nearly-new
  rhythm often matches the base plan with a car half as old on average. The no-claim bonus carries to the next car.
- Plan a car → "Price a specific car": catalogue picker → all-in per month vs. the budget, with a link to the full
  breakdown (a `#car?…` link with `cr=true` for on-road costs).
- Device page on phones: controls fold into one summary line, the value explainer is folded, the sell-in table becomes a tappable list, and unsaved changes show a save bar above the tab bar.
- When you change `app.js`, `style.css` or `sw.js`, restart the server: file URLs carry a hash of their contents (`ASSET_VERSION` in `app.py`) so phones pick up the new version.

---

## 4. Using the CLI

```bash
# Show all commands
.venv/bin/python cli.py --help

# Add a car
.venv/bin/python cli.py devices add \
  --type car --brand Hyundai --model Creta \
  --purchase-price 1200000 --age 2 \
  --fuel petrol --monthly-km 1200 --city delhi --km 30000
# (--km is optional; without it the odometer is estimated as age × 12,000 km)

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

**Step 3 — Wire up in `devices/factory.py`**

In `build_profile()`, add a branch (the CLI and the API both call this):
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

The Flask API picks up the new type from the registry for the add form and listing. To get a keep-or-replace verdict, also override `end_of_life_age()` (useful life in years of age) and `default_replacement()` (usually the same model, new) on the profile.

---

## 6. Key Design Decisions

**Why JSON not SQLite?**
Simplicity and replaceability. The data file is human-readable, trivially backed up, and can be replaced with a real database later by swapping only `dashboard/store.py`. No ORM, no migrations, no schema drift.

**Why a separate CLI and server?**
Agent access. An AI agent or CI script should not need to spin up a web server to query or update device data. The CLI provides a stable, scriptable interface using the same model layer.

**Why `DeviceProfile` ABC?**
Extensibility. The generic `calculate_device_tco()` engine in `devices/base.py` works with any device that implements `resale_value()` and `annual_operating_costs()`. Adding a new device type requires zero changes to the engine or the storage layer.

**Why EUAC over simple average cost?**
EUAC spreads the cost of owning for N years into an equal yearly amount in today's money, so different holding periods can be compared. It uses a *real* discount rate of 3.5% (`DEFAULT_DISCOUNT_RATE` in `devices/base.py`) because all prices are in today's rupees.

**Rules the engine follows (keep these true when changing the model):**
- *Sunk cost:* an owned device starts from its market value today, not its purchase price. What was already lost is reported (`summary.already_lost`) but never affects advice.
- *Horizon-independent:* the best sell year is searched over the device's whole useful life (`life_years()`), not the user's plan, so changing the plan slider never moves the answer.
- *Useful life:* cars end at the registration limit (NCR diesel 10, NCR petrol/CNG 15, else 20); phones end when software support ends.
- *Fuel:* 7% inflation appears in cash figures only; costs per year and decisions use today's prices. EVs use electricity tariffs (80% home, 20% public charging).
- *Resale:* calibrated to dealer asking prices; what the owner gets = that × (1 − `sell_discount`). A car's projected value never rises with age, and what the owner gets is capped at today's ex-showroom price of the same car.
- *Ranges:* good / likely / bad cases come from the adjustable assumptions in `devices/assumptions.py`; they are scenarios, not confidence intervals.
- *Keep or replace* (`devices/decision.py`): keep while the cost of keeping from year s is below the replacement's best cost per year; replace now if past end of life.

---

## 7. Data File

- Path: `data/devices.json`
- Safe to read directly — plain UTF-8 JSON, always valid (atomic writes)
- Schema: `{"devices": [<DeviceRecord>, ...]}`
- Each `DeviceRecord` has: `id`, `device_type`, `brand`, `model`, `added_at`, `fields`, `analysis_cache`
- `fields` stores the device-specific inputs used to reconstruct the profile for re-analysis
- `analysis_cache` is `null` until `devices analyse` is run; then stores the full TCO result

---

## 8. Testing

```bash
.venv/bin/python -m pytest -q          # unit + API tests (uses a temp store, never touches data/)
.venv/bin/python cli.py validate backtest --check   # score the model on held-out real listings
```

### Backtest and calibration

The resale model is checked against real used-car listings:

1. `python -m validation.market fetch <raw_dir>` downloads Spinny (API, 5 cities × 5 pages), Cars24 model pages
   and CarWale new-car pages into `<raw_dir>` (needs www.cars24.com, api.spinny.com, www.carwale.com allowed).
2. `python -m validation.market build <raw_dir>` matches every listing to the closest variant on sale today
   (same fuel and gearbox, most trim words in common) and writes `validation/fixtures/market_listings.json`.
3. `cli.py validate backtest` (or `python -m validation.backtest`) fits an age curve, brand-tier and per-model
   factors on a stable 70% split, scores the other 30%, writes `validation/calibration.json` and a report.

Conventions: everything is in today's rupees (today's new price vs. today's asking price). Asking prices are dealer
retail; the owner's sale price applies `sell_discount` (default 12%, adjustable, not measured). The NCR age rules
follow the registration RTO, not the listing city. Refit when the data is refreshed; tests guard that the calibration
beats the raw model on the held-out set.

### Smoke test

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

All steps should complete without Python errors. The `tco --json` commands should return a JSON object with `optimal_hold_year`, `optimal_euac` and (for an owned device, `--age` > 0) `decision` keys.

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
