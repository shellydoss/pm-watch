#!/usr/bin/env python3
"""Watch a few X accounts, read their picks, compare each with the live Polymarket price, text the result and log it for the CLV test.
Needs the X_BEARER secret (official X API, pay per post read). Without it this does nothing."""
import html, json, os, re, time, unicodedata, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
import polymarket_scanner as P
import polymarket_model as M

API = "https://api.x.com/2"
WATCH = {"moneyplayzz": "X CBB guy", "NFLFirstTDs": "X first-TD guy"}      # handle -> name on the scorecard
STATE, PICKS = "data/x_state.json", "data/capper_picks.json"
EVERY = 120             # seconds between checks
DAILY_CAP = 100         # posts read per day at most, across all accounts (about $0.50)
TAGS = ["ncaa-basketball", "nba", "nfl", "cfb", "nhl"]
ODDS = r"([+-]\d{3,4})\b"


def api(path, **k):
    r = urllib.request.Request(f"{API}{path}?" + urllib.parse.urlencode(k), headers={"Authorization": "Bearer " + os.environ["X_BEARER"].strip()})
    return json.loads(urllib.request.urlopen(r, timeout=20).read())


def implied(o):
    return 100 / (o + 100) if o > 0 else -o / (-o + 100)


def words(n):
    n = unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9& ]", " ", n.replace("'", "").replace("-", " ")).split()


def parse(text):
    """Straight picks in a post -> [{kind, names, line, ou, odds, raw}]. Parlays, props, halves and anything unclear are left out."""
    out = []
    for raw in re.split(r"[\n;]+", html.unescape(text)):          # X sends A&M as A&amp;M
        s = raw.replace("−", "-").replace("–", "-").replace("½", ".5").strip()
        if re.search(r"parlay|teaser|\bleg\b|\b(1h|2h|1q|2q|3q|4q|f5)\b|1st half|2nd half|team total|\btt\b|points|rebounds|assists|yards|\btd\b|touchdown|\bwins?\b|\bloss|lost|cash|recap|record|\bytd\b|https?://", s, re.I):
            continue
        if re.search("[\u2705\u2714\u274c\u2716\u2611]", s):          # already graded: a result, not a new pick
            continue
        odds = None
        m = re.search(r"\(?\s*" + ODDS + r"\s*\)?(?!.*" + ODDS + ")", s)
        if m:
            odds, s = int(m[1]), (s[:m.start()] + " " + s[m.end():])
        s = re.sub(r"\(?\b\d+(\.\d+)?\s*(u|units?)\b\)?|\|", " ", s, flags=re.I)       # stake
        t = re.search(r"^(.*?)\s*\b(over|under|o|u)\s*(\d{1,3}(?:\.5|\.0)?)\b", s, re.I)
        if t and (float(t[3]) >= 100 or float(t[3]) <= 70) and words(t[1]):
            out.append({"kind": "total", "names": [x for x in re.split(r"/|\bvs\.?\b|@|\bat\b|&", t[1], flags=re.I) if words(x)], "line": float(t[3]), "ou": "over" if t[2][0] in "oO" else "under", "odds": odds, "raw": raw.strip()})
            continue
        t = re.search(r"^(.*?[A-Za-z.)])\s*\(?([+-]\d{1,2}(?:\.5|\.0)?)\)?(?=\s|$)", s)
        if t and words(t[1]):
            out.append({"kind": "spread", "names": [t[1]], "line": float(t[2]), "ou": "", "odds": odds, "raw": raw.strip()})
            continue
        t = re.search(r"^(.*?)\s*\b(ml|moneyline)\b", s, re.I)
        if t and words(t[1]):
            out.append({"kind": "ml", "names": [t[1]], "line": None, "ou": "", "odds": odds, "raw": raw.strip()})
    return out


