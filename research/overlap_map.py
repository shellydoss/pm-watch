"""Free: where Polymarket and Kalshi overlap right now - every sport and market type, volumes, spreads and fees."""
import collections, json, time, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
K = "https://api.elections.kalshi.com/trade-api/v2"; now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
def g(p, **k):
    for i in range(5):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(f"{K}{p}?" + urllib.parse.urlencode(k), headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = e; time.sleep(1 + i)
    print("ERR", p, str(err)[:80]); return {}
# Polymarket: all games starting in the next 4 days, grouped by slug prefix and market type
c = collections.defaultdict(list); ev = []
seen = set()
for h in range(0, 120, 12):
    for i in range(40):
        try: b = P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"active": "true", "closed": "false", "tag_slug": "games", "limit": 50, "offset": i * 50, "end_date_min": fm(now + timedelta(hours=h)), "end_date_max": fm(now + timedelta(hours=h + 12))})) or []
        except RuntimeError: break
        ev += [e for e in b if e["id"] not in seen]; seen |= {e["id"] for e in b}
        if len(b) < 50: break
print("POLY events", len(ev))
for e in ev:
    for m in e.get("markets", []):
        b, a = m.get("bestBid") or 0, m.get("bestAsk") or 1
        if .15 < (a + b) / 2 < .85: c[(e["slug"].split("-")[0], m.get("sportsMarketType"))].append((a - b, float(m.get("liquidityNum") or 0), float(m.get("volumeNum") or 0), (m.get("feeSchedule") or {}).get("rate")))
pre = collections.Counter(e["slug"].split("-")[0] for e in ev)
for (s, t), v in sorted(c.items(), key=lambda x: -sum(y[2] for y in x[1]))[:70]:
    sp = sorted(x[0] for x in v); print("PM", s, "|", t, "| games", pre[s], "lines", len(v), "median gap", round(sp[len(sp) // 2], 3), "tight", sum(x <= .02 for x in sp), "volume", round(sum(x[2] for x in v)), "fee", collections.Counter(x[3] for x in v).most_common(1)[0][0])
# Kalshi: sports series with live volume
s = g("/series", category="Sports").get("series", []); print("KSERIES", len(s))
tot = collections.defaultdict(lambda: [0, 0.0, []]); cur = ""; t0 = time.time()
for _ in range(120):
    r = g("/events", status="open", limit=200, with_nested_markets="true", **({"cursor": cur} if cur else {}))
    for e in r.get("events", []):
        if e.get("category") not in ("Sports", "Economics", "Climate and Weather", "Financials", "Politics", "Entertainment", "Crypto", "Companies"): continue
        for m in e.get("markets", []):
            b, a = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 1)
            x = tot[(e["category"], e["series_ticker"])]; x[0] += 1; x[1] += float(m.get("volume_24h_fp") or 0)
            if .15 < (a + b) / 2 < .85: x[2].append(a - b)
    cur = r.get("cursor")
    if not cur or time.time() - t0 > 240: break
print("KEVENTS done", round(time.time() - t0), "s more" if cur else "all")
for (cat, t), (n, v, sp) in sorted(tot.items(), key=lambda x: -x[1][1])[:120]:
    sp.sort(); print("KA", cat, t, "lines", n, "vol24h", round(v), "near-even", len(sp), "median gap", round(sp[len(sp) // 2], 3) if sp else None)
