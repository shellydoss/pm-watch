"""
polymarket_scanner.py (v2) -- scan every active Polymarket sports market for fee-adjusted edge.

Needs, in the same folder: polymarket_model.py, pm_models.py, pm_sizing.py, pm_tracker.py. Stdlib only.

MARKET TYPES COVERED
  moneyline (2-way) | soccer 1X2 yes/no legs incl. draw | spreads | totals (over/under)
EDGE SOURCES
  1. Sharp-book reference (The Odds API; Pinnacle preferred, else average), de-vigged with Shin.
     Spreads/totals on a different line than the book's are shifted with a normal margin model.
  2. Your own models (Elo / Dixon-Coles Poisson from --games / --soccer-games CSVs), blended in
     log-odds space with the reference (--model-weight).
  3. Your own probabilities per market (--probs CSV: market_slug,outcome,prob[,sd]).
  4. Structural: neg-risk sets whose Yes legs cost < $1 (or whose bids sum > $1) after fees,
     and total/spread ladder pairs that pay >= $1 in every state but cost < $1.
PIPELINE
  bulk Gamma sweep -> classify -> price -> hurdle (point edge AND edge - z*sd > 0) -> CLOB order-book
  confirmation with depth walk -> uncertainty-aware Kelly + exposure caps -> table, CSV, pick log.

  python polymarket_scanner.py --demo
  python polymarket_scanner.py --odds-key KEY --bankroll 2000 --log
Every flagged edge is a lead to verify by hand, not an instruction to trade. Not financial advice.
"""
from __future__ import annotations
import argparse, csv, json, re, time, urllib.parse, urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta

from polymarket_model import buy_cost, fee_per_share, devig_shin, SPORTS_TAKER_RATE
import pm_models as M
import pm_sizing as S
import pm_tracker as T

import os
UA = os.environ.get("PM_UA", "polymarket-scanner/2.0")
GAMMA, CLOB, ODDS = "https://gamma-api.polymarket.com", "https://clob.polymarket.com", "https://api.the-odds-api.com/v4"
HDR = {}
NUM = re.compile(r"[+-]?\d+(?:\.\d+)?")


# ============================================================ http / parsing helpers
def http_json(url, retries=3):
    import urllib.error
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json", "Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=20) as r:
                raw = r.read()
                for _h in ("x-requests-remaining", "x-requests-used", "x-requests-last"):
                    if r.headers.get(_h) is not None:
                        HDR[_h] = r.headers.get(_h)
                if r.headers.get("Content-Encoding", "").lower() == "gzip":
                    import gzip
                    raw = gzip.decompress(raw)
                return json.loads(raw)
        except urllib.error.HTTPError as e:
            body = ""
            try:
                body = e.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            if e.code < 500 and e.code != 429:        # client errors will not fix themselves on retry
                raise RuntimeError(f"HTTP {e.code} for {url}\n  server said: {body}")
            if i == retries - 1:
                raise RuntimeError(f"HTTP {e.code} for {url}\n  server said: {body}")
            time.sleep(1.5 * (i + 1))
        except Exception:
            if i == retries - 1:
                raise
            time.sleep(1.5 * (i + 1))


def jl(x):
    if isinstance(x, str):
        try:
            return json.loads(x)
        except Exception:
            return []
    return x or []


def parse_time(s):
    if not s:
        return None
    s = str(s).strip().replace("Z", "+00:00")
    if ":" in s:
        s = re.sub(r"([+-]\d\d)$", r"\1:00", s)
    try:
        d = datetime.fromisoformat(s)
    except Exception:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def split_teams(title):
    t = re.split(r"\s+(?:vs\.?|v|@|at)\s+", title or "", flags=re.I)
    t = [x.split(":")[-1].strip() for x in t]
    return t if len(t) == 2 and all(t) else []


def frac(x):
    return x - int(x) != 0


# ============================================================ market model
@dataclass
class Q:
    """One tradable outcome share (one token)."""
    event: str; event_key: str; question: str; slug: str; side: str; token: str
    bid: float; ask: float; liq: float; start: object; neg_risk: bool; fees_on: bool
    mtype: str                       # ml | spread | total | yesno | other
    teams: list = field(default_factory=list)
    team: str = ""                   # spread: the team this share backs
    line: float = None               # spread handicap for `team`, or total line
    ou: str = ""                     # over | under
    prop: str = ""                   # yesno: team name or 'draw'
    is_yes: bool = True
    n_mkts: int = 0                  # total markets in the event (for set-completeness checks)


def fetch_events(tag_slug, pages, size=50):
    out = []
    for i in range(pages):
        q = urllib.parse.urlencode({"active": "true", "closed": "false", "tag_slug": tag_slug,
                                    "limit": size, "offset": i * size})
        b = http_json(f"{GAMMA}/events?{q}")
        if not b:
            break
        out += b
        if len(b) < size:
            break
        time.sleep(0.15)
    return out


def fetch_window(tags, pages, hours, size=50):
    now = datetime.now(timezone.utc)
    fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    seen, out = set(), []
    for tag in tags:
        n0 = len(out)
        for i in range(pages):
            q = urllib.parse.urlencode({"active": "true", "closed": "false", "tag_slug": tag, "limit": size,
                                        "offset": i * size, "end_date_min": fm(now - timedelta(hours=20)),
                                        "end_date_max": fm(now + timedelta(hours=hours))})
            try:
                b = http_json(f"{GAMMA}/events?{q}")
            except Exception as e:
                print(f"  tag {tag}: {str(e)[:100]}")
                break
            if not b:
                break
            for e in b:
                k = e.get("id") or e.get("slug")
                if k not in seen:
                    seen.add(k)
                    out.append(e)
            if len(b) < size:
                break
            time.sleep(0.15)
        print(f"  {tag}: {len(out) - n0} new events")
    return out


