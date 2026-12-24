#!/usr/bin/env python3
"""
Deep Engine Alpha Mining — Hidden Operational Rules for Strategy Engine:
  1. Plan TTL Decay (publish-to-trigger latency: 0-12h, 12-24h, 24-48h, 48-96h, 96-168h, 168h+)
  2. Distance-to-Spot Sweet Spot (|trigger_price - publish_spot| / publish_spot: 0-1%, 1-2%, 2-4%, 4-7%, >7%)
  3. Cross-Day Repeat-Mention Dynamics (strictly causal prior-7d distinct videos mentioning level within ±0.5%)
  4. Day-of-Week & Pre-Publish 72h Volatility Compression Regime (<4%, 4-8%, >8%)
  5. Incremental Backtest Validation (IS 2024-2025 vs OOS 2026 anti-overfitting check on L3_grok_enriched & Mode C)

Strict constraints:
  - Dynamic REPO_ROOT (no hardcoded absolute paths).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead: trigger monitoring starts strictly at first complete TF bar
    with open_time_ms > published_at_ms; same-bar SL/TP conflict => SL first.
  - Bybit VIP0: Maker 0.02%, Taker 0.055% + slippage 0.03%.
  - 8h perpetual funding rate baseline: 0.01%/8h (long pays, short receives) at UTC 00/08/16.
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

OUT_JSON = REPO_ROOT / "reports" / "experiments" / "2026-12-24_deep_engine_alpha_mining.json"
OUT_MD = REPO_ROOT / "reports" / "experiments" / "2026-12-24_deep_engine_alpha_mining.md"

MAKER_FEE = 0.0002
TAKER_FEE = 0.00055
SLIP_PCT = 0.0003
TAKER_COST = TAKER_FEE + SLIP_PCT
FUNDING_STEP_MS = 8 * 3600 * 1000
FUNDING_BASE = 0.0001  # 0.01% per 8h (long pays, short receives)
BUF_PCT = 0.003
TP_R = 2.0

OOS_START_MS = int(dt.datetime(2026, 1, 1, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)

TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "trig_bars_ext": 1344, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H":  {"trig_bars": 168, "trig_bars_ext": 336,  "hold_bars": 72,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
}
TFS = ("15m", "1H")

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


def compute_pre_vol_72h_pct(mkt_1h, pub_ms):
    """Strictly causal 72h amplitude (%) using complete 1H bars ending <= pub_ms."""
    ts, h, l, step = mkt_1h["ts"], mkt_1h["h"], mkt_1h["l"], mkt_1h["step_ms"]
    end_idx = bisect.bisect_right(ts, pub_ms - step)
    if end_idx < 72:
        return None
    hi = max(h[end_idx - 72:end_idx])
    lo = min(l[end_idx - 72:end_idx])
    if lo <= 0:
        return None
    return (hi - lo) / lo * 100.0


def load_plans_and_mention_history():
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

    # Build strictly causal mention index from ALL non-retro, non-tp-only plans with a numeric level
    all_mentions = []  # (pub_ms, chrono_id, direction, level, family)
    ab_plans = []
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            pid = p["plan_id"]
            cid = p["chrono_id"]
            if p.get("is_tp_only", False):
                continue
            if retro_map.get(pid, bool(p.get("retrospective", False))):
                continue

            pub_ms = parse_iso_ms(p["published_at_utc"])
            fam = p.get("family_clean") or p.get("playbook_family") or ""
            d = norm_dir(p.get("direction_clean") or p.get("direction"))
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

            if lvl is not None and lvl > 0 and d in ("long", "short"):
                all_mentions.append((pub_ms, cid, d, lvl, fam))

            if not p.get("rep_clean", True):
                continue
            if d not in ("long", "short"):
                continue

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

            spot = parse_float(p.get("publish_spot"))
            mf = macro_final.get(cid) or {}
            pub_dt = dt.datetime.fromtimestamp(pub_ms / 1000, dt.timezone.utc)
            ab_plans.append({
                "plan_id": pid,
                "chrono_id": cid,
                "pub_ms": pub_ms,
                "pub_dow": pub_dt.weekday(),  # 0=Mon .. 6=Sun
                "publish_spot": spot,
                "dist_pct": (abs(lvl - spot) / spot * 100.0) if (spot and spot > 0) else None,
                "family": fam,
                "playbook_type": p.get("playbook_type") or "",
                "direction": d,
                "grade": grade,
                "trigger_kind": tk,
                "level": lvl,
                "orig_stop": parse_float(he.get("stop_price")),
                "macro_bias": mf.get("macro_bias", "neutral"),
                "bias_source": mf.get("bias_source", "none"),
                "macro_conf": mf.get("confidence", "low"),
            })

    # Precompute strictly causal 7-day repeat mentions for each AB plan
    all_mentions.sort(key=lambda x: x[0])
    m_ts = [x[0] for x in all_mentions]
    win_ms = 7 * 86_400_000

    for p in ab_plans:
        t = p["pub_ms"]
        cid = p["chrono_id"]
        lvl = p["level"]
        d = p["direction"]
        lo_i = bisect.bisect_left(m_ts, t - win_ms)
        hi_i = bisect.bisect_left(m_ts, t)
        prior_same_dir = set()
        prior_any_dir = set()
        for j in range(lo_i, hi_i):
            mt, mcid, md, mlvl, mfam = all_mentions[j]
            if mcid == cid:
                continue
            if abs(mlvl - lvl) / lvl <= 0.005:
                prior_any_dir.add(mcid)
                if md == d:
                    prior_same_dir.add(mcid)
        p["mentions_7d_same_dir"] = 1 + len(prior_same_dir)
        p["mentions_7d_any_dir"] = 1 + len(prior_any_dir)

    return ab_plans


def find_trigger(cand, mkt, tf_name, use_extended=False):
    cfg = TF_DEFAULTS[tf_name]
    ts, o, h, l, c = mkt["ts"], mkt["o"], mkt["h"], mkt["l"], mkt["c"]
    idx0 = bisect.bisect_right(ts, cand["pub_ms"])
    if idx0 >= len(ts):
        return None
    tb = cfg["trig_bars_ext"] if use_extended else cfg["trig_bars"]
    end_idx = min(len(ts), idx0 + tb)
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

    return {
        "trade_id": trade_id,
        "entry_ms": entry_ms,
        "entry_close_ms": entry_ms + step,
        "exit_ms": exit_ms,
        "period": "OOS" if entry_ms >= OOS_START_MS else "IS",
        "direction": direction,
        "stop_dist_pct": stop_dist * 100.0,
        "net_r": net_pct / stop_dist,
        "gross_r": gross_pct / stop_dist,
        "reason": reason,
    }


def basic_stats(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0}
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
    }


def full_stats(trades):
    is_t = [t for t in trades if t["period"] == "IS"]
    oos_t = [t for t in trades if t["period"] == "OOS"]
    out = basic_stats(trades)
    out["IS"] = basic_stats(is_t)
    out["OOS"] = basic_stats(oos_t)
    return out


def portfolio_stats(trades, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, years_span=3.0):
    ordered = sorted(trades, key=lambda x: (x["entry_ms"], x["trade_id"]))
    active = []
    taken = []
    eq = 10000.0
    pk = eq
    dd = 0.0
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
        taken.append(tr)
    n = len(taken)
    if n == 0:
        return {"n": 0, "ret_pct": 0.0, "max_dd_pct": 0.0, "pf": 0.0, "sharpe": 0.0, "calmar": 0.0}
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
        "ret_pct": round(ret_pct, 2),
        "max_dd_pct": round(max_dd_pct, 2),
        "pf": round(pf, 3),
        "sharpe": round(sharpe, 2),
        "calmar": round(calmar, 2),
    }


def perm_test_p(a, b, rng, n_perm=N_PERM):
    """Two-sided permutation test for mean(a) - mean(b)."""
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


def compare_pair(a_trs, b_trs, rng, label_a="A", label_b="B"):
    va = [t["net_r"] for t in a_trs]
    vb = [t["net_r"] for t in b_trs]
    if not va or not vb:
        return {"a": label_a, "b": label_b, "n_a": len(va), "n_b": len(vb), "diff": None, "p_value": None}
    diff = sum(va) / len(va) - sum(vb) / len(vb)
    p = perm_test_p(va, vb, rng)
    return {
        "a": label_a, "b": label_b,
        "n_a": len(va), "n_b": len(vb),
        "mean_a": round(sum(va) / len(va), 4),
        "mean_b": round(sum(vb) / len(vb), 4),
        "diff_a_minus_b": round(diff, 4),
        "p_value": p,
    }


def bucket_ttl(h):
    if h <= 12:
        return "0-12h"
    if h <= 24:
        return "12-24h"
    if h <= 48:
        return "24-48h"
    if h <= 96:
        return "48-96h"
    if h <= 168:
        return "96-168h"
    return "168h+"


def bucket_dist(pct):
    if pct is None:
        return "unknown"
    if pct < 1.0:
        return "0-1%"
    if pct < 2.0:
        return "1-2%"
    if pct < 4.0:
        return "2-4%"
    if pct < 7.0:
        return "4-7%"
    return ">7%"


def bucket_mentions(cnt):
    if cnt <= 1:
        return "1次"
    if cnt == 2:
        return "2次"
    return ">=3次"


def bucket_dow(dow):
    if dow == 0:
        return "Mon"
    if dow in (1, 2, 3):
        return "Tue-Thu"
    if dow == 4:
        return "Fri"
    return "Sat-Sun"


def bucket_vol(pct):
    if pct is None:
        return "unknown"
    if pct < 4.0:
        return "<4%"
    if pct <= 8.0:
        return "4-8%"
    return ">8%"


def run_tf(tf, mkts, swings, plans, rng):
    mkt = mkts[tf]
    sw = swings[tf]
    cfg = TF_DEFAULTS[tf]

    def build_trades(use_extended=False, exit_mode="fixed_2.0R"):
        trs = []
        for p in plans:
            if p["family"] not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
                continue
            trig = find_trigger(p, mkt, tf, use_extended=use_extended)
            if trig is None:
                continue
            tr = settle_trade(
                mkt, trig["idx"], trig["entry"], trig["sweep_ext"], p["direction"], tf,
                exit_mode=exit_mode, funding_rate_8h=FUNDING_BASE,
                is_limit=trig["is_limit"], orig_stop=p["orig_stop"], trade_id=p["plan_id"],
            )
            if tr is None:
                continue
            wait_h = (tr["entry_close_ms"] - p["pub_ms"]) / 3_600_000.0
            geom = compute_level_geometry(p["level"], mkt, sw, p["pub_ms"], p["direction"] == "long", cfg["k"])
            tr.update({
                "family": p["family"],
                "playbook_type": p["playbook_type"],
                "macro_bias": p["macro_bias"],
                "bias_source": p["bias_source"],
                "pass_d6": bool(geom and geom["pass_d6"]),
                "wait_h": wait_h,
                "dist_pct": p["dist_pct"],
                "mentions_same": p["mentions_7d_same_dir"],
                "mentions_any": p["mentions_7d_any_dir"],
                "pub_dow": p["pub_dow"],
                "pre_vol_72h": p["pre_vol_72h"],
                "is_l3_grok": (p["bias_source"] in ("f8_plan", "grok_patch") and p["macro_bias"] == p["direction"]),
                "is_mode_c": (
                    not (p["family"] == "F4_resistance_short" and p["playbook_type"] == "sweep_reject_prior_high")
                    and p["bias_source"] in ("f8_plan", "grok_patch")
                    and p["macro_bias"] == p["direction"]
                    and bool(geom and geom["pass_d6"])
                ),
            })
            trs.append(tr)
        return trs

    # Extended 14d trigger scan ONLY for TTL decay curve (so we see 168h+ decay)
    trs_ext = build_trades(use_extended=True, exit_mode="fixed_2.0R")
    # Standard 168h trigger scan for dimensions 2-5 (100% aligned with baseline L3_grok_enriched / Mode C)
    trs_std = build_trades(use_extended=False, exit_mode="fixed_2.0R")
    dyn_mode = "partial_1R_50_BE_2.5R" if tf == "1H" else "fixed_2.0R"
    trs_dyn = trs_std if dyn_mode == "fixed_2.0R" else build_trades(use_extended=False, exit_mode=dyn_mode)

    def cohorts(trs):
        return {
            "F1": [t for t in trs if t["family"] == "F1_sweep_reclaim_long"],
            "F4": [t for t in trs if t["family"] == "F4_resistance_short"],
            "F1_F4": trs,
            "L3_grok_enriched": [t for t in trs if t["is_l3_grok"]],
        }

    # 1. TTL Decay (extended 14d scan)
    ttl_order = ["0-12h", "12-24h", "24-48h", "48-96h", "96-168h", "168h+"]
    ttl_res = {}
    for cname, ctr in cohorts(trs_ext).items():
        buckets = {b: full_stats([t for t in ctr if bucket_ttl(t["wait_h"]) == b]) for b in ttl_order}
        tests = {}
        for cut in (12, 24, 48, 72, 96, 168):
            early = [t for t in ctr if t["wait_h"] <= cut]
            late = [t for t in ctr if t["wait_h"] > cut]
            tests[f"<={cut}h_vs_>{cut}h"] = compare_pair(early, late, rng, f"<={cut}h", f">{cut}h")
        ttl_res[cname] = {"buckets": buckets, "tests": tests, "total_n": len(ctr)}

    # 2. Distance-to-Spot Sweet Spot (standard 168h scan)
    dist_order = ["0-1%", "1-2%", "2-4%", "4-7%", ">7%"]
    dist_res = {}
    for cname, ctr in cohorts(trs_std).items():
        buckets = {b: full_stats([t for t in ctr if bucket_dist(t["dist_pct"]) == b]) for b in dist_order}
        tests = {
            "1-4%_vs_0-1%": compare_pair(
                [t for t in ctr if t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 4.0],
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] < 1.0],
                rng, "1-4%", "0-1%"
            ),
            "2-7%_vs_0-2%": compare_pair(
                [t for t in ctr if t["dist_pct"] is not None and 2.0 <= t["dist_pct"] < 7.0],
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] < 2.0],
                rng, "2-7%", "0-2%"
            ),
            "1-7%_vs_outside": compare_pair(
                [t for t in ctr if t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0],
                [t for t in ctr if t["dist_pct"] is not None and (t["dist_pct"] < 1.0 or t["dist_pct"] >= 7.0)],
                rng, "1-7%", "outside"
            ),
            ">=1%_vs_<1%": compare_pair(
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] >= 1.0],
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] < 1.0],
                rng, ">=1%", "<1%"
            ),
            "<=4%_vs_>4%": compare_pair(
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] <= 4.0],
                [t for t in ctr if t["dist_pct"] is not None and t["dist_pct"] > 4.0],
                rng, "<=4%", ">4%"
            ),
        }
        dist_res[cname] = {"buckets": buckets, "tests": tests, "total_n": len(ctr)}

    # 3. Cross-Day Repeat Mentions (prior 7d, ±0.5%)
    ment_order = ["1次", "2次", ">=3次"]
    ment_res = {}
    for cname, ctr in cohorts(trs_std).items():
        same_b = {b: full_stats([t for t in ctr if bucket_mentions(t["mentions_same"]) == b]) for b in ment_order}
        any_b = {b: full_stats([t for t in ctr if bucket_mentions(t["mentions_any"]) == b]) for b in ment_order}
        tests = {
            "same_>=2_vs_1": compare_pair(
                [t for t in ctr if t["mentions_same"] >= 2],
                [t for t in ctr if t["mentions_same"] == 1],
                rng, ">=2次", "1次"
            ),
            "same_>=3_vs_1": compare_pair(
                [t for t in ctr if t["mentions_same"] >= 3],
                [t for t in ctr if t["mentions_same"] == 1],
                rng, ">=3次", "1次"
            ),
            "any_>=2_vs_1": compare_pair(
                [t for t in ctr if t["mentions_any"] >= 2],
                [t for t in ctr if t["mentions_any"] == 1],
                rng, ">=2次(any)", "1次(any)"
            ),
        }
        ment_res[cname] = {"same_dir_buckets": same_b, "any_dir_buckets": any_b, "tests": tests, "total_n": len(ctr)}

    # 4. Day-of-Week & Pre-Publish 72h Volatility Compression
    dow_order = ["Mon", "Tue-Thu", "Fri", "Sat-Sun"]
    vol_order = ["<4%", "4-8%", ">8%"]
    dow_res = {}
    vol_res = {}
    for cname, ctr in cohorts(trs_std).items():
        dow_b = {b: full_stats([t for t in ctr if bucket_dow(t["pub_dow"]) == b]) for b in dow_order}
        dow_tests = {
            "Mon_vs_Tue-Thu": compare_pair(
                [t for t in ctr if bucket_dow(t["pub_dow"]) == "Mon"],
                [t for t in ctr if bucket_dow(t["pub_dow"]) == "Tue-Thu"],
                rng, "Mon", "Tue-Thu"
            ),
            "Fri_vs_rest": compare_pair(
                [t for t in ctr if bucket_dow(t["pub_dow"]) == "Fri"],
                [t for t in ctr if bucket_dow(t["pub_dow"]) != "Fri"],
                rng, "Fri", "rest"
            ),
            "Mon_vs_rest": compare_pair(
                [t for t in ctr if bucket_dow(t["pub_dow"]) == "Mon"],
                [t for t in ctr if bucket_dow(t["pub_dow"]) != "Mon"],
                rng, "Mon", "rest"
            ),
        }
        dow_res[cname] = {"buckets": dow_b, "tests": dow_tests}

        vol_b = {b: full_stats([t for t in ctr if bucket_vol(t["pre_vol_72h"]) == b]) for b in vol_order}
        vol_tests = {
            "<4%_vs_>=4%": compare_pair(
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] < 4.0],
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] >= 4.0],
                rng, "<4%", ">=4%"
            ),
            ">8%_vs_<=8%": compare_pair(
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] > 8.0],
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] <= 8.0],
                rng, ">8%", "<=8%"
            ),
            "4-8%_vs_outside": compare_pair(
                [t for t in ctr if t["pre_vol_72h"] is not None and 4.0 <= t["pre_vol_72h"] <= 8.0],
                [t for t in ctr if t["pre_vol_72h"] is not None and (t["pre_vol_72h"] < 4.0 or t["pre_vol_72h"] > 8.0)],
                rng, "4-8%", "outside"
            ),
            ">8%_vs_<4%": compare_pair(
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] > 8.0],
                [t for t in ctr if t["pre_vol_72h"] is not None and t["pre_vol_72h"] < 4.0],
                rng, ">8%", "<4%"
            ),
        }
        vol_res[cname] = {"buckets": vol_b, "tests": vol_tests}

    # 5. Incremental Ablation Validation on L3_grok_enriched and Mode C
    rule_specs = [
        ("baseline",                lambda t: True),
        ("TTL<=48h",                lambda t: t["wait_h"] <= 48.0),
        ("TTL<=72h",                lambda t: t["wait_h"] <= 72.0),
        ("TTL<=96h",                lambda t: t["wait_h"] <= 96.0),
        ("TTL<=24h",                lambda t: t["wait_h"] <= 24.0),
        ("dist>=1%",                lambda t: t["dist_pct"] is not None and t["dist_pct"] >= 1.0),
        ("dist_1-7%",               lambda t: t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0),
        ("dist_1-4%",               lambda t: t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 4.0),
        ("dist<=4%",                lambda t: t["dist_pct"] is not None and t["dist_pct"] <= 4.0),
        ("dist<=7%",                lambda t: t["dist_pct"] is not None and t["dist_pct"] <= 7.0),
        ("mentions_same>=2",        lambda t: t["mentions_same"] >= 2),
        ("mentions_same==1",        lambda t: t["mentions_same"] == 1),
        ("vol_72h>=4%",             lambda t: t["pre_vol_72h"] is not None and t["pre_vol_72h"] >= 4.0),
        ("vol_72h<=8%",             lambda t: t["pre_vol_72h"] is not None and t["pre_vol_72h"] <= 8.0),
        ("vol_72h_4-8%",            lambda t: t["pre_vol_72h"] is not None and 4.0 <= t["pre_vol_72h"] <= 8.0),
        ("skip_Fri",                lambda t: bucket_dow(t["pub_dow"]) != "Fri"),
        ("skip_Mon",                lambda t: bucket_dow(t["pub_dow"]) != "Mon"),
        ("combo_TTL96_dist1-7",     lambda t: t["wait_h"] <= 96.0 and t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0),
        ("combo_TTL72_dist1-7",     lambda t: t["wait_h"] <= 72.0 and t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0),
        ("combo_TTL48_dist1-7",     lambda t: t["wait_h"] <= 48.0 and t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0),
        ("combo_TTL96_dist>=1",     lambda t: t["wait_h"] <= 96.0 and t["dist_pct"] is not None and t["dist_pct"] >= 1.0),
        ("combo_TTL96_dist1-7_v4+", lambda t: t["wait_h"] <= 96.0 and t["dist_pct"] is not None and 1.0 <= t["dist_pct"] < 7.0 and t["pre_vol_72h"] is not None and t["pre_vol_72h"] >= 4.0),
    ]

    l3_base = [t for t in trs_std if t["is_l3_grok"]]
    mc_base_fixed = [t for t in trs_std if t["is_mode_c"]]
    mc_base_dyn = [t for t in trs_dyn if t["is_mode_c"]]

    def eval_rules(base_trs):
        res = {}
        for rname, fn in rule_specs:
            sub = [t for t in base_trs if fn(t)]
            st = full_stats(sub)
            st["port"] = portfolio_stats(sub, years_span=3.0)
            st["d_full_r"] = round(st["exp_net_r"] - full_stats(base_trs)["exp_net_r"], 4) if sub else None
            st["d_IS_r"] = round(st["IS"]["exp_net_r"] - full_stats(base_trs)["IS"]["exp_net_r"], 4) if st["IS"]["n"] > 0 else None
            st["d_OOS_r"] = round(st["OOS"]["exp_net_r"] - full_stats(base_trs)["OOS"]["exp_net_r"], 4) if st["OOS"]["n"] > 0 else None
            res[rname] = st
        return res

    ablation = {
        "L3_grok_enriched": eval_rules(l3_base),
        "ModeC_fixed2R": eval_rules(mc_base_fixed),
        "ModeC_recommended_exit": eval_rules(mc_base_dyn),
    }

    return {
        "ttl_decay_14d_scan": ttl_res,
        "distance_to_spot": dist_res,
        "repeat_mentions_7d": ment_res,
        "day_of_week": dow_res,
        "pre_vol_72h": vol_res,
        "incremental_ablation": ablation,
    }


def fmt_st(d):
    if d["n"] == 0:
        return "0 / - / -"
    return f"{d['n']} / {d['wr_pct']:.1f}% / {d['exp_net_r']:+.3f}R"


def write_md(payload):
    lines = [
        "# 策略引擎高价值隐性规则深挖报告（TTL / 黄金距离带 / 跨日重复提及 / 星期与波动率）",
        "",
        f"> 生成时间：`{payload['generated_at_utc']}` | 数据：`market/bybit_BTCUSDT_perp_15m.csv` + `2026-12-24_trade_plans_cleaned_v1.jsonl` + `2026-12-24_video_macro_bias_762_final.jsonl`",
        "> 成本口径：Bybit VIP0（Maker `0.02%`、Taker `0.055%` + 滑点 `0.03%`）+ 8h 永续资金费率基准 **`0.01%/8h`（多付空收）**；严格因果防未来函数、同柱 SL/TP 冲突先止损、**零外源指标**。",
        "> 区间划分：**IS = `2024–2025`** | **OOS = `2026`**；置换检验 `n_perm=2000`（双侧），随机种子 `42`。",
        "> 家族说明：下文每次提及均带中文含义——`F1（跌破收回做多）`、`F4（阻力受阻做空）`、`F8（宏观偏向与不做过滤）`。",
        "",
        "---",
        "",
        "## 1. 挂单时效衰减曲线（Plan TTL Decay，扩展 14 天扫描）",
        "",
        "按视频发布至触发 K 线收盘完成耗时（`wait_h`）分组。以下同时展示 **`15m`（主周期）** 与 **`1H`（稳健性对照）**：",
        "",
    ]

    for tf in ("15m", "1H"):
        lines.append(f"### 1.{1 if tf=='15m' else 2} `{tf}` 周期 TTL 衰减表")
        lines.append("")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`（`F1（跌破收回做多）+ F4（阻力受阻做空）` + `F8（宏观偏向与不做过滤）` 终版）"),
        ]:
            d = payload["timeframes"][tf]["ttl_decay_14d_scan"][cname]
            lines.append(f"**{clabel}**（14D 内总触发 `N={d['total_n']}`）：")
            lines.append("")
            lines.append("| 触发耗时 | N | 胜率 | 净期望R | 累计净R | PF | IS(24-25) 净期望(N) | OOS(26) 净期望(N) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
            for b in ("0-12h", "12-24h", "24-48h", "48-96h", "96-168h", "168h+"):
                s = d["buckets"][b]
                lines.append(
                    f"| `{b}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {s['sum_net_r']:+.2f}R | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) |"
                )
            ts_line = " | ".join(
                f"{k}: Δ={v['diff_a_minus_b']:+.3f}R (p={v['p_value']:.4f})"
                for k, v in d["tests"].items() if v["p_value"] is not None
            )
            lines.append(f"- 置换检验（早 vs 晚）：{ts_line}")
            lines.append("")

    lines += [
        "---",
        "",
        "## 2. 触发位距发布现价的“黄金距离带”（Distance-to-Spot Sweet Spot）",
        "",
        "按 `|trigger_price - publish_spot| / publish_spot` 分 5 档（标准 168h 触发窗口）：",
        "",
    ]

    for tf in ("15m", "1H"):
        lines.append(f"### 2.{1 if tf=='15m' else 2} `{tf}` 周期距离带表")
        lines.append("")
        for cname, clabel in [
            ("F1", "`F1（跌破收回做多）`"),
            ("F4", "`F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`（含 `F8（宏观偏向与不做过滤）`）"),
        ]:
            d = payload["timeframes"][tf]["distance_to_spot"][cname]
            lines.append(f"**{clabel}**（`N={d['total_n']}`）：")
            lines.append("")
            lines.append("| 距离档位 | N | 胜率 | 净期望R | 累计净R | PF | IS(24-25) 净期望(N) | OOS(26) 净期望(N) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
            for b in ("0-1%", "1-2%", "2-4%", "4-7%", ">7%"):
                s = d["buckets"][b]
                lines.append(
                    f"| `{b}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {s['sum_net_r']:+.2f}R | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) |"
                )
            ts_line = " | ".join(
                f"{k}: Δ={v['diff_a_minus_b']:+.3f}R (p={v['p_value']:.4f})"
                for k, v in d["tests"].items() if v["p_value"] is not None
            )
            lines.append(f"- 置换检验：{ts_line}")
            lines.append("")

    lines += [
        "---",
        "",
        "## 3. 跨日重复提及的“蓄势 vs 疲劳”效应（Repeat-Mention Dynamics）",
        "",
        "严格因果回看发布前 7 天内（仅过去不同视频）同一结构位（价格 ±0.5% 容差内）累计提及次数（含当前视频为 1 次）。",
        "",
    ]

    for tf in ("15m", "1H"):
        lines.append(f"### 3.{1 if tf=='15m' else 2} `{tf}` 周期跨日提及次数表")
        lines.append("")
        for cname, clabel in [
            ("F1_F4", "`F1（跌破收回做多）+ F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`（含 `F8（宏观偏向与不做过滤）`）"),
        ]:
            d = payload["timeframes"][tf]["repeat_mentions_7d"][cname]
            lines.append(f"**{clabel}**（同向去重视频数）：")
            lines.append("")
            lines.append("| 7日累计提及 | N | 胜率 | 净期望R | PF | IS(24-25) 净期望(N) | OOS(26) 净期望(N) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for b in ("1次", "2次", ">=3次"):
                s = d["same_dir_buckets"][b]
                lines.append(
                    f"| `{b}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) |"
                )
            ts_line = " | ".join(
                f"{k}: Δ={v['diff_a_minus_b']:+.3f}R (p={v['p_value']:.4f})"
                for k, v in d["tests"].items() if v["p_value"] is not None
            )
            lines.append(f"- 置换检验：{ts_line}")
            lines.append("")

    lines += [
        "---",
        "",
        "## 4. 星期效应与发布前 72h 波动率压缩效应",
        "",
    ]

    for tf in ("15m", "1H"):
        lines.append(f"### 4.{1 if tf=='15m' else 2} `{tf}` 周期星期效应（UTC 发布日）")
        lines.append("")
        for cname, clabel in [
            ("F1_F4", "`F1（跌破收回做多）+ F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`（含 `F8（宏观偏向与不做过滤）`）"),
        ]:
            d = payload["timeframes"][tf]["day_of_week"][cname]
            lines.append(f"**{clabel}**：")
            lines.append("")
            lines.append("| 星期组 | N | 胜率 | 净期望R | PF | IS(24-25) 净期望(N) | OOS(26) 净期望(N) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for b in ("Mon", "Tue-Thu", "Fri", "Sat-Sun"):
                s = d["buckets"][b]
                lines.append(
                    f"| `{b}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) |"
                )
            ts_line = " | ".join(
                f"{k}: Δ={v['diff_a_minus_b']:+.3f}R (p={v['p_value']:.4f})"
                for k, v in d["tests"].items() if v["p_value"] is not None
            )
            lines.append(f"- 置换检验：{ts_line}")
            lines.append("")

        lines.append(f"### 4.{3 if tf=='15m' else 4} `{tf}` 周期发布前 72h 振幅（严格因果 1H K 线）")
        lines.append("")
        for cname, clabel in [
            ("F1_F4", "`F1（跌破收回做多）+ F4（阻力受阻做空）`"),
            ("L3_grok_enriched", "`L3_grok_enriched`（含 `F8（宏观偏向与不做过滤）`）"),
        ]:
            d = payload["timeframes"][tf]["pre_vol_72h"][cname]
            lines.append(f"**{clabel}**：")
            lines.append("")
            lines.append("| 72h 振幅 | N | 胜率 | 净期望R | PF | IS(24-25) 净期望(N) | OOS(26) 净期望(N) |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|")
            for b in ("<4%", "4-8%", ">8%"):
                s = d["buckets"][b]
                lines.append(
                    f"| `{b}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) |"
                )
            ts_line = " | ".join(
                f"{k}: Δ={v['diff_a_minus_b']:+.3f}R (p={v['p_value']:.4f})"
                for k, v in d["tests"].items() if v["p_value"] is not None
            )
            lines.append(f"- 置换检验：{ts_line}")
            lines.append("")

    lines += [
        "---",
        "",
        "## 5. 增量回测验证（IS `2024–2025` vs OOS `2026` 防过拟合检验）",
        "",
        "在 **`L3_grok_enriched`** 与 **模式 C（`L3_ultimate`，剔除 `sweep_reject_prior_high` + `D6` 几何四条件 + 推荐出场）** 上逐项叠加候选参数：",
        "",
    ]

    key_rules = [
        "baseline", "TTL<=24h", "TTL<=48h", "TTL<=72h", "TTL<=96h",
        "dist>=1%", "dist_1-7%", "dist_1-4%", "dist<=7%",
        "mentions_same==1", "mentions_same>=2",
        "vol_72h>=4%", "vol_72h<=8%", "vol_72h_4-8%",
        "skip_Fri", "skip_Mon",
        "combo_TTL96_dist1-7", "combo_TTL72_dist1-7", "combo_TTL48_dist1-7",
        "combo_TTL96_dist>=1", "combo_TTL96_dist1-7_v4+",
    ]

    for tf in ("15m", "1H"):
        for model_key, model_label in [
            ("L3_grok_enriched", f"`{tf}` `L3_grok_enriched`"),
            ("ModeC_recommended_exit", f"`{tf}` 模式 C（`L3_ultimate`）"),
        ]:
            lines.append(f"### {model_label}")
            lines.append("")
            lines.append("| 叠加规则 | N | 胜率 | 全样本净R | Δ全样本 | PF | IS(24-25) 净R(N) | ΔIS | OOS(26) 净R(N) | ΔOOS | 组合收益 / MaxDD |")
            lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
            res = payload["timeframes"][tf]["incremental_ablation"][model_key]
            for r in key_rules:
                s = res[r]
                df = f"{s['d_full_r']:+.3f}R" if s["d_full_r"] is not None else "-"
                di = f"{s['d_IS_r']:+.3f}R" if s["d_IS_r"] is not None else "-"
                do = f"{s['d_OOS_r']:+.3f}R" if s["d_OOS_r"] is not None else "-"
                lines.append(
                    f"| `{r}` | {s['n']} | {s['wr_pct']:.1f}% | {s['exp_net_r']:+.3f}R | {df} | {s['pf']:.2f} "
                    f"| {s['IS']['exp_net_r']:+.3f}R ({s['IS']['n']}) | {di} | {s['OOS']['exp_net_r']:+.3f}R ({s['OOS']['n']}) | {do} "
                    f"| {s['port']['ret_pct']:+.2f}% / {s['port']['max_dd_pct']:.2f}% |"
                )
            lines.append("")

    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT Perp 15m and resampling 15m/1H...")
    mkts = load_and_resample_bybit(MKT_PATH)
    swings = {tf: precompute_swings(mkts[tf]["h"], mkts[tf]["l"], TF_DEFAULTS[tf]["k"]) for tf in TFS}

    print("Loading cleaned trade plans v1 + macro bias final + causal 7d mention index...")
    plans = load_plans_and_mention_history()
    for p in plans:
        p["pre_vol_72h"] = compute_pre_vol_72h_pct(mkts["1H"], p["pub_ms"])
    print(f"  Loaded {len(plans)} clean A/B1/B2 non-retro plans")

    tf_results = {}
    for tf in TFS:
        print(f"Mining alpha dimensions on TF={tf}...")
        tf_results[tf] = run_tf(tf, mkts, swings, plans, rng)

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": {
            "maker_fee": MAKER_FEE,
            "taker_cost_incl_slip": TAKER_COST,
            "funding_rate_8h_base": FUNDING_BASE,
            "stop_buffer_pct": BUF_PCT,
            "tp_r": TP_R,
            "n_perm": N_PERM,
            "seed": SEED,
            "oos_start": "2026-01-01T00:00:00Z",
        },
        "timeframes": tf_results,
    }

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_md(payload)
    print(f"Wrote JSON: {OUT_JSON}")
    print(f"Wrote MD:   {OUT_MD}")

    # Print quick summary for terminal verification
    for tf in ("15m", "1H"):
        l3 = tf_results[tf]["incremental_ablation"]["L3_grok_enriched"]["baseline"]
        mc = tf_results[tf]["incremental_ablation"]["ModeC_recommended_exit"]["baseline"]
        print(f"[{tf}] Baseline L3_grok_enriched: N={l3['n']}, WR={l3['wr_pct']}%, net={l3['exp_net_r']:+.4f}R, IS={l3['IS']['exp_net_r']:+.3f}R({l3['IS']['n']}), OOS={l3['OOS']['exp_net_r']:+.3f}R({l3['OOS']['n']})")
        print(f"[{tf}] Baseline ModeC_rec_exit:   N={mc['n']}, WR={mc['wr_pct']}%, net={mc['exp_net_r']:+.4f}R, IS={mc['IS']['exp_net_r']:+.3f}R({mc['IS']['n']}), OOS={mc['OOS']['exp_net_r']:+.3f}R({mc['OOS']['n']})")


if __name__ == "__main__":
    main()
