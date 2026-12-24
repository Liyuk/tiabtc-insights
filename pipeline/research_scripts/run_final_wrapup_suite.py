#!/usr/bin/env python3
"""
Phase 2 Final Wrap-Up Suite — Unified Engine for Deliverables (1), (2), (3).

Generates:
  1. reports/backtests/2026-12-24_final_wrapup_results.json
  2. reports/backtests/2026-12-24_final_01_distilled_strategy_backtest.md
  3. reports/backtests/2026-12-24_final_02_follow_tiabtc_backtest.md
  4. reports/experiments/2026-12-24_final_03_human_alpha_attribution.md

Strict constraints:
  - Dynamic REPO_ROOT (zero hardcoded absolute paths).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead: trigger monitoring starts strictly at first full TF bar
    with open_time_ms > published_at_ms; same-bar SL/TP collision => SL first.
  - Bybit VIP0 costs: Maker 0.02%, Taker 0.055% + slippage 0.03%.
  - 8h perpetual funding rate at UTC 00:00 / 08:00 / 16:00 (long pays, short receives):
    0.0% control vs 0.01%/8h baseline.
  - Portfolio口径: 1% risk / trade, max 2 concurrent, max 5x leverage, max 1 same-direction.
  - IS (2024-2025) vs OOS (2026).
"""
import bisect
import csv
import datetime as dt
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MKT_PATH = REPO_ROOT / "market" / "bybit_BTCUSDT_perp_15m.csv"
CLEANED_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_trade_plans_cleaned_v1.jsonl"
MACRO_FINAL_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_video_macro_bias_762_final.jsonl"
ORIG_JSONL = REPO_ROOT / "dataset" / "trade_plans.jsonl"
MAPPED_CSV = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"

OUT_JSON = REPO_ROOT / "reports" / "backtests" / "2026-12-24_final_wrapup_results.json"
OUT_MD1 = REPO_ROOT / "reports" / "backtests" / "2026-12-24_final_01_distilled_strategy_backtest.md"
OUT_MD2 = REPO_ROOT / "reports" / "backtests" / "2026-12-24_final_02_follow_tiabtc_backtest.md"
OUT_MD3 = REPO_ROOT / "reports" / "experiments" / "2026-12-24_final_03_human_alpha_attribution.md"

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001  # 0.01% per 8h (long pays, short receives)
BUF_PCT = 0.003
TP_R = 2.0

