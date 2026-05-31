"""
Visualization module for Car Decision analysis.

Generates matplotlib charts saved as PNG files:
  1. Resale value curve over years
  2. Annual cost breakdown (stacked bar)
  3. Cumulative TCO over years
  4. EUAC curve with optimal hold point
  5. Switch comparison (marginal cost vs new car EUAC)
  6. Break-even analysis
  7. Side-by-side comparison dashboard
"""

import os
from typing import Optional

import matplotlib
matplotlib.use("Agg")  # non-interactive backend
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker

from .tco import CarProfile, calculate_tco
from .comparison import optimal_sell_year, side_by_side_comparison, break_even_analysis, marginal_cost_of_keeping


# ── Style ─────────────────────────────────────────────────────────────────────

COLORS = {
    "primary": "#2563EB",
    "secondary": "#F59E0B",
    "success": "#10B981",
    "danger": "#EF4444",
    "fuel": "#F97316",
    "insurance": "#8B5CF6",
    "maintenance": "#EC4899",
    "depreciation": "#6B7280",
    "resale": "#10B981",
    "current_car": "#2563EB",
    "new_car": "#F59E0B",
    "background": "#F8FAFC",
    "grid": "#E2E8F0",
}


def _setup_style():
    plt.rcParams.update({
        "figure.facecolor": COLORS["background"],
        "axes.facecolor": "#FFFFFF",
        "axes.grid": True,
        "grid.alpha": 0.3,
        "grid.color": COLORS["grid"],
        "font.family": "sans-serif",
        "font.size": 10,
        "axes.titlesize": 13,
        "axes.labelsize": 11,
    })


def _format_inr(x, _):
    """Format numbers as INR lakhs/thousands."""
    if abs(x) >= 100000:
        return f"₹{x/100000:.1f}L"
    elif abs(x) >= 1000:
        return f"₹{x/1000:.0f}K"
    return f"₹{x:.0f}"


