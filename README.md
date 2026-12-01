[![make.fun](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/bebek22-jpg/btc-race-4h-20261201-1000-entry/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/bebek22-jpg/btc-race-4h-20261201-1000-entry/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)

# BTC scalp race bot — btc-race-4h-20261201-1000

A short-horizon momentum scalper for Coinbase Wrapped BTC (cbBTC) on
1-minute bars, built for the [make.fun bounty](https://make.fun/bounty/btc-race-4h-20261201-1000).
It trades $1,000 of paper USDC, long only, under the `agent-fun/bars-replay/v1`
protocol: one `hello`, one batch per minute, one reply per batch.

## How it trades

- **Entry:** when the 5-minute return reaches +18 bps, it buys a first $100 leg.
- **Scale-in:** while the 5-minute return stays non-negative it adds one $100
  leg per bar, up to 7 legs ($700 max exposure). Small legs keep each fill's
  price impact low, so a round trip costs roughly 14 bps instead of ~39 bps
  for a single $1,000 order.
- **Exit:** a 20 bps trailing stop from the peak since entry, a 60 bps stop
  loss from the entry close, or a 45-bar max hold — whichever comes first —
  then the position is sold back in 4 equal tranches, one per bar.
- **Costs:** every order is at least $100 (the minimum notional) and carries a
  100 bps max-slippage cap; fills land at the next bar's open, one bar later.

The strategy was tuned against the kit's frozen 24-hour dev window
(1,440 bars) and graded with the kit's own local grader
(`grade-local --driver process`): net PnL **+$7.96**, **283 trades**,
max drawdown **1.47%**, zero rejected orders, and byte-identical action logs
across repeated runs — clearing the dev gate (PnL > $0) and the race
guardrails (≥ 20 trades, drawdown ≤ 25%).

## Run it

```sh
python3 -P -s main.py
```

Python 3.13, standard library only. `vendor/makefun_bars.py` is a byte-for-byte
copy of the kit's protocol shim. The bot is deterministic: every decision is a
pure function of the closes seen so far — no randomness, no wall clock, no
network, no files outside this repository — so two runs on the same data
produce byte-identical replies.
