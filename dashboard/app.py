"""
Flask backend for Device Decision Dashboard.
Serves the UI and provides JSON API endpoints for calculations.

Endpoints:
  /api/device/tco      - generic TCO for any device type
  /api/device/compare  - compare keep vs. replace for any device
  /api/device/types    - list supported device types and their input fields
  /api/resale          - car-specific (legacy, preserved)
  /api/tco             - car-specific (legacy, preserved)
  /api/compare         - car-specific (legacy, preserved)
"""

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import hashlib

from flask import Flask, render_template, jsonify, request, Response, send_from_directory

from devices.car.tco import CarProfile, calculate_tco
from devices.car.depreciation import (
    calculate_resale_value, resale_value_over_years, get_brand_tier,
    BRAND_TIERS, MODEL_OVERRIDES,
)
from devices.car.insurance import calculate_annual_insurance, insurance_cost_over_years
from devices.car.maintenance import (
    total_annual_maintenance, maintenance_cost_over_years,
    SEGMENT_DATA, guess_segment,
)
from devices.car.fuel import get_fuel_price, fuel_cost_projected, FALLBACK_PRICES
from devices.car.comparison import (
    optimal_sell_year, side_by_side_comparison, break_even_analysis,
    marginal_cost_of_keeping,
)
from devices import calculate_device_tco, DEVICE_REGISTRY
from devices.decision import keep_or_replace
from devices.alternatives import find_alternatives
from devices.journey import switch_plan
from devices import assumptions
from devices.factory import build_profile
from devices.car.depreciation import estimate_odometer
from store import (
    get_all_devices, get_device, add_device, save_analysis, delete_device,
    update_device_fields,
)

app = Flask(__name__)


def _build_car_profile(data: dict) -> CarProfile:
    """Build a CarProfile from request JSON."""
    return CarProfile(
        purchase_price=float(data.get("purchase_price", 0)),
        brand=data.get("brand", ""),
        model=data.get("model", ""),
        variant=data.get("variant", ""),
        fuel_type=data.get("fuel_type", "petrol"),
        engine_cc=int(data.get("engine_cc", 1200)),
        segment=data.get("segment", ""),
        transmission=data.get("transmission", "manual"),
        mileage_kmpl=float(data.get("mileage_kmpl", 15)),
        monthly_km=float(data.get("monthly_km", 1000)),
        city=data.get("city", "delhi"),
        registration_city=data.get("registration_city", "") or data.get("city", "delhi"),
        bs_norm=data.get("bs_norm", "BS6"),
        num_owners=int(data.get("num_owners", 1)),
        current_age_years=float(data.get("current_age_years", 0)),
        current_km=float(data.get("current_km", 0)),
        service_history=data.get("service_history", "authorized"),
        has_extended_warranty=data.get("has_extended_warranty", False),
        insurance_addons=data.get("insurance_addons", ["zero_dep"]),
        original_ex_showroom=float(data.get("original_ex_showroom", 0)),
        current_idv=float(data.get("current_idv", 0)),
    )


# ── Pages ─────────────────────────────────────────────────────────────────────

_STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
_SHELL_FILES = ["css/style.css", "js/app.js", "vendor/chart.umd.min.js"]


def _asset_version() -> str:
    """Short hash of the app shell, so browsers and the service worker pick up new versions."""
    h = hashlib.sha1()
    for rel in _SHELL_FILES + ["js/sw.js", "manifest.webmanifest"]:
        try:
            with open(os.path.join(_STATIC, rel), "rb") as fh:
                h.update(fh.read())
        except OSError:      # the in-browser beta ships the engine without the static files
            pass
    return h.hexdigest()[:10]


ASSET_VERSION = _asset_version()

# Public mode (a website with many visitors): the shared JSON store is switched off, so
# nobody can read or change anyone else's devices. Each browser keeps its own devices
# (localStorage) and only sends inputs to the stateless calculators. Local use and the
# CLI keep the store. PUBLIC_MODE=1 python dashboard/app.py
PUBLIC_MODE = os.environ.get("PUBLIC_MODE") == "1"


@app.before_request
def _guard_store():
    if PUBLIC_MODE and request.path.startswith("/api/devices"):
        return jsonify({"error": "Not available on the public site."}), 404


@app.route("/")
def index():
    return render_template("index.html", v=ASSET_VERSION, server_store=not PUBLIC_MODE)


