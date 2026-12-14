import polymarket_scanner as P
evs = P.fetch_window(["cfb"], 5, 600)
for e in evs:
    print("CFB", e.get("title"), "| slug", e.get("slug"), "| end", e.get("endDate"))
