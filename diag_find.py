"""Free: minute-by-minute Kalshi vs Polymarket moneylines for the 8h before each game, last 7 days. Saves via the log."""
import base64, collections, gzip, json, re, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
K = "https://api.elections.kalshi.com/trade-api/v2"
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ"); js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
def g(p, **k):
    u = f"{K}{p}?" + urllib.parse.urlencode(k)
    for i in range(6):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = e; time.sleep(1 + 2 * i)
    print("ERR", u[:120], str(err)[:80]); return {}
ser = {"cbb": "KXNCAAMBGAME", "nba": "KXNBAGAME", "nfl": "KXNFLGAME", "nhl": "KXNHLGAME"}
kev = collections.defaultdict(lambda: collections.defaultdict(list))
for s, t in ser.items():
    cur = ""
    for _ in range(15):
        r = g("/markets", series_ticker=t, status="settled", limit=200, min_close_ts=int((now - timedelta(days=7.2)).timestamp()), **({"cursor": cur} if cur else {}))
        for m in r.get("markets", []): kev[s][m["event_ticker"]].append(m)
        cur = r.get("cursor")
        if not cur: break
    print("KALSHI", s, len(kev[s]))
pev = []
for tag, s in (("ncaa-basketball", "cbb"), ("nba", "nba"), ("nfl", "nfl"), ("nhl", "nhl")):
    for d in range(0, 8):
        for i in range(8):
            b = P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"closed": "true", "tag_slug": tag, "limit": 50, "offset": i * 50, "end_date_min": fm(now - timedelta(days=d + 1)), "end_date_max": fm(now - timedelta(days=d))})) or []
            for e in b:
                if " - " in e["title"] or not P.split_teams(e["title"]): continue
                for m in e.get("markets", []):
                    st = P.parse_time(m.get("gameStartTime")); px = js(m.get("outcomePrices"))
                    if (m.get("sportsMarketType") or "").lower() == "moneyline" and st and now - timedelta(days=6.8) < st < now - timedelta(hours=3) and len(px) == 2 and {float(x) for x in px} == {0.0, 1.0}:
                        pev.append({"s": s, "slug": e["slug"], "teams": js(m["outcomes"]), "full": P.split_teams(e["title"]), "tok": js(m["clobTokenIds"])[0], "win": float(px[0]), "st": int(st.timestamp())})
            if len(b) < 50: break
pev = list({p["slug"]: p for p in pev}.values()); print("POLY", collections.Counter(p["s"] for p in pev))
AL = {"jax": "jac", "lar": "la", "wsh": "was", "gs": "gsw", "sa": "sas", "ny": "nyk", "no": "nop", "uta": "uta", "phx": "phx", "lak": "la", "sj": "sj", "sjs": "sj", "tbl": "tb", "njd": "nj", "mon": "mtl", "las": "la", "cgy": "cgy", "veg": "vgk", "was": "was"}
def al(s, x): x = x.lower(); return AL.get(x, x) if s != "nhl" or x not in ("ny", "no") else x
import difflib
def words(n): return " ".join(P._words(n))
def nsim(k, p):      # Kalshi gives the school only, Polymarket school + nickname
    k, p = words(k), words(p)
    return 1.0 if p.startswith(k + " ") or p == k else difflib.SequenceMatcher(None, k, p[:len(k) + 2]).ratio() * .9
jobs, un = [], []
for p in pev:
    best = []
    for et, ms in kev[p["s"]].items():
        if len(ms) != 2: continue
        d = re.search(r"-(\d\d[A-Z]{3}\d\d)", et); day = datetime.strptime(d[1], "%y%b%d").replace(tzinfo=timezone.utc)
        if abs((datetime.fromtimestamp(p["st"] - 5 * 3600, timezone.utc).date() - day.date()).days) > 0: continue
        if p["s"] == "cbb":
            for a, b in ((0, 1), (1, 0)):
                x, y = nsim(ms[a]["yes_sub_title"], p["teams"][0]), nsim(ms[b]["yes_sub_title"], p["teams"][1])
                best.append((min(x, y), len(ms[a]["yes_sub_title"]) + len(ms[b]["yes_sub_title"]), ms[a]))
        else:
            sl = p["slug"].split("-"); ta = [al(p["s"], x) for x in sl[1:3]]; kt = [al(p["s"], m["ticker"].split("-")[-1]) for m in ms]
            if sorted(ta) == sorted(kt): best.append((1.0, 0, ms[kt.index(ta[0])]))
    best.sort(key=lambda x: (-x[0], -x[1]))
    if best and best[0][0] >= .85: p["k"] = best[0][2]["ticker"]; p["kw"] = best[0][2]["result"]; jobs.append(p)
    else: un.append((p["slug"], p["teams"]))
print("MATCHED", collections.Counter(p["s"] for p in jobs), "unmatched", len(un), un[:12])
ok = sum((p["kw"] == "yes") == (p["win"] == 1) for p in jobs); print("RESULT AGREES", ok, "of", len(jobs), [p["slug"] for p in jobs if (p["kw"] == "yes") != (p["win"] == 1)][:8])
def pull(p):
    s0 = p["st"] - 8 * 3600
    try:
        h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={p['tok']}&start={s0}&end={p['st']}&bucket_seconds=60").get("data") or []
        p["p"] = [[(x["timestamp"] - p["st"]), round(x["price"], 4)] for x in h if 0 < x["price"] < 1]
    except Exception as e: p["p"] = []
    c = g(f"/series/{ser[p['s']]}/markets/{p['k']}/candlesticks", start_ts=s0, end_ts=p["st"], period_interval=1).get("candlesticks", [])
    o, last = [], None
    for x in c:
        q = (x["yes_bid"].get("close_dollars"), x["yes_ask"].get("close_dollars"))
        if None in q: continue
        q = (float(q[0]), float(q[1]))
        if q != last: o.append([x["end_period_ts"] - p["st"], *q]); last = q
    p["kc"] = o; p["kv"] = sum(float(x.get("volume_fp") or 0) for x in c)
    return p
with ThreadPoolExecutor(4) as ex: out = list(ex.map(pull, jobs))
print("PAIRED", sum(bool(p["p"]) and bool(p["kc"]) for p in out), "of", len(out), "sample", out[0]["slug"], out[0]["p"][:4], out[0]["kc"][:3])
for p in out: p.pop("tok"); p.pop("full")
z = base64.b64encode(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("Z64", i // 4000, z[i:i + 4000])