def parse_line(m, question):
    v = m.get("line")
    if v not in (None, ""):
        try:
            return float(v)
        except Exception:
            pass
    nums = NUM.findall(question)
    return float(nums[-1]) if nums else None


def parse_market(ev, m, teams):
    names, toks = jl(m.get("outcomes")), jl(m.get("clobTokenIds"))
    bb, ba = m.get("bestBid"), m.get("bestAsk")
    if len(names) != 2 or len(toks) != 2 or bb is None or ba is None:
        return []
    if m.get("acceptingOrders") is False or m.get("closed"):
        return []
    bb, ba = float(bb), float(ba)
    if not (0 < bb < ba < 1):
        return []
    question = m.get("question", "")
    low = [n.lower() for n in names]
    base = dict(event=ev.get("title", ""), event_key=ev.get("slug") or ev.get("title", ""), question=question,
                slug=m.get("slug", ""), liq=float(m.get("liquidityNum") or 0),
                start=parse_time(m.get("gameStartTime") or m.get("endDate")),
                neg_risk=bool(ev.get("negRisk")), fees_on=m.get("feesEnabled", True) is not False, teams=teams)
    px = [(bb, ba), (1 - ba, 1 - bb)]
    smt = (m.get("sportsMarketType") or "").lower()
    qs = []
    if smt and smt not in ("moneyline", "spreads", "spread", "totals", "total"):
        return []  # halves, quarters, props, exact scores...: no full-game reference price exists
    if set(low) == {"over", "under"}:
        line = parse_line(m, question)
        for i, n in enumerate(names):
            qs.append(Q(side=n, token=toks[i], bid=px[i][0], ask=px[i][1], mtype="total", line=line, ou=low[i], **base))
    elif set(low) == {"yes", "no"}:
        qn = M.norm_name(question)
        prop = "draw" if "draw" in qn else next((t for t in teams if M.norm_name(t) in qn or M.team_match(t, question)), "")
        if not prop and ev.get("negRisk"):
            prop = question  # futures / outright legs: usable for set arbs, no reference prob
        for i, n in enumerate(names):
            qs.append(Q(side=n, token=toks[i], bid=px[i][0], ask=px[i][1], mtype="yesno" if prop else "other",
                        prop=prop, is_yes=(low[i] == "yes"), **base))
    elif "spread" in smt or "spread" in question.lower() or re.search(r"\([+-]\d", question):
        line = parse_line(m, question)
        j = 0
        mm = re.search(r"([^:()]+?)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*\)", question)
        if mm:
            line = float(mm.group(2))
            for k, n in enumerate(names):
                if M.team_match(n, mm.group(1)):
                    j = k
                    break
        for i, n in enumerate(names):
            ln = None if line is None else (line if i == j else -line)
            qs.append(Q(side=n, token=toks[i], bid=px[i][0], ask=px[i][1], mtype="spread", team=n, line=ln, **base))
    else:
        for i, n in enumerate(names):
            qs.append(Q(side=n, token=toks[i], bid=px[i][0], ask=px[i][1], mtype="ml", team=n, **base))
    return qs


def parse_events(events):
    qs = []
    for ev in events:
        if " - " in (ev.get("title") or ""):
            continue
        teams = split_teams(ev.get("title", ""))
        nm = len(ev.get("markets", []))
        for m in ev.get("markets", []):
            for q in parse_market(ev, m, teams):
                q.n_mkts = nm
                qs.append(q)
    return qs


# ============================================================ reference odds
def _avg(dicts):
    keys = {k for d in dicts for k in d}
    return {k: sum(d[k] for d in dicts if k in d) / sum(1 for d in dicts if k in d) for k in keys}


def fetch_reference(api_key, sport_keys, book_filter=""):
    refs = []
    for sk in sport_keys:
        pr = {"apiKey": api_key, "markets": "h2h,spreads,totals", "oddsFormat": "decimal"}
        if book_filter:
            pr["bookmakers"] = book_filter      # up to 10 books bill as one region
        else:
            pr["regions"] = "us,eu"
        qs = urllib.parse.urlencode(pr)
        try:
            games = http_json(f"{ODDS}/sports/{sk}/odds/?{qs}")
        except Exception as e:
            print(f"  odds fetch failed for {sk}: {e}")
            continue
        for g in games:
            books = {}
            for bk in g.get("bookmakers", []):
                d = {"h2h": {}, "spreads": {}, "totals": {}}
                for mk in bk.get("markets", []):
                    o = mk["outcomes"]
                    fair = devig_shin([1 / x["price"] for x in o])
                    if mk["key"] == "h2h":
                        d["h2h"] = {x["name"]: f for x, f in zip(o, fair)}
                    elif mk["key"] == "spreads" and len(o) == 2:
                        for x, f in zip(o, fair):
                            d["spreads"][(x["name"], x["point"])] = f
                    elif mk["key"] == "totals" and len(o) == 2:
                        for x, f in zip(o, fair):
                            if x["name"].lower() == "over":
                                d["totals"][x["point"]] = f
                books[bk["key"]] = d
            if not books:
                continue
            pin = books.get("pinnacle")
            use = [pin] if pin else list(books.values())
            src = "pinnacle" if pin else f"avg of {len(books)} books"
            sp = {}
            for (name, pt), f in _avg([u["spreads"] for u in use]).items():
                sp.setdefault(name, []).append((pt, f))
            refs.append({"sport": M.sport_of(sk), "home": g["home_team"], "away": g["away_team"],
                         "start": parse_time(g.get("commence_time")), "src": src, "sk": sk, "id": g.get("id"), "got": time.time(),
                         "h2h": _avg([u["h2h"] for u in use]), "spreads": sp,
                         "totals": sorted(_avg([u["totals"] for u in use]).items())})
        time.sleep(0.2)
    return refs


