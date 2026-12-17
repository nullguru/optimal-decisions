"""
decisions CLI — agentic interface for the Device TCO Tracker.

Usage:
  python cli.py devices list
  python cli.py devices add --type car --brand Hyundai --model Creta ...
  python cli.py devices show <id>
  python cli.py devices delete <id>
  python cli.py devices analyse <id> [--years N] [--json]
  python cli.py tco --type car|phone [--years N] [--json] ...
  python cli.py compare <id1> <id2> [--years N] [--json]
"""

import os
import sys
import json as _json_mod
import click

# Ensure project root is importable regardless of cwd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from dashboard.store import (
    get_all_devices, get_device, add_device, delete_device, save_analysis
)
from devices.base import calculate_device_tco
from devices.decision import keep_or_replace
from devices.factory import build_profile


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dump_json(obj):
    click.echo(_json_mod.dumps(obj, indent=2, ensure_ascii=False))


def _fmt_currency(n: float) -> str:
    if n >= 100_000:
        return f"₹{n/100_000:.2f}L"
    return f"₹{n:,.0f}"


def _build_profile(device_type: str, fields: dict):
    try:
        return build_profile(device_type, fields)
    except ValueError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


def _analyse(profile, years: int) -> dict:
    """TCO curve plus the keep-or-replace answer for owned devices."""
    result = calculate_device_tco(profile, holding_years=years)
    result["decision"] = keep_or_replace(profile) if profile.is_owned else None
    return result


def _decision_text(result: dict) -> str:
    """One plain-English line answering 'what should I do?'."""
    d = result.get("decision")
    dev = result["device"]
    if d:
        rep = d["replacement"]["label"]
        if d["reason"] == "end_of_life":
            return f"Replace it now: it's past its end of life ({dev.get('end_of_life_rule') or 'end of life'})."
        if d["verdict"] == "replace_now":
            return (f"Replace it now: {rep} would cost {_fmt_currency(d['replacement_cost_per_year'])}/yr, "
                    f"less than keeping this one ({_fmt_currency(d['current_cost_per_year'])}/yr).")
        if d["sell_in_years"] is not None:
            return (f"Keep it for about {d['sell_in_years']} more year(s), then replace it. "
                    f"Keeping costs {_fmt_currency(d['current_cost_per_year'])}/yr vs "
                    f"{_fmt_currency(d['replacement_cost_per_year'])}/yr for {rep}.")
        return (f"Keep it until the end of its life ({d['life_years']} more year(s)): "
                f"{_fmt_currency(d['current_cost_per_year'])}/yr vs "
                f"{_fmt_currency(d['replacement_cost_per_year'])}/yr for {rep}.")
    band = result.get("optimal_hold_year_band") or {}
    lo, hi = band.get("low"), band.get("high")
    rng = f" (anywhere in years {lo}-{hi} costs within 5%)" if lo and hi and lo != hi else ""
    return (f"Cheapest to keep it {result['optimal_hold_year']} years and then sell{rng}: "
            f"about {_fmt_currency(result['optimal_euac'])}/yr.")


