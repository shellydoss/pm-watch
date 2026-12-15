"""Free: live prices for today's capper picks on Polymarket (real cost) and Kalshi."""
import json, time
from datetime import datetime, timezone
import kalshi as KA, pm_watch as W, polymarket_scanner as P, polymarket_model as M
want = [("East Tennessee State", "spread", (-6.5, -7.5, -8.5), "East Tennessee State Buccaneers", ""), ("South Carolina Gamecocks", "spread", (-2.5, -3.5), "South Carolina Gamecocks", ""), ("Duquesne", "total", (134.5, 135.5, 136.5), "", "under")]
ev = P.fetch_window(["ncaa-basketball"], 6, 24); D = KA.load(); c = {}; now = int(time.time())
print("CAP now", datetime.now(timezone.utc))
for q in P.parse_events(ev):
    for e, mt, lines, team, ou in want:
        if e in q.event and q.mtype == mt and q.line in lines and (q.ou == ou if mt == "total" else q.team == team):
            r5, r100 = W.real_cost(q.token, 5), W.real_cost(q.token, 100)
            h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={q.token}&start={now - 3 * 3600}&end={now}&bucket_seconds=60").get("data") or []
            h = sorted((x["timestamp"], x["price"]) for x in h)
            at = lambda m: next((p for t, p in reversed(h) if t <= now - m * 60), None)
            print("CAP", json.dumps({"event": q.event, "label": P.label(q), "line": q.line, "bid": q.bid, "ask": q.ask, "cost5": r5, "cost100": r100, "allin5": r5 and round(M.buy_cost(r5, .05), 4), "mid_2h": at(120), "mid_75m": at(75), "mid_60m": at(60), "mid_30m": at(30), "mid_now": at(0), "kalshi": KA.price(q, D, c), "start": q.start.isoformat(), "token": q.token, "slug": q.slug}))
