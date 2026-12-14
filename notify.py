#!/usr/bin/env python3
"""Send one message to ntfy and Telegram. '|' in the body becomes a new line."""
import os, sys
import pm_watch as W
title, body = sys.argv[1], sys.argv[2].replace("|", "\n")
topic, tt, tc = (os.environ.get(k, "").strip() for k in ("NTFY_TOPIC", "TG_TOKEN", "TG_CHAT"))
if topic:
    W.ntfy(topic, title, body, "high")
if tt and tc:
    W.telegram(tt, tc, title + "\n" + body)
print("sent:", title)
