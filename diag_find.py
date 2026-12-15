"""Cloud check: how today's real capper cards match live Polymarket games. Sends nothing, saves nothing."""
import json
from datetime import datetime, timezone
import x_watch as X, pm_watch as W, polymarket_scanner as P
st = json.load(open("data/x_state.json"))
now = datetime.now(timezone.utc)
qs = P.parse_events(P.fetch_window(X.TAGS, 6, 36))
for h, u in st["users"].items():
    for x in X.api(f"/users/{u['id']}/tweets", max_results=5, exclude="retweets,replies", **{"tweet.fields": "created_at,note_tweet"}).get("data") or []:
        b = (x.get("note_tweet") or {}).get("text") or x["text"]
        log = []
        for r in X.handle_post(h, b, x["created_at"], qs, log, now, W.real_cost):
            print("XK", h, x["created_at"][5:16], r.replace("\n", " "))
        for e in log:
            print("XK    ->", e["label"], "=>", e["event"], e["team"], e["line"], e["ou"], e["start"][5:16])