def pinnacle_ladder(api_key, ref, slot):
    """Pinnacle's own price for every line it posts on one game and one market ('side' or 'total').
    Cost: 2 credits for a side (moneyline + spreads), 1 for a total. -> a ref dict with exact lines only, or None."""
    mk = "alternate_totals" if slot == "total" else "h2h,alternate_spreads"
    qs = urllib.parse.urlencode({"apiKey": api_key, "bookmakers": "pinnacle", "markets": mk, "oddsFormat": "decimal"})
    g = http_json(f"{ODDS}/sports/{ref['sk']}/events/{ref['id']}/odds?{qs}")
    out = dict(ref, src="pinnacle", h2h={}, spreads={}, totals=[], got=time.time(), seen=None)
    for bk in g.get("bookmakers", []):
        if bk["key"] != "pinnacle":
            continue
        for m in bk.get("markets", []):
            o, up = m["outcomes"], parse_time(m.get("last_update"))
            if up and (out["seen"] is None or up.timestamp() < out["seen"]):
                out["seen"] = up.timestamp()
            if m["key"] == "h2h":
                out["h2h"] = {x["name"]: f for x, f in zip(o, devig_shin([1 / x["price"] for x in o]))}
            elif m["key"] == "alternate_spreads":
                px = {(x["name"], x["point"]): x["price"] for x in o}
                for (n, pt), pr in px.items():
                    opp = next((v for (n2, p2), v in px.items() if n2 != n and abs(p2 + pt) < 1e-9), None)
                    if opp:
                        out["spreads"].setdefault(n, []).append((pt, devig_shin([1 / pr, 1 / opp])[0]))
            elif m["key"] == "alternate_totals":
                ov = {x["point"]: x["price"] for x in o if x["name"].lower() == "over"}
                un = {x["point"]: x["price"] for x in o if x["name"].lower() == "under"}
                out["totals"] = sorted((pt, devig_shin([1 / ov[pt], 1 / un[pt]])[0]) for pt in ov if pt in un)
    return out if out["seen"] else None


def recent_move(token, minutes=60):
    """Change in this share's Polymarket price over the last hour, or None if unknown. Free."""
    now = int(time.time())
    try:
        h = http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={token}&start={now - minutes * 60}&end={now}&bucket_seconds=60").get("data") or []
    except Exception as e:
        print("  price history failed:", str(e)[:80])
        return None
    h = sorted((x["timestamp"], x["price"]) for x in h if 0 < x["price"] < 1)
    return h[-1][1] - h[0][1] if h else None


def _words(n):
    """Normalised words of a team name: 'Arizona St Sun Devils' and 'Arizona State Sun Devils' come out the same."""
    w = re.sub(r"[^a-z0-9 ]", "", n.lower().replace("-", " ").replace("&", "")).split()
    return [("state" if x == "st" and i > 0 else {"n": "northern", "mt": "mount", "uconn": "connecticut", "uc": "california",
             "ut": "texas"}.get(x, x)) for i, x in enumerate(w)]


_SIM = {}


def name_sim(a, b):
    """0..1 likeness of two team names; the nickname (last word) counts for half."""
    k = (a, b)
    if k not in _SIM:
        import difflib
        wa, wb = _words(a), _words(b)
        ja, jb = " ".join(wa), " ".join(wb)
        if not wa or not wb:
            v = 0.0
        elif ja == jb or wb[-len(wa):] == wa or wa[-len(wb):] == wb:      # 'Knicks' vs 'New York Knicks'
            v = 1.0
        else:
            v = 0.5 * difflib.SequenceMatcher(None, ja, jb).ratio() + 0.5 * (wa[-1] == wb[-1])
        _SIM[k] = v
    return _SIM[k]


def match_game(teams, start, refs):
    """-> (ref, {polymarket name: sportsbook name}) or None. Both teams must fit, and fit one game and one way round clearly
    better than any other, because a wrong match looks exactly like a huge edge."""
    if len(teams) != 2:
        return None
    opts = []
    for r in refs:
        if start and r["start"] and abs((start - r["start"]).total_seconds()) > 6 * 3600:
            continue
        for x, y in ((r["home"], r["away"]), (r["away"], r["home"])):
            s0, s1 = name_sim(teams[0], x), name_sim(teams[1], y)
            opts.append((s0 + s1, min(s0, s1), r, {teams[0]: x, teams[1]: y}))
    opts.sort(key=lambda o: -o[0])
    if not opts or opts[0][1] < 0.6 or (len(opts) > 1 and opts[0][0] - opts[1][0] < 0.2):
        return None
    return opts[0][2], opts[0][3]


