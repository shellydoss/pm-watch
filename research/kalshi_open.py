"""Free: how many open Kalshi lines there are for upcoming games, and how fast they load."""
import collections, json, time, urllib.parse, urllib.request
K = "https://api.elections.kalshi.com/trade-api/v2"; t0 = time.time()
for s in ("KXNCAAMBGAME", "KXNCAAMBSPREAD", "KXNCAAMBTOTAL", "KXNBAGAME", "KXNBASPREAD", "KXNBATOTAL", "KXNFLGAME", "KXNFLSPREAD", "KXNFLTOTAL"):
    cur, n, pg, ev = "", 0, 0, collections.Counter(); sp = []
    while pg < 30:
        r = json.loads(urllib.request.urlopen(urllib.request.Request(f"{K}/markets?" + urllib.parse.urlencode({"series_ticker": s, "status": "open", "limit": 1000, **({"cursor": cur} if cur else {})}), headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        for m in r["markets"]:
            n += 1; ev[m["event_ticker"].split("-")[1][:7]] += 1
            b, a = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 1)
            if .2 < (a + b) / 2 < .8: sp.append(round(a - b, 3))
        pg += 1; cur = r.get("cursor")
        if not cur: break
    sp.sort(); print("OPEN", s, n, "pages", pg, "by day", dict(ev.most_common(4)), "near-even lines", len(sp), "median gap", sp[len(sp) // 2] if sp else None, round(time.time() - t0, 1), "s")
