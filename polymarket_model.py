"""
polymarket_model.py -- fee-adjusted "true odds" analysis for Polymarket sports markets.

What it does
  1. Fee model:    taker fee = shares * rate * p * (1 - p); makers pay 0.
  2. All-in cost:  price + fee = your real break-even probability per outcome.
  3. De-vigging:   proportional, power, and Shin methods (for Polymarket mids or sportsbook odds).
  4. Edge / EV / Kelly sizing against YOUR fair-probability estimate (or a sportsbook consensus).
  5. Optional live data fetch from Polymarket's public Gamma + CLOB APIs (run locally).

Assumptions to verify (Polymarket changes these): sports taker rate (0.05 as of the docs),
fee charged in USDC on top of the buy price, no exit fee if held to resolution.
Check `feesEnabled` and the rate per market before trusting results.
"""
from __future__ import annotations
import json
import math
import urllib.request
from dataclasses import dataclass

SPORTS_TAKER_RATE = 0.05


# ---------------------------------------------------------------- fees
def fee_per_share(p: float, rate: float = SPORTS_TAKER_RATE) -> float:
    """Taker fee in USDC per share at price p (0-1). Peaks at p=0.5."""
    return rate * p * (1 - p)


def buy_cost(p: float, rate: float = SPORTS_TAKER_RATE, maker: bool = False) -> float:
    """All-in cost per $1-payout share. Maker (resting limit order) pays no fee."""
    return p if maker else p + fee_per_share(p, rate)


def sell_proceeds(p: float, rate: float = SPORTS_TAKER_RATE, maker: bool = False) -> float:
    """Net proceeds per share when exiting early at bid p."""
    return p if maker else p - fee_per_share(p, rate)


def decimal_odds(cost: float) -> float:
    return 1.0 / cost


# ---------------------------------------------------------------- de-vig
def devig_proportional(probs):
    s = sum(probs)
    return [p / s for p in probs]


def devig_power(probs, tol=1e-12):
    """Find k so that sum(p_i ** k) = 1. Shrinks longshots more than proportional."""
    lo, hi = 0.5, 5.0
    for _ in range(200):
        k = (lo + hi) / 2
        if sum(p ** k for p in probs) > 1:
            lo = k
        else:
            hi = k
        if hi - lo < tol:
            break
    return [p ** k for p in probs]


