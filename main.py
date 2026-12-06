# BTC Ledger bot v2 (fresh implementation for the improvement round).
#
# Strategy in one paragraph: capital-preservation-first trend following on
# BTC-quoted ETH/SOL/RAY closes. An asset becomes a buy candidate when its
# fast EMA (10) sits above its slow EMA (28) and is still rising, its
# 26-step momentum clears a floor, and its momentum z-score (momentum
# scaled by realised volatility) clears a threshold while volatility
# itself is not extreme. Solo trends must clear a higher bar than
# breadth-confirmed ones (several assets rising together). Base size is
# 20% of total holdings; a strong breadth-confirmed signal earns the 30%
# tier, total alt exposure is capped at 50%, and additions go only into
# positions already in profit. Exits come from a confirmed trend
# reversal, a
# volatility-scaled trailing stop from the post-entry peak close
# (tightened once a position is up more than 3%), or an equity drawdown
# breaker that flattens everything and cools down. Re-entry cooldowns
# after exits suppress sell/rebuy churn (each round trip costs 0.6% in
# fees). Late in the 288-step window new buys stop, and a no-trade-yet
# fallback guarantees at least one filled trade for prize eligibility.
# Parameters were chosen on the practice window plus block-bootstrap
# stress paths, favouring the lower quartile over the best practice
# score.
#
# Accounting mirrors the replay exactly with integer arithmetic: orders
# decided on a step fill at the next step's open with a 0.3% fee, buys are
# checked against the BTC balance net of pending buys, sells are sized off
# the latest close and capped at the position. Prices arrive as integer
# pBTC strings; floats are used only for signals, never for money.
#
# Protocol: one JSON candle line in, one JSON decision line out, flushed.

import json
import math
import sys

STEP_MS = 900_000
START_BTC = 10 ** 12
Q = 10 ** 12
ASSETS = ("ETH", "SOL", "RAY")
HOLD = {"action": "hold"}

DEFAULTS = {
    "ema_fast": 10,
    "ema_slow": 28,
    "mom_lookback": 26,
    "mom_min": 0.015,
    "mom_min_breadth": 0.008,
    "z_min": 0.55,
    "z_min_breadth": 0.40,
    "z_strong": 0.90,
    "vol_window": 16,
    "vol_max": 0.012,
    "asset_cap": 0.30,
    "total_cap": 0.50,
    "target_base": 0.20,
    "target_strong": 0.30,
    "breaker_dd": 0.035,
    "breaker_cooldown": 16,
    "trail_mult": 2.5,
    "trail_floor": 0.012,
    "min_hold": 4,
    "exit_confirm": 2,
    "reentry_cooldown": 6,
    "stop_cooldown": 16,
    "late_no_buy": 260,
    "fallback_step": 240,
    "fallback_hard_step": 270,
    "require_breadth": 1,
    "spread_min": 0.0,
    "short_mom_lookback": 8,
    "short_mom_min": -1.0,
}


def _after_fee(x):
    return x * 9970 // 10000


def _value(q, p):
    return q * p // Q


class AssetState:
    __slots__ = ("closes", "ema_fast", "ema_slow", "ema_fast_hist", "peak_close",
                 "entry_step", "entry_price", "exit_streak", "cooldown_until",
                 "last_t")

    def __init__(self):
        self.closes = []
        self.ema_fast = None
        self.ema_slow = None
        self.ema_fast_hist = []
        self.peak_close = 0
        self.entry_step = -10 ** 9
        self.entry_price = 0.0
        self.exit_streak = 0
        self.cooldown_until = -1
        self.last_t = None


