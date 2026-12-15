"""Cloud check: one full live scan with alerts off and throwaway files, timed."""
import os, shutil, subprocess, time, sys, re
shutil.copytree("data", "/tmp/data")
env = {k: v for k, v in os.environ.items() if k not in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT", "X_BEARER", "ODDS_KEY")}
for i in range(2):
    t = time.time()
    r = subprocess.run([sys.executable, "pm_watch.py", "--once", "--odds-key", "none", "--state", "/tmp/state.json", "--autolog", "/tmp/data/auto_log.json", "--unit-dollars", "5", "--held", "/tmp/data/my_bets.json", "--max-hours", "24",
        "--sports", "basketball_ncaab,basketball_nba,americanfootball_nfl", "--tags", "ncaa-basketball,nba,nfl", "--pages", "6"], env=env, capture_output=True, text=True)
    print("XK scan", r.returncode, round(time.time() - t), "s"); print("\n".join("XK   " + l for l in (r.stdout + r.stderr).splitlines()[-30:]))
print("XK files", os.listdir("/tmp/data"))
for f in ("unders_test.json", "kalshi_test.json"):
    if os.path.exists("/tmp/data/" + f): print("XK", f, open("/tmp/data/" + f).read()[:1500].replace("\n", " "))
