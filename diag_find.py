"""Cloud check of live Kalshi matching on today's real games. Free, saves nothing, sends nothing."""
import collections, time
from datetime import datetime, timezone, timedelta
import kalshi as KA, pm_watch as W, polymarket_scanner as P
now = datetime.now(timezone.utc); t = time.time(); ev = P.fetch_window(["ncaa-basketball", "nba", "nfl"], 6, 24); D = KA.load(); print("CHK loaded", sum(map(len, D.values())), "kalshi lines in", round(time.time() - t, 1), "s")
c, tot, hit, bad, gaps = {}, collections.Counter(), collections.Counter(), [], []
for q in P.parse_events(ev):
    if not q.start or not now < q.start < now + timedelta(hours=16) or not .2 <= q.ask <= .8 or q.ask - q.bid > .03: continue
    k = KA.price(q, D, c); tot[q.mtype] += 1
    if not k: continue
    hit[q.mtype] += 1; d = (k[0] + k[1]) / 2 - (q.ask + q.bid) / 2; gaps.append(abs(d))
    if abs(d) > .04 and k[1] - k[0] < .04: bad.append((q.event, P.label(q), q.bid, q.ask, k))
m = [v for v in c.values()]; gaps.sort()
print("CHK games matched", sum(x is not None for x in m), "of", len(m), "unmatched", [k[0] for k, v in c.items() if not v][:10])
print("CHK lines", dict(tot), "priced", dict(hit), "median gap", round(gaps[len(gaps) // 2], 4), "p90", round(gaps[int(.9 * len(gaps))], 4), "over 4c", len(bad), bad[:6])
s = {}; import os
for i in range(2):
    x = W.kalshi_lag("/tmp/k.json", ev, D, s, datetime.now(timezone.utc)); print("CHK scan", i + 1, "cheap now", len(s), "logged", [(e["event"], e["label"], e["entry_ask"], e["kalshi"], e["edge"]) for e in x])
    time.sleep(40); ev = P.fetch_window(["ncaa-basketball", "nba", "nfl"], 6, 24); D = KA.load()