def game_for(q, refs):
    m = match_game(q.teams, q.start, refs)
    return m[0] if m else None


def book_name(team, q, r):
    """Sportsbook's name for `team` in game r, using both teams so 'North Carolina State' can't become 'North Carolina'."""
    m = match_game(q.teams, None, [r])
    if not m or not team:
        return None
    t = max(q.teams, key=lambda x: name_sim(team, x))
    return m[1][t] if name_sim(team, t) >= 0.6 else None


def nearest(pairs, line):
    return min(pairs, key=lambda x: abs(x[0] - line)) if pairs else None


def ref_prob(q, r):
    """-> (p, sd, note) for the share `q`, or None. Soccer 3-way handled through yes/no legs."""
    P = M.SPORT_PARAMS.get(r["sport"], {})
    base_sd = 0.012 if r["src"] == "pinnacle" else 0.02
    h = r["h2h"]
    p = None
    shift = 0.0
    if q.mtype == "ml" and len(h) == 2:
        t = book_name(q.team, q, r)
        p = h.get(t) if t else None
    elif q.mtype == "yesno" and len(h) == 3:
        if q.prop == "draw":
            k = next((k for k in h if k.lower() == "draw"), None)
        else:
            k = M.closest(q.prop, [x for x in h if x.lower() != "draw"])
        if k is None:
            return None
        p = h[k] if q.is_yes else 1 - h[k]
    elif q.mtype == "total" and q.line is not None and "gap_total" in P:
        n = nearest(r["totals"], q.line)
        if not n or abs(n[0] - q.line) > P["gap_total"]:
            return None
        po = M.shift_line(n[1], n[0], q.line, P["sd_total"], "total") if n[0] != q.line else n[1]
        p = po if q.ou == "over" else 1 - po
        shift = abs(po - n[1])
    elif q.mtype == "spread" and q.line is not None and "gap_spread" in P:
        t = book_name(q.team, q, r)
        n = nearest(r["spreads"].get(t, []), q.line) if t else None
        if not n or abs(n[0] - q.line) > P["gap_spread"]:
            return None
        p = M.shift_line(n[1], n[0], q.line, P["sd_spread"], "spread") if n[0] != q.line else n[1]
        shift = abs(p - n[1])
    if p is None:
        return None
    return p, (base_sd ** 2 + (0.5 * shift) ** 2) ** 0.5, ("shifted " if shift else "") + r["src"]


def model_prob(q, r, suite):
    """Your own model's probability for the same share (needs the matched reference for home/away)."""
    if suite is None:
        return None
    sp = r["sport"]
    if sp == "soccer":
        pred = suite.soccer_pred(r["home"], r["away"])
        if not pred:
            return None
        ph, pd, pa = pred["ml"]
        if q.mtype == "yesno":
            if q.prop == "draw":
                p = pd
            elif M.team_match(q.prop, r["home"]):
                p = ph
            else:
                p = pa
            return p if q.is_yes else 1 - p
        if q.mtype == "total" and q.line is not None:
            po = pred["over"](q.line)
            return po if q.ou == "over" else 1 - po
        if q.mtype == "spread" and q.line is not None:
            if M.team_match(q.team, r["home"]):
                return pred["cover_home"](q.line)
            return 1 - pred["cover_home"](-q.line)  # away covers iff home margin < line (half-lines)
        return None
    if q.mtype == "ml":
        m = suite.ml(sp, r["home"], r["away"], False)
        if m:
            return m[0] if M.team_match(q.team, r["home"]) else m[1]
    return None


# ============================================================ edge rows
def maker_px(q):
    p = q.bid + 0.01
    return p if p < q.ask else q.bid


def make_row(q, p, sd, src, a):
    rate = a.rate if q.fees_on else 0.0
    cost = buy_cost(q.ask, rate)
    mk = maker_px(q)
    t_edge, m_edge = p - cost, p - mk
    if max(t_edge, m_edge) < a.hurdle:
        return None
    route = "taker" if t_edge >= a.hurdle and t_edge - a.z * sd > 0 else "maker"
    use = cost if route == "taker" else mk
    edge = p - use
    if edge < a.hurdle or edge - a.z * sd <= 0:
        return None
    return {"type": "reference", "route": route, "event": q.event, "event_key": q.event_key,
            "market": f"{q.mtype}: {q.question}"[:70], "slug": q.slug, "side": q.side, "token": q.token,
            "bid": q.bid, "ask": q.ask, "all_in": use, "fair": p, "q_sd": sd, "edge": edge,
            "ev_pct": edge / use, "maker_px": mk, "liq": q.liq, "src": src, "start": q.start,
            "kelly_f": S.conservative_kelly(p, use, sd, a.kelly, a.z), "rate": rate,
            "flag": "SUSPECT: edge >8pts, check news / mismatched game / stale quote" if edge > 0.08 else ""}


# ============================================================ structural arbs
def arb_row(kind, q0, legs_desc, cost, liq, flag, edge=None):
    e = (1 - cost) if edge is None else edge
    return {"type": kind, "route": "taker", "event": q0.event, "event_key": q0.event_key, "market": legs_desc[:70],
            "slug": q0.slug, "side": "SET", "token": "", "bid": 0, "ask": 0, "all_in": cost, "fair": 1.0,
            "q_sd": 0, "edge": e, "ev_pct": e / cost if cost else 0, "maker_px": 0, "liq": liq, "src": "structural",
            "start": q0.start, "kelly_f": 0, "flag": flag}


