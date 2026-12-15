"""Cloud check that the X key works. Reads one profile per watched account (about 3 cents), no posts, no alerts."""
import os, urllib.error
import x_watch as X
print("XK key set", bool(os.environ.get("X_BEARER", "").strip()), "length ok", len(os.environ.get("X_BEARER", "").strip()) > 60)
for h in X.WATCH:
    try:
        d = X.api(f"/users/by/username/{h}"); print("XK", h, "OK" if d.get("data") else d.get("errors"))
    except urllib.error.HTTPError as e:
        print("XK", h, "HTTP", e.code, e.read().decode()[:300])
    except Exception as e:
        print("XK", h, type(e).__name__, str(e)[:100])
