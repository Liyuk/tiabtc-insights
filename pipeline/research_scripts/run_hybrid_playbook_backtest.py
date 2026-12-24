#!/usr/bin/env python3
"""
Hybrid Playbook Backtest (Final Deliverable 04):
Compare 3 actionable human-AI workflows vs L0 mechanical baseline & L3_grok_enriched reference:
  - L0_72h: Pure mechanical 72h prior low/high sweep-reclaim/reject (fixed 2R)
  - L3_grok_enriched: Cleaned blogger F1+F4 plans aligned w/ f8_plan + grok_patch macro bias (fixed 2R)
  - Mode A (Pure Objective, zero video):
      * single_h4_mid_dir or combo_d1_h4_agree (F8 proxy)
      * Skip 14D range mid-zone [0.35, 0.65]
      * D6 clean parallel H/L scanner (touches>=2, span>=12h, bounce>=1.5%, clean 72h unswept)
      * Test fixed 2R and 1R 50% TP + BE + 2.5R TP2
  - Mode B (Semi-Auto 5min/day macro bias + machine D6 levels, ZERO blogger prices):
      * Active macro bias = most recent f8_plan + grok_patch video <= 72h old (long/short only)
      * Machine D6 clean parallel H/L scanner for F1/F4 entries
      * Test fixed 2R and 1R 50% TP + BE + 2.5R TP2
  - Mode C (Blogger plans + machine second-layer risk filter):
      * Cleaned F1+F4 plans (rep_clean=True, not is_tp_only, not retrospective, grade A/B1/B2 w/ trigger_price)
      * Exclude F4:sweep_reject_prior_high and structure_tf in {1W, 15m}
      * Align w/ f8_plan + grok_patch macro bias
      * 2x2 ablation: (noD6 vs D6_4cond) x (fixed 2R vs 1R 50% TP + BE + 2.5R TP2)

Hard constraints:
  - Dynamic repo root derivation (no hardcoded /workspace/...)
  - ZERO exogenous indicators (NO EMA/MA/RSI/ATR/BB)
  - Strictly causal closed past bars on market/bybit_BTCUSDT_perp_15m.csv (UTC 15m/1H/4H/1D)
  - Same-bar SL/TP conflict => SL first
  - Unified costs: Bybit VIP0 Maker 0.02%, Taker 0.055% + slippage 0.03%,
    + 8h perpetual funding rate baseline 0.01%/8h (long pays, short receives)
  - Both independent signal stats and portfolio stats (1% risk/trade, max 2 concurrent, 5x leverage cap)
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
import math
import os
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
PLANS_CLEANED_PATH = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_trade_plans_cleaned_v1.jsonl")
MACRO_FINAL_PATH = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_video_macro_bias_762_final.jsonl")
PLANS_CSV_PATH = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_hybrid_playbook_results.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_final_04_human_guided_playbook_and_backtest.md")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
FUNDING_RATE_8H = 0.0001  # 0.01% per 8h interval: long pays, short receives
FUNDING_STEP_MS = 8 * 3_600_000

BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030
BIAS_TTL_MS = 72 * 3_600_000  # 72h freshness for daily macro bias

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

TIMEFRAMES = ("15m", "1H", "4H", "1D")


@dataclass
class Trade:
    entry_ts: int
    exit_ts: int
    year: int
    direction: str  # "long" | "short"
    stop_dist: float
    gross_r: float
    net_r_nofund: float
    funding_r: float  # signed cost in R (positive = cost paid, negative = received)
    net_r_fund: float
    net_pct_fund: float
    reason: str
    family: str = ""  # "F1" | "F4"


def funding_count(entry_ts: int, exit_ts: int) -> int:
    if exit_ts <= entry_ts:
        return 0
    return (exit_ts // FUNDING_STEP_MS) - (entry_ts // FUNDING_STEP_MS)


def load_and_resample(path: str):
    ts15, o15, h15, l15, c15 = [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ts15.append(int(r["open_time_ms"]))
            o15.append(float(r["open"]))
            h15.append(float(r["high"]))
            l15.append(float(r["low"]))
            c15.append(float(r["close"]))

    def resample(step_ms: int, expected_sub: int):
        buckets = defaultdict(list)
        for i, t in enumerate(ts15):
            buckets[(t // step_ms) * step_ms].append(i)
        ts, o, h, l, c = [], [], [], [], []
        for b in sorted(buckets):
            ix = buckets[b]
            if len(ix) < expected_sub:
                continue
            ts.append(b)
            o.append(o15[ix[0]])
            h.append(max(h15[j] for j in ix))
            l.append(min(l15[j] for j in ix))
            c.append(c15[ix[-1]])
        return ts, o, h, l, c

    return {
        "15m": (ts15, o15, h15, l15, c15, 900_000, 288, 672),
        "1H":  (*resample(3_600_000, 4),   3_600_000, 72, 168),
        "4H":  (*resample(14_400_000, 16), 14_400_000, 18, 42),
        "1D":  (*resample(86_400_000, 96), 86_400_000, 7, 14),
    }


def precompute_swings(h: List[float], l: List[float], k: int):
    n = len(h)
    lo_idx, lo_val, hi_idx, hi_val = [], [], [], []
    for i in range(k, n - k):
        lv = l[i]
        if lv <= min(l[i - k:i]) and lv <= min(l[i + 1:i + k + 1]):
            lo_idx.append(i)
            lo_val.append(lv)
        hv = h[i]
        if hv >= max(h[i - k:i]) and hv >= max(h[i + 1:i + k + 1]):
            hi_idx.append(i)
            hi_val.append(hv)
    return lo_idx, lo_val, hi_idx, hi_val


def norm_struct_tf(raw: str) -> str:
    s = (raw or "").strip()
    if s in ("15m", "1H", "4H", "1D", "1W"):
        return s
    if "5m" in s or "15m" in s or "小级别" in s:
        return "15m" if "15m" in s else "intraday_sub1H"
    if "1H" in s:
        return "1H"
    if "4H" in s:
        return "4H"
    if "1D" in s:
        return "1D"
    if "1W" in s:
        return "1W"
    return "other"


def settle_trade(
    ts: List[int],
    h: List[float],
    l: List[float],
    c: List[float],
    entry_idx: int,
    entry: float,
    sweep_ext: float,
    direction: str,
    hold_bars: int,
    step_ms: int,
    family: str = "",
    buf: float = BUF_PCT,
    tp_r: float = TP_R,
) -> Optional[Trade]:
    n = len(ts)
    if entry_idx >= n - 1:
        return None
    raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
    if raw_dist < 0.008 or raw_dist > 0.025:
        raw_dist = 0.015
    stop_dist = raw_dist + buf
    if direction == "long":
        sl = entry * (1.0 - stop_dist)
        tp = entry * (1.0 + tp_r * stop_dist)
    else:
        sl = entry * (1.0 + stop_dist)
        tp = entry * (1.0 - tp_r * stop_dist)

    end_hold = min(n, entry_idx + 1 + hold_bars)
    exit_idx = end_hold - 1
    exit_price, reason = c[exit_idx], "time"
    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if l[j] <= sl:
                exit_idx, exit_price, reason = j, sl, "sl"
                break
            if h[j] >= tp:
                exit_idx, exit_price, reason = j, tp, "tp"
                break
        else:
            if h[j] >= sl:
                exit_idx, exit_price, reason = j, sl, "sl"
                break
            if l[j] <= tp:
                exit_idx, exit_price, reason = j, tp, "tp"
                break

    entry_ts = ts[entry_idx] + step_ms  # entry at close of signal bar
    exit_ts = ts[exit_idx] + step_ms
    gross_pct = ((exit_price - entry) / entry) if direction == "long" else ((entry - exit_price) / entry)
    exit_cost = MAKER_COST if reason == "tp" else TAKER_COST
    net_pct_nofund = gross_pct - TAKER_COST - exit_cost

    n_fund = funding_count(entry_ts, exit_ts)
    fund_cost_pct = n_fund * FUNDING_RATE_8H * (1.0 if direction == "long" else -1.0)
    net_pct_fund = net_pct_nofund - fund_cost_pct

    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return Trade(
        entry_ts=entry_ts,
        exit_ts=exit_ts,
        year=yr,
        direction=direction,
        stop_dist=stop_dist,
        gross_r=gross_pct / stop_dist,
        net_r_nofund=net_pct_nofund / stop_dist,
        funding_r=fund_cost_pct / stop_dist,
        net_r_fund=net_pct_fund / stop_dist,
        net_pct_fund=net_pct_fund,
        reason=reason,
        family=family,
    )


def settle_trade_partial(
    ts: List[int],
    h: List[float],
    l: List[float],
    c: List[float],
    entry_idx: int,
    entry: float,
    sweep_ext: float,
    direction: str,
    hold_bars: int,
    step_ms: int,
    family: str = "",
    buf: float = BUF_PCT,
    tp1_r: float = 1.0,
    tp2_r: float = 2.5,
) -> Optional[Trade]:
    """50% TP at 1.0R (Maker), move remaining 50% SL to BE (entry), TP2 at 2.5R (Maker). Same-bar SL first."""
    n = len(ts)
    if entry_idx >= n - 1:
        return None
    raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
    if raw_dist < 0.008 or raw_dist > 0.025:
        raw_dist = 0.015
    stop_dist = raw_dist + buf
    if direction == "long":
        sl = entry * (1.0 - stop_dist)
        tp1 = entry * (1.0 + tp1_r * stop_dist)
        tp2 = entry * (1.0 + tp2_r * stop_dist)
    else:
        sl = entry * (1.0 + stop_dist)
        tp1 = entry * (1.0 - tp1_r * stop_dist)
        tp2 = entry * (1.0 - tp2_r * stop_dist)

    end_hold = min(n, entry_idx + 1 + hold_bars)
    tp1_hit = False
    leg1_gross = leg1_cost = 0.0
    leg2_gross = leg2_cost = 0.0
    leg1_exit_idx = leg2_exit_idx = end_hold - 1
    reason = "time"

    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if not tp1_hit:
                if l[j] <= sl:
                    g = (sl - entry) / entry
                    leg1_gross = leg2_gross = g
                    leg1_cost = leg2_cost = TAKER_COST
                    leg1_exit_idx = leg2_exit_idx = j
                    reason = "sl"
                    break
                if h[j] >= tp1:
                    tp1_hit = True
                    leg1_gross = (tp1 - entry) / entry
                    leg1_cost = MAKER_COST
                    leg1_exit_idx = j
                    sl = entry
                    if h[j] >= tp2:
                        leg2_gross = (tp2 - entry) / entry
                        leg2_cost = MAKER_COST
                        leg2_exit_idx = j
                        reason = "tp1_tp2"
                        break
            else:
                if l[j] <= sl:
                    leg2_gross = (sl - entry) / entry
                    leg2_cost = TAKER_COST
                    leg2_exit_idx = j
                    reason = "tp1_be"
                    break
                if h[j] >= tp2:
                    leg2_gross = (tp2 - entry) / entry
                    leg2_cost = MAKER_COST
                    leg2_exit_idx = j
                    reason = "tp1_tp2"
                    break
        else:
            if not tp1_hit:
                if h[j] >= sl:
                    g = (entry - sl) / entry
                    leg1_gross = leg2_gross = g
                    leg1_cost = leg2_cost = TAKER_COST
                    leg1_exit_idx = leg2_exit_idx = j
                    reason = "sl"
                    break
                if l[j] <= tp1:
                    tp1_hit = True
                    leg1_gross = (entry - tp1) / entry
                    leg1_cost = MAKER_COST
                    leg1_exit_idx = j
                    sl = entry
                    if l[j] <= tp2:
                        leg2_gross = (entry - tp2) / entry
                        leg2_cost = MAKER_COST
                        leg2_exit_idx = j
                        reason = "tp1_tp2"
                        break
            else:
                if h[j] >= sl:
                    leg2_gross = (entry - sl) / entry
                    leg2_cost = TAKER_COST
                    leg2_exit_idx = j
                    reason = "tp1_be"
                    break
                if l[j] <= tp2:
                    leg2_gross = (entry - tp2) / entry
                    leg2_cost = MAKER_COST
                    leg2_exit_idx = j
                    reason = "tp1_tp2"
                    break
    else:
        j_end = end_hold - 1
        g_end = ((c[j_end] - entry) / entry) if direction == "long" else ((entry - c[j_end]) / entry)
        if not tp1_hit:
            leg1_gross = leg2_gross = g_end
            leg1_cost = leg2_cost = TAKER_COST
            leg1_exit_idx = leg2_exit_idx = j_end
            reason = "time"
        else:
            leg2_gross = g_end
            leg2_cost = TAKER_COST
            leg2_exit_idx = j_end
            reason = "tp1_time"

    entry_ts = ts[entry_idx] + step_ms
    exit1_ts = ts[leg1_exit_idx] + step_ms
    exit2_ts = ts[leg2_exit_idx] + step_ms
    sign = 1.0 if direction == "long" else -1.0
    fund1 = funding_count(entry_ts, exit1_ts) * FUNDING_RATE_8H * sign
    fund2 = funding_count(entry_ts, exit2_ts) * FUNDING_RATE_8H * sign
    fund_cost_pct = 0.5 * fund1 + 0.5 * fund2

    gross_pct = 0.5 * leg1_gross + 0.5 * leg2_gross
    exit_cost = 0.5 * leg1_cost + 0.5 * leg2_cost
    net_pct_nofund = gross_pct - TAKER_COST - exit_cost
    net_pct_fund = net_pct_nofund - fund_cost_pct

    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return Trade(
        entry_ts=entry_ts,
        exit_ts=exit2_ts,
        year=yr,
        direction=direction,
        stop_dist=stop_dist,
        gross_r=gross_pct / stop_dist,
        net_r_nofund=net_pct_nofund / stop_dist,
        funding_r=fund_cost_pct / stop_dist,
        net_r_fund=net_pct_fund / stop_dist,
        net_pct_fund=net_pct_fund,
        reason=reason,
        family=family,
    )


def sim_sweep_at(bars_tuple, start_idx: int, lvl: float, direction: str, family: str, partial: bool) -> Optional[Trade]:
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    if start_idx >= n - 2:
        return None
    if direction == "long":
        if o[start_idx] < lvl * 0.985:
            return None
        entry_idx = sweep_ext = None
        for i in range(start_idx, min(n - 1, start_idx + trig_bars)):
            if c[i] >= lvl:
                lo_win = min(l[max(start_idx, i - 3):i + 1])
                if lo_win < lvl and lo_win >= lvl * (1.0 - MAX_SWEEP_DIP):
                    entry_idx, sweep_ext = i, lo_win
                    break
    else:
        if o[start_idx] > lvl * 1.015:
            return None
        entry_idx = sweep_ext = None
        for i in range(start_idx, min(n - 1, start_idx + trig_bars)):
            if c[i] <= lvl:
                hi_win = max(h[max(start_idx, i - 3):i + 1])
                if hi_win > lvl and hi_win <= lvl * (1.0 + MAX_SWEEP_DIP):
                    entry_idx, sweep_ext = i, hi_win
                    break
    if entry_idx is None:
        return None
    if partial:
        return settle_trade_partial(ts, h, l, c, entry_idx, c[entry_idx], sweep_ext, direction, hold_bars, step, family=family)
    return settle_trade(ts, h, l, c, entry_idx, c[entry_idx], sweep_ext, direction, hold_bars, step, family=family)


def compute_d6_ok(lvl: float, bars_tuple, swings_tf, ref_ms: int, is_low: bool, k: int, lb_days: int = 30, bounce_hours: int = 24) -> bool:
    """Strictly causal 1H D6 4-condition check on candidate level prior to ref_ms."""
    ts, o, h, l, c, step, _, _ = bars_tuple
    end_i = bisect.bisect_right(ts, ref_ms - step)
    if end_i < 20:
        return False
    lb_bars = int(lb_days * 86_400_000 // step)
    start_i = max(0, end_i - lb_bars)
    lo_i, lo_v, hi_i, hi_v = swings_tf
    s_idx = lo_i if is_low else hi_i
    s_val = lo_v if is_low else hi_v
    p_lo = bisect.bisect_left(s_idx, start_i)
    p_hi = bisect.bisect_right(s_idx, end_i - k - 1)
    touches = []
    for pos in range(p_lo, p_hi):
        if abs(s_val[pos] - lvl) / lvl <= 0.005:
            touches.append((s_idx[pos], s_val[pos]))
    if len(touches) < 2:
        return False
    span_h = (ts[touches[-1][0]] - ts[touches[0][0]]) / 3_600_000.0
    if span_h < 12.0:
        return False
    bounce_bars = max(1, int(bounce_hours * 3_600_000 // step))
    max_bounce = 0.0
    for bi, bv in touches:
        w_end = min(end_i, bi + 1 + bounce_bars)
        if w_end > bi + 1:
            if is_low:
                mx = max(h[bi + 1:w_end])
                bp = (mx - bv) / bv * 100.0
            else:
                mn = min(l[bi + 1:w_end])
                bp = (bv - mn) / bv * 100.0
            if bp > max_bounce:
                max_bounce = bp
    if max_bounce < 1.5:
        return False
    bars_72h = max(1, int(72 * 3_600_000 // step))
    s72 = max(0, end_i - bars_72h)
    if is_low:
        if any(l[j] < lvl for j in range(s72, end_i)):
            return False
    else:
        if any(h[j] > lvl for j in range(s72, end_i)):
            return False
    return True


def swing_mid_dir(bar_ts: int, bars_tuple, swings_tf, k: int) -> Optional[str]:
    """Strictly causal close vs midpoint of latest confirmed swing high and swing low."""
    ts, o, h, l, c, step, _, _ = bars_tuple
    end_i = bisect.bisect_right(ts, bar_ts - step)
    if end_i < 10:
        return None
    lo_i, lo_v, hi_i, hi_v = swings_tf
    p_lo = bisect.bisect_right(lo_i, end_i - k - 1)
    p_hi = bisect.bisect_right(hi_i, end_i - k - 1)
    if p_lo < 1 or p_hi < 1:
        return None
    mid = 0.5 * (hi_v[p_hi - 1] + lo_v[p_lo - 1])
    cur = c[end_i - 1]
    if cur > mid:
        return "long"
    if cur < mid:
        return "short"
    return None


def range_pos_14d(bar_ts: int, bars_1h) -> Optional[float]:
    """Strictly causal 14D range percentile on closed 1H bars."""
    ts, o, h, l, c, step, _, _ = bars_1h
    end_i = bisect.bisect_right(ts, bar_ts - step)
    lb = 14 * 24
    if end_i < lb:
        return None
    hi14 = max(h[end_i - lb:end_i])
    lo14 = min(l[end_i - lb:end_i])
    if hi14 <= lo14:
        return 0.5
    return (c[end_i - 1] - lo14) / (hi14 - lo14)


def run_l0_mechanical(bars_tuple, lb_bars: int) -> List[Trade]:
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    trades: List[Trade] = []
    for direction, fam in (("long", "F1"), ("short", "F4")):
        last_entry = -999999
        cooldown = max(1, hold_bars // 4)
        for i in range(lb_bars, n - 2):
            t = ts[i]
            if t < START_MS or t > END_MS:
                continue
            if i <= last_entry + cooldown:
                continue
            if direction == "long":
                lvl = min(l[i - lb_bars:i])
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                    tr = settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars, step, family=fam)
                    if tr:
                        trades.append(tr)
                        last_entry = i
            else:
                lvl = max(h[i - lb_bars:i])
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                    tr = settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars, step, family=fam)
                    if tr:
                        trades.append(tr)
                        last_entry = i
    trades.sort(key=lambda x: x.entry_ts)
    return trades


def run_d6_scanner(
    bars_tuple,
    tf_name: str,
    swings_tf,
    bars_1h,
    bars_4h,
    sw_4h,
    bars_1d,
    sw_1d,
    bias_mode: str,  # "h4_mid" | "d1_h4_agree" | "human_macro"
    macro_timeline: Tuple[List[int], List[str]],
    partial: bool,
) -> List[Trade]:
    """
    Strictly causal D6 clean parallel H/L scanner for F1 (long) & F4 (short).
    bias_mode:
      - "h4_mid": single_h4_mid_dir + skip 14D mid-zone [0.35, 0.65]
      - "d1_h4_agree": combo_d1_h4_agree + skip 14D mid-zone [0.35, 0.65]
      - "human_macro": most recent f8_plan + grok_patch macro bias (age <= 72h, long/short only)
    """
    ts, o, h, l, c, step, hold_bars, _ = bars_tuple
    n = len(ts)
    k_map = {"15m": 4, "1H": 3, "4H": 2, "1D": 2}
    k = k_map[tf_name]
    lb_30d = int(30 * 86_400_000 // step)
    bars_72h = max(1, int(72 * 3_600_000 // step))
    bars_48h = max(1, int(48 * 3_600_000 // step))
    cooldown = max(1, hold_bars // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step) if tf_name != "1D" else 1)

    m_ts, m_bias = macro_timeline
    trades: List[Trade] = []

    for direction, fam in (("long", "F1"), ("short", "F4")):
        is_low = (direction == "long")
        lo_i, lo_v, hi_i, hi_v = swings_tf
        s_idx = lo_i if is_low else hi_i
        s_val = lo_v if is_low else hi_v

        active_levels: List[float] = []
        last_entry = -999999
        start_i = max(lb_30d, lb_30d + k + 1)

        for i in range(start_i, n - 2):
            t = ts[i]
            if t < START_MS or t > END_MS:
                continue

            if (i - start_i) % refresh_every == 0 or not active_levels:
                cutoff_hi = i - k - 1
                cutoff_lo = i - lb_30d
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
                                    mx = max(h[bi + 1:w_end])
                                    bp = (mx - bv) / bv * 100.0
                                else:
                                    mn = min(l[bi + 1:w_end])
                                    bp = (bv - mn) / bv * 100.0
                                if bp > max_bounce:
                                    max_bounce = bp
                        if max_bounce < 1.5:
                            continue
                        avg_lvl = sum(cand_vals[m] for m in members) / len(members)
                        clusters.append(avg_lvl)

                cur = c[i - 1]
                if is_low:
                    below = [lvl for lvl in clusters if cur * 0.90 <= lvl <= cur * 1.005]
                    below.sort(reverse=True)
                    active_levels = below[:5]
                else:
                    above = [lvl for lvl in clusters if cur * 0.995 <= lvl <= cur * 1.10]
                    above.sort()
                    active_levels = above[:5]

            if not active_levels or i <= last_entry + cooldown:
                continue

            # Causal macro bias filter
            if bias_mode in ("h4_mid", "d1_h4_agree"):
                p14 = range_pos_14d(t, bars_1h)
                if p14 is None or (0.35 <= p14 <= 0.65):
                    continue
                h4d = swing_mid_dir(t, bars_4h, sw_4h, k=2)
                if h4d != direction:
                    continue
                if bias_mode == "d1_h4_agree":
                    d1d = swing_mid_dir(t, bars_1d, sw_1d, k=2)
                    if d1d != direction:
                        continue
            elif bias_mode == "human_macro":
                pos = bisect.bisect_right(m_ts, t) - 1
                if pos < 0:
                    continue
                if (t - m_ts[pos]) > BIAS_TTL_MS:
                    continue
                if m_bias[pos] != direction:
                    continue

            s72 = max(0, i - bars_72h)
            for lvl in active_levels:
                if is_low:
                    if any(l[j] < lvl for j in range(s72, i)):
                        continue
                    if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                        tr = (
                            settle_trade_partial(ts, h, l, c, i, c[i], l[i], "long", hold_bars, step, family=fam)
                            if partial
                            else settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars, step, family=fam)
                        )
                        if tr:
                            trades.append(tr)
                            last_entry = i
                        break
                else:
                    if any(h[j] > lvl for j in range(s72, i)):
                        continue
                    if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                        tr = (
                            settle_trade_partial(ts, h, l, c, i, c[i], h[i], "short", hold_bars, step, family=fam)
                            if partial
                            else settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars, step, family=fam)
                        )
                        if tr:
                            trades.append(tr)
                            last_entry = i
                        break

    trades.sort(key=lambda x: x.entry_ts)
    return trades


def calc_signal_stats(trades: List[Trade]):
    def _one(sub: List[Trade]):
        n = len(sub)
        if n == 0:
            return {
                "n": 0,
                "win_rate_net_pct": 0.0,
                "exp_gross_r": 0.0,
                "exp_net_r_nofund": 0.0,
                "avg_funding_r": 0.0,
                "exp_net_r": 0.0,
                "sum_net_r": 0.0,
                "pf_net": 0.0,
            }
        gr = [t.gross_r for t in sub]
        nf = [t.net_r_nofund for t in sub]
        fr = [t.funding_r for t in sub]
        nr = [t.net_r_fund for t in sub]
        wr = sum(1 for x in nr if x > 0) / n * 100.0
        gp = sum(x for x in nr if x > 0)
        gl = -sum(x for x in nr if x < 0)
        pf = gp / gl if gl > 0 else 99.0
        return {
            "n": n,
            "win_rate_net_pct": round(wr, 2),
            "exp_gross_r": round(sum(gr) / n, 4),
            "exp_net_r_nofund": round(sum(nf) / n, 4),
            "avg_funding_r": round(sum(fr) / n, 4),
            "exp_net_r": round(sum(nr) / n, 4),
            "sum_net_r": round(sum(nr), 2),
            "pf_net": round(pf, 3),
        }

    return {
        "full": _one(trades),
        "is_2024_2025": _one([t for t in trades if t.year in (2024, 2025)]),
        "oos_2026": _one([t for t in trades if t.year == 2026]),
        "f1": _one([t for t in trades if t.family == "F1"]),
        "f4": _one([t for t in trades if t.family == "F4"]),
    }


def simulate_portfolio(trades: List[Trade], risk_pct: float = 0.01, max_conc: int = 2, max_lev: float = 5.0):
    """Realized-PnL portfolio simulation: 1% risk/trade, max 2 concurrent positions, 5x leverage cap."""
    if not trades:
        return {
            "n_signals": 0,
            "n_taken": 0,
            "n_skipped_conc": 0,
            "n_capped_5x": 0,
            "total_return_pct": 0.0,
            "max_dd_pct": 0.0,
            "sharpe": 0.0,
            "pf": 0.0,
            "win_rate_pct": 0.0,
        }
    ordered = sorted(trades, key=lambda x: (x.entry_ts, x.exit_ts))
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    active: List[Tuple[int, float]] = []  # (exit_ts, pnl_dollar)
    taken_pnls: List[float] = []
    daily_eq: Dict[int, float] = {}
    n_taken = 0
    n_skipped_conc = 0
    n_capped_5x = 0

    def close_up_to(now_ts: int):
        nonlocal equity, peak, max_dd
        still = []
        closed = []
        for ex_ts, pnl in active:
            if ex_ts <= now_ts:
                closed.append((ex_ts, pnl))
            else:
                still.append((ex_ts, pnl))
        closed.sort(key=lambda x: x[0])
        for ex_ts, pnl in closed:
            equity += pnl
            if equity <= 0:
                equity = 1e-9
            if equity > peak:
                peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd:
                max_dd = dd
            day = ex_ts // 86_400_000
            daily_eq[day] = equity
        active[:] = still

    for tr in ordered:
        close_up_to(tr.entry_ts)
        if len(active) >= max_conc:
            n_skipped_conc += 1
            continue
        risk_amt = equity * risk_pct
        desired_notional = risk_amt / tr.stop_dist
        cap_notional = equity * max_lev
        if desired_notional > cap_notional:
            notional = cap_notional
            n_capped_5x += 1
        else:
            notional = desired_notional
        pnl = notional * tr.net_pct_fund
        active.append((tr.exit_ts, pnl))
        taken_pnls.append(pnl / equity if equity > 0 else 0.0)
        n_taken += 1

    close_up_to(10**18)

    # Trade-level annualized Sharpe proxy using realized trade return stream
    total_ret = (equity - 1.0) * 100.0
    gp = sum(x for x in taken_pnls if x > 0)
    gl = -sum(x for x in taken_pnls if x < 0)
    pf = gp / gl if gl > 0 else (99.0 if gp > 0 else 0.0)
    wr = sum(1 for x in taken_pnls if x > 0) / len(taken_pnls) * 100.0 if taken_pnls else 0.0

    # Daily equity returns Sharpe (fill forward across observed trading span)
    sharpe = 0.0
    if len(daily_eq) >= 2:
        days = sorted(daily_eq)
        d_start, d_end = days[0], days[-1]
        cur_eq = 1.0
        rets = []
        prev_eq = 1.0
        for d in range(d_start, d_end + 1):
            if d in daily_eq:
                cur_eq = daily_eq[d]
            rets.append((cur_eq - prev_eq) / prev_eq if prev_eq > 0 else 0.0)
            prev_eq = cur_eq
        if len(rets) > 1:
            mean_r = sum(rets) / len(rets)
            var_r = sum((r - mean_r) ** 2 for r in rets) / (len(rets) - 1)
            sd_r = math.sqrt(var_r)
            if sd_r > 0:
                sharpe = (mean_r / sd_r) * math.sqrt(365.0)

    return {
        "n_signals": len(ordered),
        "n_taken": n_taken,
        "n_skipped_conc": n_skipped_conc,
        "n_capped_5x": n_capped_5x,
        "total_return_pct": round(total_ret, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "sharpe": round(sharpe, 2),
        "pf": round(pf, 3),
        "win_rate_pct": round(wr, 2),
    }


def calc_portfolio_splits(trades: List[Trade]):
    return {
        "full": simulate_portfolio(trades),
        "is_2024_2025": simulate_portfolio([t for t in trades if t.year in (2024, 2025)]),
        "oos_2026": simulate_portfolio([t for t in trades if t.year == 2026]),
    }


def fmt_sig(s: dict) -> str:
    if s["n"] == 0:
        return "— (n=0)"
    return f"{s['exp_net_r']:+.3f}R ({s['win_rate_net_pct']:.1f}%, n={s['n']})"


def fmt_port(p: dict) -> str:
    if p["n_taken"] == 0:
        return "— (n=0)"
    return f"{p['total_return_pct']:+.1f}% / DD {p['max_dd_pct']:.1f}% / SR {p['sharpe']:.2f} (n={p['n_taken']})"


def main():
    print("Loading Bybit BTCUSDT perp 15m & resampling UTC 15m/1H/4H/1D...")
    bars = load_and_resample(MKT_PATH)
    k_map = {"15m": 4, "1H": 3, "4H": 2, "1D": 2}
    swings = {tf: precompute_swings(bars[tf][2], bars[tf][3], k_map[tf]) for tf in TIMEFRAMES}

    # Load macro bias (f8_plan + grok_patch)
    macro_by_cid = {}
    macro_rows_fg = []
    with open(MACRO_FINAL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            macro_by_cid[r["chrono_id"]] = r
            if r["bias_source"] in ("f8_plan", "grok_patch"):
                p_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
                macro_rows_fg.append((p_ms, r["macro_bias"], r["chrono_id"], r["bias_source"]))
    macro_rows_fg.sort(key=lambda x: x[0])
    macro_timeline = ([x[0] for x in macro_rows_fg], [x[1] for x in macro_rows_fg])

    # Load grade lookup from mapped CSV (for consistent A/B1/B2 benchmark matching prior phases)
    grade_by_pid = {}
    with open(PLANS_CSV_PATH, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            grade_by_pid[r["plan_id"]] = r["grade"]

    # Load cleaned plans (F1 & F4, rep_clean=True, not is_tp_only, not retrospective, grade A/B1/B2, trigger.level present)
    cand_plans = []
    with open(PLANS_CLEANED_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            p = json.loads(line)
            fam_c = p.get("family_clean")
            if fam_c not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
                continue
            if p.get("retrospective", False) or p.get("is_tp_only", False) or not p.get("rep_clean", True):
                continue
            grade = grade_by_pid.get(p["plan_id"], "")
            if grade not in ("A", "B1", "B2"):
                continue
            trig = p.get("trigger") or {}
            lvl = trig.get("level")
            if lvl is None:
                continue
            lvl = float(lvl)
            pub_ms = int(dt.datetime.fromisoformat(p["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
            ls = p.get("level_selection") or {}
            stf = norm_struct_tf(ls.get("structure_timeframe", ""))
            fam = "F1" if fam_c == "F1_sweep_reclaim_long" else "F4"
            direction = "long" if fam == "F1" else "short"
            m_info = macro_by_cid.get(p["chrono_id"])
            m_src = m_info["bias_source"] if m_info else "none"
            m_bias = m_info["macro_bias"] if m_info else "none"
            d6_ok = compute_d6_ok(lvl, bars["1H"], swings["1H"], pub_ms, is_low=(fam == "F1"), k=3, lb_days=30, bounce_hours=24)

            cand_plans.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "pub_ms": pub_ms,
                "fam": fam,
                "direction": direction,
                "playbook_type": p.get("playbook_type", ""),
                "struct_tf": stf,
                "lvl": lvl,
                "m_src": m_src,
                "m_bias": m_bias,
                "d6_ok": d6_ok,
            })

    print(
        f"Loaded {len(macro_rows_fg)} f8_plan+grok_patch videos | "
        f"{len(cand_plans)} cleaned F1/F4 A/B1/B2 candidate plans "
        f"(D6 pass: {sum(1 for x in cand_plans if x['d6_ok'])})"
    )

    def run_plan_subset(tf_name: str, subset: List[dict], partial: bool) -> List[Trade]:
        out: List[Trade] = []
        bt = bars[tf_name]
        for pl in subset:
            idx = bisect.bisect_right(bt[0], pl["pub_ms"])
            tr = sim_sweep_at(bt, idx, pl["lvl"], pl["direction"], pl["fam"], partial)
            if tr is not None:
                out.append(tr)
        out.sort(key=lambda x: x.entry_ts)
        return out

    # Pre-filter subsets for L3_grok_enriched and Mode C
    sub_l3_grok = [
        p for p in cand_plans
        if p["m_src"] in ("f8_plan", "grok_patch") and p["m_bias"] == p["direction"]
    ]
    sub_mode_c_nod6 = [
        p for p in sub_l3_grok
        if not (p["fam"] == "F4" and p["playbook_type"] == "sweep_reject_prior_high")
        and p["struct_tf"] not in ("1W", "15m")
    ]
    sub_mode_c_d6 = [p for p in sub_mode_c_nod6 if p["d6_ok"]]

    print(
        f"Subsets -> L3_grok_enriched: {len(sub_l3_grok)} plans | "
        f"ModeC_noD6: {len(sub_mode_c_nod6)} plans | "
        f"ModeC_D6: {len(sub_mode_c_d6)} plans"
    )

    strategy_order = [
        ("L0_72h", "纯机械基准：72h前低/前高扫损收回/受阻 (固定2R)"),
        ("L3_grok_enriched", "全跟参考线：清洗后F1/F4 + f8_plan+grok_patch 偏向 (固定2R)"),
        ("ModeA_h4mid_fix2R", "模式A：4H摆动中枢+跳过14D中段+D6自动选位 (固定2R)"),
        ("ModeA_h4mid_part", "模式A：4H摆动中枢+跳过14D中段+D6自动选位 (1R平半+BE+2.5R)"),
        ("ModeA_d1h4_fix2R", "模式A：1D&4H同向+跳过14D中段+D6自动选位 (固定2R)"),
        ("ModeA_d1h4_part", "模式A：1D&4H同向+跳过14D中段+D6自动选位 (1R平半+BE+2.5R)"),
        ("ModeB_d6_fix2R", "模式B：f8_plan+grok_patch判向(72h)+D6自动选位 (固定2R)"),
        ("ModeB_d6_part", "模式B：f8_plan+grok_patch判向(72h)+D6自动选位 (1R平半+BE+2.5R)"),
        ("ModeC_noD6_fix2R", "模式C：博主计划+剔除单点扫高&1W/15m+顺偏向 (无D6, 固定2R)"),
        ("ModeC_noD6_part", "模式C：博主计划+剔除单点扫高&1W/15m+顺偏向 (无D6, 1R平半+BE+2.5R)"),
        ("ModeC_D6_fix2R", "模式C：博主计划+剔除单点扫高&1W/15m+顺偏向+D6四条件 (固定2R)"),
        ("ModeC_D6_part", "模式C：博主计划+剔除单点扫高&1W/15m+顺偏向+D6四条件 (1R平半+BE+2.5R)"),
    ]

    results = {
        "meta": {
            "generated_date": "2026-12-24",
            "market_data": "market/bybit_BTCUSDT_perp_15m.csv",
            "plans_cleaned": "reports/profile/2026-12-24_trade_plans_cleaned_v1.jsonl",
            "macro_final": "reports/profile/2026-12-24_video_macro_bias_762_final.jsonl",
            "cost_model": {
                "maker_fee_pct": MAKER_COST * 100,
                "taker_fee_plus_slippage_pct": TAKER_COST * 100,
                "funding_rate_8h_pct": FUNDING_RATE_8H * 100,
                "funding_sign": "long_pays_short_receives",
                "stop_buffer_pct": BUF_PCT * 100,
                "same_bar_conflict": "SL_first",
            },
            "portfolio_params": {
                "risk_per_trade_pct": 1.0,
                "max_concurrent": 2,
                "max_leverage": 5.0,
            },
            "counts": {
                "f8_plus_grok_videos": len(macro_rows_fg),
                "f8_plus_grok_long": sum(1 for x in macro_rows_fg if x[1] == "long"),
                "f8_plus_grok_short": sum(1 for x in macro_rows_fg if x[1] == "short"),
                "f8_plus_grok_both": sum(1 for x in macro_rows_fg if x[1] == "both"),
                "f8_plus_grok_neutral": sum(1 for x in macro_rows_fg if x[1] == "neutral"),
                "cand_f1_f4_cleaned_ab": len(cand_plans),
                "l3_grok_enriched_plans": len(sub_l3_grok),
                "mode_c_nod6_plans": len(sub_mode_c_nod6),
                "mode_c_d6_plans": len(sub_mode_c_d6),
            },
        },
        "strategies": {},
    }

    for key, desc in strategy_order:
        results["strategies"][key] = {"desc": desc, "timeframes": {}}

    for tf in TIMEFRAMES:
        print(f"Running timeframe {tf}...")
        bt = bars[tf]
        lb_72h = bt[6]
        tf_runs = {
            "L0_72h": run_l0_mechanical(bt, lb_72h),
            "L3_grok_enriched": run_plan_subset(tf, sub_l3_grok, partial=False),
            "ModeA_h4mid_fix2R": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "h4_mid", macro_timeline, partial=False),
            "ModeA_h4mid_part": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "h4_mid", macro_timeline, partial=True),
            "ModeA_d1h4_fix2R": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "d1_h4_agree", macro_timeline, partial=False),
            "ModeA_d1h4_part": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "d1_h4_agree", macro_timeline, partial=True),
            "ModeB_d6_fix2R": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "human_macro", macro_timeline, partial=False),
            "ModeB_d6_part": run_d6_scanner(bt, tf, swings[tf], bars["1H"], bars["4H"], swings["4H"], bars["1D"], swings["1D"], "human_macro", macro_timeline, partial=True),
            "ModeC_noD6_fix2R": run_plan_subset(tf, sub_mode_c_nod6, partial=False),
            "ModeC_noD6_part": run_plan_subset(tf, sub_mode_c_nod6, partial=True),
            "ModeC_D6_fix2R": run_plan_subset(tf, sub_mode_c_d6, partial=False),
            "ModeC_D6_part": run_plan_subset(tf, sub_mode_c_d6, partial=True),
        }
        for key, _ in strategy_order:
            trs = tf_runs[key]
            results["strategies"][key]["timeframes"][tf] = {
                "signal": calc_signal_stats(trs),
                "portfolio": calc_portfolio_splits(trs),
            }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"Saved JSON -> {OUT_JSON}")

    # Console summary table for 15m and 1H
    for tf in ("15m", "1H", "4H", "1D"):
        print(f"\n=== {tf} (net after 0.01%/8h funding) ===")
        for key, _ in strategy_order:
            s = results["strategies"][key]["timeframes"][tf]["signal"]
            p = results["strategies"][key]["timeframes"][tf]["portfolio"]["full"]
            print(
                f"  {key:18s} | Full: {fmt_sig(s['full']):26s} | IS: {fmt_sig(s['is_2024_2025']):24s} "
                f"| OOS: {fmt_sig(s['oos_2026']):24s} | Port: {fmt_port(p)}"
            )


if __name__ == "__main__":
    main()