def structural(qs, a):
    rows, by_ev = [], {}
    for q in qs:
        by_ev.setdefault(q.event_key, []).append(q)
    for ev, g in by_ev.items():
        rate = lambda q: a.rate if q.fees_on else 0.0
        # (1) neg-risk / exhaustive sets of Yes legs
        ys = [q for q in g if q.mtype == "yesno" and q.is_yes]
        if (g[0].neg_risk and len(ys) >= 3 and all(q.n_mkts == len(ys) for q in ys)
                and sum((q.bid + q.ask) / 2 for q in ys) > 0.9):
            cost = sum(buy_cost(q.ask, rate(q)) for q in ys)
            if cost < 1 - a.hurdle / 2:
                rows.append(arb_row("arb-buy-set", ys[0], f"{ys[0].event}: buy all {len(ys)} Yes", cost, min(q.liq for q in ys),
                                    "VERIFY the set is exhaustive (no 'other'/void outcome) and exactly one resolves Yes"))
            n = len(ys)
            net = sum(q.bid - fee_per_share(q.bid, rate(q)) for q in ys)
            if net > 1 + a.hurdle / 2:
                rows.append(arb_row("arb-sell-set", ys[0], f"{ys[0].event}: buy all {n} No (short)", n - net + 0.0,
                                    min(q.liq for q in ys), "Needs No-side liquidity; VERIFY exhaustive set",
                                    edge=net - 1))
        # (2) ladders: pairs whose payoff is >= $1 in every state
        tot = [q for q in g if q.mtype == "total" and q.line is not None and frac(q.line)]
        for o in (q for q in tot if q.ou == "over"):
            for u in (q for q in tot if q.ou == "under" and q.line > o.line):
                c = buy_cost(o.ask, rate(o)) + buy_cost(u.ask, rate(u))
                if c < 1 - a.hurdle / 2:
                    rows.append(arb_row("arb-ladder", o, f"Over {o.line} + Under {u.line}", c, min(o.liq, u.liq),
                                        "Pays >=$1 always, $2 if total lands between. Check both quotes are live"))
        sp = [q for q in g if q.mtype == "spread" and q.line is not None and frac(q.line)]
        for x in sp:
            for y in sp:
                if x.slug < y.slug or (x.slug == y.slug and x.side < y.side):
                    if not M.team_match(x.team, y.team) and x.line + y.line > 0:
                        c = buy_cost(x.ask, rate(x)) + buy_cost(y.ask, rate(y))
                        if c < 1 - a.hurdle / 2:
                            rows.append(arb_row("arb-ladder", x, f"{x.team} {x.line:+g} + {y.team} {y.line:+g}", c,
                                                min(x.liq, y.liq), "Pays >=$1 always. Check quotes are live"))
    return rows


# ============================================================ own probs file
def load_my_probs(path):
    d = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            d[(r["market_slug"], r["outcome"].strip().lower())] = (float(r["prob"]), float(r.get("sd") or 0.03))
    return d


# ============================================================ stage 2: book confirmation
def book(token):
    b = http_json(f"{CLOB}/book?token_id={token}")
    asks = sorted((float(x["price"]), float(x["size"])) for x in b.get("asks", []))
    bids = sorted(((float(x["price"]), float(x["size"])) for x in b.get("bids", [])), reverse=True)
    return bids, asks


def confirm(rows, a, now_fn=None, demo=False):
    out = []
    for r in rows:
        if r["type"] != "reference" or demo:
            r.setdefault("depth_usd", float("inf"))
            out.append(r)
            continue
        try:
            bids, asks = book(r["token"])
        except Exception:
            r["flag"] = (r["flag"] + " | book check failed").strip(" |")
            out.append(r)
            continue
        if r["route"] == "taker":
            sh, avg = S.depth_at_edge(asks, r["fair"] - a.z * r["q_sd"], r["rate"], a.hurdle * 0.5)
            if sh <= 0:
                continue
            r["ask"] = asks[0][0]
            r["bid"] = bids[0][0] if bids else r["bid"]
            r["all_in"] = avg
            r["depth_usd"] = sh * avg
            r["ask_size"] = round(asks[0][1], 1)
        else:
            r["bid"] = bids[0][0] if bids else r["bid"]
            r["depth_usd"] = float("inf")
        r["edge"] = r["fair"] - r["all_in"]
        r["ev_pct"] = r["edge"] / r["all_in"]
        r["kelly_f"] = S.conservative_kelly(r["fair"], r["all_in"], r["q_sd"], a.kelly, a.z)
        if r["edge"] >= a.hurdle:
            out.append(r)
        time.sleep(0.1)
    return out


