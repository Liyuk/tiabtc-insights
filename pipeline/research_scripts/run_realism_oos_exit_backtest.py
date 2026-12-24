#!/usr/bin/env python3
"""
Mainline B: Backtest Realism Hardening + Funding Rate + IS/OOS Split
+ Pure-Price Market Regime + Dynamic Exit Scan (ZERO Exogenous Indicators).

Data source: market/bybit_BTCUSDT_perp_15m.csv (UTC-aligned 15m / 1H / 4H / 1D).
Anti-lookahead:
  - Trigger monitoring strictly starts at first complete TF bar with open_time_ms > published_at_ms.
  - Same-bar SL & TP collision resolves conservatively to SL first.
  - 30D market regime uses only complete 1D bars closed at or before entry_ms.
  - Transaction costs: Bybit VIP0 (Maker 0.02%, Taker 0.055%, Slippage 0.03%).
  - Funding rate: UTC 00:00 / 08:00 / 16:00 settlements (long pays, short receives).
"""
import bisect
import csv
import datetime as dt
import json
import math
import statistics
from collections import Counter, defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MKT_PATH = REPO_ROOT / "market" / "bybit_BTCUSDT_perp_15m.csv"
JSONL_PATH = REPO_ROOT / "dataset" / "trade_plans.jsonl"
CSV_PATH = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"
OUT_DIR = REPO_ROOT / "reports" / "backtests"
OUT_JSON = OUT_DIR / "2026-12-24_realism_oos_results.json"
OUT_MD = OUT_DIR / "2026-12-24_realism_oos_exit_backtest.md"

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
FUNDING_STEP_MS = 8 * 3600 * 1000  # 8h UTC 00:00 / 08:00 / 16:00
FUNDING_TIERS = [
    ("none_0", 0.0),
    ("low_0.005pct", 0.00005),
    ("base_0.01pct", 0.0001),
    ("high_0.03pct", 0.0003),
]

TFS = ("15m", "1H", "4H", "1D")
STRATEGIES = ("F1", "F4", "F1+F4", "F1+F4+F8")

TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_sweep_dip": 0.030},
    "1H":  {"trig_bars": 168, "hold_bars": 168, "min_sl": 0.010, "def_sl": 0.020, "max_sl": 0.035, "max_sweep_dip": 0.040},
    "4H":  {"trig_bars": 42,  "hold_bars": 42,  "min_sl": 0.012, "def_sl": 0.025, "max_sl": 0.045, "max_sweep_dip": 0.050},
    "1D":  {"trig_bars": 14,  "hold_bars": 14,  "min_sl": 0.015, "def_sl": 0.035, "max_sl": 0.060, "max_sweep_dip": 0.070},
}

SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {
    "break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail",
    "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim"
}


def parse_iso_ms(s):
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


def parse_float(val):
    if val is None or val == "":
        return None
    try:
        return float(val)
    except ValueError:
        return None


def norm_dir(d):
    s = (d or "").strip().lower()
    if s in ("long", "long_bias", "bull", "bullish"):
        return "long"
    if s in ("short", "short_bias", "bear", "bearish"):
        return "short"
    return "neutral"


