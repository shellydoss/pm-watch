#!/usr/bin/env python3
"""Weekly leaderboard: every signal judged on logged results only, against Polymarket's break-even.
Signals: scanner BET alerts, scanner LEANs, Elo moneyline picks, Elo spread picks, each capper, your own bets."""
import argparse, json, math, os, time
from datetime import datetime, timezone
import polymarket_model as M
import model_log as ML

RATE = M.SPORTS_TAKER_RATE
UNIT = float(os.environ.get('PM_UNIT', '5'))


def jl(p, d):
    try:
        return json.load(open(p))
    except Exception:
        return d


def bet_row(entry_ask, payout, close_mid=None):
    allin = M.buy_cost(entry_ask, RATE)
    return {"r": (payout - allin) / allin, "win": 1 if payout else 0, "be": allin,
            "clv": None if close_mid is None else 100 * (close_mid - entry_ask)}


def from_entries(es, kind=None):
    out = []
    for e in es:
        if kind and e.get("kind") != kind:
            continue
        if e.get("payout") is not None and e.get("entry_ask"):
            out.append(bet_row(e["entry_ask"], e["payout"], e.get("close_mid")))
    return out


def elo_signals(preds, edge_min=0.03):
    ml, sp = [], []
    for p in preds:
        pm = p.get("pm")
        if not pm or p.get("res") not in ("h", "a"):
            continue
        q = p["p"]["h"]
        for side, ask, pr in (("h", pm["ah"], q), ("a", pm["aa"], 1 - q)):
            allin = M.buy_cost(ask, RATE)
            if pr - allin >= edge_min:
                ml.append(bet_row(ask, 1.0 if p["res"] == side else 0.0))
        mt = p.get("mt")
        if mt and pm.get("sp") and "sh" in p:
            mg, best = p["sh"] - p["sa"], None
            for s in pm["sp"]:
                m = mt["m"] if s["s"] == "h" else -mt["m"]
                e = ML.phi((m + s["ln"]) / max(mt["sdm"], 1e-6)) - M.buy_cost(s["ask"], RATE)
                if e >= edge_min and (best is None or e > best[0]):
                    best = (e, s)
            if best:
                s = best[1]
                cov = (mg if s["s"] == "h" else -mg) + s["ln"]
                if cov != 0:
                    sp.append(bet_row(s["ask"], 1.0 if cov > 0 else 0.0))
    return ml, sp


def verdict(rows):
    n = len(rows)
    if n < 30:
        return f"collecting data ({n}/30 settled)"
    rs = [x["r"] for x in rows]
    mean = sum(rs) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in rs) / (n - 1)) or 1e-9
    z = mean / (sd / math.sqrt(n))
    clv = [x["clv"] for x in rows if x["clv"] is not None]
    cm = sum(clv) / len(clv) if clv else None
    if z >= 1.28 and (cm is None or cm >= 1.5):
        return "READY to act on"
    if z <= -1.28 and n >= 100:
        return "STOP, losing"
    return "keep watching"


def line(name, rows):
    n = len(rows)
    if not n:
        return f"- {name}: none settled yet"
    wins = sum(x["win"] for x in rows)
    be = 100 * sum(x["be"] for x in rows) / n
    ret = 100 * sum(x["r"] for x in rows) / n
    clv = [x["clv"] for x in rows if x["clv"] is not None]
    flat = sum(x["r"] for x in rows)
    fs = f"{'+' if flat >= 0 else '-'}{abs(flat):.2f}u (${flat * UNIT:+,.2f})"
    s = f"- {name}: {n} settled, won {wins} ({100 * wins / n:.0f}% vs {be:.0f}% break-even), return {ret:+.0f}%, flat 1u each: {fs}"
    if clv:
        s += f", closing-line move {sum(clv) / len(clv):+.1f} pts"
    return s + f" -> {verdict(rows)}"


def build(data):
    auto = jl(f"{data}/auto_log.json", [])
    caps = jl(f"{data}/capper_picks.json", [])
    mine = jl(f"{data}/my_bets.json", [])
    preds = jl(f"{data}/preds.json", [])
    ml, sp = elo_signals(preds)
    L = ["Weekly signal leaderboard (logged results only; break-even includes Polymarket's fee)",
         line("Alerts sent to you (best side + best total per game)",
              from_entries([dict(e, entry_ask=e["sent_ask"]) for e in auto if e.get("sent_ask")])),
         line("Every BET logged, sent or not", from_entries(auto, "BET")),
         line("Every LEAN logged", from_entries(auto, "LEAN")),
         line("Elo moneyline vs Polymarket", ml),
         line("Elo spread vs Polymarket", sp)]
    for c in sorted({p.get("capper", "?") for p in caps}):
        L.append(line(f"Capper {c}", from_entries([p for p in caps if p.get("capper") == c])))
    L.append(line("Your own bets", from_entries(mine)))
    L.append("READY = results clearly beat break-even; STOP = clearly losing; otherwise keep collecting. Small samples are mostly luck.")
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    ap.add_argument("--now", action="store_true")
    a = ap.parse_args()
    txt = build(a.data)
    print(txt)
    sp = f"{a.data}/leaderboard_state.json"
    st = jl(sp, {"last": 0})
    nw = datetime.now(timezone.utc)
    due = nw.weekday() == 6 and nw.hour >= 15 and time.time() - st["last"] > 5 * 86400
    if a.now or due:
        try:
            import pm_watch as W
            topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))
            if topic:
                W.ntfy(topic, "Weekly leaderboard", txt, "default")
            if tt and tc:
                W.telegram(tt, tc, txt)
            st["last"] = time.time()
            json.dump(st, open(sp, "w"))
        except Exception as e:
            print("alert failed:", str(e)[:100])


if __name__ == "__main__":
    main()
