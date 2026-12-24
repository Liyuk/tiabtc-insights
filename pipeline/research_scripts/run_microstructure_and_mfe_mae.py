#!/usr/bin/env python3
"""
Mining 1: Trigger Bar Microstructure + Maker Limit Pullback Entry + MFE/MAE Path Diagnostics
          + Video-Free Independent Validation (L0_72h, D4, D6)

Strict constraints:
  - Dynamic REPO_ROOT (no hardcoded paths).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead:
      * Monitoring starts strictly at first complete TF bar with open_time_ms > published_at_ms.
      * vol_ratio uses median volume of prior 20 complete TF bars [i-20 : i].
      * Same-bar SL/TP conflict => SL first.
      * Breakeven activation takes effect starting from the bar AFTER the BE trigger bar.
      * Maker limit fill simulation checks bar AFTER trigger bar; same-bar SL on fill bar => SL.
  - Bybit VIP0 costs: Maker 0.02%, Taker 0.055% + slippage 0.03% (= 0.085%).
  - 8h perpetual funding baseline: 0.01%/8h (long pays, short receives) at UTC 00/08/16.
  - Strict IS (2024-2025) vs OOS (2026) split.
"""
import bisect
import csv
import datetime as dt
import json
import math
import random
import statistics
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MKT_PATH = REPO_ROOT / "market" / "bybit_BTCUSDT_perp_15m.csv"
CLEANED_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_trade_plans_cleaned_v1.jsonl"
MACRO_FINAL_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_video_macro_bias_762_final.jsonl"
ORIG_JSONL = REPO_ROOT / "dataset" / "trade_plans.jsonl"
MAPPED_CSV = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"

OUT_JSON = REPO_ROOT / "reports" / "experiments" / "2026-12-24_microstructure_mfe_mae.json"
OUT_MD = REPO_ROOT / "reports" / "experiments" / "2026-12-24_microstructure_mfe_mae.md"

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001  # 0.01% per 8h (long pays, short receives)
BUF_PCT = 0.003
TP_R = 2.0

START_MS = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
END_MS = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

TFS = ("15m", "1H", "4H")
TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H":  {"trig_bars": 168, "hold_bars": 72,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
    "4H":  {"trig_bars": 42,  "hold_bars": 18,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
}

SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {
    "break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail",
    "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim",
}

N_PERM = 2000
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