def _print_analysis(result: dict):
    dev = result["device"]
    click.echo(f"\n{'='*60}")
    click.echo(f"  {dev['brand']} {dev['model']} ({dev['device_type'].upper()})")
    click.echo(f"  Purchase price : {_fmt_currency(dev['purchase_price'])}")
    click.echo(f"  Current age    : {dev['current_age_years']} years")
    click.echo(f"  Market value   : {_fmt_currency(dev['market_value_now'])}")
    if dev.get("current_km") is not None and dev.get("current_age_years"):
        est = " (estimated: pass --km for accuracy)" if dev.get("km_estimated") else ""
        click.echo(f"  Odometer       : {dev['current_km']:,} km{est}")
    if dev.get("end_of_life_rule"):
        click.echo(f"  Useful life    : {dev['life_years']} more year(s) ({dev['end_of_life_rule']})")
    click.echo(f"{'='*60}")
    click.echo(f"\n  ▶ {_decision_text(result)}")
    click.echo(f"\n  Cheapest hold   : {result['optimal_hold_year']} year(s) from now")
    hold_band = result.get("optimal_hold_year_band")
    if hold_band:
        click.echo(f"  Sweet-spot range: years {hold_band['low']}–{hold_band['high']}")
    click.echo(f"  Cost per year   : {_fmt_currency(result['optimal_euac'])}/yr (today's ₹)")
    opt_band = result.get("optimal_euac_band")
    if opt_band:
        click.echo(f"  Range           : {_fmt_currency(opt_band['low'])} – {_fmt_currency(opt_band['high'])}/yr")
    s_ = result.get("summary", {})
    if s_.get("already_lost"):
        click.echo(f"  Already lost    : {_fmt_currency(s_['already_lost'])} (sunk, not counted above)")

    if dev.get("on_road_breakdown"):
        click.echo(f"\n  On-road price build-up:")
        for line in dev["on_road_breakdown"]:
            click.echo(f"    {line['label']:<38} {_fmt_currency(line['amount']):>12}")

    click.echo()
    has_band = bool(result["year_by_year"]) and "euac_band" in result["year_by_year"][0]
    if has_band:
        click.echo(f"  {'Year':<6} {'Resale':>12} {'Op Cost':>10} {'Cost/yr':>12} {'Cost/yr range':>24}")
        click.echo(f"  {'-'*68}")
        for row in result["year_by_year"]:
            marker = " ◀" if row["year"] == result["optimal_hold_year"] else ""
            b = row["euac_band"]
            rng = f"{_fmt_currency(b['low'])}–{_fmt_currency(b['high'])}"
            click.echo(
                f"  {row['year']:<6} {_fmt_currency(row['resale_value']):>12} "
                f"{_fmt_currency(row['annual_operating_cost']):>10} "
                f"{_fmt_currency(row['euac']):>12} {rng:>24}{marker}"
            )
    else:
        click.echo(f"  {'Year':<6} {'Resale':>12} {'Op Cost':>10} {'Cost/yr':>12}")
        click.echo(f"  {'-'*44}")
        for row in result["year_by_year"]:
            marker = " ◀" if row["year"] == result["optimal_hold_year"] else ""
            click.echo(
                f"  {row['year']:<6} {_fmt_currency(row['resale_value']):>12} "
                f"{_fmt_currency(row['annual_operating_cost']):>10} "
                f"{_fmt_currency(row['euac']):>12}{marker}"
            )
    click.echo("\n  Year N = sell N years from now. Op cost = cash (fuel rises 7%/yr);")
    click.echo("  Cost/yr = average cost per year in today's rupees if you sell then.")
    click.echo()


# ---------------------------------------------------------------------------
# CLI groups
# ---------------------------------------------------------------------------

@click.group()
def cli():
    """Device TCO Tracker — agentic CLI interface."""
    pass


# ── devices group ──────────────────────────────────────────────────────────

@cli.group()
def devices():
    """Manage stored devices."""
    pass


@devices.command("list")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_list(as_json):
    """List all stored devices."""
    all_devices = get_all_devices()
    if as_json:
        _dump_json({"devices": all_devices})
        return
    if not all_devices:
        click.echo("No devices stored yet. Use 'devices add' to add one.")
        return
    click.echo(f"\n{'ID':<38} {'Type':<6} {'Brand':<14} {'Model':<20} {'Added'}")
    click.echo("-" * 95)
    for d in all_devices:
        added = d.get("added_at", "")[:10]
        click.echo(f"{d['id']:<38} {d['device_type']:<6} {d['brand']:<14} {d['model']:<20} {added}")


@devices.command("show")
@click.argument("device_id")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_show(device_id, as_json):
    """Show a stored device and its cached analysis."""
    record = get_device(device_id)
    if not record:
        click.echo(f"Error: device '{device_id}' not found.", err=True)
        sys.exit(2)
    if as_json:
        _dump_json(record)
        return
    click.echo(f"\nID        : {record['id']}")
    click.echo(f"Type      : {record['device_type']}")
    click.echo(f"Brand     : {record['brand']}")
    click.echo(f"Model     : {record['model']}")
    click.echo(f"Added     : {record.get('added_at', 'unknown')}")
    click.echo(f"Fields    : {_json_mod.dumps(record.get('fields', {}), indent=10)}")
    cache = record.get("analysis_cache")
    if cache:
        click.echo(f"\nCached analysis (run {cache['run_at'][:10]}, {cache['holding_years']} years):")
        _print_analysis(cache["result"])
    else:
        click.echo("\nNo cached analysis. Run 'devices analyse <id>' first.")


