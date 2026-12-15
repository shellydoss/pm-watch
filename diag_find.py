"""Cloud research probe: which public Polymarket endpoints list top sports traders and their bets. Read only."""
import json, urllib.request, urllib.parse, time
def g(u):
    try:
        r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}); return json.loads(urllib.request.urlopen(r, timeout=30).read())
    except Exception as e:
        return {"err": str(e)[:150]}
D = "https://data-api.polymarket.com"
for u in ("/v1/leaderboard?category=SPORTS&timePeriod=MONTH&orderBy=PNL&limit=50", "/v1/leaderboard?category=SPORTS&timePeriod=ALL&orderBy=PNL&limit=50&offset=50", "/v2/leaderboard?category=SPORTS&timePeriod=MONTH&orderBy=PNL&limit=3"):
    d = g(D + u); print("XK", u, type(d).__name__, len(d), json.dumps(d[:2] if isinstance(d, list) else d)[:600])
W = {}
for n in ("BreakTheBank", "Soarin22", "Kch-Temp", "primm", "Elaran1993", "joblessfinalboss", "ndb1"):
    d = g("https://gamma-api.polymarket.com/public-search?" + urllib.parse.urlencode({"q": n, "search_profiles": "true", "limit_per_type": 5}))
    p = d.get("profiles") or []
    print("XK", n, [(x.get("name"), x.get("proxyWallet")) for x in p][:5], d.get("err"))
    for x in p:
        if (x.get("name") or "").lower() == n.lower(): W[n] = x["proxyWallet"]; break
for n, w in list(W.items())[:2]:
    for u in (f"/activity?user={w}&type=TRADE&limit=500", f"/activity?user={w}&type=TRADE&limit=500&offset=3000", f"/trades?user={w}&limit=500&takerOnly=true", f"/v2/activity?user={w}&type=TRADE&limit=3"):
        d = g(D + u); print("XK", n, u[:20], u[-25:], len(d), json.dumps(d[0] if isinstance(d, list) and d else d)[:700], (d[-1].get("timestamp") if isinstance(d, list) and d else ""))
