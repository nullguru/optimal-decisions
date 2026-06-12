"""
CarDekho new-car ex-showroom / on-road prices.

Strategy: fetch the model price page and parse the inlined __NEXT_DATA__ JSON
(no headless browser). Selectors WILL drift; everything is best-effort and the
parser returns [] rather than raising — safe_parse records any error.
"""

from ..base import SiteParser, ParseResult
from .. import normalize as N
from ._nextdata import extract_next_data

_BASE = "https://www.cardekho.com"


class CarDekhoNewCarParser(SiteParser):
    source_name = "cardekho_newcar"
    kind = "new_car"

    # Seed list of model price pages to refresh. Extend as needed.
    SEED_PATHS = [
        "/hyundai/creta/price-in-bangalore",
        "/maruti-suzuki/swift/price-in-delhi",
    ]

    def fetch_and_parse(self, max_pages: int = 1) -> list:
        rows = []
        for path in self.SEED_PATHS[:max(max_pages, 1) * len(self.SEED_PATHS)]:
            html = self.fetcher.get(_BASE + path)
            data = extract_next_data(html)
            rows.extend(self._extract(data))
        return rows

    def _extract(self, data: dict) -> list:
        """Walk the Next.js state for variant price rows. Defensive throughout."""
        out = []
        try:
            page = data.get("props", {}).get("pageProps", {})
            variants = (page.get("variantList") or page.get("variants") or [])
            brand = N.norm_brand(page.get("brandName", ""))
            model = N.norm_model(page.get("modelName", ""))
            city = N.norm_city(page.get("cityName", ""))
            for v in variants:
                ex = N.parse_price(v.get("price") or v.get("exShowroomPrice"))
                if ex <= 0:
                    continue
                out.append(ParseResult(
                    kind="new_car", brand=brand, model=model,
                    variant=N.norm_text(v.get("variantName", "")),
                    city=city, fuel_type=N.norm_fuel(v.get("fuelType", "petrol")),
                    ex_showroom=ex,
                    on_road_price=N.parse_price(v.get("onRoadPrice")) or None,
                ))
        except Exception:
            return out  # partial results are fine; safe_parse logs nothing here
        return out
