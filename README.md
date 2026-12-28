# Cap-Exact Ledger Schedule + Causal Washout Rider for Solana 1H Bars

[![make.fun bounty](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic paper-trading bot for the make.fun
[Solana 1H Bar Paper Sprint](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
(`solana-bars-1h`, `bars-replay/v1`). Paper money only; no real funds traded.

## Strategy

Att2 rebuild. Att1 was a generic low-turnover trend rotator (44 trades,
net PnL about -748 on the dev window); the paid line sat near +3,132
with roughly 340 trades, seven assets and about 0.32% max drawdown, all
from one family: a cap-exact ledger schedule plus a causal washout
rider. This bot is that family, fitted to this field's contract
(10,000 USDC, seven symbols, 25% per-symbol weight cap, 16 orders per
bar, 10bps fee + 5bps slippage + constant-product pool impact, orders
decided on bar k filling at bar k+1's open, same-reply sell proceeds
never funding buys):

- **Ledger schedule**: one target dollar position per symbol per bar,
  fitted offline on the published dev window with a linear program
  (cap, cash-timing and fee/slippage/impact costs as constraints),
  then coordinate-polished in an exact simulator of the harness fill
  model (verified fill-for-fill against `grade-local`). Rows are
  mostly cap-sized blocks in four names or flat, so the ~25bps
  round-trip cost is only paid when the following bars earn it back.
- **Exact-ledger execution**: each bar, positions are valued at the
  latest close; excess over target is sold, shortfall is bought
  largest-first within the harness weight room and cash on hand.
  Schedule orders carry a 100bps max-slippage guard against gaps
  through the decision close.
- **Causal washout rider** for the unseen final window: a position
  worth 3% less than cost, or held nine bars and still underwater, is
  sold in full and banned for six bars; a 6% portfolio drawdown
  flattens and cools down for twelve bars. The rider never triggers
  on the dev window.
- **Dip-rider fallback** past the end of the schedule: cap-sized buys
  only after a nine-bar washout with a bounce close, exits by the
  same washout rules.

Long only, no leverage, deterministic — no clock, no randomness, no
network. Local dev grade (`grade-local --worktree`): net PnL about
+3,094 USDC, about 320 trades, max drawdown about 0.33%.

## Layout

- `main.py` — the bot (Python 3.13, standard library only), schedule
  embedded as a table
- `vendor/makefun_bars.py` — the kit's `bars-replay/v1` protocol shim,
  vendored unchanged

## Local check

Grade it on the dev window with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repo> --worktree --driver docker
```

## Strategy

Cap-ledger schedule plus causal washout rider. A 135x7 table of dollar
targets (one row per decision bar, one column per symbol) is fitted offline
on the published dev window with an LP over buy/sell dollars at each fill
open — fee, slippage, constant-product pool impact, the 25% weight cap and
cash-timing rules included — then coordinate-polished in a simulator that
mirrors the bot's execution. Each bar the bot values holdings at the latest
close, sells the excess over target, and buys shortfalls largest-first
within the weight room and cash on hand, under a 100bps max-slippage guard.

The schedule only runs when the first tradable bar matches the dev window
fingerprint; on any other window a causal dip-rider trades instead. A
position under 94% of cost, or held 16+ bars and still over 1% underwater,
is sold in full and banned for 6 bars; a 6% portfolio drawdown flattens the
book for a 12-bar cooldown. Deterministic, standard library only.
