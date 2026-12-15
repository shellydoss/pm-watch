#!/usr/bin/env python3
"""Track bets you actually placed: entry price vs closing price (CLV) and final result.
Reads/writes data/my_bets.json. Free: uses only Polymarket's public APIs."""
import argparse, json, os, sys, time
from datetime import datetime, timedelta, timezone
import polymarket_scanner as P
import polymarket_model as M

RATE = M.SPORTS_TAKER_RATE
HISTORY = "https://data-api.polymarket.com/v2/prices-history"
NEED_N, NEED_MOVE = 30, 1.5      # the test: this many settled picks averaging at least this many cents of price move
UNIT = float(os.environ.get('PM_UNIT', '5'))      # dollars per 1u


def du(d):
    """'$12.50 (2.5u)' with sign."""
    return f"{'+' if d >= 0 else '-'}${abs(d):,.2f} ({'+' if d >= 0 else '-'}{abs(d) / UNIT:.2f}u)"


def stake_du(x):
    return f"${x:,.2f} ({x / UNIT:.2f}u)"


def load(p):
    return json.load(open(p))


def find_token(b, events):
    for q in P.parse_events(events):
        if b["event"].lower() not in q.event.lower():
            continue
        if q.mtype != b["mtype"]:
            continue
        if b["mtype"] == "ml" and b["team"].lower() not in (q.team or q.side or "").lower():
            continue
        if b["mtype"] == "spread":
            # Polymarket only lists half-point spreads: a whole-number pick is priced at the next-harder half point (conservative)
            tgt = b["line"] - 0.5 if float(b["line"]).is_integer() else b["line"]
            if b["team"].lower() not in (q.team or "").lower() or abs((q.line or 0) - tgt) > 1e-6:
                continue
        if b["mtype"] == "total" and (q.ou != b["ou"] or abs((q.line or 0) - b["line"]) > 1e-6):
            continue
        return q
    return None


def settled_payout(b):
    """1.0 / 0.0 once Polymarket has resolved the market, else None. Looked up by token: works for moneylines, spreads and totals."""
    try:
        for m in P.http_json(f"{P.GAMMA}/markets?clob_token_ids={b['token']}&closed=true") or []:
            ids = m.get("clobTokenIds")
            ids = json.loads(ids) if isinstance(ids, str) else (ids or [])
            if b["token"] in ids:
                px = m.get("outcomePrices")
                px = json.loads(px) if isinstance(px, str) else (px or [])
                v = float(px[ids.index(b["token"])])
                if m.get("closed") and v in (0.0, 1.0):
                    return v
    except Exception as e:
        print("  settle lookup failed:", str(e)[:100])
    return None


def closing_price(token, start):
    """Last Polymarket price before the game started, from price history (exact even if no scan was running)."""
    s = int(start.timestamp())
    try:
        h = P.http_json(f"{HISTORY}?token_id={token}&start={s - 3 * 3600}&end={s}&bucket_seconds=60").get("data") or []
    except Exception as e:
        print("  price history failed:", str(e)[:100])
        return None
    h = [x for x in h if x["timestamp"] <= s and 0 < x["price"] < 1]      # exact 0 or 1 is the settlement marker, not a price
    return max(h, key=lambda x: x["timestamp"]) if h else None


def summary(bets):
    L = ["Tracked bets"]
    won = lost = pend = 0.0
    nst = 0
    for b in bets:
        allin = M.buy_cost(b["entry_ask"], RATE)
        s = f"- {b['label']}: bought {b['entry_ask']:.3f} (all-in {allin:.3f})"
        if b.get("stake"):
            s += f", stake {stake_du(b['stake'])}"
        if b.get("close_mid") is not None:
            s += f", close {b['close_mid']:.3f} ({100 * (b['close_mid'] - b['entry_ask']):+.1f} pts)"
        if b.get("payout") is not None:
            pnl = b["payout"] - allin
            s += f", {'WON' if b['payout'] else 'LOST'} {100 * pnl / allin:+.0f}% on cost"
            if b.get("stake"):
                d = b["stake"] * pnl / allin
                s += f" = {du(d)}"
                won += max(d, 0)
                lost += max(-d, 0)
                nst += 1
        else:
            s += ", pending"
            pend += b.get("stake") or 0
        L.append(s)
    if nst or pend:
        net = won - lost
        L.append(f"TOTAL: won {stake_du(won)}, lost {stake_du(lost)}, net {du(net)} on {nst} settled bets; {stake_du(pend)} still pending")
    else:
        L.append("TOTAL: add each bet's stake to see dollar totals")
    return "\n".join(L)


