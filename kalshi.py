"""Kalshi prices for the same games, used as a free, live second opinion. Public market data, no key."""
import collections, difflib, json, re, time, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
import polymarket_scanner as P

BASE = "https://api.elections.kalshi.com/trade-api/v2"
SERIES = {"cbb": "KXNCAAMB", "cwbb": "KXNCAAWB", "cfb": "KXNCAAF", "nba": "KXNBA", "nfl": "KXNFL", "nhl": "KXNHL"}
BY_NAME = ("cbb", "cwbb", "cfb")          # matched on school names; the pro leagues match on team codes
ESPORTS = {"cs2": "KXCS2GAME", "dota2": "KXDOTA2GAME", "val": "KXVALORANTGAME", "lol": "KXLOLGAME"}
EXTRA_TAGS = ["esports", "cwbb", "cfb", "nhl"]      # sports only the Kalshi test looks at
NHL = {"cal": "cgy", "utah": "uta", "ari": "uta", "las": "la", "lak": "la", "sjs": "sj", "tbl": "tb", "njd": "nj", "mon": "mtl", "veg": "vgk", "wsh": "was", "nsh": "nsh"}
ALIAS = {"jax": "jac", "lar": "la", "wsh": "was", "gs": "gsw", "sa": "sas", "ny": "nyk", "no": "nop"}

NAMES = {"nc state": "north carolina state", "uncg": "unc greensboro", "unc": "north carolina", "ole miss": "mississippi", "umass": "massachusetts",
         "miami": "miami fl", "uconn": "connecticut"}


def _get(series):
    out, cur = [], ""
    for _ in range(8):
        u = f"{BASE}/markets?" + urllib.parse.urlencode({"series_ticker": series, "status": "open", "limit": 1000, **({"cursor": cur} if cur else {})})
        r = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read())
        out += r.get("markets", [])
        cur = r.get("cursor")
        if not cur:
            break
    return out


def load():
    """{(sport, 'game'|'spread'|'total', game code): [markets]}; a sport that fails to load is just missing."""
    d = collections.defaultdict(list)
    for s, pre in SERIES.items():
        for kind in ("GAME", "SPREAD", "TOTAL"):
            try:
                for m in _get(pre + kind):
                    d[(s, kind.lower(), m["event_ticker"].split("-", 1)[1])].append(m)
            except Exception as e:
                print("  kalshi", pre + kind, "failed:", str(e)[:80])
    for s, ser in ESPORTS.items():
        try:
            for m in _get(ser):
                d[(s, "game", m["event_ticker"].split("-", 1)[1])].append(m)
        except Exception as e:
            print("  kalshi", ser, "failed:", str(e)[:80])
    return d


