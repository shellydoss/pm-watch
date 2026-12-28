"""pm_watch.py -- repeat the taker scan every few minutes and push a phone alert when a BET appears.
Alerts go through ntfy.sh (free): install the 'ntfy' app, subscribe to your private topic name.
  python3 pm_watch.py --odds-key KEY --ntfy my-secret-topic-123
  python3 pm_watch.py --odds-key KEY --ntfy my-secret-topic-123 --ntfy-test      (sends one test alert)
"""
import argparse, contextlib, io, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta
import polymarket_scanner as P

SPORTS = ("basketball_nba,americanfootball_nfl,icehockey_nhl,baseball_mlb,basketball_ncaab,americanfootball_ncaaf,"
          "soccer_epl,soccer_spain_la_liga,soccer_italy_serie_a,soccer_germany_bundesliga,soccer_france_ligue_one,"
          "soccer_usa_mls,soccer_uefa_champs_league,mma_mixed_martial_arts,basketball_wnba,basketball_euroleague")
TAGS = "nba,nfl,nhl,mlb,mls,soccer,ufc,mma,games"
BOOKS = "pinnacle,draftkings,fanduel,betmgm,caesars"


def fmt(d):
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def ntfy(topic, title, body, priority="default"):
    req = urllib.request.Request("https://ntfy.sh/" + topic, data=body.encode("utf-8"),
                                 headers={"Title": title.encode("ascii", "replace").decode(), "Priority": priority,
                                          "Tags": "chart_with_upwards_trend", "User-Agent": P.UA})
    urllib.request.urlopen(req, timeout=15).read()


def telegram(token, chat, text):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data, headers={"User-Agent": P.UA})
    urllib.request.urlopen(req, timeout=15).read()


def census(events):
    """Free, Polymarket-only: what market types exist and how deep they are."""
    out = {}
    for ev in events:
        sub = " - " in (ev.get("title") or "")
        for m in ev.get("markets", []):
            t = (m.get("sportsMarketType") or "other").lower()
            if sub and t in ("moneyline", "spreads", "totals"):
                t = "sub:" + t
            try:
                liq = float(m.get("liquidityNum") or m.get("liquidity") or 0)
            except Exception:
                liq = 0.0
            d = out.setdefault(t, {"n": 0, "liq": 0.0, "ex": ""})
            d["n"] += 1
            d["liq"] += liq
            if not d["ex"] and t not in ("moneyline", "spreads", "totals"):
                d["ex"] = (m.get("question") or "")[:70]
    return out


def census_text(c):
    if not c:
        return ""
    rows = sorted(c.items(), key=lambda kv: -kv[1]["n"])
    lines = ["Polymarket markets (24h peak): type, count, avg liquidity"]
    for t, d in rows[:12]:
        lines.append(f"- {t}: {d['n']}, ${d['liq'] / max(d['n'], 1):,.0f}" + (f"  e.g. {d['ex']}" if d["ex"] else ""))
    return "\n".join(lines)


def size_units(r):
    """Provisional unit size by edge tier (flat 1u until the leaderboard shows bigger edges really win more)."""
    e = r["edge"]
    u = 0.5 if e < 0.02 else (1.0 if e < 0.04 else 1.5)
    d = r.get("depth_usd", float("inf"))
    note = ""
    if d != float("inf") and d < 100:
        u, note = min(u, 0.5), " (thin book: keep it small)"
    return u, note


def market_class(mtype):
    """Moneyline and spread are the same bet (who wins), so they share one slot; totals get the other."""
    return "total" if mtype == "total" else "side"


def game_key(event, start):
    return f"{event}|{start.isoformat() if start else ''}"


def held_units(path, event, start, unit_dollars):
    """{'side': u, 'total': u, 'other': u} you already hold on this game (unsettled bets in my_bets.json)."""
    out = {}
    try:
        bets = json.load(open(path)) if path else []
    except Exception:
        return out
    for b in bets:
        if b.get("payout") is not None or not b.get("event") or b["event"].lower() not in event.lower():
            continue
        bs = P.parse_time(b.get("start"))
        if bs and start and abs((bs - start).total_seconds()) > 12 * 3600:
            continue        # same teams, different game
        c = {"ml": "side", "spread": "side", "total": "total"}.get(b.get("mtype"), "other")
        out[c] = out.get(c, 0) + ((b["stake"] / unit_dollars) if b.get("stake") and unit_dollars else 1.0)
    return out