def auto_summary(entries):
    """Hit-rate / closing-line stats for every BET and LEAN the scanner has logged."""
    L = ["Auto-logged alerts (every BET and LEAN, bought at the ask when first seen)"]
    for kind in ("SENT", "BET", "LEAN"):
        es = ([dict(e, entry_ask=e["sent_ask"], all_in=M.buy_cost(e["sent_ask"], RATE)) for e in entries if e.get("sent_ask")]
              if kind == "SENT" else [e for e in entries if e["kind"] == kind])
        if not es:
            L.append(f"- {kind}: none yet")
            continue
        clv = [100 * (e["close_mid"] - e["entry_ask"]) for e in es if e.get("close_mid") is not None]
        st = [e for e in es if e.get("payout") is not None]
        s = f"- {kind}: {len(es)} logged, {len(st)} settled"
        if clv:
            s += f", avg closing-line move {sum(clv) / len(clv):+.1f} pts ({sum(1 for c in clv if c > 0)}/{len(clv)} moved your way)"
        if st:
            cost = sum(e["all_in"] for e in st)
            pnl = sum(e["payout"] - e["all_in"] for e in st)
            flat = sum((e["payout"] - e["all_in"]) / e["all_in"] for e in st)
            s += f", won {sum(1 for e in st if e['payout'])}/{len(st)}, return {100 * pnl / cost:+.0f}% on cost, flat 1u each: {du(flat * UNIT)}"
        L.append(s)
    return "\n".join(L)


def capper_summary(picks):
    """Per-capper results if every pick had been bought on Polymarket at the ask when logged."""
    by = {}
    for p in picks:
        by.setdefault(p.get("capper", "?"), []).append(p)
    L = ["Cappers, if tailed on Polymarket (price when logged, fee included)"]
    for c, ps in sorted(by.items()):
        st = [p for p in ps if p.get("payout") is not None]
        clv = [100 * (p["close_mid"] - p["entry_ask"]) for p in ps if p.get("close_mid") is not None and p.get("entry_ask")]
        s = f"- {c}: {len(ps)} picks, {len(st)} settled"
        if st:
            cost = sum(M.buy_cost(p["entry_ask"], RATE) for p in st)
            pnl = sum(p["payout"] - M.buy_cost(p["entry_ask"], RATE) for p in st)
            wins = sum(1 for p in st if p["payout"])
            be = 100 * cost / len(st)
            flat = sum((p["payout"] - M.buy_cost(p["entry_ask"], RATE)) / M.buy_cost(p["entry_ask"], RATE) for p in st)
            s += f", won {wins}/{len(st)} ({100 * wins / len(st):.0f}% vs {be:.0f}% break-even), return {100 * pnl / cost:+.0f}% on cost, flat 1u each: {du(flat * UNIT)}"
        if clv:
            s += f", avg closing-line move {sum(clv) / len(clv):+.1f} pts"
        L.append(s)
    return "\n".join(L)


def limit_filled(e, start):
    """Would a fee-free limit order at the bid have filled before the game? Counted only if the price traded below it."""
    try:
        s0, s1 = int(datetime.fromisoformat(e["sent_t"]).timestamp()), int(start.timestamp())
        h = P.http_json(f"{HISTORY}?token_id={e['token']}&start={s0}&end={s1}&bucket_seconds=60").get("data") or []
        px = [x["price"] for x in h if 0 < x["price"] < 1 and x["timestamp"] <= s1]
        return min(px) < e["sent_bid"] if px else None
    except Exception as x:
        print("  limit check failed:", str(x)[:80])
        return None


