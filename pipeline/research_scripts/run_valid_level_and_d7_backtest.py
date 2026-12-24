#!/usr/bin/env python3
"""
Valid Parallel Level / Key Level Visual + Text + Geometric Anatomy
+ Upgraded Video-Free Independent Algorithm Backtest (D5 / D6 / D7 / D7_partial)
  with IS (2024-2025) vs OOS (2026) splits.

ZERO exogenous indicators (NO EMA/MA/RSI/ATR/BB).
Strict anti-lookahead: strictly causal closed past bars on Bybit BTCUSDT Perp 15m/1H/4H/1D.
Same-bar SL/TP conflict => SL first.
Bybit VIP0 fees: Maker 0.02%, Taker 0.055% + slippage 0.03%.
"""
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
PLANS_CSV = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")
PLANS_JSONL = os.path.join(REPO_ROOT, "dataset", "trade_plans.jsonl")
OCR_ROOT = os.path.join(REPO_ROOT, "raw", "ocr")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_valid_level_and_d7_results.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_valid_level_and_alpha_gap.md")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030
SEED = 42
N_PERM = 1000

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

LEVEL_TAGS = [
    ("equal_hl", ("平行", "等低", "等高", "双底", "双顶", "多重底", "多重顶")),
    ("prior_hl", ("前低", "前高", "前面这个低点", "前面低点", "前面高点", "前面这样一个低点", "前面这样一个高点")),
    ("range_edge", ("盘整", "区间", "震荡", "箱体", "三角形", "通道", "边界", "上沿", "下沿", "上边", "下边")),
    ("fib", ("0.618", "0.66", "0.5", "0.382", "0.786", "斐波那契", "fib")),
    ("poc_va", ("POC", "VAL", "VAH", "成交量", "筹码", "密集区")),
    ("gap_fvg", ("缺口", "CME", "FVG", "失衡")),
    ("neckline_tl", ("颈线", "M顶", "W底", "斜线", "趋势线")),
    ("round_num", ("整数", "000", "40k", "50k", "60k", "70k", "80k", "90k", "100k")),
]


