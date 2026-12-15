"""Cloud check of the new Kalshi comparisons: how many lines match and how far apart the real prices are. Read only."""
import time, collections
from datetime import datetime, timezone
import polymarket_scanner as P, kalshi as K, kalshi_more as KM, pm_watch as W
from concurrent.futures import ThreadPoolExecutor
now = datetime.now(timezone.utc); t0 = time.time()
ev = P.fetch_window(["nba", "nfl", "cfb", "ncaa-basketball", "cwbb", "nhl", "soccer"], 20, 60, 50); print("XK events", len(ev), int(time.time() - t0))
g = K.load(); t0 = time.time(); st = collections.Counter(); qs = KM.quotes(ev, g, now, 60, st); print("XK quotes", len(qs), int(time.time() - t0), "s")
for k in sorted({x[:2] for x in st}): print("XK ST", k, "listed", st[k + ("listed",)], "matched", st[k + ("matched",)])
x = [(q, kb, d) for q, kb, d in qs if kb[1] - kb[0] <= .0301 and .1 <= (kb[0] + kb[1]) / 2 <= .85 and q.ask < .9]
print("XK tight on kalshi", len(x))
gap = lambda z: (z[1][0] + z[1][1]) / 2 - P.buy_cost(z[0].ask)
h = collections.defaultdict(list)
for z in x: h[z[0].slug.split("-")[0] + " " + z[0].mtype].append(gap(z))
for k, l in sorted(h.items()): print("XK GAP", k, "n", len(l), "median %.1fc" % (100 * sorted(l)[len(l) // 2]), ">=1.5c", sum(v >= .015 for v in l))
for q in ev[:0]: pass
for z in sorted(x, key=gap, reverse=True)[:45]:
    q = z[0]; c = W.real_cost(q.token, 10)
    print("XK TOP %.1fc" % (100 * gap(z)), q.slug, "|", q.text, "| pm %.2f/%.2f" % (q.bid, q.ask), "real", c and round(c, 3), "| kalshi %.2f/%.2f" % z[1], z[2])
seen = set()
for z in qs:
    k = z[0].slug.split("-")[0] + z[0].mtype
    if k not in seen: seen.add(k); print("XK EX", z[0].slug, "|", z[0].text, "|", z[0].bid, z[0].ask, z[1], z[2])
for e in ev:
    for m in e.get("markets") or []:
        if m.get("sportsMarketType") in ("points", "anytime_touchdowns", "first_touchdowns", "passing_yards") and m["sportsMarketType"] not in seen:
            seen.add(m["sportsMarketType"]); (lambda *a: None)("XK RULE", m["sportsMarketType"], (m.get("description") or "")[-1500:].replace("\n", " "))

import sys; sys.path.insert(0, "research")
import who_overpays; who_overpays.main()
