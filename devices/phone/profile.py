"""
Smartphone TCO model.

Depreciation tiers are based on real-world Indian resale market data:
  - iPhone (Apple)  : slowest depreciation, strong brand hold
  - Android Premium : fast year-1 drop, slower after
  - Android Mid     : rapid depreciation, near-zero after 4 years
  - Android Budget  : very fast, near-zero after 3 years

Operating costs:
  - Screen repair probability (increases with age)
  - Battery replacement (year 2-3 typically)
  - Accessories (case, charger, etc.) — user-defined or default
  - Optional: monthly plan cost (user can include or exclude)

End of life:
  - A phone's practical life ends when software updates stop (banking/UPI
    apps follow, and resale buyers lose interest). Resale value falls as the
    end of support approaches, and the best-year search stops there.
"""

from ..base import DeviceProfile
from .depreciation import (
    PHONE_DEPRECIATION_TIERS,
    PHONE_MODEL_OVERRIDES,
    REPAIR_COSTS,
    get_phone_tier,
    phone_support_years,
    retention_at_year,
    support_resale_factor,
)

DEFAULT_ANNUAL_ACCESSORIES = 1500   # case, screen protector, cable, etc.


class PhoneDeviceProfile(DeviceProfile):
    """
    A smartphone as a DeviceProfile.

    Minimal inputs required:
      purchase_price, brand, model
    Optional:
      monthly_plan   — include monthly carrier plan in TCO (default: excluded)
      accessories_pa — annual accessories spend (default: ₹1,500)
    """

    device_type = "phone"

    def __init__(
        self,
        purchase_price: float,
        brand: str,
        model: str = "",
        current_age_years: float = 0.0,
        monthly_plan: float = 0.0,      # e.g., 299/mo Jio plan; 0 = exclude
        accessories_per_year: float = DEFAULT_ANNUAL_ACCESSORIES,
        currency: str = "INR",
    ):
        super().__init__(purchase_price, brand, model, current_age_years, currency)
        self.monthly_plan = monthly_plan
        self.accessories_per_year = accessories_per_year

        self._tier = get_phone_tier(brand, model)
        key = f"{brand.lower()} {model.lower()}"
        override = PHONE_MODEL_OVERRIDES.get(key, {})
        self._retention_multiplier = override.get("retention_multiplier", 1.0)
        self._repair = REPAIR_COSTS[self._tier]
        self.support_years = phone_support_years(brand, model, self._tier)

    def end_of_life_age(self) -> float:
        """Software updates stop at this age."""
        return float(self.support_years)

    @property
    def end_of_life_rule(self) -> str:
        return f"Software updates end ~{self.support_years} years after launch"

    def default_replacement(self) -> "PhoneDeviceProfile":
        """The same phone bought new at the same price (today's rupees)."""
        new = PhoneDeviceProfile(
            purchase_price=self.purchase_price, brand=self.brand, model=self.model,
            current_age_years=0.0, monthly_plan=self.monthly_plan,
            accessories_per_year=self.accessories_per_year,
        )
        new.replacement_label = f"a new {self.display_name} (or similar)"
        return new

    def resale_value(self, year: int) -> float:
        effective_age = self.current_age_years + year
        if year == 0 and self.current_age_years <= 0:
            return float(self.purchase_price)
        support_factor = support_resale_factor(self.support_years - effective_age)
        retention = retention_at_year(self._tier, int(effective_age), self._retention_multiplier)
        # Partial year: interpolate between floor and ceiling year
        floor_age = int(effective_age)
        frac = effective_age - floor_age
        if frac > 0:
            r_floor = retention_at_year(self._tier, floor_age, self._retention_multiplier)
            r_ceil = retention_at_year(self._tier, floor_age + 1, self._retention_multiplier)
            retention = r_floor + frac * (r_ceil - r_floor)
        return round(self.purchase_price * max(retention * support_factor, 0.02))

    def annual_operating_costs(self, year: int) -> dict:
        effective_year = int(self.current_age_years + year)

        # Expected repair cost (probability-weighted)
        probs = self._repair["screen_repair_probability_by_year"]
        prob_idx = min(effective_year - 1, len(probs) - 1)
        screen_repair = self._repair["screen_repair"] * probs[max(prob_idx, 0)]

        # Battery replacement — one-time cost in the expected year
        battery = 0.0
        if effective_year == self._repair["battery_replacement_year"]:
            battery = self._repair["battery_replacement"]

        plan_annual = self.monthly_plan * 12
        accessories = self.accessories_per_year

        total = screen_repair + battery + plan_annual + accessories
        return {
            "screen_repair_expected": round(screen_repair),
            "battery_replacement": round(battery),
            "plan": round(plan_annual),
            "accessories": round(accessories),
            "total": round(total),
        }

    @property
    def tier(self) -> str:
        return self._tier