# ============================================================ demo data
def demo_data():
    def mk(slug, q, names, bb, ba, start, extra=None):
        d = {"question": q, "slug": slug, "outcomes": json.dumps(names),
             "clobTokenIds": json.dumps([slug + "-0", slug + "-1"]), "bestBid": bb, "bestAsk": ba,
             "liquidityNum": 30000, "gameStartTime": start, "feesEnabled": True}
        d.update(extra or {})
        return d
    t0 = "2026-12-15T01:00:00Z"
    ev = [
        {"title": "Lakers vs. Celtics", "slug": "lal-bos", "negRisk": False, "markets": [
            mk("lal-bos-ml", "Lakers vs. Celtics", ["Lakers", "Celtics"], 0.38, 0.40, t0),
            mk("lal-bos-sp", "Spread: Celtics (-4.5)", ["Celtics", "Lakers"], 0.49, 0.50, t0),
            mk("lal-bos-tot", "Lakers vs. Celtics: O/U 221.5", ["Over", "Under"], 0.56, 0.57, t0)]},
        {"title": "Chiefs vs. Bills", "slug": "kc-buf", "negRisk": False,
         "markets": [mk("kc-buf-ml", "Chiefs vs. Bills", ["Chiefs", "Bills"], 0.49, 0.50, t0)]},
        {"title": "Rams vs. Jets", "slug": "lar-nyj", "negRisk": False,
         "markets": [mk("lar-nyj-ml", "Rams vs. Jets", ["Rams", "Jets"], 0.45, 0.46, t0)]},
        {"title": "Arsenal vs. Chelsea", "slug": "ars-che", "negRisk": True, "markets": [
            mk("ars-win", "Will Arsenal win?", ["Yes", "No"], 0.50, 0.51, t0),
            mk("ars-draw", "Will Arsenal vs. Chelsea end in a draw?", ["Yes", "No"], 0.24, 0.25, t0),
            mk("che-win", "Will Chelsea win?", ["Yes", "No"], 0.26, 0.27, t0)]},
        {"title": "Mavericks vs. Suns", "slug": "dal-phx", "negRisk": False, "markets": [
            mk("dal-phx-t1", "Mavericks vs. Suns: O/U 220.5", ["Over", "Under"], 0.54, 0.55, t0),
            mk("dal-phx-t2", "Mavericks vs. Suns: O/U 224.5", ["Over", "Under"], 0.60, 0.61, t0)]},
        {"title": "Tournament winner A", "slug": "tourA", "negRisk": True, "markets": [
            mk(f"tA{i}", f"Will {n} win the title?", ["Yes", "No"], b, k, t0)
            for i, (n, b, k) in enumerate([("Alpha FC", .29, .30), ("Beta FC", .29, .30), ("Gamma FC", .34, .35)])]},
        {"title": "Tournament winner B", "slug": "tourB", "negRisk": True, "markets": [
            mk(f"tB{i}", f"Will {n} win the title?", ["Yes", "No"], b, k, t0)
            for i, (n, b, k) in enumerate([("Delta FC", .36, .37), ("Eps FC", .36, .37), ("Zeta FC", .34, .35)])]},
    ]
    t = datetime(2026, 12, 15, 1, 0, tzinfo=timezone.utc)
    refs = [
        {"sport": "nba", "home": "Boston Celtics", "away": "Los Angeles Lakers", "start": t, "src": "pinnacle",
         "h2h": {"Boston Celtics": .54, "Los Angeles Lakers": .46},
         "spreads": {"Boston Celtics": [(-5.5, .50)], "Los Angeles Lakers": [(5.5, .50)]}, "totals": [(222.5, .50)]},
        {"sport": "nfl", "home": "Buffalo Bills", "away": "Kansas City Chiefs", "start": t, "src": "pinnacle",
         "h2h": {"Buffalo Bills": .51, "Kansas City Chiefs": .49}, "spreads": {}, "totals": []},
        {"sport": "nfl", "home": "New York Jets", "away": "Los Angeles Rams", "start": t, "src": "avg of 6 books",
         "h2h": {"New York Jets": .38, "Los Angeles Rams": .62}, "spreads": {}, "totals": []},
        {"sport": "soccer", "home": "Arsenal", "away": "Chelsea", "start": t, "src": "pinnacle",
         "h2h": {"Arsenal": .48, "Draw": .27, "Chelsea": .25}, "spreads": {}, "totals": []},
    ]
    return ev, refs


def demo_suite():
    import random
    random.seed(7)
    strength = {"Los Angeles Lakers": 0.3, "Boston Celtics": 0.6, "Kansas City Chiefs": 0.5, "Buffalo Bills": 0.4}
    games, ts = [], list(strength)
    for i in range(400):
        h, a_ = random.sample(ts, 2)
        hs = random.gauss(110 + 8 * strength[h], 10); as_ = random.gauss(110 + 8 * strength[a_] - 2, 10)
        games.append({"date": f"2026-{1 + i // 40:02d}-{1 + i % 28:02d}", "home": h, "away": a_, "hs": hs, "as": as_})
    elo = M.fit_elo(sorted(games, key=lambda g: g["date"]))
    sg, st = [], ["Arsenal", "Chelsea", "Spurs", "Everton"]
    for i in range(300):
        h, a_ = random.sample(st, 2)
        sg.append({"date": f"2026-{1 + i // 30:02d}-{1 + i % 28:02d}", "home": h, "away": a_,
                   "hs": float(min(5, int(random.expovariate(1 / (1.5 if h == "Arsenal" else 1.2))))),
                   "as": float(min(5, int(random.expovariate(1 / 1.1))))})
    return M.ModelSuite(elo=elo, poisson=M.PoissonDC().fit(sg))