def pick_alerts(rows, info, sent, held, hurdle, min_safe, min_depth, game_cap):
    """Best qualifying side and best qualifying total per game, sized so the game stays within game_cap units.
    info: token -> (market type, start). sent: game key -> {slot: units already alerted}. held(event, start) -> {slot: units}."""
    best = {}
    for r in rows:
        if r["token"] not in info or r["edge"] < hurdle or r["safe"] < min_safe or r.get("depth_usd", 0) < min_depth:
            continue
        mtype, start = info[r["token"]]
        k = (game_key(r["event"], start), market_class(mtype))
        if k not in best or r["safe"] > best[k][0]["safe"]:
            best[k] = (r, start)
    used, out = {}, []
    for (g, slot), (r, start) in sorted(best.items(), key=lambda kv: -kv[1][0]["safe"]):
        if g not in used:
            h, s = held(r["event"], start), sent.get(g, {})
            # an alert you took shows up in both, so count the larger, not the sum
            used[g] = {c: max(h.get(c, 0), s.get(c, 0)) for c in set(h) | set(s)}
        if slot in used[g]:
            continue        # this market already has its one bet
        u, note = size_units(r)
        room = int((game_cap - sum(used[g].values())) * 2 + 1e-9) / 2
        if room < 0.5:
            continue
        if u > room:
            u, note = room, note + f" (trimmed to stay within {game_cap:g}u on this game)"
        used[g][slot] = u
        out.append((r, g, slot, u, note))
    return out


def triggers(rows, info, sent, held, now, a):
    """Cheap first look (may use estimated lines): best-looking row per game and market that is still open to us."""
    best = {}
    for r in rows:
        q = info.get(r["token"])
        if not q or not q.start or r["edge"] < a.hurdle or r["safe"] < -0.02 or "pinnacle" not in r["src"] or r.get("depth_usd", 0) < a.min_depth:
            continue
        if not now < q.start <= now + timedelta(hours=a.alert_hours):
            continue
        g, slot = game_key(r["event"], q.start), market_class(q.mtype)
        if slot in sent.get(g, {}) or slot in held(r["event"], q.start):
            continue
        if (g, slot) not in best or r["safe"] > best[(g, slot)]["safe"]:
            best[(g, slot)] = r
    return sorted(((g, s, r) for (g, s), r in best.items()), key=lambda x: -x[2]["safe"])


def real_cost(token, usd=25.0):
    """Average price actually paid to buy `usd` of this share right now, from the live order book, or None if there isn't enough."""
    try:
        asks = sorted(P.book(token)[1])
    except Exception:
        return None
    sh = spent = 0.0
    for p, s in asks:
        take = min(s, (usd - spent) / p)
        sh, spent = sh + take, spent + take * p
        if spent >= usd - 1e-6:
            return spent / sh
    return None


def kalshi_lag(path, events, data, seen, now, gap=0.015, hours=8, more=()):
    """Paper test: Polymarket's real buying price, fee included, is at least `gap` below Kalshi's price on two scans in a row.
    Best line per market per game, logged once. `more` = extra markets from kalshi_more, kept as their own test. Returns newly logged entries."""
    import kalshi as KA
    try:
        log = json.load(open(path)) if os.path.exists(path) else []
    except Exception:
        return []
    have, cache, best, hot = {e["slot"] for e in log}, {}, {}, {}
    todo = [(q, None, {}, 25, .0201) for q in P.parse_events(events) + KA.esports_quotes(events) if q.mtype in ("ml", "spread", "total")]
    todo += [(q, k, det, 10, .0301) for q, k, det in more]
    for q, k, det, usd, wide in todo:
        if not q.start or not timedelta(minutes=3) < q.start - now <= timedelta(hours=hours) or not .2 <= q.ask <= .8:
            continue
        slot = game_key(q.event, q.start) + "|" + (market_class(q.mtype) if k is None else q.slot)
        if slot in have:
            continue
        new_kind = k is not None
        k = k if new_kind else KA.price(q, data, cache, det)
        if not k or k[1] - k[0] > wide or (k[0] + k[1]) / 2 - P.buy_cost(q.ask) < gap:
            continue
        hot[q.token] = time.time()
        if time.time() - seen.get(q.token, 0) > 300:
            continue            # first sighting: wait for the next scan, most one-minute gaps are glitches
        c = real_cost(q.token, usd)
        if new_kind:
            det = dict(det, group="new", kind=q.mtype)
        e = (k[0] + k[1]) / 2 - P.buy_cost(c) if c else -1
        if e >= gap and (slot not in best or e > best[slot][0]):
            best[slot] = (e, q, c, k, det)
    seen.clear()
    seen.update(hot)
    new = [{"id": q.token, "token": q.token, "slot": slot, "label": getattr(q, "text", None) or P.label(q), "event": q.event, "slug": q.slug, "start": q.start.isoformat(),
            "entry_ask": round(c, 4), "kalshi": round((k[0] + k[1]) / 2, 4), "edge": round(e, 4), "sport": q.slug.split("-")[0], "t": now.isoformat(), **det} for slot, (e, q, c, k, det) in best.items()]
    if new:
        json.dump(log + new, open(path, "w"), indent=1)
    return new