@devices.command("delete")
@click.argument("device_id")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_delete(device_id, as_json):
    """Remove a device from storage."""
    ok = delete_device(device_id)
    if not ok:
        if as_json:
            _dump_json({"success": False, "error": f"device '{device_id}' not found"})
        else:
            click.echo(f"Error: device '{device_id}' not found.", err=True)
        sys.exit(2)
    if as_json:
        _dump_json({"success": True, "deleted_id": device_id})
    else:
        click.echo(f"Deleted device {device_id}.")


@devices.command("analyse")
@click.argument("device_id")
@click.option("--years", default=7, show_default=True, help="Holding years to analyse.")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_analyse(device_id, years, as_json):
    """Run TCO analysis for a stored device and cache the result."""
    record = get_device(device_id)
    if not record:
        if as_json:
            _dump_json({"error": f"device '{device_id}' not found"})
        else:
            click.echo(f"Error: device '{device_id}' not found.", err=True)
        sys.exit(2)

    fields = dict(record.get("fields", {}))
    fields["brand"] = record["brand"]
    fields["model"] = record["model"]
    profile = _build_profile(record["device_type"], fields)
    result = _analyse(profile, years)

    save_analysis(device_id, years, result)

    if as_json:
        _dump_json({
            "device": record,
            "decision": result["decision"],
            "optimal_hold_year": result["optimal_hold_year"],
            "optimal_hold_year_band": result["optimal_hold_year_band"],
            "optimal_euac": result["optimal_euac"],
            "optimal_at_limit": result["optimal_at_limit"],
            "summary": result["summary"],
            "year_by_year": result["year_by_year"],
            "euac": result["euac"],
        })
    else:
        _print_analysis(result)


@devices.command("add")
@click.option("--type", "device_type", type=click.Choice(["car", "phone"]), default=None)
@click.option("--brand", default=None)
@click.option("--model", "model_name", default=None)
@click.option("--purchase-price", type=float, default=None)
@click.option("--age", type=float, default=None, help="Current age in years.")
# Car-specific
@click.option("--fuel", type=click.Choice(["petrol", "diesel", "cng", "ev", "hybrid"]), default=None)
@click.option("--monthly-km", type=float, default=None)
@click.option("--city", default=None)
@click.option("--km", "current_km", type=float, default=None, help="Odometer reading (km). Estimated from age if omitted.")
# Phone-specific
@click.option("--monthly-plan", type=float, default=None)
@click.option("--accessories", type=float, default=None, help="Annual accessories spend (₹).")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_add(device_type, brand, model_name, purchase_price, age,
                fuel, monthly_km, city, current_km, monthly_plan, accessories, as_json):
    """Add a new device. Supports both interactive prompts and flags."""
    is_tty = sys.stdin.isatty()

    def require(value, prompt_text, input_type=str, choices=None):
        if value is not None:
            return value
        if not is_tty:
            click.echo(f"Error: --{prompt_text.lower().replace(' ', '-')} is required in non-interactive mode.", err=True)
            sys.exit(1)
        if choices:
            return click.prompt(prompt_text, type=click.Choice(choices))
        return click.prompt(prompt_text, type=input_type)

    device_type = require(device_type, "type", choices=["car", "phone"])
    brand = require(brand, "brand")
    model_name = require(model_name, "model")
    purchase_price = require(purchase_price, "purchase-price", input_type=float)
    age = age if age is not None else (click.prompt("Current age (years)", default=0.0, type=float) if is_tty else 0.0)

    if purchase_price <= 0:
        click.echo("Error: --purchase-price must be greater than 0.", err=True)
        sys.exit(1)
    if age < 0:
        click.echo("Error: --age can't be negative.", err=True)
        sys.exit(1)

    fields = {
        "purchase_price": purchase_price,
        "current_age_years": age,
    }

    if device_type == "car":
        if current_km is not None:
            fields["current_km"] = current_km
        fields["fuel_type"] = require(fuel, "fuel", choices=["petrol", "diesel", "cng", "ev", "hybrid"])
        fields["monthly_km"] = monthly_km if monthly_km is not None else (
            click.prompt("Monthly KM", default=1000.0, type=float) if is_tty else 1000.0
        )
        fields["city"] = city if city is not None else (
            click.prompt("City", default="delhi") if is_tty else "delhi"
        )
    elif device_type == "phone":
        fields["monthly_plan"] = monthly_plan if monthly_plan is not None else (
            click.prompt("Monthly plan cost (₹, 0 to skip)", default=0.0, type=float) if is_tty else 0.0
        )
        fields["accessories_per_year"] = accessories if accessories is not None else (
            click.prompt("Annual accessories (₹)", default=1500.0, type=float) if is_tty else 1500.0
        )

    record = add_device(device_type, brand, model_name, fields)

    if as_json:
        _dump_json({"success": True, "device": record})
    else:
        click.echo(f"\nAdded {device_type}: {brand} {model_name}")
        click.echo(f"ID: {record['id']}")
        click.echo(f"Run 'devices analyse {record['id']}' to compute TCO.")


