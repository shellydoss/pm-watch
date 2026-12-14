"""
pm_sizing.py -- order-book-aware, uncertainty-aware position sizing (stdlib only).

  depth_at_edge()      walk the ask ladder while the marginal all-in price still clears your edge hurdle
  conservative_kelly() Kelly on (q - z*sd) instead of q, times a fractional multiplier
  allocate()           per-pick / per-event / total-exposure caps (correlated legs share an event cap)
"""
from __future__ import annotations
from collections import defaultdict
from polymarket_model import fee_per_share

INF = float("inf")


def depth_at_edge(asks, q, rate, min_edge, max_shares=1e12):
    """asks: [(price, size)]. Returns (shares, avg all-in cost per share) while q - marginal_cost >= min_edge."""
    shares = cost = 0.0
    for p, s in sorted(asks):
        marg = p + fee_per_share(p, rate)
        if q - marg < min_edge or shares >= max_shares:
            break
        take = min(s, max_shares - shares)
        shares += take
        cost += take * marg
    return shares, (cost / shares if shares else None)


def conservative_kelly(q, cost, q_sd, mult, z=1.0):
    """Fractional Kelly on the lower confidence bound of your probability."""
    if cost >= 1:
        return 0.0
    ql = q - z * q_sd
    return max(0.0, (ql - cost) / (1 - cost)) * mult


def allocate(rows, bankroll, per_pick=0.03, per_event=0.05, total=0.25):
    """
    rows need: kelly_f, all_in, event_key, optional depth_usd.
    Sets stake ($), shares, and notes which cap bound.
    """
    for r in rows:
        want = r["kelly_f"] * bankroll
        cap = per_pick * bankroll
        depth = r.get("depth_usd", INF)
        r["stake"] = min(want, cap, depth)
        r["bound_by"] = "kelly" if r["stake"] == want else "per-pick cap" if r["stake"] == cap else "book depth"
    groups = defaultdict(list)
    for r in rows:
        groups[r["event_key"]].append(r)
    for g in groups.values():
        s = sum(r["stake"] for r in g)
        if s > per_event * bankroll:
            k = per_event * bankroll / s
            for r in g:
                r["stake"] *= k
                r["bound_by"] = "event cap"
    s = sum(r["stake"] for r in rows)
    if s > total * bankroll:
        k = total * bankroll / s
        for r in rows:
            r["stake"] *= k
            r["bound_by"] = "total cap"
    for r in rows:
        r["shares"] = r["stake"] / r["all_in"] if r["all_in"] else 0.0
    return rows
