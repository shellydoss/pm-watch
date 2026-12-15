"""Cloud check of the Kalshi test on live games in every sport. Free, saves nothing, sends nothing."""
import collections, time
from datetime import datetime, timezone, timedelta
import kalshi as KA, pm_watch as W, polymarket_scanner as P
def get(): return P.fetch_window(["ncaa-basketball", "nba", "nfl"], 6, 24) + P.fetch_window(KA.EXTRA_TAGS, 6, 9)
t = time.time(); ev = get(); D = KA.load(); now = datetime.now(timezone.utc); print("CHK load", round(time.time() - t, 1), "s", sum(map(len, D.values())), "kalshi lines")
c, tot, hit, bad, g = {}, collections.Counter(), collections.Counter(), [], collections.defaultdict(list)
for q in P.parse_events(ev) + KA.esports_quotes(ev):
    if not q.start or not now < q.start < now + timedelta(hours=12) or q.mtype not in ("ml", "spread", "total") or not .2 <= q.ask <= .8 or q.ask - q.bid > .03: continue
    s = q.slug.split("-")[0]; k = KA.price(q, D, c); tot[s] += 1
    if not k: continue
    hit[s] += 1; d = (k[0] + k[1] - q.ask - q.bid) / 2
    if k[1] - k[0] < .04:
        g[s].append(abs(d))
        if abs(d) > .04: bad.append((q.slug, P.label(q), round(q.bid, 3), round(q.ask, 3), k))
for s in tot: v = sorted(g[s]); print("CHK", s, "tight lines", tot[s], "priced on kalshi", hit[s], "median gap", v and round(v[len(v) // 2], 4), "max", v and round(v[-1], 3))
print("CHK unmatched", [k[0] for k, v in c.items() if not v][:14]); print("CHK over 4c", bad[:8])
s = {}
for i in range(3):
    x = W.kalshi_lag("/tmp/k.json", ev, D, s, datetime.now(timezone.utc)); print("CHK scan", i + 1, "cheap", len(s), "logged", [(e["sport"], e["event"], e["label"], e["entry_ask"], e["kalshi"], e["edge"], e["kt"], e["kflip"]) for e in x]); time.sleep(40); ev = get(); D = KA.load()