# ── tco (one-shot) ─────────────────────────────────────────────────────────

@cli.command("tco")
@click.option("--type", "device_type", type=click.Choice(["car", "phone"]), required=True)
@click.option("--brand", required=True)
@click.option("--model", "model_name", default="")
@click.option("--purchase-price", type=float, required=True)
@click.option("--age", type=float, default=0.0, help="Current age in years.")
@click.option("--years", default=7, show_default=True, help="Holding years.")
# Car
@click.option("--fuel", type=click.Choice(["petrol", "diesel", "cng", "ev", "hybrid"]), default="petrol")
@click.option("--monthly-km", type=float, default=1000.0)
@click.option("--city", default="delhi")
@click.option("--km", "current_km", type=float, default=0.0, help="Odometer reading (km). Estimated from age if omitted.")
# Phone
@click.option("--monthly-plan", type=float, default=0.0)
@click.option("--accessories", type=float, default=1500.0)
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def tco_oneshot(device_type, brand, model_name, purchase_price, age, years,
                fuel, monthly_km, city, current_km, monthly_plan, accessories, as_json):
    """Run a one-shot TCO calculation — no storage."""
    fields = {
        "purchase_price": purchase_price,
        "brand": brand,
        "model": model_name,
        "current_age_years": age,
        "fuel_type": fuel,
        "monthly_km": monthly_km,
        "city": city,
        "current_km": current_km,
        "monthly_plan": monthly_plan,
        "accessories_per_year": accessories,
    }
    profile = _build_profile(device_type, fields)
    result = _analyse(profile, years)

    if as_json:
        _dump_json(result)
    else:
        _print_analysis(result)


# ── compare ────────────────────────────────────────────────────────────────

