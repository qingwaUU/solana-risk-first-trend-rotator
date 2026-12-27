# Risk-First Trend Rotator for Solana 1H Bars

[![make.fun bounty](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/rank.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/qingwaUU/solana-risk-first-trend-rotator/reward.svg)](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic paper-trading bot for the make.fun
[Solana 1H Bar Paper Sprint](https://make.fun/bounty/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
(`solana-bars-1h`, `bars-replay/v1`). Paper money only; no real funds traded.

## Strategy

Beat equal-weight buy-and-hold by being invested only when the market
regime pays for it:

- **Trend score** per symbol: blended 6h/12h/24h returns (renormalised
  while history is short), penalised by drawdown from the 24h peak.
  Entries also require a non-negative 12h return, so bounces inside a
  downtrend are not bought.
- **Breadth regime gate**: the fraction of symbols in an uptrend sets how
  many names may be held (0–4, each capped near the 25% weight limit).
  Weak breadth means mostly cash.
- **Scale-in tranches**: a new position starts at about half size and is
  topped up at later rebalances only if the trend persists, which halves
  the cost of buying a local top.
- **Risk exits, checked every bar**: 6% trailing stop from the peak close
  since entry, and a hard exit on a steep 6h drop below the 12h EMA.
  A portfolio drawdown guard halves exposure at 5% and flattens with a
  cooldown at 10%.
- **Low turnover**: rebalances every 4 bars inside a ±5% hysteresis band,
  an incumbent bonus in the ranking, and an 8-bar minimum hold keep fees,
  slippage and pool impact small. Volatility above a cap shrinks or
  blocks entries.
- **Guardrail insurance**: if the bot has barely traded late in the
  window (long cash regime), it takes the two least-bad trends at small
  size so it still clears the 8-trade minimum.

Long only, no leverage, no lookahead: signals use closes up to the
current bar and orders fill at the next bar's open. The bot is fully
deterministic — no clock, no randomness, no network.

## Layout

- `main.py` — the bot (Python 3.13, standard library only)
- `vendor/makefun_bars.py` — the kit's `bars-replay/v1` protocol shim,
  vendored unchanged

## Local check

Grade it on the dev window with the competition kit:

```sh
node cli/makefun.mjs grade-local --kit . --bot <this repo> --driver docker
```

In a local simulator over the dev window's 72-bar slices and synthetic
rally/selloff/chop regimes, the bot beat buy-and-hold in selloff, chop
and crash-then-bounce paths and on most dev slices, while lagging a
strong uninterrupted rally — the intended risk-first trade-off.