def log_unders(path, more, now):
    """Paper test: people overpay for player overs, so buy the under when it costs about what Kalshi says it's worth (within 3c, fee included).
    Best-priced line per player per game, last 90 minutes, $10 at the real ask."""
    try:
        log = json.load(open(path)) if os.path.exists(path) else []
    except Exception:
        return
    have, best = {e["slot"] for e in log}, {}
    for q, k, det in more:
        if not q.slot.startswith("prop ") or not .2 <= q.ask <= .8 or k[1] - k[0] > .0401 or P.buy_cost(q.ask) - (k[0] + k[1]) / 2 > .03:
            continue
        slot = game_key(q.event, q.start) + "|" + q.slot
        if slot in have:
            continue
        c = real_cost(q.token, 10)
        e = (k[0] + k[1]) / 2 - P.buy_cost(c) if c else -1
        if e >= -.03 and (slot not in best or e > best[slot][0]):
            best[slot] = (e, q, c, k, det)
    if best:
        log += [{"id": q.token, "token": q.token, "slot": s, "label": q.text, "event": q.event, "slug": q.slug, "start": q.start.isoformat(), "entry_ask": round(c, 4),
                 "kalshi": round((k[0] + k[1]) / 2, 4), "kind": q.mtype, "sport": q.slug.split("-")[0], "t": now.isoformat(), **det} for s, (e, q, c, k, det) in best.items()]
        json.dump(log, open(path, "w"), indent=1)


def log_favorites(path, events, now):
    """Paper test: what if you bought every college favorite at 90-97c just before tip-off? Logs the real cost of $100."""
    try:
        log = json.load(open(path)) if os.path.exists(path) else []
    except Exception:
        return
    have, ch = {e["id"] for e in log}, False
    for q in P.parse_events(events):
        if q.mtype != "ml" or not q.slug.startswith("cbb-") or q.token in have or not q.start or not .88 <= q.ask <= .98:
            continue
        if not timedelta(0) < q.start - now <= timedelta(minutes=12):
            continue
        try:
            asks = P.book(q.token)[1]
        except Exception:
            continue
        need, sh, usd = 100.0, 0.0, 0.0
        for p, s in sorted(asks):
            take = min(s, (need - usd) / p)
            sh, usd = sh + take, usd + take * p
            if usd >= need - 1e-6:
                break
        if usd < need - 1e-6 or not .90 <= usd / sh <= .97:
            continue
        log.append({"id": q.token, "token": q.token, "label": f"{q.team or q.side} ML", "event": q.event, "slug": q.slug,
                    "start": q.start.isoformat(), "entry_ask": round(usd / sh, 4), "t": now.isoformat()})
        ch = True
    if ch:
        json.dump(log, open(path, "w"), indent=1)


def ladder_prob(lad, pin):
    """Pinnacle's fair probability for exactly this bet, or None if it doesn't post that line."""
    if pin["mtype"] == "total":
        p = next((f for pt, f in lad["totals"] if abs(pt - pin["line"]) < 1e-6), None)
        return None if p is None else (p if pin["ou"] == "over" else 1 - p)
    if pin["mtype"] == "spread":
        t = P.M.closest(pin["team"], list(lad["spreads"]))
        return next((f for pt, f in lad["spreads"].get(t, []) if abs(pt - pin["line"]) < 1e-6), None)
    t = P.M.closest(pin["team"], list(lad["h2h"]))
    return lad["h2h"].get(t)


def month_days_left(now):
    nxt = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=timezone.utc)
    return max((nxt - now).total_seconds() / 86400, 1.0)


def max_price(fair, rate=P.SPORTS_TAKER_RATE, keep=0.01):
    """Highest whole-cent price that still leaves 1c of edge after the fee."""
    c = [p / 100 for p in range(1, 100) if P.buy_cost(p / 100, rate) <= fair - keep + 1e-9]
    return max(c) if c else 0.0


