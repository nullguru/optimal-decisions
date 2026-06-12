"""
Shared helper: extract embedded JSON state from server-rendered HTML.

Many Indian car sites are Next.js apps that inline their initial state in a
<script id="__NEXT_DATA__"> tag. Parsing that JSON avoids needing a headless
browser. Returns {} if not present.
"""

import json
import re

_NEXT_RE = re.compile(
    r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.DOTALL
)


def extract_next_data(html: str) -> dict:
    if not html:
        return {}
    m = _NEXT_RE.search(html)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except (json.JSONDecodeError, ValueError):
        return {}
