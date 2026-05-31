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
from devices.car.profile import CarDeviceProfile
from devices.phone.profile import PhoneDeviceProfile


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _dump_json(obj):
    click.echo(_json_mod.dumps(obj, indent=2, ensure_ascii=False))


def _fmt_currency(n: float) -> str:
    if n >= 100_000:
        return f"₹{n/100_000:.2f}L"
    return f"₹{n:,.0f}"


def _build_car_profile(fields: dict) -> CarDeviceProfile:
    return CarDeviceProfile(
        purchase_price=fields["purchase_price"],
        brand=fields["brand"],
        model=fields.get("model", ""),
        fuel_type=fields.get("fuel_type", "petrol"),
        monthly_km=fields.get("monthly_km", 1000.0),
        city=fields.get("city", "delhi"),
        current_age_years=fields.get("current_age_years", 0.0),
        current_km=fields.get("current_km", 0.0),
    )


def _build_phone_profile(fields: dict) -> PhoneDeviceProfile:
    return PhoneDeviceProfile(
        purchase_price=fields["purchase_price"],
        brand=fields["brand"],
        model=fields.get("model", ""),
        current_age_years=fields.get("current_age_years", 0.0),
        monthly_plan=fields.get("monthly_plan", 0.0),
        accessories_per_year=fields.get("accessories_per_year", 1500.0),
    )


def _build_profile(device_type: str, fields: dict):
    if device_type == "car":
        return _build_car_profile(fields)
    elif device_type == "phone":
        return _build_phone_profile(fields)
    else:
        click.echo(f"Error: unknown device type '{device_type}'.", err=True)
        sys.exit(1)


def _print_analysis(result: dict):
    dev = result["device"]
    click.echo(f"\n{'='*60}")
    click.echo(f"  {dev['brand']} {dev['model']} ({dev['device_type'].upper()})")
    click.echo(f"  Purchase price : {_fmt_currency(dev['purchase_price'])}")
    click.echo(f"  Current age    : {dev['current_age_years']} years")
    click.echo(f"  Market value   : {_fmt_currency(dev['market_value_now'])}")
    click.echo(f"{'='*60}")
    click.echo(f"\n  Optimal hold year : Year {result['optimal_hold_year']}")
    click.echo(f"  Optimal EUAC      : {_fmt_currency(result['optimal_euac'])}/yr")
    click.echo()
    click.echo(f"  {'Year':<6} {'Resale':>12} {'Op Cost':>10} {'EUAC':>12}")
    click.echo(f"  {'-'*44}")
    for row in result["year_by_year"]:
        marker = " ◀" if row["year"] == result["optimal_hold_year"] else ""
        click.echo(
            f"  {row['year']:<6} {_fmt_currency(row['resale_value']):>12} "
            f"{_fmt_currency(row['annual_operating_cost']):>10} "
            f"{_fmt_currency(row['euac']):>12}{marker}"
        )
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
    result = calculate_device_tco(profile, holding_years=years)

    save_analysis(device_id, years, result)

    if as_json:
        _dump_json({
            "device": record,
            "optimal_hold_year": result["optimal_hold_year"],
            "optimal_euac": result["optimal_euac"],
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
# Phone-specific
@click.option("--monthly-plan", type=float, default=None)
@click.option("--accessories", type=float, default=None, help="Annual accessories spend (₹).")
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def devices_add(device_type, brand, model_name, purchase_price, age,
                fuel, monthly_km, city, monthly_plan, accessories, as_json):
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

    fields = {
        "purchase_price": purchase_price,
        "current_age_years": age,
    }

    if device_type == "car":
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
# Phone
@click.option("--monthly-plan", type=float, default=0.0)
@click.option("--accessories", type=float, default=1500.0)
@click.option("--json", "as_json", is_flag=True, help="Output raw JSON.")
def tco_oneshot(device_type, brand, model_name, purchase_price, age, years,
                fuel, monthly_km, city, monthly_plan, accessories, as_json):
    """Run a one-shot TCO calculation — no storage."""
    fields = {
        "purchase_price": purchase_price,
        "brand": brand,
        "model": model_name,
        "current_age_years": age,
        "fuel_type": fuel,
        "monthly_km": monthly_km,
        "city": city,
        "monthly_plan": monthly_plan,
        "accessories_per_year": accessories,
    }
    profile = _build_profile(device_type, fields)
    result = calculate_device_tco(profile, holding_years=years)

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

    results = []
    for rec in [r1, r2]:
        fields = dict(rec.get("fields", {}))
        fields["brand"] = rec["brand"]
        fields["model"] = rec["model"]
        profile = _build_profile(rec["device_type"], fields)
        tco = calculate_device_tco(profile, holding_years=years)
        results.append(tco)

    tco1, tco2 = results

    if as_json:
        _dump_json({
            "device_a": {"id": id1, **tco1},
            "device_b": {"id": id2, **tco2},
            "recommendation": id1 if tco1["optimal_euac"] <= tco2["optimal_euac"] else id2,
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
    click.echo(f"  {'Optimal hold year':<30} {tco1['optimal_hold_year']:>12} {tco2['optimal_hold_year']:>12}")
    click.echo(f"  {'Optimal EUAC':<30} {_fmt_currency(tco1['optimal_euac']):>12} {_fmt_currency(tco2['optimal_euac']):>12}")
    click.echo()

    winner = "A" if tco1["optimal_euac"] <= tco2["optimal_euac"] else "B"
    click.echo(f"  Recommendation: Device {winner} has a lower annual ownership cost.")
    click.echo()


if __name__ == "__main__":
    cli()
