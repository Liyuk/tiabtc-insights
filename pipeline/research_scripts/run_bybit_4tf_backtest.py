#!/usr/bin/env python3
"""
Strict-Native 4-Timeframe Bybit Perpetual Futures Backtest (ZERO Exogenous Indicators)
Data source: market/bybit_BTCUSDT_perp_15m.csv (resampled cleanly into UTC 15m / 1H / 4H / 1D)
Strict anti-lookahead:
  - For each TF, monitoring strictly starts at the first complete TF bar with open_time_ms > published_at_ms.
  - Same-bar SL & TP collision resolves conservatively to SL first.
  - ZERO exogenous indicators (NO EMA200, NO MA, NO ATR).
"""
import bisect
import csv
import datetime as dt
import json
import math
import os
import statistics
from collections import Counter, defaultdict

BASE_IN = "/workspace/t6_3y_analysis"
MKT_PATH = "/workspace/tiabtc-dataset/market/bybit_BTCUSDT_perp_15m.csv"
OUT_DIR = "/workspace/t6_native_4tf/backtests"
os.makedirs(OUT_DIR, exist_ok=True)

# 1. Load Bybit 15m and resample to UTC-aligned 1H, 4H, 1D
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
        for i in range(len(ts15)):
            b = (ts15[i] // step_ms) * step_ms
            buckets[b].append(i)
        ts, o, h, l, c = [], [], [], [], []
        for b in sorted(buckets.keys()):
            idxs = buckets[b]
            # Keep only complete candles (allow >= expected_sub - 1 only if very minor, actually check exact)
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

print("Loading & resampling Bybit BTCUSDT Perp 15m -> 15m / 1H / 4H / 1D...")
MKT = load_and_resample_bybit(MKT_PATH)
for tf, d in MKT.items():
    print(f"  {tf:3s}: {len(d['ts']):6d} complete bars")

# 2. Load plans & audit metadata
with open(os.path.join(BASE_IN, "trade_plans.jsonl"), "r", encoding="utf-8") as f:
    RAW_PLANS = {p["plan_id"]: p for p in (json.loads(line) for line in f)}

with open(os.path.join(BASE_IN, "distillation", "plan_audit_per_plan.csv"), "r", encoding="utf-8") as f:
    AUDIT_ROWS = list(csv.DictReader(f))

# Native video-level F8 bias & video branch class
f8_counts = defaultdict(Counter)
video_groups = defaultdict(list)
for r in AUDIT_ROWS:
    if r["retrospective"] == "False":
        video_groups[r["chrono_id"]].append(r)
        if r["playbook_family"] == "F8_bias_filter_scenario" and r["direction_norm"] in ("long", "short"):
            f8_counts[r["chrono_id"]][r["direction_norm"]] += 1

VIDEO_F8_BIAS = {}
for cid, cnt in f8_counts.items():
    if cnt["long"] > 0 and cnt["short"] == 0:
        VIDEO_F8_BIAS[cid] = "long"
    elif cnt["short"] > 0 and cnt["long"] == 0:
        VIDEO_F8_BIAS[cid] = "short"
    elif cnt["long"] > 0 and cnt["short"] > 0:
        VIDEO_F8_BIAS[cid] = "both"

VIDEO_CLASS = {}
for cid, rows in video_groups.items():
    longs = [r for r in rows if r["direction_norm"] == "long"]
    shorts = [r for r in rows if r["direction_norm"] == "short"]
    if longs and shorts:
        le = any(r["trigger_clarity"] == "explicit_price_and_rule" for r in longs)
        se = any(r["trigger_clarity"] == "explicit_price_and_rule" for r in shorts)
        hv = any(r["conviction"] == "模糊两头堵" or r["trigger_kind"] == "scenario_either" for r in longs + shorts)
        if hv and not (le and se):
            VIDEO_CLASS[cid] = "vague_both_sides"
        elif le and se and not hv:
            VIDEO_CLASS[cid] = "valid_conditional_branch"
        elif le and se and hv:
            VIDEO_CLASS[cid] = "mixed_branch_with_hedge"
        elif le or se:
            VIDEO_CLASS[cid] = "partial_branch"
        else:
            VIDEO_CLASS[cid] = "vague_both_sides"
    elif longs:
        VIDEO_CLASS[cid] = "single_long"
    elif shorts:
        VIDEO_CLASS[cid] = "single_short"
    else:
        VIDEO_CLASS[cid] = "no_directional"

def parse_iso_ms(s):
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)

