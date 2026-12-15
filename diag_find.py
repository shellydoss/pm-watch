import collections, json, re, urllib.parse
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
seen = {}
for d in (1, 40, 70):
    for i in range(4):
        for e in P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"closed": "true", "tag_slug": "daily-temperature", "limit": 50, "offset": i * 50, "end_date_min": fm(now - timedelta(days=d + 2)), "end_date_max": fm(now - timedelta(days=d))})) or []:
            m = re.match(r"(Highest|Lowest) temperature in (.+?) on", e["title"])
            if m: seen.setdefault((m[2], d), e)
for (c, d), e in sorted(seen.items()):
    x = (e.get("description") or "").replace("\n", " ")
    if c in ("NYC", "London", "Tokyo", "Hong Kong") and d in (1, 70): print("FULL", c, d, x[:1500], "| SRC", e.get("resolutionSource"), e["markets"][0].get("resolutionSource"))
    elif d == 1: print("CITY", c, "|", (re.search(r"recorded (?:at|by) (?:the )?(.{5,110})", x) or [0, "?"])[1], "|", re.findall(r"https?://\S+", x)[:2], e.get("resolutionSource"))
