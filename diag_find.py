"""Free research pull: past games' main Polymarket lines, price path for 8h before the start, and the result. Saves out.json."""
import json, re, time, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
jobs = []
for tag in ("ncaa-basketball", "nba", "nfl"):
    seen, days = set(), 45
    for d in range(0, days, 3):
        for i in range(10):
            q = urllib.parse.urlencode({"closed": "true", "tag_slug": tag, "limit": 50, "offset": i * 50,
                                        "end_date_min": fm(now - timedelta(days=d + 3)), "end_date_max": fm(now - timedelta(days=d))})
            try:
                b = P.http_json(f"{P.GAMMA}/events?{q}")
            except Exception as e:
                print("ERR", tag, d, str(e)[:80]); break
            for ev in b or []:
                if ev.get("id") in seen or not re.search(r"\s(vs\.?|@)\s", ev.get("title") or ""):
                    continue
                seen.add(ev["id"])
                best = {}
                for m in ev.get("markets", []):
                    t = (m.get("sportsMarketType") or "").lower()
                    st = P.parse_time(m.get("gameStartTime"))
                    ids, px, oc = js(m.get("clobTokenIds")), js(m.get("outcomePrices")), js(m.get("outcomes"))
                    if t not in ("moneyline", "spreads", "totals") or not st or len(ids) != 2 or len(px) != 2 or not (now - timedelta(days=45) < st < now - timedelta(hours=4)):
                        continue
                    if {float(px[0]), float(px[1])} != {0.0, 1.0}:
                        continue
                    v = float(m.get("volumeNum") or m.get("volume") or 0)
                    best.setdefault(t, []).append((v, {"tag": tag, "ev": ev["title"], "t": t, "q": m.get("question"), "tok": ids[0], "o": oc[0], "line": m.get("line"),
                                              "win": float(px[0]), "vol": v, "st": int(st.timestamp())}))
                for t, l in best.items():
                    jobs += [x[1] for x in sorted(l, key=lambda x: -x[0])[:2] if x[0] >= 3000]
            if not b or len(b) < 50:
                break
    print(tag, "events", len(seen), "jobs", len(jobs))
import collections
by = collections.defaultdict(list)
for j in jobs: by[j["tag"]].append(j)
jobs = by["ncaa-basketball"][:1500] + by["nba"][:800] + by["nfl"][:400]
def pull(j):
    for k in range(3):
        try:
            h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={j['tok']}&start={j['st'] - 8 * 3600}&end={j['st']}&bucket_seconds=300").get("data") or []
            j["h"] = [[(x["timestamp"] - j["st"]) // 60, round(x["price"], 4)] for x in h if 0 < x["price"] < 1 and x["timestamp"] <= j["st"]]
            return j
        except Exception as e:
            time.sleep(1 + k); err = str(e)[:80]
    j["h"], j["err"] = [], err
    return j
t = time.time()
with ThreadPoolExecutor(6) as ex:
    out = list(ex.map(pull, jobs))
for j in out: j.pop("tok")
json.dump(out, open("out.json", "w"))
print("DONE", len(out), "with path", sum(len(j["h"]) > 20 for j in out), "errs", sum("err" in j for j in out), [j["err"] for j in out if "err" in j][:2], round(time.time() - t), "s")

import runpy
runpy.run_path("research.py")
