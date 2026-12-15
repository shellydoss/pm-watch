#!/usr/bin/env python3
"""Grade X cappers on their PAST posts instead of waiting: read old posts, match each straight pick to the Polymarket share it names,
take the price 1-6 minutes after the post (what a follower could get) and the price at game start. Costs $0.005 per post read.
Usage: capper_history.py handle:posts ..."""
import json, os, sys, time
from datetime import datetime, timedelta, timezone
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import x_watch as X, polymarket_scanner as P
import copy_traders as C


def past_events(tags, a, b):
    """Games on Polymarket that started between a and b, already over."""
    out, seen = [], set()
    fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    d = a
    while d < b:
        e = min(b, d + timedelta(days=1))
        for tag in tags:
            for i in range(12):
                l = C.g(f"{C.G}/events?tag_slug={tag}&limit=50&offset={i*50}&end_date_min={fm(d)}&end_date_max={fm(e)}") or []
                for ev in l if isinstance(l, list) else []:
                    if ev.get("slug") not in seen and " - " not in (ev.get("title") or ""):
                        seen.add(ev["slug"]); out.append(ev)
                if not isinstance(l, list) or len(l) < 50:
                    break
        d = e
    return out


def open_up(ev):
    """Make a finished event readable by the normal parser, which skips closed markets and empty books."""
    pay = {}
    for m in ev.get("markets") or []:
        try:
            pay.update(zip(json.loads(m["clobTokenIds"]), map(float, json.loads(m["outcomePrices"]))))
        except Exception:
            pass
        m.update(closed=False, active=True, acceptingOrders=True, bestBid=0.49, bestAsk=0.51, outcomePrices='["0.5", "0.5"]', liquidity="1000", liquidityNum=1000)
    ev.update(closed=False, active=True)
    return pay


def main(args):
    posts = []
    for a in args:
        h, n = a.split(":"); n = int(n)
        uid, c = X.api(f"/users/by/username/{h}")["data"]["id"], None
        while n > 0:
            k = {"max_results": max(5, min(100, n)), "exclude": "retweets,replies", "tweet.fields": "created_at,note_tweet"}
            if c: k["pagination_token"] = c
            d = X.api(f"/users/{uid}/tweets", **k); l = d.get("data") or []
            posts += [(h, x["created_at"], (x.get("note_tweet") or {}).get("text") or x["text"]) for x in l]
            n -= len(l); c = (d.get("meta") or {}).get("next_token")
            if not l or not c: break
    print("XK posts", len(posts), {h: (min(p[1] for p in posts if p[0] == h)) for h in {p[0] for p in posts}}, flush=True)
    now = datetime.now(timezone.utc)
    a = min(P.parse_time(p[1]) for p in posts)
    evs = past_events(X.TAGS, a, now)
    pay = {}
    for e in evs: pay.update(open_up(e))
    qs = P.parse_events(evs)
    print("XK games", len(evs), "shares", len(qs), flush=True)
    seen = set()
    for h, t, body in posts:
        pt = P.parse_time(t); ts = int(pt.timestamp())
        if now - pt < timedelta(hours=3): continue
        for p in X.parse(body):
            q, note = X.find(p, qs, pt)
            if not q:
                print("XK MISS", h, t[:16], p["raw"][:60], "|", note); continue
            if (h, q.token) in seen: continue
            seen.add((h, q.token)); s = int(q.start.timestamp())
            if s > now.timestamp(): continue
            b = [v for k, v in C.hist(q.token, ts, ts + 2400) if ts + 60 <= k <= s - 300]
            z = [v for k, v in C.hist(q.token, s - 10800, s) if k <= s - 300]
            print("XK PICK", json.dumps([h, t[:16], p["raw"][:60], q.event, q.team, q.line, q.ou, p["odds"], round((s - ts) / 3600, 1), b[0] if b else None, z[-1] if z else None, pay.get(q.token), note]))


if __name__ == "__main__":
    main(sys.argv[1:])
