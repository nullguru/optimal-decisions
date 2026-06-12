"""
Cars24 used-car listings.

Cars24 exposes a JSON search API; prefer it over HTML scraping. The endpoint
shape drifts, so this is best-effort and returns [] on any failure.
"""

import json

from ..base import SiteParser, ParseResult
from .. import normalize as N

# Public-ish listing API (shape subject to change without notice).
_API = "https://api.cars24.com/buy-used-car?city=bangalore&page=1"


class Cars24UsedParser(SiteParser):
    source_name = "cars24_used"
    kind = "used"

    def fetch_and_parse(self, max_pages: int = 1) -> list:
        body = self.fetcher.get(_API)
        if not body:
            return []
        try:
            data = json.loads(body)
        except (json.JSONDecodeError, ValueError):
            return []
        return self._extract(data)

    def _extract(self, data: dict) -> list:
        out = []
        try:
            results = (data.get("results") or data.get("content") or [])
            for r in results:
                price = N.parse_price(r.get("price") or r.get("listingPrice"))
                if price <= 0:
                    continue
                out.append(ParseResult(
                    kind="used", brand=N.norm_brand(r.get("make", "")),
                    model=N.norm_model(r.get("model", "")),
                    variant=N.norm_text(r.get("variant", "")),
                    city=N.norm_city(r.get("city", "bangalore")),
                    fuel_type=N.norm_fuel(r.get("fuelType", "petrol")),
                    age_years=_age(r.get("year")),
                    km_driven=N.parse_price(r.get("odometer")) or None,
                    num_owners=int(r.get("ownerNumber", 1) or 1),
                    asking_price=price,
                    listing_url=r.get("url", ""),
                ))
        except Exception:
            return out
        return out


def _age(year):
    from datetime import datetime
    try:
        return max(datetime.now().year - int(year), 0)
    except (ValueError, TypeError):
        return None
