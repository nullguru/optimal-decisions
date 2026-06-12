"""
Scrapers package — optional, offline data-sourcing layer.

This package refreshes a curated reference cache (data/market_cache.json) that
the core TCO engine *optionally* consults via devices/car/market_data.py. The
engine never imports this package and works fully without it; scraping is a
separate, opt-in step run via `cli.py scrape refresh`.

LEGAL / ToS NOTE: Many sites restrict automated access. This package respects
robots.txt, throttles requests, caches aggressively, identifies its User-Agent,
and prefers public/JSON endpoints. The operator is responsible for ensuring use
complies with each site's terms. Treat scraped data as best-effort reference.
"""
