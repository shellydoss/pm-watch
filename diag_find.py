import json, sys, urllib.parse
import polymarket_scanner as P
for q in sys.argv[1:]:
    print("=== search", q)
    try:
        r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote(q)}&limit_per_type=10&events_status=active")
        for e in (r.get("events") or [])[:10]:
            print(" EVENT", e.get("title"), "| slug", e.get("slug"), "| tags", [t.get("slug") for t in (e.get("tags") or [])][:6], "| start", e.get("startDate"), "| end", e.get("endDate"))
            for m in (e.get("markets") or [])[:12]:
                print("    ", m.get("sportsMarketType"), "|", m.get("question"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| closed", m.get("closed"))
    except Exception as ex:
        print("  search failed:", str(ex)[:150])
