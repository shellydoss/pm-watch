"""More markets for the Kalshi comparison: first halves, team totals, player unders and soccer.
quotes(events, game_data, now) -> [(Q, (kalshi bid, ask), detail)] for shares that mean exactly the same thing on both sites.
Only loads the Kalshi series that have a Polymarket game coming up. Left out on purpose: first-half moneylines (a tie pays 50-50 here, 0 on Kalshi), player overs (a player who sits out pays 0 here,
a fair price on Kalshi) and first touchdowns (a defensive touchdown doesn't count here)."""
import collections, difflib, re, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import polymarket_scanner as P, kalshi as K

US = {"nba": "KXNBA", "nfl": "KXNFL", "cfb": "KXNCAAF", "cbb": "KXNCAAMB", "cwbb": "KXNCAAWB", "nhl": "KXNHL"}
LINES = {"first_half_spreads": "1HSPREAD", "first_half_totals": "1HTOTAL", "team_totals": "TEAMTOTAL", "first_half_team_totals": "1HTEAMTOTAL"}
PROPS = {("nba", "points"): "PTS", ("nba", "rebounds"): "REB", ("nba", "assists"): "AST", ("nba", "threes"): "3PT", ("nba", "steals"): "STL", ("nba", "blocks"): "BLK",
         ("nfl", "passing_yards"): "PASSYDS", ("nfl", "receiving_yards"): "RECYDS", ("nfl", "rushing_yards"): "RSHYDS", ("nfl", "receptions"): "REC", ("nfl", "passing_touchdowns"): "PASSTDS",
         ("nfl", "anytime_touchdowns"): "TD", ("nfl", "two_plus_touchdowns"): "TD",}
PROP_HOURS = 1.5            # before this, a player who ends up sitting out could be paid differently on the two sites
SOCCER = {"epl": "EPL", "lal": "LALIGA", "sea": "SERIEA", "bun": "BUNDESLIGA", "fl1": "LIGUE1", "ucl": "UCL", "uel": "UEL", "col": "UECL", "cdr": "COPADELREY", "efl": "EFLCUP",
          "itc": "COPPAITALIA", "spl": "SAUDIPL", "elc": "EFLCHAMPIONSHIP", "el1": "EFLL1", "el2": "EFLL2", "enl": "ENGNL", "nls": "ENGNL", "uwcl": "UCLW", "jap": "JLEAGUE", "mls": "MLS",
          "mex": "LIGAMX", "por": "LIGAPORTUGAL", "ere": "EREDIVISIE", "tur": "SUPERLIG", "sco": "SCOTTISHPREM", "bra": "BRASILEIRO", "es2": "LALIGA2", "isp": "INDSL", "unl": "UEFANL",
          "dfb": "DFBPOKAL", "cde": "COUPEDEFRANCE", "fac": "FACUP"}
SOC_LINES = {"moneyline": "GAME", "spreads": "SPREAD", "totals": "TOTAL", "both_teams_to_score": "BTTS"}
TAGS = ["soccer"]


def toks(n):
    n = unicodedata.normalize("NFKD", n.replace("ø", "o").replace("ł", "l")).encode("ascii", "ignore").decode().lower()
    return [w for w in re.sub(r"[^a-z0-9 ]", " ", n.replace("'", "").replace(".", "")).split() if w not in ("fc", "cf", "sc", "ac", "afc", "cd", "ud", "club", "de", "the", "as", "ss", "ssc", "rc", "rcd", "sv", "vfl", "tsg")]


def kname(m):
    return re.sub(r"^Reg Time: ", "", m["yes_sub_title"])


def person(n):
    return [w for w in toks(n) if w not in ("jr", "sr", "ii", "iii", "iv", "v")]


def club(k, p):
    """Does Kalshi's short club name fit Polymarket's full one?"""
    a, b = toks(k), toks(p)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if all(w in b for w in a) or all(w in a for w in b):
        return 0.95
    return 0.9 * difflib.SequenceMatcher(None, " ".join(a), " ".join(b)).ratio()


