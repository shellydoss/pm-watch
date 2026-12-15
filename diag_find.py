"""Weather backtest data: resolved daily-temperature markets, the price at local midnight, and forecasts issued 24h+ ahead. Free sources only."""
import base64, collections, gzip, json, re, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import polymarket_scanner as P
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
def get(u, n=4):
    for k in range(n):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": P.UA}), timeout=60).read())
        except Exception as e: err = e; time.sleep(2 + 3 * k)
    print("ERR", u[:90], str(err)[:100]); return None
DAYS = 75
evs, seen = [], set()
for d in range(0, DAYS, 2):
    for i in range(12):
        b = get(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"closed": "true", "tag_slug": "daily-temperature", "limit": 50, "offset": i * 50,
                "end_date_min": fm(now - timedelta(days=d + 2)), "end_date_max": fm(now - timedelta(days=d))}))
        for e in b or []:
            m = re.match(r"(Highest|Lowest) temperature in (.+?) on (\w+ \d+)", e.get("title") or "")
            if not m or e["id"] in seen: continue
            seen.add(e["id"])
            s = re.search(r"(?:metar\?ids=|site=|wunderground\.com/history/daily/\S*?/)([A-Za-z]{4})\b", (e.get("resolutionSource") or "") + " " + (e.get("description") or ""))
            end = P.parse_time(e["endDate"])
            try: day = datetime.strptime(f"{m[3]} {end.year}", "%B %d %Y").date()
            except ValueError: continue
            if abs((day - end.date()).days) > 3: continue
            bk = []
            for k in e["markets"]:
                px, ids, t = js(k.get("outcomePrices")), js(k.get("clobTokenIds")), k.get("groupItemTitle") or ""
                n = [int(x) for x in re.findall(r"-?\d+(?=\D|$)", re.sub(r"(?<=\d)-(?=\d)", " ", t))]
                if len(ids) != 2 or len(px) != 2 or not n: continue
                lo, hi = (None, n[0]) if "below" in t else (n[0], None) if "higher" in t or "above" in t else (n[0], n[-1])
                bk.append([lo, hi, float(px[0]), ids[0], round(float(k.get("volumeNum") or 0))])
            if len(bk) >= 4 and sum(x[2] for x in bk) == 1.0:
                evs.append({"c": m[2], "t": m[1][0], "d": day.isoformat(), "s": s and s[1].upper(), "u": "F" if "°F" in (e["markets"][0].get("groupItemTitle") or "") else "C", "b": bk})
        if not b or len(b) < 50: break
print("EVENTS", len(evs), "stations", len({e["s"] for e in evs}), "no station", collections.Counter(e["c"] for e in evs if not e["s"]).most_common(5))
evs = [e for e in evs if e["s"]]
ids = sorted({e["s"] for e in evs}); info = {}
for i in range(0, len(ids), 20):
    for r in get("https://aviationweather.gov/api/data/stationinfo?format=json&ids=" + ",".join(ids[i:i + 20])) or []: info[r["icaoId"]] = (r["lat"], r["lon"], r.get("elev"))
print("COORDS", len(info), "missing", [x for x in ids if x not in info])
MODELS = ["ecmwf_ifs025", "gfs_seamless", "icon_seamless", "gem_seamless", "jma_seamless", "ukmo_seamless"]
days = sorted({e["d"] for e in evs}); fc = {}; tz = {}
for s in ids:
    if s not in info: continue
    la, lo, el = info[s]
    r = get("https://previous-runs-api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({"latitude": la, "longitude": lo, "start_date": days[0], "end_date": days[-1],
            "hourly": "temperature_2m_previous_day1", "models": ",".join(MODELS), "timezone": "auto", **({"elevation": el} if el is not None else {})}))
    if not r: continue
    tz[s] = r["timezone"]; h = r["hourly"]; fc[s] = {}
    for mod in MODELS:
        v = h.get(f"temperature_2m_previous_day1_{mod}")
        if not v: continue
        by = collections.defaultdict(list)
        for t, x in zip(h["time"], v):
            if x is not None: by[t[:10]].append(x)
        for d, x in by.items():
            if len(x) >= 20: fc[s].setdefault(d, {})[mod] = (round(max(x), 2), round(min(x), 2))
    time.sleep(.3)
print("FORECASTS", len(fc), "sample", [(s, d, fc[s][d]) for s in list(fc)[:1] for d in list(fc[s])[-2:]])
jobs = []
for e in evs:
    f = fc.get(e["s"], {}).get(e["d"])
    if not f: continue
    v = [x[0 if e["t"] == "H" else 1] for x in f.values()]; m = sum(v) / len(v); e["f"] = {k: x[0 if e["t"] == "H" else 1] for k, x in f.items()}
    if e["u"] == "F": m = m * 9 / 5 + 32
    e["mid0"] = int(datetime.fromisoformat(e["d"]).replace(tzinfo=ZoneInfo(tz[e["s"]])).timestamp())
    w = 3.2 if e["u"] == "C" else 5.5
    for b in e["b"]:
        if (b[0] is None or b[0] - w <= m) and (b[1] is None or b[1] + w >= m): jobs.append((e, b))      # near the forecast only: known beforehand, not chosen by outcome
import random; random.Random(1).shuffle(jobs); print("PRICE JOBS", len(jobs)); t0 = time.time()
def price(j):
    e, b = j; out = []
    if time.time() - t0 > 1250: b.append(None); return
    try:
        h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={b[3]}&start={e['mid0'] - 8 * 3600}&end={e['mid0'] + 10 * 3600}&bucket_seconds=1800").get("data") or []
        h = sorted((x["timestamp"], x["price"]) for x in h if 0 < x["price"] < 1)
        for dt in (-6, 0, 6, 9):
            x = [p for t, p in h if t <= e["mid0"] + dt * 3600]
            out.append(round(x[-1], 4) if x else None)
    except Exception: out = None
    b.append(out)
with ThreadPoolExecutor(20) as ex: list(ex.map(price, jobs))
for e in evs:
    for b in e["b"]: b[3] = None
keep = [e for e in evs if "f" in e]
print("PRICED", sum(len(b) == 6 and b[5] is not None for e in keep for b in e["b"]), "of", len(jobs), round(time.time() - t0), "s")
z = base64.b64encode(gzip.compress(json.dumps(keep, separators=(",", ":")).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("Z64", i // 4000, z[i:i + 4000])
# what does it cost to buy right now?
sp = collections.defaultdict(list)
for i in range(6):
    b = get(f"{P.GAMMA}/events?active=true&closed=false&tag_slug=daily-temperature&limit=50&offset={i * 50}") or []
    for e in b:
        for k in e["markets"]:
            bi, a, l = k.get("bestBid"), k.get("bestAsk"), float(k.get("liquidityNum") or 0)
            if bi and a and .05 <= (bi + a) / 2 <= .95: sp["spread"].append(a - bi); sp["liq"].append(l)
for k, v in sp.items(): v.sort(); print("NOW", k, len(v), "p25", round(v[len(v) // 4], 3), "median", round(v[len(v) // 2], 3), "p75", round(v[3 * len(v) // 4], 3))
