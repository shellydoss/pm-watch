"""Cloud check: the two watched accounts' real posts run through the live code, plus a first-TD price lookup. Sends and saves nothing."""
from datetime import datetime, timezone, timedelta
import x_watch as X, pm_watch as W, polymarket_scanner as P
now = datetime.now(timezone.utc); ev = P.fetch_window(X.TAGS, 6, 72); qs = P.parse_events(ev)
for h, n in X.WATCH.items():
    u = X.api(f"/users/by/username/{h}")["data"]["id"]
    for x in X.api(f"/users/{u}/tweets", max_results=8, exclude="retweets,replies", **{"tweet.fields": "created_at,note_tweet"}).get("data") or []:
        b = (x.get("note_tweet") or {}).get("text") or x["text"]; r = X.handle_post(n, b, x["created_at"], qs, [], now, W.real_cost, ev)
        print("XK", h, x["created_at"][5:16], repr(b[:60]), "=>", r or "no text sent")
for p in ("Christian McCaffrey", "George Kittle", "Justin Herbert"):
    f = X.find_td(p, ev, now + timedelta(hours=20)); print("XK TD", p, f and (f[1]["slug"], str(f[2]), f[3], W.real_cost(f[0], 5)))