def _pm(events, now, hours):
    """Every open share of a type we can compare, with its game."""
    for e in events:
        base = (e.get("title") or "").split(" - ")[0]
        sport, teams = (e.get("slug") or "").split("-")[0], P.split_teams(base)
        if len(teams) != 2 or sport not in US and sport not in SOCCER:
            continue
        for m in e.get("markets") or []:
            t, st = m.get("sportsMarketType"), P.parse_time(m.get("gameStartTime"))
            prop = (sport, t) in PROPS
            if not st or m.get("closed") or not (t in LINES and sport in US or prop or sport in SOCCER and t in SOC_LINES):
                continue
            if not timedelta(minutes=3) < st - now <= timedelta(hours=PROP_HOURS if prop and hours <= 8 else hours):
                continue
            o, ids = P.jl(m.get("outcomes")), P.jl(m.get("clobTokenIds"))
            b, a = float(m.get("bestBid") or 0), float(m.get("bestAsk") or 1)
            if len(o) == 2 and len(ids) == 2 and (.1 <= a <= .85 or .15 <= b <= .9):          # some side has a usable price
                yield sport, t, base, teams, st, m, o, ids, b, a


def load(need):
    out = {}
    def one(s):
        for i in range(4):
            time.sleep(.12 + i)          # Kalshi answers 429 when asked too fast
            try:
                return s, K._get(s)
            except Exception as x:
                err = str(x)[:60]
                if "429" not in err:
                    break
        print("  kalshi", s, "failed:", err)
        return s, []
    with ThreadPoolExecutor(2) as ex:
        for s, l in ex.map(one, sorted(need)):
            d = out[s] = collections.defaultdict(list)
            for m in l:
                d[m["event_ticker"].split("-", 1)[1]].append(m)
    return out


def soccer_game(teams, st, games):
    """-> (code, {polymarket team: kalshi name}) when both clubs fit exactly one Kalshi match that day."""
    best = []
    for code, ms in games.items():
        n = [kname(m) for m in ms if kname(m).lower() != "tie"]
        if len(n) != 2 or not any(code.startswith((st - timedelta(hours=h)).strftime("%y%b%d").upper()) for h in (0, 5)):
            continue
        for x, y in ((0, 1), (1, 0)):
            s = (club(n[x], teams[0]), club(n[y], teams[1]))
            best.append((min(s), max(s), code, {teams[0]: n[x], teams[1]: n[y]}))
    best.sort(key=lambda z: (-z[0], -z[1]))
    if not best or best[0][0] < .8 or len(best) > 1 and best[1][0] > best[0][0] - .1:
        return None
    return best[0][2], best[0][3]


def ba(m, flip):
    b, a = float(m.get("yes_bid_dollars") or 0), float(m.get("yes_ask_dollars") or 1)
    if b <= 0 or a >= 1:
        return None
    return (1 - a, 1 - b) if flip else (b, a)


