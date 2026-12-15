"""Free: what Kalshi offers for the same games (public market data, no key)."""
import json, time, urllib.request, urllib.parse
K = "https://api.elections.kalshi.com/trade-api/v2"
def g(p, **k):
    u = f"{K}{p}?" + urllib.parse.urlencode(k)
    for i in range(3):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = e; time.sleep(1.5)
    print("ERR", u[:140], str(err)[:120]); return {}
for s in ("KXNCAAMBGAME", "KXNBAGAME", "KXNFLGAME", "KXNHLGAME", "KXNCAAMBSPREAD", "KXNBASPREAD", "KXNCAAMBTOTAL", "KXNBATOTAL"):
    r = g("/markets", series_ticker=s, status="settled", limit=200); m = r.get("markets", [])
    print("SER", s, len(m), "more" if r.get("cursor") else "", m and json.dumps({k: m[0].get(k) for k in ("ticker", "event_ticker", "title", "yes_sub_title", "open_time", "close_time", "expected_expiration_time", "occurrence_datetime", "volume", "volume_fp", "result", "status")}))
    if m:
        v = sorted(float(x.get("volume_fp") or x.get("volume") or 0) for x in m); print("  vol median", v[len(v) // 2], "keys", sorted(m[0])[:60])
        x = max(m, key=lambda x: float(x.get("volume_fp") or x.get("volume") or 0)); e = int(time.time())
        from datetime import datetime
        c = int(datetime.fromisoformat(x["close_time"].replace("Z", "+00:00")).timestamp())
        h = g(f"/series/{s}/markets/{x['ticker']}/candlesticks", start_ts=c - 5 * 3600, end_ts=c - 3 * 3600, period_interval=1)
        cs = h.get("candlesticks", []); print("  CANDLES", x["ticker"], len(cs), json.dumps(cs[:1])[:700])