# ============================================================ main
def run(a, events, refs, suite, now):
    qs = parse_events(events)
    by_ev = {}
    my = load_my_probs(a.probs) if a.probs else {}
    rows = []
    diag = []
    for q in qs:
        if q.liq < a.min_liq or q.ask - q.bid > a.max_spread:
            continue
        if q.start and not a.live and q.start <= now:
            continue
        if q.start and q.start > now + timedelta(hours=a.max_hours):
            continue
        cand = []
        if (q.slug, q.side.lower()) in my:
            p, sd = my[(q.slug, q.side.lower())]
            cand.append((p, sd, "your probs"))
        r = game_for(q, refs) if refs else None
        if r:
            rp = ref_prob(q, r)
            mp = model_prob(q, r, suite)
            if rp and mp is not None and a.model_weight > 0:
                p = M.blend_binary(rp[0], mp, a.model_weight)
                cand.append((p, (rp[1] ** 2 + (a.model_weight * abs(mp - rp[0])) ** 2) ** 0.5 + 0.005,
                             f"{rp[2]}+model(w={a.model_weight})"))
            elif rp:
                cand.append(rp)
        if cand:
            diag.append((cand[0][0] - buy_cost(q.ask, a.rate if q.fees_on else 0.0), q.event, q.side, q.mtype, cand[0][0], q.ask))
        for p, sd, src in cand:
            row = make_row(q, p, sd, src, a)
            if row:
                rows.append(row)
                break
    rows += structural(qs, a)
    rows.sort(key=lambda r: r["edge"], reverse=True)
    n_qs = len(qs)
    rows = confirm(rows[: a.top * 2], a, demo=a.demo)[: a.top]
    sized = [r for r in rows if r["type"] == "reference"]
    S.allocate(sized, a.bankroll, a.per_pick, a.per_event, a.total_exposure)
    return rows, n_qs, diag


def label(q):
    if q.mtype == "spread":
        return f"{q.team} {q.line:+g}"
    if q.mtype == "total":
        return f"{q.ou.title()} {q.line:g}"
    if q.mtype == "ml":
        return f"{q.team} ML"
    return f"{q.side} {q.prop}"


