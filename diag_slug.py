import json, sys
import polymarket_scanner as P
for slug in sys.argv[1:]:
    print("=== slug", slug)
    for e in P.http_json(f"{P.GAMMA}/events?slug={slug}") or []:
        for m in e.get("markets", []):
            if m.get("sportsMarketType") in ("moneyline", "spreads", "totals"):
                print(" ", m.get("sportsMarketType"), "|", m.get("question"), "| outcomes", m.get("outcomes"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| line", m.get("line"), "| liq", m.get("liquidityNum"), "| start", m.get("gameStartTime"))