def _tokens(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    return [w for w in re.sub(r"[^a-z0-9 ]", " ", n).split() if w not in ("esports", "team", "gaming", "the", "club")]


def _esim(a, b):
    a, b = _tokens(a), _tokens(b)
    return 1.0 if a and a == b else 0.9 * difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio() if a and b else 0.0


def esports_quotes(events):
    """Match-winner shares for esports, whose titles our normal parser doesn't read. Same shape as P.parse_events output."""
    out = []
    for e in events:
        s = (e.get("slug") or "").split("-")[0]
        if s not in ESPORTS:
            continue
        for m in e.get("markets", []):
            js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
            o, ids, st = js(m.get("outcomes")), js(m.get("clobTokenIds")), P.parse_time(m.get("gameStartTime"))
            b, a = m.get("bestBid"), m.get("bestAsk")
            if (m.get("sportsMarketType") or "").lower() != "moneyline" or m.get("closed") or len(o) != 2 or len(ids) != 2 or not st or not b or not a:
                continue
            for i, (bid, ask) in enumerate(((float(b), float(a)), (1 - float(a), 1 - float(b)))):
                out.append(P.Q(event=e["title"], event_key=e["slug"], question=m.get("question") or "", slug=e["slug"], side=o[i], token=ids[i], bid=bid, ask=ask,
                               liq=float(m.get("liquidityNum") or 0), start=st, neg_risk=False, fees_on=True, mtype="ml", teams=list(o), team=o[i]))
    return out


def _match_esports(q, sport, data):
    best = []
    for (s, kind, code), ms in data.items():
        if s != sport or len(ms) != 2:
            continue
        try:
            day = datetime.strptime(code[:7], "%y%b%d").date()
        except ValueError:
            continue
        if abs((day - (q.start - timedelta(hours=5)).date()).days) > 1:
            continue
        n = [m["yes_sub_title"] for m in ms]
        for x, y in ((0, 1), (1, 0)):
            best.append((min(_esim(n[x], q.teams[0]), _esim(n[y], q.teams[1])), code, {q.teams[0]: n[x], q.teams[1]: n[y]}))
    best.sort(key=lambda x: -x[0])
    if not best or best[0][0] < 0.8 or (len(best) > 1 and best[1][0] > best[0][0] - 0.15):
        return None          # no match, or two equally good ones (the teams play twice)
    return best[0][1], best[0][2]


def _sim(k, p):
    """Kalshi names the school only; Polymarket adds the nickname."""
    k, p = (NAMES.get(x, x) for x in (" ".join(P._words(k)), " ".join(P._words(p))))
    for short, full in NAMES.items():
        if p.startswith(short + " "):
            p = full + p[len(short):]
            break
    return 1.0 if p == k or p.startswith(k + " ") else 0.9 * difflib.SequenceMatcher(None, k, p[:len(k) + 2]).ratio()


def match(q, data):
    """-> (game code, {polymarket team: kalshi team name}) or None. Same US date and both teams must fit."""
    sport = q.slug.split("-")[0]
    if sport in ESPORTS and q.start and len(q.teams) == 2:
        return _match_esports(q, sport, data)
    if sport not in SERIES or not q.start or len(q.teams) != 2:
        return None
    day = (q.start - timedelta(hours=5)).strftime("%y%b%d").upper()
    best = []
    for (s, kind, code), ms in data.items():
        if s != sport or kind != "game" or not code.startswith(day) or len(ms) != 2:
            continue
        if sport in BY_NAME:
            for a, b in ((0, 1), (1, 0)):
                n = (ms[a]["yes_sub_title"], ms[b]["yes_sub_title"])
                best.append((min(_sim(n[0], q.teams[0]), _sim(n[1], q.teams[1])), len(n[0]) + len(n[1]), code, {q.teams[0]: n[0], q.teams[1]: n[1]}))
        else:
            al = NHL if sport == "nhl" else ALIAS
            want = [al.get(x, x) for x in q.slug.split("-")[1:3]]
            have = {al.get(m["ticker"].split("-")[-1].lower(), m["ticker"].split("-")[-1].lower()): m["yes_sub_title"] for m in ms}
            if set(want) == set(have):
                best.append((1.0, 0, code, {q.teams[0]: have[want[0]], q.teams[1]: have[want[1]]}))
    best.sort(key=lambda x: (-x[0], -x[1]))
    return (best[0][2], best[0][3]) if best and best[0][0] >= 0.85 else None


def closing(ticker, flip, start):
    """Kalshi's last mid price before the game for a share logged earlier, or None."""
    s = int(start.timestamp())
    u = f"{BASE}/series/{ticker.split('-')[0]}/markets/{ticker}/candlesticks?" + urllib.parse.urlencode({"start_ts": s - 7200, "end_ts": s, "period_interval": 1})
    try:
        c = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=20).read()).get("candlesticks") or []
        x = [(float(i["yes_bid"]["close_dollars"]) + float(i["yes_ask"]["close_dollars"])) / 2 for i in c if i["yes_bid"].get("close_dollars") and i["yes_ask"].get("close_dollars")]
        return (1 - x[-1] if flip else x[-1]) if x else None
    except Exception as e:
        print("  kalshi close failed:", str(e)[:80])
        return None


def price(q, data, cache, detail=None):
    """Kalshi's (bid, ask) for exactly this Polymarket share, or None. `detail` (a dict) also receives the ticker and side."""
    k = (q.event, q.start)
    if k not in cache:
        cache[k] = match(q, data)
    if not cache[k]:
        return None
    code, names = cache[k]
    sport, flip = q.slug.split("-")[0], False
    if q.mtype == "total":
        ms, flip = [m for m in data.get((sport, "total", code), []) if abs(float(m.get("floor_strike") or -1) - q.line) < .01], q.ou == "under"
    else:
        t = max(q.teams, key=lambda x: P.name_sim(q.team or q.side, x))
        if P.name_sim(q.team or q.side, t) < .6:
            return None
        if q.mtype == "ml":
            ms = [m for m in data[(sport, "game", code)] if m["yes_sub_title"] == names[t]]
        elif q.mtype == "spread":
            if q.line > 0:      # +5.5 is the other team NOT winning by more than 5.5
                t, flip = next(x for x in q.teams if x != t), True
            ms = [m for m in data.get((sport, "spread", code), []) if abs(float(m.get("floor_strike") or -1) - abs(q.line)) < .01
                  and re.match(re.escape(names[t]) + r" wins by", m["yes_sub_title"])]
        else:
            return None
    if len(ms) != 1:
        return None
    b, a = float(ms[0].get("yes_bid_dollars") or 0), float(ms[0].get("yes_ask_dollars") or 1)
    if b <= 0 or a >= 1:
        return None
    if detail is not None:
        detail.update(kt=ms[0]["ticker"], kflip=flip)
    return (1 - a, 1 - b) if flip else (b, a)
