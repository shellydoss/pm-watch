"""
pm_models.py -- probability models and probability math for the Polymarket scanner (stdlib only).

Contents
  * logit / sigmoid / normal cdf+ppf
  * shift_line(): move a reference spread/total probability to a different line (normal margin model)
  * blend_binary / blend_multi(): log-odds blending of market consensus with your own model
  * Elo (with margin-of-victory), elo_walk_forward(): honest out-of-sample evaluation vs closing line
  * PoissonDC: time-decayed Dixon-Coles soccer model -> 1X2, totals, handicaps
  * fit_platt / apply_platt, brier, logloss, reliability(): calibration tooling
  * team-name fuzzy matching helpers shared with the scanner
"""
from __future__ import annotations
import csv, difflib, math, re
from collections import defaultdict
from datetime import datetime

EPS = 1e-6


# ------------------------------------------------------------------ basic math
def logit(p):
    p = min(max(p, EPS), 1 - EPS)
    return math.log(p / (1 - p))


def sigmoid(x):
    if x >= 0:
        return 1 / (1 + math.exp(-x))
    e = math.exp(x)
    return e / (1 + e)


def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def norm_ppf(p):
    p = min(max(p, 1e-9), 1 - 1e-9)
    lo, hi = -9.0, 9.0
    for _ in range(80):
        mid = (lo + hi) / 2
        if norm_cdf(mid) < p:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ------------------------------------------------------------------ name matching
def norm_name(s):
    return re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()


def team_match(a, b):
    a, b = norm_name(a), norm_name(b)
    if not a or not b:
        return False
    if a == b:
        return True
    if min(len(a), len(b)) >= 4 and (a in b or b in a):
        return True
    return difflib.SequenceMatcher(None, a, b).ratio() > 0.82


def closest(name, candidates):
    best, score = None, 0.0
    for c in candidates:
        if team_match(name, c):
            s = difflib.SequenceMatcher(None, norm_name(name), norm_name(c)).ratio()
            if s > score:
                best, score = c, s
    return best


# ------------------------------------------------------------------ sport parameters
# sd_*: std dev of final margin / total; gap_*: max line distance we trust the normal shift over.
SPORT_PARAMS = {
    "nba":    {"sd_spread": 12.0, "sd_total": 18.0, "gap_spread": 4.0, "gap_total": 8.0},
    "wnba":   {"sd_spread": 11.0, "sd_total": 16.0, "gap_spread": 3.0, "gap_total": 6.0},
    "ncaab":  {"sd_spread": 11.0, "sd_total": 16.0, "gap_spread": 3.0, "gap_total": 6.0},
    "nfl":    {"sd_spread": 13.5, "sd_total": 13.0, "gap_spread": 1.0, "gap_total": 3.0},
    "ncaaf":  {"sd_spread": 16.0, "sd_total": 15.0, "gap_spread": 1.5, "gap_total": 4.0},
    "nhl":    {"sd_spread": 2.3,  "sd_total": 2.4,  "gap_spread": 0.0, "gap_total": 0.5},
    "mlb":    {"sd_spread": 4.2,  "sd_total": 4.4,  "gap_spread": 0.0, "gap_total": 0.5},
    "soccer": {"sd_spread": 1.7,  "sd_total": 1.6,  "gap_spread": 0.0, "gap_total": 0.0},
}
SPORT_OF = {
    "basketball_nba": "nba", "basketball_wnba": "wnba", "basketball_ncaab": "ncaab",
    "americanfootball_nfl": "nfl", "americanfootball_ncaaf": "ncaaf",
    "icehockey_nhl": "nhl", "baseball_mlb": "mlb",
}


def sport_of(sport_key):
    return SPORT_OF.get(sport_key) or ("soccer" if sport_key.startswith("soccer") else sport_key)


def shift_line(p_ref, line_ref, line, sd, kind):
    """
    Move a cover/over probability from line_ref to `line` assuming margin (or total) ~ Normal.
    kind='spread': p = P(team margin + line > 0).  kind='total': p = P(total > line).
    """
    z = norm_ppf(p_ref)
    z += (line - line_ref) / sd if kind == "spread" else -(line - line_ref) / sd
    return norm_cdf(z)


# ------------------------------------------------------------------ blending
def blend_binary(q_mkt, q_model, w):
    return sigmoid((1 - w) * logit(q_mkt) + w * logit(q_model))


def blend_multi(q_mkt, q_model, w):
    v = [(max(a, EPS) ** (1 - w)) * (max(b, EPS) ** w) for a, b in zip(q_mkt, q_model)]
    s = sum(v)
    return [x / s for x in v]


# ------------------------------------------------------------------ calibration & metrics
def brier(ps, ys):
    return sum((p - y) ** 2 for p, y in zip(ps, ys)) / len(ps)


def logloss(ps, ys):
    t = 0.0
    for p, y in zip(ps, ys):
        p = min(max(p, EPS), 1 - EPS)
        t += -(y * math.log(p) + (1 - y) * math.log(1 - p))
    return t / len(ps)


