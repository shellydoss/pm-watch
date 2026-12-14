import json, urllib.parse
import polymarket_scanner as P
def show(e):
    print("EVENT", e.get("title"), "| slug", e.get("slug"), "| end", e.get("endDate"))
    ms = (P.http_json(f"{P.GAMMA}/events?slug={e.get('slug')}") or [{}])[0].get("markets", [])
    for m in ms:
        if m.get("sportsMarketType") in ("moneyline", "spreads"):
            print("  ", m.get("sportsMarketType"), "|", m.get("question"), "| outcomes", m.get("outcomes"), "| bid", m.get("bestBid"), "ask", m.get("bestAsk"), "| liq", m.get("liquidityNum"))
found = False
for q in ["East Carolina vs. South Carolina", "East Carolina South Carolina football"]:
    r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote(q)}&limit_per_type=20&events_status=active")
    for e in (r.get("events") or []):
        t = (e.get("title") or "").lower()
        if "east carolina" in t and "south carolina" in t and not (e.get("slug") or "").startswith(("cbb", "cwbb")):
            show(e); found = True
print("search found:", found)
for sl in ["cfb-ecar-sc-2026-12-29", "cfb-ecar-scar-2026-12-29", "cfb-ecu-sc-2026-12-29", "cfb-ecar-sc-2026-12-30", "cfb-ecar-scar-2026-12-30"]:
    r = P.http_json(f"{P.GAMMA}/events?slug={sl}")
    print("slug", sl, "->", bool(r))
    if r: show(r[0])
for e in P.fetch_window(["cfb"], 6, 24 * 20):
    if "carolina" in (e.get("title") or "").lower():
        print("cfb tag:", e.get("title"), e.get("slug"))
