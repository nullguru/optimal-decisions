"""
Scraper configuration: source registry, politeness settings, TTLs.

ToS caveat: see scrapers/__init__.py. Keep scraping opt-in, throttled, and out
of the engine's default path.
"""

# Identifying User-Agent (politeness — let sites attribute traffic).
USER_AGENT = "optimal-decisions-bot/0.1 (+personal TCO research; respectful crawl)"

# Politeness / rate-limiting
MIN_DELAY_SECONDS = 2.0          # base delay between requests to the same host
JITTER_SECONDS = 1.5             # added random 0..jitter
MAX_RETRIES = 3
BACKOFF_BASE = 2.0               # exponential backoff multiplier on 429/5xx
REQUEST_TIMEOUT = 15
MAX_REQUESTS_PER_RUN = 200       # hard cap per refresh invocation
RESPECT_ROBOTS = True

# Cache freshness (days). New-car prices move slowly; used listings churn fast.
TTL_NEW_CARS_DAYS = 30
TTL_USED_LISTINGS_DAYS = 7

# Source registry. `kind` is "new_car" or "used". `parser` is the dotted path
# to the SiteParser subclass. Sources can be enabled/disabled here.
SOURCES = {
    "cardekho_newcar": {
        "kind": "new_car",
        "parser": "scrapers.sources.cardekho_newcar.CarDekhoNewCarParser",
        "enabled": True,
        "needs_browser": False,   # prefer __NEXT_DATA__ / JSON endpoints
    },
    "cardekho_used": {
        "kind": "used",
        "parser": "scrapers.sources.cardekho_used.CarDekhoUsedParser",
        "enabled": True,
        "needs_browser": False,
    },
    "cars24_used": {
        "kind": "used",
        "parser": "scrapers.sources.cars24_used.Cars24UsedParser",
        "enabled": True,
        "needs_browser": False,
    },
    "spinny_used": {
        "kind": "used",
        "parser": "scrapers.sources.spinny_used.SpinnyUsedParser",
        "enabled": True,
        "needs_browser": False,
    },
}
