"""Cloud check: is the NBA underdog result real, or are games missing from the trade data? Read only."""
import sys, json, time, collections, random; sys.path.insert(0, "research")
import who_overpays as O, copy_traders as C, urllib.request, urllib.error
from datetime import datetime
from concurrent.futures import ThreadPoolExecutor
O.TAGS = ["nba"]; ms = {}
for e in O.events():
    for m in e.get("markets") or []:
        if (e.get("slug") or "").startswith("nba-") and m.get("sportsMarketType") == "moneyline":
            try: px = list(map(float, json.loads(m["outcomePrices"])))
            except Exception: continue
            ms[m["conditionId"]] = (e["slug"], m.get("gameStartTime"), e.get("startTime"), px, json.loads(m["clobTokenIds"]), float(m.get("volumeNum") or 0), m.get("closedTime"))
print("XK games", len(ms), collections.Counter(str(sorted(v[3])) for v in ms.values()))
def raw(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=40) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, {"b": e.read().decode()[:150]}
    except Exception as e: return -1, {"b": str(e)[:100]}
def one(c):
    s, gs, es, px, tk, vol, cl = ms[c]
    st = int(datetime.fromisoformat((gs[:-3] + "+00:00") if gs.endswith("+00") else gs.replace("Z", "+00:00")).timestamp())
    t = time.time(); code, d = raw(f"{C.D}/trades?condition_id={c}&start={st-172800}&end={st}&limit=500"); l = d.get("data") or []
    h = C.hist(tk[0], st - 10800, st); p = [v for q, v in h if q <= st - 300]
    return s, gs, es, px, int(vol), cl, code, len(l), round(time.time() - t, 1), d.get("b"), (l[0]["timestamp"] - st, l[-1]["timestamp"] - st) if l else None, p[-1] if p else None
with ThreadPoolExecutor(6) as ex:
    for r in ex.map(one, ms): print("XK N", json.dumps(r))