def count_funding_settlements(start_ms, end_ms):
    """Count UTC 00:00 / 08:00 / 16:00 timestamps t with start_ms < t <= end_ms."""
    if end_ms <= start_ms:
        return 0
    first_t = ((start_ms // FUNDING_STEP_MS) + 1) * FUNDING_STEP_MS
    if first_t > end_ms:
        return 0
    return (end_ms - first_t) // FUNDING_STEP_MS + 1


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


def get_market_regime(entry_ms, d1):
    """Pure-price 30D return & amplitude strictly using complete 1D bars closed <= entry_ms."""
    ts, h, l, c = d1["ts"], d1["h"], d1["l"], d1["c"]
    step = d1["step_ms"]  # 86_400_000
    # A 1D bar with open_time_ms = ts[idx] closes at ts[idx] + step
    idx = bisect.bisect_right(ts, entry_ms - step) - 1
    if idx < 30:
        return "unknown", None, None
    c_now = c[idx]
    c_prev = c[idx - 30]
    if c_prev <= 0:
        return "unknown", None, None
    ret_30d = (c_now - c_prev) / c_prev
    hi_30 = max(h[idx - 29:idx + 1])
    lo_30 = min(l[idx - 29:idx + 1])
    amp_30d = (hi_30 - lo_30) / lo_30 if lo_30 > 0 else 0.0
    if ret_30d > 0.10:
        regime = "bull"
    elif ret_30d < -0.10:
        regime = "bear"
    else:
        regime = "range"
    return regime, ret_30d, amp_30d


def load_candidates():
    raw_plans = {}
    f8_counts = defaultdict(Counter)
    video_targets = defaultdict(set)

    with open(JSONL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            raw_plans[p["plan_id"]] = p
            if p.get("retrospective"):
                continue
            cid = p["chrono_id"]
            dn = norm_dir(p.get("direction"))
            if p.get("playbook_family") == "F8_bias_filter_scenario" and dn in ("long", "short"):
                f8_counts[cid][dn] += 1
            he = p.get("his_exit") or {}
            tp_raw = parse_float(he.get("target_price"))
            if tp_raw is not None and tp_raw > 0:
                video_targets[cid].add(tp_raw)

    video_f8_bias = {}
    for cid, cnt in f8_counts.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            video_f8_bias[cid] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            video_f8_bias[cid] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            video_f8_bias[cid] = "both"

    candidates = []
    with open(CSV_PATH, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            # Also fold CSV target_price_raw into video_targets for non-retro rows
            p = raw_plans.get(r["plan_id"])
            if not p:
                continue
            if not p.get("retrospective"):
                tp_csv = parse_float(r.get("target_price_raw"))
                if tp_csv is not None and tp_csv > 0:
                    video_targets[r["chrono_id"]].add(tp_csv)
            if r["grade"] not in ("A", "B1", "B2"):
                continue
            if not p.get("setup_representative"):
                continue
            trig_px = parse_float(r.get("trigger_price"))
            if trig_px is None:
                continue
            he = p.get("his_exit") or {}
            pub_utc = p["published_at_utc"]
            candidates.append({
                "chrono_id": r["chrono_id"],
                "plan_id": r["plan_id"],
                "video_id": r["video_id"],
                "year": pub_utc[:4],
                "published_at_utc": pub_utc,
                "pub_ms": parse_iso_ms(pub_utc),
                "direction": r["direction_norm"],
                "family": r["family"],
                "conviction": r["conviction"],
                "grade": r["grade"],
                "stated_tf": r["stated_tf"],
                "f8_bias": video_f8_bias.get(r["chrono_id"], "none"),
                "trigger_kind": r["trigger_kind"],
                "trig_price": trig_px,
                "orig_stop": parse_float(he.get("stop_price")),
                "orig_target": parse_float(he.get("target_price")),
                "video_targets": sorted(video_targets.get(r["chrono_id"], set())),
            })

    candidates.sort(key=lambda x: (x["pub_ms"], x["plan_id"]))
    return candidates


def find_trigger_tf(cand, mkt, tf_name):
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

    for i in range(idx0, end_idx):
        if l[i] <= lvl <= h[i]:
            return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i] if d == "long" else h[i]}
    return None


def sim_trade(cand, trig, mkt, d1_mkt, tf_name, exit_mode="fixed_2.0R", hold_mult=1.0,
              stop_buf_pct=0.003, funding_rate_8h=0.0):
    cfg = TF_DEFAULTS[tf_name]
    d = cand["direction"]
    entry = trig["entry"]
    idx_ent = trig["idx"]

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

    stop = base_stop - entry * stop_buf_pct if d == "long" else base_stop + entry * stop_buf_pct
    risk_abs = abs(entry - stop)
    stop_dist_pct = risk_abs / entry
    if stop_dist_pct <= 0.001:
        return None

    partial = False
    used_video_target = False
    if exit_mode == "same_video_target":
        cands = []
        if d == "long":
            cands = [p for p in cand["video_targets"] if p >= entry + 1.0 * risk_abs]
            if cands:
                tp = min(cands)
                used_video_target = True
            else:
                tp = entry + 2.0 * risk_abs
        else:
            cands = [p for p in cand["video_targets"] if p <= entry - 1.0 * risk_abs]
            if cands:
                tp = max(cands)
                used_video_target = True
            else:
                tp = entry - 2.0 * risk_abs
    elif exit_mode == "partial_1R_50_BE_2.5R":
        partial = True
        tp = entry + 2.5 * risk_abs if d == "long" else entry - 2.5 * risk_abs
    elif exit_mode == "partial_1R_50_BE_3.0R":
        partial = True
        tp = entry + 3.0 * risk_abs if d == "long" else entry - 3.0 * risk_abs
    else:  # fixed_2.0R (including time window variations)
        tp = entry + 2.0 * risk_abs if d == "long" else entry - 2.0 * risk_abs

    tp1 = entry + 1.0 * risk_abs if d == "long" else entry - 1.0 * risk_abs

    h, l, c, ts = mkt["h"], mkt["l"], mkt["c"], mkt["ts"]
    n = len(ts)
    hold_bars = max(1, int(round(cfg["hold_bars"] * hold_mult)))
    start_i = idx_ent + 1
    end_i = min(n - 1, idx_ent + hold_bars)
    if start_i >= n:
        return None

    cur_stop = stop
    partial_hit = False
    partial_idx = None
    same_bar_conflict = False
    exit_idx = end_i
    exit_reason = "time_stop"
    gross_r = 0.0
    net_r_no_fund = 0.0

    ent_fee = MAKER_FEE if trig["is_limit"] else (TAKER_FEE + SLIP_PCT)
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
                exit_fee_r = (0.5 * MAKER_FEE + 0.5 * (TAKER_FEE + SLIP_PCT)) / stop_dist_pct
                exit_reason = "partial_then_be"
            else:
                gross_r = -1.0
                exit_fee_r = (TAKER_FEE + SLIP_PCT) / stop_dist_pct
                exit_reason = "stop_loss_conflict"
            net_r_no_fund = gross_r - ent_cost_r - exit_fee_r
            break

        if hit_sl:
            exit_idx = i
            if partial_hit:
                gross_r = 0.5
                exit_fee_r = (0.5 * MAKER_FEE + 0.5 * (TAKER_FEE + SLIP_PCT)) / stop_dist_pct
                exit_reason = "partial_then_be"
            else:
                gross_r = -1.0
                exit_fee_r = (TAKER_FEE + SLIP_PCT) / stop_dist_pct
                exit_reason = "stop_loss"
            net_r_no_fund = gross_r - ent_cost_r - exit_fee_r
            break

        if hit_tp1:
            partial_hit = True
            partial_idx = i
            cur_stop = entry
            if hit_tp:
                exit_idx = i
                tp_r = abs(tp - entry) / risk_abs
                gross_r = 0.5 * 1.0 + 0.5 * tp_r
                exit_fee_r = MAKER_FEE / stop_dist_pct
                net_r_no_fund = gross_r - ent_cost_r - exit_fee_r
                exit_reason = "partial_then_tp"
                break
            continue

        if hit_tp:
            exit_idx = i
            tp_r = abs(tp - entry) / risk_abs
            gross_r = (0.5 * 1.0 + 0.5 * tp_r) if partial_hit else tp_r
            exit_reason = "partial_then_tp" if partial_hit else "take_profit"
            exit_fee_r = MAKER_FEE / stop_dist_pct
            net_r_no_fund = gross_r - ent_cost_r - exit_fee_r
            break
    else:
        exit_px = c[end_i]
        rem_r = ((exit_px - entry) / risk_abs) if d == "long" else ((entry - exit_px) / risk_abs)
        gross_r = (0.5 * 1.0 + 0.5 * rem_r) if partial_hit else rem_r
        exit_fee_r = ((0.5 * MAKER_FEE + 0.5 * (TAKER_FEE + SLIP_PCT)) if partial_hit else (TAKER_FEE + SLIP_PCT)) / stop_dist_pct
        exit_reason = "partial_then_time" if partial_hit else "time_stop"
        net_r_no_fund = gross_r - ent_cost_r - exit_fee_r

    entry_ms = ts[idx_ent]
    exit_ms = ts[exit_idx]
    # Accurate settlement count weighted by remaining position size for partials
    if partial_hit and partial_idx is not None:
        tp1_ms = ts[partial_idx]
        s_full = count_funding_settlements(entry_ms, tp1_ms)
        s_rem = count_funding_settlements(tp1_ms, exit_ms)
        eff_settle = s_full * 1.0 + s_rem * 0.5
        raw_settle = count_funding_settlements(entry_ms, exit_ms)
    else:
        raw_settle = count_funding_settlements(entry_ms, exit_ms)
        eff_settle = float(raw_settle)

    # Funding sign: long pays (+cost), short receives (-cost)
    sign = 1.0 if d == "long" else -1.0
    funding_cost_pct = sign * eff_settle * funding_rate_8h
    funding_r = funding_cost_pct / stop_dist_pct
    net_r = net_r_no_fund - funding_r

    regime, ret_30d, amp_30d = get_market_regime(entry_ms, d1_mkt)

    return {
        "tf": tf_name,
        "chrono_id": cand["chrono_id"],
        "plan_id": cand["plan_id"],
        "year": cand["year"],
        "period": "OOS_2026" if cand["year"] == "2026" else "IS_2024_2025",
        "direction": d,
        "family": cand["family"],
        "f8_bias": cand["f8_bias"],
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "hold_hours": (exit_ms - entry_ms) / 3_600_000.0,
        "stop_dist_pct": stop_dist_pct * 100.0,
        "exit_reason": exit_reason,
        "same_bar_conflict": same_bar_conflict,
        "used_video_target": used_video_target,
        "tp_r": abs(tp - entry) / risk_abs,
        "raw_settle": raw_settle,
        "eff_settle": eff_settle,
        "gross_r": gross_r,
        "net_r_no_fund": net_r_no_fund,
        "funding_r": funding_r,
        "net_r": net_r,
        "regime": regime,
        "ret_30d": ret_30d,
        "amp_30d": amp_30d,
    }


def filter_strategy(trades, strat):
    if strat == "F1":
        return [t for t in trades if t["family"] == "F1_sweep_reclaim_long"]
    if strat == "F4":
        return [t for t in trades if t["family"] == "F4_resistance_short"]
    if strat == "F1+F4":
        return [t for t in trades if t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")]
    if strat == "F1+F4+F8":
        return [
            t for t in trades
            if t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")
            and t["f8_bias"] == t["direction"]
        ]
    raise ValueError(f"Unknown strategy: {strat}")


def calc_stats(trades, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1,
               enforce_portfolio=True, years_span=3.0):
    ordered = sorted(trades, key=lambda x: (x["entry_ms"], x["plan_id"]))
    active = []
    taken = []
    eq_n = 10000.0
    pk_n = eq_n
    dd_n = 0.0
    streak = 0
    max_streak = 0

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
        eq_n *= (1.0 + eff_r * tr["net_r"])
        pk_n = max(pk_n, eq_n)
        dd_n = max(dd_n, (pk_n - eq_n) / pk_n)
        if tr["net_r"] < 0:
            streak += 1
            max_streak = max(max_streak, streak)
        else:
            streak = 0
        taken.append(tr)

    n = len(taken)
    if n == 0:
        return {"n_trades": 0}
    gr = [t["gross_r"] for t in taken]
    nr = [t["net_r"] for t in taken]
    fr = [t["funding_r"] for t in taken]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    wr = len(wins) * 100.0 / n
    pf_n = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    exp_g = sum(gr) / n
    exp_n = sum(nr) / n
    avg_fr = sum(fr) / n
    ret_n = (eq_n / 10000.0 - 1.0) * 100.0
    cagr_n = ((eq_n / 10000.0) ** (1.0 / years_span) - 1.0) * 100.0 if eq_n > 0 else -100.0
    std_r = statistics.pstdev(nr) if n > 1 else 0.0
    sharpe = (exp_n / std_r) * math.sqrt(n / years_span) if std_r > 0 else 0.0
    max_dd_pct = dd_n * 100.0
    calmar = (cagr_n / max_dd_pct) if max_dd_pct > 0 else 0.0

    amps = [t["amp_30d"] for t in taken if t["amp_30d"] is not None]
    return {
        "n_trades": n,
        "win_rate_net_pct": round(wr, 2),
        "exp_gross_r": round(exp_g, 4),
        "exp_net_r": round(exp_n, 4),
        "sum_net_r": round(sum(nr), 2),
        "avg_funding_cost_r": round(avg_fr, 4),
        "sum_funding_cost_r": round(sum(fr), 2),
        "avg_hold_hours": round(sum(t["hold_hours"] for t in taken) / n, 1),
        "avg_eff_settle": round(sum(t["eff_settle"] for t in taken) / n, 2),
        "pf_net": round(pf_n, 3),
        "ret_net_pct": round(ret_n, 2),
        "cagr_net_pct": round(cagr_n, 2),
        "max_dd_net_pct": round(max_dd_pct, 2),
        "sharpe_net": round(sharpe, 2),
        "calmar_net": round(calmar, 2),
        "max_loss_streak": max_streak,
        "same_bar_conflicts": sum(1 for t in taken if t["same_bar_conflict"]),
        "used_video_target_pct": round(sum(1 for t in taken if t["used_video_target"]) * 100.0 / n, 1),
        "avg_amp_30d_pct": round((sum(amps) / len(amps)) * 100.0, 2) if amps else None,
    }


def apply_funding_to_trades(trades, rate_8h):
    """Return shallow copies of trades with funding_r & net_r recomputed at rate_8h."""
    out = []
    for t in trades:
        sign = 1.0 if t["direction"] == "long" else -1.0
        sf = t["stop_dist_pct"] / 100.0
        funding_r = (sign * t["eff_settle"] * rate_8h) / sf
        nt = dict(t)
        nt["funding_r"] = funding_r
        nt["net_r"] = t["net_r_no_fund"] - funding_r
        out.append(nt)
    return out


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print("Loading & resampling Bybit BTCUSDT Perp 15m -> 15m / 1H / 4H / 1D...")
    mkt = load_and_resample_bybit(MKT_PATH)
    for tf in TFS:
        print(f"  {tf:3s}: {len(mkt[tf]['ts']):6d} complete bars")

    candidates = load_candidates()
    print(f"Loaded deduped A/B1/B2 candidates: {len(candidates)}")
    print(f"  F1: {sum(1 for c in candidates if c['family']=='F1_sweep_reclaim_long')}, "
          f"F4: {sum(1 for c in candidates if c['family']=='F4_resistance_short')}")

    trigs = {tf: {} for tf in TFS}
    for tf in TFS:
        for c in candidates:
            tr = find_trigger_tf(c, mkt[tf], tf)
            if tr:
                trigs[tf][c["plan_id"]] = tr
        print(f"Triggers {tf:3s}: {len(trigs[tf])}/{len(candidates)}")

    # Precompute baseline trades (fixed 2R, 1.0x hold, 0% funding) for all 4 TFs
    base_trades_0 = {tf: [] for tf in TFS}
    for tf in TFS:
        for c in candidates:
            if c["plan_id"] in trigs[tf]:
                tr = sim_trade(c, trigs[tf][c["plan_id"]], mkt[tf], mkt["1D"], tf,
                               exit_mode="fixed_2.0R", hold_mult=1.0, funding_rate_8h=0.0)
                if tr:
                    base_trades_0[tf].append(tr)

    # 1. Funding Rate Sensitivity (0%, 0.005%, 0.01%, 0.03% / 8h)
    funding_results = []
    for tf in TFS:
        for tier_name, rate in FUNDING_TIERS:
            t_list = apply_funding_to_trades(base_trades_0[tf], rate)
            for strat in STRATEGIES:
                sub = filter_strategy(t_list, strat)
                st_p = calc_stats(sub, enforce_portfolio=True, years_span=3.0)
                st_u = calc_stats(sub, enforce_portfolio=False, years_span=3.0)
                funding_results.append({
                    "tf": tf, "strategy": strat, "funding_tier": tier_name, "rate_8h": rate,
                    "portfolio": st_p, "unrestricted": st_u,
                })

    # 2. IS (2024-2025) vs OOS (2026) Split (at 0% and base 0.01%/8h)
    is_oos_results = []
    for tf in TFS:
        for tier_name, rate in [("none_0", 0.0), ("base_0.01pct", 0.0001)]:
            t_list = apply_funding_to_trades(base_trades_0[tf], rate)
            for strat in STRATEGIES:
                sub = filter_strategy(t_list, strat)
                is_sub = [t for t in sub if t["period"] == "IS_2024_2025"]
                oos_sub = [t for t in sub if t["period"] == "OOS_2026"]
                is_oos_results.append({
                    "tf": tf, "strategy": strat, "funding_tier": tier_name,
                    "IS_portfolio": calc_stats(is_sub, enforce_portfolio=True, years_span=2.0),
                    "OOS_portfolio": calc_stats(oos_sub, enforce_portfolio=True, years_span=1.0),
                    "IS_unrestricted": calc_stats(is_sub, enforce_portfolio=False, years_span=2.0),
                    "OOS_unrestricted": calc_stats(oos_sub, enforce_portfolio=False, years_span=1.0),
                })

    # 3. Pure-Price Market Regime Breakdown (at base 0.01%/8h)
    regime_results = []
    for tf in TFS:
        t_list = apply_funding_to_trades(base_trades_0[tf], 0.0001)
        for strat in STRATEGIES:
            sub = filter_strategy(t_list, strat)
            for reg in ("bull", "bear", "range"):
                r_sub = [t for t in sub if t["regime"] == reg]
                regime_results.append({
                    "tf": tf, "strategy": strat, "regime": reg,
                    "portfolio": calc_stats(r_sub, enforce_portfolio=True, years_span=3.0),
                    "unrestricted": calc_stats(r_sub, enforce_portfolio=False, years_span=3.0),
                })

    # 4. Dynamic Exit Scan (at base 0.01%/8h funding + VIP0 fees + 0.03% slip)
    exit_specs = [
        ("fixed_2.0R", "fixed_2.0R", 1.0),
        ("same_video_target", "same_video_target", 1.0),
        ("partial_1R_50_BE_2.5R", "partial_1R_50_BE_2.5R", 1.0),
        ("partial_1R_50_BE_3.0R", "partial_1R_50_BE_3.0R", 1.0),
        ("fixed_2.0R_time_0.5x", "fixed_2.0R", 0.5),
        ("fixed_2.0R_time_2.0x", "fixed_2.0R", 2.0),
    ]
    exit_results = []
    exit_trades_cache = {}
    for label, emode, hmult in exit_specs:
        for tf in TFS:
            t_list = []
            for c in candidates:
                if c["plan_id"] in trigs[tf]:
                    tr = sim_trade(c, trigs[tf][c["plan_id"]], mkt[tf], mkt["1D"], tf,
                                   exit_mode=emode, hold_mult=hmult, funding_rate_8h=0.0001)
                    if tr:
                        t_list.append(tr)
            exit_trades_cache[(label, tf)] = t_list
            for strat in STRATEGIES:
                sub = filter_strategy(t_list, strat)
                exit_results.append({
                    "exit_rule": label, "tf": tf, "strategy": strat,
                    "portfolio": calc_stats(sub, enforce_portfolio=True, years_span=3.0),
                    "unrestricted": calc_stats(sub, enforce_portfolio=False, years_span=3.0),
                })

    # 5. Risk Config Grid (on key strategies/TFs under base funding 0.01%/8h)
    risk_configs = [
        (0.005, 1, 1, 3.0),
        (0.005, 2, 1, 3.0),
        (0.010, 1, 1, 5.0),
        (0.010, 2, 1, 5.0),
        (0.010, 3, 2, 5.0),
        (0.015, 2, 1, 5.0),
    ]
    risk_grid = []
    best_exit_per_tf = {}
    for tf in TFS:
        # pick best exit rule on F1+F4+F8 portfolio exp_net_r (min 20 trades)
        cands = [r for r in exit_results if r["tf"] == tf and r["strategy"] == "F1+F4+F8" and r["portfolio"].get("n_trades", 0) >= 20]
        if not cands:
            cands = [r for r in exit_results if r["tf"] == tf and r["strategy"] == "F1+F4"]
        best = max(cands, key=lambda x: x["portfolio"].get("exp_net_r", -99))
        best_exit_per_tf[tf] = best["exit_rule"]

    for tf in TFS:
        for strat in ("F1", "F1+F4", "F1+F4+F8"):
            for ex_lbl in ("fixed_2.0R", best_exit_per_tf[tf]):
                # deduplicate if same
                if ex_lbl == best_exit_per_tf[tf] and ex_lbl == "fixed_2.0R":
                    pass
                sub = filter_strategy(exit_trades_cache[(ex_lbl, tf)], strat)
                for rpct, mconc, sdir, mlev in risk_configs:
                    st = calc_stats(sub, risk_pct=rpct, max_conc=mconc, max_lev=mlev,
                                    same_dir_limit=sdir, enforce_portfolio=True, years_span=3.0)
                    risk_grid.append({
                        "tf": tf, "strategy": strat, "exit_rule": ex_lbl,
                        "risk_pct": rpct, "max_conc": mconc, "same_dir_limit": sdir, "max_lev": mlev,
                        "stats": st,
                    })

    # Regime distribution across 1D bars (reference context)
    d1 = mkt["1D"]
    reg_bar_counts = Counter()
    for i in range(30, len(d1["ts"])):
        r_30 = (d1["c"][i] - d1["c"][i - 30]) / d1["c"][i - 30]
        if r_30 > 0.10:
            reg_bar_counts["bull"] += 1
        elif r_30 < -0.10:
            reg_bar_counts["bear"] += 1
        else:
            reg_bar_counts["range"] += 1

    payload = {
        "generated_date": "2026-12-24",
        "datasource": "market/bybit_BTCUSDT_perp_15m.csv",
        "exogenous_indicators": "NONE",
        "fee_model": {"maker": MAKER_FEE, "taker": TAKER_FEE, "slippage": SLIP_PCT},
        "funding_tiers": [{"name": k, "rate_8h": v} for k, v in FUNDING_TIERS],
        "bar_counts": {tf: len(mkt[tf]["ts"]) for tf in TFS},
        "candidates_dedup_AB": len(candidates),
        "trigger_counts": {tf: len(trigs[tf]) for tf in TFS},
        "d1_regime_bar_counts": dict(reg_bar_counts),
        "funding_sensitivity": funding_results,
        "is_oos_split": is_oos_results,
        "regime_breakdown": regime_results,
        "exit_scan": exit_results,
        "best_exit_per_tf_F1F4F8": best_exit_per_tf,
        "risk_config_grid": risk_grid,
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(f"Wrote {OUT_JSON}")

    # Generate concise, high-signal Markdown report
    write_markdown_report(payload)
    print(f"Wrote {OUT_MD}")


def fmt_pct(v, signed=False):
    if v is None:
        return "N/A"
    return f"{v:+.2f}%" if signed else f"{v:.2f}%"


def fmt_r(v, signed=True):
    if v is None:
        return "N/A"
    return f"{v:+.3f}R" if signed else f"{v:.3f}R"


def write_markdown_report(data):
    lines = []
    lines.append("# TiaBTC 3年回测真实性加固报告：资金费率 + IS/OOS 切分 + 行情体制 + 动态出场扫描")
    lines.append("")
    lines.append("- **日期**: 2026-12-24")
    lines.append("- **数据源**: `market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐重采样为完整 `15m / 1H / 4H / 1D` K 线，零外源指标）")
    lines.append("- **样本**: 去重 `A/B1/B2` 候选计划 **953** 条（触发数: `15m: {15m}` / `1H: {1H}` / `4H: {4H}` / `1D: {1D}`）".format(**data["trigger_counts"]))
    lines.append("- **交易成本**: Bybit VIP0（Maker `0.02%`，Taker `0.055%` + 滑点 `0.03%`），同柱 SL/TP 冲突一律按先止损保守结算")
    lines.append("- **组合默认风控**: 单笔风险 `1.0%`，并发上限 `2`，同向最多 `1`，杠杆上限 `5x`（同时附带无限制单信号口径供对照）")
    lines.append("- **资金费率结算**: 按持仓实际跨越的 UTC `00:00 / 08:00 / 16:00` 次数计收（**多头付、空头收**；分段止盈后仅按剩余 50% 仓位计提）")
    lines.append("")

    # Section 1: Funding Rate Sensitivity
    lines.append("## 1. 永续资金费率敏感性（固定 `2R` 基准，组合口径）")
    lines.append("")
    lines.append("| 周期 | 策略 | 0% 基线 净E[R] (累计R) | 低 `0.005%/8h` 净E[R] | 基准 `0.01%/8h` 净E[R] (净收益 / MaxDD / PF) | 高 `0.03%/8h` 净E[R] | 基准 vs 0% 资金R影响 | 平均持仓(h) / 结算次数 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    f_idx = {(r["tf"], r["strategy"], r["funding_tier"]): r for r in data["funding_sensitivity"]}
    for tf in TFS:
        for strat in STRATEGIES:
            r0 = f_idx[(tf, strat, "none_0")]["portfolio"]
            rl = f_idx[(tf, strat, "low_0.005pct")]["portfolio"]
            rb = f_idx[(tf, strat, "base_0.01pct")]["portfolio"]
            rh = f_idx[(tf, strat, "high_0.03pct")]["portfolio"]
            if rb.get("n_trades", 0) == 0:
                continue
            delta_r = rb["exp_net_r"] - r0["exp_net_r"]
            lines.append(
                f"| `{tf}` | `{strat}` | {fmt_r(r0['exp_net_r'])} ({r0['sum_net_r']:+.1f}R) | "
                f"{fmt_r(rl['exp_net_r'])} | "
                f"**{fmt_r(rb['exp_net_r'])}** ({fmt_pct(rb['ret_net_pct'], True)} / {fmt_pct(rb['max_dd_net_pct'])} / {rb['pf_net']:.2f}) | "
                f"{fmt_r(rh['exp_net_r'])} | {delta_r:+.4f}R/笔 | {rb['avg_hold_hours']:.1f}h / {rb['avg_eff_settle']:.1f}次 |"
            )
    lines.append("")

    # Section 2: IS vs OOS Split
    lines.append("## 2. 样本内（IS: 2024–2025）vs 样本外（OOS: 2026）切分")
    lines.append("")
    lines.append("### 2.1 基准资金费率 `0.01%/8h`（组合口径）")
    lines.append("")
    lines.append("| 周期 | 策略 | IS 笔数 | IS 胜率 | IS 净E[R] | IS 累计R | IS PF | IS MaxDD | IS Sharpe | OOS 笔数 | OOS 胜率 | OOS 净E[R] | OOS 累计R | OOS PF | OOS MaxDD | OOS Sharpe |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    io_idx = {(r["tf"], r["strategy"], r["funding_tier"]): r for r in data["is_oos_split"]}
    for tf in TFS:
        for strat in STRATEGIES:
            rec = io_idx[(tf, strat, "base_0.01pct")]
            isp, oosp = rec["IS_portfolio"], rec["OOS_portfolio"]
            is_str = f"{isp.get('n_trades',0)} | {isp.get('win_rate_net_pct',0):.1f}% | {fmt_r(isp.get('exp_net_r'))} | {isp.get('sum_net_r',0):+.1f}R | {isp.get('pf_net',0):.2f} | {isp.get('max_dd_net_pct',0):.1f}% | {isp.get('sharpe_net',0):.2f}" if isp.get("n_trades") else "0 | - | - | - | - | - | -"
            oos_str = f"{oosp.get('n_trades',0)} | {oosp.get('win_rate_net_pct',0):.1f}% | {fmt_r(oosp.get('exp_net_r'))} | {oosp.get('sum_net_r',0):+.1f}R | {oosp.get('pf_net',0):.2f} | {oosp.get('max_dd_net_pct',0):.1f}% | {oosp.get('sharpe_net',0):.2f}" if oosp.get("n_trades") else "0 | - | - | - | - | - | -"
            lines.append(f"| `{tf}` | `{strat}` | {is_str} | {oos_str} |")
    lines.append("")

    lines.append("### 2.2 未扣资金费率 `0%` 基线对照（组合口径）")
    lines.append("")
    lines.append("| 周期 | 策略 | IS 笔数 | IS 净E[R] | IS 累计R | OOS 笔数 | OOS 净E[R] | OOS 累计R |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|")
    for tf in TFS:
        for strat in STRATEGIES:
            rec = io_idx[(tf, strat, "none_0")]
            isp, oosp = rec["IS_portfolio"], rec["OOS_portfolio"]
            if not isp.get("n_trades") and not oosp.get("n_trades"):
                continue
            lines.append(
                f"| `{tf}` | `{strat}` | {isp.get('n_trades',0)} | {fmt_r(isp.get('exp_net_r'))} | {isp.get('sum_net_r',0):+.1f}R | "
                f"{oosp.get('n_trades',0)} | {fmt_r(oosp.get('exp_net_r'))} | {oosp.get('sum_net_r',0):+.1f}R |"
            )
    lines.append("")

    # Section 3: Market Regime Breakdown
    rbc = data["d1_regime_bar_counts"]
    lines.append("## 3. 纯价格行情体制拆解（触发前 30 天收盘涨跌幅，零外源指标）")
    lines.append("")
    lines.append(f"- 3 年日线分布参考：上涨趋势 (`> +10%`) **{rbc.get('bull', 0)}** 天、下跌趋势 (`< -10%`) **{rbc.get('bear', 0)}** 天、震荡区间 (`[-10%, +10%]`) **{rbc.get('range', 0)}** 天。")
    lines.append("- 下表均在**基准资金费率 `0.01%/8h` + 组合口径**下统计：")
    lines.append("")
    lines.append("| 周期 | 策略 | 体制 | 笔数 | 胜率 | 净E[R] | 累计R | PF | MaxDD | 平均30D振幅 |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|")
    reg_idx = {(r["tf"], r["strategy"], r["regime"]): r for r in data["regime_breakdown"]}
    for tf in TFS:
        for strat in ("F1", "F4", "F1+F4+F8"):
            for reg in ("bull", "bear", "range"):
                st = reg_idx[(tf, strat, reg)]["portfolio"]
                if not st.get("n_trades"):
                    continue
                lines.append(
                    f"| `{tf}` | `{strat}` | `{reg}` | {st['n_trades']} | {st['win_rate_net_pct']:.1f}% | "
                    f"{fmt_r(st['exp_net_r'])} | {st['sum_net_r']:+.1f}R | {st['pf_net']:.2f} | "
                    f"{st['max_dd_net_pct']:.1f}% | {fmt_pct(st.get('avg_amp_30d_pct'))} |"
                )
    lines.append("")

    # Section 4: Dynamic Exit Scan
    lines.append("## 4. 动态出场扫描（基准交易成本 + 基准资金费率 `0.01%/8h`）")
    lines.append("")
    lines.append("| 周期 | 策略 | 出场规则 | 笔数 | 胜率 | 净E[R] | 累计R | 净收益 | MaxDD | PF | Sharpe | Calmar | 同视频目标命中率 |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for r in data["exit_scan"]:
        if r["strategy"] not in ("F1", "F4", "F1+F4+F8"):
            continue
        st = r["portfolio"]
        if not st.get("n_trades"):
            continue
        lines.append(
            f"| `{r['tf']}` | `{r['strategy']}` | `{r['exit_rule']}` | {st['n_trades']} | "
            f"{st['win_rate_net_pct']:.1f}% | {fmt_r(st['exp_net_r'])} | {st['sum_net_r']:+.1f}R | "
            f"{fmt_pct(st['ret_net_pct'], True)} | {st['max_dd_net_pct']:.1f}% | {st['pf_net']:.2f} | "
            f"{st['sharpe_net']:.2f} | {st['calmar_net']:.2f} | {st['used_video_target_pct']:.1f}% |"
        )
    lines.append("")

    # Section 5: Risk Config Recommendations
    lines.append("## 5. 风控参数网格（资金费率 `0.01%/8h`，重点展示 `F1+F4+F8` 与 `F1`）")
    lines.append("")
    lines.append("| 周期 | 策略 | 出场规则 | 单笔风险 | 并发/同向 | 杠杆上限 | 笔数 | 净E[R] | 净收益 | MaxDD | Calmar |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|")
    seen = set()
    for g in data["risk_config_grid"]:
        if g["strategy"] not in ("F1", "F1+F4+F8"):
            continue
        key = (g["tf"], g["strategy"], g["exit_rule"], g["risk_pct"], g["max_conc"], g["same_dir_limit"])
        if key in seen:
            continue
        seen.add(key)
        st = g["stats"]
        if not st.get("n_trades"):
            continue
        lines.append(
            f"| `{g['tf']}` | `{g['strategy']}` | `{g['exit_rule']}` | {g['risk_pct']*100:.1f}% | "
            f"{g['max_conc']}/{g['same_dir_limit']} | {g['max_lev']:.0f}x | {st['n_trades']} | "
            f"{fmt_r(st['exp_net_r'])} | {fmt_pct(st['ret_net_pct'], True)} | {st['max_dd_net_pct']:.1f}% | {st['calmar_net']:.2f} |"
        )
    lines.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
