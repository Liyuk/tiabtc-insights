#!/usr/bin/env python3
"""
Mining Task 2: Binance Spot vs Bybit Perpetual Dual-Source Basis & Volume Divergence
Dual-track validation:
  1. Creator signals (F1 sweep-reclaim long, F4 resistance short, L3_grok_enriched)
  2. Completely video-free objective strategies (L0_72h, D4, D6) across 15m / 1H / 4H

Strict constraints:
  - Dynamic REPO_ROOT (zero hardcoded absolute paths).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead: features at bar i use only closed bars <= i;
    creator trigger monitoring starts at first full TF bar with open_time_ms > published_at_ms;
    same-bar SL/TP conflict => SL first.
  - Bybit VIP0: Maker 0.02%, Taker 0.055% + slippage 0.03%.
  - 8h perpetual funding rate baseline: 0.01%/8h (long pays, short receives) at UTC 00/08/16.
  - Strict IS (2024-2025) vs OOS (2026) separation.
"""
import bisect
import csv
import datetime as dt
import json
import math
import random
import statistics
from collections import Counter, defaultdict, deque
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SPOT_PATH = REPO_ROOT / "market" / "BTCUSDT_15m.csv"
PERP_PATH = REPO_ROOT / "market" / "bybit_BTCUSDT_perp_15m.csv"
CLEANED_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_trade_plans_cleaned_v1.jsonl"
MACRO_FINAL_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_video_macro_bias_762_final.jsonl"
ORIG_JSONL = REPO_ROOT / "dataset" / "trade_plans.jsonl"
MAPPED_CSV = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"

OUT_JSON = REPO_ROOT / "reports" / "experiments" / "2026-12-24_spot_perp_basis_alpha.json"
OUT_MD = REPO_ROOT / "reports" / "experiments" / "2026-12-24_spot_perp_basis_and_volume_alpha.md"

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001  # 0.01% per 8h (long pays, short receives)
BUF_PCT = 0.003
TP_R = 2.0

