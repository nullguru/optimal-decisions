"""
Generic Device TCO engine.

Any device type subclasses DeviceProfile and implements two methods:
  - resale_value(year: int) -> float
  - annual_operating_costs(year: int) -> dict[str, float]

calculate_device_tco() then computes the full TCO curve for any device.
"""

from abc import ABC, abstractmethod
from typing import Optional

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

    @property
    def display_name(self) -> str:
        return f"{self.brand} {self.model}".strip()


def calculate_device_tco(
    device: DeviceProfile,
    holding_years: int = 5,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
) -> dict:
    """
    Generic TCO calculation for any DeviceProfile.

    Returns:
      year_by_year         : full annual breakdown
      cumulative_tco       : running total cost at each year
      effective_annual_cost: cumulative TCO / years held
      euac                 : Equivalent Uniform Annual Cost (NPV-based)
      optimal_hold_year    : year with lowest EUAC (sweet spot)
    """
    year_by_year = []
    cumulative_tco = []
    effective_annual_cost = []
    euac_list = []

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
        running_total = (device.purchase_price - resale_curr) + sum(
            y["annual_operating_cost"] for y in year_by_year
        ) + op_total

        # EUAC
        pv_running_costs += _present_value(op_total, discount_rate, year)
        pv_resale = _present_value(resale_curr, discount_rate, year)
        pv_total = device.purchase_price - pv_resale + pv_running_costs
        euac = pv_total * _capital_recovery_factor(discount_rate, year)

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
        year_by_year.append(row)
        cumulative_tco.append(round(running_total))
        effective_annual_cost.append(round(running_total / year))
        euac_list.append(round(euac))

    optimal_year = euac_list.index(min(euac_list)) + 1

    return {
        "device": {
            "device_type": device.device_type,
            "brand": device.brand,
            "model": device.model,
            "purchase_price": device.purchase_price,
            "current_age_years": device.current_age_years,
            "market_value_now": round(resale_now),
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
