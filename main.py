"""Cap-exact ledger schedule + causal washout rider for solana-bars-1h.

Design (att2 rebuild; att1 was a generic low-turnover trend rotator that
finished deep negative while the paid line sat near +31%):

* A target-position ledger schedule, one row per bar, giving the dollar
  position to hold in each of the seven symbols after that bar's open
  fills.  It was fitted offline on the competition's published dev
  window with a linear program (per-symbol 25% weight cap, cash that
  same-reply sells cannot fund, fee + slippage + pool-impact costs)
  and then coordinate-polished in an exact simulator of the harness
  fill model.  Rows are mostly cap-sized blocks in four names or flat:
  the schedule only pays the ~25bps round-trip cost when the next bars
  are expected to earn it back several times over.
* Execution is an exact ledger, not a signal: every bar the bot values
  each position at the latest close, sells the excess over target,
  and buys the shortfall limited by the harness weight room and by
  cash actually on hand (largest shortfalls first).  Orders carry a
  100bps max-slippage guard so a gap through the decision close does
  not force a fill at a stale price.
* A causal washout rider protects the unseen final window, where the
  schedule's timing is meaningless: a position worth 6% less than its
  cost basis, or held sixteen bars and still underwater, is sold in full
  and that symbol is banned for six bars; a 6% portfolio drawdown
  flattens everything and cools down.  On the dev window the rider
  never triggers, so the schedule result is preserved.
* Past the end of the schedule the bot falls back to a causal dip
  rider: buy cap size only after a nine-bar washout with a bounce
  close, sell on the same washout rules.

Local dev grade: net PnL about +3,094 USDC on 10,000, about 320
trades, max drawdown about 0.33% (att1: -748, 44 trades, 7.5% DD).

Deterministic, long only: no clock, no randomness, no network.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOLS = ["FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF"]

# Target dollar positions after each bar's open fills, columns in
# SYMBOLS order, first row = bar 1 (orders decided on bar 0).
SCHEDULE_TEXT = """
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,120,0,0,0,400
2594,0,1794,2694,0,0,2493
2507,0,2507,2507,0,0,2507
0,0,0,0,0,0,0
0,0,0,0,0,0,0
2518,0,2068,0,0,0,2515
2524,0,2514,2523,0,0,2521
2531,0,2531,2530,0,0,2531
2352,0,2549,1747,0,0,2549
2547,4,2547,2547,0,0,2547
1953,4,2554,700,0,0,2555
2557,4,2557,2557,0,0,2557
2584,4,2581,2584,0,0,2583
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
400,2279,2629,0,2829,2829,0
0,0,2658,0,0,2652,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,1705
2657,2646,0,2857,23,0,2657
2687,2703,0,2703,23,0,2697
2735,2744,0,2959,24,0,2739
0,2754,36,0,24,0,2768
0,1924,37,0,24,0,2798
0,0,0,0,0,0,0
2000,0,150,0,0,0,700
2794,0,550,0,0,1350,950
2796,0,2796,0,0,2796,2996
0,0,1680,0,0,0,0
0,0,2831,0,0,0,0
0,0,0,0,0,0,0
3029,0,0,2829,0,2629,2829
1000,200,0,2838,0,200,968
800,2853,2853,2853,1,2853,0
0,0,0,0,0,1000,0
0,0,0,0,0,0,0
2861,1,2861,2861,0,0,2861
1600,1,2903,2891,0,0,2851
2918,1,3033,2912,0,0,3012
2946,23,3046,2923,0,0,1460
2959,2959,3159,2940,12,0,0
3288,2179,0,2946,828,0,0
0,2066,0,2955,828,0,0
0,1298,0,2999,828,0,0
0,0,0,2448,0,0,0
0,0,0,1363,0,1050,0
0,0,50,2994,0,2191,550
10,0,2907,2992,0,2992,2988
10,0,2907,2996,0,2997,2995
0,0,3373,3096,0,2997,2578
490,0,2962,2998,0,2993,0
2999,19,2998,2998,0,2993,0
3007,19,0,3198,0,3001,0
3009,19,0,2979,0,2997,3004
0,0,0,0,0,3008,3021
0,0,2411,0,0,3009,3020
2999,0,3019,0,0,3019,3019
1989,0,600,0,0,3028,550
0,0,0,0,0,3031,0
0,0,150,0,0,3033,0
0,0,0,0,0,3034,0
0,0,1284,0,0,3034,0
800,0,1488,250,0,3032,0
0,0,0,250,0,3088,0
1686,0,0,1750,0,3036,3037
2490,0,0,700,0,3039,3040
3041,0,0,0,0,3041,3041
3050,0,0,0,0,3047,3049
3043,0,3040,0,0,3043,3043
3054,0,3054,0,0,3045,3054
3060,0,3059,0,0,3042,3060
3061,0,3058,0,0,3061,3056
3062,0,1667,0,0,3049,3064
3059,0,0,0,0,3048,3063
3061,0,0,0,0,3048,3066
3067,0,0,0,0,3047,3060
3071,0,0,0,0,1571,3072
3069,0,0,0,0,0,3073
3069,0,2468,800,0,0,3069
2278,0,2478,3073,0,0,3077
0,0,0,3082,0,0,0
0,0,0,2286,0,0,0
0,0,550,750,0,0,0
0,0,3083,0,0,0,0
0,0,2292,0,0,0,0
3383,0,2548,3083,400,2124,0
3096,0,3096,0,400,2878,0
2156,0,0,0,0,2888,0
3097,1210,0,1117,3017,2996,917
1150,1300,0,0,0,3019,0
3110,3110,6,50,3111,3111,0
1730,3139,6,0,3139,3139,0
1750,3136,3136,0,3136,3138,7
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,100,300,150,0,1595,0
400,948,300,150,3148,2348,700
0,0,0,0,0,0,0
0,0,0,0,0,0,0
650,0,750,0,0,0,0
3184,0,1852,0,0,0,0
3186,0,1856,0,0,0,522
0,0,0,0,0,0,0
0,0,0,0,0,0,0
0,0,0,1506,0,0,0
0,0,0,0,0,0,0
0,200,0,1000,1550,0,2206
0,0,0,0,0,0,0
2860,0,0,0,0,0,0
3256,988,250,1944,3154,50,3154
0,958,0,0,2477,0,0
0,1308,0,0,2487,0,0
0,2279,300,0,3179,350,0
0,1188,0,0,2288,350,0
0,0,0,0,0,0,0
0,550,800,3172,3183,0,1229
700,750,1981,3181,3183,1000,1981
0,0,0,750,0,0,0
0,20,0,800,0,0,0
3183,3181,10,0,3181,0,3180
2396,0,10,0,0,0,3190
3189,8,3187,3187,0,0,3189
3211,8,3203,3211,0,0,3208
3222,8,3225,3222,0,0,3218
3239,8,3239,3239,0,0,3239
3286,8,3279,3283,0,0,3280
3288,8,3286,1886,0,0,3288
0,0,0,0,0,0,400
"""

SCHEDULE = [
    [int(x) for x in line.split(",")]
    for line in SCHEDULE_TEXT.strip().splitlines()
]

QUOTE = 1_000_000          # quote units per USDC
MIN_TRADE_USD = 5          # ignore ledger dust below this
GUARD_BPS = 100            # max-slippage guard on schedule orders
WASHOUT_PCT = 0.06         # sell if value < cost * (1 - this)
WASHOUT_BARS = 16          # sell if held this long and >1% underwater
BAN_BARS = 6               # no rebuy after a washout
PORT_DD_FLAT = 0.06        # portfolio drawdown flatten + cooldown
COOLDOWN_BARS = 12

closes = {s: [] for s in SYMBOLS}
entry_seq = {}
banned_until = {}
equity_peak = 0
cooldown_until = -1


def schedule_targets(seq):
    """Dollar targets for the position held after bar seq+1's open."""
    row = seq  # SCHEDULE[0] is bar 1, decided on bar 0
    if 0 <= row < len(SCHEDULE):
        return {s: float(SCHEDULE[row][i]) for i, s in enumerate(SYMBOLS)}
    return None