@app.route("/manifest.webmanifest")
def manifest():
    resp = send_from_directory(_STATIC, "manifest.webmanifest", mimetype="application/manifest+json")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


@app.route("/sw.js")
def service_worker():
    # Served from the site root so it can control every page.
    with open(os.path.join(_STATIC, "js", "sw.js"), encoding="utf-8") as fh:
        body = fh.read().replace("__VERSION__", ASSET_VERSION)
    resp = Response(body, mimetype="application/javascript")
    resp.headers["Cache-Control"] = "no-cache"
    return resp


# ── API: Reference Data ───────────────────────────────────────────────────────

@app.route("/api/reference")
def reference_data():
    """Return brand tiers, segments, cities, etc. for populating dropdowns."""
    brands = []
    for tier_name, tier_data in BRAND_TIERS.items():
        for brand in tier_data["brands"]:
            brands.append({"name": brand.title(), "tier": tier_name})

    segments = [
        {"key": k, "label": k.replace("_", " ").title(), "examples": v["examples"]}
        for k, v in SEGMENT_DATA.items()
    ]

    cities = sorted(set(FALLBACK_PRICES["petrol"].keys()) - {"default"})

    from devices.market import get_market
    states = sorted(
        get_market("india")._onroad().get("road_tax_by_state", {}).keys()
    )

    return jsonify({
        "brands": brands,
        "segments": segments,
        "cities": [c.title() for c in cities],
        "fuel_types": ["Petrol", "Diesel", "CNG", "EV", "Hybrid"],
        "transmissions": ["Manual", "Automatic"],
        "states": [s.replace("_", " ").title() for s in states],
        "markets": ["india"],
    })


# ── API: Resale Value ─────────────────────────────────────────────────────────

@app.route("/api/resale", methods=["POST"])
def api_resale():
    data = request.json
    car = _build_car_profile(data)
    age = float(data.get("current_age_years", 0) or 0)
    km, km_estimated = estimate_odometer(
        age, float(data.get("current_km", 0) or 0), float(data.get("monthly_km", 1000) or 1000) * 12)
    # Use original_ex_showroom as the depreciation baseline (handles 2nd owner / IDV back-calc)
    result = calculate_resale_value(
        purchase_price=car.original_ex_showroom,
        age_years=age,
        km_driven=km,
        brand=data.get("brand", ""),
        model=data.get("model", ""),
        fuel_type=data.get("fuel_type", "petrol"),
        num_owners=int(data.get("num_owners", 1)),
        registration_city=data.get("registration_city", ""),
        bs_norm=data.get("bs_norm", "BS6"),
        service_history=data.get("service_history", "authorized"),
        accident_history=data.get("accident_history", False),
        major_accident=data.get("major_accident", False),
        repainted_panels=int(data.get("repainted_panels", 0)),
        flood_damage=data.get("flood_damage", False),
    )
    result["km_used"] = round(km)
    result["km_estimated"] = km_estimated
    # Add context about which prices were used
    result["price_context"] = {
        "your_purchase_price": car.purchase_price,
        "original_ex_showroom_used": round(car.original_ex_showroom),
        "current_idv_provided": car.current_idv if car.current_idv > 0 else None,
        "ex_showroom_source": (
            "provided" if float(data.get("original_ex_showroom", 0)) > 0
            else "back-calculated from IDV" if car.current_idv > 0
            else "same as purchase price (1st owner)"
        ),
    }
    return jsonify(result)


# ── API: Full TCO Analysis ────────────────────────────────────────────────────

@app.route("/api/tco", methods=["POST"])
def api_tco():
    data = request.json
    car = _build_car_profile(data)
    holding_years = int(data.get("holding_years", 10))
    result = calculate_tco(car, holding_years=holding_years)
    return jsonify(result)


# ── API: Comparison ───────────────────────────────────────────────────────────

@app.route("/api/compare", methods=["POST"])
def api_compare():
    data = request.json
    current = _build_car_profile(data["current_car"])
    new = _build_car_profile(data["new_car"])
    max_years = int(data.get("max_years", 12))

    tco_current = calculate_tco(current, holding_years=max_years)
    tco_new = calculate_tco(new, holding_years=max_years)
    switch = optimal_sell_year(current, new, max_years)
    comparison = side_by_side_comparison(current, new, max_years)

    sell_yr = switch["optimal_sell_year"] or tco_current["optimal_hold_year"]
    be = break_even_analysis(current, new, sell_yr, max_years + 3)

    return jsonify({
        "current_tco": tco_current,
        "new_tco": tco_new,
        "switch_analysis": switch,
        "comparison": comparison,
        "break_even": be,
    })


