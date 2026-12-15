"""Kalshi prices for the same games, used as a free, live second opinion. Public market data, no key."""
import collections, difflib, json, re, time, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
import polymarket_scanner as P

BASE = "https://api.elections.kalshi.com/trade-api/v2"
SERIES = {"cbb": "KXNCAAMB", "nba": "KXNBA", "nfl": "KXNFL"}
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
    return d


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
    if sport not in SERIES or not q.start or len(q.teams) != 2:
        return None
    day = (q.start - timedelta(hours=5)).strftime("%y%b%d").upper()
    best = []
    for (s, kind, code), ms in data.items():
        if s != sport or kind != "game" or not code.startswith(day) or len(ms) != 2:
            continue
        if sport == "cbb":
            for a, b in ((0, 1), (1, 0)):
                n = (ms[a]["yes_sub_title"], ms[b]["yes_sub_title"])
                best.append((min(_sim(n[0], q.teams[0]), _sim(n[1], q.teams[1])), len(n[0]) + len(n[1]), code, {q.teams[0]: n[0], q.teams[1]: n[1]}))
        else:
            want = [ALIAS.get(x, x) for x in q.slug.split("-")[1:3]]
            have = {ALIAS.get(m["ticker"].split("-")[-1].lower(), m["ticker"].split("-")[-1].lower()): m["yes_sub_title"] for m in ms}
            if set(want) == set(have):
                best.append((1.0, 0, code, {q.teams[0]: have[want[0]], q.teams[1]: have[want[1]]}))
    best.sort(key=lambda x: (-x[0], -x[1]))
    return (best[0][2], best[0][3]) if best and best[0][0] >= 0.85 else None


def price(q, data, cache):
    """Kalshi's (bid, ask) for exactly this Polymarket share, or None."""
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
    return (1 - a, 1 - b) if flip else (b, a)
