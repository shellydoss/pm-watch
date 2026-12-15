# pm-watch

Compares Polymarket prices with Pinnacle and tracks whether the picks beat the closing line. Runs on GitHub Actions. Not financial advice.

An alert goes out only if all of these hold:
- Pinnacle posts that exact line, checked live just before the alert
- edge after the fee is 1.5c or more, and beats model error by 0.5c
- $100 or more can be bought, and the game starts within 8 hours
- this share's price has not just dropped 2c in an hour (likely news)
- it is the only alert for that market on that game (max 1.5u per game)

The test: 30 settled alerts averaging +1.5c or better against the Polymarket close, and beating Pinnacle's close after the fee
(once 20 of those are recorded). Odds credits are spread over the month automatically; a bigger plan speeds it up with no code change.
Secrets: ODDS_KEY, NTFY_TOPIC, TG_TOKEN, TG_CHAT.
