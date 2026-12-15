"""Cloud check of the Polymarket lookups the tracker depends on (settlement, price history, fee rate)."""
import json
from datetime import datetime
import polymarket_scanner as P
es = json.load(open("data/auto_log.json"))
want = [e for e in es if e.get("close_mid") is not None]
want += [b for b in json.load(open("data/my_bets.json")) if b.get("token") and b["id"] in ("over-212.5", "jaguars-6", "howard-ml")]
for e in want:
    s = int(datetime.fromisoformat(e["start"]).timestamp())
    try:
        h = P.http_json(f"https://data-api.polymarket.com/v2/prices-history?token_id={e['token']}&start={s - 5400}&end={s}&bucket_seconds=60").get("data", [])
        ct = int(datetime.fromisoformat(e["close_t"]).timestamp())
        near = min(h, key=lambda x: abs(x["timestamp"] - ct)) if h else None
        print("HIST", e["label"], len(h), "last", [((x["timestamp"] - s) // 60, x["price"], x["resolution_seconds"]) for x in h[-2:]], "| saved", e["close_mid"], (ct - s) // 60, "min | hist then", near and near["price"])
    except Exception as x:
        print("HIST ERR", e["label"], str(x)[:160])
for slug in ("nba-nyk-hou-2026-12-14", "nba-sas-cle-2026-12-15", "nfl-pit-jax-2026-12-15"):
    for ev in P.http_json(f"{P.GAMMA}/events?slug={slug}") or []:
        for m in (ev.get("markets") or [])[:3]:
            print("FEE", m.get("question"), {k: v for k, v in m.items() if "fee" in k.lower()})
        print("SUBS", slug, len(ev.get("markets") or []), sorted({str(m.get("sportsMarketType")) for m in ev.get("markets") or []})[:60])
