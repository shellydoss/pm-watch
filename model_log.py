#!/usr/bin/env python3
"""Elo prediction model that logs frozen pre-game picks across leagues and scores them.

Data: ESPN public scoreboard JSON (free, no key, no Odds API credits).
Phase 1 (backfill): walk forward through ~18 months of past games, predicting each game BEFORE
  updating ratings -> an honest backtest hit rate right away.
Phase 2 (live): every run, log a prediction for games starting within 36h (never changed
  afterwards), settle finished games, update ratings.
State lives in data/ (committed back to the repo by the workflow).
"""
import argparse
import json
import math
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

UA = "Mozilla/5.0 (pm-model)"
BASE = "https://site.api.espn.com/apis/site/v2/sports/"

# key: (espn path, K, home advantage (elo pts), kind)
LEAGUES = {
    "nba": ("basketball/nba", 20, 100, "two"),
    "wnba": ("basketball/wnba", 20, 80, "two"),
    "ncaab": ("basketball/mens-college-basketball", 24, 100, "two"),
    "nfl": ("football/nfl", 20, 48, "two"),
    "ncaaf": ("football/college-football", 25, 65, "two"),
    "nhl": ("hockey/nhl", 8, 50, "two"),
    "mlb": ("baseball/mlb", 5, 24, "two"),
    "epl": ("soccer/eng.1", 20, 65, "three"),
    "laliga": ("soccer/esp.1", 20, 65, "three"),
    "seriea": ("soccer/ita.1", 20, 65, "three"),
    "bundes": ("soccer/ger.1", 20, 65, "three"),
    "ligue1": ("soccer/fra.1", 20, 65, "three"),
    "mls": ("soccer/usa.1", 20, 65, "three"),
    "ucl": ("soccer/uefa.champions", 20, 65, "three"),
}
BACKFILL_DAYS = 540
WARMUP_DAYS = 150          # backtest scoring starts after this many days of rating-building
CHUNK_DAYS = 30
LEAD_HOURS = 36
CONF = 0.65


# ------------------------------------------------------------------ data
def _day(path, d):
    last = None
    for i in range(3):
        try:
            req = urllib.request.Request(f"{BASE}{path}/scoreboard?dates={d:%Y%m%d}", headers={"User-Agent": UA})
            return json.load(urllib.request.urlopen(req, timeout=30)).get("events", [])
        except Exception as e:
            last = e
            time.sleep(1.0 * (i + 1))
    print(f"  fetch failed {path} {d:%Y%m%d}: {str(last)[:100]}")
    return None


def fetch_events(path, d0, d1):
    """ESPN rejects date ranges for this endpoint, so fetch one day at a time (fast: ~0.1s each)."""
    out, d, fails = {}, d0.replace(hour=0, minute=0, second=0, microsecond=0), 0
    while d <= d1:
        evs = _day(path, d)
        if evs is None:
            fails += 1
            if fails >= 3:
                return None
        else:
            for e in evs:
                out[str(e.get("id"))] = e
        d += timedelta(days=1)
    return list(out.values())