def load_and_resample(path):
    ts15, o15, h15, l15, c15 = [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ts15.append(int(r["open_time_ms"]))
            o15.append(float(r["open"]))
            h15.append(float(r["high"]))
            l15.append(float(r["low"]))
            c15.append(float(r["close"]))

    def resample(step_ms, expected_sub):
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


def perm_diff_p(a, b, rng, n_perm=N_PERM):
    na, nb = len(a), len(b)
    if na < 2 or nb < 2:
        ma = round(sum(a) / na, 4) if na else None
        mb = round(sum(b) / nb, 4) if nb else None
        return ma, mb, None
    ma, mb = sum(a) / na, sum(b) / nb
    obs = abs(ma - mb)
    pooled = list(a) + list(b)
    ext = 0
    for _ in range(n_perm):
        rng.shuffle(pooled)
        pa = sum(pooled[:na]) / na
        pb = sum(pooled[na:]) / nb
        if abs(pa - pb) >= obs - 1e-12:
            ext += 1
    p = (ext + 1) / (n_perm + 1)
    return round(ma, 4), round(mb, 4), round(p, 4)


def summary_vec(v):
    if not v:
        return {"n": 0, "mean": None, "median": None, "p25": None, "p75": None}
    sv = sorted(v)
    n = len(sv)
    return {
        "n": n,
        "mean": round(sum(sv) / n, 4),
        "median": round(statistics.median(sv), 4),
        "p25": round(sv[int(0.25 * (n - 1))], 4),
        "p75": round(sv[int(0.75 * (n - 1))], 4),
    }


def tag_structure(text):
    tl = (text or "").strip().lower()
    tags = [name for name, kws in LEVEL_TAGS if any(kw.lower() in tl for kw in kws)]
    return tags if tags else ["other"]


def norm_price_source(raw):
    s = (raw or "").strip().lower()
    if not s:
        return "missing"
    has_axis = "axis" in s
    has_pix = "pixel" in s or "chart" in s
    has_spk = "spoken" in s
    cnt = int(has_axis) + int(has_pix) + int(has_spk)
    if cnt > 1:
        return "mixed"
    if has_axis:
        return "axis_label"
    if has_pix:
        return "pixel_est"
    if has_spk:
        return "spoken"
    return "other"


def norm_struct_tf(raw):
    s = (raw or "").strip()
    if s in ("15m", "1H", "4H", "1D", "1W"):
        return s
    if "5m" in s or "15m" in s or "小级别" in s:
        return "intraday_sub1H"
    if "1H" in s:
        return "1H"
    if "4H" in s:
        return "4H"
    if "1D" in s:
        return "1D"
    if "1W" in s:
        return "1W"
    return "other"


def settle_trade(ts, h, l, c, entry_idx, entry, sweep_ext, direction, hold_bars, buf=BUF_PCT, tp_r=TP_R):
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
    exit_price, reason = c[end_hold - 1], "time"
    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if l[j] <= sl:
                exit_price, reason = sl, "sl"
                break
            if h[j] >= tp:
                exit_price, reason = tp, "tp"
                break
        else:
            if h[j] >= sl:
                exit_price, reason = sl, "sl"
                break
            if l[j] <= tp:
                exit_price, reason = tp, "tp"
                break

    gross_pct = ((exit_price - entry) / entry) if direction == "long" else ((entry - exit_price) / entry)
    exit_cost = MAKER_COST if reason == "tp" else TAKER_COST
    net_pct = gross_pct - TAKER_COST - exit_cost
    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return (gross_pct / stop_dist, net_pct / stop_dist, yr, reason, ts[entry_idx])


def settle_trade_partial(ts, h, l, c, entry_idx, entry, sweep_ext, direction, hold_bars, buf=BUF_PCT, tp1_r=1.0, tp2_r=2.5):
    """50% TP at 1.0R (Maker), move remaining 50% SL to breakeven (entry), TP2 at 2.5R (Maker). Same-bar SL first."""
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
    reason = "time"
    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if not tp1_hit:
                if l[j] <= sl:
                    g = (sl - entry) / entry
                    leg1_gross = leg2_gross = g
                    leg1_cost = leg2_cost = TAKER_COST
                    reason = "sl"
                    break
                if h[j] >= tp1:
                    tp1_hit = True
                    leg1_gross = (tp1 - entry) / entry
                    leg1_cost = MAKER_COST
                    sl = entry  # move remaining to BE
                    if h[j] >= tp2:
                        leg2_gross = (tp2 - entry) / entry
                        leg2_cost = MAKER_COST
                        reason = "tp1_tp2"
                        break
            else:
                if l[j] <= sl:
                    leg2_gross = (sl - entry) / entry
                    leg2_cost = TAKER_COST
                    reason = "tp1_be"
                    break
                if h[j] >= tp2:
                    leg2_gross = (tp2 - entry) / entry
                    leg2_cost = MAKER_COST
                    reason = "tp1_tp2"
                    break
        else:
            if not tp1_hit:
                if h[j] >= sl:
                    g = (entry - sl) / entry
                    leg1_gross = leg2_gross = g
                    leg1_cost = leg2_cost = TAKER_COST
                    reason = "sl"
                    break
                if l[j] <= tp1:
                    tp1_hit = True
                    leg1_gross = (entry - tp1) / entry
                    leg1_cost = MAKER_COST
                    sl = entry
                    if l[j] <= tp2:
                        leg2_gross = (entry - tp2) / entry
                        leg2_cost = MAKER_COST
                        reason = "tp1_tp2"
                        break
            else:
                if h[j] >= sl:
                    leg2_gross = (entry - sl) / entry
                    leg2_cost = TAKER_COST
                    reason = "tp1_be"
                    break
                if l[j] <= tp2:
                    leg2_gross = (entry - tp2) / entry
                    leg2_cost = MAKER_COST
                    reason = "tp1_tp2"
                    break
    else:
        g_end = ((c[end_hold - 1] - entry) / entry) if direction == "long" else ((entry - c[end_hold - 1]) / entry)
        if not tp1_hit:
            leg1_gross = leg2_gross = g_end
            leg1_cost = leg2_cost = TAKER_COST
            reason = "time"
        else:
            leg2_gross = g_end
            leg2_cost = TAKER_COST
            reason = "tp1_time"

    gross_pct = 0.5 * leg1_gross + 0.5 * leg2_gross
    exit_cost = 0.5 * leg1_cost + 0.5 * leg2_cost
    net_pct = gross_pct - TAKER_COST - exit_cost
    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return (gross_pct / stop_dist, net_pct / stop_dist, yr, reason, ts[entry_idx])


def sim_sweep_at(bars_tuple, start_idx, lvl, direction):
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
    return settle_trade(ts, h, l, c, entry_idx, c[entry_idx], sweep_ext, direction, hold_bars)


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


def load_ocr_index(frame_path, cache):
    """Map raw/keyframes/<year>/<stem>/<frame>.jpg -> matching OCR dict in raw/ocr/<year>/<stem>.json."""
    if not frame_path:
        return None, False
    parts = frame_path.replace("\\", "/").split("/")
    if len(parts) < 5 or parts[0] != "raw" or parts[1] != "keyframes":
        return None, False
    year, stem = parts[2], parts[3]
    json_path = os.path.join(OCR_ROOT, year, f"{stem}.json")
    if json_path not in cache:
        if not os.path.exists(json_path):
            cache[json_path] = None
        else:
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    arr = json.load(f)
                if isinstance(arr, list):
                    cache[json_path] = {it.get("frame", ""): it for it in arr if isinstance(it, dict)}
                else:
                    cache[json_path] = None
            except Exception:
                cache[json_path] = None
    fmap = cache[json_path]
    if fmap is None:
        return None, False
    return fmap.get(frame_path), True


def extract_ocr_features(ocr_item, trigger_price):
    lines = ocr_item.get("lines") or []
    axis = ocr_item.get("axis_labels") or []
    tfb = ocr_item.get("tf_buttons") or []
    calib = ocr_item.get("calib")

    priced_lines = [ln["price"] for ln in lines if isinstance(ln, dict) and ln.get("price") is not None]
    num_axis = [ax["v"] for ax in axis if isinstance(ax, dict) and ax.get("v") is not None]
    tf_strs = [str(x[2]).strip().lower() for x in tfb if isinstance(x, list) and len(x) >= 3 and x[2]]

    line_near = any(abs(p - trigger_price) / trigger_price <= 0.005 for p in priced_lines)
    axis_near = any(abs(v - trigger_price) / trigger_price <= 0.005 for v in num_axis)

    return {
        "is_calibrated": 1 if calib is not None else 0,
        "n_lines": len(lines),
        "n_priced_lines": len(priced_lines),
        "n_axis_labels": len(axis),
        "n_numeric_axis_labels": len(num_axis),
        "line_near_trigger_05": 1 if line_near else 0,
        "axis_near_trigger_05": 1 if axis_near else 0,
        "has_tf_15m": 1 if "15m" in tf_strs else 0,
        "has_tf_1h": 1 if "1h" in tf_strs else 0,
        "has_tf_4h": 1 if "4h" in tf_strs else 0,
        "has_tf_1d": 1 if "1d" in tf_strs else 0,
    }


def compute_level_geometry(level, bars_tuple, swings_lo_hi, pub_ms, is_low=True, k=3, lb_days=30, bounce_hours=24):
    """Strictly causal pre-publish geometric profile of a trigger level."""
    ts, o, h, l, c, step, _, _ = bars_tuple
    end_idx = bisect.bisect_right(ts, pub_ms - step)  # last closed bar is end_idx - 1
    lb_bars = int(lb_days * 86_400_000 // step)
    if end_idx < lb_bars + 1:
        return None
    cutoff_hi = end_idx - k - 1
    cutoff_lo = end_idx - lb_bars

    lo_idx, lo_val, hi_idx, hi_val = swings_lo_hi
    s_idx = lo_idx if is_low else hi_idx
    s_val = lo_val if is_low else hi_val

    p_lo = bisect.bisect_left(s_idx, cutoff_lo)
    p_hi = bisect.bisect_right(s_idx, cutoff_hi)
    min_sep = max(2, k)

    def collect_touches(tol_pct):
        hits = []
        for pos in range(p_lo, p_hi):
            idx_b = s_idx[pos]
            val = s_val[pos]
            if abs(val - level) / level * 100.0 <= tol_pct:
                if not hits or (idx_b - hits[-1][0]) >= min_sep:
                    hits.append((idx_b, val))
        return hits

    hits_03 = collect_touches(0.3)
    hits_05 = collect_touches(0.5)

    span_h = (ts[hits_05[-1][0]] - ts[hits_05[0][0]]) / 3_600_000.0 if len(hits_05) >= 2 else 0.0
    if len(hits_05) >= 2:
        vals_pct = [(v - level) / level * 100.0 for _, v in hits_05]
        c_std = statistics.pstdev(vals_pct)
    else:
        c_std = 0.0

    # Bounce / rejection prominence strictly using closed bars before end_idx
    b_bars = max(1, int(bounce_hours * 3_600_000 // step))
    bounces = []
    for idx_b, val in hits_05:
        w_end = min(end_idx, idx_b + 1 + b_bars)
        if w_end <= idx_b + 1:
            continue
        if is_low:
            mx = max(h[idx_b + 1:w_end])
            bounces.append((mx - val) / val * 100.0)
        else:
            mn = min(l[idx_b + 1:w_end])
            bounces.append((val - mn) / val * 100.0)
    bounce_prom = max(bounces) if bounces else 0.0

    # Clean unswept in last 24h / 72h closed bars before publish
    bars_24h = max(1, int(24 * 3_600_000 // step))
    bars_72h = max(1, int(72 * 3_600_000 // step))
    s24 = max(0, end_idx - bars_24h)
    s72 = max(0, end_idx - bars_72h)
    if is_low:
        clean_24 = all(l[j] >= level for j in range(s24, end_idx))
        clean_72 = all(l[j] >= level for j in range(s72, end_idx))
    else:
        clean_24 = all(h[j] <= level for j in range(s24, end_idx))
        clean_72 = all(h[j] <= level for j in range(s72, end_idx))

    # 30D range position of the level itself and of pre-publish close
    hi30 = max(h[end_idx - lb_bars:end_idx])
    lo30 = min(l[end_idx - lb_bars:end_idx])
    lvl_pos_30d = (level - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5
    spot = c[end_idx - 1]
    spot_pos_30d = (spot - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5
    dist_pct = abs(level - spot) / spot * 100.0

    return {
        "n_touches_03": len(hits_03),
        "n_touches_05": len(hits_05),
        "span_hours_05": span_h,
        "cluster_std_pct_05": c_std,
        "clean_unswept_24h": 1 if clean_24 else 0,
        "clean_unswept_72h": 1 if clean_72 else 0,
        "bounce_prominence_pct": bounce_prom,
        "level_pos_30d": lvl_pos_30d,
        "spot_pos_30d": spot_pos_30d,
        "abs_dist_from_spot_pct": dist_pct,
    }


def mtf_structure_ok(bar_ts, direction, bars_1d, sw_1d, bars_4h, sw_4h):
    """Strictly causal F8 multi-timeframe swing structure proxy (1D + 4H HH/HL or LH/LL)."""
    ts1d, _, _, _, c1d, step1d, _, _ = bars_1d
    ts4h, _, _, _, c4h, step4h, _, _ = bars_4h

    end1d = bisect.bisect_right(ts1d, bar_ts - step1d)
    end4h = bisect.bisect_right(ts4h, bar_ts - step4h)
    if end1d < 10 or end4h < 10:
        return False

    lo1_i, lo1_v, hi1_i, hi1_v = sw_1d
    lo4_i, lo4_v, hi4_i, hi4_v = sw_4h
    k1, k4 = 2, 2

    p1_lo = bisect.bisect_right(lo1_i, end1d - k1 - 1)
    p1_hi = bisect.bisect_right(hi1_i, end1d - k1 - 1)
    p4_lo = bisect.bisect_right(lo4_i, end4h - k4 - 1)
    p4_hi = bisect.bisect_right(hi4_i, end4h - k4 - 1)
    if p1_lo < 2 or p1_hi < 2 or p4_lo < 2 or p4_hi < 2:
        return False

    cur1d = c1d[end1d - 1]
    cur4h = c4h[end4h - 1]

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


def run_mechanical(bars_tuple, lb_bars, direction, start_ms, end_ms):
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    trades = []
    last_entry = -999999
    cooldown = max(1, hold_bars // 4)
    for i in range(lb_bars, n - 2):
        t = ts[i]
        if t < start_ms or t > end_ms:
            continue
        if i <= last_entry + cooldown:
            continue
        if direction == "long":
            lvl = min(l[i - lb_bars:i])
            if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                tr = settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars)
                if tr:
                    trades.append(tr)
                    last_entry = i
        else:
            lvl = max(h[i - lb_bars:i])
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                tr = settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars)
                if tr:
                    trades.append(tr)
                    last_entry = i
    return trades


def run_algo_mode(bars_tuple, tf_name, direction, mode, swings_tf, bars_1d, sw_1d, bars_4h, sw_4h):
    """
    Strictly causal video-free independent algorithms:
      D4: legacy (>=2 touches 0.5% in 14D + 30D edge <=0.45/>=0.55 + 7D return bias >=0/<=0)
      D5: multi-TF structure F8 proxy (1D/4H HH/HL or LH/LL + skip 30D mid-zone [0.35, 0.65]) on D4-base 14D multi-touch
      D6: clean high-prominence parallel H/L (>=2 touches 0.5% in 30D, span >=12h, bounce >=1.5%, clean 72h unswept)
      D7: D5 + D6 fusion
      D7_partial: D7 with 1R 50% TP + BE + 2.5R TP2
    """
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    is_low = (direction == "long")
    k_map = {"15m": 4, "1H": 3, "4H": 2, "1D": 2}
    k = k_map[tf_name]
    lb_14d = int(14 * 86_400_000 // step)
    lb_7d = int(7 * 86_400_000 // step)
    lb_30d = int(30 * 86_400_000 // step)
    bars_72h = max(1, int(72 * 3_600_000 // step))
    bars_24h = max(1, int(24 * 3_600_000 // step))
    cooldown = max(1, hold_bars // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step) if tf_name != "1D" else 1)

    lo_i, lo_v, hi_i, hi_v = swings_tf
    s_idx = lo_i if is_low else hi_i
    s_val = lo_v if is_low else hi_v

    use_d6_levels = mode in ("D6", "D7", "D7_partial")
    use_d5_filter = mode in ("D5", "D7", "D7_partial")
    use_d4_filter = (mode == "D4")
    use_partial = (mode == "D7_partial")
    lb_cluster = lb_30d if use_d6_levels else lb_14d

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
                    if use_d6_levels:
                        span_h = (ts[cand_idxs[members[-1]]] - ts[cand_idxs[members[0]]]) / 3_600_000.0
                        if span_h < 12.0:
                            continue
                        # Bounce prominence strictly using closed bars < i
                        max_bounce = 0.0
                        for m in members:
                            bi = cand_idxs[m]
                            bv = cand_vals[m]
                            w_end = min(i, bi + 1 + bars_24h * 2)  # up to 48h bounce window
                            if w_end > bi + 1:
                                if is_low:
                                    mx = max(h[bi + 1:w_end])
                                    b_pct = (mx - bv) / bv * 100.0
                                else:
                                    mn = min(l[bi + 1:w_end])
                                    b_pct = (bv - mn) / bv * 100.0
                                if b_pct > max_bounce:
                                    max_bounce = b_pct
                        if max_bounce < 1.5:
                            continue
                    clusters.append((avg_lvl, len(members)))

            cur = c[i - 1]
            if is_low:
                below = [lvl for lvl, _ in clusters if lvl <= cur * 1.005 and lvl >= cur * 0.90]
                below.sort(reverse=True)
                active_levels = below[:5] if use_d6_levels else below[:3]
            else:
                above = [lvl for lvl, _ in clusters if lvl >= cur * 0.995 and lvl <= cur * 1.10]
                above.sort()
                active_levels = above[:5] if use_d6_levels else above[:3]

        if not active_levels or i <= last_entry + cooldown:
            continue

        # Timing filters strictly on closed bars ending at i - 1
        if use_d4_filter:
            hi30 = max(h[i - lb_30d:i])
            lo30 = min(l[i - lb_30d:i])
            pos30 = (c[i - 1] - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5
            if direction == "long" and pos30 > 0.45:
                continue
            if direction == "short" and pos30 < 0.55:
                continue
            ret7 = (c[i - 1] - c[i - 1 - lb_7d]) / c[i - 1 - lb_7d]
            if direction == "long" and ret7 < 0:
                continue
            if direction == "short" and ret7 > 0:
                continue

        if use_d5_filter:
            hi30 = max(h[i - lb_30d:i])
            lo30 = min(l[i - lb_30d:i])
            pos30 = (c[i - 1] - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5
            # Skip middle zone [0.35, 0.65]
            if 0.35 <= pos30 <= 0.65:
                continue
            # Also require edge side matching direction
            if direction == "long" and pos30 > 0.35:
                continue
            if direction == "short" and pos30 < 0.65:
                continue
            if not mtf_structure_ok(ts[i], direction, bars_1d, sw_1d, bars_4h, sw_4h):
                continue

        # Clean unswept check in prior 72h for D6/D7 (strictly closed bars before i)
        s72 = max(0, i - bars_72h)
        for lvl in active_levels:
            if use_d6_levels:
                if is_low:
                    if any(l[j] < lvl for j in range(s72, i)):
                        continue
                else:
                    if any(h[j] > lvl for j in range(s72, i)):
                        continue

            if is_low:
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                    if use_partial:
                        tr = settle_trade_partial(ts, h, l, c, i, c[i], l[i], "long", hold_bars)
                    else:
                        tr = settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars)
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break
            else:
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                    if use_partial:
                        tr = settle_trade_partial(ts, h, l, c, i, c[i], h[i], "short", hold_bars)
                    else:
                        tr = settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars)
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break

    return trades


def calc_split_stats(trades):
    def _one(sub):
        n = len(sub)
        if n == 0:
            return {"n": 0, "win_rate_net_pct": 0.0, "exp_gross_r": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf_net": 0.0}
        gr = [t[0] for t in sub]
        nr = [t[1] for t in sub]
        wr = sum(1 for x in nr if x > 0) / n * 100.0
        gp = sum(x for x in nr if x > 0)
        gl = -sum(x for x in nr if x < 0)
        pf = gp / gl if gl > 0 else 99.0
        return {
            "n": n,
            "win_rate_net_pct": round(wr, 2),
            "exp_gross_r": round(sum(gr) / n, 4),
            "exp_net_r": round(sum(nr) / n, 4),
            "sum_net_r": round(sum(nr), 2),
            "pf_net": round(pf, 3),
        }

    is_tr = [t for t in trades if t[2] in (2024, 2025)]
    oos_tr = [t for t in trades if t[2] == 2026]
    by_year = {}
    for y in (2024, 2025, 2026):
        yt = [t for t in trades if t[2] == y]
        by_year[str(y)] = {
            "n": len(yt),
            "exp_net_r": round(sum(t[1] for t in yt) / len(yt), 4) if yt else 0.0,
            "win_rate_net_pct": round(sum(1 for t in yt if t[1] > 0) / len(yt) * 100.0, 2) if yt else 0.0,
        }
    return {
        "full": _one(trades),
        "is_2024_2025": _one(is_tr),
        "oos_2026": _one(oos_tr),
        "by_year": by_year,
    }


def group_perf_table(items, key_fn, tfs=("15m", "1H", "4H", "1D"), min_n=5):
    buckets = defaultdict(list)
    for it in items:
        keys = key_fn(it)
        if not isinstance(keys, (list, tuple, set)):
            keys = [keys]
        for k in keys:
            buckets[k].append(it)
    out = {}
    for k, grp in sorted(buckets.items(), key=lambda kv: -len(kv[1])):
        row = {"n_plans": len(grp)}
        for tf in tfs:
            trs = [it["outcomes"][tf] for it in grp if it["outcomes"].get(tf) is not None]
            n = len(trs)
            if n == 0:
                row[tf] = {"n": 0, "wr": None, "exp_net_r": None}
            else:
                nr = [t[1] for t in trs]
                row[tf] = {
                    "n": n,
                    "wr": round(sum(1 for x in nr if x > 0) / n * 100.0, 1),
                    "exp_net_r": round(sum(nr) / n, 4),
                }
        if len(grp) >= min_n:
            out[str(k)] = row
    return out


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perp 15m & resampling UTC 15m/1H/4H/1D...")
    bars = load_and_resample(MKT_PATH)

    print("Precomputing strictly causal swing pivots...")
    k_map = {"15m": 4, "1H": 3, "4H": 2, "1D": 2}
    swings = {tf: precompute_swings(bars[tf][2], bars[tf][3], k_map[tf]) for tf in ("15m", "1H", "4H", "1D")}

    with open(PLANS_JSONL, "r", encoding="utf-8") as f:
        jmap = {p["plan_id"]: p for p in (json.loads(line) for line in f)}
    with open(PLANS_CSV, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    # Build video-level F8 bias (exclude retrospective)
    f8_counts = defaultdict(Counter)
    for r in rows:
        if not jmap[r["plan_id"]].get("retrospective", False):
            if r["family"] == "F8_bias_filter_scenario" and r["direction_norm"] in ("long", "short"):
                f8_counts[r["chrono_id"]][r["direction_norm"]] += 1
    video_f8_bias = {}
    for cid, cnt in f8_counts.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            video_f8_bias[cid] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            video_f8_bias[cid] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            video_f8_bias[cid] = "both"

    # Build enriched F1/F4 A/B1/B2 plan records
    ocr_cache = {}
    ocr_coverage = {"total_plans": 0, "has_frame_path": 0, "json_found": 0, "frame_matched": 0, "calibrated": 0}
    enriched = []
    for r in rows:
        if r["family"] not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
            continue
        if r["grade"] not in ("A", "B1", "B2") or not r["trigger_price"]:
            continue
        pid = r["plan_id"]
        pj = jmap[pid]
        ls = pj.get("level_selection") or {}
        fam = "F1" if r["family"] == "F1_sweep_reclaim_long" else "F4"
        direction = "long" if fam == "F1" else "short"
        lvl = float(r["trigger_price"])
        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)

        outcomes = {}
        for tf in ("15m", "1H", "4H", "1D"):
            idx = bisect.bisect_right(bars[tf][0], pub_ms)
            outcomes[tf] = sim_sweep_at(bars[tf], idx, lvl, direction)

        # Text & metadata tags
        tags = tag_structure(ls.get("structure", ""))
        non_other = [t for t in tags if t != "other"]
        has_conf_core = any(t in ("fib", "poc_va", "gap_fvg") for t in non_other)

        # OCR features
        ocr_coverage["total_plans"] += 1
        frame_cands = []
        if ls.get("frame"):
            frame_cands.append(ls["frame"])
        for sp in (r.get("screenshot_paths") or "").split("|"):
            sp = sp.strip()
            if sp and sp not in frame_cands:
                frame_cands.append(sp)

        ocr_feats = None
        if frame_cands:
            ocr_coverage["has_frame_path"] += 1
            for fc in frame_cands:
                item, j_ok = load_ocr_index(fc, ocr_cache)
                if j_ok and fc == frame_cands[0]:
                    ocr_coverage["json_found"] += 1
                if item is not None:
                    ocr_coverage["frame_matched"] += 1
                    ocr_feats = extract_ocr_features(item, lvl)
                    if ocr_feats["is_calibrated"]:
                        ocr_coverage["calibrated"] += 1
                    break

        # Pure K-line geometry (1H & 4H, strictly causal pre-publish)
        geom_1h = compute_level_geometry(lvl, bars["1H"], swings["1H"], pub_ms, is_low=(fam == "F1"), k=3, lb_days=30, bounce_hours=24)
        geom_4h = compute_level_geometry(lvl, bars["4H"], swings["4H"], pub_ms, is_low=(fam == "F1"), k=2, lb_days=30, bounce_hours=72)

        enriched.append({
            "plan_id": pid,
            "chrono_id": r["chrono_id"],
            "fam": fam,
            "direction": direction,
            "f8_bias": video_f8_bias.get(r["chrono_id"], "none"),
            "playbook_type": r["playbook_type"],
            "structure_tf_norm": norm_struct_tf(ls.get("structure_timeframe", "")),
            "price_source_norm": norm_price_source(ls.get("price_source", "")),
            "tags": tags,
            "n_struct_tags": len(non_other),
            "has_eq_plus_core": ("equal_hl" in non_other and has_conf_core),
            "outcomes": outcomes,
            "ocr": ocr_feats,
            "geom_1h": geom_1h,
            "geom_4h": geom_4h,
        })

    print(f"Enriched {len(enriched)} F1/F4 A/B1/B2 plans | OCR matched: {ocr_coverage['frame_matched']}/{ocr_coverage['total_plans']} ({ocr_coverage['frame_matched']/ocr_coverage['total_plans']*100:.1f}%)")

    # ---------------------------------------------------------
    # 1. Text & Visual/OCR Anatomy
    # ---------------------------------------------------------
    text_anatomy = {
        "by_playbook_type_F1": group_perf_table([e for e in enriched if e["fam"] == "F1"], lambda e: e["playbook_type"], min_n=2),
        "by_playbook_type_F4": group_perf_table([e for e in enriched if e["fam"] == "F4"], lambda e: e["playbook_type"], min_n=5),
        "by_structure_tf": group_perf_table(enriched, lambda e: e["structure_tf_norm"], min_n=5),
        "by_price_source": group_perf_table(enriched, lambda e: e["price_source_norm"], min_n=5),
        "by_struct_tag": group_perf_table(enriched, lambda e: e["tags"], min_n=10),
        "by_confluence_bucket": group_perf_table(
            enriched,
            lambda e: "0_other" if e["n_struct_tags"] == 0 else ("1_single" if e["n_struct_tags"] == 1 else "2+_multi"),
            min_n=1,
        ),
        "by_eq_plus_core": group_perf_table(
            enriched,
            lambda e: "equal_hl+fib/poc/gap" if e["has_eq_plus_core"] else "other",
            min_n=1,
        ),
    }

    ocr_keys = [
        "is_calibrated", "n_lines", "n_priced_lines", "n_axis_labels",
        "n_numeric_axis_labels", "line_near_trigger_05", "axis_near_trigger_05",
        "has_tf_15m", "has_tf_1h", "has_tf_4h", "has_tf_1d",
    ]
    ocr_win_vs_loss = {}
    for tf in ("15m", "1H"):
        wins = [e["ocr"] for e in enriched if e["ocr"] and e["outcomes"][tf] and e["outcomes"][tf][1] > 0]
        losses = [e["ocr"] for e in enriched if e["ocr"] and e["outcomes"][tf] and e["outcomes"][tf][1] <= 0]
        res = {"n_win": len(wins), "n_loss": len(losses), "features": {}}
        for ok in ocr_keys:
            va = [x[ok] for x in wins]
            vb = [x[ok] for x in losses]
            ma, mb, p = perm_diff_p(va, vb, rng, N_PERM)
            res["features"][ok] = {
                "win_mean": ma,
                "loss_mean": mb,
                "diff": round(ma - mb, 4) if ma is not None else None,
                "p_value": p,
            }
        ocr_win_vs_loss[tf] = res

    # ---------------------------------------------------------
    # 2. Pure K-line Geometric Anatomy (Win vs Loss + Thresholds)
    # ---------------------------------------------------------
    geom_keys = [
        "n_touches_03", "n_touches_05", "span_hours_05", "cluster_std_pct_05",
        "clean_unswept_24h", "clean_unswept_72h", "bounce_prominence_pct",
        "level_pos_30d", "spot_pos_30d", "abs_dist_from_spot_pct",
    ]
    geom_anatomy = {}
    for g_src in ("geom_1h", "geom_4h"):
        geom_anatomy[g_src] = {}
        for out_tf in ("15m", "1H"):
            wins = [e[g_src] for e in enriched if e[g_src] and e["outcomes"][out_tf] and e["outcomes"][out_tf][1] > 0]
            losses = [e[g_src] for e in enriched if e[g_src] and e["outcomes"][out_tf] and e["outcomes"][out_tf][1] <= 0]
            res = {"n_win": len(wins), "n_loss": len(losses), "features": {}}
            for gk in geom_keys:
                va = [x[gk] for x in wins]
                vb = [x[gk] for x in losses]
                ma, mb, p = perm_diff_p(va, vb, rng, N_PERM)
                res["features"][gk] = {
                    "win_mean": ma,
                    "loss_mean": mb,
                    "win_median": round(statistics.median(va), 4) if va else None,
                    "loss_median": round(statistics.median(vb), 4) if vb else None,
                    "diff": round(ma - mb, 4) if ma is not None else None,
                    "p_value": p,
                }
            geom_anatomy[g_src][f"vs_outcome_{out_tf}"] = res

    # Threshold validation on 1H geometry against 15m outcomes
    g_thresholds = {}
    checks = [
        ("n_touches_05>=2", lambda g: g["n_touches_05"] >= 2),
        ("span_hours_05>=12", lambda g: g["span_hours_05"] >= 12.0),
        ("bounce_prominence>=1.5%", lambda g: g["bounce_prominence_pct"] >= 1.5),
        ("clean_unswept_72h", lambda g: g["clean_unswept_72h"] == 1),
        ("D6_all_4_combo", lambda g: g["n_touches_05"] >= 2 and g["span_hours_05"] >= 12.0 and g["bounce_prominence_pct"] >= 1.5 and g["clean_unswept_72h"] == 1),
    ]
    for label, pred in checks:
        pass_tr = [e["outcomes"]["15m"][1] for e in enriched if e["geom_1h"] and e["outcomes"]["15m"] and pred(e["geom_1h"])]
        fail_tr = [e["outcomes"]["15m"][1] for e in enriched if e["geom_1h"] and e["outcomes"]["15m"] and not pred(e["geom_1h"])]
        ma, mb, p = perm_diff_p(pass_tr, fail_tr, rng, N_PERM)
        g_thresholds[label] = {
            "pass_n": len(pass_tr),
            "pass_exp_r": ma,
            "pass_wr": round(sum(1 for x in pass_tr if x > 0) / len(pass_tr) * 100.0, 1) if pass_tr else None,
            "fail_n": len(fail_tr),
            "fail_exp_r": mb,
            "fail_wr": round(sum(1 for x in fail_tr if x > 0) / len(fail_tr) * 100.0, 1) if fail_tr else None,
            "diff": round(ma - mb, 4) if (ma is not None and mb is not None) else None,
            "p_value": p,
        }

    # ---------------------------------------------------------
    # 3. Upgraded Video-Free Backtest (L0, D4, D5, D6, D7, D7_partial, L2, L3)
    # ---------------------------------------------------------
    print("\nRunning full comparison ladder (L0 -> D4 -> D5 -> D6 -> D7 -> D7_partial -> L2 -> L3)...")
    ladder_keys = ["L0_72h", "D4", "D5", "D6", "D7", "D7_partial", "L2_exact", "L3_f8"]
    backtest = {}

    for tf in ("15m", "1H", "4H", "1D"):
        backtest[tf] = {"F1": {}, "F4": {}, "F1+F4": {}}
        lb72 = int(72 * 3_600_000 // bars[tf][5])

        # L0 mechanical 72h
        l0_f1 = run_mechanical(bars[tf], lb72, "long", START_MS, END_MS)
        l0_f4 = run_mechanical(bars[tf], lb72, "short", START_MS, END_MS)
        backtest[tf]["F1"]["L0_72h"] = calc_split_stats(l0_f1)
        backtest[tf]["F4"]["L0_72h"] = calc_split_stats(l0_f4)
        backtest[tf]["F1+F4"]["L0_72h"] = calc_split_stats(l0_f1 + l0_f4)

        # D4, D5, D6, D7, D7_partial
        for mode in ("D4", "D5", "D6", "D7", "D7_partial"):
            f1_tr = run_algo_mode(bars[tf], tf, "long", mode, swings[tf], bars["1D"], swings["1D"], bars["4H"], swings["4H"])
            f4_tr = run_algo_mode(bars[tf], tf, "short", mode, swings[tf], bars["1D"], swings["1D"], bars["4H"], swings["4H"])
            backtest[tf]["F1"][mode] = calc_split_stats(f1_tr)
            backtest[tf]["F4"][mode] = calc_split_stats(f4_tr)
            backtest[tf]["F1+F4"][mode] = calc_split_stats(f1_tr + f4_tr)

        # Creator L2 & L3
        l2_f1 = [e["outcomes"][tf] for e in enriched if e["fam"] == "F1" and e["outcomes"][tf] is not None]
        l2_f4 = [e["outcomes"][tf] for e in enriched if e["fam"] == "F4" and e["outcomes"][tf] is not None]
        l3_f1 = [e["outcomes"][tf] for e in enriched if e["fam"] == "F1" and e["f8_bias"] == "long" and e["outcomes"][tf] is not None]
        l3_f4 = [e["outcomes"][tf] for e in enriched if e["fam"] == "F4" and e["f8_bias"] == "short" and e["outcomes"][tf] is not None]
        backtest[tf]["F1"]["L2_exact"] = calc_split_stats(l2_f1)
        backtest[tf]["F4"]["L2_exact"] = calc_split_stats(l2_f4)
        backtest[tf]["F1+F4"]["L2_exact"] = calc_split_stats(l2_f1 + l2_f4)
        backtest[tf]["F1"]["L3_f8"] = calc_split_stats(l3_f1)
        backtest[tf]["F4"]["L3_f8"] = calc_split_stats(l3_f4)
        backtest[tf]["F1+F4"]["L3_f8"] = calc_split_stats(l3_f1 + l3_f4)

        summary_line = " | ".join(
            f"{k}={backtest[tf]['F1+F4'][k]['full']['exp_net_r']:+.3f}(n={backtest[tf]['F1+F4'][k]['full']['n']})"
            for k in ladder_keys
        )
        print(f"  TF={tf:3s} | {summary_line}")

    # Alpha reproduction summary for F1+F4
    alpha_rep = {}
    for tf in ("15m", "1H", "4H", "1D"):
        d = backtest[tf]["F1+F4"]
        l0_r = d["L0_72h"]["full"]["exp_net_r"]
        l2_r = d["L2_exact"]["full"]["exp_net_r"]
        l3_r = d["L3_f8"]["full"]["exp_net_r"]
        alpha_rep[tf] = {}
        for m in ("D4", "D5", "D6", "D7", "D7_partial"):
            mr = d[m]["full"]["exp_net_r"]
            mn = d[m]["full"]["n"]
            rep_l2 = round((mr - l0_r) / (l2_r - l0_r) * 100.0, 1) if abs(l2_r - l0_r) > 1e-4 else None
            rep_l3 = round((mr - l0_r) / (l3_r - l0_r) * 100.0, 1) if abs(l3_r - l0_r) > 1e-4 else None
            alpha_rep[tf][m] = {
                "n": mn,
                "exp_net_r": mr,
                "is_exp_net_r": d[m]["is_2024_2025"]["exp_net_r"],
                "oos_exp_net_r": d[m]["oos_2026"]["exp_net_r"],
                "delta_vs_l0": round(mr - l0_r, 4),
                "rep_vs_l2_pct": rep_l2,
                "rep_vs_l3_pct": rep_l3,
            }

    out = {
        "meta": {
            "datasource": "market/bybit_BTCUSDT_perp_15m.csv",
            "exogenous_indicators": "NONE",
            "fees": "Bybit VIP0 Maker 0.02% / Taker 0.055% + slippage 0.03%",
            "same_bar_conflict": "SL first",
            "seed": SEED,
            "n_perm": N_PERM,
            "n_f1f4_ab_plans": len(enriched),
            "ocr_coverage": ocr_coverage,
            "is_period": "2024-2025",
            "oos_period": "2026",
        },
        "text_anatomy": text_anatomy,
        "ocr_win_vs_loss": ocr_win_vs_loss,
        "geometry_anatomy": geom_anatomy,
        "geometry_threshold_validation_1h_vs_15m": g_thresholds,
        "backtest_ladder": backtest,
        "alpha_reproduction_f1f4": alpha_rep,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nWrote JSON: {OUT_JSON}")

    # Build Markdown report
    def fmt_cell(stat):
        if stat["n"] == 0:
            return "— (n=0)"
        return f"{stat['exp_net_r']:+.3f}R ({stat['win_rate_net_pct']:.1f}%, n={stat['n']})"

    def fmt_trow(row):
        parts = []
        for tf in ("15m", "1H", "4H", "1D"):
            x = row[tf]
            parts.append("—" if x["n"] == 0 else f"{x['exp_net_r']:+.3f}R ({x['wr']:.1f}%, n={x['n']})")
        return " | ".join(parts)

    md = [
        "# 有效平行低点/关键位解剖（视觉+文本+几何）与升级版无视频回测（D5/D6/D7）",
        "",
        f"- **行情数据源**：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D` K 线，2024-01-02 ~ 2026-12-22）",
        f"- **样本规模**：F1/F4 A/B1/B2 有触发价计划共 **{len(enriched)}** 条；OCR 关键帧覆盖 **{ocr_coverage['frame_matched']}/{ocr_coverage['total_plans']}** ({ocr_coverage['frame_matched']/ocr_coverage['total_plans']*100:.1f}%)，其中带轴标定 **{ocr_coverage['calibrated']}** ({ocr_coverage['calibrated']/ocr_coverage['total_plans']*100:.1f}%)",
        f"- **硬约束**：零外源指标（无 EMA/MA/RSI/ATR/BB）、严格因果已收盘 K 线、同柱 SL/TP 冲突按先止损结算、Bybit VIP0 Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`",
        "",
        "## 1. 文本与视觉/OCR 特征解剖（盈利 vs 亏损 F1/F4 计划）",
        "",
        "### 1.1 按 `playbook_type`（F1 多头 / F4 空头）",
        "| 类别 | n 计划 | 15m | 1H | 4H | 1D |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for grp_name, d in (("F1", text_anatomy["by_playbook_type_F1"]), ("F4", text_anatomy["by_playbook_type_F4"])):
        for k, v in d.items():
            md.append(f"| `{grp_name}:{k}` | {v['n_plans']} | {fmt_trow(v)} |")

    md += [
        "",
        "### 1.2 按 `structure_timeframe` 与 `price_source`",
        "| 维度 | 类别 | n 计划 | 15m | 1H | 4H | 1D |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for dim, d in (("structure_tf", text_anatomy["by_structure_tf"]), ("price_source", text_anatomy["by_price_source"])):
        for k, v in d.items():
            md.append(f"| {dim} | `{k}` | {v['n_plans']} | {fmt_trow(v)} |")

    md += [
        "",
        "### 1.3 多结构共振与单一结构标签对比",
        "| 维度 | 类别 | n 计划 | 15m | 1H | 4H | 1D |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for dim, d in (
        ("共振数量", text_anatomy["by_confluence_bucket"]),
        ("平行位+核心共振", text_anatomy["by_eq_plus_core"]),
        ("结构标签", text_anatomy["by_struct_tag"]),
    ):
        for k, v in d.items():
            md.append(f"| {dim} | `{k}` | {v['n_plans']} | {fmt_trow(v)} |")

    md += [
        "",
        "### 1.4 视觉/OCR 关键帧特征：盈利 vs 亏损（置换检验 1000 次，seed=42）",
        "| OCR 特征 | 15m 盈均值 (n={}) | 15m 亏均值 (n={}) | 15m Δ | 15m p | 1H 盈均值 (n={}) | 1H 亏均值 (n={}) | 1H Δ | 1H p |".format(
            ocr_win_vs_loss["15m"]["n_win"], ocr_win_vs_loss["15m"]["n_loss"],
            ocr_win_vs_loss["1H"]["n_win"], ocr_win_vs_loss["1H"]["n_loss"],
        ),
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for ok in ocr_keys:
        a = ocr_win_vs_loss["15m"]["features"][ok]
        b = ocr_win_vs_loss["1H"]["features"][ok]
        pa = f"{a['p_value']:.3f}{'*' if a['p_value'] is not None and a['p_value'] < 0.05 else ''}" if a["p_value"] is not None else "—"
        pb = f"{b['p_value']:.3f}{'*' if b['p_value'] is not None and b['p_value'] < 0.05 else ''}" if b["p_value"] is not None else "—"
        da = f"{a['diff']:+.4f}" if a["diff"] is not None else "—"
        db = f"{b['diff']:+.4f}" if b["diff"] is not None else "—"
        md.append(f"| `{ok}` | {a['win_mean']} | {a['loss_mean']} | {da} | {pa} | {b['win_mean']} | {b['loss_mean']} | {db} | {pb} |")

    md += [
        "",
        "## 2. 纯 K 线几何解剖（发布前历史 1H/4H，盈利 vs 亏损）",
        "",
    ]
    for g_src, label in (("geom_1h", "1H 30D 几何画像（vs 15m 结算盈亏）"), ("geom_4h", "4H 30D 几何画像（vs 15m 结算盈亏）")):
        blk = geom_anatomy[g_src]["vs_outcome_15m"]
        md += [
            f"### 2.{1 if g_src=='geom_1h' else 2} {label}（盈 n={blk['n_win']} / 亏 n={blk['n_loss']}）",
            "| 几何特征 | 盈均值 | 亏均值 | 盈中位 | 亏中位 | Δ 均值 | p-value |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for gk in geom_keys:
            x = blk["features"][gk]
            pv = f"{x['p_value']:.3f}{'*' if x['p_value'] is not None and x['p_value'] < 0.05 else ''}" if x["p_value"] is not None else "—"
            dv = f"{x['diff']:+.4f}" if x["diff"] is not None else "—"
            md.append(f"| `{gk}` | {x['win_mean']} | {x['loss_mean']} | {x['win_median']} | {x['loss_median']} | {dv} | {pv} |")
        md.append("")

    md += [
        "### 2.3 D6 客观几何门槛在博主真实计划上的验证（1H 几何 vs 15m 净 R）",
        "| 条件 | 满足 n | 满足净 R (胜率) | 不满足 n | 不满足净 R (胜率) | Δ 净 R | p-value |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for label, x in g_thresholds.items():
        pv = f"{x['p_value']:.3f}{'*' if x['p_value'] is not None and x['p_value'] < 0.05 else ''}" if x["p_value"] is not None else "—"
        dv = f"{x['diff']:+.4f}" if x["diff"] is not None else "—"
        p_s = f"{x['pass_exp_r']:+.3f}R ({x['pass_wr']}%)" if x["pass_exp_r"] is not None else "—"
        f_s = f"{x['fail_exp_r']:+.3f}R ({x['fail_wr']}%)" if x["fail_exp_r"] is not None else "—"
        md.append(f"| `{label}` | {x['pass_n']} | {p_s} | {x['fail_n']} | {f_s} | {dv} | {pv} |")

    md += [
        "",
        "## 3. 升级版无视频独立算法回测（IS 2024–2025 vs OOS 2026，F1+F4 合并）",
        "",
        "| TF | 策略 | 全量 (2024–2026) | IS (2024–2025) | OOS (2026) | PF(全量) | 2024 | 2025 | 2026 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for k in ladder_keys:
            s = backtest[tf]["F1+F4"][k]
            by = s["by_year"]
            md.append(
                f"| {tf} | `{k}` | {fmt_cell(s['full'])} | {fmt_cell(s['is_2024_2025'])} | {fmt_cell(s['oos_2026'])} | "
                f"{s['full']['pf_net']:.3f} | {by['2024']['exp_net_r']:+.3f} ({by['2024']['n']}) | "
                f"{by['2025']['exp_net_r']:+.3f} ({by['2025']['n']}) | {by['2026']['exp_net_r']:+.3f} ({by['2026']['n']}) |"
            )

    md += [
        "",
        "### 3.1 Alpha 复现率量化（F1+F4，相对 `L2-L0` 与 `L3-L0`）",
        "| TF | 算法 | n | 全量净 R | IS 净 R | OOS 净 R | Δ vs L0 | 相对 L2-L0 复现率 | 相对 L3-L0 复现率 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for m in ("D4", "D5", "D6", "D7", "D7_partial"):
            x = alpha_rep[tf][m]
            r2 = f"{x['rep_vs_l2_pct']:.1f}%" if x["rep_vs_l2_pct"] is not None else "N/A"
            r3 = f"{x['rep_vs_l3_pct']:.1f}%" if x["rep_vs_l3_pct"] is not None else "N/A"
            md.append(
                f"| {tf} | `{m}` | {x['n']} | {x['exp_net_r']:+.3f}R | {x['is_exp_net_r']:+.3f}R | "
                f"{x['oos_exp_net_r']:+.3f}R | {x['delta_vs_l0']:+.3f}R | {r2} | {r3} |"
            )

    md += [
        "",
        "## 4. 关键结论与剩余人工壁垒",
        "",
        "> 见上方数据自动汇总；将在最终分析汇报中结合 IS/OOS 稳定性与 p-value 给出定论。",
    ]

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"Wrote MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
