#!/usr/bin/env python3
"""Reads the T lines from who_overpays.py: maker result per share, by type and by what the taker bought. Errors are clustered by game."""
import collections, json, sys
R = [json.loads(l.split("XK T ", 1)[1]) for l in open(sys.argv[1]) if "XK T " in l]
print("truncated:", collections.Counter(tuple(r[0]) for r in R if r[2] == "TRUNCATED"), "of", collections.Counter(tuple(r[0]) for r in R).total())
R = [r for r in R if r[2] != "TRUNCATED"]
g = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0, 0]))
half = {}
for k, slug, o, a in R:
    d = slug[-10:] if slug[-10:-6].isdigit() else __import__("re").search(r"\d{4}-\d\d-\d\d", slug)[0]
    for i, (n, sh, pnl, cost) in a.items():
        side = o[int(i)] if o[int(i)] in ("yes", "no", "over", "under") else ("dog" if cost / sh < .5 else "fav")
        side = {"yes": "over/yes", "over": "over/yes", "no": "under/no", "under": "under/no"}.get(side, side)
        for key in ((k[0], k[1], side),):
            ev = __import__("re").match(r".*?\d{4}-\d\d-\d\d", slug)[0]
            z = g[key][(ev, d)]
            # each market counts by shares, capped so one busy market can't dominate
            w = min(1, 500 / sh)
            z[0] += n; z[1] += sh * w; z[2] += pnl * w; z[3] += cost * w; z[4] += 1
def st(z):
    S, P = sum(v[1] for v in z), sum(v[2] for v in z)
    m = P / S; se = sum((v[2] - m * v[1]) ** 2 for v in z) ** .5 / S
    return 100 * m, 100 * se, sum(v[0] for v in z), S, sum(v[3] for v in z) / S
rows = []
days = sorted({k[1] for v in g.values() for k in v}); mid = days[len(days) // 2]
for k, v in g.items():
    if len(v) < 25: continue
    m, se, n, S, p = st(v.values())
    h = [st([x for (e, d), x in v.items() if (d < mid) == q])[0] if sum((d < mid) == q for (e, d) in v) > 5 else float("nan") for q in (True, False)]
    rows.append((m / se, k, m, se, n, len(v), sum(x[4] for x in v.values()), p, h))
print(len(rows), "groups; split at", mid)
for t, k, m, se, n, ev, mk, p, h in sorted(rows, reverse=True):
    print(f"{k[0]:6} {k[1]:30} taker bought {k[2]:9} avg price {p:.2f} | maker {m:+6.2f}c ±{se:.2f} t={t:+.1f} | halves {h[0]:+.1f}/{h[1]:+.1f} | trades {n} games {ev}")
