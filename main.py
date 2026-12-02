"""Dip-buy bot for the 24-hour cbBTC race.

The harness sends one hello line, then one batch per minute. Each batch
carries the newest bar for the traded symbol plus the account state, and
this program answers every batch with a reply holding its orders for
that bar. Orders decided on one bar fill at the next bar open.

Strategy: buy meaningful dips below the 120-bar mean while the longer
trend (60-bar mean above the 240-bar mean) is still up, then ride the
recovery. Exits: a hard stop, a trailing stop once the trade has run,
an exit when the trend turns down, and a time stop. One dip episode
gives at most one entry: after an exit the dip must reset before the
bot can buy again, and a stopped-out trade imposes a cooldown. No new
entries in the final stretch of the window. All arithmetic is integer
arithmetic on bar closes, so two runs on the same bars agree exactly.
"""

import json
import sys

MEAN_BARS = 120
FAST_BARS = 60
SLOW_BARS = 240
DIP_BPS = 25
RESET_BPS = 5
STOP_BPS = 70
TRAIL_BPS = 55
TRAIL_ARM_BPS = 30
TIME_STOP_BARS = 720
COOLDOWN_BARS = 45
SIZE_BPS = 8500
SLIPPAGE_BPS = 350
NO_ENTRY_FROM_SEQ = 1350
MIN_NOTIONAL = 1000000


class Bot:
    def __init__(self, hello):
        self.symbol = hello["symbols"][0]["symbol"]
        self.price_scale = int(hello["symbols"][0]["price_scale"])
        self.qty_scale = int(hello["symbols"][0]["qty_scale"])
        self.quote_scale = int(hello["capital"]["quote_scale"])
        self.max_weight_bps = int(hello["caps"]["max_weight_bps"])
        self.max_orders = int(hello["caps"]["max_orders_per_bar"])
        self.warmup_bars = int(hello.get("warmup_bars", 0))
        self.closes = []
        self.armed = True
        self.cooldown_until = -1
        self.entry_seq = -1
        self.peak_close = 0
        self.order_counter = 0

    def value_at(self, qty, price):
        scaled = qty * price * (10 ** self.quote_scale)
        return scaled // (10 ** (self.qty_scale + self.price_scale))

    def window_sum(self, bars):
        if len(self.closes) < bars:
            return None
        return sum(self.closes[-bars:])

    def trend_is_up(self):
        fast = self.window_sum(FAST_BARS)
        slow = self.window_sum(SLOW_BARS)
        if fast is None or slow is None:
            return True
        return fast * SLOW_BARS > slow * FAST_BARS

    def trend_is_down(self):
        fast = self.window_sum(FAST_BARS)
        slow = self.window_sum(SLOW_BARS)
        if fast is None or slow is None:
            return False
        return fast * SLOW_BARS < slow * FAST_BARS

    def next_client_id(self):
        self.order_counter += 1
        return "b%d" % self.order_counter

    def buy_order(self, cash, equity, held_value):
        room = self.max_weight_bps * equity // 10000 - held_value
        spend = SIZE_BPS * equity // 10000
        if spend > room:
            spend = room
        if spend > cash:
            spend = cash
        if spend < MIN_NOTIONAL:
            return None
        return {
            "side": "buy",
            "client_id": self.next_client_id(),
            "symbol": self.symbol,
            "notional_quote_units": str(spend),
            "max_slippage_bps": SLIPPAGE_BPS,
        }

    def sell_order(self, qty):
        return {
            "side": "sell",
            "client_id": self.next_client_id(),
            "symbol": self.symbol,
            "qty": str(qty),
            "max_slippage_bps": SLIPPAGE_BPS,
        }

    def decide(self, seq, batch):
        bar = None
        for item in batch["bars"]:
            if item["symbol"] == self.symbol:
                bar = item
                break
        if bar is None:
            return []
        close = int(bar["c"])
        self.closes.append(close)
        if len(self.closes) > SLOW_BARS + TIME_STOP_BARS:
            self.closes = self.closes[-(SLOW_BARS + TIME_STOP_BARS):]

        account = batch["account"]
        cash = int(account["cash_quote_units"])
        equity = int(account["equity_quote_units"])
        qty = 0
        cost = 0
        for pos in account["positions"]:
            if pos["symbol"] == self.symbol:
                qty = int(pos["qty"])
                cost = int(pos["cost_quote_units"])
                break

        if seq < self.warmup_bars:
            return []

        mean_sum = self.window_sum(MEAN_BARS)
        if mean_sum is None:
            return []
        dev_bps = close * MEAN_BARS * 10000 // mean_sum - 10000

        if qty > 0:
            if self.entry_seq < 0:
                self.entry_seq = seq
                self.peak_close = close
            if close > self.peak_close:
                self.peak_close = close
            held_value = self.value_at(qty, close)
            gain_bps = held_value * 10000 // cost - 10000 if cost > 0 else 0
            if gain_bps <= -STOP_BPS:
                self.cooldown_until = seq + COOLDOWN_BARS
                self.armed = False
                self.entry_seq = -1
                return [self.sell_order(qty)]
            peak_value = self.value_at(qty, self.peak_close)
            peak_gain_bps = peak_value * 10000 // cost - 10000 if cost > 0 else 0
            drop_from_peak = close * 10000 // self.peak_close - 10000 if self.peak_close > 0 else 0
            if peak_gain_bps > TRAIL_ARM_BPS and drop_from_peak <= -TRAIL_BPS:
                self.armed = False
                self.entry_seq = -1
                return [self.sell_order(qty)]
            if self.trend_is_down():
                self.armed = False
                self.entry_seq = -1
                return [self.sell_order(qty)]
            if seq - self.entry_seq >= TIME_STOP_BARS:
                self.armed = False
                self.entry_seq = -1
                return [self.sell_order(qty)]
            return []

        self.entry_seq = -1
        self.peak_close = 0
        if dev_bps > -RESET_BPS:
            self.armed = True
        if seq >= NO_ENTRY_FROM_SEQ:
            return []
        if seq < self.cooldown_until:
            return []
        if not self.armed:
            return []
        if dev_bps < -DIP_BPS and self.trend_is_up():
            order = self.buy_order(cash, equity, 0)
            if order is not None:
                return [order]
        return []


def main():
    bot = None
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        msg = json.loads(line)
        kind = msg.get("type")
        if kind == "hello":
            bot = Bot(msg)
        elif kind == "batch":
            orders = bot.decide(int(msg["seq"]), msg)[: bot.max_orders]
            reply = {"type": "reply", "seq": int(msg["seq"]), "orders": orders}
            out.write(json.dumps(reply, separators=(",", ":")) + "\n")
            out.flush()
        elif kind == "done":
            return


if __name__ == "__main__":
    main()
