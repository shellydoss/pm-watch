# pm-watch

Compares Polymarket prices with Pinnacle and tracks whether the picks beat the closing line. Runs on GitHub Actions. Not financial advice.

An alert goes out only if all of these hold:
- Pinnacle posts that exact line, checked live just before the alert
- edge after the fee is 1.5c or more, and beats model error by 0.5c
- $100 or more can be bought, and the game starts within 8 hours
- the edge is not implausibly big (over 7c is almost always news or bad data)
- it is the only alert for that market on that game (max 1.5u per game)

The test: 30 settled alerts averaging +1.5c or better against the Polymarket close, and beating Pinnacle's close after the fee
(once 20 of those are recorded). Odds credits are spread over the month automatically; a bigger plan speeds it up with no code change.
Secrets: ODDS_KEY, NTFY_TOPIC, TG_TOKEN, TG_CHAT.

Research on past games (Dec 2026), see research/:
- Blind limit orders lose about 1-2c to the close: they fill when the price is moving against you.
- A price drop in the last hour does not predict a further drop, so the news-drop filter is off.
- Underdogs looked great only when markets were picked by volume (selection bias). On every game the edge is gone.
- College favorites at 90-97c returned about +2c a share after fees (n=279, weak evidence). Being paper-tested in data/fav_test.json.
- Daily temperature markets (6,495 events, 49 cities, Sep 30 to Dec 14 2026): free forecasts issued a day ahead looked better than
  Polymarket's price, but only where nobody was trading. On markets with coherent prices the market won in both halves of the data
  and trading the model lost 4-9% of money bet after a 1-2c cost. Dropped.
- Weather outcomes priced 50-65c at 9am local looked like +2-4c in both halves. All of it came from daily LOW markets (88% winners at ~52c):
  the low had already happened and sellers had pulled out, so the "price" was the middle of an empty book. Daily highs: -0.6c. Not tradeable.
  Lesson: never trust a midpoint without checking the order book behind it.
- Kalshi vs Polymarket, minute by minute, Dec 8-15 2026 (321 moneylines, 1,468 spreads/totals): Polymarket follows Kalshi's moves.
  Buying when Kalshi is 2c+ higher gained about 1-2c to the close, roughly what the spread and fee cost, so break-even at best.
  Bigger "gaps" were mostly one-minute glitches or empty books. Forward test with real order-book prices: data/kalshi_test.json.
- On 17 logged NBA picks from Dec 14, Kalshi's price missed the close by 2.2c on average, our Pinnacle-based fair price by 5.4c.
  Model alerts now also need Kalshi to agree.
- Same Kalshi test in other sports, Dec 8-15 2026 (468 games): esports has the clearest one-way lag (Polymarket follows Kalshi, not the reverse).
  Gaps of 3c+ held for 2 minutes gained 1.7c on average (n=37), still about break-even after costs. Soccer had no 3c gaps. Boxing had gaps but almost no money.
- Kalshi lag picks now cover men's and women's college basketball, NBA, NFL, college football, NHL and esports. Real cost is for a $25 order.

## X capper watch (x_watch.py)
Checks a few X accounts every 2 minutes, reads straight picks, compares them with the live Polymarket price, texts the result and logs it for the CLV test.
Off until the X_BEARER secret is set (X API bearer token; $0.005 per post read, capped at 100 posts a day). Edit WATCH to change accounts. Watching only @moneyplayzz and @NFLFirstTDs since Dec 15, 2026 (first-TD picks are priced on Polymarket's first-touchdown markets).

## Looking for better cappers (Dec 15, 2026)
- **Copying top Polymarket sports traders** (`research/copy_traders.py`): 143 traders from the profit leaderboards plus named "sharps", 9,003 bets of $500+ over 60 days. They beat the close by 0.3c; someone copying 1-6 minutes later is 0.4c worse than the close before the ~1.2c fee. Traders picked on the first half were +0.0c in the second half. On older bets, outside the month they were picked for, a copier made +0.15c a share (+/- 1.1c): nothing. Several traders agreeing didn't improve the price.
- **X cappers on past posts** (`research/capper_history.py`, $0.005 per post): Better Bettor 52 picks 32-20 but -0.4c to the close (+/- 0.6c); Scott Foster 12 picks, -2.2c (+/- 2.1c), too few to judge.
- Outside check, hoodedsharp.com (Dec 15): every record rated Sharp there was a Polymarket trader, no X capper was.

## Wider Kalshi comparison (Dec 15, 2026, kalshi_more.py)
- Added first halves, team totals, player unders and 30+ soccer leagues and cups. Their picks are a separate 30-pick test ("Kalshi new markets"), judged on the worse of the two sites' closing prices.
- First live check: about 950 new lines compared, all matches sensible, none 1.5c+ too cheap after the fee.
- Not comparable: player OVERS (player sits out: Polymarket pays 0, Kalshi a fair price; this looked like a 41c edge on Evan Mobley), first touchdowns, first-half moneylines.
- **Who overpays** (`research/who_overpays.py`, 50 days, every trade in ~7,000 prop and half markets): NFL prop buyers of the under made +8.5c a share before fees (+/- 2.7, 95 games), NBA +4.2c (+/- 2.7).
  60 groups were looked at, so treat it as a lead. Paper test: data/unders_test.json, needs 300.
- The trades endpoint ignores start/end and returns newest first. Reading only part of a market's trades gives fake results (it made NBA favorites look 20c too cheap).

- Dec 27, 2026: player unders FAILED (1,109 picks over 124 games, -0.1c a share after fees, +/- 1.4c). Logging stopped. Moneyplayzz FAILED his 30-pick test (-1.0c vs the close).
