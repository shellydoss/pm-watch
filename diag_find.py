import json, sys, urllib.parse
import polymarket_scanner as P
seen = set()
def show(e):
    if e.get("slug") in seen:
        return
    seen.add(e.get("slug"))
    print("EVENT", e.get("title"), "| slug", e.get("slug"), "| tags", [t.get("slug") for t in (e.get("tags") or [])][:5], "| end", e.get("endDate"))
    for m in (P.http_json(f"{P.GAMMA}/events?slug={e.get('slug')}") or [{}])[0].get("markets", []):
        if m.get("sportsMarketType") in ("moneyline", "spreads", "totals"):
            print("  ", m.get("sportsMarketType"), "|", m.get("question"), "| outcomes", m.get("outcomes"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| liq", m.get("liquidityNum"))
keys = ("south carolina", "gamecocks", "east carolina", "ecu", "pirates")
for q in ["Gamecocks Pirates", "South Carolina East Carolina", "Gamecocks bowl", "ECU Pirates South Carolina Gamecocks", "South Carolina Gamecocks vs. East Carolina Pirates"]:
    try:
        r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote(q)}&limit_per_type=15&events_status=active")
        for e in (r.get("events") or []):
            if any(k in (e.get("title") or "").lower() for k in keys) and "basketball" not in [t.get("slug") for t in (e.get("tags") or [])] and not (e.get("slug") or "").startswith(("cbb", "cwbb")):
                show(e)
    except Exception as ex:
        print("search failed", q, str(ex)[:80])
for tag in ["college-football", "cfb", "ncaaf", "football", "bowl-games", "college-football-bowl"]:
    try:
        evs = P.fetch_window([tag], 3, 400)
        for e in evs:
            if any(k in (e.get("title") or "").lower() for k in keys):
                show(e)
        print("tag", tag, "events", len(evs))
    except Exception as ex:
        print("tag failed", tag, str(ex)[:80])