def harder_close(e):
    """Thin markets (props, halves, soccer lines): judge the pick on whichever site's closing price is worse for it."""
    c = [e[k] for k in ("close_mid", "kalshi_close") if e.get(k) is not None]
    return dict(e, close_mid=min(c) if len(c) == 2 else None)


def test_groups(auto, picks, kal=()):
    """Everything on trial: the alerts actually sent, and each capper."""
    g = {"Model alerts": [dict(e, entry_ask=e["sent_ask"]) for e in auto if e.get("sent_ask")], "Kalshi lag picks": [e for e in kal if e.get("group") != "new"],
         "Kalshi new markets": [harder_close(e) for e in kal if e.get("group") == "new"]}
    for p in picks:
        g.setdefault(f"Capper {p.get('capper', '?')}", []).append(p)
    return g


def grade(es):
    """-> dict: n settled picks with a closing price, avg move in cents, dollars at flat 1u, status."""
    st = [e for e in es if e.get("payout") is not None and e.get("entry_ask")]
    ok = [e for e in st if e.get("close_mid") is not None]
    n = len(ok)
    mv = sum(100 * (e["close_mid"] - e["entry_ask"]) for e in ok) / n if n else None
    usd = UNIT * sum((e["payout"] - M.buy_cost(e["entry_ask"], RATE)) / M.buy_cost(e["entry_ask"], RATE) for e in st)
    pin = [100 * (e["pin_close"] - M.buy_cost(e["entry_ask"], RATE)) for e in es if e.get("pin_close") is not None and e.get("entry_ask")]
    pe = sum(pin) / len(pin) if pin else None
    bad_pin = len(pin) >= 20 and pe <= 0          # must also beat Pinnacle's closing price after the fee
    status = "COLLECTING" if n < NEED_N else "FAIL" if mv < NEED_MOVE or bad_pin else "PASS2" if n >= 100 and usd > 0 else "PASS"
    return {"n": n, "move": mv, "usd": usd, "won": sum(1 for e in st if e["payout"]), "settled": len(st), "status": status,
            "pin_n": len(pin), "pin": pe}


WORDS = {"COLLECTING": "still testing, bet $0", "FAIL": "FAILED the test, don't bet", "PASS": "PASSED, bet 1% of bankroll per pick",
         "PASS2": "PASSED with 100+, bet 2% of bankroll per pick"}


def scorecard(auto, picks, kal=()):
    L = [f"SCORECARD (needs {NEED_N} settled picks averaging +{NEED_MOVE:g}c or better)"]
    for name, es in test_groups(auto, picks, kal).items():
        g = grade(es)
        s = f"- {name}: {g['n']}/{NEED_N}"
        if g["n"]:
            s += f", avg {g['move']:+.1f}c"
        if g["settled"]:
            s += f", record {g['won']}-{g['settled'] - g['won']}, {du(g['usd'])} at 1u each"
        if g["settled"] > g["n"]:
            s += f" ({g['settled'] - g['n']} had no game-time price)"
        if g["pin_n"]:
            s += f", vs Pinnacle close after fee {g['pin']:+.1f}c ({g['pin_n']})"
        kc = [100 * (e["kalshi_close"] - M.buy_cost(e["entry_ask"], RATE)) for e in es if e.get("kalshi_close") is not None]
        if kc:
            s += f", vs Kalshi close after fee {sum(kc) / len(kc):+.1f}c ({len(kc)})"
        L.append(s + f" -> {WORDS[g['status']]}")
        lim = [e for e in es if e.get("limit_fill") is not None and e.get("close_mid") is not None]
        if lim:
            f = [e for e in lim if e["limit_fill"]]
            L.append(f"  Limit-order version (no fee): {len(f)}/{len(lim)} filled" +
                     (f", avg {sum(100 * (e['close_mid'] - e['sent_bid']) for e in f) / len(f):+.1f}c" if f else ""))
    return "\n".join(L)