TFS = ("15m", "1H", "4H")
TF_DEFAULTS = {
    "15m": {"step_ms": 900_000, "sub": 1, "trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H":  {"step_ms": 3_600_000, "sub": 4, "trig_bars": 168, "hold_bars": 72, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
    "4H":  {"step_ms": 14_400_000, "sub": 16, "trig_bars": 42, "hold_bars": 18, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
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

N_PERM = 2000
N_BOOT = 1000
SEED = 42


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


def percentile(sorted_vals, q):
    if not sorted_vals:
        return 0.0
    pos = (len(sorted_vals) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (pos - lo)


def rolling_median_sorted(values, window):
    """Fast O(n * window_log) rolling median using sorted list via bisect."""
    n = len(values)
    out = [None] * n
    buf = deque()
    sbuf = []
    for i, v in enumerate(values):
        buf.append(v)
        bisect.insort(sbuf, v)
        if len(buf) > window:
            old = buf.popleft()
            idx = bisect.bisect_left(sbuf, old)
            sbuf.pop(idx)
        if len(buf) >= max(5, window // 2):
            m = len(sbuf)
            if m % 2 == 1:
                out[i] = sbuf[m // 2]
            else:
                out[i] = 0.5 * (sbuf[m // 2 - 1] + sbuf[m // 2])
    return out


def rolling_median_prev(values, window):
    """Strictly prior rolling median of values[i-window : i] (excluding i)."""
    n = len(values)
    out = [None] * n
    buf = deque()
    sbuf = []
    for i, v in enumerate(values):
        if len(buf) >= max(5, window // 2):
            m = len(sbuf)
            if m % 2 == 1:
                out[i] = sbuf[m // 2]
            else:
                out[i] = 0.5 * (sbuf[m // 2 - 1] + sbuf[m // 2])
        buf.append(v)
        bisect.insort(sbuf, v)
        if len(buf) > window:
            old = buf.popleft()
            idx = bisect.bisect_left(sbuf, old)
            sbuf.pop(idx)
    return out


def load_and_align_spot_perp(spot_path, perp_path):
    spot = {}
    spot_dups = 0
    with open(spot_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = int(r["open_time_ms"])
            if t in spot:
                spot_dups += 1
            spot[t] = (
                float(r["open"]), float(r["high"]), float(r["low"]),
                float(r["close"]), float(r["volume"])
            )

    perp = {}
    perp_dups = 0
    with open(perp_path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = int(r["open_time_ms"])
            if t in perp:
                perp_dups += 1
            perp[t] = (
                float(r["open"]), float(r["high"]), float(r["low"]),
                float(r["close"]), float(r["volume"])
            )

    spot_keys = set(spot.keys())
    perp_keys = set(perp.keys())
    common = sorted(spot_keys & perp_keys)
    spot_only = sorted(spot_keys - perp_keys)
    perp_only = sorted(perp_keys - spot_keys)

    step = 900_000
    min_t, max_t = common[0], common[-1]
    expected_in_span = int((max_t - min_t) // step + 1)
    missing_in_common = expected_in_span - len(common)

    ts15, o15, h15, l15, c15, pv15 = [], [], [], [], [], []
    so15, sh15, sl15, sc15, sv15 = [], [], [], [], []
    for t in common:
        po, ph, pl, pc, pv = perp[t]
        so, sh, sl, sc, sv = spot[t]
        ts15.append(t)
        o15.append(po); h15.append(ph); l15.append(pl); c15.append(pc); pv15.append(pv)
        so15.append(so); sh15.append(sh); sl15.append(sl); sc15.append(sc); sv15.append(sv)

    def build_tf(step_ms, expected_sub):
        if expected_sub == 1:
            d = {
                "ts": ts15, "o": o15, "h": h15, "l": l15, "c": c15, "pv": pv15,
                "so": so15, "sh": sh15, "sl": sl15, "sc": sc15, "sv": sv15,
                "step_ms": step_ms,
            }
        else:
            buckets = defaultdict(list)
            for i, t in enumerate(ts15):
                buckets[(t // step_ms) * step_ms].append(i)
            ts, o, h, l, c, pv = [], [], [], [], [], []
            so, sh, sl, sc, sv = [], [], [], [], []
            for b in sorted(buckets.keys()):
                ix = buckets[b]
                if len(ix) < expected_sub:
                    continue
                ts.append(b)
                o.append(o15[ix[0]])
                h.append(max(h15[j] for j in ix))
                l.append(min(l15[j] for j in ix))
                c.append(c15[ix[-1]])
                pv.append(sum(pv15[j] for j in ix))
                so.append(so15[ix[0]])
                sh.append(max(sh15[j] for j in ix))
                sl.append(min(sl15[j] for j in ix))
                sc.append(sc15[ix[-1]])
                sv.append(sum(sv15[j] for j in ix))
            d = {
                "ts": ts, "o": o, "h": h, "l": l, "c": c, "pv": pv,
                "so": so, "sh": sh, "sl": sl, "sc": sc, "sv": sv,
                "step_ms": step_ms,
            }
        add_micro_features(d)
        return d

    def add_micro_features(d):
        n = len(d["ts"])
        step_ms = d["step_ms"]
        bars_24h = max(1, int(86_400_000 // step_ms))
        bars_7d = max(1, int(7 * 86_400_000 // step_ms))

        basis_bps = [
            (d["c"][i] - d["sc"][i]) / d["sc"][i] * 10000.0 if d["sc"][i] > 0 else 0.0
            for i in range(n)
        ]
        # Causal rolling medians using closed bars <= i
        med_basis_24h = rolling_median_sorted(basis_bps, bars_24h)
        med_basis_7d = rolling_median_sorted(basis_bps, bars_7d)
        basis_dev_24h = [
            (basis_bps[i] - med_basis_24h[i]) if med_basis_24h[i] is not None else None
            for i in range(n)
        ]
        basis_dev_7d = [
            (basis_bps[i] - med_basis_7d[i]) if med_basis_7d[i] is not None else None
            for i in range(n)
        ]
        basis_chg_24h = [
            (basis_bps[i] - basis_bps[i - bars_24h]) if i >= bars_24h else None
            for i in range(n)
        ]

        sv_med20 = rolling_median_prev(d["sv"], 20)
        pv_med20 = rolling_median_prev(d["pv"], 20)
        spot_perp_vol_rel = [None] * n
        for i in range(n):
            if sv_med20[i] and pv_med20[i] and sv_med20[i] > 0 and pv_med20[i] > 0 and d["pv"][i] > 0:
                s_ratio = d["sv"][i] / sv_med20[i]
                p_ratio = d["pv"][i] / pv_med20[i]
                if p_ratio > 0:
                    spot_perp_vol_rel[i] = s_ratio / p_ratio

        spot_lead_bps = [None] * n
        for i in range(n):
            if d["so"][i] > 0 and d["o"][i] > 0:
                s_ret = (d["sc"][i] - d["so"][i]) / d["so"][i]
                p_ret = (d["c"][i] - d["o"][i]) / d["o"][i]
                spot_lead_bps[i] = (s_ret - p_ret) * 10000.0

        d["basis_bps"] = basis_bps
        d["med_basis_7d"] = med_basis_7d
        d["basis_dev_24h_bps"] = basis_dev_24h
        d["basis_dev_7d_bps"] = basis_dev_7d
        d["basis_chg_24h_bps"] = basis_chg_24h
        d["spot_perp_vol_rel"] = spot_perp_vol_rel
        d["spot_lead_bps"] = spot_lead_bps

    mkts = {tf: build_tf(TF_DEFAULTS[tf]["step_ms"], TF_DEFAULTS[tf]["sub"]) for tf in TFS}

    alignment_report = {
        "spot_rows": len(spot),
        "perp_rows": len(perp),
        "spot_duplicates": spot_dups,
        "perp_duplicates": perp_dups,
        "aligned_15m_rows": len(common),
        "spot_only_count": len(spot_only),
        "perp_only_count": len(perp_only),
        "overlap_pct_of_perp": round(len(common) * 100.0 / len(perp), 4) if perp else 0.0,
        "overlap_pct_of_spot": round(len(common) * 100.0 / len(spot), 4) if spot else 0.0,
        "expected_15m_in_common_span": expected_in_span,
        "missing_15m_in_common_span": missing_in_common,
        "coverage_pct_in_common_span": round(len(common) * 100.0 / expected_in_span, 4) if expected_in_span else 0.0,
        "common_start_utc": dt.datetime.fromtimestamp(min_t / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "common_end_utc": dt.datetime.fromtimestamp(max_t / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "spot_only_sample_utc": [
            dt.datetime.fromtimestamp(t / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for t in spot_only[:5]
        ],
        "tf_bar_counts": {tf: len(mkts[tf]["ts"]) for tf in TFS},
    }
    return mkts, alignment_report


def summarize_feature_distributions(mkts):
    out = {}
    feats = ("basis_bps", "basis_dev_7d_bps", "basis_dev_24h_bps", "basis_chg_24h_bps", "spot_perp_vol_rel", "spot_lead_bps")
    for tf in TFS:
        m = mkts[tf]
        tf_out = {}
        for fn in feats:
            vals_all, vals_is, vals_oos = [], [], []
            arr = m[fn]
            ts = m["ts"]
            for i, v in enumerate(arr):
                t = ts[i]
                if t < START_MS or t > END_MS or v is None or math.isnan(v) or math.isinf(v):
                    continue
                vals_all.append(v)
                if t >= OOS_START_MS:
                    vals_oos.append(v)
                else:
                    vals_is.append(v)
            tf_out[fn] = {}
            for lbl, vs in (("all", vals_all), ("IS", vals_is), ("OOS", vals_oos)):
                sv = sorted(vs)
                tf_out[fn][lbl] = {
                    "n": len(sv),
                    "mean": round(sum(sv) / len(sv), 3) if sv else 0.0,
                    "p10": round(percentile(sv, 0.10), 3),
                    "p25": round(percentile(sv, 0.25), 3),
                    "p50": round(percentile(sv, 0.50), 3),
                    "p75": round(percentile(sv, 0.75), 3),
                    "p90": round(percentile(sv, 0.90), 3),
                }
        out[tf] = tf_out
    return out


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


def attach_micro_features(tr, mkt, idx):
    tr["basis_bps"] = mkt["basis_bps"][idx]
    tr["basis_dev_7d_bps"] = mkt["basis_dev_7d_bps"][idx]
    tr["basis_dev_24h_bps"] = mkt["basis_dev_24h_bps"][idx]
    tr["basis_chg_24h_bps"] = mkt["basis_chg_24h_bps"][idx]
    tr["spot_perp_vol_rel"] = mkt["spot_perp_vol_rel"][idx]
    tr["spot_lead_bps"] = mkt["spot_lead_bps"][idx]
    return tr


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

    tr = {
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
    return attach_micro_features(tr, mkt, entry_idx)


def calc_stats(trades, years_span=3.0):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0, "sharpe": 0.0}
    nr = [t["net_r"] for t in trades]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    wr = len(wins) * 100.0 / n
    pf = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    exp_n = sum(nr) / n
    std_r = statistics.pstdev(nr) if n > 1 else 0.0
    sharpe = (exp_n / std_r) * math.sqrt(n / years_span) if std_r > 0 else 0.0
    return {
        "n": n,
        "wr_pct": round(wr, 1),
        "exp_net_r": round(exp_n, 4),
        "sum_net_r": round(sum(nr), 2),
        "pf": round(pf, 3),
        "sharpe": round(sharpe, 2),
    }


def split_stats(trades):
    is_tr = [t for t in trades if t["period"] == "IS"]
    oos_tr = [t for t in trades if t["period"] == "OOS"]
    return {
        "all": calc_stats(trades, 3.0),
        "IS": calc_stats(is_tr, 2.0),
        "OOS": calc_stats(oos_tr, 1.0),
    }


def perm_test_diff(a_vals, b_vals, rng, n_perm=N_PERM):
    """Two-sided permutation test for mean(a) - mean(b)."""
    if len(a_vals) < 3 or len(b_vals) < 3:
        return None
    obs = sum(a_vals) / len(a_vals) - sum(b_vals) / len(b_vals)
    pool = list(a_vals) + list(b_vals)
    na = len(a_vals)
    total = sum(pool)
    nb = len(b_vals)
    cnt = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        sa = sum(pool[:na])
        d = sa / na - (total - sa) / nb
        if abs(d) >= abs(obs) - 1e-12:
            cnt += 1
    return round((cnt + 1) / (n_perm + 1), 4)


def compare_filter(trades, pred_fn, rng):
    """Split trades into pass (pred_fn=True) vs fail (pred_fn=False) and compute stats + diff + p-value."""
    passed, failed = [], []
    for t in trades:
        res = pred_fn(t)
        if res is None:
            continue
        if res:
            passed.append(t)
        else:
            failed.append(t)
    p_vals = [t["net_r"] for t in passed]
    f_vals = [t["net_r"] for t in failed]
    base_all = calc_stats(passed + failed, 3.0)
    sp = split_stats(passed)
    sf = split_stats(failed)
    diff_all = (sp["all"]["exp_net_r"] - sf["all"]["exp_net_r"]) if (passed and failed) else 0.0
    diff_vs_base = (sp["all"]["exp_net_r"] - base_all["exp_net_r"]) if (passed and (passed or failed)) else 0.0
    pval_all = perm_test_diff(p_vals, f_vals, rng)
    pval_oos = perm_test_diff(
        [t["net_r"] for t in passed if t["period"] == "OOS"],
        [t["net_r"] for t in failed if t["period"] == "OOS"],
        rng,
        n_perm=1000,
    )
    return {
        "pass": sp,
        "fail": sf,
        "diff_pass_minus_fail_all": round(diff_all, 4),
        "diff_pass_minus_base_all": round(diff_vs_base, 4),
        "p_val_pass_vs_fail": pval_all,
        "p_val_oos": pval_oos,
    }


# ─────────────────────────────────────────────────────────────
# Creator signals loader & trigger matcher (parity with wrapup)
# ─────────────────────────────────────────────────────────────
def load_plans_and_macro():
    csv_map = {}
    with open(MAPPED_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            csv_map[r["plan_id"]] = r

    retro_map = {}
    with open(ORIG_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            retro_map[p["plan_id"]] = bool(p.get("retrospective", False))

    macro_final = {}
    with open(MACRO_FINAL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            macro_final[r["chrono_id"]] = r

    plans = []
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            pid = p["plan_id"]
            cid = p["chrono_id"]
            if p.get("is_tp_only", False) or not p.get("rep_clean", True):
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
                "direction": d,
                "grade": grade,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": parse_float(he.get("stop_price")),
                "macro_bias": mf.get("macro_bias", "neutral"),
            })
    return plans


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
                    swept = True; sweep_low = l[i]; sweep_bars = 1
                elif swept:
                    sweep_low = min(sweep_low, l[i]); sweep_bars += 1
                    if sweep_bars > 4:
                        swept = False; sweep_low = None
            elif swept and c[i] >= lvl:
                if sweep_low >= lvl * (1.0 - max_dip):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_low}
                swept = False; sweep_low = None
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
                    swept = True; sweep_high = h[i]; sweep_bars = 1
                elif swept:
                    sweep_high = max(sweep_high, h[i]); sweep_bars += 1
                    if sweep_bars > 4:
                        swept = False; sweep_high = None
            elif swept and c[i] <= lvl:
                if sweep_high <= lvl * (1.0 + max_dip):
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_high}
                swept = False; sweep_high = None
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
            return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": lvl * (0.992 if d == "long" else 1.008)}
    return None


def macro_ok(cand):
    mb = cand["macro_bias"]
    return (mb == cand["direction"]) or (mb == "both")


# ─────────────────────────────────────────────────────────────
# Video-free objective strategies: L0_72h, D4, D6
# ─────────────────────────────────────────────────────────────
def run_l0_72h(mkt, tf_name, direction):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    lb_bars = max(1, int(round(72 * 3_600_000 / step)))
    n = len(ts)
    cooldown = max(1, cfg["hold_bars"] // 4)
    last_entry = -999999
    trades = []
    for i in range(lb_bars, n - 2):
        t = ts[i]
        if t < START_MS or t > END_MS or i <= last_entry + cooldown:
            continue
        if direction == "long":
            lvl = min(l[i - lb_bars:i])
            if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name, trade_id=f"L0_72h_{tf_name}_L_{i}")
                if tr:
                    trades.append(tr); last_entry = i
        else:
            lvl = max(h[i - lb_bars:i])
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name, trade_id=f"L0_72h_{tf_name}_S_{i}")
                if tr:
                    trades.append(tr); last_entry = i
    return trades


def run_algo_mode(mkt, tf_name, direction, mode, swings_tf):
    """
    D4: >=2 touches (0.5% in 14D) + 30D edge (<=0.45 long / >=0.55 short) + 7D bias (>=0 / <=0)
    D6: >=2 touches (0.5% in 30D), span >=12h, bounce >=1.5% (48h window), clean unswept 72h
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
    refresh_every = max(1, int(24 * 3_600_000 // step))

    lo_i, lo_v, hi_i, hi_v = swings_tf
    s_idx = lo_i if is_low else hi_i
    s_val = lo_v if is_low else hi_v

    use_d6 = (mode == "D6")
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

        for lvl in active_levels:
            if is_low:
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name, trade_id=f"{mode}_{tf_name}_L_{i}")
                    if tr:
                        trades.append(tr); last_entry = i
                    break
            else:
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name, trade_id=f"{mode}_{tf_name}_S_{i}")
                    if tr:
                        trades.append(tr); last_entry = i
                    break
    return trades


# ─────────────────────────────────────────────────────────────
# Filter predicates
# ─────────────────────────────────────────────────────────────
def pred_basis_dev7_aligned(t):
    v = t["basis_dev_7d_bps"]
    if v is None:
        return None
    return (v < 0.0) if t["direction"] == "long" else (v > 0.0)


def pred_basis_dev7_strong(t):
    v = t["basis_dev_7d_bps"]
    if v is None:
        return None
    return (v < -2.0) if t["direction"] == "long" else (v > 2.0)


def pred_basis_chg24_aligned(t):
    v = t["basis_chg_24h_bps"]
    if v is None:
        return None
    return (v < 0.0) if t["direction"] == "long" else (v > 0.0)


def pred_spot_vol_10(t):
    v = t["spot_perp_vol_rel"]
    return None if v is None else (v > 1.0)


def pred_spot_vol_12(t):
    v = t["spot_perp_vol_rel"]
    return None if v is None else (v > 1.2)


def pred_spot_lead_aligned(t):
    v = t["spot_lead_bps"]
    if v is None:
        return None
    return (v > 0.0) if t["direction"] == "long" else (v < 0.0)


def pred_basis_and_vol10(t):
    b = pred_basis_dev7_aligned(t)
    v = pred_spot_vol_10(t)
    if b is None or v is None:
        return None
    return b and v


def pred_basis_and_lead(t):
    b = pred_basis_dev7_aligned(t)
    s = pred_spot_lead_aligned(t)
    if b is None or s is None:
        return None
    return b and s


def pred_all_3(t):
    b = pred_basis_dev7_aligned(t)
    v = pred_spot_vol_10(t)
    s = pred_spot_lead_aligned(t)
    if b is None or v is None or s is None:
        return None
    return b and v and s


def tertile_analysis(trades, val_fn):
    pairs = []
    for t in trades:
        v = val_fn(t)
        if v is not None:
            pairs.append((v, t))
    if len(pairs) < 9:
        return None
    pairs.sort(key=lambda x: x[0])
    n = len(pairs)
    q1 = n // 3
    q2 = (2 * n) // 3
    lo = [x[1] for x in pairs[:q1]]
    mid = [x[1] for x in pairs[q1:q2]]
    hi = [x[1] for x in pairs[q2:]]
    return {
        "cut_low_max": round(pairs[q1 - 1][0], 3),
        "cut_high_min": round(pairs[q2][0], 3),
        "low": split_stats(lo),
        "mid": split_stats(mid),
        "high": split_stats(hi),
    }


def main():
    rng = random.Random(SEED)
    print("Loading and aligning Binance Spot vs Bybit Perp 15m...")
    mkts, align_report = load_and_align_spot_perp(SPOT_PATH, PERP_PATH)
    print(f"Aligned 15m: {align_report['aligned_15m_rows']} bars ({align_report['overlap_pct_of_perp']}% of perp, {align_report['coverage_pct_in_common_span']}% span coverage)")

    feat_dists = summarize_feature_distributions(mkts)

    print("Loading creator plans and macro bias...")
    plans = load_plans_and_macro()
    f1f4_plans = [p for p in plans if p["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")]

    creator_results = {}
    for tf in TFS:
        m = mkts[tf]
        tr_all_f1, tr_all_f4, tr_l3_f1, tr_l3_f4 = [], [], [], []
        for p in f1f4_plans:
            hit = find_trigger(p, m, tf)
            if not hit:
                continue
            tr = settle_trade(
                m, hit["idx"], hit["entry"], hit["sweep_ext"], p["direction"], tf,
                is_limit=hit["is_limit"], orig_stop=p["orig_stop"], trade_id=f"{tf}_{p['plan_id']}"
            )
            if not tr:
                continue
            tr["family"] = p["family"]
            tr["macro_ok"] = macro_ok(p)
            if p["family"] == "F1_sweep_reclaim_long":
                tr_all_f1.append(tr)
                if tr["macro_ok"]:
                    tr_l3_f1.append(tr)
            else:
                tr_all_f4.append(tr)
                if tr["macro_ok"]:
                    tr_l3_f4.append(tr)

        tr_l3_comb = tr_l3_f1 + tr_l3_f4
        tr_all_comb = tr_all_f1 + tr_all_f4

        tf_res = {
            "baselines": {
                "F1_all": split_stats(tr_all_f1),
                "F4_all": split_stats(tr_all_f4),
                "F1_F4_all": split_stats(tr_all_comb),
                "F1_L3": split_stats(tr_l3_f1),
                "F4_L3": split_stats(tr_l3_f4),
                "L3_grok_enriched": split_stats(tr_l3_comb),
            },
            "tests": {
                "F1_L3": {
                    "basis_dev_7d_lt_0": compare_filter(tr_l3_f1, lambda t: None if t["basis_dev_7d_bps"] is None else t["basis_dev_7d_bps"] < 0.0, rng),
                    "basis_dev_7d_lt_neg2": compare_filter(tr_l3_f1, lambda t: None if t["basis_dev_7d_bps"] is None else t["basis_dev_7d_bps"] < -2.0, rng),
                    "basis_chg_24h_lt_0": compare_filter(tr_l3_f1, lambda t: None if t["basis_chg_24h_bps"] is None else t["basis_chg_24h_bps"] < 0.0, rng),
                    "spot_vol_rel_gt_1.0": compare_filter(tr_l3_f1, pred_spot_vol_10, rng),
                    "spot_vol_rel_gt_1.2": compare_filter(tr_l3_f1, pred_spot_vol_12, rng),
                    "spot_lead_bps_gt_0": compare_filter(tr_l3_f1, lambda t: None if t["spot_lead_bps"] is None else t["spot_lead_bps"] > 0.0, rng),
                },
                "F4_L3": {
                    "basis_dev_7d_gt_0": compare_filter(tr_l3_f4, lambda t: None if t["basis_dev_7d_bps"] is None else t["basis_dev_7d_bps"] > 0.0, rng),
                    "basis_dev_7d_gt_pos2": compare_filter(tr_l3_f4, lambda t: None if t["basis_dev_7d_bps"] is None else t["basis_dev_7d_bps"] > 2.0, rng),
                    "basis_chg_24h_gt_0": compare_filter(tr_l3_f4, lambda t: None if t["basis_chg_24h_bps"] is None else t["basis_chg_24h_bps"] > 0.0, rng),
                    "spot_vol_rel_gt_1.0": compare_filter(tr_l3_f4, pred_spot_vol_10, rng),
                    "spot_vol_rel_gt_1.2": compare_filter(tr_l3_f4, pred_spot_vol_12, rng),
                    "spot_lead_bps_lt_0": compare_filter(tr_l3_f4, lambda t: None if t["spot_lead_bps"] is None else t["spot_lead_bps"] < 0.0, rng),
                },
                "F1_F4_all": {
                    "basis_dev_7d_aligned": compare_filter(tr_all_comb, pred_basis_dev7_aligned, rng),
                    "basis_dev_7d_strong": compare_filter(tr_all_comb, pred_basis_dev7_strong, rng),
                    "basis_chg_24h_aligned": compare_filter(tr_all_comb, pred_basis_chg24_aligned, rng),
                    "spot_vol_rel_gt_1.0": compare_filter(tr_all_comb, pred_spot_vol_10, rng),
                    "spot_vol_rel_gt_1.2": compare_filter(tr_all_comb, pred_spot_vol_12, rng),
                    "spot_lead_aligned": compare_filter(tr_all_comb, pred_spot_lead_aligned, rng),
                    "basis_and_vol1.0": compare_filter(tr_all_comb, pred_basis_and_vol10, rng),
                    "basis_and_lead": compare_filter(tr_all_comb, pred_basis_and_lead, rng),
                    "all_3_aligned": compare_filter(tr_all_comb, pred_all_3, rng),
                },
                "L3_grok_enriched": {
                    "basis_dev_7d_aligned": compare_filter(tr_l3_comb, pred_basis_dev7_aligned, rng),
                    "basis_dev_7d_strong": compare_filter(tr_l3_comb, pred_basis_dev7_strong, rng),
                    "basis_chg_24h_aligned": compare_filter(tr_l3_comb, pred_basis_chg24_aligned, rng),
                    "spot_vol_rel_gt_1.0": compare_filter(tr_l3_comb, pred_spot_vol_10, rng),
                    "spot_vol_rel_gt_1.2": compare_filter(tr_l3_comb, pred_spot_vol_12, rng),
                    "spot_lead_aligned": compare_filter(tr_l3_comb, pred_spot_lead_aligned, rng),
                    "basis_and_vol1.0": compare_filter(tr_l3_comb, pred_basis_and_vol10, rng),
                    "basis_and_lead": compare_filter(tr_l3_comb, pred_basis_and_lead, rng),
                    "all_3_aligned": compare_filter(tr_l3_comb, pred_all_3, rng),
                },
            },
            "tertiles_L3": {
                "basis_dev_7d_dir_aligned": tertile_analysis(
                    tr_l3_comb,
                    lambda t: None if t["basis_dev_7d_bps"] is None else (-t["basis_dev_7d_bps"] if t["direction"] == "long" else t["basis_dev_7d_bps"])
                ),
                "spot_perp_vol_rel": tertile_analysis(tr_l3_comb, lambda t: t["spot_perp_vol_rel"]),
                "spot_lead_dir_aligned": tertile_analysis(
                    tr_l3_comb,
                    lambda t: None if t["spot_lead_bps"] is None else (t["spot_lead_bps"] if t["direction"] == "long" else -t["spot_lead_bps"])
                ),
            },
        }
        creator_results[tf] = tf_res
        print(f"  Creator {tf}: F1+F4 all={len(tr_all_comb)}, L3={len(tr_l3_comb)} (F1={len(tr_l3_f1)}, F4={len(tr_l3_f4)})")

    print("Running video-free objective strategies (L0_72h, D4, D6)...")
    filters = {
        "basis_dev_7d_aligned": pred_basis_dev7_aligned,
        "basis_dev_7d_strong": pred_basis_dev7_strong,
        "basis_chg_24h_aligned": pred_basis_chg24_aligned,
        "spot_vol_rel_gt_1.0": pred_spot_vol_10,
        "spot_vol_rel_gt_1.2": pred_spot_vol_12,
        "spot_lead_aligned": pred_spot_lead_aligned,
        "basis_and_vol1.0": pred_basis_and_vol10,
        "basis_and_lead": pred_basis_and_lead,
        "all_3_aligned": pred_all_3,
    }
    algo_results = {}
    for tf in TFS:
        m = mkts[tf]
        sw = precompute_swings(m["h"], m["l"], TF_DEFAULTS[tf]["k"])
        algo_results[tf] = {}
        for strat in ("L0_72h", "D4", "D6"):
            if strat == "L0_72h":
                tl = run_l0_72h(m, tf, "long")
                ts_ = run_l0_72h(m, tf, "short")
            else:
                tl = run_algo_mode(m, tf, "long", strat, sw)
                ts_ = run_algo_mode(m, tf, "short", strat, sw)
            comb = tl + ts_
            strat_res = {
                "baseline": split_stats(comb),
                "baseline_long": split_stats(tl),
                "baseline_short": split_stats(ts_),
                "filters": {},
                "filters_long": {},
                "filters_short": {},
            }
            for fname, fpred in filters.items():
                strat_res["filters"][fname] = compare_filter(comb, fpred, rng)
                strat_res["filters_long"][fname] = compare_filter(tl, fpred, rng)
                strat_res["filters_short"][fname] = compare_filter(ts_, fpred, rng)
            algo_results[tf][strat] = strat_res
            print(f"  Algo {tf} {strat}: N={len(comb)} (L={len(tl)}, S={len(ts_)})")

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "cost_model": {
            "maker_fee": MAKER_FEE,
            "taker_fee": TAKER_FEE,
            "slippage": SLIP_PCT,
            "funding_8h_base": FUNDING_BASE,
            "same_bar_conflict": "sl_first",
            "is_period": "2024-01-02..2025-12-31",
            "oos_period": "2026-01-01..2026-12-22",
        },
        "alignment": align_report,
        "feature_distributions": feat_dists,
        "creator_signals": creator_results,
        "video_free_strategies": algo_results,
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT_JSON}")

    write_markdown_report(payload)
    print(f"Wrote {OUT_MD}")


def fmt_r(v):
    if v is None:
        return "—"
    return f"{v:+.3f}R"


def fmt_p(v):
    if v is None:
        return "—"
    return f"{v:.4f}" + ("*" if v < 0.05 else "")


def write_markdown_report(data):
    al = data["alignment"]
    lines = []
    lines.append("# 挖掘 2：Binance 现货 vs Bybit 永续双数据源基差与量能背离（博主信号 + 脱离视频双轨验证）")
    lines.append("")
    lines.append(f"> 生成时间：`{data['generated_at_utc']}` | 数据源：`market/BTCUSDT_15m.csv`（Binance Spot）+ `market/bybit_BTCUSDT_perp_15m.csv`（Bybit Perp）")
    lines.append("> 成本口径：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`）+ 8h 永续资金费率基准 **`0.01%/8h`（多付空收）**；同柱 SL/TP 冲突按先止损结算。")
    lines.append("> 零外源指标与防未来函数：严禁 EMA/MA/RSI/ATR/BB；所有基差、放量比与领涨/领跌强度均仅使用**已收盘历史 K 线**（<= 触发柱 `i`）；样本严格划分 **IS（2024–2025）** vs **OOS（2026）**。")
    lines.append("")
    lines.append("## 1. 双数据源精确对齐与覆盖率")
    lines.append("")
    lines.append(f"- **Binance Spot 15m 原始行数**：`{al['spot_rows']}`（重复 `{al['spot_duplicates']}`）")
    lines.append(f"- **Bybit Perp 15m 原始行数**：`{al['perp_rows']}`（重复 `{al['perp_duplicates']}`）")
    lines.append(f"- **按 `open_time_ms` 精确对齐 15m 行数**：**`{al['aligned_15m_rows']}`**（占 Bybit Perp **`{al['overlap_pct_of_perp']}%`**，占 Binance Spot `{al['overlap_pct_of_spot']}%`）")
    lines.append(f"- **共同时间窗跨度**：`{al['common_start_utc']}` ~ `{al['common_end_utc']}`，理论柱数 `{al['expected_15m_in_common_span']}`，缺失 `{al['missing_15m_in_common_span']}`，覆盖率 **`{al['coverage_pct_in_common_span']}%`**")
    lines.append(f"- **仅 Spot 存在 / 仅 Perp 存在**：`{al['spot_only_count']}`（多为 2026-12-24 尾部 5 根超出 Bybit 截至时间） / `{al['perp_only_count']}`")
    lines.append(f"- **完整重采样对齐 K 线数**：`15m = {al['tf_bar_counts']['15m']}`，`1H = {al['tf_bar_counts']['1H']}`，`4H = {al['tf_bar_counts']['4H']}`")
    lines.append("")

    lines.append("## 2. 微观特征分布（已收盘 K 线，2024–2026）")
    lines.append("")
    lines.append("| TF | 特征 | 样本 | P10 | 中位数(P50) | P90 | 均值 |")
    lines.append("|---|---|---|---:|---:|---:|---:|")
    feat_names = {
        "basis_bps": "永续-现货基差 `basis_bps`",
        "basis_dev_7d_bps": "相对7D中位偏移 `basis_dev_7d_bps`",
        "basis_chg_24h_bps": "24h基差变化 `basis_chg_24h_bps`",
        "spot_perp_vol_rel": "现货/永续相对放量比 `spot_perp_vol_rel`",
        "spot_lead_bps": "现货领涨/领跌 `spot_lead_bps`",
    }
    for tf in ("15m", "1H", "4H"):
        for fk, flabel in feat_names.items():
            for sp in ("all", "IS", "OOS"):
                d = data["feature_distributions"][tf][fk][sp]
                lines.append(f"| {tf} | {flabel} | {sp} | {d['p10']:.2f} | {d['p50']:.2f} | {d['p90']:.2f} | {d['mean']:.2f} |")
    lines.append("")

    lines.append("## 3. 博主信号验证（`F1（跌破收回做多）`、`F4（阻力受阻做空）` 与 `L3_grok_enriched`）")
    lines.append("")
    lines.append("### 3.1 `L3_grok_enriched`（`F1（跌破收回做多）+ F4（阻力受阻做空）` 叠加 `F8（宏观偏向与不做过滤）`）过滤对比")
    lines.append("")
    filter_cn = {
        "basis_dev_7d_aligned": "方向顺应基差偏移（多`<0`/空`>0`）",
        "basis_dev_7d_strong": "强基差偏移（多`<-2bps`/空`>+2bps`）",
        "basis_chg_24h_aligned": "方向顺应24h基差变化（多`<0`/空`>0`）",
        "spot_vol_rel_gt_1.0": "现货相对放量 `>1.0`",
        "spot_vol_rel_gt_1.2": "现货相对放量 `>1.2`",
        "spot_lead_aligned": "现货领涨/领跌确认（多`>0`/空`<0`）",
        "basis_and_vol1.0": "基差偏移 + 现货放量 `>1.0`",
        "basis_and_lead": "基差偏移 + 现货领涨/领跌",
        "all_3_aligned": "三因子共振",
    }
    for tf in ("15m", "1H", "4H"):
        bl = data["creator_signals"][tf]["baselines"]["L3_grok_enriched"]
        lines.append(f"#### {tf}（`L3_grok_enriched` 基线：N=`{bl['all']['n']}`，胜率 `{bl['all']['wr_pct']}%`，净期望 `{fmt_r(bl['all']['exp_net_r'])}`；IS `{fmt_r(bl['IS']['exp_net_r'])}` / OOS `{fmt_r(bl['OOS']['exp_net_r'])}`）")
        lines.append("")
        lines.append("| 过滤规则 | 通过 N | 通过胜率 | 通过净期望 | 未通过净期望 | 差值(过-不过) | p-value | IS净期望(N) | OOS净期望(N) |")
        lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for fk, flabel in filter_cn.items():
            r = data["creator_signals"][tf]["tests"]["L3_grok_enriched"][fk]
            ps = r["pass"]
            fl = r["fail"]
            lines.append(
                f"| {flabel} | {ps['all']['n']} | {ps['all']['wr_pct']}% | {fmt_r(ps['all']['exp_net_r'])} | "
                f"{fmt_r(fl['all']['exp_net_r'])} | {fmt_r(r['diff_pass_minus_fail_all'])} | {fmt_p(r['p_val_pass_vs_fail'])} | "
                f"{fmt_r(ps['IS']['exp_net_r'])} ({ps['IS']['n']}) | {fmt_r(ps['OOS']['exp_net_r'])} ({ps['OOS']['n']}) |"
            )
        lines.append("")

    lines.append("### 3.2 分方向明细：`F1（跌破收回做多）` vs `F4（阻力受阻做空）`（`L3_grok_enriched` 口径）")
    lines.append("")
    f1_cn = {
        "basis_dev_7d_lt_0": "永续贴水/低基差 `basis_dev_7d < 0`",
        "basis_dev_7d_lt_neg2": "深贴水偏移 `basis_dev_7d < -2bps`",
        "basis_chg_24h_lt_0": "24h基差压缩 `basis_chg_24h < 0`",
        "spot_vol_rel_gt_1.0": "现货相对放量 `>1.0`",
        "spot_vol_rel_gt_1.2": "现货相对放量 `>1.2`",
        "spot_lead_bps_gt_0": "现货领涨收回 `spot_lead_bps > 0`",
    }
    f4_cn = {
        "basis_dev_7d_gt_0": "永续升水/高基差 `basis_dev_7d > 0`",
        "basis_dev_7d_gt_pos2": "高升水偏移 `basis_dev_7d > +2bps`",
        "basis_chg_24h_gt_0": "24h基差扩张 `basis_chg_24h > 0`",
        "spot_vol_rel_gt_1.0": "现货相对放量 `>1.0`",
        "spot_vol_rel_gt_1.2": "现货相对放量 `>1.2`",
        "spot_lead_bps_lt_0": "现货领跌受阻 `spot_lead_bps < 0`",
    }
    for tf in ("15m", "1H"):
        lines.append(f"#### {tf} 分方向")
        lines.append("")
        lines.append("| 方向 | 过滤规则 | 通过 N | 通过净期望 | 未通过净期望 | 差值 | p-value | IS净期望(N) | OOS净期望(N) |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for fk, flabel in f1_cn.items():
            r = data["creator_signals"][tf]["tests"]["F1_L3"][fk]
            ps, fl = r["pass"], r["fail"]
            lines.append(
                f"| `F1（跌破收回做多）` | {flabel} | {ps['all']['n']} | {fmt_r(ps['all']['exp_net_r'])} | "
                f"{fmt_r(fl['all']['exp_net_r'])} | {fmt_r(r['diff_pass_minus_fail_all'])} | {fmt_p(r['p_val_pass_vs_fail'])} | "
                f"{fmt_r(ps['IS']['exp_net_r'])} ({ps['IS']['n']}) | {fmt_r(ps['OOS']['exp_net_r'])} ({ps['OOS']['n']}) |"
            )
        for fk, flabel in f4_cn.items():
            r = data["creator_signals"][tf]["tests"]["F4_L3"][fk]
            ps, fl = r["pass"], r["fail"]
            lines.append(
                f"| `F4（阻力受阻做空）` | {flabel} | {ps['all']['n']} | {fmt_r(ps['all']['exp_net_r'])} | "
                f"{fmt_r(fl['all']['exp_net_r'])} | {fmt_r(r['diff_pass_minus_fail_all'])} | {fmt_p(r['p_val_pass_vs_fail'])} | "
                f"{fmt_r(ps['IS']['exp_net_r'])} ({ps['IS']['n']}) | {fmt_r(ps['OOS']['exp_net_r'])} ({ps['OOS']['n']}) |"
            )
        lines.append("")

    lines.append("## 4. 脱离视频独立回测（核心北极星：`L0_72h`、`D4`、`D6`，零视频信息）")
    lines.append("")
    lines.append("以下实验将相同的现货-永续微观过滤规则直接叠加到**完全不看视频的纯客观策略**上，检验双数据源能否独立产生正 Alpha（重点看 **IS 2024–2025 vs OOS 2026** 是否一致）。")
    lines.append("")
    for strat in ("L0_72h", "D4", "D6"):
        lines.append(f"### 4.{('L0_72h','D4','D6').index(strat)+1} `{strat}`（`F1（跌破收回做多）+ F4（阻力受阻做空）` 纯客观策略）")
        lines.append("")
        for tf in ("15m", "1H", "4H"):
            bl = data["video_free_strategies"][tf][strat]["baseline"]
            lines.append(f"#### {tf} `{strat}`（基线：N=`{bl['all']['n']}`，胜率 `{bl['all']['wr_pct']}%`，净期望 `{fmt_r(bl['all']['exp_net_r'])}`；IS `{fmt_r(bl['IS']['exp_net_r'])}` ({bl['IS']['n']}) / OOS `{fmt_r(bl['OOS']['exp_net_r'])}` ({bl['OOS']['n']})）")
            lines.append("")
            lines.append("| 叠加规则 | 通过 N | 通过胜率 | 通过净期望 | 未通过净期望 | 差值(过-不过) | p-value | IS净期望(N) | OOS净期望(N) | p(OOS) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
            for fk, flabel in filter_cn.items():
                r = data["video_free_strategies"][tf][strat]["filters"][fk]
                ps, fl = r["pass"], r["fail"]
                lines.append(
                    f"| {flabel} | {ps['all']['n']} | {ps['all']['wr_pct']}% | {fmt_r(ps['all']['exp_net_r'])} | "
                    f"{fmt_r(fl['all']['exp_net_r'])} | {fmt_r(r['diff_pass_minus_fail_all'])} | {fmt_p(r['p_val_pass_vs_fail'])} | "
                    f"{fmt_r(ps['IS']['exp_net_r'])} ({ps['IS']['n']}) | {fmt_r(ps['OOS']['exp_net_r'])} ({ps['OOS']['n']}) | {fmt_p(r['p_val_oos'])} |"
                )
            lines.append("")

    # Automated synthesis section
    lines.append("## 5. 核心结论与诚实评估（IS vs OOS 一致性筛选）")
    lines.append("")
    hits_creator = []
    for tf in TFS:
        for fk, flabel in filter_cn.items():
            r = data["creator_signals"][tf]["tests"]["L3_grok_enriched"][fk]
            if r["p_val_pass_vs_fail"] is not None and r["p_val_pass_vs_fail"] < 0.10:
                hits_creator.append((tf, fk, flabel, r))
    lines.append("### 5.1 博主信号 `L3_grok_enriched` 上 p < 0.10 的规则")
    if hits_creator:
        for tf, fk, flabel, r in sorted(hits_creator, key=lambda x: x[3]["p_val_pass_vs_fail"]):
            ps = r["pass"]
            lines.append(
                f"- **{tf} · {flabel}**：通过 N=`{ps['all']['n']}`，差值 `{fmt_r(r['diff_pass_minus_fail_all'])}`，`p={fmt_p(r['p_val_pass_vs_fail'])}`；IS `{fmt_r(ps['IS']['exp_net_r'])}` / OOS `{fmt_r(ps['OOS']['exp_net_r'])}`"
            )
    else:
        lines.append("- 无任何单一或组合规则在 `L3_grok_enriched` 上达到 `p < 0.10`。")
    lines.append("")

    hits_algo = []
    for tf in TFS:
        for strat in ("L0_72h", "D4", "D6"):
            for fk, flabel in filter_cn.items():
                r = data["video_free_strategies"][tf][strat]["filters"][fk]
                if r["p_val_pass_vs_fail"] is not None and r["p_val_pass_vs_fail"] < 0.10:
                    hits_algo.append((tf, strat, fk, flabel, r))
    lines.append("### 5.2 脱离视频纯客观策略（`L0_72h / D4 / D6`）上 p < 0.10 的规则")
    if hits_algo:
        for tf, strat, fk, flabel, r in sorted(hits_algo, key=lambda x: x[4]["p_val_pass_vs_fail"]):
            ps, fl = r["pass"], r["fail"]
            same_sign = (ps["IS"]["exp_net_r"] - fl["IS"]["exp_net_r"]) * (ps["OOS"]["exp_net_r"] - fl["OOS"]["exp_net_r"]) > 0
            tag = "IS/OOS同向" if same_sign else "IS/OOS反向(谨慎)"
            lines.append(
                f"- **{tf} · `{strat}` · {flabel}** [{tag}]：通过 N=`{ps['all']['n']}`，净期望 `{fmt_r(ps['all']['exp_net_r'])}`，差值 `{fmt_r(r['diff_pass_minus_fail_all'])}`，`p={fmt_p(r['p_val_pass_vs_fail'])}`；IS `{fmt_r(ps['IS']['exp_net_r'])}` / OOS `{fmt_r(ps['OOS']['exp_net_r'])}`"
            )
    else:
        lines.append("- 无任何规则在 `L0_72h / D4 / D6` 上达到 `p < 0.10`。")
    lines.append("")
    lines.append("> 注：完整原始 JSON（含分方向 `L0_72h`/`D4`/`D6`、`F1（跌破收回做多）+ F4（阻力受阻做空）` 全量与三分位统计）见 `reports/experiments/2026-12-24_spot_perp_basis_alpha.json`。")
    lines.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