def mark_sent(path, r, u, extra=None):
    """Flag the logged entry as an alert that was really sent, so results can be judged separately."""
    try:
        log = json.load(open(path))
        for e in log:
            if e["id"] == r["token"]:
                e.update(sent_u=u, sent_ask=r["ask"], sent_bid=r.get("bid"), sent_fair=round(r["fair"], 4),
                         sent_t=datetime.now(timezone.utc).isoformat(), **(extra or {}))
        json.dump(log, open(path, "w"), indent=1)
    except Exception as e:
        print("  mark_sent failed:", str(e)[:80])


def auto_text(path):
    try:
        import track_bets as T
        if not path:
            return ""
        return T.scorecard_from(os.path.dirname(path) or ".") + (("\n\n" + T.auto_summary(json.load(open(path)))) if os.path.exists(path) else "")
    except Exception:
        return ""


def model_status(path, name="Model alerts"):
    """(passed, text) for the model's own test, shown on every alert."""
    try:
        import track_bets as T
        es = json.load(open(path))
        g = T.grade(T.test_groups(es, [])[name] if name == "Model alerts" else T.test_groups([], [], es)[name])
        return g["status"].startswith("PASS"), f"Test {g['n']}/{T.NEED_N}: {T.WORDS[g['status']]}"
    except Exception:
        return False, "Test: still testing, bet $0"


def autolog(path, rows, events, hurdle, now):
    """Record every BET/LEAN the first time it appears (entry price = ask then; upgraded to BET price if it later becomes a BET)."""
    if not path or not rows:
        return
    try:
        log = json.load(open(path))
    except Exception:
        log = []
    byid = {e["id"]: e for e in log}
    toks = {q.token: q for q in P.parse_events(events)}
    ch = False
    for r in rows:
        q = toks.get(r["token"])
        if not q or not q.start or q.start <= now:
            continue
        kind = "BET" if (r["safe"] > 0 and r["edge"] >= hurdle) else "LEAN"
        e = byid.get(r["token"])
        d = r.get("depth_usd", 0)
        rec = {"id": r["token"], "kind": kind, "label": r["label"], "event": r["event"], "token": r["token"],
               "slug": q.slug, "start": q.start.isoformat(), "entry_ask": r["ask"], "all_in": round(r["all_in"], 4),
               "fair": round(r["fair"], 4), "edge": round(r["edge"], 4), "safe": round(r["safe"], 4),
               "depth": 0 if d == float("inf") else round(d), "t": now.isoformat()}
        if not e:
            log.append(rec)
            byid[rec["id"]] = rec
            ch = True
        elif e["kind"] == "LEAN" and kind == "BET" and e.get("payout") is None:
            e.update(rec)
            ch = True
    if ch:
        json.dump(log, open(path, "w"), indent=1)


def summarize(hist, hours=24):
    cut = time.time() - hours * 3600
    h = [x for x in hist if x["t"] >= cut]
    if not h:
        return "No scans with sportsbook data in the last %d hours (no games, or credits paused)." % hours
    n = len(h)
    cnt = lambda pts: sum(1 for x in h if x["e"] >= pts / 100)
    best = max(h, key=lambda x: x["e"])
    pos = cnt(0.5)
    lines = [f"Last {hours}h: {n} scans with sportsbook data.",
             f"Positive taker edge (0.5+ pts): {pos} scans ({100 * pos // n}%).",
             f"Edge 1+ pts: {cnt(1)}   2+ pts: {cnt(2)}   3+ pts: {cnt(3)}",
             f"BET-level (edge beats model error): {sum(1 for x in h if x['bet'])} scans."]
    if best["e"] > 0:
        lines.append(f"Best edge seen: {best['e'] * 100:+.1f} pts ({best['l']}), safe {best['s'] * 100:+.1f}.")
    return "\n".join(lines)


def active_sports(key, wanted, hours):
    """Free endpoints (/sports, /events): keep only leagues in season that have a game in the window."""
    try:
        live = {s["key"] for s in P.http_json(f"{P.ODDS}/sports/?apiKey={key}") if s.get("active")}
    except Exception as e:
        print("  /sports failed:", str(e)[:100])
        return wanted
    now, out = datetime.now(timezone.utc), []
    for sk in wanted:
        if sk not in live:
            continue
        q = urllib.parse.urlencode({"apiKey": key, "commenceTimeFrom": fmt(now), "commenceTimeTo": fmt(now + timedelta(hours=hours))})
        try:
            ev = P.http_json(f"{P.ODDS}/sports/{sk}/events?{q}")
        except Exception:
            ev = [1]
        if ev:
            out.append(sk)
    return out


def _enc(refs):
    out = []
    for r in refs:
        d = dict(r)
        d["start"] = r["start"].isoformat() if r.get("start") else None
        out.append(d)
    return out


