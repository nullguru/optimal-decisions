"""
Car device adapter.

Wraps the existing CarProfile + helpers into the generic DeviceProfile interface.
All India-specific logic (depreciation tiers, IRDAI insurance, fuel, maintenance
bathtub curve) lives in devices/car/ — this file just wires them together.
"""

from typing import Optional
from ..base import DeviceProfile

from .depreciation import resale_value_over_years, estimate_odometer
from .scrappage import end_of_life
from .fuel import fuel_cost_projected, get_fuel_price
from .insurance import insurance_cost_over_years, back_calculate_ex_showroom_from_idv
from .maintenance import maintenance_cost_over_years, guess_segment
from .onroad import build_on_road_price
from .market_data import get_reference_price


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
        market: str = "india",
        state: str = "",
        compute_on_road: bool = False,
    ):
        super().__init__(purchase_price, brand, model, current_age_years, currency="INR")
        self.market = market
        self.state = state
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
        # No odometer reading -> assume the owner's usual driving, not 0 km.
        self.current_km, self.km_estimated = estimate_odometer(
            current_age_years, current_km, monthly_km * 12)
        self.service_history = service_history
        self.has_extended_warranty = has_extended_warranty
        self.insurance_addons = insurance_addons or ["zero_dep"]

        if original_ex_showroom > 0:
            self.original_ex_showroom = original_ex_showroom
        elif current_idv > 0 and current_age_years > 0:
            age_months = int(current_age_years * 12)
            self.original_ex_showroom = back_calculate_ex_showroom_from_idv(current_idv, age_months)
        elif purchase_price <= 0:
            # No price supplied — try the curated reference cache (hybrid).
            ref = get_reference_price(brand, model, variant, city)
            self.original_ex_showroom = ref if ref else purchase_price
            if ref:
                self.purchase_price = ref
        else:
            self.original_ex_showroom = purchase_price

        # New-car on-road price build-up. For a brand-new car the entered
        # purchase_price is the EX-SHOWROOM figure; the user's real capital
        # outflow is the on-road price (ex-showroom + road tax + registration
        # + first-year insurance + ...). We set purchase_price (the EUAC
        # capital term) to the on-road total but keep original_ex_showroom as
        # the ex-showroom so depreciation/IDV always baseline correctly.
        self.on_road_breakdown = None
        if compute_on_road and current_age_years == 0:
            self.on_road_breakdown = build_on_road_price(
                ex_showroom=self.original_ex_showroom,
                state=self.state,
                fuel_type=self.fuel_type,
                engine_cc=self.engine_cc,
                city=self.city,
                market=self.market,
            )
            self.purchase_price = self.on_road_breakdown["on_road_price"]

        # Adjustable assumptions (see devices/assumptions.py). 1.0 = the model as built.
        self.resale_mult = 1.0        # resale prices vs. the model's estimate
        self.maintenance_mult = 1.0   # servicing & repairs vs. the segment's typical cost
        self.insurance_mult = 1.0     # premiums vs. the IRDAI-based estimate
        self.fuel_inflation = self.FUEL_INFLATION
        self.sell_discount = self.SELL_DISCOUNT  # you sell below the dealer's asking price
        self.ncb_years = 0  # claim-free years brought from the owner's last car (no-claim bonus moves with you)

        # Pre-compute projections once (cache for repeated calls)
        self._max_years_cached = 0
        self._resale_cache = {}
        self._fuel_cache = []
        self._insurance_cache = []
        self._maintenance_cache = []
        self._fuel_today_cache = []

    # Fuel price inflation for the cash view (decisions use today's prices).
    FUEL_INFLATION = 0.07
    # Resale estimates are dealer retail (calibrated on Spinny/Cars24 asking prices);
    # an owner selling gets roughly this much less. An assumption, not measured.
    SELL_DISCOUNT = 0.12

    @property
    def annual_km(self) -> float:
        return self.monthly_km * 12

    def _ensure_projections(self, max_year: int):
        if max_year <= self._max_years_cached:
            return
        n = max(max_year, 20)  # one pass covers any car's life (extending year by year was quadratic)
        self._resale_cache = resale_value_over_years(
            self.original_ex_showroom, self.brand, self.model, self.fuel_type,
            self.annual_km, self.num_owners, self.registration_city,
            self.bs_norm, self.service_history, max_years=n,
            start_age=self.current_age_years, start_km=self.current_km,
        )
        self._fuel_cache = fuel_cost_projected(
            self.monthly_km, self.mileage_kmpl, self.fuel_type, self.city,
            inflation_rate=self.fuel_inflation, max_years=n,
        )
        self._fuel_today_cache = fuel_cost_projected(
            self.monthly_km, self.mileage_kmpl, self.fuel_type, self.city,
            inflation_rate=0.0, max_years=n,
        )
        self._insurance_cache = insurance_cost_over_years(
            self.original_ex_showroom, self.engine_cc, self.city, self.fuel_type,
            addons=self.insurance_addons, max_years=n,
            start_age=self.current_age_years, start_claim_free=self.ncb_years,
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
        value = self._resale_cache[year]["resale_value"] * self._sale_factor()
        # An owner never gets more for it than the same car costs new today
        # (ex-showroom): without this cap a strong-resale model in the "good"
        # case could be worth more than it cost, i.e. a negative cost to own.
        if self.original_ex_showroom:
            value = min(value, self.original_ex_showroom)
        return value

    def _sale_factor(self) -> float:
        """What the owner gets: model (dealer retail) x adjustment x (1 - dealer spread)."""
        return self.resale_mult * (1.0 - self.sell_discount)

    def end_of_life_age(self) -> float:
        """Age at which the car must come off the road where it's registered."""
        return float(end_of_life(self.fuel_type, self.registration_city)[0])

    @property
    def end_of_life_rule(self) -> str:
        return end_of_life(self.fuel_type, self.registration_city)[1]

    def default_replacement(self) -> "CarDeviceProfile":
        """The same model bought new today, at its on-road price."""
        new = CarDeviceProfile(
            purchase_price=self.original_ex_showroom,
            brand=self.brand, model=self.model, variant=self.variant,
            fuel_type=self.fuel_type, engine_cc=self.engine_cc, segment=self.segment,
            transmission=self.transmission, mileage_kmpl=self.mileage_kmpl,
            monthly_km=self.monthly_km, city=self.city,
            registration_city=self.registration_city, bs_norm="BS6",
            num_owners=1, current_age_years=0.0, current_km=0.0,
            service_history="authorized", has_extended_warranty=self.has_extended_warranty,
            insurance_addons=list(self.insurance_addons), market=self.market,
            state=self.state, compute_on_road=True,
        )
        new.replacement_label = f"a new {self.display_name}"
        # Same market and cost assumptions for both sides of the comparison.
        new.resale_mult = self.resale_mult
        new.sell_discount = self.sell_discount
        new.maintenance_mult = self.maintenance_mult
        new.insurance_mult = self.insurance_mult
        new.fuel_inflation = self.fuel_inflation
        return new

    def decision_operating_costs(self, year: int) -> dict:
        """Running costs at today's fuel price (decisions are in today's rupees)."""
        return self._operating_costs(year, today_prices=True)

    def annual_operating_costs(self, year: int) -> dict:
        return self._operating_costs(year, today_prices=False)

    def _operating_costs(self, year: int, today_prices: bool) -> dict:
        self._ensure_projections(year)
        i = year - 1
        fuel_cache = self._fuel_today_cache if today_prices else self._fuel_cache
        fuel = fuel_cache[i]["annual_cost"]
        insurance = self._insurance_cache[i]["total_premium"] * self.insurance_mult
        maintenance = self._maintenance_cache[i]["total"] * self.maintenance_mult
        return {
            "fuel": round(fuel),
            "insurance": round(insurance),
            "maintenance": round(maintenance),
            "total": round(fuel + insurance + maintenance),
        }