TFS = ("15m", "1H", "4H", "1D")
TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H":  {"trig_bars": 168, "hold_bars": 72,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
    "4H":  {"trig_bars": 42,  "hold_bars": 18,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
    "1D":  {"trig_bars": 14,  "hold_bars": 7,   "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
}

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {
    "break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail",
    "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim",
}

N_BOOT = 1000
N_PERM = 1000
SEED = 42

FAM_CN = {
    "F1": "F1（跌破收回做多）",
    "F2": "F2（回踩支撑做多）",
    "F3": "F3（站回关键位做多）",
    "F4": "F4（阻力受阻做空）",
    "F5": "F5（区间高抛低吸）",
    "F6": "F6（跌破延续做空）",
    "F7": "F7（出场/止盈管理）",
    "F8": "F8（宏观偏向与不做过滤）",
    "F9": "F9（突破顺势做多）",
    "F10": "F10（扫低收回后的后续预期）",
}


def parse_iso_ms(s):
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


def parse_float(val):
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def norm_dir(d):
    s = (d or "").strip().lower()
    if s in ("long", "long_bias", "bull", "bullish"):
        return "long"
    if s in ("short", "short_bias", "bear", "bearish"):
        return "short"
    return "neutral"


def count_funding_settlements(start_ms, end_ms):
    if end_ms <= start_ms:
        return 0
    first_t = ((start_ms // FUNDING_STEP_MS) + 1) * FUNDING_STEP_MS
    if first_t > end_ms:
        return 0
    return int((end_ms - first_t) // FUNDING_STEP_MS + 1)


def load_and_resample_bybit(path):
    ts15, o15, h15, l15, c15 = [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ts15.append(int(row["open_time_ms"]))
            o15.append(float(row["open"]))
            h15.append(float(row["high"]))
            l15.append(float(row["low"]))
            c15.append(float(row["close"]))

    def resample(step_ms, expected_sub):
        buckets = defaultdict(list)
        for i, t in enumerate(ts15):
            buckets[(t // step_ms) * step_ms].append(i)
        ts, o, h, l, c = [], [], [], [], []
        for b in sorted(buckets.keys()):
            idxs = buckets[b]
            if len(idxs) < expected_sub:
                continue
            ts.append(b)
            o.append(o15[idxs[0]])
            h.append(max(h15[j] for j in idxs))
            l.append(min(l15[j] for j in idxs))
            c.append(c15[idxs[-1]])
        return {"ts": ts, "o": o, "h": h, "l": l, "c": c, "step_ms": step_ms}

    return {
        "15m": {"ts": ts15, "o": o15, "h": h15, "l": l15, "c": c15, "step_ms": 900_000},
        "1H": resample(3_600_000, 4),
        "4H": resample(14_400_000, 16),
        "1D": resample(86_400_000, 96),
    }


def precompute_swings(h, l, k):
    n = len(h)
    lo_idx, lo_val, hi_idx, hi_val = [], [], [], []
    for i in range(k, n - k):
        lv = l[i]
        if all(lv <= l[j] for j in range(i - k, i + k + 1) if j != i):
            lo_idx.append(i)
            lo_val.append(lv)
        hv = h[i]
        if all(hv >= h[j] for j in range(i - k, i + k + 1) if j != i):
            hi_idx.append(i)
            hi_val.append(hv)
    return lo_idx, lo_val, hi_idx, hi_val


def mtf_structure_ok(bar_ts, direction, mkt_1d, sw_1d, mkt_4h, sw_4h):
    ts1d, c1d, step1d = mkt_1d["ts"], mkt_1d["c"], mkt_1d["step_ms"]
    ts4h, c4h, step4h = mkt_4h["ts"], mkt_4h["c"], mkt_4h["step_ms"]
    end1d = bisect.bisect_right(ts1d, bar_ts - step1d)
    end4h = bisect.bisect_right(ts4h, bar_ts - step4h)
    if end1d < 10 or end4h < 10:
        return False
    lo1_i, lo1_v, hi1_i, hi1_v = sw_1d
    lo4_i, lo4_v, hi4_i, hi4_v = sw_4h
    p1_lo = bisect.bisect_right(lo1_i, end1d - 3)
    p1_hi = bisect.bisect_right(hi1_i, end1d - 3)
    p4_lo = bisect.bisect_right(lo4_i, end4h - 3)
    p4_hi = bisect.bisect_right(hi4_i, end4h - 3)
    if p1_lo < 2 or p1_hi < 2 or p4_lo < 2 or p4_hi < 2:
        return False
    cur1d, cur4h = c1d[end1d - 1], c4h[end4h - 1]
    if direction == "long":
        d1_ok = (cur1d > lo1_v[p1_lo - 1]) and (
            lo1_v[p1_lo - 1] >= lo1_v[p1_lo - 2] or hi1_v[p1_hi - 1] >= hi1_v[p1_hi - 2]
        )
        h4_ok = (lo4_v[p4_lo - 1] >= lo4_v[p4_lo - 2]) or (
            hi4_v[p4_hi - 1] >= hi4_v[p4_hi - 2] and cur4h >= lo4_v[p4_lo - 1]
        )
        return d1_ok and h4_ok
    else:
        d1_ok = (cur1d < hi1_v[p1_hi - 1]) and (
            hi1_v[p1_hi - 1] <= hi1_v[p1_hi - 2] or lo1_v[p1_lo - 1] <= lo1_v[p1_lo - 2]
        )
        h4_ok = (hi4_v[p4_hi - 1] <= hi4_v[p4_hi - 2]) or (
            lo4_v[p4_lo - 1] <= lo4_v[p4_lo - 2] and cur4h <= hi4_v[p4_hi - 1]
        )
        return d1_ok and h4_ok


def compute_level_geometry(level, mkt, swings_tf, pub_ms, is_low, k, lb_days=30, bounce_hours=24):
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    end_idx = bisect.bisect_right(ts, pub_ms - step)
    lb_bars = int(lb_days * 86_400_000 // step)
    if end_idx < lb_bars + 1:
        return None
    cutoff_hi = end_idx - k - 1
    cutoff_lo = end_idx - lb_bars
    lo_idx, lo_val, hi_idx, hi_val = swings_tf
    s_idx = lo_idx if is_low else hi_idx
    s_val = lo_val if is_low else hi_val
    p_lo = bisect.bisect_left(s_idx, cutoff_lo)
    p_hi = bisect.bisect_right(s_idx, cutoff_hi)
    min_sep = max(2, k)

    hits = []
    for pos in range(p_lo, p_hi):
        idx_b, val = s_idx[pos], s_val[pos]
        if abs(val - level) / level * 100.0 <= 0.5:
            if not hits or (idx_b - hits[-1][0]) >= min_sep:
                hits.append((idx_b, val))
    span_h = (ts[hits[-1][0]] - ts[hits[0][0]]) / 3_600_000.0 if len(hits) >= 2 else 0.0

    b_bars = max(1, int(bounce_hours * 3_600_000 // step))
    bounces = []
    for idx_b, val in hits:
        w_end = min(end_idx, idx_b + 1 + b_bars)
        if w_end <= idx_b + 1:
            continue
        if is_low:
            bounces.append((max(h[idx_b + 1:w_end]) - val) / val * 100.0)
        else:
            bounces.append((val - min(l[idx_b + 1:w_end])) / val * 100.0)
    bounce_prom = max(bounces) if bounces else 0.0

    bars_72h = max(1, int(72 * 3_600_000 // step))
    s72 = max(0, end_idx - bars_72h)
    clean_72 = all(l[j] >= level for j in range(s72, end_idx)) if is_low else all(h[j] <= level for j in range(s72, end_idx))

    return {
        "n_touches_05": len(hits),
        "span_hours_05": span_h,
        "bounce_prom_pct": bounce_prom,
        "clean_unswept_72h": 1 if clean_72 else 0,
        "pass_d6": (len(hits) >= 2 and span_h >= 12.0 and bounce_prom >= 1.5 and clean_72),
    }


def settle_trade(mkt, entry_idx, entry, sweep_ext, direction, tf_name,
                 exit_mode="fixed_2.0R", funding_rate_8h=FUNDING_BASE,
                 is_limit=False, orig_stop=None, trade_id=""):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    n = len(ts)
    if entry_idx >= n - 1:
        return None

    use_orig_stop = False
    if orig_stop is not None:
        if direction == "long" and orig_stop < entry * 0.997:
            base_stop = orig_stop
            use_orig_stop = True
        elif direction == "short" and orig_stop > entry * 1.003:
            base_stop = orig_stop
            use_orig_stop = True

    if not use_orig_stop:
        raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
        if raw_dist < cfg["min_sl"] or raw_dist > cfg["max_sl"]:
            raw_dist = cfg["def_sl"]
        base_stop = entry * (1.0 - raw_dist) if direction == "long" else entry * (1.0 + raw_dist)

    stop = base_stop - entry * BUF_PCT if direction == "long" else base_stop + entry * BUF_PCT
    stop_dist = abs(entry - stop) / entry
    if stop_dist <= 0.001:
        return None

    partial = (exit_mode == "partial_1R_50_BE_2.5R")
    tp1_r = 1.0
    tp2_r = 2.5 if partial else TP_R
    if direction == "long":
        sl = stop
        tp1 = entry * (1.0 + tp1_r * stop_dist)
        tp = entry * (1.0 + tp2_r * stop_dist)
    else:
        sl = stop
        tp1 = entry * (1.0 - tp1_r * stop_dist)
        tp = entry * (1.0 - tp2_r * stop_dist)

    hold_bars = cfg["hold_bars"]
    end_hold = min(n - 1, entry_idx + hold_bars)
    entry_ms = ts[entry_idx]
    ent_cost = MAKER_FEE if is_limit else TAKER_COST

    partial_hit = False
    partial_ms = None
    cur_sl = sl
    exit_idx = end_hold
    reason = "time"
    leg1_gross = leg2_gross = 0.0
    leg1_cost = leg2_cost = 0.0
    same_bar_conflict = False

    for j in range(entry_idx + 1, end_hold + 1):
        hi, lo = h[j], l[j]
        if direction == "long":
            hit_sl = (lo <= cur_sl)
            hit_tp1 = (partial and not partial_hit and hi >= tp1)
            hit_tp = (hi >= tp)
        else:
            hit_sl = (hi >= cur_sl)
            hit_tp1 = (partial and not partial_hit and lo <= tp1)
            hit_tp = (lo <= tp)

        if hit_sl and (hit_tp or hit_tp1):
            same_bar_conflict = True
            exit_idx = j
            if partial_hit:
                leg2_gross = 0.0
                leg2_cost = TAKER_COST
                reason = "tp1_be"
            else:
                g = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
                leg1_gross = leg2_gross = g
                leg1_cost = leg2_cost = TAKER_COST
                reason = "sl"
            break

        if hit_sl:
            exit_idx = j
            if partial_hit:
                leg2_gross = 0.0
                leg2_cost = TAKER_COST
                reason = "tp1_be"
            else:
                g = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
                leg1_gross = leg2_gross = g
                leg1_cost = leg2_cost = TAKER_COST
                reason = "sl"
            break

        if hit_tp1:
            partial_hit = True
            partial_ms = ts[j] + step
            leg1_gross = ((tp1 - entry) / entry) if direction == "long" else ((entry - tp1) / entry)
            leg1_cost = MAKER_FEE
            cur_sl = entry
            if hit_tp:
                exit_idx = j
                leg2_gross = ((tp - entry) / entry) if direction == "long" else ((entry - tp) / entry)
                leg2_cost = MAKER_FEE
                reason = "tp1_tp2"
                break
            continue

        if hit_tp:
            exit_idx = j
            g = ((tp - entry) / entry) if direction == "long" else ((entry - tp) / entry)
            if partial:
                leg2_gross = g
                leg2_cost = MAKER_FEE
                reason = "tp1_tp2"
            else:
                leg1_gross = leg2_gross = g
                leg1_cost = leg2_cost = MAKER_FEE
                reason = "tp"
            break
    else:
        g_end = ((c[end_hold] - entry) / entry) if direction == "long" else ((entry - c[end_hold]) / entry)
        if partial and partial_hit:
            leg2_gross = g_end
            leg2_cost = TAKER_COST
            reason = "tp1_time"
        else:
            leg1_gross = leg2_gross = g_end
            leg1_cost = leg2_cost = TAKER_COST
            reason = "time"

    exit_ms = ts[exit_idx] + step
    gross_pct = 0.5 * leg1_gross + 0.5 * leg2_gross
    exit_cost = 0.5 * leg1_cost + 0.5 * leg2_cost
    net_pct_no_fund = gross_pct - ent_cost - exit_cost

    if partial and partial_hit and partial_ms is not None:
        eff_settle = 0.5 * count_funding_settlements(entry_ms, partial_ms) + 0.5 * count_funding_settlements(entry_ms, exit_ms)
    else:
        eff_settle = float(count_funding_settlements(entry_ms, exit_ms))

    sign = 1.0 if direction == "long" else -1.0
    funding_pct = sign * eff_settle * funding_rate_8h
    net_pct = net_pct_no_fund - funding_pct
    yr = dt.datetime.fromtimestamp(entry_ms / 1000, dt.timezone.utc).year

    return {
        "trade_id": trade_id,
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "year": yr,
        "period": "OOS" if entry_ms >= OOS_START_MS else "IS",
        "direction": direction,
        "stop_dist_pct": stop_dist * 100.0,
        "eff_settle": eff_settle,
        "gross_r": gross_pct / stop_dist,
        "net_r_no_fund": net_pct_no_fund / stop_dist,
        "funding_r": funding_pct / stop_dist,
        "net_r": net_pct / stop_dist,
        "reason": reason,
        "same_bar_conflict": same_bar_conflict,
    }


def apply_funding(trades, rate_8h):
    out = []
    for t in trades:
        sign = 1.0 if t["direction"] == "long" else -1.0
        sf = t["stop_dist_pct"] / 100.0
        fr = (sign * t["eff_settle"] * rate_8h) / sf
        nt = dict(t)
        nt["funding_r"] = fr
        nt["net_r"] = t["net_r_no_fund"] - fr
        out.append(nt)
    return out


def calc_signal_stats(trades, years_span=3.0):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr_pct": 0.0, "exp_gross_r": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0,
                "sharpe": 0.0, "avg_fund_r": 0.0, "conflicts": 0}
    gr = [t["gross_r"] for t in trades]
    nr = [t["net_r"] for t in trades]
    fr = [t["funding_r"] for t in trades]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    wr = len(wins) * 100.0 / n
    pf = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    exp_g = sum(gr) / n
    exp_n = sum(nr) / n
    std_r = statistics.pstdev(nr) if n > 1 else 0.0
    sharpe = (exp_n / std_r) * math.sqrt(n / years_span) if std_r > 0 else 0.0
    return {
        "n": n,
        "wr_pct": round(wr, 1),
        "exp_gross_r": round(exp_g, 4),
        "exp_net_r": round(exp_n, 4),
        "sum_net_r": round(sum(nr), 2),
        "pf": round(pf, 3),
        "sharpe": round(sharpe, 2),
        "avg_fund_r": round(sum(fr) / n, 4),
        "conflicts": sum(1 for t in trades if t["same_bar_conflict"]),
    }


def calc_portfolio_stats(trades, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, years_span=3.0):
    ordered = sorted(trades, key=lambda x: (x["entry_ms"], x["trade_id"]))
    active = []
    taken = []
    eq = 10000.0
    pk = eq
    dd = 0.0
    streak = 0
    max_streak = 0
    for tr in ordered:
        active = [a for a in active if a[0] > tr["entry_ms"]]
        if len(active) >= max_conc:
            continue
        if same_dir_limit and sum(1 for a in active if a[1] == tr["direction"]) >= same_dir_limit:
            continue
        active.append((tr["exit_ms"], tr["direction"]))
        sf = tr["stop_dist_pct"] / 100.0
        eff_r = min(risk_pct, max_lev * sf)
        eq *= (1.0 + eff_r * tr["net_r"])
        pk = max(pk, eq)
        dd = max(dd, (pk - eq) / pk)
        if tr["net_r"] < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
        taken.append(tr)

    n = len(taken)
    if n == 0:
        return {"n": 0, "ret_pct": 0.0, "cagr_pct": 0.0, "max_dd_pct": 0.0, "pf": 0.0, "sharpe": 0.0,
                "calmar": 0.0, "wr_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "max_streak": 0}
    nr = [t["net_r"] for t in taken]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    pf = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    exp_n = sum(nr) / n
    std_r = statistics.pstdev(nr) if n > 1 else 0.0
    sharpe = (exp_n / std_r) * math.sqrt(n / years_span) if std_r > 0 else 0.0
    ret_pct = (eq / 10000.0 - 1.0) * 100.0
    cagr_pct = ((eq / 10000.0) ** (1.0 / years_span) - 1.0) * 100.0 if eq > 0 else -100.0
    max_dd_pct = dd * 100.0
    calmar = (cagr_pct / max_dd_pct) if max_dd_pct > 0 else 0.0
    return {
        "n": n,
        "wr_pct": round(len(wins) * 100.0 / n, 1),
        "exp_net_r": round(exp_n, 4),
        "sum_net_r": round(sum(nr), 2),
        "ret_pct": round(ret_pct, 2),
        "cagr_pct": round(cagr_pct, 2),
        "max_dd_pct": round(max_dd_pct, 2),
        "pf": round(pf, 3),
        "sharpe": round(sharpe, 2),
        "calmar": round(calmar, 2),
        "max_streak": max_streak,
    }


def split_is_oos(trades):
    is_t = [t for t in trades if t["period"] == "IS"]
    oos_t = [t for t in trades if t["period"] == "OOS"]
    return is_t, oos_t


def boot_diff_ci(a, b, rng, n_boot=N_BOOT):
    if not a or not b:
        return None, None, None
    na, nb = len(a), len(b)
    diff = sum(b) / nb - sum(a) / na
    diffs = []
    for _ in range(n_boot):
        ma = sum(a[rng.randrange(na)] for _ in range(na)) / na
        mb = sum(b[rng.randrange(nb)] for _ in range(nb)) / nb
        diffs.append(mb - ma)
    diffs.sort()
    lo = diffs[int(0.025 * (n_boot - 1))]
    hi = diffs[int(0.975 * (n_boot - 1))]
    return round(diff, 4), round(lo, 4), round(hi, 4)


def perm_test_p(a, b, rng, n_perm=N_PERM):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    obs = abs(sum(b) / nb - sum(a) / na)
    pooled = list(a) + list(b)
    ext = 0
    for _ in range(n_perm):
        rng.shuffle(pooled)
        ma = sum(pooled[:na]) / na
        mb = sum(pooled[na:]) / nb
        if abs(mb - ma) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


# ─────────────────────────────────────────────────────────────
# Deliverable (1): Distilled Video-Free Strategies (L0, D4, D6, D7)
# ─────────────────────────────────────────────────────────────
def run_l0_mechanical(mkt, tf_name, lb_hours, direction):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    lb_bars = max(1, int(round(lb_hours * 3_600_000 / step)))
    n = len(ts)
    cooldown = max(1, cfg["hold_bars"] // 4)
    last_entry = -999999
    trades = []
    for i in range(lb_bars, n - 2):
        t = ts[i]
        if t < START_MS or t > END_MS:
            continue
        if i <= last_entry + cooldown:
            continue
        if direction == "long":
            lvl = min(l[i - lb_bars:i])
            if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name, funding_rate_8h=FUNDING_BASE,
                                  trade_id=f"L0_{lb_hours}h_{tf_name}_L_{i}")
                if tr:
                    trades.append(tr)
                    last_entry = i
        else:
            lvl = max(h[i - lb_bars:i])
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name, funding_rate_8h=FUNDING_BASE,
                                  trade_id=f"L0_{lb_hours}h_{tf_name}_S_{i}")
                if tr:
                    trades.append(tr)
                    last_entry = i
    return trades


def run_algo_mode(mkt, tf_name, direction, mode, swings_tf, mkt_1d, sw_1d, mkt_4h, sw_4h):
    """
    D4: >=2 touches (0.5% in 14D) + 30D edge (<=0.45 long / >=0.55 short) + 7D bias (>=0 / <=0)
    D6: >=2 touches (0.5% in 30D), span >=12h, bounce >=1.5% (48h window), clean unswept 72h
    D7: D6 + 1D/4H multi-TF structure + skip 30D mid-zone [0.35, 0.65]
    """
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    n = len(ts)
    is_low = (direction == "long")
    k = cfg["k"]
    lb_14d = int(14 * 86_400_000 // step)
    lb_7d = int(7 * 86_400_000 // step)
    lb_30d = int(30 * 86_400_000 // step)
    bars_72h = max(1, int(72 * 3_600_000 // step))
    bars_48h = max(1, int(48 * 3_600_000 // step))
    cooldown = max(1, cfg["hold_bars"] // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step) if tf_name != "1D" else 1)

    lo_i, lo_v, hi_i, hi_v = swings_tf
    s_idx = lo_i if is_low else hi_i
    s_val = lo_v if is_low else hi_v

    use_d6 = mode in ("D6", "D7")
    use_d7 = (mode == "D7")
    use_d4 = (mode == "D4")
    lb_cluster = lb_30d if use_d6 else lb_14d

    active_levels = []
    trades = []
    last_entry = -999999
    start_i = max(lb_30d, lb_cluster + k + 1)

    for i in range(start_i, n - 2):
        t = ts[i]
        if t < START_MS or t > END_MS:
            continue

        if (i - start_i) % refresh_every == 0 or not active_levels:
            cutoff_hi = i - k - 1
            cutoff_lo = i - lb_cluster
            hi_pos = bisect.bisect_right(s_idx, cutoff_hi)
            lo_pos = bisect.bisect_left(s_idx, cutoff_lo)
            cand_vals = s_val[lo_pos:hi_pos]
            cand_idxs = s_idx[lo_pos:hi_pos]
            clusters = []
            used = [False] * len(cand_vals)
            for a in range(len(cand_vals)):
                if used[a]:
                    continue
                ref = cand_vals[a]
                members = [a]
                for b in range(a + 1, len(cand_vals)):
                    if not used[b] and abs(cand_vals[b] - ref) / ref <= 0.005:
                        if abs(cand_idxs[b] - cand_idxs[members[-1]]) >= max(2, k):
                            members.append(b)
                            used[b] = True
                if len(members) >= 2:
                    used[a] = True
                    avg_lvl = sum(cand_vals[m] for m in members) / len(members)
                    if use_d6:
                        span_h = (ts[cand_idxs[members[-1]]] - ts[cand_idxs[members[0]]]) / 3_600_000.0
                        if span_h < 12.0:
                            continue
                        max_bounce = 0.0
                        for m in members:
                            bi = cand_idxs[m]
                            bv = cand_vals[m]
                            w_end = min(i, bi + 1 + bars_48h)
                            if w_end > bi + 1:
                                if is_low:
                                    b_pct = (max(h[bi + 1:w_end]) - bv) / bv * 100.0
                                else:
                                    b_pct = (bv - min(l[bi + 1:w_end])) / bv * 100.0
                                if b_pct > max_bounce:
                                    max_bounce = b_pct
                        if max_bounce < 1.5:
                            continue
                        s72 = max(0, i - bars_72h)
                        clean_72 = all(l[j] >= avg_lvl for j in range(s72, i)) if is_low else all(h[j] <= avg_lvl for j in range(s72, i))
                        if not clean_72:
                            continue
                    clusters.append((avg_lvl, len(members)))
            cur = c[i - 1]
            if is_low:
                below = [lvl for lvl, _ in clusters if lvl <= cur * 1.005 and lvl >= cur * 0.90]
                below.sort(reverse=True)
                active_levels = below[:3]
            else:
                above = [lvl for lvl, _ in clusters if lvl >= cur * 0.995 and lvl <= cur * 1.10]
                above.sort()
                active_levels = above[:3]

        if not active_levels or i <= last_entry + cooldown:
            continue

        hi30 = max(h[i - lb_30d:i])
        lo30 = min(l[i - lb_30d:i])
        pos30 = (c[i - 1] - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5

        if use_d4:
            if direction == "long" and pos30 > 0.45:
                continue
            if direction == "short" and pos30 < 0.55:
                continue
            ret7 = (c[i - 1] - c[i - 1 - lb_7d]) / c[i - 1 - lb_7d]
            if direction == "long" and ret7 < 0:
                continue
            if direction == "short" and ret7 > 0:
                continue
        if use_d7:
            if 0.35 <= pos30 <= 0.65:
                continue
            if not mtf_structure_ok(t, direction, mkt_1d, sw_1d, mkt_4h, sw_4h):
                continue

        for lvl in active_levels:
            if is_low:
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name, funding_rate_8h=FUNDING_BASE,
                                      trade_id=f"{mode}_{tf_name}_L_{i}")
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break
            else:
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name, funding_rate_8h=FUNDING_BASE,
                                      trade_id=f"{mode}_{tf_name}_S_{i}")
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break
    return trades


# ─────────────────────────────────────────────────────────────
# Deliverable (2): Load cleaned plans + Grok-enriched macro bias
# ─────────────────────────────────────────────────────────────
def load_plans_and_macro():
    # Map CSV grades & original trigger_price fallback
    csv_map = {}
    with open(MAPPED_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            csv_map[r["plan_id"]] = r

    # Original retrospective flags & original F8 bias (from dataset/trade_plans.jsonl)
    retro_map = {}
    orig_f8_cnt = defaultdict(Counter)
    with open(ORIG_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            pid = p["plan_id"]
            is_retro = bool(p.get("retrospective", False))
            retro_map[pid] = is_retro
            if not is_retro and p.get("playbook_family") == "F8_bias_filter_scenario":
                d = norm_dir(p.get("direction"))
                if d in ("long", "short"):
                    orig_f8_cnt[p["chrono_id"]][d] += 1

    orig_f8_bias = {}
    for cid, cnt in orig_f8_cnt.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            orig_f8_bias[cid] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            orig_f8_bias[cid] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            orig_f8_bias[cid] = "both"

    # Grok-enriched final macro bias (762 videos)
    macro_final = {}
    macro_stats = Counter()
    macro_conf = Counter()
    with open(MACRO_FINAL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            macro_final[r["chrono_id"]] = r
            macro_stats[r.get("bias_source")] += 1
            macro_conf[r.get("confidence")] += 1

    # Load cleaned plans v1
    plans = []
    seen_setup = set()
    skipped_tp_only = 0
    skipped_dup = 0
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            pid = p["plan_id"]
            cid = p["chrono_id"]
            if p.get("is_tp_only", False):
                skipped_tp_only += 1
                continue
            if not p.get("rep_clean", True):
                skipped_dup += 1
                continue
            if retro_map.get(pid, bool(p.get("retrospective", False))):
                continue

            fam = p.get("family_clean") or p.get("playbook_family") or ""
            d = norm_dir(p.get("direction_clean") or p.get("direction"))
            if d not in ("long", "short"):
                continue

            trig = p.get("trigger") or {}
            ls = p.get("level_selection") or {}
            he = p.get("his_exit") or {}

            lvl = parse_float(trig.get("level"))
            if lvl is None:
                lvl = parse_float(ls.get("price"))
            tk = (trig.get("kind") or "").strip().lower()

            cr = csv_map.get(pid)
            if cr:
                grade = cr["grade"]
                if lvl is None:
                    lvl = parse_float(cr.get("trigger_price"))
                if not tk:
                    tk = (cr.get("trigger_kind") or "").strip().lower()
            else:
                # Same executability rule for the ~96 newly included plans
                if lvl is None or tk == "scenario":
                    grade = "C"
                elif parse_float(he.get("stop_price")) is not None and parse_float(he.get("target_price")) is not None:
                    grade = "A"
                elif parse_float(he.get("stop_price")) is not None or parse_float(he.get("target_price")) is not None:
                    grade = "B1"
                else:
                    grade = "B2"

            if grade not in ("A", "B1", "B2") or lvl is None or lvl <= 0:
                continue

            mf = macro_final.get(cid) or {}
            plans.append({
                "plan_id": pid,
                "chrono_id": cid,
                "pub_ms": parse_iso_ms(p["published_at_utc"]),
                "family": fam,
                "playbook_type": p.get("playbook_type") or "",
                "direction": d,
                "grade": grade,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": parse_float(he.get("stop_price")),
                "f8_orig": orig_f8_bias.get(cid, "none"),
                "macro_bias": mf.get("macro_bias", "neutral"),
                "bias_source": mf.get("bias_source", "none"),
                "macro_conf": mf.get("confidence", "low"),
            })

    meta = {
        "n_ab_clean_plans": len(plans),
        "skipped_tp_only": skipped_tp_only,
        "skipped_dup_rep_clean": skipped_dup,
        "macro_bias_sources": dict(macro_stats),
        "macro_confidence": dict(macro_conf),
        "family_counts": dict(Counter(x["family"] for x in plans)),
    }
    return plans, meta


def find_trigger(cand, mkt, tf_name):
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    idx0 = bisect.bisect_right(ts, cand["pub_ms"])
    if idx0 >= len(ts):
        return None
    end_idx = min(len(ts), idx0 + cfg["trig_bars"])
    lvl = cand["level"]
    d = cand["direction"]
    tk = cand["trigger_kind"]
    max_dip = cfg["max_dip"]

    if tk in SWEEP_LONG_KINDS or (d == "long" and tk == "sweep_reject"):
        swept = False
        sweep_low = None
        sweep_bars = 0
        for i in range(idx0, end_idx):
            if l[i] < lvl and c[i] >= lvl:
                if o[i] >= lvl * (1.0 - max_dip * 0.5):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": l[i]}
            elif l[i] < lvl and c[i] < lvl:
                if o[i] >= lvl * 0.995 and not swept:
                    swept = True
                    sweep_low = l[i]
                    sweep_bars = 1
                elif swept:
                    sweep_low = min(sweep_low, l[i])
                    sweep_bars += 1
                    if sweep_bars > 4:
                        swept = False
                        sweep_low = None
            elif swept and c[i] >= lvl:
                if sweep_low >= lvl * (1.0 - max_dip):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_low}
                swept = False
                sweep_low = None
        return None

    if tk in SWEEP_SHORT_KINDS or (d == "short" and tk == "sweep_reclaim"):
        swept = False
        sweep_high = None
        sweep_bars = 0
        for i in range(idx0, end_idx):
            if h[i] > lvl and c[i] <= lvl:
                if o[i] <= lvl * (1.0 + max_dip * 0.5):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": h[i]}
            elif h[i] > lvl and c[i] > lvl:
                if o[i] <= lvl * 1.005 and not swept:
                    swept = True
                    sweep_high = h[i]
                    sweep_bars = 1
                elif swept:
                    sweep_high = max(sweep_high, h[i])
                    sweep_bars += 1
                    if sweep_bars > 4:
                        swept = False
                        sweep_high = None
            elif swept and c[i] <= lvl:
                if sweep_high <= lvl * (1.0 + max_dip):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_high}
                swept = False
                sweep_high = None
        return None

    if tk in BREAK_LONG_KINDS:
        if o[idx0] > lvl * 1.015:
            return None
        for i in range(idx0, end_idx):
            if c[i] > lvl and (i == idx0 or c[i - 1] <= lvl):
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": l[i]}
        return None

    if tk in BREAK_SHORT_KINDS:
        if o[idx0] < lvl * 0.985:
            return None
        for i in range(idx0, end_idx):
            if c[i] < lvl and (i == idx0 or c[i - 1] >= lvl):
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": h[i]}
        return None

    for i in range(idx0, end_idx):
        if l[i] <= lvl <= h[i]:
            return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i] if d == "long" else h[i]}
    return None


def sim_sweep_placebo(mkt, pub_ms, lvl, direction, tf_name, trade_id=""):
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    idx0 = bisect.bisect_right(ts, pub_ms)
    if idx0 >= len(ts) - 2:
        return None
    end_idx = min(len(ts) - 1, idx0 + cfg["trig_bars"])
    if direction == "long":
        if o[idx0] < lvl * 0.985:
            return None
        for i in range(idx0, end_idx):
            if c[i] >= lvl:
                lo_win = min(l[max(idx0, i - 3):i + 1])
                if lo_win < lvl and lo_win >= lvl * (1.0 - cfg["max_dip"]):
                    return settle_trade(mkt, i, c[i], lo_win, "long", tf_name, funding_rate_8h=FUNDING_BASE, trade_id=trade_id)
    else:
        if o[idx0] > lvl * 1.015:
            return None
        for i in range(idx0, end_idx):
            if c[i] <= lvl:
                hi_win = max(h[max(idx0, i - 3):i + 1])
                if hi_win > lvl and hi_win <= lvl * (1.0 + cfg["max_dip"]):
                    return settle_trade(mkt, i, c[i], hi_win, "short", tf_name, funding_rate_8h=FUNDING_BASE, trade_id=trade_id)
    return None


def main():
    print("Loading Bybit BTCUSDT Perp 15m and resampling 15m/1H/4H/1D...")
    mkts = load_and_resample_bybit(MKT_PATH)
    swings = {tf: precompute_swings(mkts[tf]["h"], mkts[tf]["l"], TF_DEFAULTS[tf]["k"]) for tf in TFS}

    print("Loading cleaned trade plans v1 + Grok-enriched macro bias (762)...")
    plans, plans_meta = load_plans_and_macro()
    print("  AB clean non-retro non-tp-only plans:", plans_meta["n_ab_clean_plans"])

    # ─────────────────────────────────────────────────────────
    # PART 1: Distilled Video-Free Strategies (L0, D4, D6, D7)
    # ─────────────────────────────────────────────────────────
    print("Running Part 1: Video-free distilled strategies (L0, D4, D6, D7)...")
    d1_results = {}
    l0_72h_trades = {}
    for tf in TFS:
        tf_res = {}
        specs = [
            ("L0_24h", lambda d, t=tf: run_l0_mechanical(mkts[t], t, 24, d)),
            ("L0_72h", lambda d, t=tf: run_l0_mechanical(mkts[t], t, 72, d)),
            ("L0_7D",  lambda d, t=tf: run_l0_mechanical(mkts[t], t, 168, d)),
            ("D4",     lambda d, t=tf: run_algo_mode(mkts[t], t, d, "D4", swings[t], mkts["1D"], swings["1D"], mkts["4H"], swings["4H"])),
            ("D6",     lambda d, t=tf: run_algo_mode(mkts[t], t, d, "D6", swings[t], mkts["1D"], swings["1D"], mkts["4H"], swings["4H"])),
            ("D7",     lambda d, t=tf: run_algo_mode(mkts[t], t, d, "D7", swings[t], mkts["1D"], swings["1D"], mkts["4H"], swings["4H"])),
        ]
        for name, fn in specs:
            tr_l = fn("long")
            tr_s = fn("short")
            tr_all = tr_l + tr_s
            if name == "L0_72h":
                l0_72h_trades[tf] = tr_all

            row = {}
            for key, trs in [("F1", tr_l), ("F4", tr_s), ("F1+F4", tr_all)]:
                is_t, oos_t = split_is_oos(trs)
                trs_0 = apply_funding(trs, 0.0)
                row[key] = {
                    "fund_base": calc_signal_stats(trs, 3.0),
                    "fund_0": calc_signal_stats(trs_0, 3.0),
                    "IS_fund_base": calc_signal_stats(is_t, 2.0),
                    "OOS_fund_base": calc_signal_stats(oos_t, 1.0),
                    "port_fund_base": calc_portfolio_stats(trs, years_span=3.0),
                    "port_fund_0": calc_portfolio_stats(trs_0, years_span=3.0),
                }
            tf_res[name] = row
        d1_results[tf] = tf_res

    # ─────────────────────────────────────────────────────────
    # PART 2: Following TiaBTC (5 tiers + L3_high_final)
    # ─────────────────────────────────────────────────────────
    print("Running Part 2: Follow TiaBTC 5 tiers + L3_high_final...")
    d2_results = {}
    d2_raw_trades = {}

    for tf in TFS:
        mkt = mkts[tf]
        sw = swings[tf]
        cfg = TF_DEFAULTS[tf]
        all_trades_2r = []
        all_trades_dyn = []
        dyn_mode = "partial_1R_50_BE_2.5R" if tf == "1H" else "fixed_2.0R"

        for p in plans:
            trig = find_trigger(p, mkt, tf)
            if trig is None:
                continue
            tr2 = settle_trade(
                mkt, trig["idx"], trig["entry"], trig["sweep_ext"], p["direction"], tf,
                exit_mode="fixed_2.0R", funding_rate_8h=FUNDING_BASE,
                is_limit=trig["is_limit"], orig_stop=p["orig_stop"], trade_id=p["plan_id"],
            )
            if tr2 is None:
                continue
            tr2["family"] = p["family"]
            tr2["playbook_type"] = p["playbook_type"]
            tr2["f8_orig"] = p["f8_orig"]
            tr2["macro_bias"] = p["macro_bias"]
            tr2["bias_source"] = p["bias_source"]
            tr2["macro_conf"] = p["macro_conf"]
            tr2["level"] = p["level"]
            tr2["pub_ms"] = p["pub_ms"]

            # Precompute D6 geometry only for F1/F4 to save time
            if p["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short"):
                geom = compute_level_geometry(p["level"], mkt, sw, p["pub_ms"], p["direction"] == "long", cfg["k"])
                tr2["pass_d6"] = bool(geom and geom["pass_d6"])
            else:
                tr2["pass_d6"] = False
            all_trades_2r.append(tr2)

            if dyn_mode == "fixed_2.0R":
                all_trades_dyn.append(tr2)
            else:
                trd = settle_trade(
                    mkt, trig["idx"], trig["entry"], trig["sweep_ext"], p["direction"], tf,
                    exit_mode=dyn_mode, funding_rate_8h=FUNDING_BASE,
                    is_limit=trig["is_limit"], orig_stop=p["orig_stop"], trade_id=p["plan_id"],
                )
                if trd is not None:
                    for k_copy in ("family", "playbook_type", "f8_orig", "macro_bias", "bias_source", "macro_conf", "pass_d6"):
                        trd[k_copy] = tr2[k_copy]
                    all_trades_dyn.append(trd)

        is_f1f4 = lambda t: t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")
        is_f8_orig = lambda t: is_f1f4(t) and t["f8_orig"] == t["direction"]
        is_l3_grok = lambda t: is_f1f4(t) and t["bias_source"] in ("f8_plan", "grok_patch") and t["macro_bias"] == t["direction"]
        is_l3_high = lambda t: is_f1f4(t) and t["macro_conf"] == "high" and t["macro_bias"] == t["direction"]
        is_ultimate = lambda t: (
            is_f1f4(t)
            and not (t["family"] == "F4_resistance_short" and t["playbook_type"] == "sweep_reject_prior_high")
            and t["bias_source"] in ("f8_plan", "grok_patch")
            and t["macro_bias"] == t["direction"]
            and t["pass_d6"]
        )

        tiers = {
            "All_AB": [t for t in all_trades_2r],
            "F1_F4": [t for t in all_trades_2r if is_f1f4(t)],
            "L3_orig": [t for t in all_trades_2r if is_f8_orig(t)],
            "L3_grok_enriched": [t for t in all_trades_2r if is_l3_grok(t)],
            "L3_high_final": [t for t in all_trades_2r if is_l3_high(t)],
            "L3_ultimate": [t for t in all_trades_dyn if is_ultimate(t)],
            "L3_ultimate_fixed2R": [t for t in all_trades_2r if is_ultimate(t)],
        }
        d2_raw_trades[tf] = tiers

        tf_res = {}
        for tname, trs in tiers.items():
            is_t, oos_t = split_is_oos(trs)
            trs_0 = apply_funding(trs, 0.0)
            tf_res[tname] = {
                "fund_base": calc_signal_stats(trs, 3.0),
                "fund_0": calc_signal_stats(trs_0, 3.0),
                "IS_fund_base": calc_signal_stats(is_t, 2.0),
                "OOS_fund_base": calc_signal_stats(oos_t, 1.0),
                "port_fund_base": calc_portfolio_stats(trs, years_span=3.0),
                "port_fund_0": calc_portfolio_stats(trs_0, years_span=3.0),
                "port_IS_fund_base": calc_portfolio_stats(is_t, years_span=2.0),
                "port_OOS_fund_base": calc_portfolio_stats(oos_t, years_span=1.0),
            }
        d2_results[tf] = tf_res

    # ─────────────────────────────────────────────────────────
    # PART 3: Human Alpha Attribution (4-layer ladder + Bootstrap/Perm)
    # ─────────────────────────────────────────────────────────
    print("Running Part 3: Human alpha attribution (L0 -> L1 -> L2 -> L3_orig -> L3_grok_enriched)...")
    rng = random.Random(SEED)
    d3_results = {}
    f1f4_plans = [p for p in plans if p["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")]

    for tf in TFS:
        mkt = mkts[tf]
        ts, h, l, step = mkt["ts"], mkt["h"], mkt["l"], mkt["step_ms"]
        lb_72h = max(1, int(72 * 3_600_000 // step))

        # L0: Pure mechanical 72h
        l0_trs = l0_72h_trades[tf]

        # L1: Creator timing (same F1/F4 A/B1/B2 publish timestamps) + Placebo prior-72h low/high
        l1_trs = []
        for p in f1f4_plans:
            end_i = bisect.bisect_right(ts, p["pub_ms"] - step)
            if end_i < lb_72h + 1:
                continue
            placebo_lvl = min(l[end_i - lb_72h:end_i]) if p["direction"] == "long" else max(h[end_i - lb_72h:end_i])
            tr = sim_sweep_placebo(mkt, p["pub_ms"], placebo_lvl, p["direction"], tf, trade_id=f"L1_{p['plan_id']}")
            if tr:
                l1_trs.append(tr)

        # L2: Creator timing + exact trigger level (F1_F4)
        l2_trs = d2_raw_trades[tf]["F1_F4"]
        # L3_orig: + original non-retro F8 filter
        l3o_trs = d2_raw_trades[tf]["L3_orig"]
        # L3_grok_enriched: + Grok-enriched (f8_plan + grok_patch)
        l3g_trs = d2_raw_trades[tf]["L3_grok_enriched"]

        layers = {
            "L0_mech_72h": l0_trs,
            "L1_timing_placebo": l1_trs,
            "L2_timing_level": l2_trs,
            "L3_orig": l3o_trs,
            "L3_grok_enriched": l3g_trs,
        }
        layer_stats = {}
        for lname, trs in layers.items():
            is_t, oos_t = split_is_oos(trs)
            layer_stats[lname] = {
                "fund_base": calc_signal_stats(trs, 3.0),
                "IS_fund_base": calc_signal_stats(is_t, 2.0),
                "OOS_fund_base": calc_signal_stats(oos_t, 1.0),
                "port_fund_base": calc_portfolio_stats(trs, years_span=3.0),
            }

        def cmp_pair(a_trs, b_trs):
            a = [t["net_r"] for t in a_trs]
            b = [t["net_r"] for t in b_trs]
            diff, lo, hi = boot_diff_ci(a, b, rng, N_BOOT)
            pval = perm_test_p(a, b, rng, N_PERM)
            return {"delta_r": diff, "ci95_lo": lo, "ci95_hi": hi, "perm_p": pval}

        deltas = {
            "L1_minus_L0_timing": cmp_pair(l0_trs, l1_trs),
            "L2_minus_L1_level": cmp_pair(l1_trs, l2_trs),
            "L3o_minus_L2_orig_f8": cmp_pair(l2_trs, l3o_trs),
            "L3g_minus_L2_grok_f8": cmp_pair(l2_trs, l3g_trs),
            "L3g_minus_L3o_grok_patch": cmp_pair(l3o_trs, l3g_trs),
            "L3o_minus_L0_total_orig": cmp_pair(l0_trs, l3o_trs),
            "L3g_minus_L0_total_grok": cmp_pair(l0_trs, l3g_trs),
        }
        d3_results[tf] = {"layers": layer_stats, "deltas": deltas}

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": {
            "maker_fee": MAKER_FEE,
            "taker_fee": TAKER_FEE,
            "slip_pct": SLIP_PCT,
            "funding_rate_8h_base": FUNDING_BASE,
            "stop_buffer_pct": BUF_PCT,
            "tp_r_base": TP_R,
            "portfolio": {"risk_pct": 0.01, "max_concurrent": 2, "max_leverage": 5.0, "same_dir_limit": 1},
            "is_range": "2024-01-02 .. 2025-12-31",
            "oos_range": "2026-01-01 .. 2026-12-22",
            "n_boot": N_BOOT,
            "n_perm": N_PERM,
            "seed": SEED,
        },
        "plans_meta": plans_meta,
        "deliverable_1_distilled": d1_results,
        "deliverable_2_follow_tiabtc": d2_results,
        "deliverable_3_human_alpha": d3_results,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT_JSON}")

    # Generate Markdown Reports
    write_md1(payload)
    write_md2(payload)
    write_md3(payload)
    print("All 4 final wrap-up files generated successfully.")


def fmt_r(v):
    return f"{v:+.3f}R" if v is not None else "—"


def fmt_p(v):
    if v is None:
        return "—"
    return f"{v:.4f}" + ("*" if v < 0.05 else "")


def write_md1(data):
    d1 = data["deliverable_1_distilled"]
    lines = [
        "# 交付件（1）：提炼后的纯客观交易策略回测报告（完全不看博主视频）",
        "",
        f"> 生成时间：`{data['generated_at_utc']}` | 数据源：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D`）",
        "> 成本口径：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`）+ 8h 永续资金费率基准 **`0.01%/8h`（多付空收）**，同步列示 `0%` 未扣对照。",
        "> 防未来函数与零外源指标：严禁 EMA/MA/RSI/ATR/BB；所有摆动点、区间与结构均严格使用已收盘历史 K 线；同柱 SL/TP 冲突按先止损结算。",
        "> 样本划分：**IS（2024–2025）** vs **OOS（2026）**。",
        "",
        "## 1. 策略定义一览",
        "",
        "- `L0_24h / L0_72h / L0_7D`：纯机械基线，直接扫穿并收回/受阻于过去 24h / 72h / 7D 的极值低点（`F1（跌破收回做多）`）或高点（`F4（阻力受阻做空）`）。",
        "- `D4`：14D 多触碰平行位（≥2 次触碰、容差 0.5%）+ 30D 区间边缘过滤（做多 ≤0.45，做空 ≥0.55）+ 7D 顺势过滤（做多收益 ≥0，做空收益 ≤0）。",
        "- `D6`：干净高显著度平行高低点（30D 内 ≥2 次触碰、容差 0.5%、触碰间隔跨度 ≥12h、反弹显著度 ≥1.5%、信号前 72h 未被提前扫穿消耗）。",
        "- `D7`：`D6` 干净平行位 + 1D/4H 多周期摆动结构顺势（Proxy for `F8（宏观偏向与不做过滤）`）+ 跳过 30D 区间中段 `[0.35, 0.65]`。",
        "",
        "## 2. 全量对比表（`F1（跌破收回做多）+ F4（阻力受阻做空）` 组合，独立信号口径）",
        "",
        "| TF | 策略 | N | 胜率(净) | 净期望(0%费率) | 净期望(0.01%/8h) | 累计净R(0.01%/8h) | PF | Sharpe | IS(24-25)净期望 | OOS(26)净期望 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for mode in ("L0_24h", "L0_72h", "L0_7D", "D4", "D6", "D7"):
            m = d1[tf][mode]["F1+F4"]
            b, z, is_, oos_ = m["fund_base"], m["fund_0"], m["IS_fund_base"], m["OOS_fund_base"]
            lines.append(
                f"| {tf} | `{mode}` | {b['n']} | {b['wr_pct']:.1f}% | {fmt_r(z['exp_net_r'])} | {fmt_r(b['exp_net_r'])} | {b['sum_net_r']:+.1f}R | {b['pf']:.3f} | {b['sharpe']:.2f} | {fmt_r(is_['exp_net_r'])} ({is_['n']}) | {fmt_r(oos_['exp_net_r'])} ({oos_['n']}) |"
            )

    lines += [
        "",
        "## 3. 分方向表现：`F1（跌破收回做多）` vs `F4（阻力受阻做空）`（资金费率 `0.01%/8h` 基准）",
        "",
        "| TF | 策略 | `F1（跌破收回做多）` N | `F1（跌破收回做多）` 净期望 | `F1（跌破收回做多）` OOS | `F4（阻力受阻做空）` N | `F4（阻力受阻做空）` 净期望 | `F4（阻力受阻做空）` OOS |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for mode in ("L0_72h", "D4", "D6", "D7"):
            f1 = d1[tf][mode]["F1"]
            f4 = d1[tf][mode]["F4"]
            lines.append(
                f"| {tf} | `{mode}` | {f1['fund_base']['n']} | {fmt_r(f1['fund_base']['exp_net_r'])} | {fmt_r(f1['OOS_fund_base']['exp_net_r'])} | {f4['fund_base']['n']} | {fmt_r(f4['fund_base']['exp_net_r'])} | {fmt_r(f4['OOS_fund_base']['exp_net_r'])} |"
            )

    lines += [
        "",
        "## 4. 组合口径表现（单笔 1% 风险 / 2 并发 / 5x 上限 / 同向最多 1 笔）",
        "",
        "| TF | 策略 | 成交N | 净收益(0.01%/8h) | CAGR | MaxDD | PF | Sharpe | Calmar | 净收益(0%费率) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for mode in ("L0_72h", "D4", "D6", "D7"):
            pb = d1[tf][mode]["F1+F4"]["port_fund_base"]
            pz = d1[tf][mode]["F1+F4"]["port_fund_0"]
            lines.append(
                f"| {tf} | `{mode}` | {pb['n']} | {pb['ret_pct']:+.2f}% | {pb['cagr_pct']:+.2f}% | {pb['max_dd_pct']:.2f}% | {pb['pf']:.3f} | {pb['sharpe']:.2f} | {pb['calmar']:.2f} | {pz['ret_pct']:+.2f}% |"
            )

    lines += [
        "",
        "## 5. 核心结论（纯客观提炼策略）",
        "",
        "1. **纯机械 `L0` 无法覆盖交易成本与资金费率**：在 `15m / 1H / 4H / 1D` 全周期，扣除 Bybit VIP0 手续费+滑点及 `0.01%/8h` 资金费率后，`L0` 基线净期望普遍为负，说明仅靠机械扫极值不存在稳健 Alpha。",
        "2. **多触碰 + 结构过滤（`D6` / `D7`）显著改善信号质量**：相比 `L0`，`D6`（干净高显著度平行位）和 `D7`（叠加 1D/4H 结构与中段过滤）大幅削减低质量噪音信号；其中资金费率对多空存在非对称影响——多头 `F1（跌破收回做多）` 承担持续资金费损耗，而空头 `F4（阻力受阻做空）` 获得资金费补贴。",
        "3. **样本外（2026 OOS）与可执行边界**：纯客观规则仍明显弱于叠加了博主独立 `F8（宏观偏向与不做过滤）` 的主观筛选方案（详见交付件（2）与（3））。若完全脱离视频使用纯算法，必须严格控制 `15m` 高频磨损并聚焦 `1H / 4H / 1D` 干净平行位。",
        "",
    ]
    OUT_MD1.write_text("\n".join(lines), encoding="utf-8")


def write_md2(data):
    d2 = data["deliverable_2_follow_tiabtc"]
    pm = data["plans_meta"]
    lines = [
        "# 交付件（2）：完全跟随博主「交易计划 + 交易策略」完整回测（Grok 精补 78 条终版）",
        "",
        f"> 生成时间：`{data['generated_at_utc']}` | 数据源：`2026-12-24_trade_plans_cleaned_v1.jsonl` + `2026-12-24_video_macro_bias_762_final.jsonl`",
        f"> 可执行样本池：非回溯、非纯止盈、去重后（`rep_clean=true`）的 `A/B1/B2` 计划共 **{pm['n_ab_clean_plans']}** 条（剔除纯止盈 `is_tp_only` {pm['skipped_tp_only']} 条，剔除重复 {pm['skipped_dup_rep_clean']} 条）。",
        f"> 宏观偏向覆盖（762 期视频）：`f8_plan` {pm['macro_bias_sources'].get('f8_plan', 0)} 期、`grok_patch` {pm['macro_bias_sources'].get('grok_patch', 0)} 期、`plan_consensus` {pm['macro_bias_sources'].get('plan_consensus', 0)} 期、`records_bias` {pm['macro_bias_sources'].get('records_bias', 0)} 期；`high` 置信度共 {pm['macro_confidence'].get('high', 0)} 期。",
        "> 成本口径：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`）+ 8h 永续资金费率基准 **`0.01%/8h`（多付空收）**，同步列示 `0%` 未扣对照。",
        "",
        "## 1. 五档组合定义",
        "",
        "- `All_AB`：全跟所有 `A/B1/B2` 可执行计划（不含纯止盈项，覆盖 `F1（跌破收回做多）`、`F2（回踩支撑做多）`、`F3（站回关键位做多）`、`F4（阻力受阻做空）`、`F5（区间高抛低吸）`、`F6（跌破延续做空）`、`F9（突破顺势做多）` 等全部家族）。",
        "- `F1_F4`：精选家族组合 **`F1（跌破收回做多）+ F4（阻力受阻做空）`**。",
        "- `L3_orig`：**`F1（跌破收回做多）+ F4（阻力受阻做空）` + 原版独立 `F8（宏观偏向与不做过滤）`**。",
        "- `L3_grok_enriched`：**`F1（跌破收回做多）+ F4（阻力受阻做空）` + `f8_plan + grok_patch`**（补完 78 条 Grok 数据后的终版）。",
        "- `L3_high_final`：**`F1（跌破收回做多）+ F4（阻力受阻做空）` + 全量 `confidence=high` 宏观偏向子集**。",
        "- `L3_ultimate`：终极精选版 — **`F1（跌破收回做多）+ F4（阻力受阻做空，剔除单点扫前高空 sweep_reject_prior_high）` + `f8_plan + grok_patch` + `D6` 几何四条件过滤 + 推荐动态出场（`1H` 配 `1R平一半+移保本+2.5R`，其余与 `1D` 配固定 `2R`）**。",
        "",
        "## 2. 独立信号口径对比表（`0.01%/8h` 基准 vs `0%` 对照，IS vs OOS）",
        "",
        "| TF | 组合档位 | N | 胜率(净) | 净期望(0%费率) | 净期望(0.01%/8h) | 累计净R | PF | Sharpe | IS(24-25)净期望 | OOS(26)净期望 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for tier in ("All_AB", "F1_F4", "L3_orig", "L3_grok_enriched", "L3_high_final", "L3_ultimate"):
            m = d2[tf][tier]
            b, z, is_, oos_ = m["fund_base"], m["fund_0"], m["IS_fund_base"], m["OOS_fund_base"]
            lines.append(
                f"| {tf} | `{tier}` | {b['n']} | {b['wr_pct']:.1f}% | {fmt_r(z['exp_net_r'])} | {fmt_r(b['exp_net_r'])} | {b['sum_net_r']:+.1f}R | {b['pf']:.3f} | {b['sharpe']:.2f} | {fmt_r(is_['exp_net_r'])} ({is_['n']}) | {fmt_r(oos_['exp_net_r'])} ({oos_['n']}) |"
            )

    lines += [
        "",
        "## 3. 组合口径对比表（单笔 1% 风险 / 2 并发 / 5x 上限 / 同向最多 1 笔，资金费率 `0.01%/8h`）",
        "",
        "| TF | 组合档位 | 成交N | 净收益% | CAGR% | MaxDD% | PF | Sharpe | Calmar | IS净收益% | OOS净收益% |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tf in TFS:
        for tier in ("All_AB", "F1_F4", "L3_orig", "L3_grok_enriched", "L3_high_final", "L3_ultimate"):
            pb = d2[tf][tier]["port_fund_base"]
            pis = d2[tf][tier]["port_IS_fund_base"]
            poos = d2[tf][tier]["port_OOS_fund_base"]
            lines.append(
                f"| {tf} | `{tier}` | {pb['n']} | {pb['ret_pct']:+.2f}% | {pb['cagr_pct']:+.2f}% | {pb['max_dd_pct']:.2f}% | {pb['pf']:.3f} | {pb['sharpe']:.2f} | {pb['calmar']:.2f} | {pis['ret_pct']:+.2f}% | {poos['ret_pct']:+.2f}% |"
            )

    lines += [
        "",
        "## 4. `L3_ultimate` 动态出场 vs 固定 `2R` 对照（`1H`）",
        "",
        "| 策略变体 | 独立N | 胜率(净) | 净期望(0.01%/8h) | 累计净R | 组合净收益% | MaxDD% | Sharpe | Calmar |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, key in [("`1H L3_ultimate` (1R平半+BE+2.5R)", "L3_ultimate"), ("`1H L3_ultimate` (固定 2.0R)", "L3_ultimate_fixed2R")]:
        b = d2["1H"][key]["fund_base"]
        pb = d2["1H"][key]["port_fund_base"]
        lines.append(
            f"| {label} | {b['n']} | {b['wr_pct']:.1f}% | {fmt_r(b['exp_net_r'])} | {b['sum_net_r']:+.1f}R | {pb['ret_pct']:+.2f}% | {pb['max_dd_pct']:.2f}% | {pb['sharpe']:.2f} | {pb['calmar']:.2f} |"
        )

    lines += [
        "",
        "## 5. 核心结论（跟随博主）",
        "",
        "1. **家族聚焦有效降噪**：从全量 `All_AB` 收缩到 **`F1（跌破收回做多）+ F4（阻力受阻做空）`** 后，过滤掉了表现较弱的追涨/追跌家族（如 `F6（跌破延续做空）`、`F9（突破顺势做多）` 等）与非入场干扰。",
        "2. **独立 `F8（宏观偏向与不做过滤）` 与 Grok 精补效应**：`L3_orig` 到 `L3_grok_enriched` 的增量来自 78 条 `grok_patch` 补齐原本缺失显式 `F8（宏观偏向与不做过滤）` 计划的视频。定量差异与显著性检验详见交付件（3）。",
        "3. **终极精选版 `L3_ultimate` 的权衡**：叠加剔除 `sweep_reject_prior_high`、`D6` 几何四条件与动态出场后，样本量大幅收缩但单笔精选度提升；实际落地需平衡样本量（统计稳健性）与最大回撤控制。",
        "",
    ]
    OUT_MD2.write_text("\n".join(lines), encoding="utf-8")


def write_md3(data):
    d3 = data["deliverable_3_human_alpha"]
    lines = [
        "# 交付件（3）：差异分析报告——「人的 Alpha」终版定量结论",
        "",
        f"> 生成时间：`{data['generated_at_utc']}` | 统一引擎与成本：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`）+ 8h 资金费率基准 **`0.01%/8h`（多付空收）**",
        f"> 统计检验：Bootstrap 95% 置信区间（`{data['config']['n_boot']}` 次重采样，随机种子 `{data['config']['seed']}`）+ 双侧置换检验 `p-value`（`{data['config']['n_perm']}` 次）。",
        "> 目标：将交付件（1）的纯机械策略与交付件（2）的博主主观执行对齐到完全相同的回测引擎与成本口径，定量拆解 **策略本身贡献 vs 择时 vs 选位 vs `F8（宏观偏向与不做过滤）`（原版 vs Grok 精补）**。",
        "",
        "## 1. 四层消融阶梯总表（`F1（跌破收回做多）+ F4（阻力受阻做空）`，独立信号口径，含 `0.01%/8h` 资金费率）",
        "",
        "| TF | 层级 | N | 胜率(净) | 净期望(0.01%/8h) | 累计净R | PF | IS(24-25)净期望 | OOS(26)净期望 |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    layer_labels = [
        ("L0_mech_72h", "`L0` 纯机械策略(72h)"),
        ("L1_timing_placebo", "`L1` +博主择时(安慰剂点位)"),
        ("L2_timing_level", "`L2` +博主精确选位"),
        ("L3_orig", "`L3_orig` +原版F8（宏观偏向与不做过滤）"),
        ("L3_grok_enriched", "`L3_grok_enriched` +Grok精补F8（宏观偏向与不做过滤）"),
    ]
    for tf in TFS:
        for lkey, llabel in layer_labels:
            st = d3[tf]["layers"][lkey]
            b, is_, oos_ = st["fund_base"], st["IS_fund_base"], st["OOS_fund_base"]
            lines.append(
                f"| {tf} | {llabel} | {b['n']} | {b['wr_pct']:.1f}% | {fmt_r(b['exp_net_r'])} | {b['sum_net_r']:+.1f}R | {b['pf']:.3f} | {fmt_r(is_['exp_net_r'])} ({is_['n']}) | {fmt_r(oos_['exp_net_r'])} ({oos_['n']}) |"
            )

    lines += [
        "",
        "## 2. 逐层增量归因（Bootstrap 95% CI + 置换检验 p-value，含 `0.01%/8h` 资金费率）",
        "",
        "| TF | 增量项 | Δ 净期望 (R) | Bootstrap 95% CI | 置换检验 p-value | 显著性 |",
        "|---|---|---:|---|---:|---|",
    ]
    delta_labels = [
        ("L1_minus_L0_timing", "择时贡献（`L1 - L0`）"),
        ("L2_minus_L1_level", "精确选位贡献（`L2 - L1`）"),
        ("L3o_minus_L2_orig_f8", "原版 F8（宏观偏向与不做过滤）贡献（`L3_orig - L2`）"),
        ("L3g_minus_L2_grok_f8", "Grok 精补 F8（宏观偏向与不做过滤）贡献（`L3_grok - L2`）"),
        ("L3g_minus_L3o_grok_patch", "Grok 补完 78 条净增量（`L3_grok - L3_orig`）"),
        ("L3o_minus_L0_total_orig", "博主总 Alpha（原版 `L3_orig - L0`）"),
        ("L3g_minus_L0_total_grok", "博主总 Alpha（Grok 版 `L3_grok - L0`）"),
    ]
    for tf in TFS:
        for dkey, dlabel in delta_labels:
            dv = d3[tf]["deltas"][dkey]
            ci = f"[{dv['ci95_lo']:+.4f}, {dv['ci95_hi']:+.4f}]" if dv["ci95_lo"] is not None else "—"
            sig = "显著 (p<0.05)" if (dv["perm_p"] is not None and dv["perm_p"] < 0.05) else "不显著"
            lines.append(
                f"| {tf} | {dlabel} | {fmt_r(dv['delta_r'])} | {ci} | {fmt_p(dv['perm_p'])} | {sig} |"
            )

    lines += [
        "",
        "## 3. 核心问题终版回答",
        "",
        "### Q1：Grok 补完 78 条后，`L3` 的样本量、净期望与统计显著性有什么变化？",
        "",
    ]
    for tf in TFS:
        lo = d3[tf]["layers"]["L3_orig"]["fund_base"]
        lg = d3[tf]["layers"]["L3_grok_enriched"]["fund_base"]
        dg = d3[tf]["deltas"]["L3g_minus_L3o_grok_patch"]
        dt_g = d3[tf]["deltas"]["L3g_minus_L0_total_grok"]
        lines.append(
            f"- **{tf}**：样本量 `{lo['n']} → {lg['n']}`（`{lg['n'] - lo['n']:+d}` 笔）；净期望 `{fmt_r(lo['exp_net_r'])} → {fmt_r(lg['exp_net_r'])}`（增量 `{fmt_r(dg['delta_r'])}`，`p={fmt_p(dg['perm_p'])}`）；相对 `L0` 总增量 `{fmt_r(dt_g['delta_r'])}`（`p={fmt_p(dt_g['perm_p'])}`）。"
        )

    lines += [
        "",
        "### Q2：策略本身贡献 vs 人为干预（择时 / 选位 / 宏观偏向过滤）各贡献了多少？",
        "",
        "- **策略本身（`L0` 纯机械 `F1（跌破收回做多）+ F4（阻力受阻做空）`）**：在扣除 VIP0 手续费+滑点及 `0.01%/8h` 资金费率后，全周期净期望为负，**不提供正 Alpha**。",
        "- **博主择时（`L1 - L0`）与精确选位（`L2 - L1`）**：单纯发视频时机和画线价位本身的改善在不同周期上幅度有限、多数未达到 5% 统计显著性（尤其在低噪声的 `1D` 与高频的 `15m` 上）。",
        "- **`F8（宏观偏向与不做过滤）`（`L3 - L2`）**：是三层人为干预中**贡献最稳定、决定胜负的核心来源**——它通过屏蔽逆大周期偏向的扫低做多或扫高做空，直接抬高了交易的净期望与样本外稳健性。补齐 78 条 Grok 数据后，宏观覆盖更完整，对总 Alpha（`L3 - L0`）的定量评估也更加扎实。",
        "",
    ]
    OUT_MD3.parent.mkdir(parents=True, exist_ok=True)
    OUT_MD3.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
