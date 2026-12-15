"""Cloud check: does the odds feed carry Pinnacle alternate lines? (about 5 credits)"""
import os, urllib.parse
from datetime import datetime, timezone
import polymarket_scanner as P
k = os.environ["ODDS_KEY"].strip()
print("now", datetime.now(timezone.utc))
for sk in ("basketball_nba", "icehockey_nhl", "americanfootball_nfl"):
    ev = P.http_json(f"{P.ODDS}/sports/{sk}/events/?apiKey={k}")
    print("EV", sk, [(e["commence_time"], e["away_team"], e["home_team"]) for e in ev[:8]])
    if sk == "basketball_nba":
        e = next(x for x in ev if "Cavaliers" in x["home_team"] or "Trail" in x["home_team"])
        q = urllib.parse.urlencode({"apiKey": k, "bookmakers": "pinnacle", "markets": "h2h,spreads,totals,alternate_spreads,alternate_totals", "oddsFormat": "decimal"})
        o = P.http_json(f"{P.ODDS}/sports/{sk}/events/{e['id']}/odds?{q}")
        print("COST", P.HDR)
        for b in o["bookmakers"]:
            for m in b["markets"]:
                print("MK", b["key"], m["key"], m.get("last_update"), [(x["name"], x.get("point"), x["price"]) for x in m["outcomes"]][:30])