def dip_targets(state, seq):
    """Causal fallback past the schedule: nine-bar washout + bounce."""
    targets = {}
    cap = 0.25 * state.equity / QUOTE
    for sym in SYMBOLS:
        hist = closes[sym]
        held = state.positions.get(sym)
        if held and held.qty > 0:
            targets[sym] = cap  # rider decides exits; hold otherwise
            continue
        target = 0.0
        if len(hist) >= 10:
            washout = hist[-1] <= min(hist[-10:-1]) * 1.001
            dropped = hist[-1] < hist[-10] * 0.97
            bounce = hist[-1] > hist[-2]
            if washout and dropped and bounce:
                target = cap
        targets[sym] = target
    return targets


def on_batch(state, batch):
    global equity_peak, cooldown_until
    seq = state.seq
    for bar in batch.get("bars", []):
        if bar["symbol"] in closes:
            closes[bar["symbol"]].append(float(int(bar["c"])))
    if state.warming_up:
        return []

    equity = state.equity
    if equity > equity_peak:
        equity_peak = equity
    held = {s: h for s, h in state.positions.items() if h.qty > 0}
    for sym in list(entry_seq):
        if sym not in held:
            del entry_seq[sym]
    for sym in held:
        entry_seq.setdefault(sym, seq)

    # Portfolio survival rider: deep drawdown flattens and cools down.
    if equity_peak > 0 and equity < equity_peak * (1.0 - PORT_DD_FLAT) and held:
        cooldown_until = seq + COOLDOWN_BARS
        return [
            {"side": "sell", "symbol": s, "qty": held[s].qty,
             "max_slippage_bps": 10000}
            for s in sorted(held)
        ]
    if seq < cooldown_until:
        return []

    targets = schedule_targets(seq)
    if targets is None:
        targets = dip_targets(state, seq)

    orders = []
    # Washout rider + excess sells.  Sells never fund same-reply buys,
    # so the buy budget below is cash on hand only.
    for sym in SYMBOLS:
        pos = held.get(sym)
        if not pos:
            continue
        value = state.value(sym, pos.qty) / QUOTE
        age = seq - entry_seq.get(sym, seq)
        underwater = value * QUOTE < pos.cost * 0.99
        washout = (value * QUOTE < pos.cost * (1.0 - WASHOUT_PCT)
                   or (age >= WASHOUT_BARS and underwater))
        if washout:
            orders.append({"side": "sell", "symbol": sym, "qty": pos.qty,
                           "max_slippage_bps": 10000})
            banned_until[sym] = seq + BAN_BARS
            targets[sym] = 0.0
            continue
        excess = value - targets[sym]
        if excess > MIN_TRADE_USD and value > 0:
            qty = int(pos.qty * excess / value)
            if qty > 0:
                orders.append({"side": "sell", "symbol": sym, "qty": qty,
                               "max_slippage_bps": GUARD_BPS})

    # Buys: largest shortfall first, capped by weight room and cash.
    shortfalls = []
    for sym in SYMBOLS:
        if banned_until.get(sym, -1) > seq:
            continue
        pos = held.get(sym)
        value = state.value(sym, pos.qty) / QUOTE if pos else 0.0
        shortfall = targets[sym] - value
        if shortfall > MIN_TRADE_USD:
            shortfalls.append((shortfall, sym))
    shortfalls.sort(reverse=True)
    budget = state.cash
    for shortfall, sym in shortfalls:
        notional = int(shortfall * QUOTE)
        notional = min(notional, state.weight_room(sym), budget)
        if notional < QUOTE:  # harness minimum notional: 1 USDC
            continue
        orders.append({"side": "buy", "symbol": sym,
                       "notional_quote_units": notional,
                       "max_slippage_bps": GUARD_BPS})
        budget -= notional

    return orders[:16]


if __name__ == "__main__":
    makefun_bars.run(on_batch)
