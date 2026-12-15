"""Cloud check: how @NFLFirstTDs writes his picks (15 posts, 8 cents) and which touchdown markets Polymarket has. Sends nothing."""
import sys, json; sys.path.insert(0, "research")
import x_watch as X, polymarket_scanner as P
u = X.api("/users/by/username/NFLFirstTDs")["data"]["id"]
for x in X.api(f"/users/{u}/tweets", max_results=15, exclude="retweets,replies", **{"tweet.fields": "created_at,note_tweet,attachments"}).get("data") or []:
    b = (x.get("note_tweet") or {}).get("text") or x["text"]
    print("XK", x["created_at"], "media" if x.get("attachments") else "", "|", json.dumps(b, ensure_ascii=False)[:700])
from collections import Counter
c, ex = Counter(), {}
for e in P.fetch_window(["nfl"], 8, 24 * 7):
    for m in e.get("markets") or []:
        q = m.get("question") or ""
        if "touchdown" in q.lower() or "td" in (m.get("sportsMarketType") or "").lower():
            k = m.get("sportsMarketType"); c[k] += 1; ex.setdefault(k, []).append((e.get("slug"), q, m.get("slug"), m.get("outcomes"), m.get("bestBid"), m.get("bestAsk"), m.get("liquidityNum"), m.get("gameStartTime")))
print("XK TD", dict(c))
for k, l in ex.items():
    for z in l[:5]: print("XK  ", k, z)