def load_and_resample_bybit(path):
    ts15, o15, h15, l15, c15, v15 = [], [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ts15.append(int(row["open_time_ms"]))
            o15.append(float(row["open"]))
            h15.append(float(row["high"]))
            l15.append(float(row["low"]))
            c15.append(float(row["close"]))
            v15.append(float(row["volume"]))

    def resample(step_ms, expected_sub):
        buckets = defaultdict(list)
        for i, t in enumerate(ts15):
            buckets[(t // step_ms) * step_ms].append(i)
        ts, o, h, l, c, v = [], [], [], [], [], []
        for b in sorted(buckets.keys()):
            idxs = buckets[b]
            if len(idxs) < expected_sub:
                continue
            ts.append(b)
            o.append(o15[idxs[0]])
            h.append(max(h15[j] for j in idxs))
            l.append(min(l15[j] for j in idxs))
            c.append(c15[idxs[-1]])
            v.append(sum(v15[j] for j in idxs))
        return {"ts": ts, "o": o, "h": h, "l": l, "c": c, "v": v, "step_ms": step_ms}

    return {
        "15m": {"ts": ts15, "o": o15, "h": h15, "l": l15, "c": c15, "v": v15, "step_ms": 900_000},
        "1H": resample(3_600_000, 4),
        "4H": resample(14_400_000, 16),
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


def load_creator_plans():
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
            if p.get("is_tp_only", False):
                continue
            if retro_map.get(pid, bool(p.get("retrospective", False))):
                continue
            if not p.get("rep_clean", True):
                continue
            d = norm_dir(p.get("direction_clean") or p.get("direction"))
            if d not in ("long", "short"):
                continue
            fam = p.get("family_clean") or p.get("playbook_family") or ""
            if fam not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
                continue
            trig = p.get("trigger") or {}
            ls = p.get("level_selection") or {}
            he = p.get("his_exit") or {}
            lvl = parse_float(trig.get("level"))
            if lvl is None:
                lvl = parse_float(ls.get("price"))
            tk = (trig.get("kind") or "").strip().lower()
            cr = csv_map.get(pid)
            if cr and lvl is None:
                lvl = parse_float(cr.get("trigger_price"))
            if cr and not tk:
                tk = (cr.get("trigger_kind") or "").strip().lower()

            if cr:
                grade = cr["grade"]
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
            pub_ms = parse_iso_ms(p["published_at_utc"])
            plans.append({
                "plan_id": pid,
                "chrono_id": cid,
                "pub_ms": pub_ms,
                "family": fam,
                "direction": d,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": parse_float(he.get("stop_price")),
                "macro_bias": mf.get("macro_bias", "neutral"),
                "bias_source": mf.get("bias_source", "none"),
                "is_l3_grok": (mf.get("bias_source", "none") in ("f8_plan", "grok_patch") and mf.get("macro_bias", "neutral") == d),
            })
    return plans


def compute_bar_features(mkt, i, level, direction, sweep_ext):
    o, h, l, c, v = mkt["o"][i], mkt["h"][i], mkt["l"][i], mkt["c"][i], mkt["v"]
    rng = max(h - l, 1e-9)
    body_ratio = abs(c - o) / rng
    if direction == "long":
        rej_wick = (min(o, c) - l) / rng
        pierce_pct = max(0.0, (level - sweep_ext) / level * 100.0)
    else:
        rej_wick = (h - max(o, c)) / rng
        pierce_pct = max(0.0, (sweep_ext - level) / level * 100.0)

    if i >= 20:
        med_v = statistics.median(v[i - 20:i])
        vol_ratio = (v[i] / med_v) if med_v > 0 else 1.0
    else:
        vol_ratio = None

    return {
        "pierce_pct": pierce_pct,
        "body_ratio": body_ratio,
        "rej_wick_ratio": rej_wick,
        "vol_ratio": vol_ratio,
    }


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
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": l[i], "level": lvl}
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
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_low, "level": lvl}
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
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": h[i], "level": lvl}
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
                    return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": sweep_high, "level": lvl}
                swept = False
                sweep_high = None
        return None

    if tk in BREAK_LONG_KINDS:
        if o[idx0] > lvl * 1.015:
            return None
        for i in range(idx0, end_idx):
            if c[i] > lvl and (i == idx0 or c[i - 1] <= lvl):
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": l[i], "level": lvl}
        return None

    if tk in BREAK_SHORT_KINDS:
        if o[idx0] < lvl * 0.985:
            return None
        for i in range(idx0, end_idx):
            if c[i] < lvl and (i == idx0 or c[i - 1] >= lvl):
                return {"idx": i, "entry": c[i], "is_limit": False, "sweep_ext": h[i], "level": lvl}
        return None

    for i in range(idx0, end_idx):
        if l[i] <= lvl <= h[i]:
            return {"idx": i, "entry": lvl, "is_limit": True, "sweep_ext": l[i] if d == "long" else h[i], "level": lvl}
    return None


def try_maker_fill(mkt, trig_idx, limit_price, direction, max_wait_bars):
    """
    Strictly causal resting Maker limit order placed at the CLOSE of trig_idx.
    For long: requires limit_price < close[trig_idx] (true pullback limit).
    For short: requires limit_price > close[trig_idx] (true pullback limit).
    Checks bars trig_idx+1 .. trig_idx+max_wait_bars.
    Returns (fill_idx, fill_price) or (None, None).
    """
    h, l, c = mkt["h"], mkt["l"], mkt["c"]
    n = len(c)
    if trig_idx >= n - 2:
        return None, None
    tc = c[trig_idx]
    if direction == "long":
        if limit_price >= tc:
            # Already at/below limit at trigger close => cannot place passive pullback limit below market
            return None, None
        end_w = min(n - 1, trig_idx + max_wait_bars)
        for j in range(trig_idx + 1, end_w + 1):
            if l[j] <= limit_price:
                return j, limit_price
    else:
        if limit_price <= tc:
            return None, None
        end_w = min(n - 1, trig_idx + max_wait_bars)
        for j in range(trig_idx + 1, end_w + 1):
            if h[j] >= limit_price:
                return j, limit_price
    return None, None


def settle_trade(mkt, entry_idx, entry, sweep_ext, direction, tf_name,
                 is_limit=False, orig_stop=None, exit_rule="baseline_2R",
                 funding_rate_8h=FUNDING_BASE, record_path=False, trade_id="",
                 same_bar_sl_check=False):
    """
    Settle trade with strict anti-lookahead, same-bar SL-first conflict resolution,
    Bybit VIP0 fees + slippage, and 8h funding rate.

    exit_rule options:
      - "baseline_2R"
      - "early_ts_12h_0.3R"   (if open at 12h and close_r < 0.3, exit at bar close)
      - "early_ts_24h_0.3R"
      - "early_ts_12h_0.0R"
      - "early_ts_24h_0.0R"
      - "be_at_0.75R"         (once MFE >= 0.75R, move SL to entry starting NEXT bar)
      - "be_at_1.0R"          (once MFE >= 1.0R, move SL to entry starting NEXT bar)
      - "combo_be1.0R_ts24h_0.3R"
      - "combo_be0.75R_ts12h_0.3R"
    """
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

    sl = base_stop - entry * BUF_PCT if direction == "long" else base_stop + entry * BUF_PCT
    stop_dist = abs(entry - sl) / entry
    if stop_dist <= 0.001:
        return None

    tp = entry * (1.0 + TP_R * stop_dist) if direction == "long" else entry * (1.0 - TP_R * stop_dist)

    hold_bars = cfg["hold_bars"]
    end_hold = min(n - 1, entry_idx + hold_bars)
    entry_ms = ts[entry_idx]
    ent_cost = MAKER_FEE if is_limit else TAKER_COST

    # Parse exit rule
    be_trigger = None
    ts_hours = None
    ts_min_r = None
    if exit_rule == "be_at_0.75R":
        be_trigger = 0.75
    elif exit_rule == "be_at_1.0R":
        be_trigger = 1.0
    elif exit_rule == "early_ts_12h_0.3R":
        ts_hours, ts_min_r = 12.0, 0.3
    elif exit_rule == "early_ts_24h_0.3R":
        ts_hours, ts_min_r = 24.0, 0.3
    elif exit_rule == "early_ts_12h_0.0R":
        ts_hours, ts_min_r = 12.0, 0.0
    elif exit_rule == "early_ts_24h_0.0R":
        ts_hours, ts_min_r = 24.0, 0.0
    elif exit_rule == "combo_be1.0R_ts24h_0.3R":
        be_trigger, ts_hours, ts_min_r = 1.0, 24.0, 0.3
    elif exit_rule == "combo_be0.75R_ts12h_0.3R":
        be_trigger, ts_hours, ts_min_r = 0.75, 12.0, 0.3

    ts_bars = int(round(ts_hours * 3_600_000 / step)) if ts_hours is not None else None
    cur_sl = sl
    be_armed = False

    # Optional conservative same-bar SL check for limit orders filled intra-bar
    if same_bar_sl_check:
        hit_sl_same = (l[entry_idx] <= cur_sl) if direction == "long" else (h[entry_idx] >= cur_sl)
        if hit_sl_same:
            exit_idx = entry_idx
            exit_ms = ts[exit_idx] + step
            g = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
            net_pct = g - ent_cost - TAKER_COST
            return {
                "trade_id": trade_id, "entry_ms": entry_ms, "exit_ms": exit_ms,
                "period": "OOS" if entry_ms >= OOS_START_MS else "IS",
                "direction": direction, "stop_dist_pct": stop_dist * 100.0,
                "net_r": net_pct / stop_dist, "gross_r": g / stop_dist,
                "reason": "sl_fillbar", "hold_h": step / 3_600_000.0,
                "mfe_r": 0.0, "mae_r": g / stop_dist, "t_mfe_h": 0.0,
                "r_4h": None, "r_12h": None, "r_24h": None,
            }

    b4 = max(1, int(round(4 * 3_600_000 / step)))
    b12 = max(1, int(round(12 * 3_600_000 / step)))
    b24 = max(1, int(round(24 * 3_600_000 / step)))
    mfe_r = 0.0
    mae_r = 0.0
    t_mfe_h = 0.0
    r_4h = r_12h = r_24h = None

    exit_idx = end_hold
    reason = "time"
    gross_pct = 0.0
    exit_cost = TAKER_COST

    for j in range(entry_idx + 1, end_hold + 1):
        hi, lo, cl = h[j], l[j], c[j]
        elapsed_bars = j - entry_idx
        elapsed_h = elapsed_bars * step / 3_600_000.0

        if direction == "long":
            fav_r = (hi - entry) / entry / stop_dist
            adv_r = (lo - entry) / entry / stop_dist
            cur_r = (cl - entry) / entry / stop_dist
            hit_sl = (lo <= cur_sl)
            hit_tp = (hi >= tp)
        else:
            fav_r = (entry - lo) / entry / stop_dist
            adv_r = (entry - hi) / entry / stop_dist
            cur_r = (entry - cl) / entry / stop_dist
            hit_sl = (hi >= cur_sl)
            hit_tp = (lo <= tp)

        if record_path:
            if fav_r > mfe_r:
                mfe_r = fav_r
                t_mfe_h = elapsed_h
            if adv_r < mae_r:
                mae_r = adv_r
            if elapsed_bars == b4:
                r_4h = cur_r
            if elapsed_bars == b12:
                r_12h = cur_r
            if elapsed_bars == b24:
                r_24h = cur_r

        # Same-bar SL/TP conflict => SL first
        if hit_sl:
            exit_idx = j
            gross_pct = ((cur_sl - entry) / entry) if direction == "long" else ((entry - cur_sl) / entry)
            exit_cost = TAKER_COST
            reason = "be" if be_armed else "sl"
            break
        if hit_tp:
            exit_idx = j
            gross_pct = ((tp - entry) / entry) if direction == "long" else ((entry - tp) / entry)
            exit_cost = MAKER_FEE
            reason = "tp"
            break

        # Early time-stop check at bar close
        if ts_bars is not None and elapsed_bars == ts_bars and cur_r < ts_min_r:
            exit_idx = j
            gross_pct = ((cl - entry) / entry) if direction == "long" else ((entry - cl) / entry)
            exit_cost = TAKER_COST
            reason = "early_ts"
            break

        # Arm breakeven starting NEXT bar (strictly causal: intra-bar sequence unknown)
        if be_trigger is not None and not be_armed and fav_r >= be_trigger:
            be_armed = True
            cur_sl = entry
    else:
        cl = c[end_hold]
        gross_pct = ((cl - entry) / entry) if direction == "long" else ((entry - cl) / entry)
        exit_cost = TAKER_COST
        reason = "time"

    exit_ms = ts[exit_idx] + step
    eff_settle = float(count_funding_settlements(entry_ms, exit_ms))
    sign = 1.0 if direction == "long" else -1.0
    funding_pct = sign * eff_settle * funding_rate_8h
    net_pct = gross_pct - ent_cost - exit_cost - funding_pct

    # Clamp MFE at TP if TP hit, MAE at SL if SL hit for clean path summary
    if record_path:
        if reason == "tp":
            mfe_r = min(mfe_r, TP_R)
        if reason == "sl":
            mae_r = max(mae_r, -1.0)

    return {
        "trade_id": trade_id,
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "period": "OOS" if entry_ms >= OOS_START_MS else "IS",
        "direction": direction,
        "stop_dist_pct": stop_dist * 100.0,
        "net_r": net_pct / stop_dist,
        "gross_r": gross_pct / stop_dist,
        "reason": reason,
        "hold_h": (exit_idx - entry_idx) * step / 3_600_000.0,
        "mfe_r": mfe_r if record_path else None,
        "mae_r": mae_r if record_path else None,
        "t_mfe_h": t_mfe_h if record_path else None,
        "r_4h": r_4h if record_path else None,
        "r_12h": r_12h if record_path else None,
        "r_24h": r_24h if record_path else None,
    }


def basic_stats(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0, "avg_sl_pct": 0.0}
    nr = [t["net_r"] for t in trades]
    wins = [x for x in nr if x > 0]
    losses = [x for x in nr if x <= 0]
    pf = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else (99.0 if wins else 0.0)
    return {
        "n": n,
        "wr_pct": round(len(wins) * 100.0 / n, 1),
        "exp_net_r": round(sum(nr) / n, 4),
        "sum_net_r": round(sum(nr), 2),
        "pf": round(pf, 3),
        "avg_sl_pct": round(sum(t["stop_dist_pct"] for t in trades) / n, 3),
    }


def full_stats(trades):
    out = basic_stats(trades)
    out["IS"] = basic_stats([t for t in trades if t["period"] == "IS"])
    out["OOS"] = basic_stats([t for t in trades if t["period"] == "OOS"])
    return out


def perm_test_p(a, b, rng, n_perm=N_PERM):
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
        if abs(mb - ma) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


def compare_vals(va, vb, rng, label_a="win", label_b="loss"):
    va = [x for x in va if x is not None]
    vb = [x for x in vb if x is not None]
    if not va or not vb:
        return {"a": label_a, "b": label_b, "n_a": len(va), "n_b": len(vb), "p_value": None}
    ma, mb = sum(va) / len(va), sum(vb) / len(vb)
    return {
        "a": label_a, "b": label_b,
        "n_a": len(va), "n_b": len(vb),
        "mean_a": round(ma, 4),
        "median_a": round(statistics.median(va), 4),
        "mean_b": round(mb, 4),
        "median_b": round(statistics.median(vb), 4),
        "diff": round(ma - mb, 4),
        "p_value": perm_test_p(va, vb, rng),
    }


def bucket_pierce(pct):
    if pct < 0.5:
        return "0-0.5%"
    if pct <= 1.5:
        return "0.5-1.5%"
    return ">1.5%"


def bucket_ratio(r):
    if r < 0.3:
        return "<0.3"
    if r < 0.6:
        return "0.3-0.6"
    return ">=0.6"


def bucket_wick(r):
    if r < 0.3:
        return "<0.3"
    if r < 0.5:
        return "0.3-0.5"
    return ">=0.5"


def bucket_vol(vr):
    if vr is None:
        return "unknown"
    if vr < 1.0:
        return "<1.0x"
    if vr < 1.5:
        return "1.0-1.5x"
    if vr < 2.5:
        return "1.5-2.5x"
    return ">=2.5x"


# ─────────────────────────────────────────────────────────────
# Video-Free Signal Collectors (L0_72h, D4, D6)
# ─────────────────────────────────────────────────────────────
def collect_l0_signals(mkt, tf_name, lb_hours=72):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    lb_bars = max(1, int(round(lb_hours * 3_600_000 / step)))
    n = len(ts)
    cooldown = max(1, cfg["hold_bars"] // 4)
    sigs = []
    for direction in ("long", "short"):
        last_entry = -999999
        for i in range(lb_bars, n - 2):
            t = ts[i]
            if t < START_MS or t > END_MS:
                continue
            if i <= last_entry + cooldown:
                continue
            if direction == "long":
                lvl = min(l[i - lb_bars:i])
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                    feat = compute_bar_features(mkt, i, lvl, "long", l[i])
                    sigs.append({"idx": i, "level": lvl, "sweep_ext": l[i], "direction": "long", "feat": feat, "id": f"L0_{tf_name}_L_{i}"})
                    last_entry = i
            else:
                lvl = max(h[i - lb_bars:i])
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                    feat = compute_bar_features(mkt, i, lvl, "short", h[i])
                    sigs.append({"idx": i, "level": lvl, "sweep_ext": h[i], "direction": "short", "feat": feat, "id": f"L0_{tf_name}_S_{i}"})
                    last_entry = i
    return sigs


def collect_algo_signals(mkt, tf_name, mode, swings_tf):
    """Exact replica of D4 / D6 signal generation from run_final_wrapup_suite.py."""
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
    use_d6 = (mode == "D6")
    use_d4 = (mode == "D4")
    lb_cluster = lb_30d if use_d6 else lb_14d
    start_i = max(lb_30d, lb_cluster + k + 1)

    sigs = []
    for direction in ("long", "short"):
        is_low = (direction == "long")
        s_idx = lo_i if is_low else hi_i
        s_val = lo_v if is_low else hi_v
        active_levels = []
        last_entry = -999999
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
                                    b_pct = ((max(h[bi + 1:w_end]) - bv) if is_low else (bv - min(l[bi + 1:w_end]))) / bv * 100.0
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
                    below = [lvl for lvl, _ in clusters if cur * 0.90 <= lvl <= cur * 1.005]
                    below.sort(reverse=True)
                    active_levels = below[:3]
                else:
                    above = [lvl for lvl, _ in clusters if cur * 0.995 <= lvl <= cur * 1.10]
                    above.sort()
                    active_levels = above[:3]

            if not active_levels or i <= last_entry + cooldown:
                continue

            if use_d4:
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

            for lvl in active_levels:
                if is_low:
                    if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                        feat = compute_bar_features(mkt, i, lvl, "long", l[i])
                        sigs.append({"idx": i, "level": lvl, "sweep_ext": l[i], "direction": "long", "feat": feat, "id": f"{mode}_{tf_name}_L_{i}"})
                        last_entry = i
                        break
                else:
                    if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                        feat = compute_bar_features(mkt, i, lvl, "short", h[i])
                        sigs.append({"idx": i, "level": lvl, "sweep_ext": h[i], "direction": "short", "feat": feat, "id": f"{mode}_{tf_name}_S_{i}"})
                        last_entry = i
                        break
    return sigs


def eval_creator_tf(tf, mkt, plans, rng):
    # Collect triggered creator signals
    signals = []
    for p in plans:
        trig = find_trigger(p, mkt, tf)
        if trig is None:
            continue
        i = trig["idx"]
        feat = compute_bar_features(mkt, i, trig["level"], p["direction"], trig["sweep_ext"])
        signals.append({
            "plan": p,
            "trig": trig,
            "feat": feat,
        })

    def settle_list(sig_list, exit_rule="baseline_2R", record_path=False):
        trs = []
        for s in sig_list:
            p, trig = s["plan"], s["trig"]
            tr = settle_trade(
                mkt, trig["idx"], trig["entry"], trig["sweep_ext"], p["direction"], tf,
                is_limit=trig["is_limit"], orig_stop=p["orig_stop"],
                exit_rule=exit_rule, record_path=record_path, trade_id=p["plan_id"],
            )
            if tr:
                tr["family"] = p["family"]
                tr["is_l3_grok"] = p["is_l3_grok"]
                tr["feat"] = s["feat"]
                tr["level"] = trig["level"]
                tr["sweep_ext"] = trig["sweep_ext"]
                tr["trig_idx"] = trig["idx"]
                tr["orig_stop"] = p["orig_stop"]
                trs.append(tr)
        return trs

    base_trs = settle_list(signals, exit_rule="baseline_2R", record_path=True)

    def cohorts(trs):
        return {
            "F1": [t for t in trs if t["family"] == "F1_sweep_reclaim_long"],
            "F4": [t for t in trs if t["family"] == "F4_resistance_short"],
            "L3_grok_enriched": [t for t in trs if t["is_l3_grok"]],
        }

    # ── Module 1: Microstructure Anatomy ──
    micro = {}
    for cname, ctr in cohorts(base_trs).items():
        wins = [t for t in ctr if t["net_r"] > 0]
        losses = [t for t in ctr if t["net_r"] <= 0]
        wl = {
            "pierce_pct": compare_vals([t["feat"]["pierce_pct"] for t in wins], [t["feat"]["pierce_pct"] for t in losses], rng),
            "body_ratio": compare_vals([t["feat"]["body_ratio"] for t in wins], [t["feat"]["body_ratio"] for t in losses], rng),
            "rej_wick_ratio": compare_vals([t["feat"]["rej_wick_ratio"] for t in wins], [t["feat"]["rej_wick_ratio"] for t in losses], rng),
            "vol_ratio": compare_vals([t["feat"]["vol_ratio"] for t in wins], [t["feat"]["vol_ratio"] for t in losses], rng),
        }
        buckets = {
            "pierce": {b: full_stats([t for t in ctr if bucket_pierce(t["feat"]["pierce_pct"]) == b]) for b in ("0-0.5%", "0.5-1.5%", ">1.5%")},
            "body_ratio": {b: full_stats([t for t in ctr if bucket_ratio(t["feat"]["body_ratio"]) == b]) for b in ("<0.3", "0.3-0.6", ">=0.6")},
            "rej_wick": {b: full_stats([t for t in ctr if bucket_wick(t["feat"]["rej_wick_ratio"]) == b]) for b in ("<0.3", "0.3-0.5", ">=0.5")},
            "vol_ratio": {b: full_stats([t for t in ctr if bucket_vol(t["feat"]["vol_ratio"]) == b]) for b in ("<1.0x", "1.0-1.5x", "1.5-2.5x", ">=2.5x")},
        }
        tests = {
            "pierce_<=1.5_vs_>1.5": compare_vals(
                [t["net_r"] for t in ctr if t["feat"]["pierce_pct"] <= 1.5],
                [t["net_r"] for t in ctr if t["feat"]["pierce_pct"] > 1.5],
                rng, "<=1.5%", ">1.5%"
            ),
            "vol_>=1.5_vs_<1.5": compare_vals(
                [t["net_r"] for t in ctr if t["feat"]["vol_ratio"] is not None and t["feat"]["vol_ratio"] >= 1.5],
                [t["net_r"] for t in ctr if t["feat"]["vol_ratio"] is not None and t["feat"]["vol_ratio"] < 1.5],
                rng, ">=1.5x", "<1.5x"
            ),
            "wick_>=0.5_vs_<0.5": compare_vals(
                [t["net_r"] for t in ctr if t["feat"]["rej_wick_ratio"] >= 0.5],
                [t["net_r"] for t in ctr if t["feat"]["rej_wick_ratio"] < 0.5],
                rng, ">=0.5", "<0.5"
            ),
        }
        micro[cname] = {"n": len(ctr), "win_vs_loss": wl, "buckets": buckets, "tests": tests}

    # ── Module 2: Market Chase vs Maker Limit Pullback Entry ──
    entry_modes = [
        ("market_chase", "market", 0),
        ("maker_lvl_1b", "level", 1),
        ("maker_lvl_2b", "level", 2),
        ("maker_lvl_3b", "level", 3),
        ("maker_lvl_4b", "level", 4),
        ("maker_mid_1b", "mid", 1),
        ("maker_mid_2b", "mid", 2),
        ("maker_mid_3b", "mid", 3),
        ("maker_mid_4b", "mid", 4),
    ]
    entry_res = {}
    for cname, filter_fn in [
        ("F1", lambda s: s["plan"]["family"] == "F1_sweep_reclaim_long"),
        ("F4", lambda s: s["plan"]["family"] == "F4_resistance_short"),
        ("L3_grok_enriched", lambda s: s["plan"]["is_l3_grok"]),
    ]:
        csigs = [s for s in signals if filter_fn(s)]
        n_sig = len(csigs)
        mode_out = {}
        chase_trs = None
        for mname, mtype, wait_b in entry_modes:
            trs = []
            for s in csigs:
                p, trig = s["plan"], s["trig"]
                if mtype == "market":
                    tr = settle_trade(
                        mkt, trig["idx"], trig["entry"], trig["sweep_ext"], p["direction"], tf,
                        is_limit=trig["is_limit"], orig_stop=p["orig_stop"], trade_id=p["plan_id"],
                    )
                else:
                    i = trig["idx"]
                    lim_p = trig["level"] if mtype == "level" else (mkt["h"][i] + mkt["l"][i]) * 0.5
                    fi, fp = try_maker_fill(mkt, i, lim_p, p["direction"], wait_b)
                    if fi is None:
                        continue
                    tr = settle_trade(
                        mkt, fi, fp, trig["sweep_ext"], p["direction"], tf,
                        is_limit=True, orig_stop=p["orig_stop"],
                        same_bar_sl_check=True, trade_id=p["plan_id"],
                    )
                if tr:
                    trs.append(tr)
            if mname == "market_chase":
                chase_trs = trs
            st = full_stats(trs)
            st["n_signals"] = n_sig
            st["fill_rate_pct"] = round(len(trs) * 100.0 / n_sig, 1) if n_sig else 0.0
            st["exp_per_signal_r"] = round(sum(t["net_r"] for t in trs) / n_sig, 4) if n_sig else 0.0
            if mname != "market_chase" and chase_trs:
                st["p_vs_chase"] = perm_test_p([t["net_r"] for t in trs], [t["net_r"] for t in chase_trs], rng)
            else:
                st["p_vs_chase"] = None
            mode_out[mname] = st
        entry_res[cname] = mode_out

    # ── Module 3: MFE / MAE Path Diagnostics & Early Exit ──
    mfe_mae = {}
    for cname, ctr in cohorts(base_trs).items():
        wins = [t for t in ctr if t["net_r"] > 0]
        losses = [t for t in ctr if t["net_r"] <= 0]
        mfe_mae[cname] = {
            "n": len(ctr),
            "n_win": len(wins),
            "n_loss": len(losses),
            "mfe_r": compare_vals([t["mfe_r"] for t in wins], [t["mfe_r"] for t in losses], rng),
            "mae_r": compare_vals([t["mae_r"] for t in wins], [t["mae_r"] for t in losses], rng),
            "t_mfe_h": compare_vals([t["t_mfe_h"] for t in wins], [t["t_mfe_h"] for t in losses], rng),
            "hold_h": compare_vals([t["hold_h"] for t in wins], [t["hold_h"] for t in losses], rng),
            "r_4h": compare_vals([t["r_4h"] for t in wins], [t["r_4h"] for t in losses], rng),
            "r_12h": compare_vals([t["r_12h"] for t in wins], [t["r_12h"] for t in losses], rng),
            "r_24h": compare_vals([t["r_24h"] for t in wins], [t["r_24h"] for t in losses], rng),
            "loss_reached_0.5R_pct": round(sum(1 for t in losses if t["mfe_r"] >= 0.5) * 100.0 / len(losses), 1) if losses else 0.0,
            "loss_reached_0.75R_pct": round(sum(1 for t in losses if t["mfe_r"] >= 0.75) * 100.0 / len(losses), 1) if losses else 0.0,
            "loss_reached_1.0R_pct": round(sum(1 for t in losses if t["mfe_r"] >= 1.0) * 100.0 / len(losses), 1) if losses else 0.0,
        }

    exit_rules = [
        "baseline_2R",
        "early_ts_12h_0.3R",
        "early_ts_24h_0.3R",
        "early_ts_12h_0.0R",
        "early_ts_24h_0.0R",
        "be_at_0.75R",
        "be_at_1.0R",
        "combo_be1.0R_ts24h_0.3R",
        "combo_be0.75R_ts12h_0.3R",
    ]
    exit_cmp = {"F1": {}, "F4": {}, "L3_grok_enriched": {}}
    base_by_c = cohorts(base_trs)
    for er in exit_rules:
        trs = base_trs if er == "baseline_2R" else settle_list(signals, exit_rule=er, record_path=False)
        for cname, ctr in cohorts(trs).items():
            st = full_stats(ctr)
            b_st = full_stats(base_by_c[cname])
            st["d_full_r"] = round(st["exp_net_r"] - b_st["exp_net_r"], 4) if ctr else 0.0
            st["d_IS_r"] = round(st["IS"]["exp_net_r"] - b_st["IS"]["exp_net_r"], 4) if st["IS"]["n"] else 0.0
            st["d_OOS_r"] = round(st["OOS"]["exp_net_r"] - b_st["OOS"]["exp_net_r"], 4) if st["OOS"]["n"] else 0.0
            st["p_vs_base"] = perm_test_p([t["net_r"] for t in ctr], [t["net_r"] for t in base_by_c[cname]], rng) if er != "baseline_2R" else None
            exit_cmp[cname][er] = st

    return {
        "microstructure": micro,
        "entry_execution": entry_res,
        "mfe_mae": mfe_mae,
        "early_exit_comparison": exit_cmp,
    }


def eval_video_free_tf(tf, mkt, swings_tf, rng):
    strats = {
        "L0_72h": collect_l0_signals(mkt, tf, lb_hours=72),
        "D4": collect_algo_signals(mkt, tf, "D4", swings_tf),
        "D6": collect_algo_signals(mkt, tf, "D6", swings_tf),
    }

    configs = [
        ("baseline_chase_2R",             "market", 0, None,                              "baseline_2R"),
        ("maker_lvl_2b",                  "level",  2, None,                              "baseline_2R"),
        ("maker_lvl_4b",                  "level",  4, None,                              "baseline_2R"),
        ("maker_mid_4b",                  "mid",    4, None,                              "baseline_2R"),
        ("filter_pierce<=1.5%",           "market", 0, lambda f: f["pierce_pct"] <= 1.5,  "baseline_2R"),
        ("filter_vol>=1.5x",              "market", 0, lambda f: f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "baseline_2R"),
        ("filter_wick>=0.4",              "market", 0, lambda f: f["rej_wick_ratio"] >= 0.4, "baseline_2R"),
        ("early_ts_12h_0.3R",             "market", 0, None,                              "early_ts_12h_0.3R"),
        ("early_ts_24h_0.3R",             "market", 0, None,                              "early_ts_24h_0.3R"),
        ("be_at_0.75R",                   "market", 0, None,                              "be_at_0.75R"),
        ("be_at_1.0R",                    "market", 0, None,                              "be_at_1.0R"),
        ("combo_mkr4_p1.5",               "level",  4, lambda f: f["pierce_pct"] <= 1.5,  "baseline_2R"),
        ("combo_mkr4_p1.5_v1.5",          "level",  4, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "baseline_2R"),
        ("combo_mkr4_p1.5_v1.5_ts24",     "level",  4, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "early_ts_24h_0.3R"),
        ("combo_mkr4_p1.5_v1.5_be1.0R",   "level",  4, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "be_at_1.0R"),
        ("combo_mkrmid4_p1.5_v1.5",       "mid",    4, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "baseline_2R"),
        ("combo_mkr4_be1.0R",             "level",  4, None,                              "be_at_1.0R"),
        ("combo_mkr4_ts24h_0.3R",         "level",  4, None,                              "early_ts_24h_0.3R"),
        ("combo_chase_p1.5_v1.5_ts24",    "market", 0, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "early_ts_24h_0.3R"),
        ("combo_chase_p1.5_v1.5_be1.0R",  "market", 0, lambda f: f["pierce_pct"] <= 1.5 and f["vol_ratio"] is not None and f["vol_ratio"] >= 1.5, "be_at_1.0R"),
    ]

    out = {}
    for sname, sigs in strats.items():
        s_res = {}
        base_trs = None
        for cname, mtype, wait_b, filt_fn, exit_rule in configs:
            cand_sigs = [s for s in sigs if (filt_fn is None or filt_fn(s["feat"]))]
            trs = []
            for s in cand_sigs:
                if mtype == "market":
                    tr = settle_trade(
                        mkt, s["idx"], mkt["c"][s["idx"]], s["sweep_ext"], s["direction"], tf,
                        is_limit=False, exit_rule=exit_rule, trade_id=s["id"],
                    )
                else:
                    i = s["idx"]
                    lim_p = s["level"] if mtype == "level" else (mkt["h"][i] + mkt["l"][i]) * 0.5
                    fi, fp = try_maker_fill(mkt, i, lim_p, s["direction"], wait_b)
                    if fi is None:
                        continue
                    tr = settle_trade(
                        mkt, fi, fp, s["sweep_ext"], s["direction"], tf,
                        is_limit=True, exit_rule=exit_rule, same_bar_sl_check=True, trade_id=s["id"],
                    )
                if tr:
                    trs.append(tr)
            if cname == "baseline_chase_2R":
                base_trs = trs
            st = full_stats(trs)
            st["n_signals"] = len(cand_sigs)
            st["fill_rate_pct"] = round(len(trs) * 100.0 / len(cand_sigs), 1) if cand_sigs else 0.0
            if cname != "baseline_chase_2R" and base_trs:
                st["d_full_r"] = round(st["exp_net_r"] - full_stats(base_trs)["exp_net_r"], 4)
                st["p_vs_base"] = perm_test_p([t["net_r"] for t in trs], [t["net_r"] for t in base_trs], rng)
            else:
                st["d_full_r"] = 0.0
                st["p_vs_base"] = None
            s_res[cname] = st
        out[sname] = s_res
    return out


def fmt_st(d):
    if not d or d["n"] == 0:
        return "0 / - / -"
    return f"{d['n']} / {d['wr_pct']:.1f}% / {d['exp_net_r']:+.3f}R"


def fmt_p(p):
    if p is None:
        return "-"
    star = " **" if p < 0.05 else (" *" if p < 0.10 else "")
    return f"{p:.4f}{star}"


def write_md(payload):
    lines = [
        "# 挖掘 1：微观入场形态 + Maker 回踩挂单优化 + MFE/MAE 路径与脱离视频双轨验证报告",
        "",
        f"> 生成时间：`{payload['generated_at_utc']}` | 数据：`market/bybit_BTCUSDT_perp_15m.csv` + `2026-12-24_trade_plans_cleaned_v1.jsonl` + `2026-12-24_video_macro_bias_762_final.jsonl`",
        "> 成本口径：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%` = `0.085%`）+ 8h 永续资金费率基准 `0.01%/8h`（多付空收）；严格因果防未来函数、同柱 SL/TP 冲突按先止损结算、**零外源指标**。",
        "> 区间划分：**IS = `2024–2025`** | **OOS = `2026`**；双侧置换检验 `n_perm=2000`（`**` 表示 `p<0.05`，`*` 表示 `p<0.10`），随机种子 `42`。",
        "> 家族说明：下文每次提及均带中文含义——`F1（跌破收回做多）`、`F4（阻力受阻做空）`、`F8（宏观偏向与不做过滤）`。",
        "",
        "---",
        "",
        "## 1. 触发 K 线微观质量解剖（盈利 vs 亏损）",
        "",
        "针对 `15m / 1H / 4H` 上的 `F1（跌破收回做多）`、`F4（阻力受阻做空）` 与 `L3_grok_enriched`（`F1（跌破收回做多）` + `F4（阻力受阻做空）` 叠加 `F8（宏观偏向与不做过滤）` 终版），统计刺穿深度、实体占比、收回方向影线占比（`F1（跌破收回做多）` 看下影线、`F4（阻力受阻做空）` 看上影线）以及相对前 20 根完整 K 线中位成交量的 `vol_ratio`。",
        "",
    ]

    for tf in TFS:
        lines.append(f"### 1.{TFS.index(tf)+1} `{tf}` 周期：盈利 vs 亏损微观特征对比")
        lines.append("")
        lines.append("| 样本集 | 指标 | 盈利均值 (中位) | 亏损均值 (中位) | 差值 (赢-亏) | p-value |")
        lines.append("|---|---|---:|---:|---:|---:|")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`"),
        ]:
            wl = payload["creator"][tf]["microstructure"][cname]["win_vs_loss"]
            for mk, ml in [
                ("pierce_pct", "刺穿深度%"),
                ("body_ratio", "实体占比"),
                ("rej_wick_ratio", "收回方向影线占比"),
                ("vol_ratio", "成交量倍数 vol_ratio"),
            ]:
                d = wl[mk]
                if d.get("p_value") is None:
                    lines.append(f"| {clabel} | {ml} | - | - | - | - |")
                else:
                    lines.append(f"| {clabel} | {ml} | {d['mean_a']:.3f} ({d['median_a']:.3f}) | {d['mean_b']:.3f} ({d['median_b']:.3f}) | {d['diff']:+.3f} | {fmt_p(d['p_value'])} |")
        lines.append("")

        # Bucket summary table for L3_grok_enriched & F1/F4
        lines.append(f"#### `{tf}` 关键微观分桶净期望（`n / 胜率 / 净E[R]`）")
        lines.append("")
        lines.append("| 样本集 | 维度 | 分桶 | Full (2024–2026) | IS (2024–2025) | OOS (2026) |")
        lines.append("|---|---|---|---|---|---|")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`"),
        ]:
            bs = payload["creator"][tf]["microstructure"][cname]["buckets"]
            for dim, bkeys in [
                ("pierce", ("0-0.5%", "0.5-1.5%", ">1.5%")),
                ("rej_wick", ("<0.3", "0.3-0.5", ">=0.5")),
                ("vol_ratio", ("<1.0x", "1.0-1.5x", "1.5-2.5x", ">=2.5x")),
            ]:
                for bk in bkeys:
                    st = bs[dim][bk]
                    lines.append(f"| {clabel} | {dim} | `{bk}` | {fmt_st(st)} | {fmt_st(st['IS'])} | {fmt_st(st['OOS'])} |")
        lines.append("")

    # Section 2: Market Chase vs Maker Limit Pullback Entry
    lines.extend([
        "---",
        "",
        "## 2. 市价追单 vs Maker 限价回踩挂单对比",
        "",
        "对比收回确认后：(a) 市价追单（Taker `0.055%+0.03%`）；(b) 随后 `1~4` 根 K 线内挂 Maker 限价单（`0.02%`）回踩触发位 `L`；(c) 挂 Maker 限价单回踩收回柱 50% 中点 `(H+L)/2`。",
        "> 注：仅在确认柱收盘价高于限价（做多）或低于限价（做空）时才视为有效被动回踩挂单；成交当根若同时打到止损则保守按先止损结算。",
        "",
    ])
    for tf in TFS:
        lines.append(f"### 2.{TFS.index(tf)+1} `{tf}` 周期执行方式对比")
        lines.append("")
        lines.append("| 样本集 | 执行方式 | 成交数/信号数 | 成交率 | 均止损距 | 胜率 | 净E[R] (成交单) | 净E[R] (每信号) | IS 净E[R] | OOS 净E[R] | p vs 追单 |")
        lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`"),
        ]:
            md = payload["creator"][tf]["entry_execution"][cname]
            for mname, st in md.items():
                if mname not in ("market_chase", "maker_lvl_1b", "maker_lvl_2b", "maker_lvl_4b", "maker_mid_1b", "maker_mid_2b", "maker_mid_4b"):
                    continue
                lines.append(
                    f"| {clabel} | `{mname}` | {st['n']}/{st['n_signals']} | {st['fill_rate_pct']:.1f}% | "
                    f"{st['avg_sl_pct']:.2f}% | {st['wr_pct']:.1f}% | {st['exp_net_r']:+.3f}R | {st['exp_per_signal_r']:+.3f}R | "
                    f"{fmt_st(st['IS'])} | {fmt_st(st['OOS'])} | {fmt_p(st['p_vs_chase'])} |"
                )
        lines.append("")

    # Section 3: MFE / MAE Diagnostics & Early Exit Optimization
    lines.extend([
        "---",
        "",
        "## 3. MFE / MAE 路径体检与早段离场优化",
        "",
    ])
    for tf in TFS:
        lines.append(f"### 3.{TFS.index(tf)+1} `{tf}` 周期：盈利单 vs 亏损单路径统计")
        lines.append("")
        lines.append("| 样本集 | 指标 | 盈利均值 (中位) | 亏损均值 (中位) | 差值 (赢-亏) | p-value | 亏损单曾达0.5/0.75/1.0R |")
        lines.append("|---|---|---:|---:|---:|---:|---:|")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`"),
        ]:
            mm = payload["creator"][tf]["mfe_mae"][cname]
            extra = f"{mm['loss_reached_0.5R_pct']:.1f}% / {mm['loss_reached_0.75R_pct']:.1f}% / {mm['loss_reached_1.0R_pct']:.1f}%"
            for mk, ml in [
                ("mfe_r", "最大浮盈 MFE (R)"),
                ("mae_r", "最大浮亏 MAE (R)"),
                ("t_mfe_h", "MFE 达峰耗时 (h)"),
                ("r_4h", "入场 4h 浮盈 (R)"),
                ("r_12h", "入场 12h 浮盈 (R)"),
                ("r_24h", "入场 24h 浮盈 (R)"),
            ]:
                d = mm[mk]
                ex_col = extra if mk == "mfe_r" else "-"
                if d.get("p_value") is None:
                    lines.append(f"| {clabel} | {ml} | - | - | - | - | {ex_col} |")
                else:
                    lines.append(f"| {clabel} | {ml} | {d['mean_a']:+.3f} ({d['median_a']:+.3f}) | {d['mean_b']:+.3f} ({d['median_b']:+.3f}) | {d['diff']:+.3f} | {fmt_p(d['p_value'])} | {ex_col} |")
        lines.append("")

        lines.append(f"#### `{tf}` 早段离场 / 移保本实测（`n / 胜率 / 净E[R]`）")
        lines.append("")
        lines.append("| 样本集 | 出场规则 | Full | IS (2024–2025) | OOS (2026) | ΔFull | ΔIS | ΔOOS | p vs 基准 |")
        lines.append("|---|---|---|---|---|---:|---:|---:|---:|")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`"),
        ]:
            ec = payload["creator"][tf]["early_exit_comparison"][cname]
            for er, st in ec.items():
                lines.append(
                    f"| {clabel} | `{er}` | {fmt_st(st)} | {fmt_st(st['IS'])} | {fmt_st(st['OOS'])} | "
                    f"{st['d_full_r']:+.3f}R | {st['d_IS_r']:+.3f}R | {st['d_OOS_r']:+.3f}R | {fmt_p(st['p_vs_base'])} |"
                )
        lines.append("")

    # Section 4: Video-Free Independent Backtest (North Star)
    lines.extend([
        "---",
        "",
        "## 4. 脱离视频独立回测（核心北极星：`L0_72h` / `D4` / `D6`）",
        "",
        "完全不使用任何视频信息、博主点位或 `F8（宏观偏向与不做过滤）`，将微观入场过滤、Maker 回踩挂单与早段离场/保本规则直接叠加到纯客观策略上，检验 **IS（2024–2025）** 与 **OOS（2026）** 能否实现正期望。",
        "",
    ])
    for tf in TFS:
        lines.append(f"### 4.{TFS.index(tf)+1} `{tf}` 周期：纯客观策略叠加微观规则")
        lines.append("")
        for sname in ("L0_72h", "D4", "D6"):
            lines.append(f"#### `{tf}` · `{sname}`")
            lines.append("")
            lines.append("| 规则配置 | 成交率 | Full (`n/胜率/E[R]`) | IS (`2024–2025`) | OOS (`2026`) | PF | ΔFull | p vs 基准 |")
            lines.append("|---|---:|---|---|---|---:|---:|---:|")
            sr = payload["video_free"][tf][sname]
            for cname, st in sr.items():
                lines.append(
                    f"| `{cname}` | {st['fill_rate_pct']:.1f}% | {fmt_st(st)} | {fmt_st(st['IS'])} | {fmt_st(st['OOS'])} | "
                    f"{st['pf']:.2f} | {st['d_full_r']:+.3f}R | {fmt_p(st['p_vs_base'])} |"
                )
            lines.append("")

    OUT_MD.write_text("\n".join(lines), encoding="utf-8")


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perp 15m and resampling (15m / 1H / 4H)...")
    mkts = load_and_resample_bybit(MKT_PATH)
    for tf in TFS:
        print(f"  {tf:3s}: {len(mkts[tf]['ts']):6d} complete bars")

    print("Precomputing swing points...")
    swings = {tf: precompute_swings(mkts[tf]["h"], mkts[tf]["l"], TF_DEFAULTS[tf]["k"]) for tf in TFS}

    print("Loading creator plans (F1/F4 A/B1/B2, non-retro, rep_clean)...")
    plans = load_creator_plans()
    print(f"  Loaded {len(plans)} F1/F4 plans (L3_grok_enriched candidates: {sum(1 for p in plans if p['is_l3_grok'])})")

    creator_res = {}
    vf_res = {}
    for tf in TFS:
        print(f"\n--- Running Creator Microstructure / Maker / MFE-MAE on {tf} ---")
        creator_res[tf] = eval_creator_tf(tf, mkts[tf], plans, rng)
        l3_chase = creator_res[tf]["entry_execution"]["L3_grok_enriched"]["market_chase"]
        l3_m4 = creator_res[tf]["entry_execution"]["L3_grok_enriched"]["maker_lvl_4b"]
        l3_mid4 = creator_res[tf]["entry_execution"]["L3_grok_enriched"]["maker_mid_4b"]
        print(f"  L3 chase : n={l3_chase['n']} WR={l3_chase['wr_pct']}% E={l3_chase['exp_net_r']:+.3f}R (IS {l3_chase['IS']['exp_net_r']:+.3f} / OOS {l3_chase['OOS']['exp_net_r']:+.3f})")
        print(f"  L3 mkrL4 : n={l3_m4['n']} ({l3_m4['fill_rate_pct']}%) WR={l3_m4['wr_pct']}% E={l3_m4['exp_net_r']:+.3f}R (IS {l3_m4['IS']['exp_net_r']:+.3f} / OOS {l3_m4['OOS']['exp_net_r']:+.3f}) p={l3_m4['p_vs_chase']}")
        print(f"  L3 mkrM4 : n={l3_mid4['n']} ({l3_mid4['fill_rate_pct']}%) WR={l3_mid4['wr_pct']}% E={l3_mid4['exp_net_r']:+.3f}R (IS {l3_mid4['IS']['exp_net_r']:+.3f} / OOS {l3_mid4['OOS']['exp_net_r']:+.3f}) p={l3_mid4['p_vs_chase']}")

        print(f"--- Running Video-Free (L0_72h / D4 / D6) on {tf} ---")
        vf_res[tf] = eval_video_free_tf(tf, mkts[tf], swings[tf], rng)
        for sn in ("L0_72h", "D4", "D6"):
            b = vf_res[tf][sn]["baseline_chase_2R"]
            m4 = vf_res[tf][sn]["maker_lvl_4b"]
            best_c = max(vf_res[tf][sn].items(), key=lambda kv: kv[1]["exp_net_r"] if kv[1]["n"] >= 30 else -99)
            print(
                f"  {sn:6s} | base={b['exp_net_r']:+.3f}R(n={b['n']},IS {b['IS']['exp_net_r']:+.3f}/OOS {b['OOS']['exp_net_r']:+.3f}) "
                f"| mkr4={m4['exp_net_r']:+.3f}R(n={m4['n']}) "
                f"| best(n>=30)={best_c[0]}:{best_c[1]['exp_net_r']:+.3f}R(n={best_c[1]['n']},IS {best_c[1]['IS']['exp_net_r']:+.3f}/OOS {best_c[1]['OOS']['exp_net_r']:+.3f})"
            )

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "params": {
            "maker_fee": MAKER_FEE,
            "taker_fee": TAKER_FEE,
            "slippage": SLIP_PCT,
            "funding_8h_base": FUNDING_BASE,
            "stop_buffer_pct": BUF_PCT,
            "tp_r": TP_R,
            "n_perm": N_PERM,
            "seed": SEED,
            "is_period": "2024-2025",
            "oos_period": "2026",
        },
        "creator": creator_res,
        "video_free": vf_res,
    }

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_md(payload)
    print(f"\nSaved JSON: {OUT_JSON}")
    print(f"Saved MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