def _dec(refs):
    out = []
    for r in refs:
        d = dict(r)
        d["start"] = P.parse_time(r.get("start"))
        out.append(d)
    return out


def credits():
    v = P.HDR.get("x-requests-remaining")
    try:
        return float(v)
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--odds-key", required=True)
    ap.add_argument("--ntfy", help="your private ntfy topic name")
    ap.add_argument("--ntfy-test", action="store_true", help="send one test alert on every configured channel")
    ap.add_argument("--tg-token", default="", help="Telegram bot token (optional second alert channel)")
    ap.add_argument("--tg-chat", default="", help="Telegram chat id")
    ap.add_argument("--once", action="store_true", help="scan once and exit")
    ap.add_argument("--summary-now", action="store_true", help="send the 24h edge summary now and exit")
    ap.add_argument("--state", help="JSON file that remembers sportsbook prices and sent alerts between runs (for cloud/cron use)")
    ap.add_argument("--interval", type=float, default=5, help="minutes between Polymarket scans (free)")
    ap.add_argument("--ref-minutes", type=float, default=30, help="minutes between sportsbook refreshes (costs credits)")
    ap.add_argument("--min-credits", type=float, default=10, help="stop refreshing sportsbook odds below this")
    ap.add_argument("--heartbeat-hours", type=float, default=4)
    ap.add_argument("--sports", default=SPORTS); ap.add_argument("--tags", default=TAGS); ap.add_argument("--books", default=BOOKS)
    ap.add_argument("--pages", type=int, default=3); ap.add_argument("--max-hours", type=float, default=48)
    ap.add_argument("--min-liq", type=float, default=5000); ap.add_argument("--max-spread", type=float, default=0.05)
    ap.add_argument("--held", default="", help="my_bets.json: no second alert on a market you already hold")
    ap.add_argument("--unit-dollars", type=float, default=0.0, help="dollars per 1u, shown in alerts")
    ap.add_argument("--autolog", default="", help="JSON file that records every BET/LEAN for CLV tracking")
    ap.add_argument("--hurdle", type=float, default=0.015); ap.add_argument("--z", type=float, default=1.0)
    ap.add_argument("--min-safe", type=float, default=0.005, help="alert only if edge beats model error by this much")
    ap.add_argument("--min-depth", type=float, default=100, help="alert only if this many dollars can be bought at the edge")
    ap.add_argument("--game-cap", type=float, default=1.5, help="max units across all bets on one game")
    ap.add_argument("--max-ref-age", type=float, default=15, help="never alert on sportsbook prices older than this many minutes")
    ap.add_argument("--alert-hours", type=float, default=8, help="only alert on games starting within this many hours")
    ap.add_argument("--kalshi-min", type=float, default=0.005, help="Kalshi's price must be at least this much above Polymarket's ask")
    ap.add_argument("--max-edge", type=float, default=0.07, help="skip edges bigger than this: almost always news or a data error")
    ap.add_argument("--max-drop", type=float, default=1.0, help="skip if this share's price fell this much in the last hour. Off: past games show drops do not continue")
    a = ap.parse_args(argv)
    if a.ntfy:
        a.ntfy = a.ntfy.strip()
    a.tg_token, a.tg_chat = (a.tg_token or "").strip(), (a.tg_chat or "").strip()
    a.rate, a.kelly, a.live = P.SPORTS_TAKER_RATE, 0.25, False
    wanted, tags = [s for s in a.sports.split(",") if s], [t for t in a.tags.split(",") if t]

    def alert(title, body, prio="default"):
        print(f"  ALERT: {title} | {body.replace(chr(10), ' | ')}")
        if a.ntfy:
            try:
                ntfy(a.ntfy, title, body, prio)
            except Exception as e:
                print("  (ntfy send failed:", str(e)[:80] + ")")
        if a.tg_token and a.tg_chat and prio != "min":
            try:
                telegram(a.tg_token, a.tg_chat, title + "\n" + body)
            except Exception as e:
                print("  (telegram send failed:", type(e).__name__, str(e)[:60].replace(a.tg_token, "***") + ")")

    if a.ntfy_test:
        alert("PM watch test", "If you can read this on your phone, alerts work.")
        return

    st = {}
    if a.state and os.path.exists(a.state):
        try:
            st = json.load(open(a.state))
        except Exception:
            st = {}
    refs = [r for r in _dec(st.get("refs", [])) if r.get("sk") and r.get("id") and r.get("got")]
    pulled = st.get("pulled", {})            # league -> time of last full pull
    checked = {k: v for k, v in st.get("checked", {}).items() if time.time() - v[0] < 86400}
    bud = st.get("bud", {})                  # credits spent today against a daily allowance
    tally = st.get("tally", {})              # why alerts were or weren't sent, for the daily summary
    last_ping = st.get("last_ping", 0)
    kseen = st.get("kseen", {})              # tokens that looked cheap against Kalshi on the last scan
    sent = {k: v for k, v in st.get("sent", {}).items() if time.time() - v["t"] < 4 * 86400}   # one alert per market per game
    fails, scans, last_hb = st.get("fails", 0), st.get("scans", 0), st.get("last_hb", time.time())
    warned_low = st.get("warned_low", False)
    hist, last_sum, cen = st.get("hist", []), st.get("last_sum", 0), st.get("cen", {})

    def checks_text():
        return "Checks since last summary: " + (", ".join(f"{k} {v}" for k, v in sorted(tally.items(), key=lambda kv: -kv[1])) or "none")

    if a.summary_now:
        alert("PM daily summary", auto_text(a.autolog) + "\n\n" + checks_text() + "\n\n" + summarize(hist) + "\n\n" + census_text(cen), "default")
        return
    if "credits" in st:
        P.HDR["x-requests-remaining"] = str(st["credits"])

    def save():
        if not a.state:
            return
        json.dump({"refs": _enc(refs), "pulled": pulled, "checked": checked, "bud": bud, "tally": tally, "last_ping": last_ping, "kseen": kseen, "sent": sent, "fails": fails, "scans": scans,
                   "last_hb": last_hb, "warned_low": warned_low, "credits": credits(),
                   "hist": hist[-6000:], "last_sum": last_sum, "cen": cen}, open(a.state, "w"))
    print(f"Watching every {a.interval:g} min. Odds credits are paced to last the month. Ctrl-C to stop.")

    def count(k):
        tally[k] = tally.get(k, 0) + 1

    def budget(now):
        """Credits still allowed today. The day rolls over at 10:00 UTC, when US games are done."""
        nonlocal last_ping, warned_low
        if time.time() - last_ping > 3600:      # free call: learns the true balance, including the monthly reset
            last_ping = time.time()
            try:
                P.http_json(f"{P.ODDS}/sports/?apiKey={a.odds_key}")
            except Exception as e:
                print("  credit check failed:", type(e).__name__)
        c = credits()
        if c is None:
            return 0.0
        day = (now - timedelta(hours=10)).strftime("%Y-%m-%d")
        if bud.get("day") != day or c > bud.get("start", 0) + 20:      # new day, or the plan was reset/upgraded
            bud.update(day=day, start=c, allow=max(0.0, (c - a.min_credits) / month_days_left(now)))
        if c <= a.min_credits:
            if not warned_low:
                warned_low = True
                alert("PM watch: credits low", f"Odds API credits left: {c:g}. Paused until they reset on the 1st.", "high")
            return 0.0
        warned_low = False
        return bud["allow"] - (bud["start"] - c)

    def pull_leagues(now):
        """Main lines for leagues with a game soon: the cheap first look. About half the daily allowance."""
        nonlocal refs
        left = budget(now)
        if left < 3:
            return
        if time.time() - pulled.get("_look", 0) < 600:
            return
        pulled["_look"] = time.time()
        soon = active_sports(a.odds_key, wanted, a.alert_hours)      # free
        if not soon:
            return
        per_day = max(1.0, 0.5 * bud["allow"] / (3 * len(soon)))
        gap = max(180.0, a.alert_hours * 3600 / per_day)
        for s in sorted(soon, key=lambda s: pulled.get(s, 0)):
            if left < 3 or time.time() - pulled.get(s, 0) < gap:
                continue
            got = P.fetch_reference(a.odds_key, [s], a.books)
            pulled[s], left = time.time(), left - 3
            if got:
                refs = [r for r in refs if r["sk"] != s] + got
            print(f"  pulled {s}: {len(got)} games, next in {gap / 60:.0f} min")

    def pinnacle_closes(now):
        """One last Pinnacle price just before each sent alert's game: the tougher test."""
        if not a.autolog or not os.path.exists(a.autolog):
            return
        log, ch = json.load(open(a.autolog)), False
        for e in log:
            pin, start = e.get("pin"), P.parse_time(e.get("start"))
            if not pin or not start or not now < start:
                continue
            mins, had = (start - now).total_seconds() / 60, e.get("pin_min")
            if not (mins <= 15 and (had is None or had > 15) or mins <= 60 and had is None):
                continue
            if (credits() or 0) <= a.min_credits:
                break
            e["pin_min"], ch = round(mins), True
            try:
                lad = P.pinnacle_ladder(a.odds_key, {"sk": pin["sk"], "id": pin["id"]}, "total" if pin["mtype"] == "total" else "side")
                p = ladder_prob(lad, pin) if lad else None
                if p is not None:
                    e["pin_close"] = round(p, 4)
            except Exception as x:
                print("  pinnacle close failed:", type(x).__name__)
        if ch:
            json.dump(log, open(a.autolog, "w"), indent=1)

    while True:
        t0 = time.time()
        try:
            now = datetime.now(timezone.utc)
            with contextlib.redirect_stdout(io.StringIO()):
                events = P.fetch_window(tags, a.pages, a.max_hours + 6)
            pull_leagues(now)
            refs = [r for r in refs if time.time() - r["got"] < 10 * 3600 and r.get("start") and r["start"] > now]
            rows = P.taker_report(a, events, refs, now, quiet=True) if refs else []
            bets = [r for r in rows if r["safe"] > 0 and r["edge"] >= a.hurdle]
            info = {q.token: q for q in P.parse_events(events)}
            autolog(a.autolog, rows, events, a.hurdle, now)
            held = lambda ev, s: held_units(a.held, ev, s, a.unit_dollars)
            units = lambda: {g: v["u"] for g, v in sent.items()}
            import kalshi as KA
            kdata, kcache = KA.load(), {}

            def kalshi_agrees(tok, ask):
                """Kalshi must also say this share is worth more than it costs. In December it was far closer to the close than our estimate."""
                k = KA.price(info[tok], kdata, kcache)
                if not k or k[1] - k[0] > 0.04:
                    count("no Kalshi price to check")
                    return False
                if (k[0] + k[1]) / 2 < ask + a.kalshi_min:
                    count("Kalshi disagreed")
                    return False
                return True
            for g, slot, r in triggers(rows, info, units(), held, now, a):
                ck, old = f"{g}|{slot}", checked.get(f"{g}|{slot}")
                if old and time.time() - old[0] < 1800 and r["edge"] < old[1] + 0.01:
                    continue
                if not kalshi_agrees(r["token"], r["ask"]):      # free, so it comes before spending any odds credits
                    checked[ck] = (time.time(), r["edge"])
                    continue
                cost = 1 if slot == "total" else 2
                if budget(now) < cost:
                    print("  daily credit allowance used; not checking", r["label"])
                    continue
                ref = P.game_for(info[r["token"]], refs)
                if not ref:
                    continue
                mv = P.recent_move(r["token"])
                if mv is not None and mv <= -a.max_drop:
                    checked[ck] = (time.time(), r["edge"])
                    count("no price history" if mv is None else "skipped, price had just dropped")
                    continue
                checked[ck] = (time.time(), r["edge"])
                count("exact Pinnacle checks")
                lad = P.pinnacle_ladder(a.odds_key, ref, slot)
                if not lad:
                    count("Pinnacle had no line")
                    continue
                for x in refs:      # later first looks on this game now use the exact lines
                    if x is ref:
                        x.update({k: lad[k] for k in (("totals",) if slot == "total" else ("h2h", "spreads")) if lad[k]})
                if time.time() - lad["seen"] > a.max_ref_age * 60:
                    count("Pinnacle price too old")
                    continue
                one = [ev for ev in events if ev.get("title") == r["event"]]
                exact = [x for x in P.taker_report(a, one, [lad], now, quiet=True) if x["src"] == "pinnacle"]      # exact lines only
                exact = [x for x in exact if x["token"] in info and game_key(x["event"], info[x["token"]].start) == g]
                autolog(a.autolog, exact, events, a.hurdle, now)
                new = pick_alerts(exact, {t: (q.mtype, q.start) for t, q in info.items()}, units(), held,
                                  a.hurdle, a.min_safe, a.min_depth, a.game_cap)
                if not new:
                    count("no real edge at the exact line")
                    continue
                r, g, slot, u, unote = new[0]
                if not kalshi_agrees(r["token"], r["ask"]):
                    continue
                if r["edge"] > a.max_edge:
                    count("edge too big to be real, skipped")
                    print("  suspicious:", r["event"], r["label"], "ask", r["ask"], "fair", round(r["fair"], 3))
                    continue
                mv = P.recent_move(r["token"])
                if mv is not None and mv <= -a.max_drop:
                    count("no price history" if mv is None else "skipped, price had just dropped")
                    continue
                q = info[r["token"]]
                sent.setdefault(g, {"t": time.time(), "u": {}})["u"][slot] = u
                count("alerts sent")
                mark_sent(a.autolog, r, u, {"move60": None if mv is None else round(mv, 4), "pin": {"sk": ref["sk"], "id": ref["id"], "mtype": q.mtype, "team": P.book_name(q.team or q.side, q, ref) if slot == "side" else "",
                                                    "line": q.line, "ou": q.ou}})
                d = r.get("depth_usd", 0)
                tt = f"{u:g}u" + (f" / ${u * a.unit_dollars:,.2f}" if a.unit_dollars else "")
                usz = f"{u:g}u" + (f" = ${u * a.unit_dollars:,.2f}" if a.unit_dollars else "") + unote
                passed, status = model_status(a.autolog)
                alert(f"PM BET {tt}: {r['label']}" if passed else f"PM PICK (track only): {r['label']}",
                      f"{r['event']}\n{status}\nSuggested size: {usz}\nBuy at {r['ask']:.3f}, never above {max_price(r['fair']):.2f}\n"
                      f"Pinnacle fair {r['fair']:.3f}  edge after fee {r['edge'] * 100:+.1f}c\nDepth ${0 if d == float('inf') else d:,.0f}", "high")
            pinnacle_closes(now)
            if a.autolog:
                kp = os.path.join(os.path.dirname(a.autolog) or ".", "kalshi_test.json")
                try:
                    extra = P.fetch_window(KA.EXTRA_TAGS, 6, 9)
                except Exception as x:
                    extra = []
                    print("  extra sports failed:", str(x)[:80])
                more = []
                try:
                    import kalshi_more as KM
                    more = KM.quotes(events + extra + P.fetch_window(KM.TAGS, 8, 9), kdata, now)
                    print("  kalshi extra markets compared:", len(more))
                    if False:          # player unders FAILED (Dec 27, 2026: 1,109 picks, -0.1c a share after fees)
                        log_unders(os.path.join(os.path.dirname(a.autolog) or ".", "unders_test.json"), more, now)
                except Exception as x:
                    print("  extra kalshi markets failed:", type(x).__name__, str(x)[:80])
                for e in kalshi_lag(kp, events + extra, kdata, kseen, now, more=more):
                    print("  kalshi lag:", e["event"], e["label"], "cost", e["entry_ask"], "kalshi", e["kalshi"])
                    passed, status = model_status(kp, "Kalshi new markets" if e.get("group") == "new" else "Kalshi lag picks")
                    if passed:
                        alert(f"PM BET 1u: {e['label']}", f"{e['event']}\n{status}\nBuy at {e['entry_ask']:.3f}, never above {max_price(e['kalshi']):.2f}\n"
                              f"Kalshi says {e['kalshi']:.3f}, edge after fee {e['edge'] * 100:+.1f}c", "high")
                log_favorites(os.path.join(os.path.dirname(a.autolog) or ".", "fav_test.json"), events, now)
            scans += 1
            for t, d in census(events).items():
                if d["n"] >= cen.get(t, {}).get("n", 0):
                    cen[t] = d
            if refs:
                top = max(rows, key=lambda r: r["edge"]) if rows else None
                hist.append({"t": int(time.time()), "pos": len(rows), "bet": len(bets),
                             "e": round(top["edge"], 4) if top else 0, "s": round(top["safe"], 4) if top else -1,
                             "l": top["label"] if top else ""})
            if datetime.now(timezone.utc).hour == 14 and time.time() - last_sum > 20 * 3600 and hist:
                last_sum = time.time()
                alert("PM daily summary", auto_text(a.autolog) + "\n\n" + checks_text() + "\n\n" + summarize(hist) + "\n\n" + census_text(cen), "default")
                cen = {}
                tally.clear()
            fails = 0
            c = credits()
            print(f"{datetime.now().strftime('%H:%M')} scan: {len(events)} events, {len(refs)} ref games, "
                  f"{len(rows)} leans/bets, {len(bets)} BET, credits left {'?' if c is None else int(c)}")
        except KeyboardInterrupt:
            save()
            print("stopped")
            return
        except Exception as e:
            fails += 1
            print(f"{datetime.now().strftime('%H:%M')} scan failed ({fails}): {type(e).__name__}: {str(e)[:120]}")
            if fails == 5:
                alert("PM watch failing", f"{type(e).__name__}: {str(e)[:100]}", "high")
        if a.heartbeat_hours and time.time() - last_hb > a.heartbeat_hours * 3600:
            last_hb = time.time()
            alert("PM watch alive", f"{scans} scans, no action needed.", "min")
        save()
        if a.once:
            return
        try:
            time.sleep(max(5, a.interval * 60 - (time.time() - t0)))
        except KeyboardInterrupt:
            print("stopped")
            return


if __name__ == "__main__":
    main()
