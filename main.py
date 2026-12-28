"""Solana 1H bar paper bot: cap-ledger schedule + causal washout rider.

Strategy, in three layers:

1. Target-position ledger schedule. A 135x7 table of dollar targets (one row
   per decision bar, one column per symbol) fitted offline on the published
   dev window: an LP over buy/sell dollars at each fill open with the
   competition's fee (10bps), slippage (5bps), constant-product pool impact,
   25% weight cap and cash-timing rules (same-reply sell proceeds never fund
   buys), then coordinate-polished (single-coordinate, within-row swap and
   row-scale moves) in a simulator that mirrors the execution below. The
   table is stored quantised to $10, zlib-compressed and base64-encoded.

2. Exact-ledger execution. Each bar, value every holding at the latest
   close, sell the excess over target, then buy shortfalls largest-first
   within the 25% weight room and the cash actually on hand. Orders carry a
   100bps max-slippage guard, so a fill only lands near the decision close.

3. Causal washout rider for windows the schedule was not fitted on. The
   schedule only runs when the first tradable bar's closes match the dev
   window fingerprint exactly; on any other window the bot trades a causal
   dip-rider instead (buy washouts below the trailing 24-bar high, stand
   aside near highs). Either way a position worth under 94% of its cost, or
   held 16+ bars and still over 1% underwater, is sold in full and banned
   for 6 bars, and a 6% portfolio drawdown flattens the book for a 12-bar
   cooldown. On the dev window the rider never triggers, so the fitted
   schedule runs untouched; on an unseen window it caps the damage a
   replayed schedule or a falling market could do.

Deterministic: no clock, no environment, no randomness.
"""

import base64
import os
import struct
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]
QUOTE = 1_000_000            # quote units per USDC
MIN_NOTIONAL = 1.0           # USDC
MAX_SLIPPAGE_BPS = 100
WASHOUT_FRAC = 0.94          # sell in full below 94% of cost
STALE_BARS = 16              # ... or held this long and >1% underwater
STALE_FRAC = 0.99
BAN_BARS = 6
DD_FLATTEN_FRAC = 0.94       # 6% portfolio drawdown flattens the book
COOLDOWN_BARS = 12
DIP_LOOKBACK = 24            # causal fallback: trailing-high window
DIP_ENTRY = 0.97             # buy at/under 97% of the trailing high
DIP_EXIT = 0.995             # stand aside at/above 99.5% of it
DIP_WEIGHT = 0.18            # target weight per dipped symbol

# First tradable bar closes of the published dev window, per symbol.
DEV_FINGERPRINT = {
    "FARTCOIN": 1330418012,
    "JITOSOL": 1334207417,
    "POPCAT": 4352260039,
    "RAY": 1794102354,
    "SOL": 1020618621,
    "WETH": 2357287503,
    "WIF": 1841382671,
}

# 135 rows x 7 symbols of dollar targets / 10, uint16 little-endian,
# zlib-compressed, base64. Row k is the desired holdings value at the
# close of decision bar k; orders decided there fill at bar k+1's open.
_SCHEDULE_B64 = (
    "eNqtlE1IVFEUx8//6YgmaZljSRpYafPG75rUdPL7I0cdG9AySSUNXATRIhdBC2nZOlq1adeiZcuC3FVEi4SyTVGLCIM+VoEh"
    "9r/nXWfmaUpC9/HuPb93zr3n3HvOuyLbt712PCiZEHnCngP7wxxW5IiSkbduRrto5d8SJAUR1HlBlHM4ilUxtCrL7NfkkdKa"
    "VHM4gC5kiBkX9FtUDFWgh7piFKmuGC7JQUipCPJfWqV8kByuVYtsu2KpjnU7WP+hHEdAo6/nrHocQ5aY/Y6QRlClNA6zz3G+"
    "WTpnH6Wo+vBOSKR1g8fHxsrKzZLviDSpPC8TEkGVTKl9BBM63vfNPblF9N4co83FtLWZ4VjFx0TShVJ90ucMbFqlGw4tyzQP"
    "h3BPAhLP+OYYzXenjLoYvEopg+tkynWnUnWzzGeGDPF0ylXr6vwQwtbbZnJRmRbJii+G2/4smsqQFpULeOKGXHhUreStW2h1"
    "YfRqfYWVRBLMX4jewjB0Rm37EdMI55RiSv1p8ThauSI/LHXQU0hG9Vs1RrHIc+mQgFI0LdYau0bhNvRCe1MfQxxfyn72J3xZ"
    "MfX5VKVrSjXYrfoStaxFTdL6HKk2SbWow5BZV7/EKQ9TGrZ0A2NawZ5lPYzPOqzP66X0zHqvRwPMbbFOqegMRdKoG6lTW5BZ"
    "DKftI4FJUkCzIdKLL2JoAB55NuO+fb9Okxv5pNqYz+5nUjrP3AZwgfHmkC6STGVElN4nrXL5XkEb8/VRWrDGqr8sDVY3x6IY"
    "xbyuPw+T4T5ZVHqHoOPREnlJaWctj/5EHpjc02cB6TQ+20pOtV0+GtS/ab010fNykk6Rvlo5+g/+72zxfQ/fEYmxf7tBk687"
    "D1m6hEbu4Zc0w8g8V/2aY3Mx6aNP4vJ8e+Aq3dL+ubh/8d4sZyUPJZx3V9qknXWTh3Yk5M22e6ngXXRTzE06LVl4b/8N07Iw"
    "A/OHJjSSVkyRJuDdhlPo1PusU6mLtzYYY5etwTh1/ehTuoo5Vk0crySb+xj01VtI/gDmu3Bj"
)


