"""
Total Cost of Ownership (TCO) Calculator.

Aggregates:
  - Depreciation (via resale value loss)
  - Fuel costs (with inflation projection)
  - Insurance costs (with NCB progression)
  - Maintenance costs (bathtub curve + scheduled replacements)

Key metrics:
  - Cumulative TCO at any year
  - Effective Annual Cost = TCO / years (simple average)
  - EUAC = Equivalent Uniform Annual Cost (NPV-based, accounts for time value of money)
"""

from typing import Optional

from .depreciation import resale_value_over_years, calculate_resale_value
from .fuel import fuel_cost_projected, get_fuel_price
from .insurance import insurance_cost_over_years, back_calculate_ex_showroom_from_idv
from .maintenance import maintenance_cost_over_years, guess_segment


# Default discount rate: ~8.5% (roughly Indian FD rate / opportunity cost)
DEFAULT_DISCOUNT_RATE = 0.085


def _capital_recovery_factor(rate: float, years: int) -> float:
    """CRF(i, n) = i*(1+i)^n / ((1+i)^n - 1)"""
    if rate <= 0 or years <= 0:
        return 1.0
    factor = (1 + rate) ** years
    return (rate * factor) / (factor - 1)


def _present_value(amount: float, rate: float, year: int) -> float:
    """PV = amount / (1 + rate)^year"""
    if rate <= 0:
        return amount
    return amount / (1 + rate) ** year


class CarProfile:
    """Encapsulates all details needed for TCO calculation."""

    def __init__(
        self,
        purchase_price: float,
        brand: str,
        model: str = "",
        variant: str = "",
        fuel_type: str = "petrol",
        engine_cc: int = 1200,
        segment: str = "",
        transmission: str = "manual",
        mileage_kmpl: float = 15.0,
        monthly_km: float = 1000,
        city: str = "delhi",
        registration_city: str = "",
        bs_norm: str = "BS6",
        num_owners: int = 1,
        current_age_years: float = 0,
        current_km: float = 0,
        service_history: str = "authorized",
        has_extended_warranty: bool = False,
        insurance_addons: Optional[list[str]] = None,
        original_ex_showroom: float = 0,
        current_idv: float = 0,
    ):
        self.purchase_price = purchase_price
        self.current_idv = current_idv

        # For 2nd+ owners: resolve original ex-showroom price
        # Priority: explicit value > back-calculated from IDV > fall back to purchase price
        if original_ex_showroom > 0:
            self.original_ex_showroom = original_ex_showroom
        elif current_idv > 0 and current_age_years > 0:
            # Back-calculate from IDV using IRDAI schedule
            age_months = int(current_age_years * 12)
            self.original_ex_showroom = back_calculate_ex_showroom_from_idv(current_idv, age_months)
        else:
            self.original_ex_showroom = purchase_price
        self.brand = brand
        self.model = model
        self.variant = variant
        self.fuel_type = fuel_type
        self.engine_cc = engine_cc
        self.segment = segment or guess_segment(brand, model)
        self.transmission = transmission
        self.mileage_kmpl = mileage_kmpl
        self.monthly_km = monthly_km
        self.city = city
        self.registration_city = registration_city or city
        self.bs_norm = bs_norm
        self.num_owners = num_owners
        self.current_age_years = current_age_years
        self.current_km = current_km
        self.service_history = service_history
        self.has_extended_warranty = has_extended_warranty
        self.insurance_addons = insurance_addons or ["zero_dep"]

    @property
    def annual_km(self) -> float:
        return self.monthly_km * 12


