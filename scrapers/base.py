"""
SiteParser ABC + fault-isolated parse wrapper.

Each source implements a SiteParser. `safe_parse` guarantees that a broken
selector or unexpected markup in one source is caught, logged, recorded in
source_health, and that source skipped — it never crashes the run or sibling
sources.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ParseResult:
    """One normalized record. Either a new-car price or a used listing."""
    kind: str                       # "new_car" | "used"
    brand: str
    model: str
    variant: str = ""
    city: str = ""
    fuel_type: str = "petrol"
    # new-car fields
    ex_showroom: Optional[float] = None
    on_road_price: Optional[float] = None
    # used-listing fields
    age_years: Optional[float] = None
    km_driven: Optional[float] = None
    num_owners: int = 1
    asking_price: Optional[float] = None
    original_ex_showroom: Optional[float] = None
    listing_url: str = ""


class SiteParser(ABC):
    source_name: str = "unknown"
    kind: str = "used"

    def __init__(self, fetcher):
        self.fetcher = fetcher

    @abstractmethod
    def fetch_and_parse(self, max_pages: int = 1) -> list:
        """Return a list[ParseResult]. May raise — wrapped by safe_parse."""


def safe_parse(parser: SiteParser, max_pages: int = 1) -> dict:
    """
    Run a parser without ever propagating an exception.

    Returns {"rows": [ParseResult...], "error": str|None}.
    """
    try:
        rows = parser.fetch_and_parse(max_pages=max_pages) or []
        return {"rows": rows, "error": None}
    except Exception as e:  # noqa: BLE001 — deliberate broad catch for isolation
        return {"rows": [], "error": f"{type(e).__name__}: {e}"}
