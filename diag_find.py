"""Cloud dry run of one real scan (college, no phone alerts, nothing saved). Costs at most about 8 odds credits."""
import json, os, time
import pm_watch as W
t = time.time()
W.main(["--odds-key", os.environ["ODDS_KEY"].strip(), "--once", "--state", "/tmp/s.json", "--autolog", "/tmp/a.json", "--unit-dollars", "5",
        "--held", "data/my_bets.json", "--max-hours", "26", "--alert-hours", "26", "--sports", "basketball_ncaab", "--tags", "ncaa-basketball",
        "--pages", "6", "--heartbeat-hours", "0", "--min-credits", "140"])
s = json.load(open("/tmp/s.json"))
print("DRY secs", round(time.time() - t), s["bud"], s["tally"], "credits", s["credits"], "refs", len(s["refs"]))
if os.path.exists("/tmp/a.json"):
    for e in json.load(open("/tmp/a.json")):
        print("DRY log", e["kind"], e["event"], "|", e["label"], e["entry_ask"], "fair", e["fair"], "edge", e["edge"], "safe", e["safe"], "depth", e["depth"], e.get("sent_u"), e.get("pin"))
