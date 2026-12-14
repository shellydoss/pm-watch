import json, sys, urllib.parse
import polymarket_scanner as P
q = sys.argv[1]
r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote(q)}&limit_per_type=10&events_status=active")
for e in (r.get("events") or []):
    t = (e.get("title") or "")
    if not any(k in t.lower() for k in ("east carolina", "ecu", "pirates", "gamecocks")):
        continue
    print("EVENT", t, "| slug", e.get("slug"), "| end", e.get("endDate"))
    for m in P.http_json(f"{P.GAMMA}/events?slug={e.get('slug')}")[0].get("markets", []):
        if m.get("sportsMarketType") in ("moneyline", "spreads", "totals"):
            print("  ", m.get("sportsMarketType"), "|", m.get("question"), "| outcomes", m.get("outcomes"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| liq", m.get("liquidityNum"), "| start", m.get("gameStartTime"))
