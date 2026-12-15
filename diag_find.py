"""Cloud dry run of one real scan (NBA only, no phone alerts, nothing saved). Costs about 3-6 odds credits."""
import json, os
import pm_watch as W, polymarket_scanner as P
W.main(["--odds-key", os.environ["ODDS_KEY"].strip(), "--once", "--state", "/tmp/s.json", "--autolog", "/tmp/a.json", "--unit-dollars", "5",
        "--held", "data/my_bets.json", "--max-hours", "26", "--alert-hours", "26", "--sports", "basketball_nba", "--heartbeat-hours", "0"])
s = json.load(open("/tmp/s.json"))
print("DRY", s["bud"], s["tally"], "credits", s["credits"])
for r in s["refs"]:
    print("DRY ref", r["away"], "@", r["home"], r["src"], r["totals"][:3], {k: v[:2] for k, v in r["spreads"].items()})
if os.path.exists("/tmp/a.json"):
    for e in json.load(open("/tmp/a.json")):
        print("DRY log", e["kind"], e["event"], e["label"], e["entry_ask"], "fair", e["fair"], "edge", e["edge"], e.get("sent_u"))