def calculate_tco(
    car: CarProfile,
    holding_years: int = 10,
    discount_rate: float = DEFAULT_DISCOUNT_RATE,
    fuel_inflation: float = 0.07,
) -> dict:
    """
    Calculate comprehensive TCO for holding the car from now up to holding_years.

    Returns:
      - year_by_year: list of annual cost breakdowns
      - cumulative_tco: list of cumulative TCO at each year
      - effective_annual_cost: list of TCO/year at each year (simple average)
      - euac: list of EUAC at each year (NPV-based)
      - optimal_hold_year: year with minimum EUAC
    """
    # Get component projections
    fuel_proj = fuel_cost_projected(
        car.monthly_km, car.mileage_kmpl, car.fuel_type, car.city,
        inflation_rate=fuel_inflation, max_years=holding_years,
    )

    start_age = car.current_age_years
    start_km = car.current_km

    # Insurance IDV is based on original ex-showroom price, not what a 2nd owner paid
    insurance_proj = insurance_cost_over_years(
        car.original_ex_showroom, car.engine_cc, car.city, car.fuel_type,
        addons=car.insurance_addons, max_years=holding_years,
        start_age=start_age,
    )

    maintenance_proj = maintenance_cost_over_years(
        car.segment, car.annual_km, car.transmission,
        car.has_extended_warranty, max_years=holding_years,
        start_age=start_age,
    )

    # Resale is based on original ex-showroom (market doesn't care what you paid)
    resale_proj = resale_value_over_years(
        car.original_ex_showroom, car.brand, car.model, car.fuel_type,
        car.annual_km, car.num_owners, car.registration_city,
        car.bs_norm, car.service_history, max_years=holding_years,
        start_age=start_age, start_km=start_km,
    )

    # Build year-by-year breakdown
    year_by_year = []
    cumulative_tco = []
    effective_annual_cost = []
    euac_list = []
    running_total = 0
    pv_running_costs = 0

    for i in range(holding_years):
        year = i + 1
        fuel = fuel_proj[i]["annual_cost"]
        insurance = insurance_proj[i]["total_premium"]
        maintenance = maintenance_proj[i]["total"]
        resale = resale_proj[year]["resale_value"]
        # Use market resale values for annual depreciation (not purchase price)
        # This prevents distorted charts when 2nd owner paid well below/above market
        resale_prev_market = resale_proj[year - 1]["resale_value"]
        depreciation_loss = resale_prev_market - resale  # market value lost this year

        annual_operating = fuel + insurance + maintenance
        annual_total = annual_operating + depreciation_loss

        running_total = (car.purchase_price - resale) + sum(
            yy["annual_operating_cost"] for yy in year_by_year
        ) + annual_operating

        # NPV calculation for EUAC
        pv_annual = _present_value(annual_operating, discount_rate, year)
        pv_running_costs += pv_annual
        pv_resale = _present_value(resale, discount_rate, year)
        pv_total_cost = car.purchase_price - pv_resale + pv_running_costs
        crf = _capital_recovery_factor(discount_rate, year)
        euac = pv_total_cost * crf

        year_data = {
            "year": year,
            "age_years": car.current_age_years + year,
            "km_driven": car.current_km + car.annual_km * year,
            "fuel_cost": fuel,
            "insurance_cost": insurance,
            "maintenance_cost": maintenance,
            "annual_operating_cost": annual_operating,
            "depreciation_loss": round(depreciation_loss),
            "annual_total_cost": round(annual_total),
            "resale_value": resale,
            "cumulative_tco": round(running_total),
            "effective_annual_cost": round(running_total / year),
            "euac": round(euac),
            "maintenance_breakdown": maintenance_proj[i],
        }
        year_by_year.append(year_data)
        cumulative_tco.append(round(running_total))
        effective_annual_cost.append(round(running_total / year))
        euac_list.append(round(euac))

    # Find optimal hold year (minimum EUAC)
    optimal_year = euac_list.index(min(euac_list)) + 1

    return {
        "car": {
            "brand": car.brand,
            "model": car.model,
            "variant": car.variant,
            "purchase_price": car.purchase_price,
            "fuel_type": car.fuel_type,
            "segment": car.segment,
        },
        "year_by_year": year_by_year,
        "cumulative_tco": cumulative_tco,
        "effective_annual_cost": effective_annual_cost,
        "euac": euac_list,
        "optimal_hold_year": optimal_year,
        "optimal_euac": min(euac_list),
        "summary": {
            "total_fuel": sum(y["fuel_cost"] for y in year_by_year),
            "total_insurance": sum(y["insurance_cost"] for y in year_by_year),
            "total_maintenance": sum(y["maintenance_cost"] for y in year_by_year),
            "total_operating": sum(y["annual_operating_cost"] for y in year_by_year),
            "total_depreciation": car.purchase_price - year_by_year[-1]["resale_value"],
            "final_resale_value": year_by_year[-1]["resale_value"],
            "purchase_advantage": round(resale_proj[0]["resale_value"] - car.purchase_price),
            "market_value_at_purchase": round(resale_proj[0]["resale_value"]),
        },
    }


def quick_tco_summary(car: CarProfile, years: int = 5) -> str:
    """Generate a human-readable TCO summary for display."""
    result = calculate_tco(car, holding_years=max(years, 5))

    lines = []
    lines.append(f"TCO Summary: {car.brand} {car.model}")
    lines.append(f"Purchase Price: ₹{car.purchase_price:,.0f}")
    lines.append(f"Holding Period: {years} years | {car.annual_km * years:,.0f} km")
    lines.append("")

    s = result["summary"]
    tco = result["cumulative_tco"][years - 1]
    lines.append(f"Total Cost of Ownership ({years}yr): ₹{tco:,.0f}")
    lines.append(f"  Depreciation:  ₹{car.purchase_price - result['year_by_year'][years-1]['resale_value']:,.0f}")
    lines.append(f"  Fuel:          ₹{sum(y['fuel_cost'] for y in result['year_by_year'][:years]):,.0f}")
    lines.append(f"  Insurance:     ₹{sum(y['insurance_cost'] for y in result['year_by_year'][:years]):,.0f}")
    lines.append(f"  Maintenance:   ₹{sum(y['maintenance_cost'] for y in result['year_by_year'][:years]):,.0f}")
    lines.append(f"  Resale Value:  ₹{result['year_by_year'][years-1]['resale_value']:,.0f}")
    lines.append("")
    lines.append(f"Effective Annual Cost: ₹{result['effective_annual_cost'][years-1]:,.0f}/year")
    lines.append(f"EUAC: ₹{result['euac'][years-1]:,.0f}/year")
    lines.append(f"Optimal Hold Period: {result['optimal_hold_year']} years (EUAC: ₹{result['optimal_euac']:,.0f}/year)")

    return "\n".join(lines)