def devig_shin(probs, tol=1e-12):
    """Shin (1993): models a share z of insider money; common for favorite/longshot bias."""
    s = sum(probs)
    if abs(s - 1) < 1e-9:
        return list(probs)

    def total(z):
        return sum((math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in probs)

    lo, hi = 0.0, 0.4
    for _ in range(200):
        z = (lo + hi) / 2
        if total(z) > 1:
            lo = z
        else:
            hi = z
        if hi - lo < tol:
            break
    return [(math.sqrt(z * z + 4 * (1 - z) * p * p / s) - z) / (2 * (1 - z)) for p in probs]


DEVIG = {"proportional": devig_proportional, "power": devig_power, "shin": devig_shin}


def american_to_implied(odds: float) -> float:
    return 100 / (odds + 100) if odds > 0 else -odds / (-odds + 100)


def decimal_to_implied(d: float) -> float:
    return 1 / d


# ---------------------------------------------------------------- analysis
@dataclass
class Outcome:
    name: str
    bid: float   # best bid (0-1)
    ask: float   # best ask (0-1)

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2


def kelly_fraction(q: float, cost: float) -> float:
    """Kelly stake as fraction of bankroll for a $1-payout share costing `cost` all-in."""
    return max(0.0, (q - cost) / (1 - cost))


def analyze(outcomes, fair_probs=None, rate=SPORTS_TAKER_RATE, method="shin",
            maker=False, kelly_mult=0.25):
    """
    outcomes   : list[Outcome] -- one per mutually exclusive outcome (e.g. home/away[/draw]).
    fair_probs : optional list of YOUR true probabilities (same order). If None, uses the
                 de-vigged Polymarket mid as the "market consensus" (edge will be ~ -fees).
    Returns a list of dicts, one per outcome, plus a summary dict.
    """
    mids = [o.mid for o in outcomes]
    market_fair = DEVIG[method](mids)
    q = fair_probs or market_fair

    rows = []
    for o, mf, qi in zip(outcomes, market_fair, q):
        cost = buy_cost(o.ask, rate, maker)
        ev = qi - cost
        rows.append({
            "outcome": o.name,
            "bid": o.bid, "ask": o.ask, "mid": o.mid,
            "market_fair_prob": mf,
            "fee_per_share": 0 if maker else fee_per_share(o.ask, rate),
            "all_in_cost": cost,                       # = break-even win probability
            "eff_decimal_odds": decimal_odds(cost),
            "your_prob": qi,
            "edge_pts": ev,                            # probability points above break-even
            "ev_per_$1_staked": ev / cost,
            "kelly_full": kelly_fraction(qi, cost),
            "kelly_stake": kelly_fraction(qi, cost) * kelly_mult,
        })

    ask_total = sum(o.ask for o in outcomes)
    cost_total = sum(r["all_in_cost"] for r in rows)
    summary = {
        "sum_of_asks": ask_total,
        "sum_of_all_in_costs": cost_total,
        "spread_overround": ask_total - 1,
        "fee_overround": cost_total - ask_total,
        "total_overround": cost_total - 1,
    }
    return rows, summary


def print_report(rows, summary):
    print(f"{'Outcome':<14}{'Ask':>6}{'AllIn':>7}{'MktFair':>9}{'Yours':>7}"
          f"{'Edge':>8}{'EV/$':>8}{'Kelly*':>8}")
    for r in rows:
        print(f"{r['outcome']:<14}{r['ask']:>6.3f}{r['all_in_cost']:>7.4f}"
              f"{r['market_fair_prob']:>9.3f}{r['your_prob']:>7.3f}"
              f"{r['edge_pts']:>+8.3f}{r['ev_per_$1_staked']:>+8.1%}{r['kelly_stake']:>8.2%}")
    s = summary
    print(f"\nSum of asks {s['sum_of_asks']:.3f} | spread vig {s['spread_overround']:+.3f} "
          f"| fee vig {s['fee_overround']:+.3f} | total {s['total_overround']:+.3f}")
    print("*Kelly stake = fractional Kelly as % of bankroll")


# ---------------------------------------------------------------- live data (run locally)
def _get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def fetch_market(slug: str):
    """Pull a market by slug and its top-of-book for each outcome token."""
    m = _get(f"https://gamma-api.polymarket.com/markets?slug={slug}")[0]
    names = json.loads(m["outcomes"])
    tokens = json.loads(m["clobTokenIds"])
    outs = []
    for name, tok in zip(names, tokens):
        book = _get(f"https://clob.polymarket.com/book?token_id={tok}")
        bid = max((float(b["price"]) for b in book["bids"]), default=0.0)
        ask = min((float(a["price"]) for a in book["asks"]), default=1.0)
        outs.append(Outcome(name, bid, ask))
    return outs, m


if __name__ == "__main__":
    # Demo: two-way moneyline. Replace with fetch_market("your-slug") or manual prices.
    outs = [Outcome("Home", 0.58, 0.60), Outcome("Away", 0.39, 0.41)]

    # Your fair probs, e.g. de-vigged sportsbook consensus: -165 / +145
    book = [american_to_implied(-165), american_to_implied(145)]
    mine = devig_shin(book)

    print("Sportsbook-implied fair:", [round(x, 3) for x in mine], "\n")
    rows, summary = analyze(outs, fair_probs=mine, method="shin")
    print_report(rows, summary)
    print("\nSame bets as a maker (resting limit orders, no fee):")
    rows, summary = analyze(outs, fair_probs=mine, maker=True)
    print_report(rows, summary)
