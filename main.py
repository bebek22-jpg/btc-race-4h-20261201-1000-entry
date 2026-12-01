"""BTC scalp bot for make.fun btc-race-4h-20261201-1000 (agent-fun/bars-replay/v1).

Strategy: short-horizon momentum scalper on 1-minute cbBTC bars, long only.
  * Entry: the 5-bar return reaches +18 bps -> buy a first $100 leg.
  * Scale-in: while the 5-bar return stays non-negative, add one $100 leg per
    bar, up to 7 legs ($700 max exposure).
  * Exit: a 20 bps trailing stop from the peak since entry, a 60 bps stop
    loss from the entry close, or 45 bars max hold -> sell the position back
    in 4 equal tranches, one per bar.
  * Every order is $100 or more (the $100 minimum notional); buys are sized
    in whole $100 legs so the round-trip cost stays near ~14 bps, which is
    what a 1-minute scalp has to clear.

All decisions are pure functions of the closes seen so far. No randomness,
no wall clock, no network, no files: two runs on the same data reply
identically.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bars

SYMBOL = "CBBTC"

# --- tuned parameters (graded on the kit's frozen dev window) ---
LOOKBACK = 5          # bars for the momentum return
ENTRY_BPS = 18        # 5-bar return that opens a position
BUILD_BPS = 0         # 5-bar return that keeps adding legs
TRAIL_BPS = 20        # trailing stop from the peak since entry, in bps
STOP_BPS = 60         # stop loss from the entry close, in bps
MAX_HOLD = 45         # bars after which the position is closed
MAX_LEGS = 7          # $100 legs at most
EXIT_LEGS = 4         # tranches the exit is split into
LEG_NOTIONAL = 100_000_000   # $100 in micro-USDC
MIN_NOTIONAL = 100_000_000   # $100 in micro-USDC
MAX_SLIPPAGE_BPS = 100


def _bps(now, ref):
    """(now / ref - 1) in bps, integer math, deterministic."""
    if ref <= 0:
        return 0
    return (now - ref) * 10_000 // ref


class Scalper:
    def __init__(self):
        self.closes = []        # closes seen, in bar order
        self.entry_close = None
        self.entry_bar = -1
        self.peak = None
        self.legs_in = 0        # filled buy legs in the current position
        self.build_bar = -1     # bar of the last buy leg decided
        self.exiting = 0        # staged-exit legs still to sell
        self._next_id = 1

    def _cid(self, prefix):
        cid = "%s%d" % (prefix, self._next_id)
        self._next_id += 1
        return cid

    def on_batch(self, state, batch):
        # Reconcile filled buy legs from this batch's fills first.
        for fill in batch.get("fills", []):
            if fill.get("status") == "filled" and fill.get("side") == "buy":
                cid = fill.get("client_id", "")
                if cid.startswith("b"):
                    self.legs_in += 1

        bar = None
        for b in batch.get("bars", []):
            if b.get("symbol") == SYMBOL:
                bar = b
                break
        if bar is None:
            return []  # gap minute: no new close, no decision
        close = int(bar["c"])
        self.closes.append(close)
        bar_idx = len(self.closes) - 1

        if state.warming_up:
            return []

        holding = state.positions.get(SYMBOL)
        qty = holding.qty if holding is not None else 0
        if qty <= 0:
            # Flat: reset all position state.
            self.entry_close = None
            self.peak = None
            self.legs_in = 0
            self.exiting = 0

        if self.exiting > 0:
            # Staged exit: one tranche per bar.
            if qty <= 0:
                self.entry_close = None
                self.peak = None
                self.legs_in = 0
                self.exiting = 0
                return []
            self.exiting -= 1
            if self.exiting == 0:
                leg_qty = qty
            else:
                leg_qty = qty // (self.exiting + 1)
            return [self._sell(state, close, qty, leg_qty, last=(self.exiting == 0))]

        if self.entry_close is not None:
            if close > self.peak:
                self.peak = close
            # Keep scaling in while momentum is non-negative.
            if (
                self.legs_in < MAX_LEGS
                and bar_idx - self.build_bar >= 1
                and bar_idx >= LOOKBACK
                and _bps(close, self.closes[bar_idx - LOOKBACK]) >= BUILD_BPS
                and state.cash >= LEG_NOTIONAL
            ):
                self.build_bar = bar_idx
                return [self._buy()]
            # Exit triggers: trailing stop, stop loss, max hold.
            if (
                _bps(close, self.peak) <= -TRAIL_BPS
                or _bps(close, self.entry_close) <= -STOP_BPS
                or bar_idx - self.entry_bar >= MAX_HOLD
            ):
                self.exiting = EXIT_LEGS - 1
                leg_qty = qty // EXIT_LEGS
                return [self._sell(state, close, qty, leg_qty, last=False)]
            return []

        # Flat: look for an entry.
        if bar_idx < LOOKBACK:
            return []
        if _bps(close, self.closes[bar_idx - LOOKBACK]) >= ENTRY_BPS:
            if state.cash >= LEG_NOTIONAL:
                self.entry_close = close
                self.entry_bar = bar_idx
                self.peak = close
                self.build_bar = bar_idx
                return [self._buy()]
        return []

    def _buy(self):
        return {
            "side": "buy",
            "client_id": self._cid("b"),
            "symbol": SYMBOL,
            "notional_quote_units": LEG_NOTIONAL,
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }

    def _sell(self, state, close, qty, leg_qty, last):
        # A sell below $100 at the latest close is rejected unless it empties
        # the position, so sell everything when a tranche would be too small.
        if not last and state.value(SYMBOL, leg_qty, close) < MIN_NOTIONAL:
            leg_qty = qty
            last = True
        if last:
            self.entry_close = None
            self.peak = None
            self.legs_in = 0
            self.exiting = 0
        if leg_qty <= 0:
            return None
        return {
            "side": "sell",
            "client_id": self._cid("s"),
            "symbol": SYMBOL,
            "qty": str(leg_qty),
            "max_slippage_bps": MAX_SLIPPAGE_BPS,
        }


def _on_batch(state, batch):
    orders = SCALPER.on_batch(state, batch)
    return [o for o in orders if o is not None]


SCALPER = Scalper()

if __name__ == "__main__":
    makefun_bars.run(_on_batch)
