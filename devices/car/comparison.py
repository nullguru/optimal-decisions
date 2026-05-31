"""
Car Comparison & Optimal Sell Timing Analysis.

Features:
  - Marginal cost of keeping current car vs switching
  - Optimal sell year identification
  - Side-by-side TCO comparison between current and new car
  - Break-even analysis for the switch decision
  - Swap scenario builder
"""

from typing import Optional
from .tco import CarProfile, calculate_tco, DEFAULT_DISCOUNT_RATE


def marginal_cost_of_keeping(tco_result: dict, year: int) -> float:
    """
    The cost of keeping the car for one more year from `year` to `year+1`.

    Marginal cost = operating_cost(year+1) + [resale(year) - resale(year+1)]

    The second term is the "lost resale value" — the depreciation hit
    from holding one more year.
    """
    if year < 1 or year >= len(tco_result["year_by_year"]):
        return float("inf")

    current = tco_result["year_by_year"][year - 1]
    next_yr = tco_result["year_by_year"][year]

    operating = next_yr["annual_operating_cost"]
    resale_loss = current["resale_value"] - next_yr["resale_value"]

    return operating + resale_loss


def optimal_sell_year(
    current_car: CarProfile,
    new_car: CarProfile,
    max_years: int = 12,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> dict:
    """
    Find the optimal year to sell the current car and switch to the new car.

    Strategy: For each possible sell year, compute:
      - Total cost if you keep current car until that year + switch to new car
      - Compare against just keeping the current car forever

    The optimal sell year minimizes the combined long-term cost.

    Returns:
      - optimal_year: best year to sell
      - analysis: year-by-year comparison
      - recommendation: text summary
    """
    current_tco = calculate_tco(current_car, holding_years=max_years, discount_rate=discount_rate)
    new_car_tco = calculate_tco(new_car, holding_years=max_years, discount_rate=discount_rate)

    new_car_euac = new_car_tco["optimal_euac"]  # best-case EUAC for new car

    analysis = []
    for year in range(1, max_years):
        marginal = marginal_cost_of_keeping(current_tco, year)
        current_euac = current_tco["euac"][year - 1]
        resale_at_year = current_tco["year_by_year"][year - 1]["resale_value"]

        # Net cost of switching at this year:
        # You get resale value back, but need to pay for new car
        switch_net_cost = new_car.purchase_price - resale_at_year

        # Is the marginal cost of keeping > EUAC of new car?
        should_switch = marginal > new_car_euac

        analysis.append({
            "year": year,
            "marginal_cost_of_keeping": round(marginal),
            "current_car_euac": current_euac,
            "new_car_euac": new_car_euac,
            "resale_value": resale_at_year,
            "switch_net_cost": round(switch_net_cost),
            "should_switch": should_switch,
        })

    # Find first year where switching is recommended
    switch_years = [a["year"] for a in analysis if a["should_switch"]]
    optimal = switch_years[0] if switch_years else None

    # Generate recommendation
    if optimal is None:
        recommendation = (
            f"Based on the analysis, keeping your {current_car.brand} {current_car.model} "
            f"remains more cost-effective than switching to the {new_car.brand} {new_car.model} "
            f"for the next {max_years} years. The marginal cost of keeping never exceeds "
            f"the new car's EUAC of ₹{new_car_euac:,.0f}/year."
        )
    else:
        resale_at_optimal = analysis[optimal - 1]["resale_value"]
        net_cost = analysis[optimal - 1]["switch_net_cost"]
        recommendation = (
            f"Year {optimal} (age {current_car.current_age_years + optimal:.0f}) is the optimal "
            f"time to sell your {current_car.brand} {current_car.model}.\n"
            f"  - Expected resale: ₹{resale_at_optimal:,.0f}\n"
            f"  - Net switch cost: ₹{net_cost:,.0f}\n"
            f"  - After year {optimal}, keeping the car costs more per year "
            f"(₹{analysis[optimal-1]['marginal_cost_of_keeping']:,.0f}) "
            f"than the new car's annual cost (₹{new_car_euac:,.0f})."
        )

    return {
        "optimal_sell_year": optimal,
        "analysis": analysis,
        "current_car_optimal_hold": current_tco["optimal_hold_year"],
        "new_car_optimal_hold": new_car_tco["optimal_hold_year"],
        "recommendation": recommendation,
    }


def side_by_side_comparison(
    current_car: CarProfile,
    new_car: CarProfile,
    years: int = 10,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> dict:
    """
    Generate a side-by-side TCO comparison for visualization.

    Returns year-by-year data for both cars plus delta.
    """
    current_tco = calculate_tco(current_car, holding_years=years, discount_rate=discount_rate)
    new_car_tco = calculate_tco(new_car, holding_years=years, discount_rate=discount_rate)

    comparison = []
    for i in range(years):
        c = current_tco["year_by_year"][i]
        n = new_car_tco["year_by_year"][i]
        comparison.append({
            "year": i + 1,
            "current_cumulative_tco": c["cumulative_tco"],
            "new_cumulative_tco": n["cumulative_tco"],
            "current_annual_cost": c["annual_total_cost"],
            "new_annual_cost": n["annual_total_cost"],
            "current_euac": c["euac"],
            "new_euac": n["euac"],
            "current_resale": c["resale_value"],
            "new_resale": n["resale_value"],
            "tco_delta": c["cumulative_tco"] - n["cumulative_tco"],
        })

    return {
        "comparison": comparison,
        "current_car_summary": current_tco["summary"],
        "new_car_summary": new_car_tco["summary"],
        "current_optimal_hold": current_tco["optimal_hold_year"],
        "new_optimal_hold": new_car_tco["optimal_hold_year"],
    }


def break_even_analysis(
    current_car: CarProfile,
    new_car: CarProfile,
    sell_year: int,
    max_combined_years: int = 15,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> dict:
    """
    If you sell the current car at `sell_year` and buy the new car,
    when does the total cost break even vs. just keeping the current car?

    Returns:
      - break_even_year: year when switch scenario becomes cheaper
      - keep_scenario: cumulative costs of keeping current car
      - switch_scenario: cumulative costs of selling at sell_year + buying new
    """
    current_tco = calculate_tco(current_car, holding_years=max_combined_years, discount_rate=discount_rate)
    new_car_tco = calculate_tco(new_car, holding_years=max_combined_years, discount_rate=discount_rate)

    keep_costs = current_tco["cumulative_tco"]

    # Switch scenario: TCO of current car up to sell_year + net purchase of new car + new car TCO
    if sell_year < 1 or sell_year > len(current_tco["year_by_year"]):
        return {"error": f"sell_year must be between 1 and {max_combined_years}"}

    current_tco_at_sell = current_tco["cumulative_tco"][sell_year - 1]
    resale_at_sell = current_tco["year_by_year"][sell_year - 1]["resale_value"]
    new_car_net_purchase = new_car.purchase_price - resale_at_sell

    switch_costs = []
    for year in range(1, max_combined_years + 1):
        if year <= sell_year:
            # Still driving current car
            switch_costs.append(current_tco["cumulative_tco"][year - 1])
        else:
            # Driving new car (year - sell_year into new car ownership)
            new_car_year = year - sell_year
            if new_car_year <= len(new_car_tco["cumulative_tco"]):
                new_car_cost = new_car_tco["cumulative_tco"][new_car_year - 1]
            else:
                new_car_cost = new_car_tco["cumulative_tco"][-1]
            switch_costs.append(current_tco_at_sell + new_car_net_purchase + new_car_cost)

    # Find break-even
    break_even = None
    for year in range(sell_year + 1, max_combined_years + 1):
        if switch_costs[year - 1] < keep_costs[year - 1]:
            break_even = year
            break

    return {
        "sell_year": sell_year,
        "resale_at_sell": resale_at_sell,
        "new_car_net_purchase": round(new_car_net_purchase),
        "break_even_year": break_even,
        "keep_scenario": keep_costs,
        "switch_scenario": switch_costs,
    }


def swap_scenarios(
    current_car: CarProfile,
    new_cars: list[CarProfile],
    max_years: int = 12,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> list[dict]:
    """
    Compare multiple new car options against the current car.
    Returns a ranked list of swap recommendations.
    """
    results = []
    for new_car in new_cars:
        analysis = optimal_sell_year(current_car, new_car, max_years, discount_rate)
        comparison = side_by_side_comparison(current_car, new_car, max_years, discount_rate)

        results.append({
            "new_car": f"{new_car.brand} {new_car.model}",
            "new_car_price": new_car.purchase_price,
            "optimal_sell_year": analysis["optimal_sell_year"],
            "recommendation": analysis["recommendation"],
            "new_car_euac": analysis["analysis"][0]["new_car_euac"] if analysis["analysis"] else None,
            "analysis": analysis,
            "comparison": comparison,
        })

    # Sort by new car EUAC (lower is better)
    results.sort(key=lambda x: x.get("new_car_euac") or float("inf"))

    return results
