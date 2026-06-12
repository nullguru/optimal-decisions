"""
Polite HTTP session.

A single shared session with an identifying User-Agent, jittered delays,
exponential backoff on 429/5xx, a per-run request cap, and robots.txt checks.
Uses the stdlib only (urllib) so the package has no hard third-party dependency;
parsers may use bs4/lxml if installed but degrade gracefully if not.
"""

import random
import time
import urllib.request
import urllib.robotparser
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse

from . import config


class PoliteFetcher:
    def __init__(self):
        self._request_count = 0
        self._robots: dict = {}   # host -> RobotFileParser
        self._last_host_time: dict = {}

    # ── robots.txt ───────────────────────────────────────────────────────
    def _robots_for(self, url: str):
        host = urlparse(url).netloc
        if host not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            scheme = urlparse(url).scheme or "https"
            rp.set_url(f"{scheme}://{host}/robots.txt")
            try:
                rp.read()
            except Exception:
                rp = None  # robots unreadable -> be conservative below
            self._robots[host] = rp
        return self._robots[host]

    def _allowed(self, url: str) -> bool:
        if not config.RESPECT_ROBOTS:
            return True
        rp = self._robots_for(url)
        if rp is None:
            return False  # couldn't read robots -> don't crawl
        return rp.can_fetch(config.USER_AGENT, url)

    # ── throttling ───────────────────────────────────────────────────────
    def _throttle(self, url: str):
        host = urlparse(url).netloc
        last = self._last_host_time.get(host, 0)
        delay = config.MIN_DELAY_SECONDS + random.uniform(0, config.JITTER_SECONDS)
        wait = delay - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        self._last_host_time[host] = time.time()

    # ── fetch ────────────────────────────────────────────────────────────
    def get(self, url: str) -> str:
        """
        Fetch a URL politely. Returns the response body text, or "" on any
        failure / disallowed / cap reached (caller treats "" as no data).
        """
        if self._request_count >= config.MAX_REQUESTS_PER_RUN:
            return ""
        if not self._allowed(url):
            return ""

        for attempt in range(config.MAX_RETRIES):
            self._throttle(url)
            self._request_count += 1
            req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
            try:
                with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT) as resp:
                    charset = resp.headers.get_content_charset() or "utf-8"
                    return resp.read().decode(charset, errors="replace")
            except HTTPError as e:
                if e.code in (429, 500, 502, 503, 504):
                    time.sleep(config.BACKOFF_BASE ** attempt + random.uniform(0, 1))
                    continue
                return ""
            except (URLError, TimeoutError, Exception):
                time.sleep(config.BACKOFF_BASE ** attempt)
                continue
        return ""

    @property
    def request_count(self) -> int:
        return self._request_count
