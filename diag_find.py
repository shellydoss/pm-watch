"""Cloud research probe: every sports market type Kalshi and Polymarket both list. Read only."""
import json, time, urllib.request, urllib.parse, collections
import polymarket_scanner as P, kalshi as K
def g(u):
    for i in range(4):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = str(e)[:100]; time.sleep(1 + i)
    return {"err": err}
s = g(K.BASE + "/series?category=Sports"); ser = s.get("series") or []; print("XK series", len(ser), s.get("err"))
title = {x["ticker"]: x.get("title") for x in ser}
# every open event's markets, newest closing first is not offered: page events of the Sports series with markets
agg, cur, n = {}, "", 0
while n < 120:
    r = g(K.BASE + "/events?" + urllib.parse.urlencode({"status": "open", "limit": 200, "with_nested_markets": "true", **({"cursor": cur} if cur else {})})); n += 1
    for e in r.get("events") or []:
        if e.get("category") != "Sports": continue
        a = agg.setdefault(e["series_ticker"], [0, 0, 0.0, 0, None])
        a[0] += 1
        for m in e.get("markets") or []:
            b, k = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 1)
            a[1] += 1; a[2] += float(m.get("volume_24h_fp") or m.get("volume_24h") or 0)
            if 0 < b and k < 1 and k - b <= .0301 and .15 < (b + k) / 2 < .85: a[3] += 1; a[4] = a[4] or (m["ticker"], m.get("yes_sub_title"), b, k)
    cur = r.get("cursor")
    if not cur: break
print("XK pages", n)
for t, a in sorted(agg.items(), key=lambda z: -z[1][2])[:110]: print("XK K", t, "|", title.get(t), "| events", a[0], "mkts", a[1], "vol24", int(a[2]), "tight", a[3], a[4])
ev = P.fetch_window(["sports", "esports"], 60, 48, 50)
d = {}
for e in ev:
    sp = (e.get("slug") or "").split("-")[0]
    for m in e.get("markets") or []:
        if m.get("closed"): continue
        k = (sp, m.get("sportsMarketType")); a = d.setdefault(k, [0, 0, 0.0, None]); a[0] += 1
        b, k2 = float(m.get("bestBid") or 0), float(m.get("bestAsk") or 1)
        a[2] += float(m.get("volume24hr") or 0)
        if 0 < b and k2 < 1 and k2 - b <= .0301 and .15 < (b + k2) / 2 < .85: a[1] += 1; a[3] = a[3] or (m.get("slug"), m.get("question"), b, k2)
print("XK PMEV", len(ev))
for k, a in sorted(d.items(), key=lambda z: -z[1][2])[:110]: print("XK P", k, "mkts", a[0], "tight", a[1], "vol24", int(a[2]), a[3])