# ── API: Fuel Price ───────────────────────────────────────────────────────────

@app.route("/api/fuel-price")
def api_fuel_price():
    fuel_type = request.args.get("fuel_type", "petrol")
    city = request.args.get("city", "delhi")
    price = get_fuel_price(fuel_type, city)
    return jsonify({"fuel_type": fuel_type, "city": city, "price": price})


# ── API: Car picker catalogue ─────────────────────────────────────────────────

_CATALOG = {}


@app.route("/api/catalog")
def api_catalog():
    """Brands, models and variants on sale today with ex-showroom prices (the car picker)."""
    if "body" not in _CATALOG:
        import json
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "devices", "car", "catalog.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except OSError:
            data = {"as_of": None, "brands": []}
        _CATALOG["body"] = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
    resp = Response(_CATALOG["body"], mimetype="application/json")
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


# ── API: Car — On-road price & Variant ranking ────────────────────────────────

@app.route("/api/car/onroad-price", methods=["POST"])
def api_onroad_price():
    """Build the on-road price for a new car."""
    from devices.car.onroad import build_on_road_price
    data = request.json or {}
    result = build_on_road_price(
        ex_showroom=float(data.get("ex_showroom", 0)),
        state=data.get("state", ""),
        fuel_type=data.get("fuel_type", "petrol"),
        engine_cc=int(data.get("engine_cc", 1200)),
        city=data.get("city", ""),
        market=data.get("market", "india"),
    )
    return jsonify(result)


@app.route("/api/car/scrappage", methods=["POST"])
def api_scrappage():
    """End-of-life / scrappage outlook for a car (the acquisition wedge)."""
    from devices.car.scrappage import scrappage_outlook
    data = request.json or {}
    out = scrappage_outlook(
        original_price=float(data.get("original_price", data.get("purchase_price", 0))),
        brand=data.get("brand", ""), model=data.get("model", ""),
        fuel_type=data.get("fuel_type", "diesel"), city=data.get("city", ""),
        current_age_years=float(data.get("current_age_years", 0)),
        current_km=float(data.get("current_km", 0)),
        num_owners=int(data.get("num_owners", 1)),
    )
    return jsonify(out)


@app.route("/api/car/variant-rank", methods=["POST"])
def api_variant_rank():
    """Rank a model's variants by true cost of ownership."""
    from devices.car.variants import rank_variants
    data = request.json or {}
    variants = data.get("variants", [])
    if not variants:
        return jsonify({"error": "variants list is required"}), 400
    base = {
        "brand": data.get("brand", ""),
        "model": data.get("model", ""),
        "fuel_type": data.get("fuel_type", "petrol"),
        "city": data.get("city", "delhi"),
        "engine_cc": int(data.get("engine_cc", 1200)),
        "monthly_km": float(data.get("monthly_km", 1000)),
    }
    result = rank_variants(base, variants,
                           holding_years=int(data.get("holding_years", 7)),
                           market=data.get("market", "india"))
    return jsonify(result)


@app.route("/api/market/status")
def api_market_status():
    """Reference-cache freshness/counts — no network."""
    try:
        from scrapers import cache as cache_mod
        c = cache_mod.load_cache()
        return jsonify({
            "generated_at": c.get("generated_at"),
            "new_cars": len(c.get("new_cars", {})),
            "used_listings": len(c.get("used_listings", [])),
            "source_health": c.get("source_health", {}),
        })
    except Exception as e:
        return jsonify({"error": str(e), "available": False})


# ── API: Generic Device Endpoints ────────────────────────────────────────────

@app.route("/api/device/types")
def api_device_types():
    """Return all supported device types with their input field schemas."""
    return jsonify({
        key: {
            "label": entry["label"],
            "icon": entry["icon"],
            "fields": entry["fields"],
            "cost_labels": entry["cost_labels"],
            "model_placeholder": entry.get("model_placeholder", ""),
            "brand_suggestions": entry.get("brand_suggestions", []),
        }
        for key, entry in DEVICE_REGISTRY.items()
    })


