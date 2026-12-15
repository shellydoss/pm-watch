#!/usr/bin/env python3
"""Does copying top Polymarket sports traders work? For each trader: every game bet of $500+ before the start in the last 60 days,
the price 1-6 minutes after they reached $500 (what a copier could get; only 5-minute prices are kept past a week), the price at game start, and the result. Public data, read only.
Prints one ROW per bet; research/copy_traders_read.py turns the rows into a table."""
import json, random, re, time, urllib.error, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

D, G = "https://data-api.polymarket.com/v2", "https://gamma-api.polymarket.com"
DAYS, MIN_USD, PER, PAGES = 60, 500, 200, 24
NAMED = {"BreakTheBank": "0xf0318c32136c2db7fec88b84869aee6a1106c80c", "Soarin22": "0x84dbb7103982e3617704a2ed7d5b39691952aeeb", "Kch-Temp": "0x924379a79c64b77ad5816ad362122a5f6228658e",
         "primm": "0xd38b71f3e8ed1af71983e5c309eac3dfa9b35029", "Elaran1993": "0xb7271c112cbd83eb4c1ef1b554ff963604ae2a9d", "joblessfinalboss": "0xba389f76b0119aed07c53c9029852664bd97e406", "ndb1": "0xfea31bc088000ff909be1dfd8d0e3f2c7ef2d227"}


def g(u):
    for i in range(5):
        try:
            return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except urllib.error.HTTPError as e:
            if e.code in (400, 404, 410):
                return {}
        except Exception:
            pass
        time.sleep(1.5 * (i + 1))
    return {}


def trades(w, since):
    out, c = [], ""
    for _ in range(PAGES):
        d = g(f"{D}/activity?user={w}&type=TRADE&limit=500" + (f"&cursor={urllib.parse.quote(c)}" if c else ""))
        l = d.get("data") or []
        out += l
        c = (d.get("pagination") or {}).get("next_cursor")
        if not l or not c or l[-1]["timestamp"] < since:
            break
    return [x for x in out if x["timestamp"] >= since and re.search(r"-\d{4}-\d\d-\d\d", x.get("event_slug") or "")]


def hist(tok, a, b):
    return sorted((x["timestamp"], x["price"]) for x in (g(f"{D}/prices-history?token_id={tok}&start={a}&end={b}&bucket_seconds=300").get("data") or []) if 0 < x["price"] < 1)


def main():
    now, t0 = int(time.time()), time.time()
    since = now - DAYS * 86400
    who = {}
    for per, n in (("MONTH", 100), ("ALL", 50)):
        for x in g(f"{D}/leaderboard?category=SPORTS&timePeriod={per}&orderBy=PNL&limit={n}").get("data") or []:
            who.setdefault(x["user_id"], x.get("user_name") or x["user_id"][:10])
    for n, w in NAMED.items():
        who[w] = n
    print("XK traders", len(who))
    with ThreadPoolExecutor(16) as ex:
        tr = dict(zip(who, ex.map(lambda w: trades(w, since), who)))
    print("XK trades", sum(map(len, tr.values())), int(time.time() - t0), "s", flush=True)
    slugs = sorted({x["event_slug"] for l in tr.values() for x in l})
    def ev(b):
        return g(f"{G}/events?limit=50&" + "&".join("slug=" + urllib.parse.quote(x) for x in b)) or []
    start, pay, tag = {}, {}, {}
    with ThreadPoolExecutor(12) as ex:
        for l in ex.map(ev, [slugs[i:i + 20] for i in range(0, len(slugs), 20)]):
            for e in l if isinstance(l, list) else []:
                try:
                    start[e["slug"]] = int(datetime.fromisoformat((e.get("startTime") or e["markets"][0]["gameStartTime"]).replace("Z", "+00:00").replace(" ", "T").replace("+00", "+00:00") if not e.get("startTime") else e["startTime"].replace("Z", "+00:00")).timestamp())
                except Exception:
                    continue
                for m in e.get("markets") or []:
                    if m.get("closed"):
                        try:
                            pay.update(zip(json.loads(m["clobTokenIds"]), map(float, json.loads(m["outcomePrices"]))))
                        except Exception:
                            pass
    print("XK events", len(slugs), "with start", len(start), int(time.time() - t0), "s", flush=True)
    sig = []
    random.seed(1)
    for w, l in tr.items():
        pos, sides, done, mine = defaultdict(float), defaultdict(set), set(), []
        for x in sorted(l, key=lambda x: x["timestamp"]):
            s = start.get(x["event_slug"])
            if not s or x["timestamp"] > s - 900 or x["side"] != "BUY":
                continue
            k = x["condition_id"]
            pos[x["token_id"]] += x["usdc_size"]
            sides[k].add(x["token_id"])
            if pos[x["token_id"]] >= MIN_USD and k not in done and .1 <= x["price"] <= .9:
                done.add(k)
                mine.append((w, x, s))
        both = sum(len(sides[k]) > 1 for k in done) / max(1, len(done))
        print("XK WHO", json.dumps([w, who[w], len(l), len(mine), round(both, 2), min((x["timestamp"] for x in l), default=0)]))
        mine = [m for m in mine if m[2] < now and m[1]["token_id"] in pay]
        if len(mine) >= 20:
            sig += random.sample(mine, min(PER, len(mine)))
    print("XK signals", len(sig), flush=True)
    def look(m):
        w, x, s = m
        t, tok = x["timestamp"], x["token_id"]
        h = hist(tok, t - 3600, t + 1500)
        a = [p for q, p in h if q <= t - 300]
        b = [p for q, p in h if t + 60 <= q <= s - 300]
        c = [p for q, p in hist(tok, s - 10800, s) if q <= s - 300]
        return [w[:10], x["slug"], t, s, x["price"], a[-1] if a else None, b[0] if b else None, c[-1] if c else None, pay[tok], tok[:12]]
    with ThreadPoolExecutor(24) as ex:
        for r in ex.map(look, sig):
            print("XK ROW", json.dumps(r, separators=(",", ":")))
    print("XK done", int(time.time() - t0), "s")


if __name__ == "__main__":
    main()