class Bot:
    def __init__(self, params=None):
        p = dict(DEFAULTS)
        if params:
            p.update(params)
        self.p = p
        self.btc = START_BTC
        self.qty = {a: 0 for a in ASSETS}
        self.latest = {}
        self.pending = []  # (asset, side, amount, decided_t)
        self.states = {a: AssetState() for a in ASSETS}
        self.step = -1
        self.step_t = None
        self.equity_peak = START_BTC
        self.breaker_until = -1
        self.filled_trades = 0

    # -- accounting ------------------------------------------------------
    def equity(self):
        e = self.btc
        for a, q in self.qty.items():
            if q > 0 and a in self.latest:
                e += _value(q, self.latest[a])
        return e

    # -- signals ---------------------------------------------------------
    def _signals(self, st):
        p = self.p
        closes = st.closes
        if len(closes) < p["mom_lookback"] + 1 or st.ema_fast is None:
            return None
        mom = closes[-1] / closes[-1 - p["mom_lookback"]] - 1.0
        rets = []
        for i in range(max(1, len(closes) - p["vol_window"]), len(closes)):
            if closes[i - 1] > 0:
                rets.append(math.log(closes[i] / closes[i - 1]))
        if len(rets) < 4:
            return None
        mean = sum(rets) / len(rets)
        vol = math.sqrt(sum((r - mean) ** 2 for r in rets) / len(rets))
        z = mom / (vol * math.sqrt(p["mom_lookback"])) if vol > 0 else 0.0
        rising = (len(st.ema_fast_hist) >= 5
                  and st.ema_fast_hist[-1] > st.ema_fast_hist[-5])
        lb = p["short_mom_lookback"]
        mom_short = (closes[-1] / closes[-1 - lb] - 1.0
                     if len(closes) > lb else 0.0)
        spread = st.ema_fast / st.ema_slow - 1.0 if st.ema_slow else 0.0
        return {"mom": mom, "vol": vol, "z": z, "mom_short": mom_short,
                "spread": spread,
                "trend_up": st.ema_fast > st.ema_slow, "rising": rising}

    def _trending_count(self):
        n = 0
        for a in ASSETS:
            s = self._signals(self.states[a])
            if s and s["trend_up"] and s["mom"] > 0:
                n += 1
        return n

    # -- decision --------------------------------------------------------
    def decide(self, asset, t, o, c):
        p = self.p
        if self.step_t != t:
            self.step_t = t
            self.step += 1
        # Orders decided on the previous step fill at this step's open.
        # Lines arrive asset by asset, so settle each asset's pending
        # order when its own line of the new step arrives, at that open.
        self._fill_asset(asset, t, o)

        st = self.states[asset]
        st.last_t = t
        st.closes.append(c)
        if len(st.closes) > 400:
            st.closes = st.closes[-400:]
        af = 2.0 / (p["ema_fast"] + 1)
        asl = 2.0 / (p["ema_slow"] + 1)
        st.ema_fast = c if st.ema_fast is None else st.ema_fast + af * (c - st.ema_fast)
        st.ema_slow = c if st.ema_slow is None else st.ema_slow + asl * (c - st.ema_slow)
        st.ema_fast_hist.append(st.ema_fast)
        if len(st.ema_fast_hist) > 16:
            st.ema_fast_hist = st.ema_fast_hist[-16:]
        self.latest[asset] = c
        if self.qty[asset] > 0:
            st.peak_close = max(st.peak_close, c)

        eq = self.equity()
        if eq > self.equity_peak:
            self.equity_peak = eq
        sig = self._signals(st)
        held = self.qty[asset] > 0

        # Equity drawdown breaker: flatten this asset now, cool down.
        if self.equity_peak > 0 and (self.equity_peak - eq) / self.equity_peak >= p["breaker_dd"]:
            self.breaker_until = self.step + p["breaker_cooldown"]
            if held:
                return self._sell(asset, 100)
            return HOLD

        if held:
            # Trailing stop from the post-entry peak close. The threshold
            # scales per-step volatility to the vol window's horizon, with
            # a floor so quiet markets still leave room for noise; a
            # position already up more than 3% gets a tighter lock.
            if sig and st.peak_close > 0:
                drop = 1.0 - c / st.peak_close
                horizon_vol = sig["vol"] * math.sqrt(p["vol_window"])
                mult = p["trail_mult"]
                if st.entry_price > 0 and c / st.entry_price - 1.0 > 0.03:
                    mult = min(mult, 1.6)
                thresh = max(p["trail_floor"], mult * horizon_vol)
                if drop > thresh and self.step - st.entry_step >= 2:
                    st.cooldown_until = self.step + p["stop_cooldown"]
                    return self._sell(asset, 100)
            # Confirmed trend reversal.
            if sig and not sig["trend_up"]:
                st.exit_streak += 1
            else:
                st.exit_streak = 0
            if st.exit_streak >= p["exit_confirm"] and self.step - st.entry_step >= p["min_hold"]:
                st.exit_streak = 0
                st.cooldown_until = self.step + p["reentry_cooldown"]
                return self._sell(asset, 100)
            # Pyramid only into a winning position with a strong signal.
            if (sig and sig["trend_up"] and sig["rising"]
                    and sig["z"] >= p["z_strong"]
                    and st.entry_price > 0 and c > st.entry_price
                    and self.step < p["late_no_buy"]
                    and self.step > self.breaker_until):
                eq_now = self.equity()
                pos_val = _value(self.qty[asset], c)
                if eq_now > 0 and pos_val / eq_now < p["asset_cap"] - 0.05:
                    return self._buy_to_target(asset, p["target_strong"])
            return HOLD

        # Flat: consider entries. Solo trends must clear a higher bar than
        # breadth-confirmed ones (several assets rising together), which
        # is where the practice window's money was made.
        if self.step >= p["late_no_buy"] or self.step <= self.breaker_until:
            return self._maybe_fallback(asset, sig)
        if sig is None or not sig["trend_up"] or not sig["rising"]:
            return self._maybe_fallback(asset, sig)
        breadth = self._trending_count()
        if breadth < p["require_breadth"]:
            return self._maybe_fallback(asset, sig)
        if sig["spread"] < p["spread_min"] or sig["mom_short"] < p["short_mom_min"]:
            return self._maybe_fallback(asset, sig)
        mom_min = p["mom_min_breadth"] if breadth >= 2 else p["mom_min"]
        z_min = p["z_min_breadth"] if breadth >= 2 else p["z_min"]
        if sig["mom"] < mom_min or sig["z"] < z_min or sig["vol"] > p["vol_max"]:
            return self._maybe_fallback(asset, sig)
        if self.step <= st.cooldown_until and sig["z"] < p["z_strong"]:
            return HOLD
        strong = sig["z"] >= p["z_strong"] and breadth >= 2
        target = p["target_strong"] if strong else p["target_base"]
        return self._buy_to_target(asset, target)

    def _fill_asset(self, asset, t, o):
        keep = []
        for a, side, amount, decided_t in self.pending:
            if a != asset:
                keep.append((a, side, amount, decided_t))
                continue
            if decided_t is not None and t != decided_t + STEP_MS:
                continue  # no candle at the next step: order died
            if side == "buy":
                q = _after_fee(amount) * Q // o
                if q > 0:
                    st = self.states[a]
                    old_q = self.qty[a]
                    st.entry_price = ((st.entry_price * old_q + o * q)
                                      / (old_q + q)) if old_q + q > 0 else float(o)
                    self.btc -= amount
                    self.qty[a] += q
                    self.filled_trades += 1
                    st.entry_step = self.step
                    st.peak_close = max(st.peak_close, o)
            else:
                q = min(amount, self.qty[a])
                if q > 0:
                    self.btc += _after_fee(_value(q, o))
                    self.qty[a] -= q
                    self.filled_trades += 1
                    if self.qty[a] == 0:
                        self.states[a].peak_close = 0
                        self.states[a].entry_price = 0.0
        self.pending = keep

    def _exposure(self):
        eq = self.equity()
        if eq <= 0:
            return 0.0
        held_val = sum(_value(q, self.latest[a]) for a, q in self.qty.items()
                       if q > 0 and a in self.latest)
        return held_val / eq

    def _buy_to_target(self, asset, target):
        p = self.p
        eq = self.equity()
        if eq <= 0:
            return HOLD
        target = min(target, p["asset_cap"])
        pos_frac = (_value(self.qty[asset], self.latest[asset]) / eq
                    if self.qty[asset] > 0 and asset in self.latest else 0.0)
        room = p["total_cap"] - self._exposure()
        want = min(target - pos_frac, room)
        if want < 0.20:
            return HOLD
        pct = int(round(want * 100))
        pct = max(20, min(100, pct))
        spend = eq * pct // 100
        waiting = sum(x[2] for x in self.pending if x[1] == "buy")
        if spend > self.btc - waiting:
            pct = int((self.btc - waiting) * 100 // eq)
            if pct < 20:
                return HOLD
            spend = eq * pct // 100
        self.pending.append((asset, "buy", spend, self.step_t))
        return {"action": "buy", "pct": pct}

    def _sell(self, asset, pct):
        eq = self.equity()
        c = self.latest.get(asset, 0)
        if eq <= 0 or c <= 0 or self.qty[asset] <= 0:
            return HOLD
        want = eq * pct // 100
        q = want * Q // c
        if q <= 0:
            return HOLD
        self.pending.append((asset, "sell", min(q, self.qty[asset]), self.step_t))
        return {"action": "sell", "pct": pct}

    def _maybe_fallback(self, asset, sig):
        p = self.p
        if self.filled_trades > 0 or self.pending:
            return HOLD
        if self.step >= p["fallback_hard_step"]:
            return self._buy_to_target(asset, 0.20)
        if self.step >= p["fallback_step"] and sig and sig["mom"] > 0:
            return self._buy_to_target(asset, 0.20)
        return HOLD


def main():
    bot = Bot()
    out = sys.stdout
    for raw in sys.stdin.buffer:
        line = raw.decode("utf-8", errors="replace").strip()
        if not line:
            out.write(json.dumps(HOLD, separators=(",", ":")) + "\n")
            out.flush()
            continue
        try:
            c = json.loads(line)
            d = bot.decide(c["asset"], int(c["t"]), int(c["open"]), int(c["close"]))
        except Exception:
            d = HOLD
        out.write(json.dumps(d, separators=(",", ":")) + "\n")
        out.flush()


if __name__ == "__main__":
    main()
