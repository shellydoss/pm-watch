"""Free: last week's winners markets in every other sport both sites cover. Minute prices for the 8h before each start."""
import base64, collections, difflib, gzip, json, re, time, unicodedata, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
K = "https://api.elections.kalshi.com/trade-api/v2"; now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ"); js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
def g(p, **k):
    u = f"{K}{p}?" + urllib.parse.urlencode(k)
    for i in range(6):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = e; time.sleep(1 + 2 * i)
    print("ERR", u[:120], str(err)[:80]); return {}
SER = {"tennis": ["KXATPMATCH", "KXWTAMATCH", "KXATPCHALLENGERMATCH", "KXWTACHALLENGERMATCH", "KXITFMATCH", "KXITFWMATCH"], "esports": ["KXCS2GAME", "KXDOTA2GAME", "KXLOLGAME", "KXVALORANTGAME"],
       "soccer": ["KXEPLGAME", "KXLALIGAGAME", "KXSERIEAGAME", "KXBUNDESLIGAGAME", "KXLIGUE1GAME", "KXCOPADELREYGAME", "KXEFLCUPGAME", "KXEFLL1GAME", "KXEFLCHAMPIONSHIPGAME", "KXUCLGAME", "KXUELGAME", "KXSAUDIPLGAME", "KXEGYPLGAME", "KXENGNLGAME", "KXLIGAPORTUGALGAME", "KXSUPERLIGGAME", "KXEREDIVISIEGAME"],
       "cfb": ["KXNCAAFGAME"], "wcbb": ["KXNCAAWBGAME"], "euro": ["KXEUROLEAGUEGAME"], "mma": ["KXUFCFIGHT", "KXBOXING"], "cricket": ["KXT20MATCH"]}
def norm(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower(); return [w for w in re.sub(r"[^a-z0-9 ]", " ", n).split() if w not in ("fc", "cf", "afc", "sc", "the", "club", "esports", "team", "gaming", "de", "cd", "ud", "women", "w")]
def sim(a, b):
    a, b = norm(a), norm(b)
    if not a or not b: return 0
    s, l = (a, b) if len(a) <= len(b) else (b, a)
    if all(x in l for x in s): return 1.0
    return .9 * difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio()
idx = collections.defaultdict(list); n = collections.Counter(); lo = int((now - timedelta(days=7.2)).timestamp())
for s, l in SER.items():
    for t in l:
        cur, ev = "", collections.defaultdict(list)
        for _ in range(25):
            r = g("/markets", series_ticker=t, status="settled", limit=1000, min_close_ts=lo, **({"cursor": cur} if cur else {}))
            for m in r.get("markets", []): ev[m["event_ticker"]].append(m)
            cur = r.get("cursor")
            if not cur: break
        n[t] = len(ev)
        for et, ms in ev.items():
            ms = [m for m in ms if m.get("yes_sub_title") and m["yes_sub_title"].lower() not in ("tie", "draw") and m.get("result") in ("yes", "no")]
            if len(ms) != 2: continue
            d = re.search(r"-(\d\d[A-Z]{3}\d\d)", et)
            if not d: continue
            rec = (datetime.strptime(d[1], "%y%b%d").date(), s, t, ms)
            for w in {w for m in ms for w in norm(m["yes_sub_title"]) if len(w) > 2}: idx[w].append(rec)
print("KALSHI", dict(n))
evs, seen = [], set()
for tag in ("games", "tennis", "esports", "soccer"):
    for h in range(0, 24 * 7, 8):
        for i in range(40):
            try: b = P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"closed": "true", "tag_slug": tag, "limit": 50, "offset": i * 50, "end_date_min": fm(now - timedelta(hours=h + 8)), "end_date_max": fm(now - timedelta(hours=h))})) or []
            except Exception: break
            evs += [e for e in b if e["id"] not in seen]; seen |= {e["id"] for e in b}
            if len(b) < 50: break
