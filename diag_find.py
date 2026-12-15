"""Free: list college basketball names, times and depth on Polymarket."""
import collections
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc)
ev = P.fetch_window(["ncaa-basketball"], 6, 30)
by = collections.defaultdict(list)
for q in P.parse_events(ev):
    if q.start and now - timedelta(hours=3) < q.start < now + timedelta(hours=30):
        by[(q.event, q.start.isoformat()[:16])].append(q)
for (e, s), qs in sorted(by.items(), key=lambda x: x[0][1]):
    t = [q for q in qs if q.liq >= 5000 and q.ask - q.bid <= .05]
    print("G", e, "|", s, "|", qs[0].slug[:45], "| ok", len(t), "| ml", next((sorted({q.team or q.side for q in qs if q.mtype == 'ml'}) for _ in [0]), None), "| spr", sorted({q.team for q in qs if q.mtype == 'spread'}))
print("TITLES", [e.get("title") for e in ev if " - " not in (e.get("title") or "")][:20])
