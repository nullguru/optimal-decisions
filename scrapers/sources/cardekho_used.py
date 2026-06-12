"""CarDekho used-car listings (for validation). Best-effort __NEXT_DATA__ parse."""

from ..base import SiteParser, ParseResult
from .. import normalize as N
from ._nextdata import extract_next_data

_BASE = "https://www.cardekho.com"


class CarDekhoUsedParser(SiteParser):
    source_name = "cardekho_used"
    kind = "used"

    SEED_PATHS = ["/used-cars+in+bangalore"]

    def fetch_and_parse(self, max_pages: int = 1) -> list:
        rows = []
        for path in self.SEED_PATHS:
            for page in range(1, max(max_pages, 1) + 1):
                url = f"{_BASE}{path}?page={page}"
                data = extract_next_data(self.fetcher.get(url))
                rows.extend(self._extract(data))
        return rows

    def _extract(self, data: dict) -> list:
        out = []
        try:
            listings = (data.get("props", {}).get("pageProps", {}).get("listings") or [])
            for l in listings:
                price = N.parse_price(l.get("price"))
                if price <= 0:
                    continue
                out.append(ParseResult(
                    kind="used", brand=N.norm_brand(l.get("brand", "")),
                    model=N.norm_model(l.get("model", "")),
                    variant=N.norm_text(l.get("variant", "")),
                    city=N.norm_city(l.get("city", "")),
                    fuel_type=N.norm_fuel(l.get("fuelType", "petrol")),
                    age_years=_age_from_year(l.get("makeYear")),
                    km_driven=_num(l.get("kmDriven")),
                    num_owners=int(l.get("owners", 1) or 1),
                    asking_price=price,
                    listing_url=l.get("url", ""),
                ))
        except Exception:
            return out
        return out


def _num(v) -> float:
    try:
        return float(str(v).replace(",", "").split()[0])
    except (ValueError, IndexError, AttributeError):
        return 0.0


def _age_from_year(year) -> float:
    from datetime import datetime
    try:
        return max(datetime.now().year - int(year), 0)
    except (ValueError, TypeError):
        return 0.0