def reliability(ps, ys, bins=10):
    out = []
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        idx = [i for i, p in enumerate(ps) if lo <= p < hi or (b == bins - 1 and p == 1.0)]
        if idx:
            out.append({"bin": f"{lo:.1f}-{hi:.1f}", "n": len(idx),
                        "pred": sum(ps[i] for i in idx) / len(idx),
                        "actual": sum(ys[i] for i in idx) / len(idx)})
    return out


def fit_platt(ps, ys, l2=1e-3, iters=60):
    """Fit p' = sigmoid(a*logit(p)+b) by Newton's method, weakly shrunk toward (a=1,b=0)."""
    a, b = 1.0, 0.0
    for _ in range(iters):
        ga = gb = haa = hab = hbb = 0.0
        for p, y in zip(ps, ys):
            x = logit(p)
            s = sigmoid(a * x + b)
            r, w = s - y, s * (1 - s)
            ga += r * x; gb += r
            haa += w * x * x; hab += w * x; hbb += w
        ga += l2 * (a - 1); gb += l2 * b; haa += l2; hbb += l2
        det = haa * hbb - hab * hab
        if abs(det) < 1e-12:
            break
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        a -= da; b -= db
        if abs(da) + abs(db) < 1e-9:
            break
    return a, b


def apply_platt(p, a, b):
    return sigmoid(a * logit(p) + b)


# ------------------------------------------------------------------ Elo
class Elo:
    def __init__(self, k=20.0, home_adv=60.0, init=1500.0, use_mov=True, carry=0.75):
        self.k, self.home_adv, self.init, self.use_mov, self.carry = k, home_adv, init, use_mov, carry
        self.r = {}

    def rating(self, t):
        return self.r.get(t, self.init)

    def has(self, t):
        return t in self.r

    def p_home(self, home, away, neutral=False):
        d = self.rating(home) - self.rating(away) + (0 if neutral else self.home_adv)
        return 1 / (1 + 10 ** (-d / 400))

    def update(self, home, away, hs, as_, neutral=False):
        p = self.p_home(home, away, neutral)
        res = 1.0 if hs > as_ else 0.0 if hs < as_ else 0.5
        k = self.k
        if self.use_mov and hs != as_:
            diff = self.rating(home) - self.rating(away) + (0 if neutral else self.home_adv)
            dw = diff if hs > as_ else -diff
            k *= ((abs(hs - as_) + 3) ** 0.8) / (7.5 + 0.006 * dw)
        delta = k * (res - p)
        self.r[home] = self.rating(home) + delta
        self.r[away] = self.rating(away) - delta

    def new_season(self):
        for t in self.r:
            self.r[t] = self.init + self.carry * (self.r[t] - self.init)


def load_games(path):
    """CSV columns: date,home,away,home_score,away_score[,neutral][,season][,home_prob_close]"""
    games = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            games.append({
                "date": r["date"], "home": r["home"], "away": r["away"],
                "hs": float(r["home_score"]), "as": float(r["away_score"]),
                "neutral": str(r.get("neutral", "")).lower() in ("1", "true", "yes"),
                "season": r.get("season") or None,
                "close": float(r["home_prob_close"]) if r.get("home_prob_close") else None,
            })
    games.sort(key=lambda g: g["date"])
    return games


def fit_elo(games, **kw):
    elo, last = Elo(**kw), None
    for g in games:
        if g.get("season") and last and g["season"] != last:
            elo.new_season()
        last = g.get("season") or last
        elo.update(g["home"], g["away"], g["hs"], g["as"], g.get("neutral", False))
    return elo


def elo_walk_forward(games, warmup=150, **kw):
    """
    Out-of-sample evaluation: predict each game before updating on it.
    If games carry home_prob_close, also reports Elo vs the closing line on the same games and the
    log-loss-optimal blend weight -- the number that tells you how much to trust your model.
    """
    elo, last = Elo(**kw), None
    ps, ys, pc, ye, pe = [], [], [], [], []
    for i, g in enumerate(games):
        if g.get("season") and last and g["season"] != last:
            elo.new_season()
        last = g.get("season") or last
        if i >= warmup and g["hs"] != g["as"]:
            p = elo.p_home(g["home"], g["away"], g.get("neutral", False))
            y = 1.0 if g["hs"] > g["as"] else 0.0
            ps.append(p); ys.append(y)
            if g.get("close"):
                pc.append(g["close"]); ye.append(y); pe.append(p)
        elo.update(g["home"], g["away"], g["hs"], g["as"], g.get("neutral", False))
    out = {"n": len(ps), "brier": brier(ps, ys), "logloss": logloss(ps, ys),
           "reliability": reliability(ps, ys)}
    if pc:
        best = min(((logloss([blend_binary(c, e, w) for c, e in zip(pc, pe)], ye), w)
                    for w in [i / 20 for i in range(0, 21)]))
        out.update({"n_with_close": len(pc), "close_logloss": logloss(pc, ye), "elo_logloss_same": logloss(pe, ye),
                    "best_blend_weight": best[1], "blend_logloss": best[0]})
    return out


