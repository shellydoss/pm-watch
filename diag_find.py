"""Free: what weather (and other low-fee) markets look like on Polymarket."""
import collections, json, urllib.parse
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P
now = datetime.now(timezone.utc); fm = lambda d: d.strftime("%Y-%m-%dT%H:%M:%SZ")
js = lambda x: json.loads(x) if isinstance(x, str) else (x or [])
def ev(tag, **k):
    out = []
    for i in range(12):
        b = P.http_json(f"{P.GAMMA}/events?" + urllib.parse.urlencode({"tag_slug": tag, "limit": 50, "offset": i * 50, **k}))
        out += b or []
        if not b or len(b) < 50: break
    return out
for tag in ("weather", "temperature", "daily-temperature", "highest-temperature", "economics", "inflation", "fed", "mentions", "culture"):
    try:
        o = ev(tag, active="true", closed="false"); c = ev(tag, closed="true", end_date_min=fm(now - timedelta(days=5)), end_date_max=fm(now))
    except Exception as e:
        print("TAG", tag, "ERR", str(e)[:100]); continue
    vol = sorted((float(e.get("volume") or 0) for e in c), reverse=True)
    fees = collections.Counter(json.dumps(m.get("feeSchedule")) for e in o for m in e.get("markets", []))
    print("TAG", tag, "open", len(o), "closed5d", len(c), "median vol", round(vol[len(vol) // 2]) if vol else 0, "fees", fees.most_common(3))
    if tag in ("weather", "daily-temperature", "temperature"):
        print("  TITLES", [e["title"] for e in o][:60])
shown = 0
for e in ev("weather", active="true", closed="false"):
    if "temperature" in e["title"].lower() and shown < 2:
        shown += 1
        print("EV", e["title"], e["slug"], e.get("endDate"), "vol", e.get("volume"), "liq", e.get("liquidity"), "rewards", [k for k in e if "reward" in k.lower()])
        print("DESC", (e.get("description") or "")[:900].replace("\n", " "))
        for m in e["markets"]:
            print("  MK", m.get("groupItemTitle"), m.get("question")[:90], "bid", m.get("bestBid"), "ask", m.get("bestAsk"), "vol", m.get("volumeNum"), "liq", m.get("liquidityNum"), "tick", m.get("orderPriceMinTickSize"), "min", m.get("orderMinSize"), "rew", m.get("rewardsMinSize"), m.get("rewardsMaxSpread"))
c = [e for e in ev("weather", closed="true", end_date_min=fm(now - timedelta(days=3)), end_date_max=fm(now)) if "temperature" in e["title"].lower()]
cities = collections.Counter(e["title"].split(" in ")[-1].split(" on ")[0] for e in c)
print("CITIES", len(cities), cities.most_common(70))
for u in ("https://historical-forecast-api.open-meteo.com/v1/forecast?latitude=40.78&longitude=-73.88&start_date=2026-12-10&end_date=2026-12-11&hourly=temperature_2m&temperature_unit=fahrenheit",
          "https://previous-runs-api.open-meteo.com/v1/forecast?latitude=40.78&longitude=-73.88&start_date=2026-12-10&end_date=2026-12-11&hourly=temperature_2m,temperature_2m_previous_day1&temperature_unit=fahrenheit",
          "https://ensemble-api.open-meteo.com/v1/ensemble?latitude=40.78&longitude=-73.88&hourly=temperature_2m&models=gfs_seamless&forecast_days=2",
          "https://mesonet.agron.iastate.edu/cgi-bin/request/daily.py?network=NY_ASOS&stations=LGA&year1=2026&month1=12&day1=10&year2=2026&month2=12&day2=13&vars=max_temp_f&format=csv"):
    try:
        import urllib.request
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": P.UA}), timeout=30).read().decode()
        print("WX OK", u[:60], len(r), r[:250].replace("\n", " "))
    except Exception as x: print("WX ERR", u[:60], str(x)[:100])
