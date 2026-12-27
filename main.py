"""Risk-first trend rotator for make.fun solana-bars-1h (bars-replay/v1).

Idea: beat equal-weight buy-and-hold by (a) concentrating up to the 25%
weight cap in the few symbols with a confirmed multi-horizon uptrend,
(b) holding cash when market breadth is weak, and (c) cutting losers with
a trailing stop instead of riding them down. Turnover is deliberately low:
the book is only rebalanced every few bars, inside a hysteresis band, so
the 10bps fee + 5bps slippage + pool impact is paid rarely.

Deterministic, long only, no lookahead: every signal uses closes up to and
including the current bar; orders fill at the next bar's open.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

# --- parameters -----------------------------------------------------------
REBALANCE_EVERY = 4        # bars between scheduled rebalances
MIN_HISTORY = 4            # closes needed before any entry
MAX_NAMES = 4              # 4 x 25% cap = fully invested at most
TARGET_WEIGHT = 0.245      # per name, just under the 25% cap
BAND = 0.05                # hysteresis: ignore weight drift inside +-5%
MIN_HOLD_BARS = 8          # no discretionary exit before this age
TRAIL_STOP = 0.06          # exit if close is 6% below peak close since entry
HARD_DROP_6H = -0.025      # exit if 6h return worse than -2.5% and below EMA12
VOL_CAP = 0.012            # hourly vol above this shrinks the position
VOL_REJECT = 0.03          # hourly vol above this: do not enter at all
ENTRY_SCORE_MIN = 0.0005   # blended trend score must clear +0.05%
STRONG_SCORE = 0.008       # score that justifies a lone position in weak breadth
INCUMBENT_BONUS = 0.004    # score bonus for names already held (anti-churn)
PORT_DD_HALVE = 0.05       # portfolio drawdown: halve target exposure
PORT_DD_FLAT = 0.10        # portfolio drawdown: flatten + cooldown
COOLDOWN_BARS = 6
MAX_SLIPPAGE_BPS = 150
MIN_NOTIONAL = 1_000_000   # quote units (1 USDC), harness floor

# --- bot state ------------------------------------------------------------
closes = {}        # symbol -> list of float closes, oldest first
entry_bar = {}     # symbol -> seq when the current position was opened
peak_close = {}    # symbol -> highest close since entry
orders_sent = 0
equity_peak = 0
cooldown_until = -1
last_seq = -1


def ret(hist, n):
    """Return over the last n bars, or None without enough history."""
    if len(hist) <= n:
        return None
    base = hist[-1 - n]
    if base <= 0:
        return None
    return hist[-1] / base - 1.0


def ema(hist, span):
    if not hist:
        return None
    k = 2.0 / (span + 1.0)
    value = hist[0]
    for price in hist[1:]:
        value += k * (price - value)
    return value


def hourly_vol(hist, n=12):
    """Std-dev of the last n hourly log returns (downside moves count double)."""
    if len(hist) < 4:
        return 0.0
    rets = []
    for i in range(max(1, len(hist) - n), len(hist)):
        if hist[i - 1] > 0:
            r = math.log(hist[i] / hist[i - 1])
            rets.append(r * 1.4 if r < 0 else r)
    if len(rets) < 3:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / len(rets)
    return math.sqrt(var)


def trend_score(hist):
    """Blended multi-horizon trend, penalised by drawdown from the 24h peak.

    Horizons that are not available yet are dropped and the rest
    renormalised, so the bot can act early in a 72-bar window instead of
    waiting a full day for confirmation.
    """
    parts = []
    for n, w in ((6, 0.50), (12, 0.32), (24, 0.18)):
        r = ret(hist, n)
        if r is not None:
            parts.append((r, w))
    if not parts:
        r = ret(hist, max(1, len(hist) - 1))
        if r is None:
            return None
        parts = [(r, 1.0)]
    total_w = sum(w for _, w in parts)
    score = sum(r * w for r, w in parts) / total_w
    peak24 = max(hist[-24:])
    if peak24 > 0:
        dd = hist[-1] / peak24 - 1.0          # <= 0
        score += 0.35 * dd                    # damaged trends rank lower
    return score


def breadth(symbols):
    """Fraction of symbols in an uptrend (12h return, else 6h, else since start)."""
    up = 0
    counted = 0
    for sym in symbols:
        hist = closes.get(sym, [])
        r = ret(hist, 12)
        if r is None:
            r = ret(hist, 6)
        if r is None and len(hist) >= 2:
            r = hist[-1] / hist[0] - 1.0
        if r is None:
            continue
        counted += 1
        if r > 0:
            up += 1
    if counted == 0:
        return 0.0
    return up / counted


def exposure_for(breadth_frac, best_score):
    """Target number of names from market breadth; cash when regime is weak."""
    if breadth_frac >= 0.55:
        return MAX_NAMES
    if breadth_frac >= 0.40:
        return 3
    if breadth_frac >= 0.28:
        return 2 if (best_score is not None and best_score >= STRONG_SCORE) else 1
    if best_score is not None and best_score >= STRONG_SCORE * 1.8:
        return 1
    return 0


def on_batch(state, batch):
    global orders_sent, equity_peak, cooldown_until, last_seq
    seq = state.seq
    last_seq = seq
    for bar in batch.get("bars", []):
        sym = bar["symbol"]
        closes.setdefault(sym, []).append(float(int(bar["c"])))
    if state.warming_up:
        return []

    equity = state.equity
    if equity > equity_peak:
        equity_peak = equity
    port_dd = 0.0
    if equity_peak > 0:
        port_dd = 1.0 - equity / equity_peak

    symbols = sorted(state.symbols.keys())
    held = {s: h for s, h in state.positions.items() if h.qty > 0}
    for sym in list(entry_bar):
        if sym not in held:
            del entry_bar[sym]
            peak_close.pop(sym, None)
    for sym in held:
        if sym not in entry_bar:
            entry_bar[sym] = seq
            peak_close[sym] = closes[sym][-1] if closes.get(sym) else 0.0
        elif closes.get(sym):
            peak_close[sym] = max(peak_close.get(sym, 0.0), closes[sym][-1])

    orders = []

    def sell_all(sym):
        qty = held[sym].qty
        if qty > 0:
            orders.append({"side": "sell", "symbol": sym, "qty": qty,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})

    # Portfolio circuit breaker: deep drawdown flattens and cools down.
    if port_dd >= PORT_DD_FLAT and held:
        for sym in sorted(held):
            sell_all(sym)
        cooldown_until = seq + COOLDOWN_BARS
        orders_sent += len(orders)
        return orders
    if seq < cooldown_until:
        return []

    # Hard exits are checked every bar, scheduled rebalances are not.
    exited = set()
    for sym in sorted(held):
        hist = closes.get(sym, [])
        if len(hist) < 2:
            continue
        peak = peak_close.get(sym, hist[-1])
        trail_hit = peak > 0 and hist[-1] <= peak * (1.0 - TRAIL_STOP)
        r6 = ret(hist, 6)
        ema12 = ema(hist[-24:], 12)
        drop_hit = (r6 is not None and r6 <= HARD_DROP_6H
                    and ema12 is not None and hist[-1] < ema12)
        if trail_hit or drop_hit:
            sell_all(sym)
            exited.add(sym)
    if exited:
        orders_sent += len(orders)
        return orders

    if seq % REBALANCE_EVERY != 0:
        return []
    if equity <= 0:
        return []

    # Rank every symbol with enough history by trend score.
    scored = []
    for sym in symbols:
        hist = closes.get(sym, [])
        if len(hist) < MIN_HISTORY:
            continue
        score = trend_score(hist)
        if score is None:
            continue
        if sym in held:
            score += INCUMBENT_BONUS
        scored.append((score, sym))
    if not scored:
        return []
    scored.sort(key=lambda item: (-item[0], item[1]))
    best_score = scored[0][0]

    br = breadth(symbols)
    n_names = exposure_for(br, best_score)
    if port_dd >= PORT_DD_HALVE:
        n_names = min(n_names, 2)
    # Early in the window the regime is unproven: scale in, do not plunge.
    if seq < 12:
        n_names = min(n_names, 2)
    elif seq < 24 and br < 0.85:
        n_names = min(n_names, 3)

    # Trade-count guardrail insurance: late in the window, if we have barely
    # traded (e.g. a long cash regime), take the two least-bad trends small
    # rather than finish under the 8-trade minimum.
    late_fill = seq >= 54 and orders_sent < 8
    if late_fill and n_names < 2:
        n_names = 2

    targets = {}
    for score, sym in scored:
        if len(targets) >= n_names:
            break
        hist = closes[sym]
        vol = hourly_vol(hist)
        if sym not in held:
            if vol > VOL_REJECT:
                continue
            if score < ENTRY_SCORE_MIN and not late_fill:
                continue
            r6 = ret(hist, 6)
            if r6 is not None and r6 < -0.004 and not late_fill:
                continue  # do not buy into a falling knife
            r12 = ret(hist, 12)
            if r12 is not None and r12 <= 0 and score < 0.015 and not late_fill:
                continue  # bounce inside a downtrend, not a trend
        weight = TARGET_WEIGHT
        if sym not in held:
            weight = min(weight, 0.13)  # scale in: first tranche half size,
            # topped up at later rebalances only if the trend persists
        if vol > VOL_CAP:
            weight = max(0.08, weight * VOL_CAP / vol)
        if late_fill and score < ENTRY_SCORE_MIN:
            weight = min(weight, 0.12)
        targets[sym] = weight

    # Sells first: names that fell out of the target book (respecting min
    # hold unless their trend has outright broken), then trims.
    cash_after_sells = state.cash  # sells do not fund same-reply buys; buys
    # below are sized against cash on hand only, which keeps us solvent.
    for sym in sorted(held):
        hist = closes.get(sym, [])
        age = seq - entry_bar.get(sym, seq)
        if sym not in targets:
            score = trend_score(hist) if len(hist) >= MIN_HISTORY else None
            broken = score is not None and score < -0.01
            regime_exit = br < 0.35 and score is not None and score < 0
            if age >= MIN_HOLD_BARS or broken or regime_exit:
                sell_all(sym)
            continue
        current_w = state.value(sym, held[sym].qty) / equity
        if current_w > targets[sym] + BAND and age >= MIN_HOLD_BARS:
            excess_frac = (current_w - targets[sym]) / current_w
            qty = int(held[sym].qty * excess_frac)
            if qty > 0 and state.value(sym, qty) >= MIN_NOTIONAL:
                orders.append({"side": "sell", "symbol": sym, "qty": qty,
                               "max_slippage_bps": MAX_SLIPPAGE_BPS})

    # Buys: top up target names that are underweight by more than the band.
    budget = cash_after_sells
    for sym in sorted(targets, key=lambda s: -targets[s]):
        held_qty = held[sym].qty if sym in held else 0
        current_w = state.value(sym, held_qty) / equity if held_qty else 0.0
        gap = targets[sym] - current_w
        if held_qty and gap <= BAND:
            continue
        if gap <= 0:
            continue
        notional = int(gap * equity)
        room = state.weight_room(sym)
        notional = min(notional, room, budget)
        if notional < MIN_NOTIONAL:
            continue
        orders.append({"side": "buy", "symbol": sym,
                       "notional_quote_units": notional,
                       "max_slippage_bps": MAX_SLIPPAGE_BPS})
        budget -= notional

    orders_sent += len(orders)
    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
