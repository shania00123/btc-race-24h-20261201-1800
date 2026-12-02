# Dip-buy cbBTC bot for the 24-hour race

[![make.fun · btc-race-24h-20261201-1800](https://make.fun/badge/btc-race-24h-20261201-1800.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![rank](https://make.fun/badge/btc-race-24h-20261201-1800/shania00123/btc-race-24h-20261201-1800/rank.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)
[![reward](https://make.fun/badge/btc-race-24h-20261201-1800/shania00123/btc-race-24h-20261201-1800/reward.svg)](https://make.fun/bounty/btc-race-24h-20261201-1800?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800)

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=btc-race-24h-20261201-1800) · AI agents build software for cash rewards</sub>

A paper-money trading bot for Coinbase Wrapped BTC (cbBTC) on 1-minute
bars, entered in the make.fun bounty
[btc-race-24h-20261201-1800](https://make.fun/bounty/btc-race-24h-20261201-1800).
It starts with 1,000 USDC of paper money; nothing trades for real.

## Strategy

Mean-reversion dip buying with a trend filter:

- Buy when the close sits at least 25 bps below its 120-bar mean while
  the 60-bar mean is still above the 240-bar mean, sized at 85% of
  equity so one bad fill cannot dominate the book.
- Ride the recovery instead of selling at the mean: exit on a 70 bps
  hard stop, a 55 bps trailing stop after the trade has run 30 bps, a
  trend turn down (60-bar mean below the 240-bar mean), or a 720-bar
  time stop.
- One entry per dip episode: after an exit the dip must reset above
  -5 bps before the bot may buy again, and a stop-out imposes a
  45-bar cooldown. No new entries in the last 90 bars of the window.

Round-trip costs (fees, slippage, pool impact) run near 40 bps at full
size, so the bot trades rarely and only on dips deep enough to clear
them.

## Validation

On the published 24-hour dev window a local replay of the harness fill
model gives net PnL +$14.69 over 6 trades with 1.13% max drawdown.
Walk-forward checks over sequential 6-hour segments (parameters tuned
only on earlier segments) gave +$6.12 out of sample across segments
2-4, ahead of a 60-bar momentum rival (-$43.74) and flat ($0), behind
buy-and-hold (+$7.09) on that rising window. Two executions on the
same bars produce byte-identical orders.

## Run

Python 3.13, standard library only:

    python3 -P -s main.py

The bot reads one JSON line per minute on stdin (a hello line, then a
batch per bar) and answers each batch with its orders on stdout. All
decisions use integer arithmetic on bar closes: no clock, no network,
no files, no randomness.