def taker_report(a, events, refs, now, quiet=False):
    """Taker-only board: buy at the ask, pay the fee, rank by edge after fees and after one sd of uncertainty."""
    pr = (lambda *x, **k: None) if quiet else print
    out, games = [], {}
    for q in parse_events(events):
        if q.liq < a.min_liq or q.ask - q.bid > a.max_spread:
            continue
        if q.start and ((not a.live and q.start <= now) or q.start > now + timedelta(hours=a.max_hours)):
            continue
        gk = (q.event, q.start)
        if gk not in games:
            games[gk] = game_for(q, refs)
        r = games[gk]
        rp = ref_prob(q, r) if r else None
        if not rp:
            continue
        rate = a.rate if q.fees_on else 0.0
        cost = buy_cost(q.ask, rate)
        if rp[0] - cost < 0.005:
            continue
        out.append({"type": "reference", "route": "taker", "label": label(q), "event": q.event, "token": q.token,
                    "bid": q.bid, "ask": q.ask, "all_in": cost, "fair": rp[0], "q_sd": rp[1], "rate": rate,
                    "edge": rp[0] - cost, "ev_pct": 0, "flag": "", "src": rp[2], "mkt": (q.event, q.start, q.mtype == "total")})
    out.sort(key=lambda r: (r["edge"] - a.z * r["q_sd"], r["edge"]), reverse=True)
    n, keep = {}, []
    for r in out:      # at most 3 lines per game and market, so one game can't crowd out the rest
        k = r.pop("mkt")
        n[k] = n.get(k, 0) + 1
        if n[k] <= 3:
            keep.append(r)
    out = keep
    import copy
    a0 = copy.copy(a)
    a0.z = 0.0
    rows = confirm(out[:30], a0)  # re-price from the live order book
    for r in rows:
        r["safe"] = r["edge"] - a.z * r["q_sd"]
    rows.sort(key=lambda r: r["safe"], reverse=True)
    pr(f"\nTAKER BETS, best to worst ({len(rows)} with a positive edge after fees)")
    pr("Edge = fair - all-in cost.  Safe = edge - 1 sd of model error.")
    pr("BET = safe > 0.  LEAN = edge > 0 but within the error.\n")
    if not rows:
        pr("No taker bets have a positive edge after fees right now.")
    for i, r in enumerate(rows, 1):
        v = "BET " if r["safe"] > 0 and r["edge"] >= a.hurdle else "LEAN"
        d = r.get("depth_usd", float("inf"))
        pr(f"{i}. [{v}] {r['label']}  ({r['event'][:26]})")
        pr(f"   ask {r['ask']:.3f} all-in {r['all_in']:.3f} fair {r['fair']:.3f}")
        pr(f"   edge {r['edge'] * 100:+.1f} pts  safe {r['safe'] * 100:+.1f} pts  depth ${0 if d == float('inf') else d:,.0f}")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="sports")
    ap.add_argument("--tags", default="nba,nfl,nhl,mlb,mls,soccer,ufc,mma,games", help="league tags fetched inside the --max-hours window")
    ap.add_argument("--pages", type=int, default=10)
    ap.add_argument("--odds-key")
    ap.add_argument("--books", default="pinnacle,draftkings,fanduel,betmgm,caesars", help="bookmakers for reference odds; Pinnacle is used when present, else their average. Empty string = us,eu regions")
    ap.add_argument("--odds-sports", default="basketball_nba,americanfootball_nfl,icehockey_nhl,baseball_mlb,"
                                             "basketball_ncaab,americanfootball_ncaaf,soccer_epl,soccer_spain_la_liga,soccer_italy_serie_a,"
                                             "soccer_germany_bundesliga,soccer_france_ligue_one,soccer_usa_mls,soccer_uefa_champs_league,"
                                             "mma_mixed_martial_arts,basketball_wnba,basketball_euroleague")
    ap.add_argument("--probs"); ap.add_argument("--games", help="CSV for Elo (date,home,away,home_score,away_score)")
    ap.add_argument("--soccer-games", help="same CSV format for the Poisson model")
    ap.add_argument("--model-weight", type=float, default=0.2, help="0 disables blending (see elo_walk_forward)")
    ap.add_argument("--rate", type=float, default=SPORTS_TAKER_RATE)
    ap.add_argument("--hurdle", type=float, default=0.015); ap.add_argument("--z", type=float, default=1.0)
    ap.add_argument("--min-liq", type=float, default=5000); ap.add_argument("--max-spread", type=float, default=0.05)
    ap.add_argument("--max-hours", type=float, default=72); ap.add_argument("--live", action="store_true")
    ap.add_argument("--bankroll", type=float, default=1000); ap.add_argument("--kelly", type=float, default=0.25)
    ap.add_argument("--per-pick", type=float, default=0.03); ap.add_argument("--per-event", type=float, default=0.05)
    ap.add_argument("--total-exposure", type=float, default=0.25)
    ap.add_argument("--top", type=int, default=25); ap.add_argument("--out", default="scan_results.csv")
    ap.add_argument("--log", action="store_true", help="append picks to pm_picks.db for CLV tracking")
    ap.add_argument("--demo", action="store_true")
    ap.add_argument("--taker", action="store_true", help="ignore maker orders; print a concise taker-only ranking")
    ap.add_argument("--debug", action="store_true", help="show match count and best near-misses")
    a = ap.parse_args()

    if a.demo:
        events, refs = demo_data()
        suite, now = demo_suite(), datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc)
    else:
        print("Fetching Polymarket events...")
        try:
            events = fetch_window([t for t in a.tags.split(",") if t], a.pages, a.max_hours + 6)
        except Exception as e:
            print("\nCould not reach Polymarket.")
            print("Error type   :", type(e).__name__)
            print("Error message:", str(e)[:500])
            print("Hint: 'CERTIFICATE' = SSL issue on this device; 'HTTP Error 403/451' = region or host block;")
            print("      'timed out' / 'Name or service' = no connection. Send me these three lines.")
            return
        refs = fetch_reference(a.odds_key, a.odds_sports.split(","), a.books) if a.odds_key else []
        elo = M.fit_elo(M.load_games(a.games)) if a.games else None
        poi = None
        if a.soccer_games:
            poi = M.PoissonDC().fit(M.load_games(a.soccer_games))
        suite, now = (M.ModelSuite(elo, poi) if (elo or poi) else None), datetime.now(timezone.utc)

    if a.taker:
        print(f"{len(events)} events, {len(refs)} reference games")
        if refs:
            print("reference source:", ", ".join(sorted({r["src"] if r["src"] == "pinnacle" else "avg of books" for r in refs})))
        taker_report(a, events, refs, now)
        return
    rows, n, diag = run(a, events, refs, suite, now)
    print(f"{len(events)} events, {n} outcome shares parsed, {len(refs)} reference games")
    print(f"{len(diag)} shares matched a reference price")
    if refs:
        c = {}
        for r in refs:
            k = "pinnacle" if r["src"] == "pinnacle" else "avg of other books"
            c[k] = c.get(k, 0) + 1
        print("reference source:", ", ".join(f"{k}: {v} games" for k, v in c.items()))
        if not c.get("pinnacle"):
            print("  WARNING: no Pinnacle prices returned; edges are measured against soft-book averages.")
    if a.debug:
        for e, ev, side, mt, pp, ask in sorted(diag, reverse=True)[:12]:
            print(f"  edge {e:+.3f}  fair {pp:.3f}  ask {ask:.3f}  {mt:<7} {side[:14]:<14} {ev[:40]}")
    if not rows:
        print("No edges clear the hurdle after fees. That is the normal result on efficient markets.")
        return
    print(f"\n{'Type':<14}{'Side':<10}{'Rt':<6}{'Ask':>6}{'AllIn':>7}{'Fair':>7}{'±sd':>6}{'Edge':>7}{'EV%':>7}{'Stake$':>8}  Market")
    for r in rows:
        print(f"{r['type']:<14}{r['side'][:9]:<10}{r['route'][:5]:<6}{r['ask']:>6.3f}{r['all_in']:>7.4f}{r['fair']:>7.3f}"
              f"{r['q_sd']:>6.3f}{r['edge']:>+7.3f}{r['ev_pct']:>+7.1%}{r.get('stake', 0):>8.2f}  {r['market'][:34]}"
              + (f"  [{r['flag']}]" if r["flag"] else ""))
    keys = ["type", "route", "event", "market", "slug", "side", "bid", "ask", "ask_size", "all_in", "fair", "q_sd", "edge",
            "ev_pct", "kelly_f", "stake", "shares", "bound_by", "maker_px", "depth_usd", "liq", "src", "start", "flag"]
    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)
    print(f"\nSaved {len(rows)} rows to {a.out}")
    if a.log and not a.demo:
        print(f"Logged {T.log_picks(rows)} new picks to {T.DB}")


if __name__ == "__main__":
    main()
