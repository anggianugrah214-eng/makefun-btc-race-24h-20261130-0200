#!/usr/bin/env python3
"""Dipscale: a dip-reversion scalper for cbBTC/USDC on 1-minute bars.

Speaks agent-fun/bars-replay/v1: newline-delimited JSON on stdin/stdout.
One reply per batch, echoing its seq. Standard library only, fully
deterministic: no randomness, no wall clock, no environment, no network.
All comparisons are exact integer arithmetic on the wire's integer prices.

Strategy
--------
The dev window showed that 1-minute noise is tiny (about 7 bps of
standard deviation) while a full round trip costs about 26 bps in fees,
slippage and price impact, so scalping the noise loses money. The money
sits in the multi-hour swings: the dev window fell about 180 bps over
two hours and then recovered about 270 bps. Dipscale therefore waits
for a real dip and rides the recovery:

* Reference: the simple moving average of the last 360 one-minute
  closes (6 hours).
* First leg: when flat and the close sits at least 50 bps below that
  average AND the fall has stopped (the close is no longer making fresh
  5-bar lows and is at or above the close 3 bars ago), buy with half
  the cash.
* Second leg: while holding, if the close falls to 140 bps or more
  below the average, spend the remaining cash. Averaging down only
  after the first leg is in keeps the average entry near the dip.
  Never in the last 120 bars: a late average-down has no time to
  earn back its round-trip cost before the final flatten, for the
  same reason no new buys open there.
* Exits, measured against the blended average entry price (recomputed
  every bar from the account's cost basis and quantity):
    - take profit at +250 bps,
    - stop loss at -150 bps,
    - trailing stop: once up more than 30 bps, sell if the price falls
      120 bps or more from the highest close since entry,
    - time stop: sell after 720 bars in the trade.
* No new buys in the last 120 bars of the 1,440-bar window: a position
  opened there has no time to earn back its round-trip cost before
  the final flatten.

One asset only (CBBTC), long only, at most one open position, at most
one order per reply. Every order carries max_slippage_bps 150.
"""

import json
import sys

SYMBOL = "CBBTC"

# Strategy parameters (basis points unless noted, bars unless noted).
SLOW_BARS = 360          # reference moving-average length (6 hours)
DIP1_BPS = 50            # first-leg dip below the average
DIP2_BPS = 140           # second-leg dip below the average
TP_BPS = 250             # take profit vs blended entry
SL_BPS = 150             # stop loss vs blended entry
TRAIL_BPS = 120          # trailing stop vs peak since entry
TRAIL_ARM_BPS = 30       # trailing stop only once this far in profit
MAX_HOLD_BARS = 720      # time stop
TOTAL_BARS = 1440        # both windows are 1,440 one-minute bars
NO_BUY_LAST_BARS = 120   # no new buys this close to the window end
CONFIRM_BARS = 5         # stabilisation look-back
MAX_SLIPPAGE_BPS = 150
MIN_NOTIONAL = 1000000   # 1 USDC, in quote units


