"""
Generic Device TCO engine.

Any device type subclasses DeviceProfile and implements two methods:
  - resale_value(year: int) -> float
  - annual_operating_costs(year: int) -> dict[str, float]

calculate_device_tco() then computes the full TCO curve for any device.
"""

from abc import ABC, abstractmethod
from typing import Optional

from .ranges import Band, band

DEFAULT_DISCOUNT_RATE = 0.085  # ~Indian FD rate / opportunity cost


def _present_value(amount: float, rate: float, year: int) -> float:
    if rate <= 0:
        return amount
    return amount / (1 + rate) ** year


def _capital_recovery_factor(rate: float, years: int) -> float:
    if rate <= 0 or years <= 0:
        return 1.0
    f = (1 + rate) ** years
    return (rate * f) / (f - 1)


class DeviceProfile(ABC):
    """
    Base class for any owned device.

    Subclasses must implement:
      - resale_value(year)
      - annual_operating_costs(year)  -> dict with at minimum {"total": float}

    Attributes:
      device_type   : "car" | "phone" | "laptop" | ...
      purchase_price: what the user paid
      brand / model : for display
      current_age_years: age at the time of analysis (0 = brand new)
    """

    device_type: str = "generic"

    # Fractional uncertainty around the expected resale value (drives the
    # low/expected/high confidence bands). Subclasses may override.
    resale_spread: float = 0.20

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
        All recurring costs for the given year of ownership.
        Must include a 'total' key. Other keys are device-specific breakdowns.
        """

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


def calculate_device_tco(
    device: DeviceProfile,
    holding_years: int = 5,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    with_ranges: bool = True,
) -> dict:
    """
    Generic TCO calculation for any DeviceProfile.

    Returns:
      year_by_year         : full annual breakdown
      cumulative_tco       : running total cost at each year
      effective_annual_cost: cumulative TCO / years held
      euac                 : Equivalent Uniform Annual Cost (NPV-based)
      optimal_hold_year    : year with lowest EUAC (sweet spot)

    When `with_ranges` is True (default), each year row additionally carries
    low/expected/high bands (resale_value_band, cumulative_tco_band, euac_band)
    driven by resale-value uncertainty. All existing keys keep their meaning
    (= expected), so legacy consumers are unaffected.
    """
    year_by_year = []
    cumulative_tco = []
    effective_annual_cost = []
    euac_list = []
    euac_band_list = []
    # band-tracking accumulators (low/high resale -> high/low cost)
    euac_low_track = []
    euac_high_track = []

    pv_running_costs = 0.0
    running_total = 0.0

    resale_now = device.resale_value(0)

    for i in range(holding_years):
        year = i + 1

        operating = device.annual_operating_costs(year)
        op_total = float(operating.get("total", 0))

        resale_prev = device.resale_value(year - 1)
        resale_curr = device.resale_value(year)
        depreciation_loss = resale_prev - resale_curr

        # Cumulative TCO: (purchase - current resale) + all operating so far
        prior_operating = sum(y["annual_operating_cost"] for y in year_by_year)
        running_total = (device.purchase_price - resale_curr) + prior_operating + op_total

        # EUAC
        pv_running_costs += _present_value(op_total, discount_rate, year)
        pv_resale = _present_value(resale_curr, discount_rate, year)
        pv_total = device.purchase_price - pv_resale + pv_running_costs
        crf = _capital_recovery_factor(discount_rate, year)
        euac = pv_total * crf

        row = {
            "year": year,
            "age_years": device.current_age_years + year,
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
            cum_low = (device.purchase_price - rb.high) + prior_operating + op_total
            cum_high = (device.purchase_price - rb.low) + prior_operating + op_total
            pv_resale_low = _present_value(rb.low, discount_rate, year)
            pv_resale_high = _present_value(rb.high, discount_rate, year)
            euac_low = (device.purchase_price - pv_resale_high + pv_running_costs) * crf
            euac_high = (device.purchase_price - pv_resale_low + pv_running_costs) * crf
            row["resale_value_band"] = rb.to_dict()
            row["cumulative_tco_band"] = Band(cum_low, running_total, cum_high).to_dict()
            row["euac_band"] = Band(euac_low, euac, euac_high).to_dict()
            euac_band_list.append(row["euac_band"])
            euac_low_track.append(euac_low)
            euac_high_track.append(euac_high)

        year_by_year.append(row)
        cumulative_tco.append(round(running_total))
        effective_annual_cost.append(round(running_total / year))
        euac_list.append(round(euac))

    optimal_year = euac_list.index(min(euac_list)) + 1

    result = {
        "device": {
            "device_type": device.device_type,
            "brand": device.brand,
            "model": device.model,
            "purchase_price": device.purchase_price,
            "current_age_years": device.current_age_years,
            "market_value_now": round(resale_now),
            "on_road_breakdown": getattr(device, "on_road_breakdown", None) and
                getattr(device, "on_road_breakdown")["breakdown"],
        },
        "year_by_year": year_by_year,
        "cumulative_tco": cumulative_tco,
        "effective_annual_cost": effective_annual_cost,
        "euac": euac_list,
        "optimal_hold_year": optimal_year,
        "optimal_euac": min(euac_list),
        "summary": {
            "total_operating": sum(y["annual_operating_cost"] for y in year_by_year),
            "total_depreciation": device.purchase_price - year_by_year[-1]["resale_value"],
            "final_resale_value": year_by_year[-1]["resale_value"],
            "purchase_advantage": round(resale_now - device.purchase_price),
        },
    }

    if with_ranges:
        result["euac_band"] = euac_band_list
        opt_band = euac_band_list[optimal_year - 1]
        result["optimal_euac_band"] = opt_band
        # Sweet-spot range: the U-curve bottom is flat, so any year whose
        # expected EUAC is within 5% of the minimum is effectively as good.
        # This "you can sell anywhere in years X-Y" signal is far more useful
        # than the cheapest year on each perturbed resale track (which always
        # collapses to year 1, since high early resale makes bailing cheap).
        min_euac = min(euac_list)
        tied = [y for y, e in enumerate(euac_list, start=1) if e <= min_euac * 1.05]
        result["optimal_hold_year_band"] = {
            "low": min(tied) if tied else optimal_year,
            "expected": optimal_year,
            "high": max(tied) if tied else optimal_year,
        }
        result["summary"]["final_resale_value_band"] = year_by_year[-1]["resale_value_band"]

    return result
