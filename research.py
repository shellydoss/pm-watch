"""Tests on past games (out.json). Every result is split into older/newer halves and errors are clustered by game."""
import collections, json, math
D = [j for j in json.load(open("out.json")) if len(j["h"]) > 20]
D.sort(key=lambda j: j["st"]); mid = D[len(D) // 2]["st"]
def at(h, t):
    x = [p for m, p in h if m <= t]
    return x[-1] if x else None
def stat(rows):      # rows: (game, st, value) -> n, games, mean c, clustered se, older, newer
    if not rows: return "n=0"
    n = len(rows); m = sum(r[2] for r in rows) / n
    g = collections.defaultdict(float)
    for r in rows: g[r[0]] += r[2] - m
    se = math.sqrt(sum(v * v for v in g.values())) / n
    a, b = [r[2] for r in rows if r[1] < mid], [r[2] for r in rows if r[1] >= mid]
    f = lambda x: f"{100 * sum(x) / len(x):+.2f}" if x else "-"
    return f"n={n} games={len(g)} avg={100 * m:+.2f}c se={100 * se:.2f} t={m / se if se else 0:+.1f} older={f(a)} newer={f(b)}"
fee = lambda p: .05 * p * (1 - p)
paths = []
for j in D:
    if j["t"] == "totals" : s0, s1 = j["o"].lower(), "under" if j["o"].lower() == "over" else "over"
    else: s0 = s1 = ""
    paths.append((j, j["h"], j["win"], s0)); paths.append((j, [[m, 1 - p] for m, p in j["h"]], 1 - j["win"], s1))
key = lambda j: (j["ev"], j["st"])
print("MARKETS", len(D), collections.Counter((j["tag"], j["t"]) for j in D), "games", len({key(j) for j in D}))
print("\n== A. limit order at (mid - d), placed t min before start, filled only if price trades half a cent through it. value = close - bid (CLV, no fee)")
for tag in ("all", "ncaa-basketball", "nba", "nfl"):
    for t in (360, 180, 60):
        for d in (.005, .01, .02, .03):
            clv, pnl, N = [], [], 0
            for j, h, w, _ in paths:
                if tag != "all" and j["tag"] != tag: continue
                p = at(h, -t)
                if p is None or not .1 <= p <= .9: continue
                N += 1; bid = p - d
                if any(x <= bid - .005 + 1e-9 for m, x in h if m > -t):
                    clv.append((key(j), j["st"], h[-1][1] - bid)); pnl.append((key(j), j["st"], w - bid))
            if tag == "all" or d in (.01, .02): print("A", tag, f"t-{t} d={d}", f"fill {len(clv) / max(N, 1):.0%}", "| CLV", stat(clv), "| RESULT", stat(pnl))
print("\n== B. after a share drops by x in the last hour, where does it go by the close? (tests the news filter)")
for tag in ("all", "ncaa-basketball", "nba", "nfl"):
    for lo, hi in ((-.5, -.04), (-.04, -.02), (-.02, -.01), (-.01, .01)):
        r, w_ = [], []
        for j, h, w, _ in paths:
            if tag != "all" and j["tag"] != tag: continue
            for t in (300, 240, 180, 120, 60):
                p, q = at(h, -t), at(h, -t - 60)
                if p is None or q is None or not .1 <= p <= .9: continue
                if lo < p - q <= hi or (lo == -.01 and abs(p - q) < .01):
                    r.append((key(j), j["st"], h[-1][1] - p)); w_.append((key(j), j["st"], w - p)); break
        print("B", tag, f"drop {lo}..{hi}", "| to close", stat(r), "| to result", stat(w_))
print("\n== C. buying at the close, by price (fee and half a cent of spread paid). value = profit per share")
for tag in ("all", "ncaa-basketball", "nba", "nfl"):
    for lo, hi in ((.05, .2), (.2, .35), (.35, .5), (.5, .65), (.65, .8), (.8, .95)):
        r = [(key(j), j["st"], w - h[-1][1] - .005 - fee(h[-1][1])) for j, h, w, _ in paths if (tag == "all" or j["tag"] == tag) and lo <= h[-1][1] < hi]
        print("C", tag, f"{lo}-{hi}", stat(r))
print("\n== D. overs and unders at the close, raw (no fee)")
for tag in ("all", "ncaa-basketball", "nba", "nfl"):
    for s in ("over", "under"):
        print("D", tag, s, stat([(key(j), j["st"], w - h[-1][1]) for j, h, w, x in paths if x == s and (tag == "all" or j["tag"] == tag)]))
print("\n== E. size of price moves: |close - price t before|")
for tag in ("ncaa-basketball", "nba", "nfl"):
    for t in (360, 60):
        v = [abs(h[-1][1] - at(h, -t)) for j, h, w, _ in paths if j["tag"] == tag and at(h, -t)]
        print("E", tag, t, f"avg {100 * sum(v) / max(len(v), 1):.2f}c, moved 2c+ {sum(x >= .02 for x in v) / max(len(v), 1):.0%}")
