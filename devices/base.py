"""
Generic Device TCO engine.

Any device type subclasses DeviceProfile and implements two methods:
  - resale_value(year: int) -> float
  - annual_operating_costs(year: int) -> dict[str, float]

calculate_device_tco() then computes the full cost curve for any device, and
devices.decision.keep_or_replace() answers "should I sell it now?".

Two views of cost
-----------------
* Cash view (what you will actually pay): the year-by-year rows, cumulative
  totals and cost breakdowns. Fuel prices rise with inflation here.
* Decision view (when to sell): the cost-per-year figures ("EUAC") and the
  best-year answers. These are in today's rupees: running costs at today's
  prices, discounted at a REAL (after-inflation) rate. Every other input
  (resale curves, maintenance, insurance) is already in today's prices, so
  this keeps the maths consistent, and it stops rising fuel prices from
  pushing the sell date earlier: a replacement burns fuel too.

Sunk cost
---------
For a device you already own, money already lost to depreciation can't be
recovered by keeping or selling, so it doesn't affect the decision. The
forward-looking analysis starts from what the device is worth today (what you
give up by not selling it). The amount already lost is reported separately.
"""

from abc import ABC, abstractmethod

from .ranges import Band, band

# Real (after-inflation) discount rate: ~8.5% fixed-deposit return minus ~5%
# consumer inflation. Used for every decision metric.
DEFAULT_DISCOUNT_RATE = 0.035

# Nominal opportunity cost (Indian FD rate), kept for reference/legacy callers.
NOMINAL_DISCOUNT_RATE = 0.085

# Expected costs within this fraction of the minimum count as "about as good"
# (the bottom of the cost curve is flat, so a range is more honest than a year).
SWEET_SPOT_TOLERANCE = 0.05


def _present_value(amount: float, rate: float, year: int) -> float:
    if rate <= 0:
        return amount
    return amount / (1 + rate) ** year


def _capital_recovery_factor(rate: float, years: int) -> float:
    if years <= 0:
        return 1.0
    if rate <= 0:
        return 1.0 / years
    f = (1 + rate) ** years
    return (rate * f) / (f - 1)


class DeviceProfile(ABC):
    """
    Base class for any owned device.

    Subclasses must implement:
      - resale_value(year)            year 0 = today, year N = N years from now
      - annual_operating_costs(year)  -> dict with at minimum {"total": float}

    Subclasses may override:
      - decision_operating_costs(year): running costs at today's prices (default:
        same as annual_operating_costs). Override when cash costs are inflated.
      - life_years(): how many more years the device can realistically be used.
      - default_replacement(): the device you'd buy instead (for keep-or-replace).

    Attributes:
      device_type      : "car" | "phone" | "laptop" | ...
      purchase_price   : what the user paid (or the on-road price for a new car)
      brand / model    : for display
      current_age_years: age at the time of analysis (0 = brand new)
    """

    device_type: str = "generic"

    # Fractional uncertainty around the expected resale value (drives the
    # low/expected/high confidence bands). Subclasses may override.
    resale_spread: float = 0.20

    # Default useful life from new, in years. Subclasses refine via life_years().
    max_life_years: int = 15

    def __init__(
        self,
        purchase_price: float,
        brand: str,
        model: str = "",
        current_age_years: float = 0.0,
        currency: str = "INR",
    ):
        self.purchase_price = purchase_price
        self.brand = brand
        self.model = model
        self.current_age_years = current_age_years
        self.currency = currency

    @abstractmethod
    def resale_value(self, year: int) -> float:
        """Market resale value after `year` additional years of ownership."""

    @abstractmethod
    def annual_operating_costs(self, year: int) -> dict:
        """
        All recurring costs for the given year of ownership, as cash.
        Must include a 'total' key. Other keys are device-specific breakdowns.
        """

    def decision_operating_costs(self, year: int) -> dict:
        """Running costs for `year` in today's prices (used for decisions)."""
        return self.annual_operating_costs(year)

    def end_of_life_age(self) -> float:
        """Age at which the device stops being usable (ban, end of updates...)."""
        return float(self.max_life_years)

    def life_years(self) -> int:
        """Remaining useful life from today, in whole years (at least 1)."""
        return max(1, int(round(self.end_of_life_age() - self.current_age_years)))

    @property
    def past_end_of_life(self) -> bool:
        return self.current_age_years >= self.end_of_life_age()

    def default_replacement(self):
        """The device you'd buy instead, or None if there's no sensible default."""
        return None

    @property
    def is_owned(self) -> bool:
        """True when the device is already owned (not a purchase being considered)."""
        return self.current_age_years > 0

    def starting_value(self) -> float:
        """
        The capital tied up in the device at the start of the analysis.

        New device: what you pay for it. Owned device: what you could sell it
        for today, because that's what keeping it costs you. What you
        originally paid is a sunk cost. A used device you are about to buy
        (`buy_price` set): what you pay for it.
        """
        if getattr(self, "buy_price", None):
            return self.buy_price  # a used device being bought now: you pay its price
        return self.resale_value(0) if self.is_owned else self.purchase_price

    def resale_value_band(self, year: int) -> Band:
        """
        Low/expected/high resale value for a year. Default is a symmetric
        +-resale_spread band around the point estimate; subclasses may
        override to widen/narrow based on data confidence.
        """
        return band(self.resale_value(year), self.resale_spread)

    @property
    def display_name(self) -> str:
        return f"{self.brand} {self.model}".strip()