@cli.command("compare")
@click.argument("id1")
@click.argument("id2")
@click.option("--years", default=7, show_default=True)
@click.option("--json", "as_json", is_flag=True)
def compare(id1, id2, years, as_json):
    """Compare TCO of two stored devices side by side."""
    r1 = get_device(id1)
    r2 = get_device(id2)
    missing = [eid for eid, r in [(id1, r1), (id2, r2)] if not r]
    if missing:
        click.echo(f"Error: device(s) not found: {missing}", err=True)
        sys.exit(2)

    if r1["device_type"] != r2["device_type"]:
        click.echo(f"Error: can't compare a {r1['device_type']} with a {r2['device_type']}.", err=True)
        sys.exit(1)

    profiles, results = [], []
    for rec in [r1, r2]:
        fields = dict(rec.get("fields", {}))
        fields["brand"] = rec["brand"]
        fields["model"] = rec["model"]
        profile = _build_profile(rec["device_type"], fields)
        profiles.append(profile)
        results.append(calculate_device_tco(profile, holding_years=years))

    tco1, tco2 = results
    # A owned: "keep A or switch to B?". Otherwise: which is cheaper per year to own.
    decision = keep_or_replace(profiles[0], profiles[1]) if profiles[0].is_owned else None
    if decision:
        winner_id = id2 if decision["verdict"] == "replace_now" else id1
    else:
        winner_id = id1 if tco1["optimal_euac"] <= tco2["optimal_euac"] else id2

    if as_json:
        _dump_json({
            "device_a": {"id": id1, **tco1},
            "device_b": {"id": id2, **tco2},
            "decision": decision,
            "recommendation": winner_id,
        })
        return

    # Human-readable comparison
    click.echo(f"\n{'COMPARISON':^60}")
    click.echo(f"{'='*60}")
    dev1, dev2 = tco1["device"], tco2["device"]
    click.echo(f"  A: {dev1['brand']} {dev1['model']}")
    click.echo(f"  B: {dev2['brand']} {dev2['model']}")
    click.echo()
    click.echo(f"  {'Metric':<30} {'A':>12} {'B':>12}")
    click.echo(f"  {'-'*56}")
    click.echo(f"  {'Purchase price':<30} {_fmt_currency(dev1['purchase_price']):>12} {_fmt_currency(dev2['purchase_price']):>12}")
    click.echo(f"  {'Market value now':<30} {_fmt_currency(dev1['market_value_now']):>12} {_fmt_currency(dev2['market_value_now']):>12}")
    click.echo(f"  {'Cheapest hold (years)':<30} {tco1['optimal_hold_year']:>12} {tco2['optimal_hold_year']:>12}")
    click.echo(f"  {'Cost per year (today ₹)':<30} {_fmt_currency(tco1['optimal_euac']):>12} {_fmt_currency(tco2['optimal_euac']):>12}")
    click.echo()

    if decision:
        if decision["verdict"] == "replace_now":
            click.echo("  Recommendation: switch from A to B now: B costs less per year.")
        elif decision["sell_in_years"] is not None:
            click.echo(f"  Recommendation: keep A for about {decision['sell_in_years']} more year(s), then switch to B.")
        else:
            click.echo("  Recommendation: keep A: switching to B doesn't pay off during A's life.")
    else:
        winner = "A" if winner_id == id1 else "B"
        click.echo(f"  Recommendation: Device {winner} has a lower cost per year to own.")
    click.echo()


# ── onroad-price ─────────────────────────────────────────────────────────────

@cli.command("onroad-price")
@click.option("--ex-showroom", type=float, required=True, help="Ex-showroom price (₹).")
@click.option("--state", default="", help="State (e.g. karnataka). Derived from --city if blank.")
@click.option("--city", default="", help="City (used to derive state if --state blank).")
@click.option("--fuel", type=click.Choice(["petrol", "diesel", "cng", "ev", "hybrid"]), default="petrol")
@click.option("--engine-cc", type=int, default=1200)
@click.option("--json", "as_json", is_flag=True)
def onroad_price(ex_showroom, state, city, fuel, engine_cc, as_json):
    """Build the on-road price for a new car (ex-showroom + tax + fees + insurance)."""
    from devices.car.onroad import build_on_road_price
    result = build_on_road_price(
        ex_showroom=ex_showroom, state=state, fuel_type=fuel,
        engine_cc=engine_cc, city=city,
    )
    if as_json:
        _dump_json(result)
        return
    click.echo(f"\n  On-road price — {result['state'] or 'default state'}")
    click.echo(f"  {'-'*52}")
    for line in result["breakdown"]:
        click.echo(f"  {line['label']:<38} {_fmt_currency(line['amount']):>12}")
    click.echo(f"  {'-'*52}")
    click.echo(f"  {'ON-ROAD PRICE':<38} {_fmt_currency(result['on_road_price']):>12}\n")


# ── scrappage (the wedge) ────────────────────────────────────────────────────