def fav_line(es, what="big college favorites (90-97c)"):
    """Paper tests judged on profit per share after fees, not on price moves. Needs 300, and a result at least 2 standard errors above zero."""
    st = [e["payout"] - M.buy_cost(e["entry_ask"], RATE) for e in es if e.get("payout") is not None]
    n, need = len(st), 300
    if not es:
        return f"Paper test, {what}: nothing logged yet"
    s = f"Paper test, {what}: {n}/{need}"
    if n:
        m = sum(st) / n
        s += f", won {sum(x > 0 for x in st)}-{sum(x <= 0 for x in st)}, {100 * m:+.1f}c a share after fees"
        if n >= need:
            se = (sum((x - m) ** 2 for x in st) / (n - 1) / n) ** .5
            s += " -> PASSED" if m > 2 * se else " -> FAILED, don't bet"
            return s
    return s + " -> still testing, bet $0"


def scorecard_from(data):
    def jl(f):
        try:
            return json.load(open(os.path.join(data, f)))
        except Exception:
            return []
    return scorecard(jl("auto_log.json"), jl("capper_picks.json"), jl("kalshi_test.json")) + "\n" + fav_line(jl("fav_test.json")) + "\n" + fav_line(jl("unders_test.json"), "player unders")


def verdict_changes(auto, picks, state, kal=()):
    """Messages for anything that just passed or failed. Re-judged every 10 settled picks so it can't flip-flop daily."""
    out = []
    for name, es in test_groups(auto, picks, kal).items():
        g, old = grade(es), state.get(name, {"n": 0, "status": "COLLECTING"})
        if g["status"] == "COLLECTING" or (old["n"] and g["n"] < old["n"] + 10):
            continue
        if g["status"] != old["status"]:
            out.append(f"{name}: {WORDS[g['status']]}. Average {g['move']:+.1f}c over {g['n']} picks, {du(g['usd'])} at 1u each.")
        state[name] = {"n": g["n"], "status": g["status"]}
    return out