def fmt_hms(sec):
    sec = int(sec or 0)
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

def map_stated_tf(tf_str):
    s = (tf_str or "").strip()
    if any(k in s for k in ("15m", "5m", "小级别")):
        return "15m"
    if "4H" in s:
        return "4H"
    if "1H" in s:
        return "1H"
    return "1D"  # 1D, 1W, 1W/1D, etc.

# Build 953 deduped A/B1/B2 candidates with full native quote + screenshot mapping
CANDIDATES = []
for r in AUDIT_ROWS:
    if r["setup_representative"] != "True":
        continue
    if r["executability_grade"] not in ("A", "B1", "B2"):
        continue
    p = RAW_PLANS[r["plan_id"]]
    he = p.get("his_exit") or {}
    ls = p.get("level_selection") or {}
    frames = list(p.get("frames") or [])
    if ls.get("frame") and ls["frame"] not in frames:
        frames.insert(0, ls["frame"])
    CANDIDATES.append({
        "chrono_id": r["chrono_id"],
        "plan_id": r["plan_id"],
        "video_id": r["video_id"],
        "year": r["year"],
        "published_at_utc": p["published_at_utc"],
        "pub_ms": parse_iso_ms(p["published_at_utc"]),
        "direction": r["direction_norm"],
        "family": r["playbook_family"],
        "playbook_type": r["playbook_type"],
        "conviction": r["conviction"],
        "grade": r["executability_grade"],
        "stated_tf": r["timeframe"],
        "mapped_tf": map_stated_tf(r["timeframe"]),
        "video_class": VIDEO_CLASS.get(r["chrono_id"], "unknown"),
        "f8_bias": VIDEO_F8_BIAS.get(r["chrono_id"], "none"),
        "trigger_kind": r["trigger_kind"],
        "trig_price": float(r["trig_price"]),
        "orig_stop": float(he["stop_price"]) if he.get("stop_price") is not None else None,
        "orig_target": float(he["target_price"]) if he.get("target_price") is not None else None,
        "quote": (p.get("quote") or "").strip(),
        "quote_ts_sec": p.get("quote_ts_sec"),
        "quote_hms": fmt_hms(p.get("quote_ts_sec")),
        "frames": frames,
    })

CANDIDATES.sort(key=lambda x: (x["pub_ms"], x["plan_id"]))
print(f"Total deduped A/B1/B2 candidates: {len(CANDIDATES)}")
print("Screenshot coverage on A/B1/B2:", sum(1 for c in CANDIDATES if c["frames"]), "/", len(CANDIDATES))

# Native trigger detection per TF (strictly open_time_ms > pub_ms)
SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {"break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail", "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim"}

# Timeframe-appropriate trigger window & default holding window (pure time, zero indicators)
TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_sweep_dip": 0.030}, # 7d trig, 72h hold
    "1H":  {"trig_bars": 168, "hold_bars": 168, "min_sl": 0.010, "def_sl": 0.020, "max_sl": 0.035, "max_sweep_dip": 0.040}, # 7d trig, 7d hold
    "4H":  {"trig_bars": 42,  "hold_bars": 42,  "min_sl": 0.012, "def_sl": 0.025, "max_sl": 0.045, "max_sweep_dip": 0.050}, # 7d trig, 7d hold
    "1D":  {"trig_bars": 14,  "hold_bars": 14,  "min_sl": 0.015, "def_sl": 0.035, "max_sl": 0.060, "max_sweep_dip": 0.070}, # 14d trig, 14d hold
}

def find_trigger_tf(cand, tf_name):
    mkt = MKT[tf_name]
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    idx0 = bisect.bisect_right(ts, cand["pub_ms"])
    n = len(ts)
    if idx0 >= n:
        return None
    end_idx = min(n, idx0 + cfg["trig_bars"])
    lvl = cand["trig_price"]
    d = cand["direction"]
    tk = cand["trigger_kind"]
    max_dip = cfg["max_sweep_dip"]

    if tk == "already_swept_reclaimed":
        if d == "long" and lvl <= o[idx0] <= lvl * 1.025:
            return {"idx": idx0, "entry": o[idx0], "is_limit": False, "sweep_ext": lvl}
        if d == "short" and lvl * 0.975 <= o[idx0] <= lvl:
            return {"idx": idx0, "entry": o[idx0], "is_limit": False, "sweep_ext": lvl}
        for i in range(idx0, min(end_idx, idx0 + max(3, cfg["trig_bars"] // 4))):
            if l[i] <= lvl <= h[i]:
                return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i] if d == "long" else h[i]}
        return None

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

    # Limit touch at level
    for i in range(idx0, end_idx):
        if l[i] <= lvl <= h[i]:
            return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i] if d == "long" else h[i]}
    return None

