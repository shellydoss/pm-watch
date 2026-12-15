import json
import polymarket_scanner as P
for e in P.http_json(f"{P.GAMMA}/events?slug=nfl-pit-jax-2026-12-15") or []:
    print("EVENT", e.get("title"))
    for m in e.get("markets", []):
        if m.get("sportsMarketType") in ("first_touchdowns",) or "touchdown" in (m.get("question") or "").lower():
            print("  ", m.get("sportsMarketType"), "|", m.get("question"), "| outcomes", m.get("outcomes"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| liq", m.get("liquidityNum"))
import urllib.parse
r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote('Steelers Jaguars First Touchdown')}&limit_per_type=10&events_status=active")
for e in r.get("events", []):
    if "jaguars" in (e.get("title") or "").lower():
        print("SEARCH EVENT", e.get("title"), e.get("slug"))