def parse_td(text):
    """First-touchdown picks: 'Josh Cameron +1400 (1u)' lines under a '1st Touchdown Scorer' heading. Stories about old picks have no heading."""
    out, on = [], False
    for raw in html.unescape(text).split("\n"):
        s = raw.strip()
        if re.match(r"(1st|first)\s+(touchdown|td)s?(\s+scorers?)?\s*:?\s*$", s, re.I):
            on = True
            continue
        m = re.match(r"([A-Za-z][A-Za-z.'\u2019 -]+?),?\s+(\+\d{3,5})\b(?!\.)", s) if on else None
        if m and not re.search("[\u2705\u2714\u274c\u2716\u2611]", s):
            out.append({"player": m[1].strip(), "odds": int(m[2]), "raw": s})
    return out


def other_bets(text):
    """Lines that carry both a stake and odds but aren't a straight pick we can price: parlays, props, futures."""
    known = {p["raw"] for p in parse(text)} | {p["raw"] for p in parse_td(text)}
    return [s for s in (x.strip() for x in re.split(r"[\n;]+", html.unescape(text))) if s not in known and not re.search("[\u2705\u2714\u274c\u2716\u2611]", s)
            and re.search(r"\b\d+(\.\d+)?\s*u(nits?)?\b", s, re.I) and re.search(r"(?<![\d.])[+-]\d{3,5}(?![\d.]|\s*u)", s)]


def pname(n):
    return [w for w in words(n.replace("\u2019", "'").replace(".", "")) if w not in ("jr", "sr", "ii", "iii", "iv")]


def find_td(player, events, now):
    """-> (yes token, market, start, event title) for a player's first-touchdown share, or None. Needs his exact name and one match."""
    hit = []
    for e in events:
        for m in e.get("markets") or []:
            if m.get("sportsMarketType") != "first_touchdowns" or m.get("closed"):
                continue
            q, t = re.match(r"Will (.+?) score the first touchdown", m.get("question") or ""), P.parse_time(m.get("gameStartTime"))
            if q and t and now < t < now + timedelta(hours=36) and pname(q[1]) == pname(player):
                n, k = P.jl(m["outcomes"]), P.jl(m["clobTokenIds"])
                hit.append((k[[x.lower() for x in n].index("yes")], m, t, e.get("title") or ""))
    return hit[0] if len(hit) == 1 else None


SAME = {"st": "state", "unc": "north carolina", "uconn": "connecticut", "ole": "mississippi", "nc": "north carolina", "cavs": "cavaliers", "mavs": "mavericks", "wolves": "timberwolves",
        "sixers": "76ers", "niners": "49ers", "bucs": "buccaneers", "pats": "patriots", "jags": "jaguars", "fins": "dolphins", "caps": "capitals", "canes": "hurricanes",
        "famu": "florida a&m", "nccu": "north carolina central", "mvsu": "mississippi valley state", "ucsd": "uc san diego", "ucsb": "uc santa barbara", "tamu": "texas a&m",
        "etsu": "east tennessee state", "fgcu": "florida gulf coast", "fau": "florida atlantic", "gcu": "grand canyon", "csun": "cal state northridge", "sfa": "stephen f austin"}


def fit(short, full):
    """How well a capper's shorthand fits a full team name: 0 if any word doesn't fit; fewer unexplained words is better."""
    a, b = " ".join(SAME.get(w, w) for w in words(short)).split(), " ".join(SAME.get(w, w) for w in words(full)).split()
    if not a or not b:
        return 0
    if len(b) == 1 and a[-1] == b[0]:          # 'LA Lakers' vs Polymarket's 'Lakers'
        return 1.5
    i = 0
    for w in a:
        while i < len(b) and not (b[i].startswith(w) if len(w) > 2 else b[i] == w):
            i += 1
        if i == len(b):
            return 0
        i += 1
    return 1 / (1 + len(b) - len(a)) + (0.5 if b[0].startswith(a[0]) else 0)


