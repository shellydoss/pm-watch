"""Send one test notification to ntfy and Telegram."""
import os, pm_watch as W
topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))
print("XK keys", bool(topic), bool(tt), bool(tc))
if topic:
    try: W.ntfy(topic, "PM TEST", "mitch", "default"); print("XK ntfy sent")
    except Exception as e: print("XK ntfy failed", e)
if tt and tc:
    try: W.telegram(tt, tc, "mitch"); print("XK telegram sent")
    except Exception as e: print("XK telegram failed", e)
