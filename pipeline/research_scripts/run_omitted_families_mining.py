#!/usr/bin/env python3
"""
Omitted-family mining for F2 / F3 / F6 / F9.

Part 1 — F2（回踩支撑做多）:
  five playbook variants on 15m/1H/4H/1D, F8 overlay, Maker vs Taker chase.
Part 2 — F3（站回关键位做多）/ F6（跌破延续做空）/ F9（突破顺势做多）:
  (a) trend-following exits: 2R / 3R / 4R / price trailing stop, with/without F8
  (b) reverse-indicator test on blogger signals and video-free 72h breakout/breakdown.

Hard constraints:
  - REPO_ROOT derived from this file path (no hardcoded absolute roots).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators.
  - Causal: monitor from first complete TF bar with open_time_ms > published_at_ms.
  - Same-bar SL/TP conflict => SL first.
  - Bybit VIP0 Maker 0.02%, Taker 0.055% + slippage 0.03%, funding 0.01%/8h.
  - IS 2024-2025 vs OOS 2026.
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

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
CLEANED_JSONL = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_trade_plans_cleaned_v1.jsonl")
MACRO_FINAL_JSONL = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_video_macro_bias_762_final.jsonl")
OUT_JSON = os.path.join(REPO_ROOT, "reports", "experiments", "2026-12-24_omitted_families_f2_f3_f6_f9.json")
OUT_MD = os.path.join(REPO_ROOT, "reports", "experiments", "2026-12-24_omitted_families_f2_f3_f6_f9.md")

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001
BUF_PCT = 0.003

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 23, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

TFS = ("15m", "1H", "4H", "1D")
TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030},
    "1H": {"trig_bars": 168, "hold_bars": 72, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030},
    "4H": {"trig_bars": 42, "hold_bars": 18, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030},
    "1D": {"trig_bars": 14, "hold_bars": 7, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030},
}

F2_VARIANTS = (
    "pullback_to_support_continuation",
    "support_hold_long",
    "pullback_gap_fib_divergence",
    "breakout_retest_long",
    "confluence_support_long",
)
FAMILY_KEYS = {
    "F2": "F2_support_pullback_long",
    "F3": "F3_reclaim_level_long",
    "F6": "F6_breakdown_continuation",
    "F9": "F9_breakout_continuation_long",
}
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
EXIT_MODES = ("fixed_2R", "fixed_3R", "fixed_4R", "trail_1R_2R_3R")
N_PERM = 2000
SEED = 42
MIN_N_NOTE = 20
TINY_N = 10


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
    if s in ("long", "long_bias", "bull", "bullish", "long_small", "pullback_then_long"):
        return "long"
    if s in ("short", "short_bias", "bear", "bearish", "bearish_continuation"):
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


def last_complete_idx(ts, step, pub_ms):
    return bisect.bisect_right(ts, pub_ms - step) - 1


def first_monitor_idx(ts, pub_ms):
    return bisect.bisect_right(ts, pub_ms)


def load_macro():
    macro = {}
    src = Counter()
    bias = Counter()
    with open(MACRO_FINAL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            macro[r["chrono_id"]] = r
            src[r.get("bias_source")] += 1
            bias[r.get("macro_bias")] += 1
    return macro, {"bias_source": dict(src), "macro_bias": dict(bias), "n_videos": len(macro)}


def load_family_plans(macro):
    plans = []
    funnel = Counter()
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            funnel["all_cleaned"] += 1
            fam = p.get("family_clean") or p.get("playbook_family") or ""
            fam_code = None
            for code, key in FAMILY_KEYS.items():
                if fam == key:
                    fam_code = code
                    break
            if fam_code is None:
                continue
            funnel[f"{fam_code}_raw"] += 1
            if p.get("is_tp_only", False):
                funnel[f"{fam_code}_tp_only"] += 1
                continue
            if not p.get("rep_clean", True):
                funnel[f"{fam_code}_dup"] += 1
                continue
            if bool(p.get("retrospective", False)):
                funnel[f"{fam_code}_retro"] += 1
                continue
            d = norm_dir(p.get("direction_clean") or p.get("direction"))
            expect = "short" if fam_code == "F6" else "long"
            if d != expect:
                funnel[f"{fam_code}_dir_mismatch"] += 1
                continue
            trig = p.get("trigger") or {}
            ls = p.get("level_selection") or {}
            he = p.get("his_exit") or {}
            lvl = parse_float(trig.get("level"))
            if lvl is None:
                lvl = parse_float(ls.get("price"))
            tk = (trig.get("kind") or "").strip().lower()
            if lvl is None or lvl <= 0:
                funnel[f"{fam_code}_no_level"] += 1
                continue
            if tk in ("scenario", "scenario_either", "unquant", "pattern_unquant", "zone_hold_divergence_unquant", "volume"):
                funnel[f"{fam_code}_unquant_kind"] += 1
                continue
            stop_p = parse_float(he.get("stop_price"))
            tgt_p = parse_float(he.get("target_price"))
            if stop_p is not None and tgt_p is not None:
                grade = "A"
            elif stop_p is not None or tgt_p is not None:
                grade = "B1"
            else:
                grade = "B2"
            mf = macro.get(p["chrono_id"]) or {}
            pb = p.get("playbook_type") or ""
            variant = pb if pb in F2_VARIANTS else ("other_f2" if fam_code == "F2" else pb)
            plans.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "pub_ms": parse_iso_ms(p["published_at_utc"]),
                "family": fam_code,
                "family_key": fam,
                "playbook_type": pb,
                "variant": variant,
                "direction": d,
                "grade": grade,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": stop_p,
                "macro_bias": mf.get("macro_bias", "neutral"),
                "bias_source": mf.get("bias_source", "none"),
                "f8_align": (
                    mf.get("bias_source") in ("f8_plan", "grok_patch")
                    and mf.get("macro_bias") == d
                ),
            })
            funnel[f"{fam_code}_exec"] += 1
    return plans, dict(funnel)


def compute_stop(entry, sweep_ext, direction, tf_name, orig_stop):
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
    stop = base_stop - entry * BUF_PCT if direction == "long" else base_stop + entry * BUF_PCT
    stop_dist = abs(entry - stop) / entry
    if stop_dist <= 0.001:
        return None, None
    return stop, stop_dist


def settle_trade(mkt, entry_idx, entry, sweep_ext, direction, tf_name,
                 exit_mode="fixed_2R", is_limit=False, orig_stop=None, trade_id=""):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    n = len(ts)
    if entry_idx >= n - 1:
        return None
    stop, stop_dist = compute_stop(entry, sweep_ext, direction, tf_name, orig_stop)
    if stop is None:
        return None

    tp_r = {"fixed_2R": 2.0, "fixed_3R": 3.0, "fixed_4R": 4.0}.get(exit_mode)
    trailing = exit_mode == "trail_1R_2R_3R"
    if direction == "long":
        tp = entry * (1.0 + tp_r * stop_dist) if tp_r is not None else None
    else:
        tp = entry * (1.0 - tp_r * stop_dist) if tp_r is not None else None

    hold_bars = cfg["hold_bars"]
    end_hold = min(n - 1, entry_idx + hold_bars)
    entry_ms = ts[entry_idx]
    ent_cost = MAKER_FEE if is_limit else TAKER_COST

    cur_sl = stop
    pending_sl = stop
    exit_idx = end_hold
    reason = "time"
    same_bar_conflict = False
    exit_gross = 0.0
    exit_cost = TAKER_COST
    mfe_r = 0.0

    for j in range(entry_idx + 1, end_hold + 1):
        hi, lo = h[j], l[j]
        cur_sl = pending_sl
        if direction == "long":
            hit_sl = lo <= cur_sl
            hit_tp = (tp is not None) and (hi >= tp)
        else:
            hit_sl = hi >= cur_sl
            hit_tp = (tp is not None) and (lo <= tp)

        if hit_sl and hit_tp:
            same_bar_conflict = True
            exit_idx = j
            exit_gross = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
            exit_cost = TAKER_COST
            reason = "sl"
            break
        if hit_sl:
            exit_idx = j
            exit_gross = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
            exit_cost = TAKER_COST
            reason = "sl" if abs(cur_sl - stop) < 1e-12 else "trail_sl"
            break
        if hit_tp:
            exit_idx = j
            exit_gross = ((tp - entry) / entry) if direction == "long" else ((entry - tp) / entry)
            exit_cost = MAKER_FEE
            reason = "tp"
            break

        if trailing:
            if direction == "long":
                bar_mfe = (hi - entry) / (entry * stop_dist)
            else:
                bar_mfe = (entry - lo) / (entry * stop_dist)
            if bar_mfe > mfe_r:
                mfe_r = bar_mfe
            new_sl = cur_sl
            if mfe_r >= 3.0:
                lock_r = 2.0
            elif mfe_r >= 2.0:
                lock_r = 1.0
            elif mfe_r >= 1.0:
                lock_r = 0.0
            else:
                lock_r = None
            if lock_r is not None:
                if direction == "long":
                    cand = entry * (1.0 + lock_r * stop_dist)
                    if cand > new_sl:
                        new_sl = cand
                else:
                    cand = entry * (1.0 - lock_r * stop_dist)
                    if cand < new_sl:
                        new_sl = cand
            pending_sl = new_sl
    else:
        exit_gross = ((c[end_hold] - entry) / entry) if direction == "long" else ((entry - c[end_hold]) / entry)
        exit_cost = TAKER_COST
        reason = "time"
        exit_idx = end_hold

    exit_ms = ts[exit_idx] + step
    net_pct_no_fund = exit_gross - ent_cost - exit_cost
    n_fund = float(count_funding_settlements(entry_ms, exit_ms))
    sign = 1.0 if direction == "long" else -1.0
    funding_pct = sign * n_fund * FUNDING_BASE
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
        "eff_settle": n_fund,
        "gross_r": exit_gross / stop_dist,
        "net_r_no_fund": net_pct_no_fund / stop_dist,
        "funding_r": funding_pct / stop_dist,
        "net_r": net_pct / stop_dist,
        "reason": reason,
        "same_bar_conflict": same_bar_conflict,
        "exit_mode": exit_mode,
        "is_limit": is_limit,
    }


def find_f2_trigger(plan, mkt, tf_name):
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c, step = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    idx0 = first_monitor_idx(ts, plan["pub_ms"])
    if idx0 >= len(ts):
        return None
    end_idx = min(len(ts), idx0 + cfg["trig_bars"])
    lvl = plan["level"]
    prev_i = last_complete_idx(ts, step, plan["pub_ms"])
    last_close = c[prev_i] if prev_i >= 0 else o[idx0]
    variant = plan["variant"]

    if variant == "breakout_retest_long":
        broken = last_close > lvl
        for i in range(idx0, end_idx):
            if not broken:
                if c[i] > lvl:
                    broken = True
                continue
            approached = (c[i - 1] > lvl) if i > 0 else (last_close > lvl)
            if approached and l[i] <= lvl <= h[i]:
                return {"idx": i, "level": lvl, "touch_low": l[i], "touch_close": c[i]}
        return None

    armed = last_close > lvl
    for i in range(idx0, end_idx):
        if not armed:
            if c[i] > lvl:
                armed = True
            continue
        approached = (c[i - 1] > lvl) if i > idx0 else (last_close > lvl)
        if not approached:
            if c[i] > lvl:
                armed = True
            continue
        if l[i] <= lvl <= h[i]:
            if variant == "support_hold_long" and c[i] < lvl:
                armed = c[i] > lvl
                continue
            return {"idx": i, "level": lvl, "touch_low": l[i], "touch_close": c[i]}
        if c[i] < lvl:
            armed = False
    return None


def find_break_trigger(plan, mkt, tf_name, side):
    """side='long' => close reclaim/break above; side='short' => close break below."""
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c, step = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    idx0 = first_monitor_idx(ts, plan["pub_ms"])
    if idx0 >= len(ts):
        return None
    end_idx = min(len(ts), idx0 + cfg["trig_bars"])
    lvl = plan["level"]
    prev_i = last_complete_idx(ts, step, plan["pub_ms"])
    last_close = c[prev_i] if prev_i >= 0 else o[idx0]
    tk = plan["trigger_kind"]

    if tk == "already_swept_reclaimed":
        if side == "long" and lvl <= o[idx0] <= lvl * 1.025:
            return {"idx": idx0, "entry": o[idx0], "sweep_ext": min(l[idx0], lvl), "is_limit": False}
        if side == "short" and lvl * 0.975 <= o[idx0] <= lvl:
            return {"idx": idx0, "entry": o[idx0], "sweep_ext": max(h[idx0], lvl), "is_limit": False}

    if side == "long":
        if last_close > lvl * 1.015:
            return None
        prev_c = last_close
        for i in range(idx0, end_idx):
            if c[i] > lvl and prev_c <= lvl:
                return {"idx": i, "entry": c[i], "sweep_ext": l[i], "is_limit": False}
            prev_c = c[i]
        return None

    if last_close < lvl * 0.985:
        return None
    prev_c = last_close
    for i in range(idx0, end_idx):
        if c[i] < lvl and prev_c >= lvl:
            return {"idx": i, "entry": c[i], "sweep_ext": h[i], "is_limit": False}
        prev_c = c[i]
    return None


def stats_from_rs(rs):
    n = len(rs)
    if n == 0:
        return {
            "n": 0, "wr_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0,
            "sample_flag": "empty",
        }
    wins = [x for x in rs if x > 0]
    losses = [x for x in rs if x <= 0]
    wr = len(wins) * 100.0 / n
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    flag = "ok"
    if n < TINY_N:
        flag = "tiny_n"
    elif n < MIN_N_NOTE:
        flag = "small_n"
    return {
        "n": n,
        "wr_pct": round(wr, 1),
        "exp_net_r": round(sum(rs) / n, 4),
        "sum_net_r": round(sum(rs), 2),
        "pf": round(pf, 3),
        "sample_flag": flag,
    }


def pack_trades(trades):
    all_rs = [t["net_r"] for t in trades]
    is_rs = [t["net_r"] for t in trades if t["period"] == "IS"]
    oos_rs = [t["net_r"] for t in trades if t["period"] == "OOS"]
    out = stats_from_rs(all_rs)
    out["IS"] = stats_from_rs(is_rs)
    out["OOS"] = stats_from_rs(oos_rs)
    out["conflicts"] = sum(1 for t in trades if t.get("same_bar_conflict"))
    reasons = Counter(t.get("reason") for t in trades)
    out["exit_reasons"] = dict(reasons)
    return out


def perm_mean_vs_zero(rs, rng, n_perm=N_PERM):
    n = len(rs)
    if n < 2:
        return None
    obs = abs(sum(rs) / n)
    ext = 0
    for _ in range(n_perm):
        s = 0.0
        for x in rs:
            s += x if rng.random() < 0.5 else -x
        if abs(s / n) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


def perm_mean_diff(a, b, rng, n_perm=N_PERM):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        return None
    obs = abs(sum(a) / na - sum(b) / nb)
    pooled = list(a) + list(b)
    ext = 0
    for _ in range(n_perm):
        rng.shuffle(pooled)
        ma = sum(pooled[:na]) / na
        mb = sum(pooled[na:]) / nb
        if abs(ma - mb) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


def reverse_verdict(orig_pack, rev_pack, p_orig, p_rev):
    n = orig_pack["n"]
    if n < MIN_N_NOTE or rev_pack["n"] < MIN_N_NOTE:
        return {
            "label": "样本量不足",
            "is_true_reverse": False,
            "note": f"原方向 n={n}、反手 n={rev_pack['n']}，低于 {MIN_N_NOTE}，不能判定真反指。",
        }
    orig_all_neg = orig_pack["exp_net_r"] < 0
    rev_all_pos = rev_pack["exp_net_r"] > 0
    is_oos_consistent = (
        orig_pack["IS"]["n"] >= TINY_N and orig_pack["OOS"]["n"] >= TINY_N
        and rev_pack["IS"]["n"] >= TINY_N and rev_pack["OOS"]["n"] >= TINY_N
        and orig_pack["IS"]["exp_net_r"] < 0 and orig_pack["OOS"]["exp_net_r"] < 0
        and rev_pack["IS"]["exp_net_r"] > 0 and rev_pack["OOS"]["exp_net_r"] > 0
    )
    sig = (p_orig is not None and p_orig < 0.05 and p_rev is not None and p_rev < 0.05)
    if orig_all_neg and rev_all_pos and is_oos_consistent and sig:
        return {
            "label": "真反指",
            "is_true_reverse": True,
            "note": "原方向 IS/OOS 均为负、反手 IS/OOS 均为正，且双侧置换检验 p<0.05。",
        }
    if orig_all_neg and rev_all_pos:
        return {
            "label": "高噪音（方向像反指但不稳健）",
            "is_true_reverse": False,
            "note": "全样本方向像反指，但 IS/OOS 不一致或置换检验未达显著，不能当作可交易反指。",
        }
    return {
        "label": "高噪音 / 非反指",
        "is_true_reverse": False,
        "note": "原方向与反手未形成稳定的镜像盈亏结构，更像高噪音而非真反指。",
    }


def run_blogger_family(plans, mkts, family, exit_mode, entry_style="native"):
    out = {tf: [] for tf in TFS}
    triggers = {tf: 0 for tf in TFS}
    for tf in TFS:
        mkt = mkts[tf]
        for p in plans:
            if p["family"] != family:
                continue
            if family == "F2":
                trig = find_f2_trigger(p, mkt, tf)
                if trig is None:
                    continue
                triggers[tf] += 1
                if entry_style == "maker":
                    entry = trig["level"]
                    is_limit = True
                    sweep_ext = trig["touch_low"]
                else:
                    entry = trig["touch_close"]
                    is_limit = False
                    sweep_ext = trig["touch_low"]
                tr = settle_trade(
                    mkt, trig["idx"], entry, sweep_ext, "long", tf,
                    exit_mode=exit_mode, is_limit=is_limit, orig_stop=p["orig_stop"],
                    trade_id=p["plan_id"],
                )
            else:
                side = "short" if family == "F6" else "long"
                trig = find_break_trigger(p, mkt, tf, side)
                if trig is None:
                    continue
                triggers[tf] += 1
                direction = p["direction"]
                sweep_ext = trig["sweep_ext"]
                if entry_style == "reverse":
                    direction = "long" if side == "short" else "short"
                    # reverse uses the opposite extreme of the trigger bar as structural stop reference
                    i = trig["idx"]
                    sweep_ext = mkt["l"][i] if direction == "long" else mkt["h"][i]
                tr = settle_trade(
                    mkt, trig["idx"], trig["entry"], sweep_ext, direction, tf,
                    exit_mode=exit_mode, is_limit=False, orig_stop=None if entry_style == "reverse" else p["orig_stop"],
                    trade_id=p["plan_id"],
                )
            if tr is None:
                continue
            tr["plan_id"] = p["plan_id"]
            tr["chrono_id"] = p["chrono_id"]
            tr["family"] = family
            tr["variant"] = p["variant"]
            tr["playbook_type"] = p["playbook_type"]
            tr["f8_align"] = p["f8_align"]
            tr["level"] = p["level"]
            out[tf].append(tr)
    return out, triggers


def run_mech_72h(mkts, tf, mode, exit_mode="fixed_2R"):
    """
    Video-free mechanical track.
      bo_long:  close breaks above prior 72h high -> long
      bo_short: same trigger, reverse short
      bd_short: close breaks below prior 72h low -> short
      bd_long:  same trigger, reverse long
    Prior 72h high/low uses strictly completed bars before the trigger bar.
    """
    mkt = mkts[tf]
    cfg = TF_DEFAULTS[tf]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    lb = max(1, int(round(72 * 3_600_000 / step)))
    n = len(ts)
    cooldown = max(1, cfg["hold_bars"] // 4)
    last_entry = -10**9
    trades = []
    reverse = mode in ("bo_short", "bd_long")
    want_breakout = mode in ("bo_long", "bo_short")
    for i in range(lb, n - 2):
        t = ts[i]
        if t < START_MS or t > END_MS:
            continue
        if i <= last_entry + cooldown:
            continue
        if want_breakout:
            lvl = max(h[i - lb:i])
            fired = c[i] > lvl and c[i - 1] <= lvl
            native_dir = "long"
            native_ext = l[i]
        else:
            lvl = min(l[i - lb:i])
            fired = c[i] < lvl and c[i - 1] >= lvl
            native_dir = "short"
            native_ext = h[i]
        if not fired:
            continue
        direction = native_dir
        sweep_ext = native_ext
        if reverse:
            direction = "short" if native_dir == "long" else "long"
            sweep_ext = h[i] if direction == "short" else l[i]
        tr = settle_trade(
            mkt, i, c[i], sweep_ext, direction, tf,
            exit_mode=exit_mode, is_limit=False, orig_stop=None,
            trade_id=f"MECH72_{mode}_{tf}_{i}",
        )
        if tr is None:
            continue
        trades.append(tr)
        last_entry = i
    return trades


def fmt_r(x):
    return f"{x:+.3f}R"


def fmt_pack_cell(st):
    if st["n"] == 0:
        return "n=0"
    flag = ""
    if st["sample_flag"] == "tiny_n":
        flag = " †极小样本"
    elif st["sample_flag"] == "small_n":
        flag = " ‡样本偏少"
    return f"{fmt_r(st['exp_net_r'])} (n={st['n']}, WR={st['wr_pct']}%, PF={st['pf']}){flag}"


def md_stats_row(name, pack):
    return (
        f"| {name} | {pack['n']} | {pack['wr_pct']:.1f}% | {fmt_r(pack['exp_net_r'])} | "
        f"{pack['sum_net_r']:+.2f}R | {pack['pf']:.3f} | "
        f"{fmt_r(pack['IS']['exp_net_r'])} (n={pack['IS']['n']}) | "
        f"{fmt_r(pack['OOS']['exp_net_r'])} (n={pack['OOS']['n']}) | {pack['sample_flag']} |"
    )


def build_markdown(payload):
    g = payload["generated_at_utc"]
    funnel = payload["sample_funnel"]
    lines = []
    a = lines.append
    a("# 遗漏家族挖掘：F2（回踩支撑做多）、F3（站回关键位做多）、F6（跌破延续做空）、F9（突破顺势做多）")
    a("")
    a(f"> 生成时间：`{g}`  | 脚本：`reports/experiments/run_omitted_families_mining.py`")
    a("> 行情唯一锁定 `market/bybit_BTCUSDT_perp_15m.csv`，重采样为 UTC 对齐完整 `15m / 1H / 4H / 1D` K 线。")
    a("> 成本：Bybit VIP0 Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`，8h 资金费率 `0.01%/8h`（多付空收）。")
    a("> 因果约束：监测严格从 `open_time_ms > published_at_ms` 的下一根完整周期 K 线开始；同柱 SL/TP 冲突先止损；零外源指标。")
    a("> 区间：**IS = 2024–2025**，**OOS = 2026**。置换检验 `n_perm=2000`，种子 `42`。")
    a(f"> 家族对照：`{FAM_CN['F1']}`、`{FAM_CN['F2']}`、`{FAM_CN['F3']}`、`{FAM_CN['F4']}`、`{FAM_CN['F5']}`、`{FAM_CN['F6']}`、`{FAM_CN['F7']}`、`{FAM_CN['F8']}`、`{FAM_CN['F9']}`、`{FAM_CN['F10']}`。")
    a("> 样本标记：`ok` 可用；`small_n`（‡）表示 n<20；`tiny_n`（†）表示 n<10，结论不可外推。")
    a("")
    a("## 0. 样本漏斗与口径")
    a("")
    a(f"- 清洗计划总数：`{funnel.get('all_cleaned', 0)}`")
    a(f"- {FAM_CN['F2']} 原始 `{funnel.get('F2_raw', 0)}` → 可执行 `{funnel.get('F2_exec', 0)}`")
    a(f"- {FAM_CN['F3']} 原始 `{funnel.get('F3_raw', 0)}` → 可执行 `{funnel.get('F3_exec', 0)}`")
    a(f"- {FAM_CN['F6']} 原始 `{funnel.get('F6_raw', 0)}` → 可执行 `{funnel.get('F6_exec', 0)}`")
    a(f"- {FAM_CN['F9']} 原始 `{funnel.get('F9_raw', 0)}` → 可执行 `{funnel.get('F9_exec', 0)}`")
    a("- 可执行定义：非纯止盈、`rep_clean`、非回溯、方向与家族一致、具备数值关键位，且触发类型可被 K 线客观判定。")
    a(f"- {FAM_CN['F8']} 顺势过滤仅保留 `bias_source ∈ {{f8_plan, grok_patch}}` 且宏观偏向与交易方向一致的视频。")
    a(f"- {FAM_CN['F2']} 主表默认 **Maker 限价挂在支撑位** 接回踩；对照臂为触发柱收盘 **Taker 追单**。")
    a(f"- {FAM_CN['F3']} / {FAM_CN['F6']} / {FAM_CN['F9']} 默认触发柱收盘 Taker 入场，固定 2R 为出场对照基准。")
    a("")

    a(f"## 1. {FAM_CN['F2']} 深度拆解")
    a("")
    a("五个细分变体按 `playbook_type` 划分；其余可执行类型合并为 `other_f2`。`support_hold_long` 额外要求触发柱收盘仍站在支撑上方；`breakout_retest_long` 要求先出现收盘站上关键位，再回踩触及。")
    a("")

    f2 = payload["f2"]
    for tf in TFS:
        a(f"### 1.{TFS.index(tf)+1} 周期 `{tf}`：变体 × Maker 基线")
        a("")
        a("| 变体 | N | 胜率 | 净期望R | 累计净R | PF | IS 净期望(N) | OOS 净期望(N) | 样本标记 |")
        a("|---|---:|---:|---:|---:|---:|---:|---:|---|")
        block = f2["maker_baseline"][tf]
        a(md_stats_row(f"{FAM_CN['F2']} 全体", block["ALL"]))
        for v in list(F2_VARIANTS) + ["other_f2"]:
            a(md_stats_row(f"`{v}`", block[v]))
        a("")
        a(f"{FAM_CN['F8']} 顺势（`f8_plan+grok_patch` 的 long）叠加后：")
        a("")
        a("| 变体 | N | 胜率 | 净期望R | 累计净R | PF | IS 净期望(N) | OOS 净期望(N) | 样本标记 |")
        a("|---|---:|---:|---:|---:|---:|---:|---:|---|")
        f8b = f2["maker_f8"][tf]
        a(md_stats_row(f"{FAM_CN['F2']} + {FAM_CN['F8']} long", f8b["ALL"]))
        for v in list(F2_VARIANTS) + ["other_f2"]:
            a(md_stats_row(f"`{v}` + {FAM_CN['F8']}", f8b[v]))
        a("")

    a("### 1.5 Maker 限价 vs Taker 追单（IS vs OOS）")
    a("")
    a("| TF | 入场方式 | N | 胜率 | 净期望R | PF | IS 净期望(N) | OOS 净期望(N) |")
    a("|---|---|---:|---:|---:|---:|---:|---:|")
    for tf in TFS:
        for style, label in (("maker", "Maker 0.02% 挂支撑"), ("taker", "Taker 0.055%+0.03% 收盘追单")):
            pack = f2["entry_compare"][tf][style]
            a(
                f"| `{tf}` | {label} | {pack['n']} | {pack['wr_pct']:.1f}% | {fmt_r(pack['exp_net_r'])} | "
                f"{pack['pf']:.3f} | {fmt_r(pack['IS']['exp_net_r'])} (n={pack['IS']['n']}) | "
                f"{fmt_r(pack['OOS']['exp_net_r'])} (n={pack['OOS']['n']}) |"
            )
        diff = f2["entry_compare"][tf]["maker_minus_taker"]
        a(
            f"| `{tf}` | Maker − Taker 期望差 |  |  | {fmt_r(diff['delta_exp_r'])} |  | "
            f"p={diff['p_all']} | IS p={diff['p_is']} / OOS p={diff['p_oos']} |"
        )
    a("")
    a(f"**{FAM_CN['F2']} 小结（客观）**：见文末结论。变体之间若某一档 `n<20`，只报告数字，不上升为规则。")
    a("")

    a(f"## 2. {FAM_CN['F3']} / {FAM_CN['F6']} / {FAM_CN['F9']} 双轨检验")
    a("")
    a("### 2.1 趋势跟踪出场：固定 2R / 3R / 4R vs 纯价格移动追踪止损")
    a("")
    a("追踪规则：浮盈达 1R 后下一根起移至保本，达 2R 锁 1R，达 3R 锁 2R；未触发则持有至时间窗口结束。追踪止损上移只在下一根生效，避免用当根高低点偷看。")
    a("")

    exits = payload["trend_exits"]
    for fam in ("F3", "F6", "F9"):
        a(f"#### {FAM_CN[fam]}")
        a("")
        for filt, filt_label in (("unfiltered", "无过滤"), ("f8", f"叠加 {FAM_CN['F8']} 顺势")):
            a(f"**{filt_label}**")
            a("")
            a("| TF | 出场 | N | 胜率 | 净期望R | 累计净R | PF | IS 净期望(N) | OOS 净期望(N) | 样本标记 |")
            a("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
            for tf in TFS:
                for em in EXIT_MODES:
                    pack = exits[fam][filt][tf][em]
                    a(
                        f"| `{tf}` | `{em}` | {pack['n']} | {pack['wr_pct']:.1f}% | {fmt_r(pack['exp_net_r'])} | "
                        f"{pack['sum_net_r']:+.2f}R | {pack['pf']:.3f} | "
                        f"{fmt_r(pack['IS']['exp_net_r'])} (n={pack['IS']['n']}) | "
                        f"{fmt_r(pack['OOS']['exp_net_r'])} (n={pack['OOS']['n']}) | {pack['sample_flag']} |"
                    )
            a("")

    a("### 2.2 反向指标验证（假突破 / 假跌破衰竭）")
    a("")
    a(f"将 {FAM_CN['F6']} 触发后改为做多、{FAM_CN['F9']} 触发后改为做空；同时在脱离视频的纯机械轨上检验：`72h` 前高收盘突破做多 / 反手做空，以及 `72h` 前低收盘跌破做空 / 反手做多。出场统一固定 2R，便于和原方向对照。")
    a("")
    a("判定门槛：原方向与反手样本量均 ≥20；原方向 IS 与 OOS 均为负、反手 IS 与 OOS 均为正；且原方向、反手相对 0 的符号置换检验均 p<0.05。否则一律标为高噪音或样本不足。")
    a("")

    rev = payload["reverse"]
    a("#### 博主信号轨")
    a("")
    a("| TF | 轨道 | N | 胜率 | 净期望R | PF | IS | OOS | p(均值=0) | 判定 |")
    a("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for tf in TFS:
        for key, label in (
            ("F6_native", f"{FAM_CN['F6']} 原方向"),
            ("F6_reverse", f"{FAM_CN['F6']} 反手做多"),
            ("F9_native", f"{FAM_CN['F9']} 原方向"),
            ("F9_reverse", f"{FAM_CN['F9']} 反手做空"),
        ):
            pack = rev["blogger"][tf][key]["stats"]
            p = rev["blogger"][tf][key]["p_vs_zero"]
            a(
                f"| `{tf}` | {label} | {pack['n']} | {pack['wr_pct']:.1f}% | {fmt_r(pack['exp_net_r'])} | "
                f"{pack['pf']:.3f} | {fmt_r(pack['IS']['exp_net_r'])} (n={pack['IS']['n']}) | "
                f"{fmt_r(pack['OOS']['exp_net_r'])} (n={pack['OOS']['n']}) | {p} |  |"
            )
        a(
            f"| `{tf}` | {FAM_CN['F6']} 反指判定 |  |  |  |  |  |  |  | {rev['blogger'][tf]['F6_verdict']['label']} |"
        )
        a(
            f"| `{tf}` | {FAM_CN['F9']} 反指判定 |  |  |  |  |  |  |  | {rev['blogger'][tf]['F9_verdict']['label']} |"
        )
    a("")
    a("#### 脱离视频的纯机械 72h 突破 / 跌破轨")
    a("")
    a("| TF | 轨道 | N | 胜率 | 净期望R | PF | IS | OOS | p(均值=0) | 判定 |")
    a("|---|---|---:|---:|---:|---:|---:|---:|---:|---|")
    for tf in TFS:
        for key, label in (
            ("bo_long", "72h 前高突破做多"),
            ("bo_short", "72h 前高突破反手做空"),
            ("bd_short", "72h 前低跌破做空"),
            ("bd_long", "72h 前低跌破反手做多"),
        ):
            pack = rev["mechanical"][tf][key]["stats"]
            p = rev["mechanical"][tf][key]["p_vs_zero"]
            a(
                f"| `{tf}` | {label} | {pack['n']} | {pack['wr_pct']:.1f}% | {fmt_r(pack['exp_net_r'])} | "
                f"{pack['pf']:.3f} | {fmt_r(pack['IS']['exp_net_r'])} (n={pack['IS']['n']}) | "
                f"{fmt_r(pack['OOS']['exp_net_r'])} (n={pack['OOS']['n']}) | {p} |  |"
            )
        a(f"| `{tf}` | 72h 前高突破反指判定 |  |  |  |  |  |  |  | {rev['mechanical'][tf]['bo_verdict']['label']} |")
        a(f"| `{tf}` | 72h 前低跌破反指判定 |  |  |  |  |  |  |  | {rev['mechanical'][tf]['bd_verdict']['label']} |")
    a("")

    a("## 3. 结论（证真与证伪并列）")
    a("")
    for item in payload["conclusions"]:
        a(f"- {item}")
    a("")
    a("## 4. 方法备注")
    a("")
    a(f"- 本报告不改写 {FAM_CN['F1']} / {FAM_CN['F4']} 既有结论，只补齐此前较少单独展开的 {FAM_CN['F2']}、{FAM_CN['F3']}、{FAM_CN['F6']}、{FAM_CN['F9']}。")
    a(f"- {FAM_CN['F7']} 在本任务中体现为固定 R 与价格追踪止损对照，不引入均线或波动率通道。")
    a(f"- {FAM_CN['F10']} 不在本次触发定义内。")
    a("- 原始 `dataset/`、`index/`、`market/`、`raw/` 文件只读未改。")
    a("")
    return "\n".join(lines) + "\n"


def pick_best_exit(exits_fam_tf):
    best = None
    best_key = None
    for em, pack in exits_fam_tf.items():
        if pack["n"] < MIN_N_NOTE:
            continue
        score = pack["exp_net_r"]
        if best is None or score > best:
            best = score
            best_key = em
    return best_key, best


def make_conclusions(payload):
    cons = []
    f2 = payload["f2"]
    # F2 15m maker overall
    p15 = f2["maker_baseline"]["15m"]["ALL"]
    p15f8 = f2["maker_f8"]["15m"]["ALL"]
    cons.append(
        f"{FAM_CN['F2']} 在 `15m` Maker 基线：N={p15['n']}，净期望 {fmt_r(p15['exp_net_r'])}，"
        f"IS {fmt_r(p15['IS']['exp_net_r'])} (n={p15['IS']['n']}) / OOS {fmt_r(p15['OOS']['exp_net_r'])} (n={p15['OOS']['n']})。"
        + (" 样本量尚可。" if p15["n"] >= MIN_N_NOTE else " 样本量不足，不能当作稳定规则。")
    )
    cons.append(
        f"{FAM_CN['F2']} 叠加 {FAM_CN['F8']} 顺势 long 后 `15m`：N={p15f8['n']}，净期望 {fmt_r(p15f8['exp_net_r'])}，"
        f"IS {fmt_r(p15f8['IS']['exp_net_r'])} / OOS {fmt_r(p15f8['OOS']['exp_net_r'])}。"
        + (" 过滤后样本收缩，需同时看 OOS。" if p15f8["n"] < p15["n"] else "")
    )

    # best/worst F2 variant on 15m with n>=10
    variants = []
    for v in list(F2_VARIANTS) + ["other_f2"]:
        st = f2["maker_baseline"]["15m"][v]
        variants.append((v, st))
    usable = [(v, st) for v, st in variants if st["n"] >= TINY_N]
    if usable:
        best_v, best_st = max(usable, key=lambda x: x[1]["exp_net_r"])
        worst_v, worst_st = min(usable, key=lambda x: x[1]["exp_net_r"])
        cons.append(
            f"{FAM_CN['F2']} `15m` 变体里，相对最好的是 `{best_v}`（{fmt_r(best_st['exp_net_r'])}，n={best_st['n']}），"
            f"相对最差的是 `{worst_v}`（{fmt_r(worst_st['exp_net_r'])}，n={worst_st['n']}）。"
            "若任一侧 n<20，该排序只作描述，不作筛选规则。"
        )
    tiny_vars = [v for v, st in variants if 0 < st["n"] < MIN_N_NOTE]
    if tiny_vars:
        cons.append(
            f"{FAM_CN['F2']} `15m` 下列变体样本不足 20：{', '.join('`'+v+'`' for v in tiny_vars)}。这些档的胜率与 PF 波动会被少数交易放大。"
        )

    for tf in TFS:
        d = f2["entry_compare"][tf]["maker_minus_taker"]
        mk = f2["entry_compare"][tf]["maker"]
        tk = f2["entry_compare"][tf]["taker"]
        cons.append(
            f"{FAM_CN['F2']} `{tf}` Maker 净期望 {fmt_r(mk['exp_net_r'])} (n={mk['n']}) vs Taker 追单 {fmt_r(tk['exp_net_r'])} (n={tk['n']})，"
            f"差值 {fmt_r(d['delta_exp_r'])}，置换 p={d['p_all']}；"
            f"IS Maker {fmt_r(mk['IS']['exp_net_r'])} / Taker {fmt_r(tk['IS']['exp_net_r'])}，"
            f"OOS Maker {fmt_r(mk['OOS']['exp_net_r'])} / Taker {fmt_r(tk['OOS']['exp_net_r'])}。"
        )

    for fam in ("F3", "F6", "F9"):
        for tf in ("15m", "1H"):
            block = payload["trend_exits"][fam]["unfiltered"][tf]
            bits = []
            for em in EXIT_MODES:
                pk = block[em]
                bits.append(f"`{em}` {fmt_r(pk['exp_net_r'])} (n={pk['n']})")
            f8_2r = payload["trend_exits"][fam]["f8"][tf]["fixed_2R"]
            cons.append(
                f"{FAM_CN[fam]} `{tf}` 无过滤出场对照：{'；'.join(bits)}。"
                f" 叠加 {FAM_CN['F8']} 后固定 2R：{fmt_r(f8_2r['exp_net_r'])} (n={f8_2r['n']})，"
                f"IS {fmt_r(f8_2r['IS']['exp_net_r'])} / OOS {fmt_r(f8_2r['OOS']['exp_net_r'])}。"
            )

    for tf in TFS:
        b = payload["reverse"]["blogger"][tf]
        m = payload["reverse"]["mechanical"][tf]
        cons.append(
            f"`{tf}` 博主轨：{FAM_CN['F6']} 反指判定为「{b['F6_verdict']['label']}」；"
            f"{FAM_CN['F9']} 反指判定为「{b['F9_verdict']['label']}」。"
            f" 机械轨：72h 前高突破「{m['bo_verdict']['label']}」；72h 前低跌破「{m['bd_verdict']['label']}」。"
        )

    # overall reverse honesty
    true_hits = []
    for tf in TFS:
        b = payload["reverse"]["blogger"][tf]
        m = payload["reverse"]["mechanical"][tf]
        if b["F6_verdict"]["is_true_reverse"]:
            true_hits.append(f"{tf} 博主 {FAM_CN['F6']}")
        if b["F9_verdict"]["is_true_reverse"]:
            true_hits.append(f"{tf} 博主 {FAM_CN['F9']}")
        if m["bo_verdict"]["is_true_reverse"]:
            true_hits.append(f"{tf} 机械 72h 前高突破")
        if m["bd_verdict"]["is_true_reverse"]:
            true_hits.append(f"{tf} 机械 72h 前低跌破")
    if true_hits:
        cons.append("达到“真反指”门槛的轨道：" + "、".join(true_hits) + "。即便如此，仍需独立样本外跟踪，不能直接写成下单指令。")
    else:
        cons.append(
            f"四个周期上，{FAM_CN['F6']} / {FAM_CN['F9']} 博主轨与 72h 机械突破跌破轨均未同时满足“真反指”门槛。"
            "更诚实的读法是：这些信号噪音高，反手并不能稳定变成可交易优势。"
        )
    cons.append(
        f"证伪同样成立：若某家族在 IS 为正、OOS 转负，或 {FAM_CN['F8']} 过滤后期望上升但样本掉到不足 20，都不能写成可执行优势。"
    )
    return cons


def main():
    rng = random.Random(SEED)
    print("REPO_ROOT =", REPO_ROOT)
    print("Loading market...")
    mkts = load_and_resample_bybit(MKT_PATH)
    for tf in TFS:
        print(f"  {tf}: {len(mkts[tf]['ts'])} bars")

    print("Loading plans + macro...")
    macro, macro_meta = load_macro()
    plans, funnel = load_family_plans(macro)
    print("  executable:", Counter(p["family"] for p in plans))
    print("  F2 variants:", Counter(p["variant"] for p in plans if p["family"] == "F2"))

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_root_mode": "dynamic_from_file",
        "constraints": {
            "market": "market/bybit_BTCUSDT_perp_15m.csv",
            "tfs": list(TFS),
            "maker_fee": MAKER_FEE,
            "taker_fee": TAKER_FEE,
            "slippage": SLIP_PCT,
            "funding_8h": FUNDING_BASE,
            "is": "2024-2025",
            "oos": "2026",
            "n_perm": N_PERM,
            "seed": SEED,
            "zero_exogenous_indicators": True,
        },
        "macro_meta": macro_meta,
        "sample_funnel": funnel,
        "n_exec_by_family": dict(Counter(p["family"] for p in plans)),
        "n_f8_align_by_family": dict(Counter(p["family"] for p in plans if p["f8_align"])),
        "f2_variant_exec_counts": dict(Counter(p["variant"] for p in plans if p["family"] == "F2")),
    }

    # ----- F2 -----
    print("Running F2 maker / taker / F8...")
    f2_maker, f2_trig = run_blogger_family(plans, mkts, "F2", "fixed_2R", entry_style="maker")
    f2_taker, _ = run_blogger_family(plans, mkts, "F2", "fixed_2R", entry_style="taker")
    f2_payload = {
        "trigger_counts": f2_trig,
        "maker_baseline": {},
        "maker_f8": {},
        "entry_compare": {},
    }
    for tf in TFS:
        maker_trs = f2_maker[tf]
        taker_trs = f2_taker[tf]
        base = {"ALL": pack_trades(maker_trs)}
        f8s = {"ALL": pack_trades([t for t in maker_trs if t["f8_align"]])}
        for v in list(F2_VARIANTS) + ["other_f2"]:
            base[v] = pack_trades([t for t in maker_trs if t["variant"] == v])
            f8s[v] = pack_trades([t for t in maker_trs if t["variant"] == v and t["f8_align"]])
        f2_payload["maker_baseline"][tf] = base
        f2_payload["maker_f8"][tf] = f8s
        mk = pack_trades(maker_trs)
        tk = pack_trades(taker_trs)
        p_all = perm_mean_diff([t["net_r"] for t in maker_trs], [t["net_r"] for t in taker_trs], rng)
        p_is = perm_mean_diff(
            [t["net_r"] for t in maker_trs if t["period"] == "IS"],
            [t["net_r"] for t in taker_trs if t["period"] == "IS"],
            rng,
        )
        p_oos = perm_mean_diff(
            [t["net_r"] for t in maker_trs if t["period"] == "OOS"],
            [t["net_r"] for t in taker_trs if t["period"] == "OOS"],
            rng,
        )
        f2_payload["entry_compare"][tf] = {
            "maker": mk,
            "taker": tk,
            "maker_minus_taker": {
                "delta_exp_r": round(mk["exp_net_r"] - tk["exp_net_r"], 4),
                "p_all": p_all,
                "p_is": p_is,
                "p_oos": p_oos,
            },
        }
        print(f"  F2 {tf}: maker n={mk['n']} exp={mk['exp_net_r']} | taker n={tk['n']} exp={tk['exp_net_r']}")
    payload["f2"] = f2_payload

    # ----- F3/F6/F9 exits -----
    print("Running F3/F6/F9 exit grid...")
    trend = {}
    native_cache = {}
    for fam in ("F3", "F6", "F9"):
        trend[fam] = {"unfiltered": {}, "f8": {}}
        native_cache[fam] = {}
        for tf in TFS:
            trend[fam]["unfiltered"][tf] = {}
            trend[fam]["f8"][tf] = {}
            native_cache[fam][tf] = {}
            for em in EXIT_MODES:
                trs_map, _ = run_blogger_family(plans, mkts, fam, em, entry_style="native")
                trs = trs_map[tf]
                native_cache[fam][tf][em] = trs
                trend[fam]["unfiltered"][tf][em] = pack_trades(trs)
                trend[fam]["f8"][tf][em] = pack_trades([t for t in trs if t["f8_align"]])
            print(
                f"  {fam} {tf} 2R n={trend[fam]['unfiltered'][tf]['fixed_2R']['n']} "
                f"exp={trend[fam]['unfiltered'][tf]['fixed_2R']['exp_net_r']}"
            )
    payload["trend_exits"] = trend

    # ----- reverse -----
    print("Running reverse-indicator tests...")
    reverse = {"blogger": {}, "mechanical": {}}
    for tf in TFS:
        reverse["blogger"][tf] = {}
        f6_nat = native_cache["F6"][tf]["fixed_2R"]
        f9_nat = native_cache["F9"][tf]["fixed_2R"]
        f6_rev_map, _ = run_blogger_family(plans, mkts, "F6", "fixed_2R", entry_style="reverse")
        f9_rev_map, _ = run_blogger_family(plans, mkts, "F9", "fixed_2R", entry_style="reverse")
        f6_rev = f6_rev_map[tf]
        f9_rev = f9_rev_map[tf]
        packs = {
            "F6_native": f6_nat,
            "F6_reverse": f6_rev,
            "F9_native": f9_nat,
            "F9_reverse": f9_rev,
        }
        for k, trs in packs.items():
            rs = [t["net_r"] for t in trs]
            reverse["blogger"][tf][k] = {
                "stats": pack_trades(trs),
                "p_vs_zero": perm_mean_vs_zero(rs, rng),
            }
        reverse["blogger"][tf]["F6_verdict"] = reverse_verdict(
            reverse["blogger"][tf]["F6_native"]["stats"],
            reverse["blogger"][tf]["F6_reverse"]["stats"],
            reverse["blogger"][tf]["F6_native"]["p_vs_zero"],
            reverse["blogger"][tf]["F6_reverse"]["p_vs_zero"],
        )
        reverse["blogger"][tf]["F9_verdict"] = reverse_verdict(
            reverse["blogger"][tf]["F9_native"]["stats"],
            reverse["blogger"][tf]["F9_reverse"]["stats"],
            reverse["blogger"][tf]["F9_native"]["p_vs_zero"],
            reverse["blogger"][tf]["F9_reverse"]["p_vs_zero"],
        )

        reverse["mechanical"][tf] = {}
        mech_trs = {}
        for mode in ("bo_long", "bo_short", "bd_short", "bd_long"):
            trs = run_mech_72h(mkts, tf, mode, exit_mode="fixed_2R")
            mech_trs[mode] = trs
            rs = [t["net_r"] for t in trs]
            reverse["mechanical"][tf][mode] = {
                "stats": pack_trades(trs),
                "p_vs_zero": perm_mean_vs_zero(rs, rng),
            }
            print(f"  mech {tf} {mode}: n={len(trs)} exp={reverse['mechanical'][tf][mode]['stats']['exp_net_r']}")
        reverse["mechanical"][tf]["bo_verdict"] = reverse_verdict(
            reverse["mechanical"][tf]["bo_long"]["stats"],
            reverse["mechanical"][tf]["bo_short"]["stats"],
            reverse["mechanical"][tf]["bo_long"]["p_vs_zero"],
            reverse["mechanical"][tf]["bo_short"]["p_vs_zero"],
        )
        reverse["mechanical"][tf]["bd_verdict"] = reverse_verdict(
            reverse["mechanical"][tf]["bd_short"]["stats"],
            reverse["mechanical"][tf]["bd_long"]["stats"],
            reverse["mechanical"][tf]["bd_short"]["p_vs_zero"],
            reverse["mechanical"][tf]["bd_long"]["p_vs_zero"],
        )
    payload["reverse"] = reverse
    payload["conclusions"] = make_conclusions(payload)

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    md = build_markdown(payload)
    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write(md)
    print("Wrote", OUT_JSON)
    print("Wrote", OUT_MD)
    print("JSON bytes", os.path.getsize(OUT_JSON), "MD bytes", os.path.getsize(OUT_MD))


if __name__ == "__main__":
    main()
