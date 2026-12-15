#!/usr/bin/env python3
"""Who overpays on Polymarket? For finished games, every pre-game trade by market type and by what the taker bought.
Maker result = what the person on the other side (a resting limit order, no fee) made per share. Public data, read only.
NOTE: the trades endpoint ignores start/end and returns newest first, so each market is read back to its first trade. A first version that
stopped early made NBA favorites look 20c too cheap: quiet markets are the ones where the favorite won easily."""
import collections, json, random, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import copy_traders as C
TAGS = ["nba", "nfl", "cfb", "ncaa-basketball", "nhl", "soccer"]
DAYS, PER = 50, 500


def events():
    out, now, jobs = {}, datetime.now(timezone.utc), []
    fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
    for d in range(DAYS):
        for t in TAGS:
            jobs.append((t, fm(now - timedelta(days=d + 1)), fm(now - timedelta(days=d))))
    def one(j):
        o = []
        for i in range(8):
            l = C.g(f"{C.G}/events?tag_slug={j[0]}&closed=true&limit=50&offset={i*50}&end_date_min={j[1]}&end_date_max={j[2]}")
            if not isinstance(l, list): break
            o += l
            if len(l) < 50: break
        return o
    with ThreadPoolExecutor(12) as ex:
        for l in ex.map(one, jobs):
            for e in l: out[e.get("slug")] = e
    return list(out.values())


def main():
    t0, grp, raw = time.time(), collections.defaultdict(list), 0
    for e in events():
        sp = (e.get("slug") or "").split("-")[0]
        sp = sp if sp in ("nba", "nfl", "cfb", "cbb", "nhl") else "soccer"
        for m in e.get("markets") or []:
            try:
                px, o = list(map(float, json.loads(m["outcomePrices"]))), json.loads(m["outcomes"])
                st = int(datetime.fromisoformat(m["gameStartTime"].replace(" ", "T").replace("+00", "+00:00") if m["gameStartTime"].endswith("+00") else m["gameStartTime"].replace("Z", "+00:00")).timestamp())
            except Exception:
                continue
            if sorted(px) != [0, 1] or not m.get("sportsMarketType") or float(m.get("volumeNum") or m.get("volume") or 0) < 20: continue
            grp[(sp, m["sportsMarketType"])].append((m["conditionId"], st, o, px, e["slug"])); raw += 1
    print("XK markets", raw, "groups", len(grp), int(time.time() - t0), "s", flush=True)
    random.seed(2); jobs = []
    for k, l in grp.items():
        if len(l) >= 40 and k[0] in ("nba", "nfl", "cfb", "cbb") and k[1] not in ("moneyline", "spreads", "totals"):      # the rest have too many in-game trades to read in full jobs += [(k, *x) for x in random.sample(l, min(PER, len(l)))]
    print("XK jobs", len(jobs), flush=True)
    def look(j):
        k, cid, st, o, px, slug = j
        l, c = [], ""
        for _ in range(25):
            d = C.g(f"{C.D}/trades?condition_id={cid}&limit=500" + (f"&cursor={c}" if c else ""))
            l += d.get("data") or []; c = (d.get("pagination") or {}).get("next_cursor")
            if not c: break
        else:
            return [list(k), slug, "TRUNCATED", {}]      # never use a partial tape: which trades are missing depends on the result
        a = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])      # taker bought outcome i -> n, shares, maker pnl, sum of price*shares
        seen = set()
        for t in l:
            if t["timestamp"] >= st or not (0.03 < t["price"] < .97): continue
            i = t.get("outcome_index")
            if i not in (0, 1): continue
            p = t["price"]
            if t["side"] == "SELL": i, p = 1 - i, 1 - p            # selling one side = buying the other
            s = min(t["size"], 100)                                # cap: no single trade dominates
            z = a[i]; z[0] += 1; z[1] += s; z[2] += s * (p - px[i]); z[3] += s * p
        return [list(k), slug, [x.lower() for x in o], {i: [v[0], round(v[1], 1), round(v[2], 2), round(v[3], 2)] for i, v in a.items()}]
    with ThreadPoolExecutor(24) as ex:
        for r in ex.map(look, jobs):
            if r[3] or r[2] == "TRUNCATED": print("XK T", json.dumps(r, separators=(",", ":")))
    print("XK done", int(time.time() - t0), "s")


if __name__ == "__main__":
    main()