def _build_device_profile(device_type: str, data: dict):
    """Build any DeviceProfile subclass from a flat request dict."""
    return build_profile(device_type, data)


def _full_analysis(device, holding_years: int, replacement=None, settings=None) -> dict:
    """TCO curve plus the keep-or-replace answer (for owned devices)."""
    s = assumptions.clean(settings)
    assumptions.apply(device, s)
    if replacement is not None:
        assumptions.apply(replacement, s)
    result = calculate_device_tco(device, holding_years=holding_years, discount_rate=s["discount_rate"])
    result["decision"] = (keep_or_replace(device, replacement, discount_rate=s["discount_rate"])
                          if device.is_owned else None)
    result["assumptions"] = s
    return result


def _replacement_from(data: dict):
    """Optional replacement device: {"replacement": {...fields...}} or a stored id."""
    rep = data.get("replacement")
    rep_id = data.get("replacement_id")
    if rep_id:
        if PUBLIC_MODE:
            raise ValueError("Send the replacement's details, not an id.")
        record = get_device(rep_id)
        if record is None:
            raise ValueError("Replacement device not found")
        rep = dict(record.get("fields", {}), brand=record["brand"], model=record["model"],
                   device_type=record["device_type"])
    if not rep:
        return None
    return build_profile(rep.get("device_type", data.get("device_type", "car")), rep)


@app.route("/api/device/tco", methods=["POST"])
def api_device_tco():
    """
    Generic TCO analysis for any device type.

    Request body:
      { "device_type": "car" | "phone" | ..., "holding_years": 5, ...device fields... }
    """
    data = request.get_json(silent=True) or {}
    device_type = data.get("device_type", "car")

    try:
        holding_years = _int_in(data, "holding_years", 5, 1, 30)
        if data.get("validate"):
            fields = {k: v for k, v in data.items() if k not in ("device_type", "brand", "model")}
            error = _validate_device(device_type, str(data.get("brand", "")).strip(),
                                     str(data.get("model", "")).strip(), fields)
            if error:
                raise ValueError(error)
        device = _build_device_profile(device_type, data)
        replacement = _replacement_from(data)
    except (ValueError, KeyError, TypeError) as e:
        return jsonify({"error": str(e)}), 400

    result = _full_analysis(device, holding_years, replacement, data.get("assumptions"))
    if data.get("with_range"):
        # Good / likely / bad numbers for the plan, under the same assumptions.
        result["range"] = assumptions.plan_range(device_type, data, data.get("assumptions"), holding_years)
    return jsonify(result)


@app.route("/api/device/compare", methods=["POST"])
def api_device_compare():
    """
    Compare keeping the current device vs. replacing with a new one.

    Request body:
      {
        "current": { "device_type": "phone", ...fields... },
        "replacement": { "device_type": "phone", ...fields... },
        "holding_years": 5
      }

    Returns TCO for both, plus the annualized cost difference at each year,
    and the crossover year where switching saves money.
    """
    data = request.json
    holding_years = int(data.get("holding_years", 5))

    try:
        current = _build_device_profile(
            data["current"]["device_type"], data["current"]
        )
        replacement = _build_device_profile(
            data["replacement"]["device_type"], data["replacement"]
        )
    except (ValueError, KeyError) as e:
        return jsonify({"error": str(e)}), 400

    tco_current = calculate_device_tco(current, holding_years=holding_years)
    tco_replacement = calculate_device_tco(replacement, holding_years=holding_years)
    decision = keep_or_replace(current, replacement)

    current_resale_now = tco_current["device"]["market_value_now"]
    switch_cost = replacement.purchase_price - current_resale_now

    if decision["verdict"] == "replace_now":
        recommendation = "Switch now: the replacement costs less per year than keeping the current device."
    elif decision["sell_in_years"] is not None:
        recommendation = (f"Keep the current device for about {decision['sell_in_years']} more year(s), "
                          f"then switch.")
    else:
        recommendation = "Keep the current device for the rest of its useful life: switching doesn't pay off."

    return jsonify({
        "current_tco": tco_current,
        "replacement_tco": tco_replacement,
        "decision": decision,
        "switch_cost_now": round(switch_cost),
        "current_resale_now": current_resale_now,
        "crossover_year": decision["sell_in_years"],
        "recommendation": recommendation,
    })


# ── API: Device Store ─────────────────────────────────────────────────────────

