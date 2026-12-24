#!/usr/bin/env python3
"""
F7 native dynamic exit, F10 two-stage path audit, and Stop-and-Reverse mining.

Outputs:
  - reports/experiments/2026-12-24_f7_f10_sar_mining.json
  - reports/experiments/2026-12-24_f7_f10_and_sar_mining.md

Hard constraints:
  - Paths derived from repo root via os.path.dirname(os.path.abspath(__file__)).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead on Bybit BTCUSDT perp 15m -> UTC 15m/1H/4H/1D.
  - Same-bar SL/TP conflict resolved as SL first.
  - Bybit VIP0 Maker 0.02%, Taker 0.055% + slippage 0.03%, funding 0.01%/8h.
  - Strict IS (2024-2025) vs OOS (2026).
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
import math
import os
import random
import statistics
from collections import Counter, defaultdict

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(_SCRIPT_DIR, os.pardir, os.pardir))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
CLEANED_JSONL = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_trade_plans_cleaned_v1.jsonl")
MACRO_FINAL_JSONL = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_video_macro_bias_762_final.jsonl")
OUT_JSON = os.path.join(REPO_ROOT, "reports", "experiments", "2026-12-24_f7_f10_sar_mining.json")
OUT_MD = os.path.join(REPO_ROOT, "reports", "experiments", "2026-12-24_f7_f10_and_sar_mining.md")

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001
BUF_PCT = 0.003
TP_R = 2.0

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 23, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)

TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H": {"trig_bars": 168, "hold_bars": 72, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
    "4H": {"trig_bars": 42, "hold_bars": 18, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
}
TFS = ("15m", "1H", "4H")

SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {
    "break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail",
    "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim",
}

N_PERM = 2000
SEED = 42
MIN_N_NOTE = 20

FAM_CN = {
    "F1": "F1（跌破收回做多）",
    "F2": "F2（回踩支撑做多）",
    "F3": "F3（重新站回关键位做多）",
    "F4": "F4（阻力受阻做空）",
    "F5": "F5（盘整区高抛低吸）",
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
    lo_i, lo_v, hi_i, hi_v = [], [], [], []
    for i in range(k, n - k):
        lv = l[i]
        if all(lv <= l[j] for j in range(i - k, i + k + 1) if j != i):
            lo_i.append(i)
            lo_v.append(lv)
        hv = h[i]
        if all(hv >= h[j] for j in range(i - k, i + k + 1) if j != i):
            hi_i.append(i)
            hi_v.append(hv)
    return lo_i, lo_v, hi_i, hi_v


def precompute_body_median20(o, c):
    n = len(c)
    bodies = [abs(c[i] - o[i]) for i in range(n)]
    med = [None] * n
    for i in range(20, n):
        med[i] = statistics.median(bodies[i - 20:i])
    return bodies, med


def load_macro():
    out = {}
    with open(MACRO_FINAL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            out[r["chrono_id"]] = r
    return out


def infer_grade(lvl, tk, stop, target):
    if lvl is None or tk == "scenario":
        return "C"
    if stop is not None and target is not None:
        return "A"
    if stop is not None or target is not None:
        return "B1"
    return "B2"


def load_cleaned_plans(macro):
    plans = []
    f10 = []
    f7_engulf = []
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            fam = p.get("family_clean") or p.get("playbook_family") or ""
            retro = bool(p.get("retrospective", False))
            if fam == "F10_post_sweep_followthrough" and not retro:
                f10.append(p)
            if (
                fam == "F7_exit_target_management"
                and (p.get("playbook_type") == "exit_on_engulf_of_strength_candle")
                and not retro
            ):
                f7_engulf.append(p)

            if p.get("is_tp_only", False) or not p.get("rep_clean", True) or retro:
                continue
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
            stop = parse_float(he.get("stop_price"))
            target = parse_float(he.get("target_price"))
            grade = infer_grade(lvl, tk, stop, target)
            if grade not in ("A", "B1", "B2") or lvl is None or lvl <= 0:
                continue
            cid = p["chrono_id"]
            mf = macro.get(cid) or {}
            plans.append({
                "plan_id": p["plan_id"],
                "chrono_id": cid,
                "pub_ms": parse_iso_ms(p["published_at_utc"]),
                "family": fam,
                "direction": d,
                "grade": grade,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": stop,
                "macro_bias": mf.get("macro_bias", "neutral"),
            })
    return plans, f10, f7_engulf


def find_trigger(cand, mkt, tf_name):
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    n = len(ts)
    idx0 = bisect.bisect_right(ts, cand["pub_ms"])
    if idx0 >= n - 2:
        return None
    end_i = min(n - 2, idx0 + cfg["trig_bars"])
    lvl = cand["level"]
    tk = cand["trigger_kind"]
    d = cand["direction"]
    fam = cand["family"]
    max_dip = cfg["max_dip"]

    is_sweep_l = (fam == "F1_sweep_reclaim_long") or (d == "long" and tk in SWEEP_LONG_KINDS)
    is_sweep_s = (fam == "F4_resistance_short") or (d == "short" and tk in SWEEP_SHORT_KINDS)
    is_break_l = (d == "long" and tk in BREAK_LONG_KINDS)
    is_break_s = (d == "short" and tk in BREAK_SHORT_KINDS)

    if is_sweep_l:
        swept = False
        sweep_low = None
        sweep_bars = 0
        for i in range(idx0, end_i):
            if l[i] < lvl and c[i] >= lvl:
                if o[i] >= lvl * (1.0 - max_dip * 0.5) and l[i] >= lvl * (1.0 - max_dip):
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

    if is_sweep_s:
        swept = False
        sweep_high = None
        sweep_bars = 0
        for i in range(idx0, end_i):
            if h[i] > lvl and c[i] <= lvl:
                if o[i] <= lvl * (1.0 + max_dip * 0.5) and h[i] <= lvl * (1.0 + max_dip):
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

    if is_break_l:
        for i in range(max(idx0, 1), end_i):
            if c[i - 1] < lvl and c[i] >= lvl:
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": l[i]}
        return None
    if is_break_s:
        for i in range(max(idx0, 1), end_i):
            if c[i - 1] > lvl and c[i] <= lvl:
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": h[i]}
        return None
    if d == "long":
        for i in range(idx0, end_i):
            if l[i] <= lvl <= h[i]:
                return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i]}
    else:
        for i in range(idx0, end_i):
            if l[i] <= lvl <= h[i]:
                return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": h[i]}
    return None


def build_stops(entry, sweep_ext, direction, tf_name, orig_stop=None):
    cfg = TF_DEFAULTS[tf_name]
    use_orig = False
    if orig_stop is not None:
        if direction == "long" and orig_stop < entry * 0.997:
            base_stop = orig_stop
            use_orig = True
        elif direction == "short" and orig_stop > entry * 1.003:
            base_stop = orig_stop
            use_orig = True
    if not use_orig:
        raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
        if raw_dist < cfg["min_sl"] or raw_dist > cfg["max_sl"]:
            raw_dist = cfg["def_sl"]
        base_stop = entry * (1.0 - raw_dist) if direction == "long" else entry * (1.0 + raw_dist)
    sl = base_stop - entry * BUF_PCT if direction == "long" else base_stop + entry * BUF_PCT
    risk = abs(entry - sl)
    if risk <= 0 or entry <= 0:
        return None
    risk_pct = risk / entry
    if risk_pct <= 0.001:
        return None
    return sl, risk, risk_pct


def is_strength_candle(i, direction, mkt, bodies, med20):
    o, h, l, c = mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    rng = h[i] - l[i]
    if rng <= 0:
        return False
    body = bodies[i]
    if body / rng < 0.60:
        return False
    med = med20[i]
    if med is None or med <= 0 or body < 1.5 * med:
        return False
    if direction == "long":
        return c[i] > o[i]
    return c[i] < o[i]


def is_reverse_engulf(j, strength_open, direction, mkt):
    o, c = mkt["o"], mkt["c"]
    if direction == "long":
        return c[j] < o[j] and c[j] < strength_open
    return c[j] > o[j] and c[j] > strength_open


def settle_trade(mkt, entry_idx, entry, sweep_ext, direction, tf_name,
                 exit_mode="fixed_2R", is_limit=False, orig_stop=None,
                 bodies=None, med20=None, trade_id="", meta=None):
    built = build_stops(entry, sweep_ext, direction, tf_name, orig_stop)
    if built is None:
        return None
    sl, risk, risk_pct = built
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c = mkt["ts"], mkt["h"], mkt["l"], mkt["c"]
    n = len(ts)
    if entry_idx >= n - 2:
        return None

    partial = exit_mode == "partial_1R_BE_2.5R"
    use_f7 = exit_mode == "f7_engulf"
    tp_r = 2.5 if partial else TP_R
    if direction == "long":
        tp1 = entry + 1.0 * risk
        tp = entry + tp_r * risk
    else:
        tp1 = entry - 1.0 * risk
        tp = entry - tp_r * risk

    hold_end = min(n - 1, entry_idx + cfg["hold_bars"])
    entry_ms = ts[entry_idx]
    ent_cost = MAKER_FEE if is_limit else TAKER_COST
    step = mkt["step_ms"]

    cur_sl = sl
    partial_hit = False
    partial_ms = None
    pending_open = None
    pending_until = -1
    exit_idx = hold_end
    reason = "time"
    leg1_gross = leg2_gross = 0.0
    leg1_cost = leg2_cost = 0.0
    same_bar_conflict = False
    f7_fired = False

    for j in range(entry_idx + 1, hold_end + 1):
        hi, lo, cl = h[j], l[j], c[j]
        if direction == "long":
            hit_sl = lo <= cur_sl
            hit_tp1 = partial and (not partial_hit) and hi >= tp1
            hit_tp = hi >= tp
        else:
            hit_sl = hi >= cur_sl
            hit_tp1 = partial and (not partial_hit) and lo <= tp1
            hit_tp = lo <= tp

        if hit_sl and (hit_tp or hit_tp1):
            same_bar_conflict = True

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
                reason = "stop_loss"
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
                if not partial_hit:
                    # 2.5R implies 1R already printed on this bar; treat as both filled, SL checked first above
                    partial_hit = True
                    partial_ms = ts[j] + step
                    leg1_gross = ((tp1 - entry) / entry) if direction == "long" else ((entry - tp1) / entry)
                    leg1_cost = MAKER_FEE
                leg2_gross = g
                leg2_cost = MAKER_FEE
                reason = "tp1_tp2"
            else:
                leg1_gross = leg2_gross = g
                leg1_cost = leg2_cost = MAKER_FEE
                reason = "take_profit"
            break

        if use_f7 and bodies is not None:
            if pending_open is not None and j <= pending_until:
                if is_reverse_engulf(j, pending_open, direction, mkt):
                    exit_idx = j
                    g = ((cl - entry) / entry) if direction == "long" else ((entry - cl) / entry)
                    if partial_hit:
                        leg2_gross = g
                        leg2_cost = TAKER_COST
                    else:
                        leg1_gross = leg2_gross = g
                        leg1_cost = leg2_cost = TAKER_COST
                    reason = "f7_engulf"
                    f7_fired = True
                    break
            if is_strength_candle(j, direction, mkt, bodies, med20):
                pending_open = mkt["o"][j]
                pending_until = j + 3
            elif pending_open is not None and j > pending_until:
                pending_open = None
    else:
        g_end = ((c[hold_end] - entry) / entry) if direction == "long" else ((entry - c[hold_end]) / entry)
        if partial and partial_hit:
            leg2_gross = g_end
            leg2_cost = TAKER_COST
            reason = "tp1_time"
        else:
            leg1_gross = leg2_gross = g_end
            leg1_cost = leg2_cost = TAKER_COST
            reason = "time"

    exit_ms = ts[exit_idx] + step
    if partial:
        gross_pct = 0.5 * leg1_gross + 0.5 * leg2_gross
        exit_cost = 0.5 * leg1_cost + 0.5 * leg2_cost
    else:
        gross_pct = leg1_gross
        exit_cost = leg1_cost
    net_pct_no_fund = gross_pct - ent_cost - exit_cost
    if partial and partial_hit and partial_ms is not None:
        eff_settle = 0.5 * count_funding_settlements(entry_ms, partial_ms) + 0.5 * count_funding_settlements(entry_ms, exit_ms)
    else:
        eff_settle = float(count_funding_settlements(entry_ms, exit_ms))
    sign = 1.0 if direction == "long" else -1.0
    funding_pct = sign * eff_settle * FUNDING_BASE
    net_pct = net_pct_no_fund - funding_pct
    net_r = net_pct / risk_pct

    tr = {
        "trade_id": trade_id,
        "tf": tf_name,
        "direction": direction,
        "entry_idx": entry_idx,
        "exit_idx": exit_idx,
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "entry": entry,
        "sl": sl,
        "tp": tp,
        "sweep_ext": sweep_ext,
        "risk": risk,
        "risk_pct": risk_pct,
        "outcome": reason,
        "net_r": net_r,
        "gross_r": gross_pct / risk_pct,
        "is_oos": entry_ms >= OOS_START_MS,
        "same_bar_conflict": same_bar_conflict,
        "f7_fired": f7_fired,
        "is_limit": is_limit,
        "orig_stop": orig_stop,
    }
    if meta:
        tr.update(meta)
    return tr


def settle_sar_leg(mkt, sl_idx, sar_entry, direction, tf_name, sl_price, tp_r, trade_id=""):
    """Reverse leg starts on the bar AFTER the original stop bar. Full taker+slip+funding."""
    ts, h, l, c = mkt["ts"], mkt["h"], mkt["l"], mkt["c"]
    n = len(ts)
    entry_idx = sl_idx  # monitoring from next bar
    if entry_idx >= n - 2:
        return None
    risk = abs(sar_entry - sl_price)
    if risk <= 0 or sar_entry <= 0:
        return None
    risk_pct = risk / sar_entry
    if risk_pct <= 0.001:
        return None
    if direction == "long":
        if sl_price >= sar_entry:
            return None
        tp = sar_entry + tp_r * risk
    else:
        if sl_price <= sar_entry:
            return None
        tp = sar_entry - tp_r * risk

    cfg = TF_DEFAULTS[tf_name]
    hold_end = min(n - 1, entry_idx + cfg["hold_bars"])
    entry_ms = ts[sl_idx] + mkt["step_ms"]
    exit_idx = hold_end
    reason = "time"
    exit_price = c[hold_end]
    tp_hit = False
    for j in range(entry_idx + 1, hold_end + 1):
        hit_sl = (l[j] <= sl_price) if direction == "long" else (h[j] >= sl_price)
        hit_tp = (h[j] >= tp) if direction == "long" else (l[j] <= tp)
        if hit_sl:
            exit_idx = j
            exit_price = sl_price
            reason = "stop_loss"
            break
        if hit_tp:
            exit_idx = j
            exit_price = tp
            reason = "take_profit"
            tp_hit = True
            break

    gross_ret = (exit_price - sar_entry) / sar_entry if direction == "long" else (sar_entry - exit_price) / sar_entry
    fee_exit = MAKER_FEE if tp_hit else TAKER_COST
    fee_ret = TAKER_COST + fee_exit
    exit_ms = ts[exit_idx] + mkt["step_ms"]
    n_fund = count_funding_settlements(entry_ms, exit_ms)
    fund_ret = n_fund * FUNDING_BASE if direction == "long" else -n_fund * FUNDING_BASE
    net_ret = gross_ret - fee_ret - fund_ret
    net_r = net_ret / risk_pct
    return {
        "trade_id": trade_id,
        "tf": tf_name,
        "direction": direction,
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "entry": sar_entry,
        "sl": sl_price,
        "tp": tp,
        "risk_pct": risk_pct,
        "outcome": reason,
        "net_r": net_r,
        "is_oos": entry_ms >= OOS_START_MS,
    }


def opposite_side_stop(orig_tr, sar_dir):
    """Stop at the opposite side of the original sweep/risk range: original entry."""
    opp = orig_tr["entry"]
    sar_entry = orig_tr["sl"]
    if sar_dir == "short" and opp > sar_entry:
        return opp
    if sar_dir == "long" and opp < sar_entry:
        return opp
    return None


def equidistant_stop(orig_tr, sar_dir):
    dist = orig_tr["risk"]
    sar_entry = orig_tr["sl"]
    if sar_dir == "short":
        return sar_entry + dist
    return sar_entry - dist


def apply_sar(orig_trades, mkt, tf_name, sl_mode, tp_r):
    sar_trades = []
    combined = []
    n_sl = 0
    n_sar = 0
    for tr in orig_trades:
        row = dict(tr)
        row["sar_net_r"] = 0.0
        row["combined_net_r"] = tr["net_r"]
        row["sar_fired"] = False
        if tr["outcome"] == "stop_loss":
            n_sl += 1
            sar_dir = "short" if tr["direction"] == "long" else "long"
            if sl_mode == "opposite":
                slp = opposite_side_stop(tr, sar_dir)
            else:
                slp = equidistant_stop(tr, sar_dir)
            if slp is not None:
                sar = settle_sar_leg(
                    mkt, tr["exit_idx"], tr["sl"], sar_dir, tf_name, slp, tp_r,
                    trade_id=tr.get("trade_id", "") + "_SAR",
                )
                if sar:
                    n_sar += 1
                    sar["parent_id"] = tr.get("trade_id")
                    sar["parent_family"] = tr.get("family")
                    sar_trades.append(sar)
                    row["sar_net_r"] = sar["net_r"]
                    row["combined_net_r"] = tr["net_r"] + sar["net_r"]
                    row["sar_fired"] = True
                    row["sar_outcome"] = sar["outcome"]
        combined.append(row)
    return {
        "n_orig": len(orig_trades),
        "n_stop": n_sl,
        "n_sar": n_sar,
        "sar_trades": sar_trades,
        "combined": combined,
    }


def basic_stats_from_rs(rs):
    n = len(rs)
    if n == 0:
        return {"n": 0, "wr": 0.0, "exp_net_r": 0.0, "total_net_r": 0.0, "pf": 0.0, "insufficient": True}
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    gl = abs(sum(losses))
    pf = (sum(wins) / gl) if gl > 0 else (99.0 if wins else 0.0)
    return {
        "n": n,
        "wr": round(len(wins) / n * 100.0, 1),
        "exp_net_r": round(statistics.mean(rs), 3),
        "total_net_r": round(sum(rs), 2),
        "pf": round(pf, 3),
        "insufficient": n < MIN_N_NOTE,
    }


def split_stats_rs(items, key="net_r"):
    all_rs = [t[key] for t in items]
    is_rs = [t[key] for t in items if not t["is_oos"]]
    oos_rs = [t[key] for t in items if t["is_oos"]]
    return {
        "all": basic_stats_from_rs(all_rs),
        "IS": basic_stats_from_rs(is_rs),
        "OOS": basic_stats_from_rs(oos_rs),
    }


def paired_perm_p(diffs, rng, n_perm=N_PERM):
    n = len(diffs)
    if n < 3:
        return None
    obs = abs(sum(diffs) / n)
    ext = 0
    for _ in range(n_perm):
        s = 0.0
        for d in diffs:
            s += d if rng.random() < 0.5 else -d
        if abs(s / n) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


def paired_compare(base_trades, alt_trades, rng, alt_key="net_r", base_key="net_r"):
    by_id = {t["trade_id"]: t for t in base_trades}
    diffs_all, diffs_is, diffs_oos = [], [], []
    for a in alt_trades:
        b = by_id.get(a["trade_id"])
        if b is None:
            continue
        d = a[alt_key] - b[base_key]
        diffs_all.append(d)
        if a["is_oos"]:
            diffs_oos.append(d)
        else:
            diffs_is.append(d)
    return {
        "n_paired": len(diffs_all),
        "mean_diff_all": round(statistics.mean(diffs_all), 3) if diffs_all else None,
        "mean_diff_IS": round(statistics.mean(diffs_is), 3) if diffs_is else None,
        "mean_diff_OOS": round(statistics.mean(diffs_oos), 3) if diffs_oos else None,
        "p_all": paired_perm_p(diffs_all, rng),
        "p_IS": paired_perm_p(diffs_is, rng),
        "p_OOS": paired_perm_p(diffs_oos, rng),
    }


def collect_creator_signals(plans, mkt, tf_name, family_filter, l3_only):
    sigs = []
    for p in plans:
        if p["family"] not in family_filter:
            continue
        if l3_only:
            mb = p["macro_bias"]
            if not ((mb == p["direction"]) or (mb == "both")):
                continue
        hit = find_trigger(p, mkt, tf_name)
        if not hit:
            continue
        sigs.append({
            "trade_id": f"{tf_name}_{p['plan_id']}",
            "entry_idx": hit["idx"],
            "entry": hit["entry"],
            "sweep_ext": hit["sweep_ext"],
            "direction": p["direction"],
            "is_limit": hit["is_limit"],
            "orig_stop": p["orig_stop"],
            "family": p["family"],
            "plan_id": p["plan_id"],
        })
    return sigs


def collect_l0_signals(mkt, tf_name):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    lb_bars = max(1, int(round(72 * 3_600_000 / step)))
    n = len(ts)
    cooldown = max(1, cfg["hold_bars"] // 4)
    sigs = []
    for direction in ("long", "short"):
        last_entry = -999999
        for i in range(lb_bars, n - 2):
            t = ts[i]
            if t < START_MS or t > END_MS or i <= last_entry + cooldown:
                continue
            if direction == "long":
                lvl_l = min(l[i - lb_bars:i])
                if l[i] < lvl_l and c[i] >= lvl_l and l[i] >= lvl_l * (1.0 - cfg["max_dip"]):
                    sigs.append({
                        "trade_id": f"L0_72h_{tf_name}_L_{i}",
                        "entry_idx": i, "entry": c[i], "sweep_ext": l[i],
                        "direction": "long", "is_limit": False, "orig_stop": None,
                        "family": "L0_72h",
                    })
                    last_entry = i
            else:
                lvl_s = max(h[i - lb_bars:i])
                if h[i] > lvl_s and c[i] <= lvl_s and h[i] <= lvl_s * (1.0 + cfg["max_dip"]):
                    sigs.append({
                        "trade_id": f"L0_72h_{tf_name}_S_{i}",
                        "entry_idx": i, "entry": c[i], "sweep_ext": h[i],
                        "direction": "short", "is_limit": False, "orig_stop": None,
                        "family": "L0_72h",
                    })
                    last_entry = i
    return sigs


def collect_algo_signals(mkt, tf_name, mode, swings_tf):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    n = len(ts)
    k = cfg["k"]
    lb_14d = int(14 * 86_400_000 // step)
    lb_7d = int(7 * 86_400_000 // step)
    lb_30d = int(30 * 86_400_000 // step)
    bars_72h = max(1, int(72 * 3_600_000 // step))
    bars_48h = max(1, int(48 * 3_600_000 // step))
    cooldown = max(1, cfg["hold_bars"] // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step))
    lo_i, lo_v, hi_i, hi_v = swings_tf
    use_d6 = mode == "D6"
    use_d4 = mode == "D4"
    lb_cluster = lb_30d if use_d6 else lb_14d
    start_i = max(lb_30d, lb_cluster + k + 1)

    def run_dir(direction):
        is_low = direction == "long"
        s_idx = lo_i if is_low else hi_i
        s_val = lo_v if is_low else hi_v
        active_levels = []
        last_entry = -999999
        sigs = []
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
            for lvl in active_levels:
                if is_low:
                    if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                        sigs.append({
                            "trade_id": f"{mode}_{tf_name}_L_{i}",
                            "entry_idx": i, "entry": c[i], "sweep_ext": l[i],
                            "direction": "long", "is_limit": False, "orig_stop": None,
                            "family": mode,
                        })
                        last_entry = i
                        break
                else:
                    if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                        sigs.append({
                            "trade_id": f"{mode}_{tf_name}_S_{i}",
                            "entry_idx": i, "entry": c[i], "sweep_ext": h[i],
                            "direction": "short", "is_limit": False, "orig_stop": None,
                            "family": mode,
                        })
                        last_entry = i
                        break
        return sigs

    return run_dir("long") + run_dir("short")


def settle_signals(sigs, mkt, tf_name, exit_mode, bodies, med20):
    trades = []
    for s in sigs:
        tr = settle_trade(
            mkt, s["entry_idx"], s["entry"], s["sweep_ext"], s["direction"], tf_name,
            exit_mode=exit_mode, is_limit=s["is_limit"], orig_stop=s.get("orig_stop"),
            bodies=bodies, med20=med20, trade_id=s["trade_id"],
            meta={"family": s.get("family"), "plan_id": s.get("plan_id")},
        )
        if tr:
            trades.append(tr)
    return trades


def f7_block(sigs, mkt, tf_name, bodies, med20, rng):
    t2 = settle_signals(sigs, mkt, tf_name, "fixed_2R", bodies, med20)
    tp = settle_signals(sigs, mkt, tf_name, "partial_1R_BE_2.5R", bodies, med20)
    t7 = settle_signals(sigs, mkt, tf_name, "f7_engulf", bodies, med20)
    n_f7 = sum(1 for t in t7 if t.get("f7_fired"))
    return {
        "n_signals": len(sigs),
        "fixed_2R": split_stats_rs(t2),
        "partial_1R_BE_2.5R": split_stats_rs(tp),
        "f7_engulf": split_stats_rs(t7),
        "f7_fire_count": n_f7,
        "f7_fire_rate": round(n_f7 / len(t7), 4) if t7 else 0.0,
        "f7_vs_2R": paired_compare(t2, t7, rng),
        "partial_vs_2R": paired_compare(t2, tp, rng),
        "outcomes_f7": dict(Counter(t["outcome"] for t in t7)),
        "outcomes_2R": dict(Counter(t["outcome"] for t in t2)),
    }


def sar_block(orig_trades, mkt, tf_name, rng):
    out = {"baseline_2R": split_stats_rs(orig_trades)}
    for sl_mode in ("opposite", "equidistant"):
        for tp_r, tp_name in ((2.0, "2.0R"), (1.5, "1.5R")):
            packed = apply_sar(orig_trades, mkt, tf_name, sl_mode, tp_r)
            sar_stats = split_stats_rs(packed["sar_trades"])
            comb_items = [{"net_r": r["combined_net_r"], "is_oos": r["is_oos"]} for r in packed["combined"]]
            comb_stats = split_stats_rs(comb_items)
            diffs = [r["combined_net_r"] - r["net_r"] for r in packed["combined"]]
            diffs_is = [r["combined_net_r"] - r["net_r"] for r in packed["combined"] if not r["is_oos"]]
            diffs_oos = [r["combined_net_r"] - r["net_r"] for r in packed["combined"] if r["is_oos"]]
            key = f"{sl_mode}_{tp_name}"
            out[key] = {
                "n_stop": packed["n_stop"],
                "n_sar": packed["n_sar"],
                "sar_only": sar_stats,
                "combined": comb_stats,
                "mean_sar_add_all": round(statistics.mean(diffs), 3) if diffs else None,
                "mean_sar_add_IS": round(statistics.mean(diffs_is), 3) if diffs_is else None,
                "mean_sar_add_OOS": round(statistics.mean(diffs_oos), 3) if diffs_oos else None,
                "p_all": paired_perm_p(diffs, rng),
                "p_IS": paired_perm_p(diffs_is, rng),
                "p_OOS": paired_perm_p(diffs_oos, rng),
                "sar_outcomes": dict(Counter(t["outcome"] for t in packed["sar_trades"])),
            }
    return out


def infer_f10_targets(plan, mkt15, mkt1h):
    pub_ms = parse_iso_ms(plan["published_at_utc"])
    spot = parse_float(plan.get("publish_spot"))
    he = plan.get("his_exit") or {}
    ls = plan.get("level_selection") or {}
    trig = plan.get("trigger") or {}
    stated = parse_float(he.get("target_price"))
    lvl = parse_float(trig.get("level"))
    if lvl is None:
        lvl = parse_float(ls.get("price"))
    subtype = plan.get("playbook_type") or ""
    text = " ".join([
        plan.get("premise") or "",
        plan.get("quote") or "",
        he.get("target_text") or "",
        trig.get("text") or "",
        ls.get("structure") or "",
    ])

    ts1h, h1h, l1h = mkt1h["ts"], mkt1h["h"], mkt1h["l"]
    end_i = bisect.bisect_right(ts1h, pub_ms - mkt1h["step_ms"])
    lb = min(end_i, 14 * 24)
    prior_high = max(h1h[end_i - lb:end_i]) if end_i > 0 and lb > 0 else None
    prior_low = min(l1h[end_i - lb:end_i]) if end_i > 0 and lb > 0 else None

    # Stage-1 is the follow-through destination, not the sweep/support trigger.
    # Prefer a stated target on the expected side; do not treat a below-spot
    # trigger/support level as the parallel-high destination.
    stage1 = None
    source = None
    if subtype == "sweep_then_target_parallel_high":
        if stated is not None and spot is not None and stated >= spot * 1.001:
            stage1 = stated
            source = "stated_target"
        elif lvl is not None and spot is not None and lvl >= spot * 1.001:
            stage1 = lvl
            source = "stated_level_above_spot"
        elif prior_high is not None and spot is not None and prior_high > spot:
            stage1 = prior_high
            source = "inferred_14d_prior_high"
    else:
        # test-then-down: first leg is usually an upside test, then a drop.
        # A stated target above spot is the test; a stated target below spot is
        # the later down destination, so stage-1 still uses the upside test.
        if stated is not None and spot is not None and stated >= spot * 1.001:
            stage1 = stated
            source = "stated_target"
        elif lvl is not None and spot is not None and lvl >= spot * 1.001:
            stage1 = lvl
            source = "stated_level_above_spot"
        elif prior_high is not None and spot is not None and prior_high > spot * 1.002:
            stage1 = prior_high
            source = "inferred_14d_prior_high"
        elif stated is not None and spot is not None and stated <= spot * 0.999:
            stage1 = stated
            source = "stated_down_target"
        elif prior_low is not None:
            stage1 = prior_low
            source = "inferred_14d_prior_low"

    down_target = None
    if stated is not None and spot is not None and stated < spot * 0.999:
        down_target = stated
    elif lvl is not None and spot is not None and lvl < spot * 0.999:
        down_target = lvl
    elif prior_low is not None:
        down_target = prior_low

    side = None
    if stage1 is not None and spot is not None:
        if stage1 >= spot * 1.001:
            side = "up"
        elif stage1 <= spot * 0.999:
            side = "down"
        else:
            side = "up" if subtype == "sweep_then_target_parallel_high" else "down"

    return {
        "pub_ms": pub_ms,
        "spot": spot,
        "stage1": stage1,
        "stage1_source": source,
        "stage1_side": side,
        "down_target": down_target,
        "prior_high": prior_high,
        "prior_low": prior_low,
        "subtype": subtype,
        "text": text,
        "stated_target": stated,
        "level": lvl,
    }


def audit_f10_window(mkt15, spec, days):
    ts, h, l, c = mkt15["ts"], mkt15["h"], mkt15["l"], mkt15["c"]
    n = len(ts)
    idx0 = bisect.bisect_right(ts, spec["pub_ms"])
    bars = days * 96
    end_i = min(n - 1, idx0 + bars - 1)
    complete = (idx0 < n) and (ts[min(n - 1, idx0 + bars - 1)] >= spec["pub_ms"] + days * 86_400_000 - 900_000)
    if idx0 >= n or spec["stage1"] is None or spec["spot"] is None or spec["stage1_side"] is None:
        return {
            "complete": complete, "stage1_hit": False, "stage2_hit": False, "full": False,
            "stage1_bar": None, "unquantifiable": True,
        }
    stage1_hit = False
    stage1_j = None
    for j in range(idx0, end_i + 1):
        if spec["stage1_side"] == "up" and h[j] >= spec["stage1"]:
            stage1_hit = True
            stage1_j = j
            break
        if spec["stage1_side"] == "down" and l[j] <= spec["stage1"]:
            stage1_hit = True
            stage1_j = j
            break
    stage2_hit = False
    if stage1_hit and stage1_j is not None:
        spot = spec["spot"]
        target = spec["stage1"]
        if spec["stage1_side"] == "up":
            retrace_lvl = spot + 0.5 * (target - spot)
            for k in range(stage1_j + 1, end_i + 1):
                pulled = (l[k] <= retrace_lvl) or (c[k] < spot)
                dropped = False
                if spec["subtype"] == "sweep_then_test_then_down":
                    dn = spec["down_target"]
                    dropped = (dn is not None and l[k] <= dn) or (l[k] <= spot * 0.985)
                    if pulled and dropped:
                        stage2_hit = True
                        break
                    if dropped and c[k] < spot:
                        stage2_hit = True
                        break
                else:
                    if pulled:
                        stage2_hit = True
                        break
        else:
            # downside stage1: stage2 = bounce back through publish spot (reject of the down move)
            for k in range(stage1_j + 1, end_i + 1):
                if h[k] >= spot or c[k] > spot:
                    stage2_hit = True
                    break
    return {
        "complete": complete,
        "stage1_hit": stage1_hit,
        "stage2_hit": stage2_hit,
        "full": bool(stage1_hit and stage2_hit),
        "stage1_bar": stage1_j,
        "unquantifiable": False,
        "window_high": max(h[idx0:end_i + 1]) if idx0 <= end_i else None,
        "window_low": min(l[idx0:end_i + 1]) if idx0 <= end_i else None,
    }


def rate(num, den):
    if den <= 0:
        return None
    return round(num / den, 4)


def summarize_f10(rows, days_key):
    usable = [r for r in rows if not r[days_key]["unquantifiable"]]
    n = len(usable)
    s1 = sum(1 for r in usable if r[days_key]["stage1_hit"])
    s2 = sum(1 for r in usable if r[days_key]["stage2_hit"])
    full = sum(1 for r in usable if r[days_key]["full"])
    s2_given = sum(1 for r in usable if r[days_key]["stage1_hit"] and r[days_key]["stage2_hit"])
    return {
        "n_total": len(rows),
        "n_quantifiable": n,
        "n_unquantifiable": len(rows) - n,
        "stage1_hits": s1,
        "stage2_hits": s2,
        "full_hits": full,
        "stage1_rate": rate(s1, n),
        "stage2_rate": rate(s2, n),
        "stage2_given_stage1": rate(s2_given, s1),
        "full_rate": rate(full, n),
        "insufficient": n < MIN_N_NOTE,
        "complete_windows": sum(1 for r in rows if r[days_key]["complete"]),
    }


def run_f10_audit(f10_plans, mkt15, mkt1h):
    rows = []
    for p in f10_plans:
        spec = infer_f10_targets(p, mkt15, mkt1h)
        a7 = audit_f10_window(mkt15, spec, 7)
        a14 = audit_f10_window(mkt15, spec, 14)
        year = int(p["published_at_utc"][:4])
        rows.append({
            "plan_id": p["plan_id"],
            "chrono_id": p["chrono_id"],
            "published_at_utc": p["published_at_utc"],
            "year": year,
            "is_oos": year >= 2026,
            "subtype": spec["subtype"],
            "direction": p.get("direction_clean") or p.get("direction"),
            "spot": spec["spot"],
            "stage1": spec["stage1"],
            "stage1_source": spec["stage1_source"],
            "stage1_side": spec["stage1_side"],
            "down_target": spec["down_target"],
            "stated_target": spec["stated_target"],
            "d7": a7,
            "d14": a14,
        })
    by_sub = {}
    for sub in ("sweep_then_target_parallel_high", "sweep_then_test_then_down"):
        sub_rows = [r for r in rows if r["subtype"] == sub]
        by_sub[sub] = {
            "n": len(sub_rows),
            "d7": summarize_f10(sub_rows, "d7"),
            "d14": summarize_f10(sub_rows, "d14"),
            "IS": {
                "d7": summarize_f10([r for r in sub_rows if not r["is_oos"]], "d7"),
                "d14": summarize_f10([r for r in sub_rows if not r["is_oos"]], "d14"),
            },
            "OOS": {
                "d7": summarize_f10([r for r in sub_rows if r["is_oos"]], "d7"),
                "d14": summarize_f10([r for r in sub_rows if r["is_oos"]], "d14"),
            },
        }
    return {
        "n_non_retro": len(rows),
        "subtype_counts": dict(Counter(r["subtype"] for r in rows)),
        "source_counts": dict(Counter(r["stage1_source"] for r in rows)),
        "side_counts": dict(Counter(r["stage1_side"] for r in rows)),
        "all": {
            "d7": summarize_f10(rows, "d7"),
            "d14": summarize_f10(rows, "d14"),
            "IS": {
                "d7": summarize_f10([r for r in rows if not r["is_oos"]], "d7"),
                "d14": summarize_f10([r for r in rows if not r["is_oos"]], "d14"),
            },
            "OOS": {
                "d7": summarize_f10([r for r in rows if r["is_oos"]], "d7"),
                "d14": summarize_f10([r for r in rows if r["is_oos"]], "d14"),
            },
        },
        "by_subtype": by_sub,
        "records": rows,
    }


def fmt_r(x):
    if x is None:
        return "n/a"
    return f"{x:+.3f}R"


def fmt_p(x):
    if x is None:
        return "n/a"
    return f"{x:.4f}"


def fmt_pct(x):
    if x is None:
        return "n/a"
    return f"{x * 100:.1f}%"


def stats_cell(st):
    a = st["all"]
    flag = " †" if a.get("insufficient") else ""
    return (
        f"{a['n']} / {a['wr']}% / {fmt_r(a['exp_net_r'])} / {a['pf']}{flag}；"
        f"IS {fmt_r(st['IS']['exp_net_r'])} (n={st['IS']['n']}) / "
        f"OOS {fmt_r(st['OOS']['exp_net_r'])} (n={st['OOS']['n']})"
    )


def write_markdown(payload):
    lines = []
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines.append("# F7（出场/止盈管理）动态离场、F10（扫低收回后的后续预期）路径审计与止损反手回测")
    lines.append("")
    lines.append(f"- 生成时间（UTC）：`{now}`")
    lines.append("- 行情唯一锁定：`market/bybit_BTCUSDT_perp_15m.csv`，UTC 对齐完整 `15m / 1H / 4H / 1D` K 线")
    lines.append("- 零外源指标；严格因果；同柱 SL/TP 冲突先止损")
    lines.append("- 成本：Bybit VIP0 Maker `0.02%`，Taker `0.055%` + 滑点 `0.03%`，资金费率 `0.01%/8h`（多付空收）")
    lines.append("- 样本切分：**IS** = `2024–2025`；**OOS** = `2026`")
    lines.append("- 置换检验：同一批交易上的配对符号翻转，`N=2000`，种子 `42`")
    lines.append("- 样本量 `n<20` 的格子标注 `†`，结论仅作描述、不作稳健推断")
    lines.append("")
    lines.append("本报告覆盖：")
    lines.append(f"- {FAM_CN['F7']} 原生强势吞没提前离场")
    lines.append(f"- {FAM_CN['F10']} 两段路径兑现率")
    lines.append(f"- 跨家族止损反手：{FAM_CN['F1']} 失败后切换为 {FAM_CN['F6']}；{FAM_CN['F4']} 失败后切换为 {FAM_CN['F9']}")
    lines.append(f"- 博主轨使用 {FAM_CN['F1']} + {FAM_CN['F4']}，以及经 {FAM_CN['F8']} 同向对齐的 `L3_grok_enriched`")
    lines.append("")

    cov = payload["coverage"]
    lines.append("## 0. 样本覆盖")
    lines.append("")
    lines.append(f"- 清洗计划中可执行 A/B 且非回顾：`{cov['exec_plans']}`")
    lines.append(f"- 其中 {FAM_CN['F1']}：`{cov['f1']}`；{FAM_CN['F4']}：`{cov['f4']}`")
    lines.append(f"- 非回顾 {FAM_CN['F10']}：`{cov['f10_nonretro']}`（`sweep_then_target_parallel_high` `{cov['f10_parallel']}` / `sweep_then_test_then_down` `{cov['f10_down']}`）")
    lines.append(f"- 非回顾 {FAM_CN['F7']} 且变体 `exit_on_engulf_of_strength_candle`：`{cov['f7_engulf_quotes']}`（语料条数少，{FAM_CN['F7']} 规则按原话编码后施加到入场策略上，而不是只回测这 14 条离场卡）")
    lines.append(f"- 重采样完整 K 线：15m `{cov['bars_15m']}` / 1H `{cov['bars_1h']}` / 4H `{cov['bars_4h']}` / 1D `{cov['bars_1d']}`")
    lines.append("")

    lines.append(f"## 1. {FAM_CN['F7']} 原生动态离场回测")
    lines.append("")
    lines.append("规则编码（纯价格、因果）：入场后出现顺向强势 K 线——实体占全长 `>=60%`，且实体幅度 `>=` 前 20 根中位实体的 `1.5` 倍；随后 `1~3` 根内出现反向 K 线，且收盘吞没该强势 K 线开盘价，则按该反向 K 线收盘价提前平仓。原止损与固定 `2R` 止盈保留；同柱先检查止损，再检查止盈，最后才允许收盘早退。")
    lines.append("")
    lines.append("对照三种出场：固定 `2R`；`1R` 平一半 + 移保本 + `2.5R`；F7（出场/止盈管理）强势吞没早退。")
    lines.append("")

    f7 = payload["f7"]
    tracks = [
        ("L3_grok_enriched", f"博主 `L3_grok_enriched`（{FAM_CN['F1']}+{FAM_CN['F4']} 顺 {FAM_CN['F8']}）"),
        ("D4", "脱离视频 `D4`"),
        ("D6", "脱离视频 `D6`"),
    ]
    for tf in TFS:
        lines.append(f"### 1.{TFS.index(tf)+1} 周期 `{tf}`")
        lines.append("")
        lines.append("| 轨道 | 出场 | 笔数 / 胜率 / 净期望 / PF | IS 净期望 (n) | OOS 净期望 (n) | vs 固定2R ΔR | p(All/IS/OOS) | F7（出场/止盈管理）触发 |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for key, label in tracks:
            blk = f7[tf][key]
            for mode, mode_cn in (
                ("fixed_2R", "固定 2R"),
                ("partial_1R_BE_2.5R", "1R平一半+移保本+2.5R"),
                ("f7_engulf", "F7（出场/止盈管理）强势吞没早退"),
            ):
                st = blk[mode]
                a = st["all"]
                flag = " †" if a.get("insufficient") else ""
                if mode == "fixed_2R":
                    diff, ptxt, fire = "—", "—", "—"
                elif mode == "f7_engulf":
                    cmp_ = blk["f7_vs_2R"]
                    diff = fmt_r(cmp_["mean_diff_all"])
                    ptxt = f"{fmt_p(cmp_['p_all'])} / {fmt_p(cmp_['p_IS'])} / {fmt_p(cmp_['p_OOS'])}"
                    fire = f"{blk['f7_fire_count']} ({blk['f7_fire_rate']*100:.1f}%)"
                else:
                    cmp_ = blk["partial_vs_2R"]
                    diff = fmt_r(cmp_["mean_diff_all"])
                    ptxt = f"{fmt_p(cmp_['p_all'])} / {fmt_p(cmp_['p_IS'])} / {fmt_p(cmp_['p_OOS'])}"
                    fire = "—"
                lines.append(
                    f"| {label} | {mode_cn} | {a['n']} / {a['wr']}% / {fmt_r(a['exp_net_r'])} / {a['pf']}{flag} | "
                    f"{fmt_r(st['IS']['exp_net_r'])} ({st['IS']['n']}) | {fmt_r(st['OOS']['exp_net_r'])} ({st['OOS']['n']}) | "
                    f"{diff} | {ptxt} | {fire} |"
                )
        lines.append("")

    lines.append(f"## 2. {FAM_CN['F10']} 两段路径兑现率审计")
    lines.append("")
    lines.append("审计对象：全部非回顾 F10（扫低收回后的后续预期）记录。")
    lines.append("")
    lines.append("- **一段反弹到位**：窗口内价格触及一段目标（上侧看最高价，下侧看最低价）。")
    lines.append("- **二段受阻回落**：必须先一段到位，随后价格回撤一段行程的 50% 或收盘回到发布价另一侧；`sweep_then_test_then_down` 还要求随后出现向下测试（触及下侧目标或相对发布价下跌 `>=1.5%`）。因此该列与完整兑现率同口径。")
    lines.append("- **两段完整兑现**：先一段、后二段，顺序不可颠倒。")
    lines.append("- 一段目标优先取发布价上方的原话目标/价位；低于发布价的触发支撑位不作为平行高点目标。缺失时用发布前已收盘 14 日 1H 前高做因果补全。")
    lines.append("- 窗口：发布后第一根完整 15m 起算 `7D / 14D`。")
    lines.append("")

    f10 = payload["f10"]
    lines.append(f"- 非回顾样本：`{f10['n_non_retro']}`；目标来源：`{json.dumps(f10['source_counts'], ensure_ascii=False)}`；一段方向：`{json.dumps(f10['side_counts'], ensure_ascii=False)}`")
    lines.append("")
    lines.append("| 分组 | 窗口 | 可量化 n | 一段到位率 | 二段回落率（须先一段到位） | 一段后二段条件率 | 两段完整兑现率 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")

    def add_f10_row(label, block, win):
        s = block[win]
        flag = " †" if s.get("insufficient") else ""
        lines.append(
            f"| {label} | {win.upper()} | {s['n_quantifiable']}{flag} | {fmt_pct(s['stage1_rate'])} | "
            f"{fmt_pct(s['stage2_rate'])} | {fmt_pct(s['stage2_given_stage1'])} | {fmt_pct(s['full_rate'])} |"
        )

    add_f10_row("全部 F10（扫低收回后的后续预期）", f10["all"], "d7")
    add_f10_row("全部 F10（扫低收回后的后续预期）", f10["all"], "d14")
    add_f10_row("全部 IS", f10["all"]["IS"], "d7")
    add_f10_row("全部 IS", f10["all"]["IS"], "d14")
    add_f10_row("全部 OOS", f10["all"]["OOS"], "d7")
    add_f10_row("全部 OOS", f10["all"]["OOS"], "d14")
    for sub, sub_cn in (
        ("sweep_then_target_parallel_high", "子变体 sweep_then_target_parallel_high"),
        ("sweep_then_test_then_down", "子变体 sweep_then_test_then_down"),
    ):
        blk = f10["by_subtype"][sub]
        add_f10_row(sub_cn, blk, "d7")
        add_f10_row(sub_cn, blk, "d14")
        add_f10_row(sub_cn + " IS", blk["IS"], "d14")
        add_f10_row(sub_cn + " OOS", blk["OOS"], "d14")
    lines.append("")
    lines.append("逐条明细（14D）：")
    lines.append("")
    lines.append("| plan_id | 日期 | 子变体 | 一段目标 | 来源 | 方向 | 7D一段/二段/完整 | 14D一段/二段/完整 |")
    lines.append("|---|---|---|---:|---|---|---|---|")
    for r in f10["records"]:
        def yn(a):
            return ("Y" if a["stage1_hit"] else "N") + "/" + ("Y" if a["stage2_hit"] else "N") + "/" + ("Y" if a["full"] else "N")
        tgt = "n/a" if r["stage1"] is None else f"{r['stage1']:.1f}"
        lines.append(
            f"| `{r['plan_id']}` | {r['published_at_utc'][:10]} | `{r['subtype']}` | {tgt} | "
            f"{r['stage1_source'] or 'none'} | {r['stage1_side'] or 'n/a'} | {yn(r['d7'])} | {yn(r['d14'])} |"
        )
    lines.append("")

    lines.append("## 3. 跨家族止损反手（Stop-and-Reverse）")
    lines.append("")
    lines.append(f"当 {FAM_CN['F1']} 被止损，立即按破位方向反手做空，模拟切换为 {FAM_CN['F6']}；当 {FAM_CN['F4']} 被止损，立即反手做多，模拟切换为 {FAM_CN['F9']}。反手在原止损成交价以 Taker+滑点入场，从下一根 K 线开始监控。止损两档：原扫损区间对侧（原入场价）或等距 `1.0x` 原止损距。止盈测 `2.0R` 与 `1.5R`。反手腿全程 Taker+滑点+资金费率。")
    lines.append("实现核对：反手入场价等于原止损价时，对侧止损（原入场价）与等距 `1.0x` 原止损距在数值上重合，因此两档结果一致。")
    lines.append("")
    lines.append("组合口径：每笔原交易净 R + 若止损则加上反手净 R。配对置换检验比较组合相对“失败后空手”的增量。")
    lines.append("")

    sar = payload["sar"]
    sar_tracks = [
        ("F1F4_all", f"博主 {FAM_CN['F1']}+{FAM_CN['F4']} 全量"),
        ("L3_grok_enriched", f"博主 `L3_grok_enriched`（顺 {FAM_CN['F8']}）"),
        ("L0_72h", "脱离视频 `L0_72h`"),
        ("D4", "脱离视频 `D4`"),
    ]
    for tf in TFS:
        lines.append(f"### 3.{TFS.index(tf)+1} 周期 `{tf}`")
        lines.append("")
        lines.append("| 轨道 | 规则 | 原笔数 | 止损次数 | 反手笔数 | 反手净期望 / PF | 组合净期望 | 相对原策略 ΔR | IS/OOS 组合 | p(All/IS/OOS) |")
        lines.append("|---|---|---:|---:|---:|---|---|---|---|---|")
        for key, label in sar_tracks:
            blk = sar[tf][key]
            base = blk["baseline_2R"]["all"]
            flagb = " †" if base.get("insufficient") else ""
            lines.append(
                f"| {label} | 原策略固定2R | {base['n']}{flagb} | — | — | — | {fmt_r(base['exp_net_r'])} | — | "
                f"{fmt_r(blk['baseline_2R']['IS']['exp_net_r'])} / {fmt_r(blk['baseline_2R']['OOS']['exp_net_r'])} | — |"
            )
            for rule, rule_cn in (
                ("opposite_2.0R", "对侧止损 + 2.0R"),
                ("opposite_1.5R", "对侧止损 + 1.5R"),
                ("equidistant_2.0R", "等距1.0x + 2.0R"),
                ("equidistant_1.5R", "等距1.0x + 1.5R"),
            ):
                r = blk[rule]
                sa = r["sar_only"]["all"]
                ca = r["combined"]["all"]
                flags = " †" if sa.get("insufficient") else ""
                lines.append(
                    f"| {label} | {rule_cn} | {blk['baseline_2R']['all']['n']} | {r['n_stop']} | {r['n_sar']}{flags} | "
                    f"{fmt_r(sa['exp_net_r'])} / {sa['pf']} | {fmt_r(ca['exp_net_r'])} | {fmt_r(r['mean_sar_add_all'])} | "
                    f"{fmt_r(r['combined']['IS']['exp_net_r'])} / {fmt_r(r['combined']['OOS']['exp_net_r'])} | "
                    f"{fmt_p(r['p_all'])} / {fmt_p(r['p_IS'])} / {fmt_p(r['p_OOS'])} |"
                )
        lines.append("")

    lines.append("## 4. 诚实结论")
    lines.append("")
    for para in payload["conclusions"]:
        lines.append(f"- {para}")
    lines.append("")
    lines.append("完整数值见 `reports/experiments/2026-12-24_f7_f10_sar_mining.json`。")
    lines.append("")
    return "\n".join(lines)


def build_conclusions(payload):
    notes = []
    f7 = payload["f7"]
    # F7 summary on L3 15m/1H/4H
    f7_bits = []
    for tf in TFS:
        blk = f7[tf]["L3_grok_enriched"]
        d = blk["f7_vs_2R"]["mean_diff_all"]
        p = blk["f7_vs_2R"]["p_all"]
        f7_bits.append(f"{tf} L3 Δ={fmt_r(d)} p={fmt_p(p)} 触发率={blk['f7_fire_rate']*100:.1f}%")
    notes.append(
        f"{FAM_CN['F7']} 强势吞没早退相对固定 2R：" + "；".join(f7_bits) +
        "。15m 上该早退显著伤害净期望；1H 出现 IS 变差、OOS 变好的分裂，不能写成稳定规则；4H 触发很少，结果接近固定 2R。"
    )

    # D4/D6
    d_bits = []
    for tf in TFS:
        for tr in ("D4", "D6"):
            blk = f7[tf][tr]
            d_bits.append(f"{tf} {tr} Δ={fmt_r(blk['f7_vs_2R']['mean_diff_all'])} p={fmt_p(blk['f7_vs_2R']['p_all'])}")
    notes.append("脱离视频轨上的 F7（出场/止盈管理）对照：" + "；".join(d_bits) + "。")

    f10 = payload["f10"]["all"]["d14"]
    notes.append(
        f"{FAM_CN['F10']} 14D 可量化 n={f10['n_quantifiable']}，一段到位率 {fmt_pct(f10['stage1_rate'])}，"
        f"二段回落率 {fmt_pct(f10['stage2_rate'])}，两段完整兑现率 {fmt_pct(f10['full_rate'])}。"
        " 全样本仍偏小，IS/OOS 各自 n<20，子变体 sweep_then_test_then_down 更不足，比例只能描述不能外推。"
        f" 目标来源计数 {json.dumps(payload['f10']['source_counts'], ensure_ascii=False)}；由发布前 14 日 1H 前高因果补全的近距离目标会抬高一段到位率。"
        " 仅给出下方测试低点、未给上方目标的 `sweep_then_test_then_down` 记录，一段按先上测再下破编码，因此比“直接跌到前低”更严。"
    )
    sub_down = payload["f10"]["by_subtype"]["sweep_then_test_then_down"]["d14"]
    notes.append(
        f"{FAM_CN['F10']} 子变体 `sweep_then_test_then_down` 14D 可量化 n={sub_down['n_quantifiable']}，"
        f"完整兑现率 {fmt_pct(sub_down['full_rate'])}。"
        f"{' 样本量不足（n<20）。' if sub_down.get('insufficient') else ''}"
    )

    sar_bits = []
    for tf in TFS:
        r = payload["sar"][tf]["L3_grok_enriched"]["opposite_2.0R"]
        sar_bits.append(
            f"{tf} L3 对侧2R 反手期望 {fmt_r(r['sar_only']['all']['exp_net_r'])}，"
            f"组合增量 {fmt_r(r['mean_sar_add_all'])}，p={fmt_p(r['p_all'])}"
        )
    notes.append("止损反手（失败即反手）在博主 L3 轨：" + "；".join(sar_bits) + "。L3 三周期反手腿期望均为负；若干全量轨 IS 增量为正但 OOS 显著为负，属于样本内外翻车。")

    vf_bits = []
    for tf in TFS:
        for tr in ("L0_72h", "D4"):
            r = payload["sar"][tf][tr]["equidistant_2.0R"]
            vf_bits.append(f"{tf} {tr} 等距2R 反手 {fmt_r(r['sar_only']['all']['exp_net_r'])} 增量 {fmt_r(r['mean_sar_add_all'])} p={fmt_p(r['p_all'])}")
    notes.append("脱离视频轨止损反手：" + "；".join(vf_bits) + "。")

    # Honest overall SAR verdict
    sar_pos = 0
    sar_neg = 0
    sar_sig_pos = 0
    for tf in TFS:
        for tr in ("F1F4_all", "L3_grok_enriched", "L0_72h", "D4"):
            for rule in ("opposite_2.0R", "equidistant_2.0R"):
                add = payload["sar"][tf][tr][rule]["mean_sar_add_all"]
                p = payload["sar"][tf][tr][rule]["p_all"]
                if add is None:
                    continue
                if add > 0:
                    sar_pos += 1
                    if p is not None and p < 0.10:
                        sar_sig_pos += 1
                elif add < 0:
                    sar_neg += 1
    if sar_sig_pos == 0 and sar_neg >= sar_pos:
        notes.append("综合双轨与 IS/OOS：没有足够证据支持“失败即反手”作为默认规则；多数格子反手腿本身期望为负或增量不显著。")
    elif sar_sig_pos > 0:
        notes.append(f"有 {sar_sig_pos} 个主规则格子出现正增量且 p<0.10，但仍需对照 OOS 是否同向，避免把局部噪声写成有效规则。")
    else:
        notes.append("部分格子反手增量为正，但显著性不足，不能据此宣称失败即反手有效。")

    notes.append("证伪与证真同等记录：任何 IS 好看但 OOS 翻车、或 n<20 的结果，都不写入可执行规则。")
    return notes


def main():
    rng = random.Random(SEED)
    print("REPO_ROOT =", REPO_ROOT)
    print("Loading market and resampling 15m/1H/4H/1D ...")
    mkts = load_and_resample_bybit(MKT_PATH)
    print("Loading cleaned plans and macro bias ...")
    macro = load_macro()
    plans, f10_plans, f7_quotes = load_cleaned_plans(macro)
    f1f4 = [p for p in plans if p["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")]
    print(f"  exec plans={len(plans)} F1+F4={len(f1f4)} F10={len(f10_plans)} F7 engulf quotes={len(f7_quotes)}")

    bodies_med = {}
    swings = {}
    for tf in TFS:
        bodies_med[tf] = precompute_body_median20(mkts[tf]["o"], mkts[tf]["c"])
        swings[tf] = precompute_swings(mkts[tf]["h"], mkts[tf]["l"], TF_DEFAULTS[tf]["k"])

    print("Collecting creator / video-free signals ...")
    creator_sigs = {}
    vf_sigs = {}
    for tf in TFS:
        creator_sigs[tf] = {
            "F1F4_all": collect_creator_signals(f1f4, mkts[tf], tf, ("F1_sweep_reclaim_long", "F4_resistance_short"), False),
            "L3_grok_enriched": collect_creator_signals(f1f4, mkts[tf], tf, ("F1_sweep_reclaim_long", "F4_resistance_short"), True),
        }
        print(f"  {tf} creator F1F4={len(creator_sigs[tf]['F1F4_all'])} L3={len(creator_sigs[tf]['L3_grok_enriched'])}")
        vf_sigs[tf] = {
            "L0_72h": collect_l0_signals(mkts[tf], tf),
            "D4": collect_algo_signals(mkts[tf], tf, "D4", swings[tf]),
            "D6": collect_algo_signals(mkts[tf], tf, "D6", swings[tf]),
        }
        print(f"  {tf} L0={len(vf_sigs[tf]['L0_72h'])} D4={len(vf_sigs[tf]['D4'])} D6={len(vf_sigs[tf]['D6'])}")

    print("Running F7 exit comparison ...")
    f7 = {}
    for tf in TFS:
        bodies, med20 = bodies_med[tf]
        f7[tf] = {
            "L3_grok_enriched": f7_block(creator_sigs[tf]["L3_grok_enriched"], mkts[tf], tf, bodies, med20, rng),
            "D4": f7_block(vf_sigs[tf]["D4"], mkts[tf], tf, bodies, med20, rng),
            "D6": f7_block(vf_sigs[tf]["D6"], mkts[tf], tf, bodies, med20, rng),
        }
        print(f"  F7 {tf} done")

    print("Running F10 path audit ...")
    f10 = run_f10_audit(f10_plans, mkts["15m"], mkts["1H"])
    print(f"  F10 n={f10['n_non_retro']} 14D stage1={f10['all']['d14']['stage1_rate']} full={f10['all']['d14']['full_rate']}")

    print("Running Stop-and-Reverse ...")
    sar = {}
    for tf in TFS:
        bodies, med20 = bodies_med[tf]
        sar[tf] = {}
        tracks = {
            "F1F4_all": settle_signals(creator_sigs[tf]["F1F4_all"], mkts[tf], tf, "fixed_2R", bodies, med20),
            "L3_grok_enriched": settle_signals(creator_sigs[tf]["L3_grok_enriched"], mkts[tf], tf, "fixed_2R", bodies, med20),
            "L0_72h": settle_signals(vf_sigs[tf]["L0_72h"], mkts[tf], tf, "fixed_2R", bodies, med20),
            "D4": settle_signals(vf_sigs[tf]["D4"], mkts[tf], tf, "fixed_2R", bodies, med20),
        }
        for name, trades in tracks.items():
            sar[tf][name] = sar_block(trades, mkts[tf], tf, rng)
            print(f"  SAR {tf} {name}: n={len(trades)} stops={sar[tf][name]['opposite_2.0R']['n_stop']}")

    coverage = {
        "exec_plans": len(plans),
        "f1": sum(1 for p in plans if p["family"] == "F1_sweep_reclaim_long"),
        "f4": sum(1 for p in plans if p["family"] == "F4_resistance_short"),
        "f10_nonretro": len(f10_plans),
        "f10_parallel": sum(1 for p in f10_plans if p.get("playbook_type") == "sweep_then_target_parallel_high"),
        "f10_down": sum(1 for p in f10_plans if p.get("playbook_type") == "sweep_then_test_then_down"),
        "f7_engulf_quotes": len(f7_quotes),
        "bars_15m": len(mkts["15m"]["ts"]),
        "bars_1h": len(mkts["1H"]["ts"]),
        "bars_4h": len(mkts["4H"]["ts"]),
        "bars_1d": len(mkts["1D"]["ts"]),
    }

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_root": REPO_ROOT,
        "constraints": {
            "market": "market/bybit_BTCUSDT_perp_15m.csv",
            "zero_exogenous_indicators": True,
            "same_bar_sl_first": True,
            "maker": MAKER_FEE,
            "taker": TAKER_FEE,
            "slippage": SLIP_PCT,
            "funding_8h": FUNDING_BASE,
            "IS": "2024-2025",
            "OOS": "2026",
        },
        "coverage": coverage,
        "f7": f7,
        "f10": f10,
        "sar": sar,
    }
    payload["conclusions"] = build_conclusions(payload)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    md = write_markdown(payload)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print("Wrote", OUT_JSON)
    print("Wrote", OUT_MD)
    print("JSON bytes", os.path.getsize(OUT_JSON), "MD bytes", os.path.getsize(OUT_MD))


if __name__ == "__main__":
    main()