# Precompute triggers for all 4 TFs
TRIGS = {tf: {} for tf in ("15m", "1H", "4H", "1D")}
for tf in ("15m", "1H", "4H", "1D"):
    for c in CANDIDATES:
        t = find_trigger_tf(c, tf)
        if t:
            TRIGS[tf][c["plan_id"]] = t
    print(f"Triggers on Bybit {tf:3s}: {len(TRIGS[tf])}/{len(CANDIDATES)} ({len(TRIGS[tf])*100.0/len(CANDIDATES):.1f}%)")

def sim_trade_tf(cand, trig, tf_name, stop_buf_pct=0.003, tp_mode="fixed_2.0R",
                 maker_fee=0.0002, taker_fee=0.00055, slip_pct=0.0003):
    mkt = MKT[tf_name]
    cfg = TF_DEFAULTS[tf_name]
    d = cand["direction"]
    entry = trig["entry"]
    idx_ent = trig["idx"]

    # Pure price structural stop (NO ATR!)
    use_orig_stop = False
    if cand["orig_stop"] is not None:
        if d == "long" and cand["orig_stop"] < entry * 0.997:
            base_stop = cand["orig_stop"]
            use_orig_stop = True
        elif d == "short" and cand["orig_stop"] > entry * 1.003:
            base_stop = cand["orig_stop"]
            use_orig_stop = True

    if not use_orig_stop:
        ext = trig["sweep_ext"]
        if d == "long":
            dist = (entry - ext) / entry if ext < entry * 0.995 else cfg["def_sl"]
            dist = min(max(dist, cfg["min_sl"]), cfg["max_sl"])
            base_stop = entry * (1.0 - dist)
        else:
            dist = (ext - entry) / entry if ext > entry * 1.005 else cfg["def_sl"]
            dist = min(max(dist, cfg["min_sl"]), cfg["max_sl"])
            base_stop = entry * (1.0 + dist)

    # Pure percentage anti-wick buffer
    stop = base_stop - entry * stop_buf_pct if d == "long" else base_stop + entry * stop_buf_pct
    risk_abs = abs(entry - stop)
    stop_dist_pct = risk_abs / entry
    if stop_dist_pct <= 0.001:
        return None

    partial = False
    if tp_mode == "orig_or_2R":
        ot = cand["orig_target"]
        if ot is not None and ((d == "long" and ot > entry + 0.5 * risk_abs) or (d == "short" and ot < entry - 0.5 * risk_abs)):
            tp = ot
        else:
            tp = entry + 2.0 * risk_abs if d == "long" else entry - 2.0 * risk_abs
    elif tp_mode == "fixed_1.5R":
        tp = entry + 1.5 * risk_abs if d == "long" else entry - 1.5 * risk_abs
    elif tp_mode == "fixed_2.0R":
        tp = entry + 2.0 * risk_abs if d == "long" else entry - 2.0 * risk_abs
    elif tp_mode == "fixed_3.0R":
        tp = entry + 3.0 * risk_abs if d == "long" else entry - 3.0 * risk_abs
    elif tp_mode == "partial_1R_50_BE_2.5R":
        partial = True
        tp = entry + 2.5 * risk_abs if d == "long" else entry - 2.5 * risk_abs
    else:
        tp = entry + 2.0 * risk_abs if d == "long" else entry - 2.0 * risk_abs

    tp1 = entry + 1.0 * risk_abs if d == "long" else entry - 1.0 * risk_abs

    h, l, c, ts = mkt["h"], mkt["l"], mkt["c"], mkt["ts"]
    n = len(ts)
    start_i = idx_ent + 1
    end_i = min(n - 1, idx_ent + cfg["hold_bars"])
    if start_i >= n:
        return None

    cur_stop = stop
    partial_hit = False
    same_bar_conflict = False
    exit_idx = end_i
    exit_reason = "time_stop"
    gross_r = 0.0
    net_r = 0.0

    ent_fee = maker_fee if trig["is_limit"] else (taker_fee + slip_pct)
    ent_cost_r = ent_fee / stop_dist_pct

    for i in range(start_i, end_i + 1):
        hi, lo = h[i], l[i]
        if d == "long":
            hit_sl = (lo <= cur_stop)
            hit_tp1 = (partial and not partial_hit and hi >= tp1)
            hit_tp = (hi >= tp)
        else:
            hit_sl = (hi >= cur_stop)
            hit_tp1 = (partial and not partial_hit and lo <= tp1)
            hit_tp = (lo <= tp)

        if hit_sl and (hit_tp or hit_tp1):
            same_bar_conflict = True
            exit_idx = i
            if partial_hit:
                gross_r = 0.5
                exit_fee_r = (0.5 * maker_fee + 0.5 * (taker_fee + slip_pct)) / stop_dist_pct
                exit_reason = "partial_then_be"
            else:
                gross_r = -1.0
                exit_fee_r = (taker_fee + slip_pct) / stop_dist_pct
                exit_reason = "stop_loss_conflict"
            net_r = gross_r - ent_cost_r - exit_fee_r
            break

        if hit_sl:
            exit_idx = i
            if partial_hit:
                gross_r = 0.5
                exit_fee_r = (0.5 * maker_fee + 0.5 * (taker_fee + slip_pct)) / stop_dist_pct
                exit_reason = "partial_then_be"
            else:
                gross_r = -1.0
                exit_fee_r = (taker_fee + slip_pct) / stop_dist_pct
                exit_reason = "stop_loss"
            net_r = gross_r - ent_cost_r - exit_fee_r
            break

        if hit_tp1:
            partial_hit = True
            cur_stop = entry
            if hit_tp:
                exit_idx = i
                tp_r = abs(tp - entry) / risk_abs
                gross_r = 0.5 * 1.0 + 0.5 * tp_r
                exit_fee_r = maker_fee / stop_dist_pct
                net_r = gross_r - ent_cost_r - exit_fee_r
                exit_reason = "partial_then_tp"
                break
            continue

        if hit_tp:
            exit_idx = i
            tp_r = abs(tp - entry) / risk_abs
            gross_r = (0.5 * 1.0 + 0.5 * tp_r) if partial_hit else tp_r
            exit_reason = "partial_then_tp" if partial_hit else "take_profit"
            exit_fee_r = maker_fee / stop_dist_pct
            net_r = gross_r - ent_cost_r - exit_fee_r
            break
    else:
        exit_px = c[end_i]
        rem_r = ((exit_px - entry) / risk_abs) if d == "long" else ((entry - exit_px) / risk_abs)
        gross_r = (0.5 * 1.0 + 0.5 * rem_r) if partial_hit else rem_r
        exit_fee_r = ((0.5 * maker_fee + 0.5 * (taker_fee + slip_pct)) if partial_hit else (taker_fee + slip_pct)) / stop_dist_pct
        exit_reason = "partial_then_time" if partial_hit else "time_stop"
        net_r = gross_r - ent_cost_r - exit_fee_r

    return {
        "tf": tf_name,
        "chrono_id": cand["chrono_id"],
        "plan_id": cand["plan_id"],
        "video_id": cand["video_id"],
        "year": cand["year"],
        "published_at_utc": cand["published_at_utc"],
        "direction": d,
        "family": cand["family"],
        "conviction": cand["conviction"],
        "video_class": cand["video_class"],
        "f8_bias": cand["f8_bias"],
        "stated_tf": cand["stated_tf"],
        "trigger_kind": cand["trigger_kind"],
        "entry_ms": ts[idx_ent],
        "exit_ms": ts[exit_idx],
        "entry_utc": dt.datetime.fromtimestamp(ts[idx_ent] / 1000, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "exit_utc": dt.datetime.fromtimestamp(ts[exit_idx] / 1000, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entry_price": round(entry, 2),
        "stop_price": round(stop, 2),
        "tp_price": round(tp, 2),
        "stop_dist_pct": round(stop_dist_pct * 100.0, 3),
        "exit_reason": exit_reason,
        "same_bar_conflict": same_bar_conflict,
        "gross_r": round(gross_r, 4),
        "net_r": round(net_r, 4),
        "quote": cand["quote"],
        "quote_hms": cand["quote_hms"],
        "screenshot": cand["frames"][0] if cand["frames"] else "",
    }

def calc_stats(trades, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, enforce_portfolio=True):
    ordered = sorted(trades, key=lambda x: (x["entry_ms"], x["plan_id"]))
    active = []
    taken = []
    eq_g = 10000.0
    eq_n = 10000.0
    pk_g = eq_g
    pk_n = eq_n
    dd_g = 0.0
    dd_n = 0.0
    streak = 0
    max_streak = 0
    liq_warn = 0

    for tr in ordered:
        if enforce_portfolio:
            active = [a for a in active if a[0] > tr["entry_ms"]]
            if len(active) >= max_conc:
                continue
            if same_dir_limit and sum(1 for a in active if a[1] == tr["direction"]) >= same_dir_limit:
                continue
            active.append((tr["exit_ms"], tr["direction"]))

        sf = tr["stop_dist_pct"] / 100.0
        eff_r = min(risk_pct, max_lev * sf)
        if sf >= (1.0 / max_lev) * 0.8:
            liq_warn += 1
        eq_g *= (1.0 + eff_r * tr["gross_r"])
        eq_n *= (1.0 + eff_r * tr["net_r"])
        pk_g = max(pk_g, eq_g)
        pk_n = max(pk_n, eq_n)
        dd_g = max(dd_g, (pk_g - eq_g) / pk_g)
        dd_n = max(dd_n, (pk_n - eq_n) / pk_n)
        if tr["net_r"] < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
        taken.append(tr)

    n = len(taken)
    if n == 0:
        return {"n_trades": 0}, []
    gr = [t["gross_r"] for t in taken]
    nr = [t["net_r"] for t in taken]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    wr = len(wins) * 100.0 / n
    aw = sum(wins) / len(wins) if wins else 0.0
    al = abs(sum(losses) / len(losses)) if losses else 0.0
    pf_g = sum(x for x in gr if x > 0) / abs(sum(x for x in gr if x < 0)) if any(x < 0 for x in gr) else 0.0
    pf_n = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else 0.0
    exp_g = sum(gr) / n
    exp_n = sum(nr) / n
    ret_g = (eq_g / 10000.0 - 1.0) * 100.0
    ret_n = (eq_n / 10000.0 - 1.0) * 100.0
    cagr_n = ((eq_n / 10000.0) ** (1.0 / 3.0) - 1.0) * 100.0 if eq_n > 0 else -100.0
    std_r = statistics.pstdev(nr) if n > 1 else 0.0
    sharpe = (exp_n / std_r) * math.sqrt(n / 3.0) if std_r > 0 else 0.0
    conflicts = sum(1 for t in taken if t["same_bar_conflict"])
    by_yr = {}
    for yr in ("2024", "2025", "2026"):
        yt = [t for t in taken if t["year"] == yr]
        by_yr[yr] = {
            "n": len(yt),
            "exp_net_r": round(sum(t["net_r"] for t in yt) / len(yt), 4) if yt else 0.0,
            "sum_net_r": round(sum(t["net_r"] for t in yt), 2) if yt else 0.0,
        }
    return {
        "n_trades": n,
        "win_rate_net_pct": round(wr, 2),
        "avg_win_r": round(aw, 3),
        "avg_loss_r": round(al, 3),
        "payoff_ratio": round(aw / al, 3) if al > 0 else 0.0,
        "exp_gross_r": round(exp_g, 4),
        "exp_net_r": round(exp_n, 4),
        "sum_gross_r": round(sum(gr), 2),
        "sum_net_r": round(sum(nr), 2),
        "pf_gross": round(pf_g, 3),
        "pf_net": round(pf_n, 3),
        "ret_gross_pct": round(ret_g, 2),
        "ret_net_pct": round(ret_n, 2),
        "cagr_net_pct": round(cagr_n, 2),
        "max_dd_net_pct": round(dd_n * 100.0, 2),
        "sharpe_net": round(sharpe, 2),
        "max_loss_streak": max_streak,
        "same_bar_conflicts": conflicts,
        "liq_warnings": liq_warn,
        "n_2024": by_yr["2024"]["n"],
        "exp_2024": by_yr["2024"]["exp_net_r"],
        "n_2025": by_yr["2025"]["n"],
        "exp_2025": by_yr["2025"]["exp_net_r"],
        "n_2026": by_yr["2026"]["n"],
        "exp_2026": by_yr["2026"]["exp_net_r"],
    }, taken

# 3. Run full 4-TF Matrix (15m / 1H / 4H / 1D + NATIVE_TF_MATCHED)
matrix_rows = []
all_base_trades_by_tf = {}

CORE_FAMS = [
    "ALL_AB",
    "F1_sweep_reclaim_long",
    "F2_support_pullback_long",
    "F3_reclaim_level_long",
    "F4_resistance_short",
    "F6_breakdown_continuation",
    "F9_breakout_continuation_long",
]

# A. Standard 4-TF × Family (buf=0.30%, fixed_2.0R, both portfolio-capped AND unrestricted single-signal)
for tf in ("15m", "1H", "4H", "1D"):
    tf_trades = []
    for c in CANDIDATES:
        if c["plan_id"] in TRIGS[tf]:
            t = sim_trade_tf(c, TRIGS[tf][c["plan_id"]], tf, stop_buf_pct=0.003, tp_mode="fixed_2.0R")
            if t:
                tf_trades.append(t)
    all_base_trades_by_tf[tf] = tf_trades

    for fam in CORE_FAMS:
        sub = tf_trades if fam == "ALL_AB" else [t for t in tf_trades if t["family"] == fam]
        for mode, enf in [("portfolio_1pct_2conc", True), ("unrestricted_signals", False)]:
            st, _ = calc_stats(sub, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, enforce_portfolio=enf)
            row = {"group": "TF_x_FAMILY", "tf": tf, "family_or_filter": fam, "mode": mode, "buf_pct": 0.30, "tp_mode": "fixed_2.0R", "fee_tier": "standard"}
            row.update(st)
            matrix_rows.append(row)

# B. Native-TF-Matched (run each plan on its own stated timeframe!)
native_matched_trades = []
for c in CANDIDATES:
    mtf = c["mapped_tf"]
    if c["plan_id"] in TRIGS[mtf]:
        t = sim_trade_tf(c, TRIGS[mtf][c["plan_id"]], mtf, stop_buf_pct=0.003, tp_mode="fixed_2.0R")
        if t:
            native_matched_trades.append(t)

for fam in CORE_FAMS:
    sub = native_matched_trades if fam == "ALL_AB" else [t for t in native_matched_trades if t["family"] == fam]
    for mode, enf in [("portfolio_1pct_2conc", True), ("unrestricted_signals", False)]:
        st, _ = calc_stats(sub, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, enforce_portfolio=enf)
        row = {"group": "NATIVE_TF_MATCHED", "tf": "NATIVE_MATCHED", "family_or_filter": fam, "mode": mode, "buf_pct": 0.30, "tp_mode": "fixed_2.0R", "fee_tier": "standard"}
        row.update(st)
        matrix_rows.append(row)

# C. Pure Native Filters across 4 TFs (ZERO exogenous indicators!)
NATIVE_FILTERS = {
    "F8_aligned": lambda t: t["f8_bias"] == t["direction"],
    "F8_opposed": lambda t: t["f8_bias"] in ("long", "short") and t["f8_bias"] != t["direction"],
    "conviction_explicit": lambda t: t["conviction"] == "明确方向",
    "conviction_conditional": lambda t: t["conviction"] == "条件观望",
    "no_vague_both_sides": lambda t: t["conviction"] != "模糊两头堵" and t["video_class"] != "vague_both_sides",
    "valid_branch_or_single": lambda t: t["video_class"] in ("single_long", "single_short", "valid_conditional_branch"),
    "long_only": lambda t: t["direction"] == "long",
    "short_only": lambda t: t["direction"] == "short",
    "F1_plus_F4": lambda t: t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short"),
    "F1_F4_F8_aligned": lambda t: t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short") and t["f8_bias"] == t["direction"],
}

for tf in ("15m", "1H", "4H", "1D"):
    for fname, fn in NATIVE_FILTERS.items():
        sub = [t for t in all_base_trades_by_tf[tf] if fn(t)]
        st, _ = calc_stats(sub, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, enforce_portfolio=True)
        row = {"group": "NATIVE_FILTER", "tf": tf, "family_or_filter": fname, "mode": "portfolio_1pct_2conc", "buf_pct": 0.30, "tp_mode": "fixed_2.0R", "fee_tier": "standard"}
        row.update(st)
        matrix_rows.append(row)

# D. Pure Price Stop-Buffer (0%, 0.30%, 0.50%, 0.75%) & TP (orig_or_2R, 1.5R, 2.0R, 3.0R, partial_1R_50_BE_2.5R) & Fee sensitivity across 4 TFs
for tf in ("15m", "1H", "4H", "1D"):
    for buf in (0.0, 0.005, 0.0075):
        ts_list = [sim_trade_tf(c, TRIGS[tf][c["plan_id"]], tf, stop_buf_pct=buf, tp_mode="fixed_2.0R") for c in CANDIDATES if c["plan_id"] in TRIGS[tf]]
        ts_list = [t for t in ts_list if t]
        for sub_name, flt_fn in [("ALL_AB", lambda t: True), ("F1_only", lambda t: t["family"] == "F1_sweep_reclaim_long")]:
            st, _ = calc_stats([t for t in ts_list if flt_fn(t)], enforce_portfolio=True)
            row = {"group": "BUFFER_TEST", "tf": tf, "family_or_filter": sub_name, "mode": "portfolio_1pct_2conc", "buf_pct": buf * 100.0, "tp_mode": "fixed_2.0R", "fee_tier": "standard"}
            row.update(st)
            matrix_rows.append(row)

    for tpm in ("orig_or_2R", "fixed_1.5R", "fixed_3.0R", "partial_1R_50_BE_2.5R"):
        ts_list = [sim_trade_tf(c, TRIGS[tf][c["plan_id"]], tf, stop_buf_pct=0.003, tp_mode=tpm) for c in CANDIDATES if c["plan_id"] in TRIGS[tf]]
        ts_list = [t for t in ts_list if t]
        st, _ = calc_stats(ts_list, enforce_portfolio=True)
        row = {"group": "TP_TEST", "tf": tf, "family_or_filter": "ALL_AB", "mode": "portfolio_1pct_2conc", "buf_pct": 0.30, "tp_mode": tpm, "fee_tier": "standard"}
        row.update(st)
        matrix_rows.append(row)

    for ftier, (mf, tfee, slp) in [("low", (0.0002, 0.0004, 0.0001)), ("high", (0.00055, 0.00055, 0.0005))]:
        ts_list = [sim_trade_tf(c, TRIGS[tf][c["plan_id"]], tf, stop_buf_pct=0.003, tp_mode="fixed_2.0R", maker_fee=mf, taker_fee=tfee, slip_pct=slp) for c in CANDIDATES if c["plan_id"] in TRIGS[tf]]
        ts_list = [t for t in ts_list if t]
        st, _ = calc_stats(ts_list, enforce_portfolio=True)
        row = {"group": "FEE_TEST", "tf": tf, "family_or_filter": "ALL_AB", "mode": "portfolio_1pct_2conc", "buf_pct": 0.30, "tp_mode": "fixed_2.0R", "fee_tier": ftier}
        row.update(st)
        matrix_rows.append(row)

    # Sizing sensitivity (0.5% / 3x vs 1.0% / 5x)
    st05, _ = calc_stats(all_base_trades_by_tf[tf], risk_pct=0.005, max_conc=1, max_lev=3.0, same_dir_limit=1, enforce_portfolio=True)
    row05 = {"group": "SIZE_TEST", "tf": tf, "family_or_filter": "ALL_AB_0.5pct_3x", "mode": "portfolio_0.5pct_1conc", "buf_pct": 0.30, "tp_mode": "fixed_2.0R", "fee_tier": "standard"}
    row05.update(st05)
    matrix_rows.append(row05)

# Save matrix CSV
mat_csv = os.path.join(OUT_DIR, "bybit_4tf_strategy_matrix.csv")
all_keys = list(matrix_rows[0].keys())
with open(mat_csv, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=all_keys)
    w.writeheader()
    w.writerows(matrix_rows)

# Save detailed trades CSV (all 4 TFs baseline trades with full quote + screenshot mapping)
detail_csv = os.path.join(OUT_DIR, "bybit_4tf_trades_detail.csv")
all_detail = []
for tf in ("15m", "1H", "4H", "1D"):
    all_detail.extend(all_base_trades_by_tf[tf])
with open(detail_csv, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(all_detail[0].keys()))
    w.writeheader()
    w.writerows(all_detail)

# Pick representative positive & negative real trades per TF (with quote & screenshot)
examples_by_tf = {}
for tf in ("15m", "1H", "4H", "1D"):
    tl = [t for t in all_base_trades_by_tf[tf] if t["screenshot"] and t["quote"]]
    pos = sorted([t for t in tl if t["net_r"] > 1.5], key=lambda x: x["net_r"], reverse=True)[:3]
    neg = sorted([t for t in tl if t["net_r"] < -0.9], key=lambda x: x["net_r"])[:2]
    examples_by_tf[tf] = {"winners": pos, "losers": neg}

summary = {
    "datasource": "market/bybit_BTCUSDT_perp_15m.csv (Bybit BTCUSDT Linear Perp ONLY)",
    "exogenous_indicators": "NONE (0 exogenous indicators; NO EMA200, NO ATR)",
    "bar_counts": {tf: len(MKT[tf]["ts"]) for tf in ("15m", "1H", "4H", "1D")},
    "candidates_dedup_AB": len(CANDIDATES),
    "trigger_counts": {tf: len(TRIGS[tf]) for tf in ("15m", "1H", "4H", "1D")},
    "matrix_rows": matrix_rows,
    "examples_by_tf": examples_by_tf,
}
sum_json = os.path.join(OUT_DIR, "bybit_4tf_summary.json")
with open(sum_json, "w", encoding="utf-8") as f:
    json.dump(summary, f, ensure_ascii=False, indent=2)

print("\n=== 4-TF x FAMILY (UNRESTRICTED SIGNALS, Bybit Perp, buf=0.30%, 2R) ===")
for r in matrix_rows:
    if r["group"] in ("TF_x_FAMILY", "NATIVE_TF_MATCHED") and r["mode"] == "unrestricted_signals":
        print(f"{r['tf']:14s} | {r['family_or_filter']:30s} | n={r['n_trades']:3d} | WR={r.get('win_rate_net_pct',0):5.1f}% | expG={r.get('exp_gross_r',0):+.3f}R | expN={r.get('exp_net_r',0):+.3f}R | sumN={r.get('sum_net_r',0):+6.1f}R | PF={r.get('pf_net',0):.2f} | 24/25/26={r.get('exp_2024',0):+.2f}/{r.get('exp_2025',0):+.2f}/{r.get('exp_2026',0):+.2f}")

print("\n=== 4-TF x FAMILY (PORTFOLIO 1% RISK 2 CONC, Bybit Perp, buf=0.30%, 2R) ===")
for r in matrix_rows:
    if r["group"] in ("TF_x_FAMILY", "NATIVE_TF_MATCHED") and r["mode"] == "portfolio_1pct_2conc" and r["family_or_filter"] in ("ALL_AB", "F1_sweep_reclaim_long", "F4_resistance_short", "F2_support_pullback_long", "F6_breakdown_continuation", "F9_breakout_continuation_long"):
        print(f"{r['tf']:14s} | {r['family_or_filter']:30s} | n={r['n_trades']:3d} | WR={r.get('win_rate_net_pct',0):5.1f}% | expG={r.get('exp_gross_r',0):+.3f}R | expN={r.get('exp_net_r',0):+.3f}R | NetRet={r.get('ret_net_pct',0):+6.1f}% | MaxDD={r.get('max_dd_net_pct',0):5.1f}% | PF={r.get('pf_net',0):.2f}")

print("\n=== TOP POSITIVE NET EXPECTANCY CONFIGS ACROSS ALL GROUPS (n>=20) ===")
pos_rows = [r for r in matrix_rows if r.get("n_trades", 0) >= 20 and r.get("exp_net_r", -9) > 0]
for r in sorted(pos_rows, key=lambda x: x["exp_net_r"], reverse=True)[:25]:
    print(f"{r['group']:17s} | {r['tf']:14s} | {r['family_or_filter']:26s} | {r['mode']:20s} | buf={r['buf_pct']:.2f}% | {r['tp_mode']:10s} | n={r['n_trades']:3d} | WR={r['win_rate_net_pct']:5.1f}% | expG={r['exp_gross_r']:+.3f}R | expN={r['exp_net_r']:+.3f}R | NetRet={r['ret_net_pct']:+6.1f}% | DD={r['max_dd_net_pct']:5.1f}% | 24/25/26={r['exp_2024']:+.2f}/{r['exp_2025']:+.2f}/{r['exp_2026']:+.2f}")
