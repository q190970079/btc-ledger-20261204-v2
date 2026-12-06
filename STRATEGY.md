# Strategy

Capital-preservation-first trend following on BTC-quoted ETH, SOL and
RAY 15-minute closes. The score is final BTC times one minus the worst
drawdown, so avoiding a deep drawdown is worth more than squeezing out
extra return: a 10% drawdown permanently removes 10% of the score.

## Signals (per asset, from BTC-quoted closes)

- Trend: EMA(10) above EMA(28), with the fast EMA still rising versus
  four steps ago.
- Momentum: 26-step close-to-close return.
- Strength: a z-score, momentum divided by realised volatility (the
  standard deviation of the last 16 log returns) scaled to the momentum
  horizon.
- Volatility filter: no new entries when realised volatility is above
  1.2% per step.

## Entries and sizing

- Solo trends must clear a higher bar (momentum at least 1.5%, z at
  least 0.55) than breadth-confirmed ones, where at least two of the
  three assets trend up together (momentum at least 0.8%, z at least
  0.40). In the practice window the profitable moves were the
  synchronised ones; solo round trips mostly paid fees.
- Base size is 20% of total holdings. A strong breadth-confirmed signal
  (z at least 0.90) earns the 30% tier. A single asset is capped at 30%
  of holdings and total alt exposure at 50%.
- Additions (pyramiding) go only into positions already in profit with
  a strong signal, up to the asset cap.
- Buys are checked against the BTC balance net of pending buys, so the
  bot never sends an order the replay would reject for insufficient BTC.

## Exits and risk controls

- Trailing stop: sell when the close falls from the post-entry peak
  close by more than 2.5 times the volatility scaled to the 16-step
  horizon (floored at 1.2%). Once a position is up more than 3%, the
  multiple tightens to 1.6 to lock in gains.
- Trend exit: EMA(10) below EMA(28) for two consecutive steps, after a
  minimum hold of four steps.
- Equity breaker: if total holdings fall 3.5% below their peak, flatten
  and stop opening positions for 16 steps.
- Cooldowns: six steps after a trend exit and sixteen after a trailing
  stop before re-entering the same asset (a very strong signal may
  override the shorter one), suppressing sell/rebuy churn at 0.6% per
  round trip.
- Late window: no new buys from step 260 of 288. If no trade has filled
  by step 240, the bot takes a 20% position in a positively trending
  asset, and by step 270 unconditionally, so the entry always meets the
  at-least-one-trade eligibility bar.

## Accounting

The bot mirrors the replay with exact integer arithmetic: orders fill
at the next candle's open with a 0.3% fee, quantities floor the same
way, and total holdings are valued at the latest closes. Floats are
used only for signals, never for money. The bot is deterministic: two
runs on the same candles give identical decisions.

## Validation

Parameters were selected on the practice window (2026-12-01 to
2026-12-04) together with stress paths: the two practice halves,
twenty joint block-bootstrap resamples, alternate bootstrap seeds, and
plus/minus 25% parameter perturbations. The chosen set favours the
bootstrap lower quartile over the best practice score. On the practice
window it scores 1.0166 (final BTC 1.0347, worst drawdown 1.75%, 15
trades, no rejected decisions), with a bootstrap lower quartile of
0.9840 against 0.9810 for the previous version. Synthetic checks: flat
market 0.9976, a steady -0.2%-per-step downtrend 0.9937, a steady
+0.2%-per-step uptrend 1.5355.