def euac_series(device: DeviceProfile, years: int, discount_rate: float = DEFAULT_DISCOUNT_RATE,
                start_year: int = 0) -> list:
    """
    Cost per year (EUAC, today's rupees) of owning `device` from `start_year`
    for 1..years more years and then selling it.

    EUAC_k = (V_s - PV(V_{s+k}) + sum PV(running costs)) x CRF(k)
    """
    capital = device.starting_value() if start_year == 0 else device.resale_value(start_year)
    out = []
    pv_ops = 0.0
    for k in range(1, years + 1):
        ops = float(device.decision_operating_costs(start_year + k).get("total", 0))
        pv_ops += _present_value(ops, discount_rate, k)
        pv_resale = _present_value(device.resale_value(start_year + k), discount_rate, k)
        out.append((capital - pv_resale + pv_ops) * _capital_recovery_factor(discount_rate, k))
    return out


def calculate_device_tco(
    device: DeviceProfile,
    holding_years: int = 5,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    with_ranges: bool = True,
    analysis_years: int = None,
) -> dict:
    """
    Full cost analysis for any DeviceProfile.

    `holding_years` is how long the user plans to keep the device. It sets the
    plan totals in `summary`, but NOT the best-year answer: that is searched
    over the device's whole remaining life (`analysis_years`, default
    max(holding_years, device.life_years())), so it no longer just echoes the
    horizon the user picked.

    Returns:
      year_by_year          : full annual breakdown (cash costs + decision EUAC)
      cumulative_tco        : cash cost from today if sold at the end of year N
      effective_annual_cost : cumulative_tco / N (simple average, cash)
      euac                  : cost per year in today's rupees if sold after N years
      optimal_hold_year     : N with the lowest EUAC (years from today)
      optimal_at_limit      : True if the best year is the last year analysed
                              (costs were still falling when the analysis stopped)
      summary               : totals for the user's planned holding period
    """
    plan_years = max(1, int(holding_years))
    life = device.life_years()
    n_years = int(analysis_years) if analysis_years else max(plan_years, life)
    plan_years = min(plan_years, n_years)

    resale_now = device.resale_value(0)
    start_value = device.starting_value()

    year_by_year = []
    cumulative_tco = []
    effective_annual_cost = []
    euac_list = []
    euac_band_list = []

    pv_decision_ops = 0.0
    cash_ops_so_far = 0.0

    for year in range(1, n_years + 1):
        operating = device.annual_operating_costs(year)
        op_total = float(operating.get("total", 0))
        decision_op_total = float(device.decision_operating_costs(year).get("total", 0))

        resale_prev = device.resale_value(year - 1) if year > 1 else start_value
        resale_curr = device.resale_value(year)
        depreciation_loss = resale_prev - resale_curr

        # Cash cost from today if you sell at the end of this year.
        prior_ops = cash_ops_so_far
        cash_ops_so_far += op_total
        running_total = (start_value - resale_curr) + cash_ops_so_far

        # Decision metric: cost per year in today's rupees.
        pv_decision_ops += _present_value(decision_op_total, discount_rate, year)
        crf = _capital_recovery_factor(discount_rate, year)
        euac = (start_value - _present_value(resale_curr, discount_rate, year) + pv_decision_ops) * crf

        row = {
            "year": year,
            "age_years": round(device.current_age_years + year, 2),
            "resale_value": round(resale_curr),
            "depreciation_loss": round(depreciation_loss),
            "annual_operating_cost": round(op_total),
            "annual_total_cost": round(depreciation_loss + op_total),
            "cumulative_tco": round(running_total),
            "effective_annual_cost": round(running_total / year),
            "euac": round(euac),
            "cost_breakdown": {k: round(v) for k, v in operating.items() if k != "total"},
        }

        if with_ranges:
            rb = device.resale_value_band(year)
            # Higher resale -> lower cost, so cost-low uses resale-high.
            cum_low = (start_value - rb.high) + prior_ops + op_total
            cum_high = (start_value - rb.low) + prior_ops + op_total
            euac_low = (start_value - _present_value(rb.high, discount_rate, year) + pv_decision_ops) * crf
            euac_high = (start_value - _present_value(rb.low, discount_rate, year) + pv_decision_ops) * crf
            row["resale_value_band"] = rb.to_dict()
            row["cumulative_tco_band"] = Band(cum_low, running_total, cum_high).to_dict()
            row["euac_band"] = Band(euac_low, euac, euac_high).to_dict()
            euac_band_list.append(row["euac_band"])

        year_by_year.append(row)
        cumulative_tco.append(round(running_total))
        effective_annual_cost.append(round(running_total / year))
        euac_list.append(round(euac))

    # Only years within the device's useful life can be "best" (e.g. a car
    # can't be kept past an NCR ban, however cheap that would look on paper).
    search = euac_list[:min(n_years, life)]
    min_euac = min(search)
    optimal_year = search.index(min_euac) + 1
    plan_row = year_by_year[plan_years - 1]

    result = {
        "device": {
            "device_type": device.device_type,
            "brand": device.brand,
            "model": device.model,
            "purchase_price": device.purchase_price,
            "current_age_years": device.current_age_years,
            "market_value_now": round(resale_now),
            "starting_value": round(start_value),
            "is_owned": device.is_owned,
            "life_years": life,
            "end_of_life_age": device.end_of_life_age(),
            "past_end_of_life": device.past_end_of_life,
            "end_of_life_rule": getattr(device, "end_of_life_rule", None),
            "current_km": round(device.current_km) if hasattr(device, "current_km") else None,
            "km_estimated": bool(getattr(device, "km_estimated", False)),
            "on_road_breakdown": getattr(device, "on_road_breakdown", None) and
                getattr(device, "on_road_breakdown")["breakdown"],
        },
        "holding_years": plan_years,
        "analysis_years": n_years,
        "year_by_year": year_by_year,
        "cumulative_tco": cumulative_tco,
        "effective_annual_cost": effective_annual_cost,
        "euac": euac_list,
        "optimal_hold_year": optimal_year,
        "optimal_euac": min_euac,
        # True when costs were still falling at the end of the device's life:
        # the answer is then "keep it as long as you can".
        "optimal_at_limit": optimal_year == len(search),
        "plan_exceeds_life": int(holding_years) > life,
        "summary": {
            "holding_years": plan_years,
            "total_operating": sum(y["annual_operating_cost"] for y in year_by_year[:plan_years]),
            "total_depreciation": round(start_value - plan_row["resale_value"]),
            "final_resale_value": plan_row["resale_value"],
            "plan_cost": plan_row["cumulative_tco"],
            "plan_cost_per_year": plan_row["euac"],
            "purchase_advantage": round(resale_now - device.purchase_price),
            "already_lost": round(max(device.purchase_price - resale_now, 0)) if device.is_owned else 0,
        },
        "basis": {
            "discount_rate": discount_rate,
            "decision_prices": "today's prices (real terms)",
            "cash_prices": "fuel rises with inflation",
        },
    }

    # Sweet-spot range: the U-curve bottom is flat, so any year whose expected
    # cost per year is within 5% of the minimum is effectively as good.
    tied = [y for y, e in enumerate(search, start=1) if e <= min_euac + abs(min_euac) * SWEET_SPOT_TOLERANCE]
    result["optimal_hold_year_band"] = {
        "low": min(tied),
        "expected": optimal_year,
        "high": max(tied),
    }

    if with_ranges:
        result["euac_band"] = euac_band_list
        result["optimal_euac_band"] = euac_band_list[optimal_year - 1]
        result["summary"]["final_resale_value_band"] = plan_row["resale_value_band"]

    return result