def quotes(events, gdata, now, hours=8, stats=None):
    rows, need, stats = list(_pm(events, now, hours)), set(), stats if stats is not None else collections.Counter()
    for sport, t, *_ in rows:
        if sport in US:
            need.add(US[sport] + (PROPS.get((sport, t)) or LINES[t]))
        else:
            need |= {"KX" + SOCCER[sport] + "GAME", "KX" + SOCCER[sport] + SOC_LINES[t]}
    data, games, out = load(need), {}, []
    for sport, t, base, teams, st, m, o, ids, b, a in rows:
        q0 = P.Q(event=base, event_key=m.get("slug") or "", question=m.get("question") or "", slug=m.get("slug") or "", side="", token="", bid=0, ask=1, liq=0, start=st,
                 neg_risk=False, fees_on=True, mtype="ml", teams=list(teams))
        k = (base, st)
        if k not in games:
            games[k] = K.match(q0, gdata) if sport in US else soccer_game(teams, st, data["KX" + SOCCER[sport] + "GAME"])
        stats[(sport, t, "listed")] += 1
        if not games[k]:
            continue
        code, names = games[k]
        line, low, question = m.get("line"), [x.lower() for x in o], m.get("question") or ""
        line = float(line) if line not in (None, "") else None
        fit = lambda n: max(teams, key=lambda x: P.name_sim(n, x)) if max(P.name_sim(n, x) for x in teams) >= .6 else None
        hit, first_is_yes, slot, lab = [], True, "", ""
        eq = lambda x, v: x.get("floor_strike") is not None and abs(float(x["floor_strike"]) - v) < .01
        if (sport, t) in PROPS:
            ms = data[US[sport] + PROPS[(sport, t)]].get(code, [])
            who, ln = question.split(":")[0], {"anytime_touchdowns": .5, "two_plus_touchdowns": 1.5}.get(t, line)
            hit = [x for x in ms if ln is not None and eq(x, ln) and person(x["yes_sub_title"].split(":")[0]) == person(who)]
            first_is_yes = low[0] in ("yes", "over")
            slot, lab = f"prop {who}", (f"{who} {t.replace('_', ' ')}" + (f" {ln:g}" if ln is not None and t not in ("anytime_touchdowns", "two_plus_touchdowns") else ""), None)
        elif t in ("first_half_totals", "totals"):
            ms = data[(US[sport] + LINES[t]) if sport in US else "KX" + SOCCER[sport] + "TOTAL"].get(code, [])
            hit, first_is_yes = [x for x in ms if line is not None and eq(x, line)], low[0] == "over"
            slot, lab = ("1H total" if "half" in t else "total"), (("1H " if "half" in t else "") + f"{line:g}" if line is not None else "", None)
        elif t in ("team_totals", "first_half_team_totals"):
            team = fit(re.split(r" (?:1H )?Team Total", question)[0])
            ms = data[US[sport] + LINES[t]].get(code, [])
            hit = [x for x in ms if team and line is not None and eq(x, line) and re.match(re.escape(names[team]) + r" over", x["yes_sub_title"])]
            first_is_yes, slot, lab = low[0] == "over", f"{t} {team}", (f"{team} {'1H ' if 'half' in t else ''}team total {line}", None)
        elif t in ("first_half_spreads", "spreads"):
            z = re.search(r":\s*(.+?)\s*\(([+-][\d.]+)\)", question)
            team = fit(z[1]) if z else None
            if team and float(z[2]) < 0 and fit(o[0]) == team:
                ms = data[(US[sport] + LINES[t]) if sport in US else "KX" + SOCCER[sport] + "SPREAD"].get(code, [])
                hit = [x for x in ms if eq(x, -float(z[2])) and re.match(re.escape(names[team]) + r" wins by", kname(x))]
                slot, lab = ("1H side" if "half" in t else "side"), (("1H " if "half" in t else "") + f"{team} {z[2]}", ("1H " if "half" in t else "") + f"{fit(o[1])} +{z[2][1:]}")
        elif t == "moneyline":
            z = re.match(r"Will (.+?) win on", question)
            want = "Tie" if "draw" in question.lower() else names.get(fit(z[1])) if z and fit(z[1]) else None
            if want and low[0] == "yes" and (sport not in ("cdr", "efl", "itc", "dfb", "cde", "fac") or "90 minutes" in (m.get("description") or "")):
                hit = [x for x in data["KX" + SOCCER[sport] + "GAME"].get(code, []) if kname(x) == want and "90 minutes" in (x.get("rules_primary") or "")]
                slot, lab = "side", (f"{want}: win" if want != "Tie" else "Draw", f"{want}: not win" if want != "Tie" else "No draw")
        elif t == "both_teams_to_score":
            hit, slot, lab = data["KX" + SOCCER[sport] + "BTTS"].get(code, []), "btts", ("Both teams to score", None)
            first_is_yes = low[0] == "yes"
        if len(hit) != 1:
            continue
        stats[(sport, t, "matched")] += 1
        for i, (bid, ask) in enumerate(((b, a), (1 - a, 1 - b))):
            if (sport, t) in PROPS and (i == 0) == first_is_yes:
                continue          # overs are not the same bet: if the player sits out, Polymarket pays the over 0 and Kalshi pays a fair price
            flip = (i == 0) != first_is_yes
            kb = ba(hit[0], flip)
            if not kb:
                continue
            q = P.Q(event=base, event_key=m["slug"], question=question, slug=m["slug"], side=o[i], token=ids[i], bid=bid, ask=ask, liq=float(m.get("liquidityNum") or 0), start=st,
                    neg_risk=False, fees_on=True, mtype=t, teams=list(teams), team="", line=line)
            q.text = lab[i] if lab[1] else f"{lab[0]} {o[i]}"
            q.slot = slot
            out.append((q, kb, {"kt": hit[0]["ticker"], "kflip": flip}))
    return out
