"""Spinny used-car listings. Best-effort JSON API parse; returns [] on failure."""

import json

from ..base import SiteParser, ParseResult
from .. import normalize as N

_API = "https://api.spinny.com/v3/api/listing/v3/?city=bangalore&page=1"


class SpinnyUsedParser(SiteParser):
    source_name = "spinny_used"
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
            for r in (data.get("results") or []):
                price = N.parse_price(r.get("price"))
                if price <= 0:
                    continue
                out.append(ParseResult(
                    kind="used", brand=N.norm_brand(r.get("make", "")),
                    model=N.norm_model(r.get("model", "")),
                    variant=N.norm_text(r.get("variant", "")),
                    city=N.norm_city(r.get("city", "bangalore")),
                    fuel_type=N.norm_fuel(r.get("fuel_type", "petrol")),
                    age_years=_age(r.get("manufacture_year")),
                    km_driven=N.parse_price(r.get("mileage")) or None,
                    num_owners=int(r.get("no_of_owners", 1) or 1),
                    asking_price=price,
                    listing_url=r.get("absolute_url", ""),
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
