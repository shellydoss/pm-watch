"""Free: real order books for temperature markets right now, by hours since local midnight."""
import collections, json, re, urllib.parse
from datetime import datetime, timezone
import polymarket_scanner as P
js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
now = datetime.now(timezone.utc); rows = []
for i in range(7):
    for e in P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"active": "true", "closed": "false", "tag_slug": "daily-temperature", "limit": 50, "offset": i * 50})) or []:
        s = re.search(r"metar\?ids=([A-Z]{4})\S*?date=(\S+?)Z", e.get("resolutionSource") or "")
        if not s: continue
        # the link's window ends ~2h after the local day ends
        hrs = 24 - ((datetime.fromisoformat(s[2] + "+00:00") - now).total_seconds() / 3600 - 2)
        for m in e["markets"]:
            b, a = m.get("bestBid") or 0, m.get("bestAsk") or 1
            for p, q, t in ((b, a, js(m["clobTokenIds"])[0]), (1 - a, 1 - b, js(m["clobTokenIds"])[1])):
                if .5 <= (p + q) / 2 < .65 and 0 <= hrs < 24: rows.append((hrs, q - p, e["title"], m["groupItemTitle"], q, t))
by = collections.defaultdict(list)
for r in rows: by[int(r[0] // 4) * 4].append(r)
for k in sorted(by):
    v = sorted(x[1] for x in by[k]); dep = []
    for r in by[k][:25]:
        try:
            asks = sorted(P.book(r[5])[1]); usd = sh = 0
            for p, s in asks:
                t = min(s, (20 - usd) / p); usd += t * p; sh += t
                if usd >= 19.99: break
            if usd >= 19.99: dep.append(usd / sh - (r[4] - r[1] / 2))
        except Exception: pass
    dep.sort(); print("BOOK local hour", k, "n", len(v), "spread median", round(v[len(v) // 2], 3), "p75", round(v[3 * len(v) // 4], 3), "| cost above mid for $20: median", round(dep[len(dep) // 2], 3) if dep else None, "fillable", len(dep), "of", min(25, len(by[k])))
