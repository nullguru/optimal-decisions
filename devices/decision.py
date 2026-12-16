"""
Keep or replace?

calculate_device_tco() finds the cheapest-per-year lifespan of ONE device.
That's the right question when buying, but "should I sell the one I own?" is
a different question: it depends on what you'd replace it with.

This module uses the standard replacement rule from engineering economics:

  * The replacement ("challenger") is worth buying when its best cost per year
    (EUAC, today's rupees) is lower than the best cost per year of keeping
    the current device ("defender") from now on.
  * Starting from each future year s, we compute the defender's best cost per
    year if you keep it from s onward. The first year where that exceeds the
    challenger's cost per year is when to replace.

Comparing whole remaining-life costs (not one year at a time) keeps the answer
stable when maintenance is lumpy (a tyre change one year, a clutch the next).

Running costs are in today's prices, so fuel only matters when the two devices
use different amounts of it.
"""

from .base import DEFAULT_DISCOUNT_RATE, DeviceProfile, euac_series


def _best(series: list) -> tuple:
    """(min value, 1-based year of the min)."""
    best = min(series)
    return best, series.index(best) + 1


def keep_or_replace(
    current: DeviceProfile,
    replacement: DeviceProfile = None,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> dict:
    """
    Compare keeping `current` with switching to `replacement`.

    `replacement` defaults to current.default_replacement() (e.g. the same car
    bought new at today's on-road price). Returns None if there is nothing to
    compare against.

    Result keys:
      verdict            : "replace_now" | "keep"
      reason             : see below
      sell_in_years      : years from today until replacing is cheaper
                           (0 = now; None = keep for the rest of its life)
      life_years         : remaining useful life of the current device
      current_cost_per_year     : best cost per year of keeping it from today
      replacement_cost_per_year : best cost per year of the replacement
      replacement_best_hold     : the replacement's own ideal lifespan
      yearly_saving_by_keeping  : replacement minus current (negative = replacing saves)
      keep_from_year     : [{year, cost_per_year}] best cost of keeping from year s
      next_year_cost     : cost of keeping it one more year (lost value + interest + running)
      replacement        : description of the replacement
    """
    challenger = replacement if replacement is not None else current.default_replacement()
    if challenger is None:
        return None

    r = discount_rate

    # Challenger: its best cost per year over its own life.
    c_series = euac_series(challenger, challenger.life_years(), r)
    c_best, c_hold = _best(c_series)

    # Defender: best cost per year of keeping it from year s onward.
    life = current.life_years()
    keep_from = []
    for s in range(life):
        series = euac_series(current, life - s, r, start_year=s)
        keep_from.append(min(series))

    sell_in = next((s for s, d in enumerate(keep_from) if d > c_best), None)
    past_eol = current.past_end_of_life
    if past_eol:
        sell_in = 0

    # Cost of keeping it exactly one more year, as a year-end amount:
    # value you give up now (with interest) minus value left next year, plus running costs.
    v0 = current.starting_value()
    v1 = current.resale_value(1)
    next_year = v0 * (1 + r) - v1 + float(current.decision_operating_costs(1).get("total", 0))

    return {
        "verdict": "replace_now" if sell_in == 0 else "keep",
        # why: "end_of_life" (past ban / updates ended), "cheaper_to_replace",
        # "cheaper_to_keep" (replace at sell_in), or "keep_to_end_of_life".
        "reason": ("end_of_life" if past_eol else
                   "cheaper_to_replace" if sell_in == 0 else
                   "cheaper_to_keep" if sell_in is not None else
                   "keep_to_end_of_life"),
        "sell_in_years": sell_in,
        "life_years": life,
        "current_cost_per_year": round(keep_from[0]),
        "replacement_cost_per_year": round(c_best),
        "replacement_best_hold": c_hold,
        "yearly_saving_by_keeping": round(c_best - keep_from[0]),
        "keep_from_year": [{"year": s, "cost_per_year": round(d)} for s, d in enumerate(keep_from)],
        "next_year_cost": round(next_year),
        "discount_rate": r,
        "replacement": {
            "device_type": challenger.device_type,
            "brand": challenger.brand,
            "model": challenger.model,
            "price": round(challenger.purchase_price),
            "is_new": not challenger.is_owned,
            "is_default": replacement is None,
            "label": getattr(challenger, "replacement_label", None)
                     or f"{challenger.display_name}" + ("" if challenger.is_owned else " (new)"),
        },
    }