@cli.command("scrappage")
@click.option("--brand", required=True)
@click.option("--model", "model_name", default="")
@click.option("--price", "original_price", type=float, required=True, help="Ex-showroom / original price (₹).")
@click.option("--fuel", type=click.Choice(["petrol", "diesel", "cng", "ev", "hybrid"]), default="diesel")
@click.option("--city", default="Delhi")
@click.option("--age", type=float, default=8.0, help="Current age in years.")
@click.option("--km", type=float, default=0.0, help="Odometer (km).")
@click.option("--owners", type=int, default=1)
@click.option("--json", "as_json", is_flag=True)
def scrappage(brand, model_name, original_price, fuel, city, age, km, owners, as_json):
    """Should you sell before the scrappage/ban? — end-of-life outlook."""
    from devices.car.scrappage import scrappage_outlook
    o = scrappage_outlook(
        original_price=original_price, brand=brand, model=model_name, fuel_type=fuel,
        city=city, current_age_years=age, current_km=km, num_owners=owners,
    )
    if as_json:
        _dump_json(o)
        return
    flag = {"critical": "🛑", "high": "⚠️", "medium": "🟡", "low": "🟢"}.get(o["urgency"], "")
    click.echo(f"\n  {flag}  {brand} {model_name} — {o['rule']}")
    click.echo(f"  {'-'*56}")
    click.echo(f"  Time to limit   : {o['years_to_ban']} yrs ({o['months_to_ban']} months)" if not o["expired"] else "  Status          : PAST THE LIMIT")
    click.echo(f"  Value now       : {_fmt_currency(o['value_now'])}")
    click.echo(f"  Near the ban    : {_fmt_currency(o['value_near_ban'])}")
    click.echo(f"  Scrap value     : {_fmt_currency(o['scrap_value'])}")
    if o["monthly_bleed"] > 0:
        click.echo(f"  Bleeding        : {_fmt_currency(o['monthly_bleed'])}/month if you wait")
    click.echo(f"\n  {o['verdict']}\n")


# ── variant-rank ─────────────────────────────────────────────────────────────

@cli.command("variant-rank")
@click.option("--brand", required=True)
@click.option("--model", "model_name", default="")
@click.option("--city", default="delhi")
@click.option("--fuel", type=click.Choice(["petrol", "diesel", "cng", "ev", "hybrid"]), default="petrol")
@click.option("--engine-cc", type=int, default=1200)
@click.option("--monthly-km", type=float, default=1000.0)
@click.option("--years", default=7, show_default=True)
@click.option("--variant", "variant_specs", multiple=True,
              help="name:ex_showroom:mileage_kmpl (repeatable). e.g. E:1100000:17")
@click.option("--json", "as_json", is_flag=True)
def variant_rank(brand, model_name, city, fuel, engine_cc, monthly_km, years, variant_specs, as_json):
    """Rank a model's variants by true cost of ownership (best value first)."""
    from devices.car.variants import rank_variants
    variants = []
    for spec in variant_specs:
        parts = spec.split(":")
        if len(parts) < 2:
            click.echo(f"Error: bad --variant '{spec}'. Use name:ex_showroom[:mileage].", err=True)
            sys.exit(1)
        variants.append({
            "name": parts[0],
            "ex_showroom": float(parts[1]),
            "mileage_kmpl": float(parts[2]) if len(parts) > 2 else 15.0,
        })
    if not variants:
        click.echo("Error: provide at least one --variant.", err=True)
        sys.exit(1)

    result = rank_variants(
        {"brand": brand, "model": model_name, "fuel_type": fuel,
         "city": city, "engine_cc": engine_cc, "monthly_km": monthly_km},
        variants, holding_years=years,
    )
    if as_json:
        _dump_json(result)
        return
    click.echo(f"\n  Variant ranking — {brand} {model_name} ({years}-yr hold, {city})")
    click.echo(f"  {'-'*64}")
    click.echo(f"  {'Variant':<14} {'On-road':>12} {'EUAC/yr':>12} {'Hold':>6} {'Score':>7}")
    click.echo(f"  {'-'*64}")
    for i, e in enumerate(result["ranked"]):
        badge = " ★ best value" if i == 0 else ""
        click.echo(f"  {e['variant']:<14} {_fmt_currency(e['on_road_price']):>12} "
                   f"{_fmt_currency(e['optimal_euac']):>12} {e['optimal_hold_year']:>6} "
                   f"{e['value_score']:>7}{badge}")
    click.echo()


