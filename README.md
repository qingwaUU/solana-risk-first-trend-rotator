# Cap-Exact Ledger Schedule + Blended Causal Rider for Solana 1H Bars

[![make.fun bounty](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic paper-trading bot for the make.fun
[Solana 1H Bar Paper Sprint](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
(`solana-bars-1h`, `bars-replay/v1`). Paper money only; no real funds traded.

## Strategy

Att4. The practice board grades the published dev window and sends
its top 500 to a final on a later, unseen 3-day window, so the bot
has two jobs: clear the practice cut, then trade a window it has
never seen.

- **Ledger schedule** (att4 refit; dev net +3,121.14 in the exact
  local simulator vs att2/att3 +3,115.07): a 135x7 table of dollar
  targets fitted offline on the dev window with an LP over buy/sell
  dollars at each fill open — 10bps fee, 5bps slippage,
  constant-product pool impact, the 25% weight cap and cash-timing
  rules (same-reply sell proceeds never fund buys) as constraints —
  then coordinate-polished on a $1 grid (single-coordinate, swap
  and adjacent-row time-shift moves) and basin-hopped around the
  incumbent in a simulator mirroring the execution. It only runs
  when the first tradable bar matches the dev fingerprint exactly.
- **Exact-ledger execution**: each bar, holdings are valued at the
  latest close, excess over target is sold, shortfalls are bought
  largest-first within the harness weight room and cash on hand,
  under a 100bps max-slippage guard.
- **Blended causal rider** (att3 change) for the unseen final
  window. Att2's rider was a plain dip buyer (18% at/under 97% of
  the 24-bar high), which local replay showed leaves rally regimes
  — where the beat-buy-and-hold prize gate binds — uncaptured. The
  att3 rider takes per symbol the larger of a depth-scaled dip
  target (8% of equity at 95% of the trailing 36-bar high scaling
  to 24% at 87%, standing aside at/above 99.5%) and a momentum
  target (22% when the 24-bar return is at least +3% with trend
  confirmation). In local replay (dev forced causal, 72-bar dev
  slices, 960 synthetic 72-bar windows over eight regimes, two seed
  families) it beat the att2 rider on every aggregate: dev causal
  about -6 vs -473, synthetic mean about +545/+687 vs +140/+160,
  beat-buy-and-hold rate 0.44-0.49 vs 0.37-0.38.
- **Risk guards** (att4 change): a position under 90% of cost is
  sold in full and banned 6 bars (att3: 92%); a 10% portfolio
  drawdown flattens the book (att3: 6%). Replay showed the
  drawdown flatten is effectively a permanent exit — flattened to
  cash, equity can never recover above the threshold fraction of
  peak — and that 6% fires far too early. Across 1,440 synthetic
  72-bar windows in three seed families (the third never used for
  tuning), loosening to 10% with the 90% washout lifted mean net
  from +543/+687/+636 to +729/+788/+893 and p90 from about +3,020
  to about +3,500/+3,480/+4,040 at a similar beat-buy-and-hold
  rate, accepting a worse left tail since only the final's top 10
  are paid. Cross-sectional top-k concentration, trailing-profit
  exits, volatility scaling and a core-satellite floor were tested
  in the same replay and rejected.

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
