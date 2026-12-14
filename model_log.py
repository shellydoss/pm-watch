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
                "sh": sh, "sa": sa, "mkt": market_prob(c)}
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


def regress(team, t):
    if team.get("last") and (t.timestamp() - team["last"]) > 150 * 86400:
        team["r"] = team["r"] * 2 / 3 + 1500 / 3
    team["last"] = t.timestamp()


def update(rt, lg, ev):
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
    delta = K * mult * (S - E)
    th["r"] += delta
    ta["r"] -= delta


def outcome(ev):
    return "h" if ev["sh"] > ev["sa"] else ("a" if ev["sh"] < ev["sa"] else "d")


# ------------------------------------------------------------------ scoring
def new_bt():
    return {"n": 0, "hit": 0, "ll": 0.0, "br": 0.0, "home": 0, "cn": 0, "ch": 0}


def score_into(b, p, res):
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


def line(name, b):
    if not b["n"]:
        return f"{name}: no games yet"
    s = (f"{name}: {b['n']} games, hit {100 * b['hit'] / b['n']:.1f}% "
         f"(always-home {100 * b['home'] / b['n']:.1f}%), logloss {b['ll'] / b['n']:.3f}")
    if b["cn"]:
        s += f", {CONF * 100:.0f}%+ picks {100 * b['ch'] / b['cn']:.0f}% (n={b['cn']})"
    return s


def report(st, preds):
    live = {}
    mk_m = mk_k = 0.0
    mk_n = 0
    for p in preds:
        if p.get("res"):
            score_into(live.setdefault(p["lg"], new_bt()), p["p"], p["res"])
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
                    score_into(st["bt"].setdefault(lg, new_bt()), predict(rt, lg, g), outcome(g))
                update(rt, lg, g)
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
            update(rt, lg, g)
            seen[g["id"]] = g["t"].isoformat()
        new = 0
        for g in games:
            if g["pre"] and not g["done"] and g["t"] > now and g["t"] - now <= timedelta(hours=LEAD_HOURS) \
                    and (lg, g["id"]) not in by_id:
                row = {"id": g["id"], "lg": lg, "start": g["t"].isoformat(), "logged": now.isoformat(),
                       "home": g["hn"], "away": g["an"],
                       "p": {k: round(v, 4) for k, v in predict(rt, lg, g).items()}, "mkt": g["mkt"]}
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