# ── scrape group ─────────────────────────────────────────────────────────────

@cli.group()
def scrape():
    """Refresh / inspect the reference data cache (optional, opt-in)."""
    pass


@scrape.command("refresh")
@click.option("--source", "sources", multiple=True, help="Limit to named source(s).")
@click.option("--max-pages", type=int, default=1, show_default=True)
@click.option("--json", "as_json", is_flag=True)
def scrape_refresh(sources, max_pages, as_json):
    """Fetch from sources and update data/market_cache.json (network)."""
    from scrapers.refresh import run
    health = run(sources=list(sources) or None, max_pages=max_pages)
    if as_json:
        _dump_json({"source_health": health})
        return
    click.echo("\n  Scrape refresh — source health:")
    for name, h in health.items():
        status = "ok" if h.get("last_ok") else f"ERROR: {h.get('last_error')}"
        click.echo(f"    {name:<20} rows={h.get('rows', 0):<4} {status}")
    click.echo()


@scrape.command("status")
@click.option("--json", "as_json", is_flag=True)
def scrape_status(as_json):
    """Show cache freshness and counts — no network."""
    from scrapers import cache as cache_mod
    c = cache_mod.load_cache()
    summary = {
        "generated_at": c.get("generated_at"),
        "new_cars": len(c.get("new_cars", {})),
        "used_listings": len(c.get("used_listings", [])),
        "source_health": c.get("source_health", {}),
    }
    if as_json:
        _dump_json(summary)
        return
    click.echo(f"\n  Cache generated: {summary['generated_at'] or 'never'}")
    click.echo(f"  New-car entries: {summary['new_cars']}")
    click.echo(f"  Used listings  : {summary['used_listings']}")
    for name, h in summary["source_health"].items():
        click.echo(f"    {name:<20} rows={h.get('rows', 0)} last_ok={str(h.get('last_ok'))[:10]}")
    click.echo()


# ── validate group ───────────────────────────────────────────────────────────

@cli.group()
def validate():
    """Validate model accuracy against real/seed listings."""
    pass


@validate.command("accuracy")
@click.option("--source", type=click.Choice(["seed", "market", "cache"]), default="seed", show_default=True)
@click.option("--threshold", type=float, default=0.8, show_default=True,
              help="Min fraction within ±20% to PASS.")
@click.option("--json", "as_json", is_flag=True)
def validate_accuracy(source, threshold, as_json):
    """Score resale estimates vs listings; report MAPE and % within ±20%."""
    from validation.harness import run
    from validation.report import render_text, save_report
    report = run(source=source, threshold=threshold)
    if as_json:
        _dump_json(report)
        return
    click.echo(render_text(report))
    path = save_report(report)
    click.echo(f"  Saved JSON report: {path}\n")


@validate.command("backtest")
@click.option("--write/--check", default=True, show_default=True,
              help="--write refits validation/calibration.json and writes a report; --check only scores.")
@click.option("--json", "as_json", is_flag=True)
def validate_backtest(write, as_json):
    """Backtest resale vs real Spinny/Cars24 listings; fit + check on a held-out 30%."""
    from validation.backtest import run
    res = run(write=write)
    cal = res["calibration"]
    if as_json:
        _dump_json({k: v for k, v in cal.items()})
        return
    b, a = cal["holdout_before"], cal["holdout_after"]
    click.echo(f"\n  Backtest on {cal['n_listings']} real listings ({cal['n_test']} held out)\n")
    click.echo(f"  {'':<24}{'before':>10}{'after':>10}")
    for label, key in (("MAPE %", "mape"), ("median abs. error %", "median_ape"),
                       ("within ±10% (share)", "within_10"), ("within ±20% (share)", "within_20"),
                       ("median bias %", "bias")):
        click.echo(f"  {label:<24}{b[key]:>10}{a[key]:>10}")
    click.echo(f"\n  Resale range used by the app: x{cal['resale_band']['low']} – x{cal['resale_band']['high']}")
    if cal.get("report"):
        click.echo(f"  Report: {cal['report']}")
    click.echo()


if __name__ == "__main__":
    cli()
