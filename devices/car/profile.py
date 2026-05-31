"""
Car device adapter.

Wraps the existing CarProfile + helpers into the generic DeviceProfile interface.
All India-specific logic (depreciation tiers, IRDAI insurance, fuel, maintenance
bathtub curve) lives in devices/car/ — this file just wires them together.
"""

from typing import Optional
from ..base import DeviceProfile

from .depreciation import resale_value_over_years
from .fuel import fuel_cost_projected, get_fuel_price
from .insurance import insurance_cost_over_years, back_calculate_ex_showroom_from_idv
from .maintenance import maintenance_cost_over_years, guess_segment


class CarDeviceProfile(DeviceProfile):
    """
    A car as a DeviceProfile.

    Thin adapter: stores car-specific fields, then delegates to the same
    devices/car/ functions the original CarProfile used.
    """

    device_type = "car"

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
        monthly_km: float = 1000.0,
        city: str = "delhi",
        registration_city: str = "",
        bs_norm: str = "BS6",
        num_owners: int = 1,
        current_age_years: float = 0.0,
        current_km: float = 0.0,
        service_history: str = "authorized",
        has_extended_warranty: bool = False,
        insurance_addons: Optional[list] = None,
        original_ex_showroom: float = 0.0,
        current_idv: float = 0.0,
    ):
        super().__init__(purchase_price, brand, model, current_age_years, currency="INR")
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
        self.current_km = current_km
        self.service_history = service_history
        self.has_extended_warranty = has_extended_warranty
        self.insurance_addons = insurance_addons or ["zero_dep"]

        if original_ex_showroom > 0:
            self.original_ex_showroom = original_ex_showroom
        elif current_idv > 0 and current_age_years > 0:
            age_months = int(current_age_years * 12)
            self.original_ex_showroom = back_calculate_ex_showroom_from_idv(current_idv, age_months)
        else:
            self.original_ex_showroom = purchase_price

        # Pre-compute projections once (cache for repeated calls)
        self._max_years_cached = 0
        self._resale_cache = {}
        self._fuel_cache = []
        self._insurance_cache = []
        self._maintenance_cache = []

    @property
    def annual_km(self) -> float:
        return self.monthly_km * 12

    def _ensure_projections(self, max_year: int):
        if max_year <= self._max_years_cached:
            return
        n = max(max_year, 10)
        self._resale_cache = resale_value_over_years(
            self.original_ex_showroom, self.brand, self.model, self.fuel_type,
            self.annual_km, self.num_owners, self.registration_city,
            self.bs_norm, self.service_history, max_years=n,
            start_age=self.current_age_years, start_km=self.current_km,
        )
        self._fuel_cache = fuel_cost_projected(
            self.monthly_km, self.mileage_kmpl, self.fuel_type, self.city,
            inflation_rate=0.07, max_years=n,
        )
        self._insurance_cache = insurance_cost_over_years(
            self.original_ex_showroom, self.engine_cc, self.city, self.fuel_type,
            addons=self.insurance_addons, max_years=n,
            start_age=self.current_age_years,
        )
        self._maintenance_cache = maintenance_cost_over_years(
            self.segment, self.annual_km, self.transmission,
            self.has_extended_warranty, max_years=n,
            start_age=self.current_age_years,
        )
        self._max_years_cached = n

    def resale_value(self, year: int) -> float:
        self._ensure_projections(max(year, 1))
        # Year 0 = current market value (age=0 means brand new, or current age)
        if year == 0:
            return self._resale_cache[0]["resale_value"]
        return self._resale_cache[year]["resale_value"]

    def annual_operating_costs(self, year: int) -> dict:
        self._ensure_projections(year)
        i = year - 1
        fuel = self._fuel_cache[i]["annual_cost"]
        insurance = self._insurance_cache[i]["total_premium"]
        maintenance = self._maintenance_cache[i]["total"]
        return {
            "fuel": round(fuel),
            "insurance": round(insurance),
            "maintenance": round(maintenance),
            "total": round(fuel + insurance + maintenance),
        }
