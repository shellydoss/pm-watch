#!/usr/bin/env python3
"""Track bets you actually placed: entry price vs closing price (CLV) and final result.
Reads/writes data/my_bets.json. Free: uses only Polymarket's public APIs."""
import argparse, json, os, sys, time
from datetime import datetime, timedelta, timezone
import polymarket_scanner as P
import polymarket_model as M

RATE = M.SPORTS_TAKER_RATE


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
        if b["mtype"] == "spread" and (b["team"].lower() not in (q.team or "").lower() or abs((q.line or 0) - b["line"]) > 1e-6):
            continue
        if b["mtype"] == "total" and (q.ou != b["ou"] or abs((q.line or 0) - b["line"]) > 1e-6):
            continue
        return q
    return None


def settled_payout(b):
    """1.0 / 0.0 once Polymarket has resolved the market, else None."""
    try:
        ev = P.http_json(f"{P.GAMMA}/events?slug={b['slug']}")
        for e in ev or []:
            for m in e.get("markets", []):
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


def summary(bets):
    L = ["Tracked bets"]
    tot = 0.0
    for b in bets:
        allin = M.buy_cost(b["entry_ask"], RATE)
        s = f"- {b['label']}: bought {b['entry_ask']:.3f} (all-in {allin:.3f})"
        if b.get("close_mid") is not None:
            s += f", close {b['close_mid']:.3f} ({100 * (b['close_mid'] - b['entry_ask']):+.1f} pts)"
        if b.get("payout") is not None:
            pnl = b["payout"] - allin
            s += f", {'WON' if b['payout'] else 'LOST'} {100 * pnl / allin:+.0f}% on cost"
            tot += pnl / allin
        else:
            s += ", pending"
        L.append(s)
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="data/my_bets.json")
    ap.add_argument("--tags", default="nba,nfl,nhl,mlb,mls,soccer,ufc,mma,games")
    ap.add_argument("--no-alert", action="store_true")
    a = ap.parse_args(argv)
    bets = load(a.file)
    now = datetime.now(timezone.utc)
    events, changed, newly = None, False, []
    for b in bets:
        if b.get("payout") is not None:
            continue
        if not b.get("token"):
            if events is None:
                events = P.fetch_window([t for t in a.tags.split(",") if t], 3, 72)
            q = find_token(b, events)
            if not q:
                print(f"{b['id']}: market not found yet")
                continue
            b.update(token=q.token, slug=q.slug, start=q.start.isoformat() if q.start else None)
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
        elif start and now > start + timedelta(hours=2):
            v = settled_payout(b)
            if v is not None:
                b["payout"] = v
                newly.append(b)
                changed = True
    if changed:
        json.dump(bets, open(a.file, "w"), indent=1)
    txt = summary(bets)
    print(txt)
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