def find(p, qs, now):
    """-> (quote, note) for the matching Polymarket share, or (None, why)."""
    games = {}
    for q in qs:
        if q.start and now < q.start < now + timedelta(hours=36) and len(q.teams) == 2:
            games.setdefault((q.event, q.start), []).append(q)
    best = []
    for g, l in games.items():
        t = l[0].teams
        if len(p["names"]) == 2:
            s = max(min(fit(p["names"][0], t[0]), fit(p["names"][1], t[1])), min(fit(p["names"][0], t[1]), fit(p["names"][1], t[0])))
            best.append((s, g, None))
        else:
            best += [(fit(p["names"][0], x), g, x) for x in t]
    best = sorted((b for b in best if b[0] > 0), key=lambda b: -b[0])
    if not best:
        return None, "no upcoming game found on Polymarket"
    if len(best) > 1 and best[1][0] > best[0][0] - 1e-6 and best[1][1:] != best[0][1:]:
        return None, "could be more than one team"
    _, g, team = best[0]
    l = [q for q in games[g] if q.mtype == p["kind"] and (q.ou == p["ou"] if p["kind"] == "total" else q.team == team or q.side == team)]
    if p["kind"] == "ml":
        return (l[0], "") if l else (None, "no moneyline on Polymarket")
    want = p["line"]
    ok = [q for q in l if q.line is not None and abs(q.line - want) < 1e-6]
    if ok:
        return ok[0], ""
    # no exact line (Polymarket only has half points): use the next harder one, so the test is never too generous
    hard = (lambda q: q.line > want) if p["ou"] == "over" else (lambda q: q.line < want)
    l = sorted((q for q in l if q.line is not None and hard(q) and abs(q.line - want) <= 1), key=lambda q: abs(q.line - want))
    return (l[0], f"his line is {want:g}, Polymarket's closest harder line is {l[0].line:g}") if l else (None, "that line isn't on Polymarket")


def handle_post(name, text, posted, qs, log, now, cost, events=()):
    """Build the text message for one post and add matched picks to the log."""
    out = []
    for p in parse_td(text):
        f = find_td(p["player"], events, now)
        c = cost(f[0], 5) if f else None
        his = implied(p["odds"])
        if not c:
            out.append(f"- First TD: {p['raw']}: " + ("nobody is selling on Polymarket right now" if f else "not found on Polymarket"))
            continue
        tok, m, start, title = f
        allin = M.buy_cost(c, 0.05)
        if allin > max(2 * his, his + 0.05):          # an empty book, not a price: don't log it
            out.append(f"- First TD: {p['raw']}: no fair price on Polymarket yet (cheapest {100 * c:.0f}c, his price {100 * his:.1f}%)")
            continue
        out.append(f"- First TD: {p['raw']}\n  Polymarket: {100 * c:.1f}c, need {100 * allin:.1f}% to break even (his price: {100 * his:.1f}%). " + ("WORSE than his price" if allin > his + 0.002 else "SAME or better"))
        if not any(e.get("token") == tok and e.get("capper") == name for e in log):
            log.append({"id": f"{posted[:10]}-{'-'.join(pname(p['player']))}-ftd", "capper": name, "label": f"{p['player']} first TD", "event": title, "mtype": "first_td", "team": "", "line": None, "ou": "",
                        "player": p["player"], "entry_ask": round(c, 4), "their_odds": p["odds"], "posted": posted, "token": tok, "slug": m.get("slug"), "start": start.isoformat(),
                        "entry_t": now.isoformat(), "source": "x_watch"})
    for p in parse(text):
        q, note = find(p, qs, now)
        if not q:
            out.append(f"- {p['raw']}: {note}")
            continue
        c = cost(q.token, 5)
        if not c:
            out.append(f"- {p['raw']}: nobody is selling on Polymarket right now")
            continue
        allin = M.buy_cost(c, 0.05)
        s = f"- {p['raw']}\n  Polymarket {P.label(q)}: {100 * c:.0f}c, need {100 * allin:.1f}% to break even"
        if p["odds"]:
            d = 100 * (allin - implied(p["odds"]))
            s += f" (his price: {100 * implied(p['odds']):.1f}%). " + ("WORSE than his price" if d > 0.5 or note else "SAME or better")
        if note:
            s += f". Note: {note}"
        dup = any(e.get("token") == q.token and e.get("capper") == name for e in log)
        if not dup:
            log.append({"id": f"{posted[:10]}-{re.sub('[^a-z0-9]+', '-', (name + ' ' + p['raw']).lower())[:60]}", "capper": name, "label": p["raw"][:80], "event": q.event, "mtype": q.mtype,
                        "team": q.team, "line": q.line, "ou": q.ou, "entry_ask": round(c, 4), "their_odds": p["odds"], "posted": posted, "token": q.token, "slug": q.slug,
                        "start": q.start.isoformat(), "entry_t": now.isoformat(), "source": "x_watch"})
        out.append(s)
    out += [f"- {b}: can't be priced here (parlay, prop or future), see his post" for b in other_bets(text)]
    return out