# ------------------------------------------------------------------ Dixon-Coles Poisson (soccer)
def _pois(k, lam):
    return math.exp(-lam + k * math.log(max(lam, 1e-12)) - math.lgamma(k + 1))


class PoissonDC:
    def __init__(self, xi=0.003, reg=2.0, rho=-0.06, max_goals=10):
        self.xi, self.reg, self.rho, self.G = xi, reg, rho, max_goals
        self.a, self.d, self.mu, self.ha = {}, {}, 0.0, 0.25

    def teams(self):
        return list(self.a)

    def fit(self, games, ref_date=None, iters=80):
        """games: dicts with date (YYYY-MM-DD), home, away, hs, as. Time-decayed weights exp(-xi*days)."""
        def dt(s):
            return datetime.fromisoformat(str(s)[:10])
        ref = dt(ref_date) if ref_date else max(dt(g["date"]) for g in games)
        ms = [(g["home"], g["away"], g["hs"], g["as"], math.exp(-self.xi * max(0, (ref - dt(g["date"])).days)))
              for g in games]
        ts = sorted({m[0] for m in ms} | {m[1] for m in ms})
        a = {t: 0.0 for t in ts}; d = {t: 0.0 for t in ts}
        tot_w = sum(m[4] for m in ms)
        mu = math.log(max(sum(w * (hs + as_) for _, _, hs, as_, w in ms) / (2 * tot_w), 0.1))
        ha = 0.25
        for _ in range(iters):
            ga = defaultdict(float); ha_h = defaultdict(float)
            gd = defaultdict(float); hd_h = defaultdict(float)
            gmu = hmu = gha = hha = 0.0
            for i, j, yh, ya, w in ms:
                lh = math.exp(mu + ha + a[i] - d[j]); la = math.exp(mu + a[j] - d[i])
                rh, ra = w * (yh - lh), w * (ya - la)
                ga[i] += rh; ha_h[i] += w * lh; gd[j] -= rh; hd_h[j] += w * lh
                ga[j] += ra; ha_h[j] += w * la; gd[i] -= ra; hd_h[i] += w * la
                gmu += rh + ra; hmu += w * (lh + la); gha += rh; hha += w * lh
            for t in ts:
                a[t] += 0.6 * (ga[t] - self.reg * a[t]) / (ha_h[t] + self.reg)
                d[t] += 0.6 * (gd[t] - self.reg * d[t]) / (hd_h[t] + self.reg)
            mu += 0.6 * gmu / hmu
            ha += 0.6 * gha / hha
        self.a, self.d, self.mu, self.ha = a, d, mu, ha
        return self

    def _tau(self, h, a, lh, la):
        r = self.rho
        if h == 0 and a == 0: return 1 - lh * la * r
        if h == 0 and a == 1: return 1 + lh * r
        if h == 1 and a == 0: return 1 + la * r
        if h == 1 and a == 1: return 1 - r
        return 1.0

    def grid(self, home, away):
        lh = math.exp(self.mu + self.ha + self.a[home] - self.d[away])
        la = math.exp(self.mu + self.a[away] - self.d[home])
        g = [[_pois(h, lh) * _pois(a, la) * self._tau(h, a, lh, la) for a in range(self.G + 1)]
             for h in range(self.G + 1)]
        s = sum(map(sum, g))
        return [[x / s for x in row] for row in g]

    def predict(self, home, away):
        g = self.grid(home, away)
        n = len(g)
        ph = sum(g[h][a] for h in range(n) for a in range(n) if h > a)
        pd = sum(g[h][h] for h in range(n))
        pa = 1 - ph - pd

        def over(line):
            return sum(g[h][a] for h in range(n) for a in range(n) if h + a > line)

        def cover_home(line):  # P(home goals - away goals + line > 0)
            return sum(g[h][a] for h in range(n) for a in range(n) if h - a + line > 0)
        return {"ml": [ph, pd, pa], "over": over, "cover_home": cover_home}


# ------------------------------------------------------------------ suite used by scanner
class ModelSuite:
    def __init__(self, elo=None, poisson=None):
        self.elo, self.poisson = elo, poisson

    def ml(self, sport, home, away, three_way):
        """Returns [p_home,(p_draw),p_away] or None if no model covers the matchup."""
        if sport == "soccer" and self.poisson:
            h, a = closest(home, self.poisson.teams()), closest(away, self.poisson.teams())
            if h and a:
                m = self.poisson.predict(h, a)["ml"]
                return m if three_way else None
        if sport != "soccer" and self.elo and not three_way:
            h, a = closest(home, list(self.elo.r)), closest(away, list(self.elo.r))
            if h and a:
                p = self.elo.p_home(h, a)
                return [p, 1 - p]
        return None

    def soccer_pred(self, home, away):
        if not self.poisson:
            return None
        h, a = closest(home, self.poisson.teams()), closest(away, self.poisson.teams())
        return self.poisson.predict(h, a) if h and a else None
