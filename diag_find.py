"""Cloud research probe: payout rules and formats of the market types Kalshi and Polymarket share. Read only."""
import json, re, time, urllib.request, urllib.parse
import polymarket_scanner as P, kalshi as K
def g(u):
    for i in range(4):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read())
        except Exception as e: err = str(e)[:100]; time.sleep(1 + i)
    return {"err": err}
ser = {x["ticker"]: x for x in g(K.BASE + "/series?category=Sports").get("series") or []}
pat = r"^KX(NBA|NFL|NCAAMB|NCAAWB|NCAAF|NHL)(1H|2H|1Q|TEAM|PTS|REB|AST|3PT|TD|FIRSTTD|ANYTD|2TD|PASS|REC|RUSH|GOAL|SOG|PRA|STL|BLK|SAVES|GAME|P1)"
print("XK S", [t for t in sorted(ser) if re.match(pat, t)])
print("XK SOC", [t for t in sorted(ser) if t.endswith("GAME") and "occer" in json.dumps(ser[t].get("tags") or [])])
print("XK TEN", [(t, ser[t].get("title")) for t in sorted(ser) if re.search("MATCH$|FIGHT$", t)][:60])
for t in ("KXNCAAF1HSPREAD", "KXNBA1HTOTAL", "KXNBA1HSPREAD", "KXNCAAFTEAMTOTAL", "KXNFLTEAMTOTAL", "KXNHLTEAMTOTAL", "KXNBAPTS", "KXNBAREB", "KXNBA3PT", "KXNFLTD", "KXNFLFIRSTTD", "KXNHLGOAL", "KXEPLGAME", "KXEPLTOTAL", "KXEPLSPREAD", "KXEPLBTTS", "KXNFLPASSYDS", "KXNFLRECYDS", "KXNFLRSHYDS"):
    m = (g(K.BASE + f"/markets?series_ticker={t}&status=open&limit=1000").get("markets") or [])
    print("XK R", t, len(m), m and [m[0]["ticker"], m[0].get("yes_sub_title"), m[0].get("floor_strike"), m[0].get("strike_type"), m[0].get("occurrence_datetime") or m[0].get("expected_expiration_time"), (m[0].get("rules_primary") or "")[:350], (m[0].get("rules_secondary") or "")[:900]])
ev = P.fetch_window(["nba", "nfl", "cfb", "nhl", "epl", "soccer"], 12, 120, 50); seen = {}
for e in ev:
    sp = (e.get("slug") or "").split("-")[0]
    for m in e.get("markets") or []:
        k = (sp if sp in ("nba", "nfl", "cfb", "nhl", "epl") else "soccer", m.get("sportsMarketType"))
        seen.setdefault(k, [0, None]); seen[k][0] += 1
        if not seen[k][1] and not m.get("closed"): seen[k][1] = (e["slug"], m.get("slug"), m.get("question"), m.get("line"), m.get("outcomes"), m.get("groupItemTitle"), (m.get("description") or "")[:650])
for k, v in sorted(seen.items(), key=lambda z: (z[0][0], -z[1][0])): print("XK PM", k, v[0], v[1])