def main():
    if not os.environ.get("X_BEARER", "").strip():
        return
    import pm_watch as W
    now = datetime.now(timezone.utc)
    st = json.load(open(STATE)) if os.path.exists(STATE) else {"users": {}}
    mark = "/tmp/x_watch_last"
    if os.path.exists(mark) and time.time() - os.path.getmtime(mark) < EVERY:
        return
    open(mark, "w").close()
    day = now.strftime("%Y-%m-%d")
    if st.get("day") != day:
        st.update(day=day, read=0)
    before = json.dumps(st, sort_keys=True)
    topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))

    def text(title, body):
        if topic:
            W.ntfy(topic, title, body, "high")
        if tt and tc:
            W.telegram(tt, tc, title + "\n" + body)
    posts = []
    for h, name in WATCH.items():
        if st["read"] >= DAILY_CAP:
            print("  x: daily read cap reached")
            break
        try:
            u = st["users"].setdefault(h, {})
            if not u.get("id"):
                u["id"] = api(f"/users/by/username/{h}")["data"]["id"]
            k = {"max_results": 10 if u.get("since") else 5, "exclude": "retweets,replies", "tweet.fields": "created_at,note_tweet"}
            if u.get("since"):
                k["since_id"] = u["since"]
            d = api(f"/users/{u['id']}/tweets", **k).get("data") or []
            st["read"] += len(d)
            if d:
                u["since"] = max((x["id"] for x in d), key=int)
            posts += [(name, h, x) for x in reversed(d) if now - P.parse_time(x["created_at"]) < timedelta(hours=3)]
        except Exception as e:
            print("  x:", h, "failed:", str(e)[:100])
    if posts:
        found = [(n, h, x, (x.get("note_tweet") or {}).get("text") or x["text"]) for n, h, x in posts]
        found = [f for f in found if parse(f[3]) or parse_td(f[3]) or other_bets(f[3])]
        if found:
            events = P.fetch_window(TAGS, 6, 36)
            qs = P.parse_events(events)
            log = json.load(open(PICKS))
            for n, h, x, body in found:
                r = handle_post(n, body, x["created_at"], qs, log, now, W.real_cost, events)
                mins = (now - P.parse_time(x["created_at"])).total_seconds() / 60
                text(f"PM CAPPER: @{h} (track only)", f"Posted {mins:.0f} min ago. Still testing, bet $0.\n" + "\n".join(r) + f"\nhttps://x.com/{h}/status/{x['id']}")
            json.dump(log, open(PICKS, "w"), indent=1)
    if json.dumps(st, sort_keys=True) != before:
        json.dump(st, open(STATE, "w"), indent=1)


if __name__ == "__main__":
    main()
