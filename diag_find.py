"""Underdog test without selection: every moneyline in the last 85 days, no volume filter, so in-game trading can't pick the sample."""
import collections, json, math, re, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
jobs, seen, skipped = [], set(), collections.Counter()
for tag in ("ncaa-basketball", "nba", "nfl", "nhl"):
    for d in range(0, 85, 2):
        for i in range(20):
            q = urllib.parse.urlencode({"closed": "true", "tag_slug": tag, "limit": 50, "offset": i * 50,
                                        "end_date_min": fm(now - timedelta(days=d + 2)), "end_date_max": fm(now - timedelta(days=d))})
            try: b = P.http_json(f"{P.GAMMA}/events?{q}")
            except Exception as e: print("ERR", tag, d, str(e)[:80]); break
            for ev in b or []:
                for m in ev.get("markets", []):
                    if (m.get("sportsMarketType") or "").lower() != "moneyline" or m.get("id") in seen or " - " in (ev.get("title") or ""): continue
                    seen.add(m.get("id"))
                    st, ids, px = P.parse_time(m.get("gameStartTime")), js(m.get("clobTokenIds")), js(m.get("outcomePrices"))
                    if not st or len(ids) != 2 or len(px) != 2: skipped["fields"] += 1; continue
                    if {float(px[0]), float(px[1])} != {0.0, 1.0}: skipped["no clear result"] += 1; continue
                    if not now - timedelta(days=85) < st < now - timedelta(hours=4): continue
                    jobs.append({"tag": tag, "ev": ev["title"], "tok": ids[0], "win": float(px[0]), "vol": float(m.get("volumeNum") or 0), "st": int(st.timestamp())})
            if not b or len(b) < 50: break
print("JOBS", len(jobs), collections.Counter(j["tag"] for j in jobs), skipped)
def pull(j):
    for k in range(3):
        try:
            h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={j['tok']}&start={j['st'] - 6 * 3600}&end={j['st']}&bucket_seconds=1800").get("data") or []
            h = sorted((x["timestamp"], x["price"]) for x in h if 0 < x["price"] < 1 and x["timestamp"] <= j["st"])
            j["c"] = h[-1][1] if h else None; j["age"] = (j["st"] - h[-1][0]) // 60 if h else None; j["n"] = len({p for _, p in h})
            return j
        except Exception: time.sleep(1 + k)
    j["c"] = None; return j
with ThreadPoolExecutor(6) as ex: out = list(ex.map(pull, jobs))
ok = [j for j in out if j["c"]]; print("PRICED", len(ok), "of", len(out))
fee = lambda p: .05 * p * (1 - p)
mid = sorted(j["st"] for j in ok)[len(ok) // 2]
def stat(v):
    if len(v) < 5: return f"n={len(v)}"
    x = [a for a, _ in v]; m = sum(x) / len(x); se = math.sqrt(sum((a - m) ** 2 for a in x) / (len(x) - 1) / len(x))
    f = lambda y: f"{100 * sum(y) / len(y):+.1f}" if y else "-"
    return f"n={len(x)} avg={100 * m:+.2f}c se={100 * se:.2f} t={m / se:+.1f} older={f([a for a, s in v if s < mid])} newer={f([a for a, s in v if s >= mid])}"
B = ((.03, .1), (.1, .2), (.2, .35), (.35, .5), (.5, .65), (.65, .8), (.8, .9), (.9, .97))
for name, sel in (("EVERY GAME", lambda j: True), ("volume over 3000 (the flawed filter)", lambda j: j["vol"] >= 3000), ("volume under 3000", lambda j: j["vol"] < 3000)):
    for tag in ("all", "ncaa-basketball", "nba", "nfl", "nhl") if name == "EVERY GAME" else ("all",):
        for lo, hi in B:
            v = [(w - p - .005 - fee(p), j["st"]) for j in ok if sel(j) and (tag == "all" or j["tag"] == tag) for p, w in ((j["c"], j["win"]), (1 - j["c"], 1 - j["win"])) if lo <= p < hi]
            print("F", name, "|", tag, f"| {lo:.2f}-{hi:.2f}", stat(v))
