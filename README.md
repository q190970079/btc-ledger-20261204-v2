# BTC Ledger Trading Bot

[![make.fun · u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![rank](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/q190970079/btc-ledger-20261204-v2/rank.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)
[![reward](https://make.fun/badge/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4/q190970079/btc-ledger-20261204-v2/reward.svg)](https://make.fun/bounty/u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4?utm_source=github&utm_medium=readme&utm_campaign=u-elha-btc-ledger-trade-14-assets-keep-the-most-2f05f6c4)

A capital-preservation-first trend-following bot for the make.fun BTC
Ledger competition. It starts with 1 BTC of paper money, trades ETH,
SOL and RAY quoted in BTC on 15-minute candles, and is scored on
final BTC x (1 - worst drawdown).

- `main.py` — the bot (Python standard library only, deterministic).
  Reads one candle JSON per line on stdin, answers one decision JSON
  per line on stdout.
- `STRATEGY.md` — how the bot decides: signals, sizing, exits, the
  equity circuit breaker, and how the parameters were validated.

Practice window: score 1.0166 BTC-equivalent (final BTC 1.0347, worst
drawdown 1.75%, 15 trades, no rejected decisions).
