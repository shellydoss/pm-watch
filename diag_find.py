"""Cloud check: college basketball on Polymarket - matching, depth and coverage vs Pinnacle. 3 credits."""
import collections, os
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc)
for tag in ("ncaab", "cbb", "college-basketball", "ncaa-basketball", "nba", "nhl", "nfl"):
    try:
        ev = P.fetch_window([tag], 4, 48)
    except Exception as e:
        print("TAG", tag, "ERR", str(e)[:80]); continue
    qs = [q for q in P.parse_events(ev) if q.start and now < q.start < now + timedelta(hours=48)]
    c = collections.defaultdict(list)
    for q in qs:
        c[q.mtype].append(q)
    print("TAG", tag, len(ev), "events", {k: (len(v), "medliq", round(sorted(x.liq for x in v)[len(v) // 2]), "tight", sum(x.ask - x.bid <= .03 and x.liq >= 5000 for x in v)) for k, v in c.items()})
    if tag in ("ncaab", "cbb", "college-basketball"):
        print("  EX", sorted({(q.event, q.slug) for q in qs if q.mtype == "ml"})[:6])
ev = P.fetch_window(["ncaab", "cbb", "college-basketball"], 4, 48)
refs = P.fetch_reference(os.environ["ODDS_KEY"].strip(), ["basketball_ncaab"], "pinnacle,draftkings,fanduel,betmgm,caesars")
print("REFS", len(refs), "pinnacle", sum(r["src"] == "pinnacle" for r in refs), P.HDR)
seen = {}
for q in P.parse_events(ev):
    if q.event in seen or not q.start or q.start < now:
        continue
    r = P.game_for(q, refs)
    seen[q.event] = (f"{r['away']} @ {r['home']}" if r else None, q.start.isoformat()[:16])
print("MATCHED", sum(v[0] is not None for v in seen.values()), "of", len(seen))
for k, v in list(seen.items())[:60]:
    print("M", k, "=>", v)
for r in refs[:70]:
    print("R", r["away"], "@", r["home"], r["src"], str(r["start"])[:16])
