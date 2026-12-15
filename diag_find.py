"""Cloud check of the Polymarket lookups the tracker depends on (settlement + price history)."""
import json
from datetime import datetime
import polymarket_scanner as P
es = json.load(open("data/auto_log.json"))
want = [e for e in es if e["label"] in ("Rockets -4.5", "Rockets ML", "Under 224.5", "Jazz +4.5", "Hornets +1.5")]
want += [b for b in json.load(open("data/my_bets.json")) if b.get("token") and b["id"] in ("over-212.5", "jaguars-6")]
for e in want:
    print("##", e["label"], e["slug"])
    for u in (f"/events?slug={e['slug']}", f"/markets?clob_token_ids={e['token']}", f"/markets?clob_token_ids={e['token']}&closed=true", f"/markets?slug={e['slug']}&closed=true"):
        try:
            r = P.http_json(P.GAMMA + u)
            m = (r[0] if r else {})
            print("  ", u[:24], "closed" in u, len(r or []), m.get("closed"), m.get("outcomePrices"), m.get("outcomes"), (m.get("clobTokenIds") or "").find(e["token"]), m.get("umaResolutionStatus"))
        except Exception as x:
            print("  ", u[:24], "ERR", str(x)[:80])
    s = int(datetime.fromisoformat(e["start"]).timestamp())
    for f in (1, 10):
        try:
            h = P.http_json(f"{P.CLOB}/prices-history?market={e['token']}&startTs={s - 3600}&endTs={s}&fidelity={f}").get("history", [])
            print("   hist fid", f, len(h), [((x["t"] - s) // 60, x["p"]) for x in h[-3:]], "saved", e.get("close_mid"))
        except Exception as x:
            print("   hist ERR", str(x)[:80])
for q in ("Steelers Jaguars First Touchdown", "Steelers vs. Jaguars"):
    import urllib.parse
    r = P.http_json(f"{P.GAMMA}/public-search?q={urllib.parse.quote(q)}&limit_per_type=10")
    for ev in r.get("events") or []:
        ms = ev.get("markets") or []
        hit = [m for m in ms if "cameron" in (m.get("question") or "").lower()]
        print("SEARCH", ev.get("title"), ev.get("slug"), len(ms), [(m.get("question"), m.get("outcomePrices"), m.get("sportsMarketType")) for m in hit][:4])
