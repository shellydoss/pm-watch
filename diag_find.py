"""Cloud check: shows how the watcher reads each account's latest posts. Sends nothing, saves nothing."""
import json, x_watch as X
st = json.load(open("data/x_state.json"))
for h, u in st["users"].items():
    for x in X.api(f"/users/{u['id']}/tweets", max_results=5, exclude="retweets,replies", **{"tweet.fields": "created_at,note_tweet"}).get("data") or []:
        b = (x.get("note_tweet") or {}).get("text") or x["text"]
        print("XK", h, x["created_at"], "| PARSED", X.parse(b), "|", b.replace("\n", " / ")[:350])
