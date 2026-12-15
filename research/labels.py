"""Free: which tags hold the extra sports, and how our parser labels them."""
import collections, json, time, urllib.parse
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc)
ev = P.fetch_window(["games"], 40, 30); pre = collections.defaultdict(collections.Counter); ex = {}
for e in ev:
    s = e["slug"].split("-")[0]
    for t in e.get("tags") or []: pre[s][t["slug"]] += 1
    ex.setdefault(s, e)
for s in ("cs2", "dota2", "lol", "val", "atp", "wta", "cwbb", "nhl", "cfb", "ufc", "boxing", "zuffa", "euroleague"):
    if s in ex:
        qs = [q for q in P.parse_events([ex[s]])]; print("TAG", s, pre[s].most_common(6), "|", ex[s]["title"], "|", sorted({m.get("sportsMarketType") for m in ex[s]["markets"]}, key=str)[:8], "| parsed", [(q.mtype, q.team or q.side, q.line, q.ou, q.teams, str(q.start)[:16]) for q in qs if q.mtype in ("ml", "spread", "total")][:4])
    else: print("TAG", s, "none in 30h")
for t in ("esports", "counter-strike-2", "cs2", "dota-2", "valorant", "league-of-legends", "tennis", "nhl", "cfb", "cwbb", "ncaa-womens-basketball", "womens-college-basketball", "boxing", "ufc", "mma"):
    t0 = time.time()
    try: e = P.fetch_window([t], 10, 9); print("FETCH", t, len(e), collections.Counter(x["slug"].split("-")[0] for x in e).most_common(5), round(time.time() - t0, 1), "s")
    except Exception as x: print("FETCH", t, "ERR", str(x)[:60])