@app.route("/api/devices", methods=["GET"])
def api_list_devices():
    """List all stored devices (with analysis_cache included)."""
    return jsonify({"devices": get_all_devices()})


@app.route("/api/devices", methods=["POST"])
def api_add_device():
    """
    Add a device to the store.

    Body: { device_type, brand, model, ...fields }
    All body fields except device_type/brand/model are stored in fields.
    """
    data = request.json or {}
    device_type = data.get("device_type", "car")
    brand = str(data.get("brand", "")).strip()
    model = str(data.get("model", "")).strip()
    # Store everything else in fields
    fields = {k: v for k, v in data.items() if k not in ("device_type", "brand", "model")}
    error = _validate_device(device_type, brand, model, fields)
    if error:
        return jsonify({"error": error}), 400
    record = add_device(device_type, brand, model, fields)
    return jsonify(record), 201


def _validate_device(device_type: str, brand: str, model: str, fields: dict):
    """Return an error message for bad input, or None."""
    if device_type not in DEVICE_REGISTRY:
        return f"Unknown device type '{device_type}'."
    if not brand or not model:
        return "Brand and model are required."
    try:
        price = float(fields.get("purchase_price") or 0)
        age = float(fields.get("current_age_years") or 0)
        km = float(fields.get("current_km") or 0)
    except (TypeError, ValueError):
        return "Price, age and odometer must be numbers."
    if price <= 0:
        return "Enter the price you paid."
    if age < 0 or age > 40:
        return "Age must be between 0 and 40 years."
    if km < 0:
        return "Odometer can't be negative."
    try:
        build_profile(device_type, dict(fields, brand=brand, model=model))
    except (ValueError, TypeError) as e:
        return str(e)
    return None


@app.route("/api/devices/<device_id>", methods=["GET"])
def api_get_device(device_id):
    """Return a single device (with cached analysis if present)."""
    record = get_device(device_id)
    if record is None:
        return jsonify({"error": "Device not found"}), 404
    return jsonify(record)


@app.route("/api/devices/<device_id>", methods=["PATCH"])
def api_update_device(device_id):
    """Merge new field values into a stored device (used by live what-if Save)."""
    data = request.json or {}
    fields = {k: v for k, v in data.items() if k not in ("device_type", "brand", "model", "id")}
    record = update_device_fields(device_id, fields)
    if record is None:
        return jsonify({"error": "Device not found"}), 404
    return jsonify(record)


@app.route("/api/devices/<device_id>", methods=["DELETE"])
def api_delete_device(device_id):
    """Delete a device from the store."""
    if not delete_device(device_id):
        return jsonify({"error": "Device not found"}), 404
    return jsonify({"deleted": True})


@app.route("/api/devices/<device_id>/analyse", methods=["POST"])
def api_analyse_device(device_id):
    """
    Run TCO analysis for the stored device, cache the result, and return it.

    Body: { "holding_years": 5 }
    """
    record = get_device(device_id)
    if record is None:
        return jsonify({"error": "Device not found"}), 404

    data = request.json or {}
    holding_years = int(data.get("holding_years", 5))

    # Merge stored fields with device_type for profile building
    profile_data = dict(record.get("fields", {}))
    profile_data.setdefault("brand", record["brand"])
    profile_data.setdefault("model", record["model"])

    try:
        device = _build_device_profile(record["device_type"], profile_data)
        replacement = _replacement_from(data)
    except (ValueError, KeyError, TypeError) as e:
        return jsonify({"error": str(e)}), 400

    result = _full_analysis(device, holding_years, replacement, data.get("assumptions"))
    save_analysis(device_id, holding_years, result)
    return jsonify(result)


# ── API: Assumptions, ranges and the budget planner ──────────────────────────

@app.route("/api/assumptions")
def api_assumptions():
    """Adjustable assumptions (slider specs), their good/bad spreads, and value tiers."""
    out = assumptions.describe()
    out["value_tiers"] = assumptions.VALUE_TIERS
    return jsonify(out)


_BACKTEST_CACHE = {}


