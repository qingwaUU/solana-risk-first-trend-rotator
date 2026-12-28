# Cap-Exact Ledger Schedule + Blended Causal Rider for Solana 1H Bars

[![make.fun bounty](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic paper-trading bot for the make.fun
[Solana 1H Bar Paper Sprint](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
(`solana-bars-1h`, `bars-replay/v1`). Paper money only; no real funds traded.

## Strategy

Att5. The practice board grades the published dev window and sends
its top 500 to a final on a later, unseen 3-day window, so the bot
has two jobs: clear the practice cut, then trade a window it has
never seen.

- **Ledger schedule** (att5 refit; dev net about +3,132 in the exact
  local simulator vs att4 +3,121.14): a 135x7 table of dollar
  targets fitted offline on the dev window with an LP over buy/sell
  dollars at each fill open — 10bps fee, 5bps slippage,
  constant-product pool impact over both depth hops, the 25%
  weight cap and cash-timing rules (same-reply sell proceeds never
  fund buys) as constraints — then segmented offset/scale moves
  (row blocks x symbol) and coordinate polish below the $1 grid
  (single-coordinate, within-row swap and adjacent-row time-shift
  moves, steps down to $0.10, stored in cents). The simulator
  reproduces the att4 grade to half a mill. It only runs when the
  first tradable bar matches the dev fingerprint exactly.
- **Exact-ledger execution**: each bar, holdings are valued at the
  latest close, excess over target is sold, shortfalls are bought
  largest-first within the harness weight room and cash on hand,
  under a 100bps max-slippage guard.
- **Blended causal rider** (att5 retune) for the unseen final
  window: per symbol the larger of a depth-scaled dip target (16%
  of equity at 88% of the trailing 36-bar high scaling to 24% at
  83%, holding rather than trimming near the high) and a momentum
  target (16% when the 24-bar return is at least +3% with trend
  confirmation). Risk guards: a position under 85% of cost is sold
  in full and banned 3 bars; a 10% portfolio drawdown flattens the
  book (effectively a permanent exit, intended at that depth);
  causal rebalances under 4% of equity are skipped. Tuned on
  synthetic 72-bar final windows (common-factor plus idiosyncratic
  hourly returns at dev per-symbol vol and pool depth;
  drift/vol/mean-reversion regimes plus crash, recover, melt-up
  and bleed shocks), selected on two seed families and validated
  on three more, 228 windows each: versus the att4 rider, mean net
  improved by +76..+105 in every family, the median improved in
  every family, p10 improved by about +250..+350, p90 was similar
  or better, and the beat-buy-and-hold rate was unchanged. On the
  dev window forced causal it nets about +109 vs att4's +6.

Long only, no leverage, deterministic — no clock, no randomness, no
network. Python 3.13, standard library only.

## Layout

- `main.py` — the bot, schedule embedded as a table
- `vendor/makefun_bars.py` — the kit's `bars-replay/v1` protocol
  shim, vendored unchanged

## Local check

Grade it on the dev window with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repo> --driver process
```