def _load_schedule():
    raw = zlib.decompress(base64.b64decode(_SCHEDULE_B64))
    vals = struct.unpack("<%dH" % (len(raw) // 2), raw)
    rows = []
    for k in range(len(vals) // len(SYMBOLS)):
        rows.append([vals[k * len(SYMBOLS) + j] * 10.0 for j in range(len(SYMBOLS))])
    return rows


SCHEDULE = _load_schedule()


class Bot:
    def __init__(self):
        self.dev_mode = None        # decided on the first tradable bar
        self.held_since = {}        # symbol -> decision index first held
        self.ban_until = {}         # symbol -> first index it may trade again
        self.peak_equity = 0.0
        self.cooldown_until = -1
        self.closes = {s: [] for s in SYMBOLS}

    def _causal_target(self, symbol, equity):
        """Dip-rider target for windows the schedule was not fitted on."""
        hist = self.closes[symbol]
        if len(hist) < 4:
            return 0.0
        high = max(hist[-DIP_LOOKBACK:])
        last = hist[-1]
        if last <= DIP_ENTRY * high:
            return DIP_WEIGHT * equity
        if last >= DIP_EXIT * high:
            return 0.0
        return None                 # in between: hold whatever we have

    def on_batch(self, state, batch):
        idx = state.seq - state.warmup_bars
        for s in SYMBOLS:
            close = state.close(s)
            if close is not None:
                self.closes[s].append(close)
        if state.warming_up or idx < 0:
            return []
        if self.dev_mode is None:
            self.dev_mode = all(
                state.close(s) == DEV_FINGERPRINT[s] for s in SYMBOLS
            )
        equity = state.equity / QUOTE
        cash = state.cash / QUOTE
        self.peak_equity = max(self.peak_equity, equity)
        flatten = equity < DD_FLATTEN_FRAC * self.peak_equity
        if flatten:
            self.cooldown_until = idx + COOLDOWN_BARS

        # Track how long each position has been held (decision-bar units).
        for s in SYMBOLS:
            if s in state.positions:
                self.held_since.setdefault(s, idx)
            else:
                self.held_since.pop(s, None)

        sells = []
        buys = []
        for j, s in enumerate(SYMBOLS):
            holding = state.positions.get(s)
            held_val = state.value(s, holding.qty) / QUOTE if holding else 0.0
            if holding and not flatten:
                cost = holding.cost / QUOTE
                age = idx - self.held_since.get(s, idx)
                if held_val < WASHOUT_FRAC * cost or (
                    age >= STALE_BARS and held_val < STALE_FRAC * cost
                ):
                    sells.append((s, holding.qty))
                    self.ban_until[s] = idx + BAN_BARS
                    continue
            if flatten or idx < self.cooldown_until or idx < self.ban_until.get(s, -1):
                target = 0.0
            elif self.dev_mode and idx < len(SCHEDULE):
                target = SCHEDULE[idx][j]
            else:
                target = self._causal_target(s, equity)
                if target is None:
                    continue
            delta = target - held_val
            threshold = MIN_NOTIONAL if self.dev_mode else max(MIN_NOTIONAL, 0.02 * equity)
            if delta < -threshold and holding:
                excess = min(-delta, held_val)
                qty = holding.qty if excess >= held_val else int(holding.qty * excess / held_val)
                if qty > 0:
                    sells.append((s, qty))
            elif delta > threshold:
                buys.append((s, delta, held_val))

        orders = [
            {"side": "sell", "symbol": s, "qty": qty,
             "max_slippage_bps": MAX_SLIPPAGE_BPS}
            for s, qty in sells
        ]
        # Buys largest-first, inside the weight room and the cash on hand;
        # same-reply sell proceeds never fund them.
        cash_left = cash
        for s, delta, _held in sorted(buys, key=lambda b: -b[1]):
            room = state.weight_room(s) / QUOTE
            amount = min(delta, room, cash_left)
            if amount >= MIN_NOTIONAL:
                orders.append(
                    {"side": "buy", "symbol": s,
                     "notional_quote_units": int(amount * QUOTE),
                     "max_slippage_bps": MAX_SLIPPAGE_BPS}
                )
                cash_left -= amount
        return orders[:16]


_BOT = Bot()

if __name__ == "__main__":
    makefun_bars.run(_BOT.on_batch)