def parse_event(e):
    try:
        c = e["competitions"][0]
        comp = {x["homeAway"]: x for x in c["competitors"]}
        h, a = comp["home"], comp["away"]
        st = e["status"]["type"]
        done = bool(st.get("completed")) and st.get("state") == "post"
        pre = st.get("state") == "pre"
        d = datetime.fromisoformat(e["date"].replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        sh = sa = None
        if done:
            sh, sa = float(h.get("score", 0) or 0), float(a.get("score", 0) or 0)
        return {"id": str(e["id"]), "t": d, "done": done, "pre": pre, "neutral": bool(c.get("neutralSite")),
                "h": str(h["team"]["id"]), "a": str(a["team"]["id"]),
                "hn": h["team"].get("displayName", "?"), "an": a["team"].get("displayName", "?"),
                "sh": sh, "sa": sa, "mkt": market_prob(c),
                "ml": market_line(c, h["team"].get("abbreviation"), a["team"].get("abbreviation")), "mt": market_total(c)}
    except Exception:
        return None


def _am(v):
    try:
        s = str(v).strip().upper()
        if s in ("EVEN", "EV"):
            return 100.0
        return float(s.replace("+", ""))
    except Exception:
        return None


def market_line(c, habb, aabb):
    """Home spread (negative = home favored) from ESPN's 'details' text such as 'LAL -3.5'."""
    try:
        o = (c.get("odds") or [None])[0]
        d = str((o or {}).get("details") or "").strip()
        if not d:
            return None
        if d.upper() in ("EVEN", "PK", "PICK", "PICK EM"):
            return 0.0
        m = re.match(r"^(\S+)\s+([+-]?\d+(?:\.\d+)?)$", d)
        if not m:
            return None
        v = float(m.group(2))
        if m.group(1) == habb:
            return v
        if m.group(1) == aabb:
            return -v
    except Exception:
        pass
    return None


def market_total(c):
    try:
        o = (c.get("odds") or [None])[0]
        v = float((o or {}).get("overUnder"))
        return v if v > 0 else None
    except Exception:
        return None


def market_prob(c):
    """Home win prob (de-vigged) from the odds ESPN attaches, when it has moneylines."""
    try:
        o = (c.get("odds") or [None])[0]
        if not o:
            return None
        mh = _am((o.get("homeTeamOdds") or {}).get("moneyLine"))
        ma = _am((o.get("awayTeamOdds") or {}).get("moneyLine"))
        if mh is None or ma is None:
            return None
        imp = lambda m: 100 / (m + 100) if m > 0 else -m / (-m + 100)
        ph, pa = imp(mh), imp(ma)
        return round(ph / (ph + pa), 4)
    except Exception:
        return None


# ------------------------------------------------------------------ model
def expected(rh, ra, ha):
    return 1 / (1 + 10 ** (-(rh + ha - ra) / 400))


def probs(kind, E):
    if kind == "two":
        return {"h": E, "d": 0.0, "a": 1 - E}
    pd = 0.31 * (1 - 0.9 * (2 * E - 1) ** 2)
    ph, pa = max(0.005, E - pd / 2), max(0.005, 1 - E - pd / 2)
    s = ph + pd + pa
    return {"h": ph / s, "d": pd / s, "a": pa / s}


def ha_of(lg, ev):
    return 0 if ev["neutral"] else LEAGUES[lg][2]


def predict(rt, lg, ev):
    r = rt.get(lg, {})
    rh = r.get(ev["h"], {}).get("r", 1500.0)
    ra = r.get(ev["a"], {}).get("r", 1500.0)
    return probs(LEAGUES[lg][3], expected(rh, ra, ha_of(lg, ev)))


ALPHA = {"nfl": 0.2, "ncaaf": 0.2, "mlb": 0.05, "nhl": 0.08, "epl": 0.1, "laliga": 0.1, "seriea": 0.1,
         "bundes": 0.1, "ligue1": 0.1, "mls": 0.1, "ucl": 0.1}
CAL0 = {"n": 0, "sx": 0.0, "sy": 0.0, "sxx": 0.0, "sxy": 0.0, "syy": 0.0, "lgp": None,
        "tn": 0, "tsx": 0.0, "tsy": 0.0, "tsxx": 0.0, "tsxy": 0.0, "tsyy": 0.0}
MIN_CAL = 80
THR_SD = 0.25   # a spread/total "bet" = model differs from the line by at least this many residual sds


def lin(n, sx, sy, sxx, sxy, syy):
    vx = n * sxx - sx ** 2
    if n < MIN_CAL or vx <= 0:
        return None
    b = (n * sxy - sx * sy) / vx
    a = (sy - b * sx) / n
    sse = syy - 2 * a * sy - 2 * b * sxy + n * a * a + 2 * a * b * sx + b * b * sxx
    return a, b, math.sqrt(max(sse, 1e-9) / n)


def fit(c):
    return lin(c["n"], c["sx"], c["sy"], c["sxx"], c["sxy"], c["syy"])


def fit_t(c):
    return lin(c["tn"], c["tsx"], c["tsy"], c["tsxx"], c["tsxy"], c["tsyy"])


def tot_dev(c, th, ta):
    lgp = c["lgp"]
    return (th.get("pf", lgp) - lgp) + (ta.get("pa", lgp) - lgp) + (ta.get("pf", lgp) - lgp) + (th.get("pa", lgp) - lgp)


def predict_mt(st, lg, ev):
    c = st.get("cal", {}).get(lg)
    if not c or c.get("lgp") is None:
        return None
    f, ft = fit(c), fit_t(c)
    if not f or not ft:
        return None
    a, b, sdm = f
    ta_, tb, sdt = ft
    r = st["rt"].get(lg, {})
    th, ta = r.get(ev["h"], {}), r.get(ev["a"], {})
    x = th.get("r", 1500.0) + ha_of(lg, ev) - ta.get("r", 1500.0)
    # total = league average + a *fitted fraction* of the teams' scoring tendencies (shrinks noisy estimates)
    return {"m": round(a + b * x, 2), "t": round(2 * c["lgp"] + ta_ + tb * tot_dev(c, th, ta), 2),
            "sdm": round(sdm, 2), "sdt": round(sdt, 2), "t0": round(2 * c["lgp"], 2)}


def regress(team, t):
    if team.get("last") and (t.timestamp() - team["last"]) > 150 * 86400:
        team["r"] = team["r"] * 2 / 3 + 1500 / 3
    team["last"] = t.timestamp()


def update(rt, lg, ev, cal=None):
    _, K, _, kind = LEAGUES[lg]
    r = rt.setdefault(lg, {})
    th = r.setdefault(ev["h"], {"r": 1500.0})
    ta = r.setdefault(ev["a"], {"r": 1500.0})
    regress(th, ev["t"])
    regress(ta, ev["t"])
    ha = ha_of(lg, ev)
    E = expected(th["r"], ta["r"], ha)
    d = ev["sh"] - ev["sa"]
    S = 1.0 if d > 0 else (0.0 if d < 0 else 0.5)
    mult = 1.0
    if d != 0:
        w_dr = (th["r"] + ha - ta["r"]) if d > 0 else (ta["r"] - th["r"] - ha)
        mult = math.log(abs(d) + 1) * 2.2 / (w_dr * 0.001 + 2.2)
        mult = max(0.5, min(mult, 3.0))
    if cal is not None:
        x, y, tot = th["r"] + ha - ta["r"], d, ev["sh"] + ev["sa"]
        lgp = cal.get("lgp")
        if lgp is not None:
            dv, yy = tot_dev(cal, th, ta), tot - 2 * lgp
            for k, v in (("tn", 1), ("tsx", dv), ("tsy", yy), ("tsxx", dv * dv), ("tsxy", dv * yy), ("tsyy", yy * yy)):
                cal[k] += v
        for k, v in (("n", 1), ("sx", x), ("sy", y), ("sxx", x * x), ("sxy", x * y), ("syy", y * y)):
            cal[k] += v
        al = ALPHA.get(lg, 0.08)
        cal["lgp"] = (tot / 2) if lgp is None else lgp + 0.01 * (tot / 2 - lgp)
        base = cal["lgp"]
        for tm, pf, pa in ((th, ev["sh"], ev["sa"]), (ta, ev["sa"], ev["sh"])):
            tm["pf"] = tm.get("pf", base) + al * (pf - tm.get("pf", base))
            tm["pa"] = tm.get("pa", base) + al * (pa - tm.get("pa", base))
    delta = K * mult * (S - E)
    th["r"] += delta
    ta["r"] -= delta


def outcome(ev):
    return "h" if ev["sh"] > ev["sa"] else ("a" if ev["sh"] < ev["sa"] else "d")


def pm_lookup(qs, hn, an, t):
    """Polymarket moneyline prices for this game (two-outcome sports only). Returns None if not found."""
    import pm_models as MM
    best = {}
    for q in qs:
        if q.mtype != "ml" or not q.start or abs((q.start - t).total_seconds()) > 12 * 3600:
            continue
        for side, nm in (("h", hn), ("a", an)):
            if MM.team_match(q.team, nm):
                best.setdefault(q.event, {})[side] = q
    for ev, d in best.items():
        if "h" in d and "a" in d and d["h"].token != d["a"].token:
            sp = []
            for q in qs:
                if q.mtype == "spread" and q.event == ev and q.line is not None:
                    for side, nm in (("h", hn), ("a", an)):
                        if MM.team_match(q.team, nm):
                            sp.append({"s": side, "ln": q.line, "ask": round(q.ask, 4), "tok": q.token})
            h, a = d["h"], d["a"]
            mh, ma = (h.bid + h.ask) / 2, (a.bid + a.ask) / 2
            return {"ph": round(mh / (mh + ma), 4), "ah": round(h.ask, 4), "aa": round(a.ask, 4), "tok": [h.token, a.token], "sp": sp}
    return None


# ------------------------------------------------------------------ scoring
def new_bt():
    return {"n": 0, "hit": 0, "ll": 0.0, "br": 0.0, "home": 0, "cn": 0, "ch": 0,
            "mn": 0, "em": 0.0, "em0": 0.0, "et": 0.0, "et0": 0.0,
            "kn": 0, "ekm": 0.0, "emm": 0.0, "sn": 0, "sw": 0, "on": 0, "ow": 0}


def score_mt(b, pm, sh, sa, ml=None, mt=None):
    if not pm:
        return
    mg, tot = sh - sa, sh + sa
    b["mn"] += 1
    b["em"] += abs(pm["m"] - mg)
    b["em0"] += abs(mg)
    b["et"] += abs(pm["t"] - tot)
    b["et0"] += abs(pm["t0"] - tot)
    if ml is not None:
        b["kn"] += 1
        b["ekm"] += abs(-ml - mg)
        b["emm"] += abs(pm["m"] - mg)
        edge, cover = pm["m"] + ml, mg + ml
        if abs(edge) >= THR_SD * pm["sdm"] and cover != 0:
            b["sn"] += 1
            b["sw"] += (edge > 0) == (cover > 0)
    if mt is not None:
        edge, res = pm["t"] - mt, tot - mt
        if abs(edge) >= THR_SD * pm["sdt"] and res != 0:
            b["on"] += 1
            b["ow"] += (edge > 0) == (res > 0)


def score_into(b, p, res):
    if p["d"] == 0 and res == "d":      # tie in a two-outcome league (rare): not scored
        return
    pick = max(p, key=p.get)
    b["n"] += 1
    b["hit"] += pick == res
    b["ll"] += -math.log(max(p[res], 1e-6))
    b["br"] += sum((p[k] - (1.0 if k == res else 0.0)) ** 2 for k in ("h", "d", "a"))
    b["home"] += res == "h"
    if p[pick] >= CONF:
        b["cn"] += 1
        b["ch"] += pick == res


def merge(bs):
    t = new_bt()
    for b in bs:
        for k in t:
            t[k] += b.get(k, 0)
    return t


def mt_lines(name, b):
    L = []
    if b["mn"]:
        L.append(f"{name} margin: avg miss {b['em'] / b['mn']:.2f} pts (guessing a tie: {b['em0'] / b['mn']:.2f}); "
                 f"total: avg miss {b['et'] / b['mn']:.2f} (league-average guess {b['et0'] / b['mn']:.2f}), n={b['mn']}")
    if b["kn"]:
        L.append(f"  vs sportsbook spread on {b['kn']} games: model miss {b['emm'] / b['kn']:.2f}, line miss {b['ekm'] / b['kn']:.2f}")
    if b["sn"]:
        L.append(f"  spread picks where model disagrees with line: {b['sw']}/{b['sn']} = {100 * b['sw'] / b['sn']:.0f}% (need ~52.4% to beat -110)")
    if b["on"]:
        L.append(f"  total picks (over/under): {b['ow']}/{b['on']} = {100 * b['ow'] / b['on']:.0f}%")
    return L


def line(name, b):
    if not b["n"]:
        return f"{name}: no games yet"
    s = (f"{name}: {b['n']} games, hit {100 * b['hit'] / b['n']:.1f}% "
         f"(always-home {100 * b['home'] / b['n']:.1f}%), logloss {b['ll'] / b['n']:.3f}")
    if b["cn"]:
        s += f", {CONF * 100:.0f}%+ picks {100 * b['ch'] / b['cn']:.0f}% (n={b['cn']})"
    return s


def pm_lines(preds):
    rows = [p for p in preds if p.get("res") in ("h", "a") and p.get("pm")]
    if not rows:
        n = sum(1 for p in preds if p.get("pm"))
        return [f"Vs Polymarket prices: {n} picks have a Polymarket price logged, none settled yet."]
    ll = lambda q, y: -(y * math.log(min(max(q, 1e-6), 1 - 1e-6)) + (1 - y) * math.log(1 - min(max(q, 1e-6), 1 - 1e-6)))
    m = k = bl = 0.0
    bets = wins = 0
    ret = cost = 0.0
    for p in rows:
        y = 1.0 if p["res"] == "h" else 0.0
        q = p["p"]["h"]
        pm = p["pm"]["ph"]
        m += ll(q, y)
        k += ll(pm, y)
        bl += ll((q + pm) / 2, y)
        for side, ask, pr in (("h", p["pm"]["ah"], q), ("a", p["pm"]["aa"], 1 - q)):
            allin = ask + 0.05 * ask * (1 - ask)
            if pr - allin >= 0.03:
                bets += 1
                win = p["res"] == side
                wins += win
                cost += allin
                ret += (1.0 if win else 0.0) - allin
    n = len(rows)
    L = [f"Vs Polymarket prices on {n} settled games: logloss model {m / n:.3f}, Polymarket {k / n:.3f}, 50/50 blend {bl / n:.3f} (lower is better)"]
    if bets:
        L.append(f"  If you bought whenever the model beat the Polymarket ask by 3+ pts after fees: {bets} bets, {wins} won, return {100 * ret / cost:+.0f}% on cost")
    return L


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def spread_lines(preds, edge_min=0.03):
    """What the model's spread picks would have done against Polymarket's own spread prices (live games only)."""
    bets = wins = 0
    cost = ret = be = 0.0
    n_games = 0
    for p in preds:
        pm, mt = p.get("pm"), p.get("mt")
        if not (pm and pm.get("sp") and mt and "sh" in p):
            continue
        n_games += 1
        mg = p["sh"] - p["sa"]
        best = None
        for q in pm["sp"]:
            m = mt["m"] if q["s"] == "h" else -mt["m"]
            prob = phi((m + q["ln"]) / max(mt["sdm"], 1e-6))
            allin = q["ask"] + 0.05 * q["ask"] * (1 - q["ask"])
            e = prob - allin
            if e >= edge_min and (best is None or e > best[0]):
                best = (e, q, allin)
        if best:
            _, q, allin = best
            cov = (mg if q["s"] == "h" else -mg) + q["ln"]
            if cov == 0:
                continue
            bets += 1
            wins += cov > 0
            cost += allin
            be += allin
            ret += (1.0 if cov > 0 else 0.0) - allin
    if not bets:
        return [f"Model vs Polymarket spreads: {n_games} settled games with spread prices, no bets cleared the {edge_min * 100:.0f}-pt edge bar yet."]
    return [f"Model vs Polymarket spreads (best spread per game, 3+ pt edge after fee): {wins}/{bets} covered = {100 * wins / bets:.1f}%, "
            f"break-even {100 * be / bets:.1f}%, return {100 * ret / cost:+.0f}% on cost"]


def report(st, preds):
    live = {}
    mk_m = mk_k = 0.0
    mk_n = 0
    for p in preds:
        if p.get("res"):
            score_into(live.setdefault(p["lg"], new_bt()), p["p"], p["res"])
            if p.get("mt") and "sh" in p:
                score_mt(live[p["lg"]], p["mt"], p["sh"], p["sa"], p.get("ml"), p.get("tot"))
            if p.get("mkt") is not None and LEAGUES[p["lg"]][3] == "two":
                y = 1.0 if p["res"] == "h" else 0.0
                for q, tag in ((p["p"]["h"], "m"), (p["mkt"], "k")):
                    q = min(max(q, 1e-6), 1 - 1e-6)
                    v = -(y * math.log(q) + (1 - y) * math.log(1 - q))
                    if tag == "m":
                        mk_m += v
                    else:
                        mk_k += v
                mk_n += 1
    bt = {lg: v for lg, v in st.get("bt", {}).items()}
    L = ["Elo model scorecard", line("LIVE (frozen pre-game picks)", merge(live.values())),
         line("BACKTEST (walk-forward)", merge(bt.values()))]
    if mk_n:
        L.append(f"Vs sportsbook odds on {mk_n} live games: model logloss {mk_m / mk_n:.3f}, market {mk_k / mk_n:.3f} (lower is better)")
    L += pm_lines(preds) + spread_lines(preds)
    L += mt_lines("LIVE", merge(live.values())) + mt_lines("BACKTEST", merge(bt.values()))
    pend = sum(1 for p in preds if not p.get("res"))
    L.append(f"Picks waiting for results: {pend}")
    L.append("By league (backtest hit%, live hit%):")
    for lg in LEAGUES:
        b, v = bt.get(lg), live.get(lg)
        if b and b["n"]:
            lv = f"{100 * v['hit'] / v['n']:.0f}% n={v['n']}" if v and v["n"] else "-"
            L.append(f"- {lg}: {100 * b['hit'] / b['n']:.0f}% n={b['n']} | live {lv}")
    return "\n".join(L)


# ------------------------------------------------------------------ state
def load(path, default):
    try:
        return json.load(open(path))
    except Exception:
        return default


def save(path, obj):
    tmp = path + ".tmp"
    json.dump(obj, open(tmp, "w"), separators=(",", ":"))
    os.replace(tmp, path)


def run(a, now=None):
    os.makedirs(a.data, exist_ok=True)
    sp, pp = os.path.join(a.data, "ratings.json"), os.path.join(a.data, "preds.json")
    st = load(sp, {"rt": {}, "bf": {}, "seen": {}, "bt": {}, "last_report": 0})
    preds = load(pp, [])
    now = now or datetime.now(timezone.utc)
    by_id = {(p["lg"], p["id"]): p for p in preds}
    t_end = time.time() + a.budget
    leagues = [x for x in a.leagues.split(",") if x in LEAGUES]
    pmq = []
    try:
        import polymarket_scanner as P
        pmq = P.parse_events(P.fetch_window(["nba", "nfl", "nhl", "mlb", "ncaa-basketball", "ncaab", "ncaaf", "wnba", "games"], 3, LEAD_HOURS + 12))
    except Exception as e:
        print("polymarket fetch failed:", str(e)[:100])
    bf_start = (now - timedelta(days=BACKFILL_DAYS)).replace(hour=0, minute=0, second=0, microsecond=0)
    warm_end = bf_start + timedelta(days=WARMUP_DAYS)

    for lg in leagues:
        path = LEAGUES[lg][0]
        rt, seen = st["rt"], st["seen"].setdefault(lg, {})
        # ---- backfill, chunk by chunk (resumable)
        cur = datetime.fromisoformat(st["bf"].get(lg, bf_start.isoformat()))
        while cur < now - timedelta(days=7) and time.time() < t_end:
            end = min(cur + timedelta(days=CHUNK_DAYS - 1), now)
            evs = fetch_events(path, cur, end)
            if evs is None:
                break
            games = sorted((g for g in (parse_event(e) for e in evs) if g and g["done"]), key=lambda g: g["t"])
            for g in games:
                if g["id"] in seen:
                    continue
                if g["t"] >= warm_end:
                    bb = st["bt"].setdefault(lg, new_bt())
                    score_into(bb, predict(rt, lg, g), outcome(g))
                    score_mt(bb, predict_mt(st, lg, g), g["sh"], g["sa"], g["ml"], g["mt"])
                update(rt, lg, g, st.setdefault("cal", {}).setdefault(lg, dict(CAL0)))
                seen[g["id"]] = g["t"].isoformat()
            cur = end + timedelta(days=1)
            st["bf"][lg] = cur.isoformat()
            save(sp, st)
        if cur < now - timedelta(days=7):
            print(f"{lg}: backfill in progress ({cur:%Y-%m-%d})")
            continue
        # ---- live window
        evs = fetch_events(path, now - timedelta(days=8), now + timedelta(days=2))
        if evs is None:
            continue
        games = [g for g in (parse_event(e) for e in evs) if g]
        for g in sorted((g for g in games if g["done"]), key=lambda g: g["t"]):
            if g["id"] in seen:
                continue
            p = by_id.get((lg, g["id"]))
            if p and not p.get("res"):
                p["res"] = outcome(g)
                p["score"] = f"{int(g['sh'])}-{int(g['sa'])}"
                p["sh"], p["sa"] = g["sh"], g["sa"]
            update(rt, lg, g, st.setdefault("cal", {}).setdefault(lg, dict(CAL0)))
            seen[g["id"]] = g["t"].isoformat()
        new = 0
        for g in games:
            if g["pre"] and not g["done"] and g["t"] > now and g["t"] - now <= timedelta(hours=LEAD_HOURS) \
                    and (lg, g["id"]) not in by_id:
                row = {"id": g["id"], "lg": lg, "start": g["t"].isoformat(), "logged": now.isoformat(),
                       "home": g["hn"], "away": g["an"],
                       "p": {k: round(v, 4) for k, v in predict(rt, lg, g).items()}, "mkt": g["mkt"],
                       "mt": predict_mt(st, lg, g), "ml": g["ml"], "tot": g["mt"],
                       "pm": pm_lookup(pmq, g["hn"], g["an"], g["t"]) if LEAGUES[lg][3] == "two" else None}
                preds.append(row)
                by_id[(lg, g["id"])] = row
                new += 1
        # prune old seen ids (keep 40 days) to keep the state small
        cut = (now - timedelta(days=40)).isoformat()
        st["seen"][lg] = {k: v for k, v in seen.items() if v >= cut}
        print(f"{lg}: {len(games)} games in window, {new} new picks logged")
        save(sp, st)
        save(pp, preds)
    save(sp, st)
    save(pp, preds)
    return st, preds


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--leagues", default=",".join(LEAGUES))
    ap.add_argument("--budget", type=int, default=900, help="seconds of backfill per run")
    ap.add_argument("--report-now", action="store_true")
    ap.add_argument("--no-alert", action="store_true")
    a = ap.parse_args(argv)
    st, preds = run(a)
    txt = report(st, preds)
    print(txt)
    done_bf = all(l in st["bf"] and datetime.fromisoformat(st["bf"][l]) >= datetime.now(timezone.utc) - timedelta(days=8)
                  for l in a.leagues.split(",") if l in LEAGUES)
    due = datetime.now(timezone.utc).hour >= 15 and time.time() - st.get("last_report", 0) > 20 * 3600 and done_bf
    if (a.report_now or due) and not a.no_alert:
        try:
            import pm_watch as W
            topic, tgt, tgc = os.environ.get("NTFY_TOPIC", "").strip(), os.environ.get("TG_TOKEN", "").strip(), os.environ.get("TG_CHAT", "").strip()
            if topic:
                W.ntfy(topic, "Elo model scorecard", txt, "default")
            if tgt and tgc:
                W.telegram(tgt, tgc, "Elo model scorecard\n" + txt)
            st["last_report"] = time.time()
            save(os.path.join(a.data, "ratings.json"), st)
        except Exception as e:
            print("report alert failed:", str(e)[:150])


if __name__ == "__main__":
    main()