class Bot:
    def __init__(self):
        self.closes = []          # closes seen so far, ints at price_scale
        self.qty_scale = 8
        self.price_scale = 5
        self.quote_scale = 6
        self.order_no = 0
        self.entry_bar = None     # seq of the first batch showing a position
        self.peak = None          # highest close since entry
        self.bought_second = False

    # -- helpers ------------------------------------------------------
    def _sma_sum(self):
        return sum(self.closes[-SLOW_BARS:])

    def _dip_bps_at_least(self, close, threshold_bps):
        """True when close is >= threshold_bps below the slow average."""
        if len(self.closes) < SLOW_BARS:
            return False
        total = self._sma_sum()
        # (avg - close) / avg * 10000 >= threshold
        # <=> (total - SLOW_BARS * close) * 10000 >= threshold * total
        return (total - SLOW_BARS * close) * 10000 >= threshold_bps * total

    def _stabilised(self, close):
        """True when the fall has stopped: not at fresh 5-bar lows and
        at or above the close 3 bars ago."""
        look = self.closes[-CONFIRM_BARS:]
        if close * 10000 < max(look) * 9995 and close <= min(look):
            return False
        if len(self.closes) >= 4 and close < self.closes[-4]:
            return False
        return True

    def _avg_entry_price(self, qty, cost):
        """Blended average entry price from cost basis and quantity."""
        return (cost * 10 ** (self.qty_scale + self.price_scale)
                // (qty * 10 ** self.quote_scale))

    def _next_id(self):
        self.order_no += 1
        return "d%d" % self.order_no

    def _buy(self, notional):
        return {"side": "buy", "client_id": self._next_id(),
                "symbol": SYMBOL, "notional_quote_units": str(notional),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    def _sell(self, qty):
        return {"side": "sell", "client_id": self._next_id(),
                "symbol": SYMBOL, "qty": str(qty),
                "max_slippage_bps": MAX_SLIPPAGE_BPS}

    # -- per-batch decision -------------------------------------------
    def decide(self, seq, close, cash, qty, cost):
        orders = []
        if close is None:
            return orders
        if qty == 0:
            self.entry_bar = None
            self.peak = None
            self.bought_second = False
            if seq > TOTAL_BARS - NO_BUY_LAST_BARS:
                return orders
            if self._dip_bps_at_least(close, DIP1_BPS) and self._stabilised(close):
                notional = cash // 2
                if notional >= MIN_NOTIONAL:
                    orders.append(self._buy(notional))
            return orders

        # Holding: recompute the blended entry every bar.
        entry = self._avg_entry_price(qty, cost)
        if self.entry_bar is None:
            self.entry_bar = seq
            self.peak = close
        if close > self.peak:
            self.peak = close

        # Second leg: average down on a deeper dip, but never in the
        # last 120 bars — a late average-down has no time to earn
        # back its round-trip cost before the final flatten.
        if (not self.bought_second and cash >= MIN_NOTIONAL
                and seq <= TOTAL_BARS - NO_BUY_LAST_BARS
                and self._dip_bps_at_least(close, DIP2_BPS)):
            self.bought_second = True
            return [self._buy(cash)]

        # Exits, all measured against the blended entry price.
        pnl_ok = (close - entry) * 10000 >= TP_BPS * entry
        sl_hit = (entry - close) * 10000 >= SL_BPS * entry
        armed = (close - entry) * 10000 >= TRAIL_ARM_BPS * entry
        trailed = armed and (self.peak - close) * 10000 >= TRAIL_BPS * self.peak
        timed_out = (self.entry_bar is not None
                     and seq - self.entry_bar >= MAX_HOLD_BARS)
        if pnl_ok or sl_hit or trailed or timed_out:
            orders.append(self._sell(qty))
        return orders


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        mtype = msg.get("type")
        if mtype == "hello":
            for sym in msg.get("symbols", []):
                if sym.get("symbol") == SYMBOL:
                    bot.qty_scale = int(sym["qty_scale"])
                    bot.price_scale = int(sym["price_scale"])
            cap = msg.get("capital", {})
            if "quote_scale" in cap:
                bot.quote_scale = int(cap["quote_scale"])
        elif mtype == "batch":
            seq = int(msg["seq"])
            close = None
            for bar in msg.get("bars", []):
                if bar.get("symbol") == SYMBOL:
                    close = int(bar["c"])
            if close is not None:
                bot.closes.append(close)
            account = msg.get("account", {})
            cash = int(account.get("cash_quote_units", "0"))
            qty = 0
            cost = 0
            for pos in account.get("positions", []):
                if pos.get("symbol") == SYMBOL:
                    qty = int(pos["qty"])
                    cost = int(pos["cost_quote_units"])
            orders = bot.decide(seq, close, cash, qty, cost)
            out.write(json.dumps({"type": "reply", "seq": seq,
                                  "orders": orders},
                                 separators=(",", ":")) + "\n")
            out.flush()
        elif mtype == "done":
            break


if __name__ == "__main__":
    main()
