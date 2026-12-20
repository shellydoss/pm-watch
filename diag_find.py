"""Cloud lookup: RJ Harvey first-touchdown market. Read only."""
from datetime import datetime, timezone
import x_watch as X, polymarket_scanner as P, pm_watch as W
now = datetime.now(timezone.utc); ev = P.fetch_window(["nfl"], 6, 30)
f = X.find_td("RJ Harvey", ev, now) or X.find_td("R.J. Harvey", ev, now)
print("XK", f and (f[0], f[1].get("slug"), str(f[2]), f[3], f[1].get("bestBid"), f[1].get("bestAsk"), W.real_cost(f[0], 5)))
