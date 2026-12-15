"""Cloud research probe: paging and start times. Read only."""
import json, urllib.request
def g(u):
    try:
        r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}); return json.loads(urllib.request.urlopen(r, timeout=30).read())
    except urllib.error.HTTPError as e:
        return {"err": e.code, "body": e.read().decode()[:300]}
D = "https://data-api.polymarket.com"; w = "0xd38b71f3e8ed1af71983e5c309eac3dfa9b35029"
d = g(D + f"/v2/activity?user={w}&type=TRADE&limit=500"); print("XK", len(d.get("data", [])), {k: v for k, v in d.items() if k != "data"}, d.get("err"))
l = d.get("data") or []
if l:
    print("XK first", json.dumps(l[0])[:900]); print("XK span", l[0]["timestamp"], l[-1]["timestamp"])
    c = (d.get("pagination") or {}).get("next_cursor") or d.get("next_cursor")
    for q in (f"&offset=500", f"&end={l[-1]['timestamp']}", f"&cursor={c}", f"&start=1794000000&end=1795000000"):
        e = g(D + f"/v2/activity?user={w}&type=TRADE&limit=500" + q); m = e.get("data") or []
        print("XK", q[:60], len(m), m and (m[0]["timestamp"], m[-1]["timestamp"]), {k: v for k, v in e.items() if k != "data"})
    s = [x["event_slug"] for x in l[:40]]; s = list(dict.fromkeys(s))[:5]
    e = g("https://gamma-api.polymarket.com/events?limit=50&" + "&".join("slug=" + x for x in s))
    print("XK ev", s, [(x.get("slug"), x.get("startTime"), x.get("endDate"), [t.get("slug") for t in x.get("tags", [])]) for x in e] if isinstance(e, list) else e)
    a = l[5]; h = g(D + f"/v2/prices-history?token_id={a['token_id']}&start={a['timestamp']-600}&end={a['timestamp']+900}&bucket_seconds=60"); print("XK hist", a["price"], a["side"], a["timestamp"], json.dumps(h)[:700])
d = g(D + "/v2/leaderboard?category=SPORTS&timePeriod=MONTH&orderBy=PNL&limit=100"); print("XK lb", len(d.get("data", [])), {k: v for k, v in d.items() if k != "data"})