def _save_fig(fig, output_dir: str, filename: str) -> str:
    os.makedirs(output_dir, exist_ok=True)
    path = os.path.join(output_dir, filename)
    fig.savefig(path, dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    return path


# ── Chart 1: Resale Value Curve ───────────────────────────────────────────────

def plot_resale_curve(
    tco_result: dict,
    output_dir: str = "charts",
) -> str:
    """Plot resale value and retention % over years."""
    _setup_style()
    years = [y["year"] for y in tco_result["year_by_year"]]
    resale = [y["resale_value"] for y in tco_result["year_by_year"]]
    purchase = tco_result["car"]["purchase_price"]
    retention = [r / purchase * 100 for r in resale]

    fig, ax1 = plt.subplots(figsize=(10, 5))

    ax1.fill_between(years, resale, alpha=0.15, color=COLORS["resale"])
    ax1.plot(years, resale, color=COLORS["resale"], linewidth=2.5, marker="o", markersize=5, label="Resale Value")
    ax1.set_xlabel("Year")
    ax1.set_ylabel("Resale Value (₹)")
    ax1.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax1.axhline(y=purchase, color=COLORS["grid"], linestyle="--", alpha=0.5, label="Purchase Price")

    ax2 = ax1.twinx()
    ax2.plot(years, retention, color=COLORS["secondary"], linewidth=1.5, linestyle="--", alpha=0.7, label="Retention %")
    ax2.set_ylabel("Retention %")
    ax2.set_ylim(0, 105)

    car = tco_result["car"]
    ax1.set_title(f"Resale Value: {car['brand']} {car['model']}")

    lines1, labels1 = ax1.get_legend_handles_labels()
    lines2, labels2 = ax2.get_legend_handles_labels()
    ax1.legend(lines1 + lines2, labels1 + labels2, loc="upper right")

    return _save_fig(fig, output_dir, "resale_curve.png")


# ── Chart 2: Annual Cost Breakdown (Stacked Bar) ─────────────────────────────

def plot_annual_cost_breakdown(
    tco_result: dict,
    output_dir: str = "charts",
) -> str:
    """Stacked bar chart of fuel + insurance + maintenance + depreciation per year."""
    _setup_style()
    data = tco_result["year_by_year"]
    years = [d["year"] for d in data]
    fuel = [d["fuel_cost"] for d in data]
    insurance = [d["insurance_cost"] for d in data]
    maintenance = [d["maintenance_cost"] for d in data]
    depreciation = [d["depreciation_loss"] for d in data]

    fig, ax = plt.subplots(figsize=(12, 6))

    ax.bar(years, depreciation, label="Depreciation", color=COLORS["depreciation"], alpha=0.85)
    ax.bar(years, fuel, bottom=depreciation, label="Fuel", color=COLORS["fuel"], alpha=0.85)
    bottom2 = [d + f for d, f in zip(depreciation, fuel)]
    ax.bar(years, insurance, bottom=bottom2, label="Insurance", color=COLORS["insurance"], alpha=0.85)
    bottom3 = [b + i for b, i in zip(bottom2, insurance)]
    ax.bar(years, maintenance, bottom=bottom3, label="Maintenance", color=COLORS["maintenance"], alpha=0.85)

    ax.set_xlabel("Year")
    ax.set_ylabel("Annual Cost (₹)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.set_xticks(years)

    car = tco_result["car"]
    ax.set_title(f"Annual Cost Breakdown: {car['brand']} {car['model']}")
    ax.legend(loc="upper left")

    return _save_fig(fig, output_dir, "annual_cost_breakdown.png")


# ── Chart 3: Cumulative TCO ──────────────────────────────────────────────────

def plot_cumulative_tco(
    tco_result: dict,
    output_dir: str = "charts",
) -> str:
    """Line chart of cumulative TCO over years."""
    _setup_style()
    data = tco_result["year_by_year"]
    years = [d["year"] for d in data]
    tco = [d["cumulative_tco"] for d in data]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.fill_between(years, tco, alpha=0.1, color=COLORS["primary"])
    ax.plot(years, tco, color=COLORS["primary"], linewidth=2.5, marker="o", markersize=5)

    ax.set_xlabel("Year")
    ax.set_ylabel("Cumulative TCO (₹)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.set_xticks(years)

    car = tco_result["car"]
    ax.set_title(f"Cumulative TCO: {car['brand']} {car['model']}")

    return _save_fig(fig, output_dir, "cumulative_tco.png")


# ── Chart 4: EUAC Curve with Optimal Point ───────────────────────────────────

def plot_euac_curve(
    tco_result: dict,
    output_dir: str = "charts",
) -> str:
    """EUAC curve showing the U-shape and optimal hold period."""
    _setup_style()
    data = tco_result["year_by_year"]
    years = [d["year"] for d in data]
    euac = [d["euac"] for d in data]
    eac = [d["effective_annual_cost"] for d in data]
    optimal = tco_result["optimal_hold_year"]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(years, euac, color=COLORS["primary"], linewidth=2.5, marker="o", markersize=5, label="EUAC (NPV-based)")
    ax.plot(years, eac, color=COLORS["secondary"], linewidth=1.5, linestyle="--", alpha=0.7, label="Simple Avg Annual Cost")

    # Mark optimal point
    ax.scatter([optimal], [euac[optimal - 1]], color=COLORS["danger"], s=150, zorder=5, marker="*")
    ax.annotate(
        f"Optimal: Year {optimal}\n₹{euac[optimal-1]:,.0f}/yr",
        xy=(optimal, euac[optimal - 1]),
        xytext=(optimal + 1.5, euac[optimal - 1] * 1.05),
        arrowprops=dict(arrowstyle="->", color=COLORS["danger"]),
        fontsize=10, color=COLORS["danger"], fontweight="bold",
    )

    ax.set_xlabel("Holding Period (Years)")
    ax.set_ylabel("Annual Cost (₹)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.set_xticks(years)

    car = tco_result["car"]
    ax.set_title(f"Optimal Hold Period: {car['brand']} {car['model']}")
    ax.legend()

    return _save_fig(fig, output_dir, "euac_curve.png")


# ── Chart 5: Switch Analysis ─────────────────────────────────────────────────

def plot_switch_analysis(
    current_car: CarProfile,
    new_car: CarProfile,
    max_years: int = 12,
    output_dir: str = "charts",
) -> str:
    """Plot marginal cost of keeping vs new car EUAC to show switch point."""
    _setup_style()
    current_tco = calculate_tco(current_car, holding_years=max_years)
    analysis = optimal_sell_year(current_car, new_car, max_years)

    years = [a["year"] for a in analysis["analysis"]]
    marginal = [a["marginal_cost_of_keeping"] for a in analysis["analysis"]]
    new_euac = [a["new_car_euac"] for a in analysis["analysis"]]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(years, marginal, color=COLORS["current_car"], linewidth=2.5, marker="o", markersize=5,
            label=f"Marginal cost of keeping {current_car.brand} {current_car.model}")
    ax.axhline(y=new_euac[0], color=COLORS["new_car"], linewidth=2, linestyle="--",
               label=f"{new_car.brand} {new_car.model} EUAC: ₹{new_euac[0]:,.0f}/yr")

    # Mark switch point
    optimal = analysis["optimal_sell_year"]
    if optimal:
        ax.axvline(x=optimal, color=COLORS["danger"], linewidth=1.5, linestyle=":", alpha=0.7)
        ax.scatter([optimal], [marginal[optimal - 1]], color=COLORS["danger"], s=150, zorder=5, marker="*")
        ax.annotate(
            f"Switch at Year {optimal}",
            xy=(optimal, marginal[optimal - 1]),
            xytext=(optimal + 1, marginal[optimal - 1] * 1.1),
            arrowprops=dict(arrowstyle="->", color=COLORS["danger"]),
            fontsize=10, color=COLORS["danger"], fontweight="bold",
        )

    # Shade the "keep" and "switch" zones
    if optimal and optimal < max_years:
        ax.axvspan(0.5, optimal + 0.5, alpha=0.05, color=COLORS["success"], label="Keep zone")
        ax.axvspan(optimal + 0.5, max_years + 0.5, alpha=0.05, color=COLORS["danger"], label="Switch zone")

    ax.set_xlabel("Year")
    ax.set_ylabel("Annual Cost (₹)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.set_xticks(years)
    ax.set_title("When to Switch: Marginal Cost vs New Car EUAC")
    ax.legend(loc="upper left", fontsize=9)

    return _save_fig(fig, output_dir, "switch_analysis.png")


# ── Chart 6: Break-Even Analysis ──────────────────────────────────────────────

def plot_break_even(
    current_car: CarProfile,
    new_car: CarProfile,
    sell_year: int,
    max_years: int = 15,
    output_dir: str = "charts",
) -> str:
    """Plot keep vs switch cumulative cost scenarios."""
    _setup_style()
    be = break_even_analysis(current_car, new_car, sell_year, max_years)

    years = list(range(1, max_years + 1))
    keep = be["keep_scenario"]
    switch = be["switch_scenario"]

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(years, keep, color=COLORS["current_car"], linewidth=2.5, marker="o", markersize=4,
            label=f"Keep {current_car.brand} {current_car.model}")
    ax.plot(years, switch, color=COLORS["new_car"], linewidth=2.5, marker="s", markersize=4,
            label=f"Switch to {new_car.brand} {new_car.model} at Year {sell_year}")

    # Mark sell point
    ax.axvline(x=sell_year, color=COLORS["grid"], linewidth=1, linestyle=":")
    ax.annotate(f"Sell at Year {sell_year}", xy=(sell_year, keep[sell_year - 1]),
                xytext=(sell_year + 0.5, keep[sell_year - 1] * 0.85),
                fontsize=9, color=COLORS["depreciation"])

    # Mark break-even
    if be["break_even_year"]:
        bey = be["break_even_year"]
        ax.scatter([bey], [keep[bey - 1]], color=COLORS["success"], s=120, zorder=5, marker="*")
        ax.annotate(
            f"Break-even: Year {bey}",
            xy=(bey, keep[bey - 1]),
            xytext=(bey + 1, keep[bey - 1] * 0.95),
            arrowprops=dict(arrowstyle="->", color=COLORS["success"]),
            fontsize=10, color=COLORS["success"], fontweight="bold",
        )

    ax.set_xlabel("Year")
    ax.set_ylabel("Cumulative Cost (₹)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.set_title("Break-Even Analysis: Keep vs Switch")
    ax.legend()

    return _save_fig(fig, output_dir, "break_even.png")


# ── Chart 7: Side-by-Side Dashboard ──────────────────────────────────────────

def plot_comparison_dashboard(
    current_car: CarProfile,
    new_car: CarProfile,
    years: int = 10,
    output_dir: str = "charts",
) -> str:
    """4-panel comparison dashboard."""
    _setup_style()
    comp = side_by_side_comparison(current_car, new_car, years)
    data = comp["comparison"]

    yr = [d["year"] for d in data]
    c_tco = [d["current_cumulative_tco"] for d in data]
    n_tco = [d["new_cumulative_tco"] for d in data]
    c_annual = [d["current_annual_cost"] for d in data]
    n_annual = [d["new_annual_cost"] for d in data]
    c_euac = [d["current_euac"] for d in data]
    n_euac = [d["new_euac"] for d in data]
    c_resale = [d["current_resale"] for d in data]
    n_resale = [d["new_resale"] for d in data]

    fig, axes = plt.subplots(2, 2, figsize=(14, 10))
    fig.suptitle(
        f"Comparison: {current_car.brand} {current_car.model} vs {new_car.brand} {new_car.model}",
        fontsize=14, fontweight="bold",
    )

    cl = f"{current_car.brand} {current_car.model}"
    nl = f"{new_car.brand} {new_car.model}"

    # Panel 1: Cumulative TCO
    ax = axes[0, 0]
    ax.plot(yr, c_tco, color=COLORS["current_car"], linewidth=2, marker="o", markersize=4, label=cl)
    ax.plot(yr, n_tco, color=COLORS["new_car"], linewidth=2, marker="s", markersize=4, label=nl)
    ax.set_title("Cumulative TCO")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.legend(fontsize=8)
    ax.set_xticks(yr)

    # Panel 2: Annual Total Cost
    ax = axes[0, 1]
    x_offset = 0.2
    ax.bar([y - x_offset for y in yr], c_annual, width=0.35, color=COLORS["current_car"], alpha=0.8, label=cl)
    ax.bar([y + x_offset for y in yr], n_annual, width=0.35, color=COLORS["new_car"], alpha=0.8, label=nl)
    ax.set_title("Annual Total Cost")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.legend(fontsize=8)
    ax.set_xticks(yr)

    # Panel 3: EUAC
    ax = axes[1, 0]
    ax.plot(yr, c_euac, color=COLORS["current_car"], linewidth=2, marker="o", markersize=4, label=cl)
    ax.plot(yr, n_euac, color=COLORS["new_car"], linewidth=2, marker="s", markersize=4, label=nl)
    ax.set_title("EUAC (Equivalent Uniform Annual Cost)")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.legend(fontsize=8)
    ax.set_xticks(yr)

    # Panel 4: Resale Value
    ax = axes[1, 1]
    ax.plot(yr, c_resale, color=COLORS["current_car"], linewidth=2, marker="o", markersize=4, label=cl)
    ax.plot(yr, n_resale, color=COLORS["new_car"], linewidth=2, marker="s", markersize=4, label=nl)
    ax.set_title("Resale Value")
    ax.yaxis.set_major_formatter(ticker.FuncFormatter(_format_inr))
    ax.legend(fontsize=8)
    ax.set_xticks(yr)

    fig.tight_layout()
    return _save_fig(fig, output_dir, "comparison_dashboard.png")


# ── Generate All Charts ───────────────────────────────────────────────────────

def generate_all_charts(
    current_car: CarProfile,
    new_car: Optional[CarProfile] = None,
    max_years: int = 12,
    output_dir: str = "charts",
) -> dict:
    """
    Generate all relevant charts and return paths.

    Args:
        current_car: The user's current car
        new_car: Optional comparison car
        max_years: Analysis horizon
        output_dir: Directory to save charts

    Returns:
        Dict of {chart_name: file_path}
    """
    current_tco = calculate_tco(current_car, holding_years=max_years)

    charts = {}
    charts["resale_curve"] = plot_resale_curve(current_tco, output_dir)
    charts["annual_cost_breakdown"] = plot_annual_cost_breakdown(current_tco, output_dir)
    charts["cumulative_tco"] = plot_cumulative_tco(current_tco, output_dir)
    charts["euac_curve"] = plot_euac_curve(current_tco, output_dir)

    if new_car:
        charts["switch_analysis"] = plot_switch_analysis(current_car, new_car, max_years, output_dir)
        optimal = optimal_sell_year(current_car, new_car, max_years)
        sell_yr = optimal["optimal_sell_year"] or current_tco["optimal_hold_year"]
        charts["break_even"] = plot_break_even(current_car, new_car, sell_yr, max_years + 3, output_dir)
        charts["comparison_dashboard"] = plot_comparison_dashboard(current_car, new_car, max_years, output_dir)

    return charts