def update(bets, tags, now, need_find, events=None):
    changed, newly = False, []
    for b in bets:
        if b.get("payout") is not None and (b.get("close_final") or not b.get("token")):
            continue
        if b.get("payout") is not None:      # settled before the exact closing price was saved: fill it in
            start = datetime.fromisoformat(b["start"]) if b.get("start") else None
            c = closing_price(b["token"], start) if start and now < start + timedelta(days=6) else None
            if c:
                b.update(close_mid=round(c["price"], 4), close_t=datetime.fromtimestamp(c["timestamp"], timezone.utc).isoformat())
            b["close_final"] = changed = True
            continue
        if not b.get("token"):
            if not need_find:
                continue
            if events is None:
                events = P.fetch_window([t for t in tags.split(",") if t], 6, 72)
            q = find_token(b, events)
            if not q:
                print(f"{b['id']}: market not found yet")
                continue
            b.update(token=q.token, slug=q.slug, start=q.start.isoformat() if q.start else None)
            if b.get("entry_ask") is None:      # capper pick: price it at the Polymarket ask the first time we can see the market
                try:
                    asks = P.book(q.token)[1]
                    b["entry_ask"] = asks[0][0] if asks else q.ask
                except Exception:
                    b["entry_ask"] = q.ask
                b["entry_t"] = now.isoformat()
            changed = True
        start = datetime.fromisoformat(b["start"]) if b.get("start") else None
        if start and now < start:
            if start - now <= timedelta(minutes=75):      # near tip-off: keep recording the latest price (= closing line)
                try:
                    bids, asks = P.book(b["token"])
                    if bids and asks:
                        b["close_mid"] = round((bids[0][0] + asks[0][0]) / 2, 4)
                        b["close_t"] = now.isoformat()
                        changed = True
                except Exception as e:
                    print("  book failed:", str(e)[:100])
        elif start and now > start + timedelta(minutes=5):
            if not b.get("close_final") and now < start + timedelta(days=6):      # 1-minute history is kept about 7 days
                c = closing_price(b["token"], start)
                if c:
                    b.update(close_mid=round(c["price"], 4), close_t=datetime.fromtimestamp(c["timestamp"], timezone.utc).isoformat(), close_final=True)
                    if b.get("kt") and b.get("kalshi_close") is None:
                        import kalshi
                        kc = kalshi.closing(b["kt"], b.get("kflip"), start)
                        if kc is not None:
                            b["kalshi_close"] = round(kc, 4)
                    if b.get("sent_bid") and b.get("sent_t"):
                        b["limit_fill"] = limit_filled(b, start)
                    changed = True
            if now > start + timedelta(hours=2):
                v = settled_payout(b)
                if v is not None:
                    b["payout"] = v
                    newly.append(b)
                    changed = True
    return changed, newly, events


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="data/my_bets.json")
    ap.add_argument("--auto", default="data/auto_log.json")
    ap.add_argument("--cappers", default="data/capper_picks.json")
    ap.add_argument("--tags", default="nba,nfl,ncaa-basketball,nhl,mlb,mls,soccer,ufc,mma,games,ncaab,ncaaf,cbb,cfb,college-basketball,college-football")
    ap.add_argument("--no-alert", action="store_true")
    a = ap.parse_args(argv)
    now = datetime.now(timezone.utc)
    bets = load(a.file)
    ch, newly, _ = update(bets, a.tags, now, True)
    if ch:
        json.dump(bets, open(a.file, "w"), indent=1)
    txt = summary(bets)
    print(txt)
    auto, cp = [], []
    if os.path.exists(a.auto):
        auto = load(a.auto)
        ch2, new2, _ = update(auto, a.tags, now, False)
        if ch2:
            json.dump(auto, open(a.auto, "w"), indent=1)
        print(auto_summary(auto))
    if os.path.exists(a.cappers):
        cp = load(a.cappers)
        ch3, new3, _ = update(cp, a.tags, now, True)
        if ch3:
            json.dump(cp, open(a.cappers, "w"), indent=1)
        if cp:
            print(capper_summary(cp))
        newly = newly + new3
    for f, what in (("fav_test.json", "big college favorites (90-97c)"), ("unders_test.json", "player unders")):
        fp = os.path.join(os.path.dirname(a.auto) or ".", f)
        if os.path.exists(fp):
            fav = load(fp)
            ch4, _, _ = update(fav, a.tags, now, False)
            if ch4:
                json.dump(fav, open(fp, "w"), indent=1)
            print(fav_line(fav, what))
    kp, kal = os.path.join(os.path.dirname(a.auto) or ".", "kalshi_test.json"), []
    if os.path.exists(kp):
        kal = load(kp)
        ch5, _, _ = update(kal, a.tags, now, False)
        if ch5:
            json.dump(kal, open(kp, "w"), indent=1)
    print(scorecard(auto, cp, kal))
    vp = os.path.join(os.path.dirname(a.auto) or ".", "test_state.json")
    vs = load(vp) if os.path.exists(vp) else {}
    msgs = verdict_changes(auto, cp, vs, kal)
    if vs:
        json.dump(vs, open(vp, "w"), indent=1)
    if msgs and not a.no_alert:
        try:
            import pm_watch as W
            topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))
            if topic:
                W.ntfy(topic, "PM VERDICT", "\n".join(msgs), "high")
            if tt and tc:
                W.telegram(tt, tc, "PM VERDICT\n" + "\n".join(msgs))
        except Exception as e:
            print("verdict alert failed:", type(e).__name__)
    if newly and not a.no_alert:
        try:
            import pm_watch as W
            topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))
            if topic:
                W.ntfy(topic, "Bet result", txt, "default")
            if tt and tc:
                W.telegram(tt, tc, "Bet result\n" + txt)
        except Exception as e:
            print("alert failed:", str(e)[:100])


if __name__ == "__main__":
    main()
