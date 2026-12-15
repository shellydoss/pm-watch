#!/usr/bin/env python3
"""Reads the ROW lines printed by copy_traders.py (log file as argument) and prints how a copier would have done."""
import json, re, statistics as S, sys
from collections import defaultdict
R, who = [], {}
for l in open(sys.argv[1]):
    if "XK ROW " in l: R.append(json.loads(l.split("XK ROW ", 1)[1]))
    elif "XK WHO " in l:
        x = json.loads(l.split("XK WHO ", 1)[1]); who[x[0][:10]] = x
HALF = .005
def q(r):
    w, slug, t, s, px, a, b, c, pay, tok = r
    if b is None or c is None: return None
    e = b + HALF
    return dict(w=w, slug=slug, t=t, h=(s - t) / 3600, ev=re.match(r".*?\d{4}-\d\d-\d\d", slug)[0], sport=slug.split("-")[0], own=100 * (c - px), move=100 * (b - a) if a else None, clv=100 * (c - e), fee=100 * .05 * e * (1 - e), pnl=100 * (pay - e - .05 * e * (1 - e)), ownpnl=100 * (pay - px), px=px)
X = [x for x in map(q, R) if x]
def stat(l, k):
    g = defaultdict(list)
    for x in l: g[x["ev"]].append(x[k])
    m = S.mean(x[k] for x in l); n = len(l)
    se = (sum(sum(v - m for v in z) ** 2 for z in g.values()) ** .5) / n if n > 1 else 9
    return m, se
def line(name, l):
    if len(l) < 2: return f"{name:34} n={len(l)}"
    a = [stat(l, k) for k in ("own", "clv", "pnl", "ownpnl")]
    return f"{name:34} n={len(l):5} their CLV {a[0][0]:+.2f}±{a[0][1]:.2f} | copier CLV {a[1][0]:+.2f}±{a[1][1]:.2f} (fee {S.mean(x['fee'] for x in l):.2f}) | copier P/L {a[2][0]:+.2f}±{a[2][1]:.2f} | their P/L {a[3][0]:+.2f}"
if __name__ == "__main__":
    print(line("ALL", X))
    cut = S.median(x["t"] for x in X)
    by = defaultdict(list)
    for x in X: by[x["w"]].append(x)
    A = {w: [x for x in l if x["t"] <= cut] for w, l in by.items()}; B = {w: [x for x in l if x["t"] > cut] for w, l in by.items()}
    for thr in (0, 1, 1.5, 2):
        for tmin in (0, 1.5):
            pick = [w for w in by if len(A[w]) >= 20 and stat(A[w], "clv")[0] > thr and stat(A[w], "clv")[0] > tmin * stat(A[w], "clv")[1]]
            print(line(f"picked on half1 clv>{thr} t>{tmin} ({len(pick)})", [x for w in pick for x in B[w]]))
    print("\nby trader (best copier CLV)")
    for w, l in sorted(by.items(), key=lambda z: -stat(z[1], "clv")[0] / max(.3, stat(z[1], "clv")[1]) if len(z[1]) > 5 else 0)[:25]:
        print(line(who[w][1][:22] + f" both={who[w][4]}", l), "| halves %.1f/%.1f" % tuple(stat(z[w], "clv")[0] if len(z[w]) > 2 else float("nan") for z in (A, B)))
    print("\nnamed")
    for w, l in by.items():
        if who[w][1] in ("BreakTheBank", "Soarin22", "Kch-Temp", "primm", "Elaran1993", "joblessfinalboss", "ndb1"): print(line(who[w][1], l))
    print("\nby sport"); d = defaultdict(list)
    for x in X: d[x["sport"]].append(x)
    for k, l in sorted(d.items(), key=lambda z: -len(z[1]))[:16]: print(line(k, l))
    print("\nby hours to start")
    for a, b in ((0, 1), (1, 4), (4, 12), (12, 24), (24, 999)): print(line(f"{a}-{b}h", [x for x in X if a <= x["h"] < b]))
    print("\nby traders on the same share within the data"); 