print("POLY", len(evs)); jobs = []; miss = collections.Counter(); agree = collections.Counter()
for e in evs:
    ms = [m for m in e.get("markets", []) if (m.get("sportsMarketType") or "").lower() == "moneyline" and P.parse_time(m.get("gameStartTime"))]
    if not ms or " - " in e["title"] and "more markets" in e["title"].lower(): continue
    sides = []
    for m in ms:
        o, px, ids = js(m["outcomes"]), js(m["outcomePrices"]), js(m["clobTokenIds"])
        if len(px) != 2 or {float(x) for x in px} != {0.0, 1.0} or len(ids) != 2: continue
        st = P.parse_time(m["gameStartTime"])
        if [x.lower() for x in o] == ["yes", "no"]:
            nm = m.get("groupItemTitle") or ""
            if nm and "draw" not in nm.lower() and "tie" not in nm.lower(): sides.append((nm, ids[0], float(px[0]), st))
        else: sides += [(o[0], ids[0], float(px[0]), st), (o[1], ids[1], float(px[1]), st)]
    if len(sides) != 2 or not now - timedelta(days=6.8) < sides[0][3] < now - timedelta(hours=2): continue
    st = sides[0][3]; cand = {id(r): r for s_ in sides for w in norm(s_[0]) for r in idx.get(w, [])}; best = []
    for r in cand.values():
        if abs(((st - timedelta(hours=5)).date() - r[0]).days) > 1: continue
        for a, b in ((0, 1), (1, 0)): best.append((min(sim(r[3][a]["yes_sub_title"], sides[0][0]), sim(r[3][b]["yes_sub_title"], sides[1][0])), r, r[3][a]))
    best.sort(key=lambda x: -x[0]); pre = e["slug"].split("-")[0]
    if not best or best[0][0] < .85 or (len(best) > 1 and best[1][0] >= .85): miss[pre] += 1; continue
    _, r, k = best[0]; ok = (k["result"] == "yes") == (sides[0][2] == 1); agree[(r[1], ok)] += 1
    if ok: jobs.append({"s": r[1], "sr": r[2], "slug": e["slug"], "tok": sides[0][1], "win": sides[0][2], "st": int(st.timestamp()), "k": k["ticker"], "pv": float(e.get("volume") or 0)})
print("MATCHED", len(jobs), collections.Counter(j["s"] for j in jobs), "agree", dict(agree), "missed", miss.most_common(12))
def pull(p):
    s0 = p["st"] - 28800
    try:
        h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={p['tok']}&start={s0}&end={p['st']}&bucket_seconds=60").get("data") or []; q, last = [], None
        for x in sorted(h, key=lambda x: x["timestamp"]):
            if 0 < x["price"] < 1 and x["price"] != last: q.append([x["timestamp"] - p["st"], round(x["price"], 4)]); last = x["price"]
        p["p"] = q
    except Exception: p["p"] = []
    o, last = [], None; c = g(f"/series/{p['sr']}/markets/{p['k']}/candlesticks", start_ts=s0, end_ts=p["st"], period_interval=1).get("candlesticks", [])
    for x in c:
        v = (x["yes_bid"].get("close_dollars"), x["yes_ask"].get("close_dollars"))
        if None in v: continue
        v = (float(v[0]), float(v[1]))
        if v != last: o.append([x["end_period_ts"] - p["st"], *v]); last = v
    p["kc"] = o; return p
with ThreadPoolExecutor(5) as ex: out = [p for p in ex.map(pull, jobs) if p["p"] and p["kc"]]
for p in out: p.pop("tok")
print("PAIRED", len(out), collections.Counter(p["s"] for p in out))
z = base64.b64encode(gzip.compress(json.dumps(out, separators=(",", ":")).encode(), 9)).decode()
for i in range(0, len(z), 4000): print("Z64", i // 4000, z[i:i + 4000])