@app.route("/api/backtest")
def api_backtest():
    """Held-out backtest points (real asking price vs. our estimate) for the accuracy chart."""
    if "body" not in _BACKTEST_CACHE:
        from validation import backtest
        cal = assumptions.load_calibration()
        try:
            data = backtest.load()
        except OSError:
            return jsonify({"available": False})
        points = []
        for l in data["listings"]:
            if not backtest.is_test(l):
                continue
            pred = backtest.predict(l, calibrated=True)
            points.append({
                "label": "%s %s %s" % (l["year"], l["brand"].title(), l["model"].title()),
                "variant": l["variant"], "source": l["source"], "url": l["url"],
                "age": l["age_years"], "km": l["km_driven"], "city": l["city"],
                "actual": l["asking_price"], "predicted": round(pred),
                "new_price": l["original_ex_showroom"],
            })
        _BACKTEST_CACHE["body"] = {
            "available": True, "as_of": data.get("as_of"),
            "summary": {k: cal.get(k) for k in ("n_listings", "n_test", "holdout_before",
                                                "holdout_after", "resale_band", "basis")},
            "points": points,
        }
    return jsonify(_BACKTEST_CACHE["body"])


def _int_in(data, key, default, lo, hi):
    try:
        v = int(float(data.get(key, default)))
    except (TypeError, ValueError):
        raise ValueError(f"{key} must be a number")
    if not lo <= v <= hi:
        raise ValueError(f"{key} must be between {lo} and {hi}")
    return v


@app.route("/api/device/alternatives", methods=["POST"])
def api_device_alternatives():
    """
    Same money, different car: new and used cars whose cost per year is close to keeping this one.

    Request body: the owned car's fields (brand, model, fuel_type, current_age_years, city, ...)
    plus optional "assumptions". The screen filters the returned candidates itself.
    """
    data = request.get_json(silent=True) or {}
    try:
        if data.get("device_type", "car") != "car":
            raise ValueError("Alternatives are worked out for cars only.")
        return jsonify(find_alternatives(data, data.get("assumptions")))
    except (ValueError, KeyError, TypeError) as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/device/switch-plan", methods=["POST"])
def api_device_switch_plan():
    """
    Switch plan: every buy-sell-buy rhythm for this car over a horizon (default 10 years).

    Request body: the car's fields (new or owned) plus optional "assumptions" and "horizon".
    """
    data = request.get_json(silent=True) or {}
    try:
        if data.get("device_type", "car") != "car":
            raise ValueError("Switch plans are worked out for cars only.")
        horizon = int(float(data.get("horizon") or 10))
        return jsonify(switch_plan(data, data.get("assumptions"), horizon))
    except (ValueError, KeyError, TypeError) as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/plan/range", methods=["POST"])
def api_plan_range():
    """Good / likely / bad numbers for one device under the given assumptions."""
    data = request.get_json(silent=True) or {}
    try:
        device_type = data.get("device_type", "car")
        years = _int_in(data, "holding_years", 5, 1, 20)
        if float(data.get("purchase_price") or 0) <= 0:
            raise ValueError("purchase_price must be more than 0")
        return jsonify(assumptions.plan_range(device_type, data, data.get("assumptions"), years))
    except ValueError as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/plan/budget", methods=["POST"])
def api_plan_budget():
    """Monthly all-in cost vs. new-car price, and the price range a budget fits."""
    data = request.get_json(silent=True) or {}
    try:
        years = _int_in(data, "years", 7, 1, 15)
        km = _int_in(data, "monthly_km", 1000, 100, 10000)
        budget = data.get("monthly_budget")
        budget = float(budget) if budget not in (None, "") else None
        if budget is not None and budget <= 0:
            raise ValueError("monthly_budget must be more than 0")
        fuel = str(data.get("fuel_type", "petrol")).lower()
        if fuel not in ("petrol", "diesel", "cng", "ev", "hybrid"):
            raise ValueError("fuel_type must be petrol, diesel, cng, ev or hybrid")
        return jsonify(assumptions.budget_sweep(
            fuel=fuel, city=str(data.get("city", "delhi")).lower(), monthly_km=km, years=years,
            tier=str(data.get("tier", "good")), monthly_budget=budget,
            settings=data.get("assumptions"), state=str(data.get("state", ""))))
    except (TypeError, ValueError) as e:
        return jsonify({"error": str(e)}), 400


if __name__ == "__main__":
    # Debug mode lets anyone who can reach the server run code via the
    # debugger, so it's opt-in: FLASK_DEBUG=1 python dashboard/app.py
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1",
            host=os.environ.get("HOST", "127.0.0.1"),
            port=int(os.environ.get("PORT", 5050)))
