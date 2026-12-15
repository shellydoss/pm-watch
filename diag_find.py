"""Cloud research probe: how far back do prices and trades go? Read only."""
import sys, json, time, urllib.request, urllib.error; sys.path.insert(0, "research")
import copy_traders as C
def g(u):
    try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
    except urllib.error.HTTPError as e: return {"err": e.code, "body": e.read().decode()[:250]}
now = int(time.time()); l = []
for w in ("0xd38b71f3e8ed1af71983e5c309eac3dfa9b35029", "0x84dbb7103982e3617704a2ed7d5b39691952aeeb"):
    l += [x for x in C.trades(w, now - 60 * 86400) if x["usdc_size"] > 200 and x["timestamp"] < now - 15 * 86400][:200:70]
for x in l:
    t, tok, k = x["timestamp"], x["token_id"], x["condition_id"]
    print("XK", x["slug"], (now - t) // 86400, "days old", x["price"])
    for b in (60, 300, 600, 900, 1800, 3600, 21600):
        h = g(f"{C.D}/prices-history?token_id={tok}&start={t-7200}&end={t+7200}&bucket_seconds={b}"); print("XK  bucket", b, len(h.get("data") or []), h.get("body", ""), (h.get("data") or [0])[:2])
    for q in (f"condition_id={k}&start={t}&end={t+900}&limit=5", f"market={k}&start={t}&end={t+900}&limit=5", f"token_id={tok}&start={t}&end={t+900}&limit=5", f"condition_id={k}&limit=3"):
        h = g(f"{C.D}/trades?{q}"); m = h.get("data") or []; print("XK  trades", q.split("=")[0], len(m), h.get("body", ""), [(y.get("timestamp", 0) - t, y.get("side"), y.get("price"), y.get("size"), y.get("outcome")) for y in m][:4])
