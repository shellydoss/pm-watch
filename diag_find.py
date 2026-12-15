"""Cloud check of the X pick reader on a real post and today's real games. No X access, no alerts, nothing saved."""
from datetime import datetime, timezone
import pm_watch as W, polymarket_scanner as P, x_watch as X
now = datetime.now(timezone.utc); qs = P.parse_events(P.fetch_window(X.TAGS, 6, 36)); log = []
for name, t in (("Moneyplayzz", "12.15 CBB FullCard\n\nEast Tenn. St -7.5 | 1.1u -110\nSouth Carolina -3 | 1.05u -105\nDelaware/Duquesne u135.5 | 1.1u -110"),
                ("test", "Duke -31.5 -110\nNC State ML\nUNC ML\nSeton Hall/UNCG o135.5 -110\nCavs +5.5 -110\nBlazers ML\nOle Miss -12.5 -110\nMiss St -20.5 -110\nTexas Tech -30.5\nArizona St -3.5 -110\nFake Team -4 -110")):
    for l in X.handle_post(name, t, now.isoformat(), qs, log, now, W.real_cost): print("XW", l.replace("\n", " || "))
print("XW logged", len(log), [(e["label"], e["event"], e["team"], e["line"], e["ou"], e["entry_ask"]) for e in log])
