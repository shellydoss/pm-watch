"""
pm_tracker.py -- log every pick, capture closing prices, settle, and measure whether your edge is real.

The only honest test of a betting model is closing-line value (CLV) plus calibration over hundreds
of picks. Win/loss over a few dozen bets is noise.

CLI
  python pm_tracker.py report
  python pm_tracker.py close  [--window 1.0]        # record closing mid for picks starting within N hours
  python pm_tracker.py settle <slug> <side> <win|lose>
  python pm_tracker.py list
"""
from __future__ import annotations
import argparse, json, math, sqlite3, time, urllib.request
from datetime import datetime, timezone

DB = "pm_picks.db"
CLOB = "https://clob.polymarket.com"
SCHEMA = """CREATE TABLE IF NOT EXISTS picks(
 id INTEGER PRIMARY KEY, ts TEXT, slug TEXT, token TEXT, event TEXT, market TEXT, side TEXT, route TEXT,
 entry_px REAL, all_in REAL, fair REAL, q_sd REAL, edge REAL, stake REAL, shares REAL, start TEXT,
 close_mid REAL, outcome INTEGER, pnl REAL, src TEXT)"""


def conn(path=DB):
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    c.execute(SCHEMA)
    return c


def log_picks(rows, path=DB):
    """Insert reference-edge rows (skips a token/route that is already open)."""
    c = conn(path)
    n = 0
    for r in rows:
        if r.get("type") != "reference" or not r.get("token"):
            continue
        if c.execute("SELECT 1 FROM picks WHERE token=? AND route=? AND outcome IS NULL",
                     (r["token"], r["route"])).fetchone():
            continue
        entry = r["ask"] if r["route"] == "taker" else r["maker_px"]
        c.execute("INSERT INTO picks(ts,slug,token,event,market,side,route,entry_px,all_in,fair,q_sd,edge,stake,shares,start,src)"
                  " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (datetime.now(timezone.utc).isoformat(), r["slug"], r["token"], r["event"], r["market"], r["side"],
                   r["route"], entry, r["all_in"], r["fair"], r.get("q_sd", 0), r["edge"], r.get("stake", 0),
                   r.get("shares", 0), str(r.get("start") or ""), r.get("src", "")))
        n += 1
    c.commit()
    return n


def _mid(token):
    req = urllib.request.Request(f"{CLOB}/book?token_id={token}", headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        b = json.load(r)
    bids = [float(x["price"]) for x in b.get("bids", [])]
    asks = [float(x["price"]) for x in b.get("asks", [])]
    if not bids or not asks:
        return None
    return (max(bids) + min(asks)) / 2


def record_closes(window_hours=1.0, path=DB, mid_fn=_mid):
    c = conn(path)
    now = datetime.now(timezone.utc)
    n = 0
    for r in c.execute("SELECT * FROM picks WHERE close_mid IS NULL AND outcome IS NULL").fetchall():
        try:
            st = datetime.fromisoformat(r["start"].replace("Z", "+00:00"))
        except Exception:
            continue
        if (st - now).total_seconds() / 3600 > window_hours:
            continue
        m = mid_fn(r["token"])
        if m is not None:
            c.execute("UPDATE picks SET close_mid=? WHERE id=?", (m, r["id"]))
            n += 1
        time.sleep(0.1)
    c.commit()
    return n


def settle(slug, side, won, path=DB):
    c = conn(path)
    rows = c.execute("SELECT * FROM picks WHERE slug=? AND lower(side)=lower(?) AND outcome IS NULL",
                     (slug, side)).fetchall()
    for r in rows:
        pnl = r["shares"] * (1.0 if won else 0.0) - r["stake"]
        c.execute("UPDATE picks SET outcome=?, pnl=? WHERE id=?", (1 if won else 0, pnl, r["id"]))
    c.commit()
    return len(rows)


def report(path=DB):
    c = conn(path)
    allr = c.execute("SELECT * FROM picks").fetchall()
    done = [r for r in allr if r["outcome"] is not None]
    clv = [r for r in allr if r["close_mid"] is not None]
    out = {"picks": len(allr), "settled": len(done), "with_close": len(clv)}
    if clv:
        d = [r["close_mid"] - r["entry_px"] for r in clv]
        out["avg_clv_pts"] = sum(d) / len(d)
        out["pct_beating_close"] = sum(1 for x in d if x > 0) / len(d)
        out["avg_clv_vs_all_in_pts"] = sum(r["close_mid"] - r["all_in"] for r in clv) / len(clv)
    if done:
        stake = sum(r["stake"] for r in done)
        out["roi"] = sum(r["pnl"] for r in done) / stake if stake else None
        out["hit_rate"] = sum(r["outcome"] for r in done) / len(done)
        out["avg_predicted_fair"] = sum(r["fair"] for r in done) / len(done)
        out["avg_break_even"] = sum(r["all_in"] for r in done) / len(done)
        out["expected_pnl"] = sum(r["shares"] * r["fair"] - r["stake"] for r in done)
        out["actual_pnl"] = sum(r["pnl"] for r in done)
        out["brier_model"] = sum((r["fair"] - r["outcome"]) ** 2 for r in done) / len(done)
        out["brier_market_entry"] = sum((r["entry_px"] - r["outcome"]) ** 2 for r in done) / len(done)
        n = len(done)
        se = math.sqrt(out["hit_rate"] * (1 - out["hit_rate"]) / n) if n else 0
        out["hit_rate_se"] = se
    return out


def _print_report(o):
    print("\n=== Pick tracker ===")
    for k, v in o.items():
        print(f"{k:<26}{v:>12.4f}" if isinstance(v, float) else f"{k:<26}{v!s:>12}")
    if o.get("settled", 0) < 200:
        print("\nUnder ~200 settled picks the hit rate and ROI are mostly noise; lean on CLV and Brier.")
    if o.get("avg_clv_pts", 0) <= 0 and o.get("with_close", 0) >= 30:
        print("Average CLV is not positive: the market moves away from your picks. That is the key warning sign.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["report", "close", "settle", "list"])
    ap.add_argument("args", nargs="*")
    ap.add_argument("--window", type=float, default=1.0)
    ap.add_argument("--db", default=DB)
    a = ap.parse_args()
    if a.cmd == "report":
        _print_report(report(a.db))
    elif a.cmd == "close":
        print(f"recorded {record_closes(a.window, a.db)} closing prices")
    elif a.cmd == "settle":
        slug, side, res = a.args
        print(f"settled {settle(slug, side, res.lower().startswith('w'), a.db)} picks")
    else:
        for r in conn(a.db).execute("SELECT id,event,side,route,entry_px,fair,stake,close_mid,outcome FROM picks"):
            print(dict(r))
