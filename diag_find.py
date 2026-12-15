"""Cloud research run: who overpays, by market type. Read only. Also shows why some soccer cups did not match Kalshi."""
import sys, json, time; sys.path.insert(0, "research")
import kalshi as K
for s in ("KXCOPADELREYGAME", "KXEFLCUPGAME", "KXCOPPAITALIAGAME", "KXUECLGAME", "KXSAUDIPLGAME", "KXUCLWGAME", "KXJLEAGUEGAME", "KXCOPADELREYTOTAL", "KXEFLCUPTOTAL", "KXCOPADELREYBTTS"):
    time.sleep(.5)
    try: l = K._get(s)
    except Exception as x: l = []; print("XK", s, x)
    print("XK SOC", s, len(l), [(m["ticker"], m["yes_sub_title"]) for m in l[:4]], (l[0].get("rules_primary") or "")[:200] if l else "")
import who_overpays; who_overpays.main()
