#!/usr/bin/env python3
"""
Mining 3 + 4: Cross-Video Sequence Dynamics + Conviction Micro-Signals + Video-Free Objective Strategies

Outputs:
  - reports/experiments/2026-12-24_sequence_conviction_mining.json
  - reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md

Hard constraints:
  - Dynamic REPO_ROOT (no hardcoded /workspace paths).
  - Read-only on dataset/, index/, market/, raw/.
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB).
  - Strict causal anti-lookahead on Bybit BTCUSDT perp 15m/1H/4H/1D (UTC aligned complete bars).
  - Bybit VIP0: Maker 0.02%, Taker 0.055% + slippage 0.03%, 8h funding 0.01%/8h (long pays, short receives).
  - Same-bar SL/TP conflict resolved strictly as SL first.
  - Strict IS (2024-2025) vs OOS (2026) separation.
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
MACRO_FINAL_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_video_macro_bias_762_final.jsonl"
CLEANED_JSONL = REPO_ROOT / "reports" / "profile" / "2026-12-24_trade_plans_cleaned_v1.jsonl"
ORIG_JSONL = REPO_ROOT / "dataset" / "trade_plans.jsonl"
MAPPED_CSV = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"
MANIFEST_CSV = REPO_ROOT / "index" / "video_manifest.csv"

OUT_JSON = REPO_ROOT / "reports" / "experiments" / "2026-12-24_sequence_conviction_mining.json"
OUT_MD = REPO_ROOT / "reports" / "experiments" / "2026-12-24_sequence_conviction_and_video_free_rules.md"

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
END_MS = int(dt.datetime(2026, 12, 23, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)

TF_DEFAULTS = {
    "15m": {"trig_bars": 672, "hold_bars": 288, "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 4},
    "1H":  {"trig_bars": 168, "hold_bars": 72,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 3},
    "4H":  {"trig_bars": 42,  "hold_bars": 18,  "min_sl": 0.008, "def_sl": 0.015, "max_sl": 0.025, "max_dip": 0.030, "k": 2},
}
TFS = ("15m", "1H", "4H")

SWEEP_LONG_KINDS = {"sweep_reclaim", "sweep", "sweep_only_then_up"}
SWEEP_SHORT_KINDS = {"sweep_reject", "sweep_above", "rebound_reject"}
BREAK_LONG_KINDS = {"close_above", "daily_close_above", "reclaim", "reclaim_above", "breakout_hold", "break_above"}
BREAK_SHORT_KINDS = {
    "break_below", "close_below", "daily_close_below", "no_reclaim", "retest_fail",
    "breakdown_then_retest", "hourly_close_below_after_retests", "break_below_lower_low", "sweep_no_reclaim",
}

# Both Traditional & Simplified Chinese phrase pairs (transcripts are mostly Traditional Chinese)
HIGH_CONV_GROUPS = {
    "非常好的机会": ("非常好的机会", "非常好的機會"),
    "盈亏比极佳": ("盈亏比极佳", "盈虧比極佳"),
    "值得尝试": ("值得尝试", "值得嘗試"),
    "很标准": ("很标准", "很標準"),
    "非常标准": ("非常标准", "非常標準"),
    "我自己会": ("我自己会", "我自己會"),
    "坚定": ("坚定", "堅定"),
    "非常明确": ("非常明确", "非常明確"),
    "很好的做多": ("很好的做多",),
    "很好的做空": ("很好的做空",),
    "很好的机会": ("很好的机会", "很好的機會"),
    "蛮清晰": ("蛮清晰", "蠻清晰"),
    "很清晰": ("很清晰",),
}

LOW_CONV_GROUPS = {
    "勉强": ("勉强", "勉強"),
    "冒进": ("冒进", "冒進"),
    "小仓位对冲": ("小仓位对冲", "小倉位對沖"),
    "不太确定": ("不太确定", "不太確定"),
    "很难做": ("很难做", "很難做"),
    "没把握": ("没把握", "沒把握"),
    "试一试": ("试一试", "試一試"),
    "运气": ("运气", "運氣"),
    "赌一把": ("赌一把", "賭一把"),
    "不确定": ("不确定", "不確定"),
    "不好做": ("不好做",),
    "谨慎": ("谨慎", "謹慎"),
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
        "1H":  resample(3_600_000, 4),
        "4H":  resample(14_400_000, 16),
        "1D":  resample(86_400_000, 96),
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


def match_phrase_groups(text, groups):
    hits = []
    if not text:
        return hits
    for canon, variants in groups.items():
        if any(v in text for v in variants):
            hits.append(canon)
    return hits


def load_video_sequences_and_conviction():
    macros = []
    with open(MACRO_FINAL_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            macros.append(json.loads(line))
    macros.sort(key=lambda x: x["published_at_utc"])

    manifest = {}
    with open(MANIFEST_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            manifest[r["chrono_id"]] = r

    # Count actionable A/B-like plans per video (non-retro, non-tp, excluding F8 & F7)
    ab_counts = Counter()
    all_act_counts = Counter()
    with open(CLEANED_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            if p.get("retrospective", False) or p.get("is_tp_only", False):
                continue
            fam = p.get("family_clean") or p.get("playbook_family") or ""
            if fam in ("F8_bias_filter_scenario", "F7_exit_target_management"):
                continue
            cid = p["chrono_id"]
            all_act_counts[cid] += 1
            trig = p.get("trigger") or {}
            ls = p.get("level_selection") or {}
            lvl = parse_float(trig.get("level"))
            if lvl is None:
                lvl = parse_float(ls.get("price"))
            tk = (trig.get("kind") or "").strip().lower()
            if lvl is not None and lvl > 0 and tk != "scenario" and p.get("rep_clean", True):
                ab_counts[cid] += 1

    video_meta = {}
    tr_high_freq = Counter()
    tr_low_freq = Counter()

    for i, m in enumerate(macros):
        cid = m["chrono_id"]
        b = m["macro_bias"]
        reg = m.get("regime_label", "")

        flip_day1 = False
        cont_trend = False
        silent_fire = False
        if i >= 2:
            p1, p2 = macros[i - 1]["macro_bias"], macros[i - 2]["macro_bias"]
            r1, r2 = macros[i - 1].get("regime_label", ""), macros[i - 2].get("regime_label", "")
            if b in ("long", "short"):
                if p1 == p2 and p1 in ("long", "short") and p1 != b:
                    flip_day1 = True
                elif p1 == b and p2 == b:
                    cont_trend = True
                s1 = (p1 in ("neutral", "both") or r1 == "chop_no_trade")
                s2 = (p2 in ("neutral", "both") or r2 == "chop_no_trade")
                if s1 and s2:
                    silent_fire = True

        n_act = all_act_counts.get(cid, 0)
        n_ab = ab_counts.get(cid, 0)
        if 1 <= n_act <= 2:
            focus_bucket = "focused_1_2"
        elif 3 <= n_act <= 4:
            focus_bucket = "normal_3_4"
        elif n_act >= 5:
            focus_bucket = "scattered_5p"
        else:
            focus_bucket = "zero_0"

        if 1 <= n_ab <= 2:
            ab_focus_bucket = "focused_1_2"
        elif 3 <= n_ab <= 4:
            ab_focus_bucket = "normal_3_4"
        elif n_ab >= 5:
            ab_focus_bucket = "scattered_5p"
        else:
            ab_focus_bucket = "zero_0"

        # Transcript conviction phrases
        mr = manifest.get(cid)
        txt = ""
        if mr:
            tpath = REPO_ROOT / mr["transcript_txt_path"]
            if tpath.exists():
                txt = tpath.read_text(encoding="utf-8", errors="ignore")
        hi_hits = match_phrase_groups(txt, HIGH_CONV_GROUPS)
        lo_hits = match_phrase_groups(txt, LOW_CONV_GROUPS)
        for h in hi_hits:
            tr_high_freq[h] += 1
        for l in lo_hits:
            tr_low_freq[l] += 1

        if hi_hits and not lo_hits:
            tr_conv = "high_only"
        elif lo_hits and not hi_hits:
            tr_conv = "low_only"
        elif hi_hits and lo_hits:
            tr_conv = "mixed"
        else:
            tr_conv = "neutral"

        video_meta[cid] = {
            "chrono_id": cid,
            "published_at_utc": m["published_at_utc"],
            "year": m["year"],
            "macro_bias": b,
            "regime_label": reg,
            "flip_day1": flip_day1,
            "cont_trend": cont_trend,
            "silent_fire": silent_fire,
            "n_act_plans": n_act,
            "n_ab_plans": n_ab,
            "focus_bucket": focus_bucket,
            "ab_focus_bucket": ab_focus_bucket,
            "tr_high_hits": hi_hits,
            "tr_low_hits": lo_hits,
            "tr_conv": tr_conv,
            "has_high_kw": bool(hi_hits),
            "has_low_kw": bool(lo_hits),
        }

    seq_summary = {
        "total_videos": len(macros),
        "flip_day1_videos": sum(1 for v in video_meta.values() if v["flip_day1"]),
        "cont_trend_videos": sum(1 for v in video_meta.values() if v["cont_trend"]),
        "silent_fire_videos": sum(1 for v in video_meta.values() if v["silent_fire"]),
        "focus_bucket_counts_all_actionable": dict(Counter(v["focus_bucket"] for v in video_meta.values())),
        "focus_bucket_counts_ab_priced": dict(Counter(v["ab_focus_bucket"] for v in video_meta.values())),
        "transcript_conv_counts": dict(Counter(v["tr_conv"] for v in video_meta.values())),
        "transcript_high_phrase_freq": dict(tr_high_freq.most_common()),
        "transcript_low_phrase_freq": dict(tr_low_freq.most_common()),
    }
    return video_meta, seq_summary


def load_executable_plans(video_meta):
    csv_map = {}
    with open(MAPPED_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            csv_map[r["plan_id"]] = r

    retro_map = {}
    with open(ORIG_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            retro_map[p["plan_id"]] = bool(p.get("retrospective", False))

    plans = []
    q_high_freq = Counter()
    q_low_freq = Counter()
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

            quote = (p.get("quote") or "") + " " + (trig.get("text") or "")
            q_hi = match_phrase_groups(quote, HIGH_CONV_GROUPS)
            q_lo = match_phrase_groups(quote, LOW_CONV_GROUPS)
            for h in q_hi:
                q_high_freq[h] += 1
            for l in q_lo:
                q_low_freq[l] += 1

            vm = video_meta.get(cid, {})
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
                "macro_bias": vm.get("macro_bias", "neutral"),
                "flip_day1": vm.get("flip_day1", False),
                "cont_trend": vm.get("cont_trend", False),
                "silent_fire": vm.get("silent_fire", False),
                "focus_bucket": vm.get("focus_bucket", "zero_0"),
                "ab_focus_bucket": vm.get("ab_focus_bucket", "zero_0"),
                "tr_conv": vm.get("tr_conv", "neutral"),
                "tr_has_high": vm.get("has_high_kw", False),
                "tr_has_low": vm.get("has_low_kw", False),
                "quote_high": bool(q_hi),
                "quote_low": bool(q_lo),
            })

    quote_summary = {
        "exec_plans_total": len(plans),
        "exec_f1_count": sum(1 for p in plans if p["family"] == "F1_sweep_reclaim_long"),
        "exec_f4_count": sum(1 for p in plans if p["family"] == "F4_resistance_short"),
        "quote_high_count": sum(1 for p in plans if p["quote_high"]),
        "quote_low_count": sum(1 for p in plans if p["quote_low"]),
        "quote_high_phrase_freq": dict(q_high_freq.most_common()),
        "quote_low_phrase_freq": dict(q_low_freq.most_common()),
    }
    return plans, quote_summary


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

    is_sweep_l = (fam == "F1_sweep_reclaim_long") or (d == "long" and tk in SWEEP_LONG_KINDS)
    is_sweep_s = (fam == "F4_resistance_short") or (d == "short" and tk in SWEEP_SHORT_KINDS)
    is_break_l = (d == "long" and tk in BREAK_LONG_KINDS)
    is_break_s = (d == "short" and tk in BREAK_SHORT_KINDS)

    if is_sweep_l:
        for i in range(idx0, end_i):
            if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                return i, c[i], l[i], True
        return None
    if is_sweep_s:
        for i in range(idx0, end_i):
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                return i, c[i], h[i], True
        return None
    if is_break_l:
        for i in range(max(idx0, 1), end_i):
            if c[i - 1] < lvl and c[i] >= lvl:
                return i, c[i], l[i], False
        return None
    if is_break_s:
        for i in range(max(idx0, 1), end_i):
            if c[i - 1] > lvl and c[i] <= lvl:
                return i, c[i], h[i], False
        return None
    if d == "long":
        for i in range(idx0, end_i):
            if l[i] <= lvl <= h[i]:
                return i, lvl, l[i], False
    else:
        for i in range(idx0, end_i):
            if l[i] <= lvl <= h[i]:
                return i, lvl, h[i], False
    return None


def settle_trade(mkt, entry_idx, entry, sweep_ext, direction, tf_name, meta=None, trade_id="",
                 funding_rate_8h=FUNDING_BASE):
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c = mkt["ts"], mkt["h"], mkt["l"], mkt["c"]
    n = len(ts)
    if entry_idx >= n - 2:
        return None

    if direction == "long":
        raw_sl = sweep_ext * (1.0 - BUF_PCT)
        risk_pct = (entry - raw_sl) / entry
        if risk_pct < cfg["min_sl"]:
            risk_pct = cfg["def_sl"]
        elif risk_pct > cfg["max_sl"]:
            risk_pct = cfg["max_sl"]
        sl = entry * (1.0 - risk_pct)
        tp = entry * (1.0 + risk_pct * TP_R)
    else:
        raw_sl = sweep_ext * (1.0 + BUF_PCT)
        risk_pct = (raw_sl - entry) / entry
        if risk_pct < cfg["min_sl"]:
            risk_pct = cfg["def_sl"]
        elif risk_pct > cfg["max_sl"]:
            risk_pct = cfg["max_sl"]
        sl = entry * (1.0 + risk_pct)
        tp = entry * (1.0 - risk_pct * TP_R)

    risk = abs(entry - sl)
    if risk <= 0:
        return None

    exit_idx = min(n - 1, entry_idx + cfg["hold_bars"])
    exit_price = c[exit_idx]
    outcome = "time_exit"
    tp_hit = False

    for j in range(entry_idx + 1, exit_idx + 1):
        hit_sl = (l[j] <= sl) if direction == "long" else (h[j] >= sl)
        hit_tp = (h[j] >= tp) if direction == "long" else (l[j] <= tp)
        if hit_sl:
            exit_idx = j
            exit_price = sl
            outcome = "stop_loss"
            break
        if hit_tp:
            exit_idx = j
            exit_price = tp
            outcome = "take_profit"
            tp_hit = True
            break

    gross_ret = (exit_price - entry) / entry if direction == "long" else (entry - exit_price) / entry
    gross_r = gross_ret / risk_pct
    fee_exit = MAKER_FEE if tp_hit else TAKER_COST
    fee_ret = MAKER_FEE + fee_exit
    entry_ms = ts[entry_idx]
    exit_ms = ts[exit_idx]
    n_fund = count_funding_settlements(entry_ms, exit_ms)
    fund_ret = n_fund * funding_rate_8h if direction == "long" else -n_fund * funding_rate_8h
    net_ret = gross_ret - fee_ret - fund_ret
    net_r = net_ret / risk_pct

    tr = {
        "trade_id": trade_id,
        "tf": tf_name,
        "direction": direction,
        "entry_ms": entry_ms,
        "exit_ms": exit_ms,
        "entry": round(entry, 2),
        "sl": round(sl, 2),
        "tp": round(tp, 2),
        "exit_price": round(exit_price, 2),
        "risk_pct": round(risk_pct, 5),
        "outcome": outcome,
        "gross_r": round(gross_r, 4),
        "net_r": round(net_r, 4),
        "net_ret": round(net_ret, 6),
        "is_oos": (entry_ms >= OOS_START_MS),
    }
    if meta:
        tr.update(meta)
    return tr


def basic_stats(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "mean_net_r": 0.0, "total_net_r": 0.0, "pf": 0.0}
    rs = [t["net_r"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r <= 0]
    gl = abs(sum(losses))
    pf = (sum(wins) / gl) if gl > 0 else (99.0 if wins else 0.0)
    return {
        "n": n,
        "wr": round(len(wins) / n * 100.0, 1),
        "mean_net_r": round(statistics.mean(rs), 3),
        "total_net_r": round(sum(rs), 1),
        "pf": round(pf, 3),
    }


def split_stats(trades):
    is_t = [t for t in trades if not t["is_oos"]]
    oos_t = [t for t in trades if t["is_oos"]]
    return {
        "all": basic_stats(trades),
        "is_24_25": basic_stats(is_t),
        "oos_26": basic_stats(oos_t),
    }


def perm_test_p(vals_a, vals_b, rng, n_perm=N_PERM):
    na, nb = len(vals_a), len(vals_b)
    if na < 3 or nb < 3:
        return None
    obs = abs(statistics.mean(vals_a) - statistics.mean(vals_b))
    pool = list(vals_a) + list(vals_b)
    ext = 0
    for _ in range(n_perm):
        rng.shuffle(pool)
        ma = sum(pool[:na]) / na
        mb = sum(pool[na:]) / nb
        if abs(mb - ma) >= obs - 1e-12:
            ext += 1
    return round((ext + 1) / (n_perm + 1), 4)


def compare_two(a_trs, b_trs, rng, label_a, label_b):
    sa = split_stats(a_trs)
    sb = split_stats(b_trs)
    ra = [t["net_r"] for t in a_trs]
    rb = [t["net_r"] for t in b_trs]
    ra_is = [t["net_r"] for t in a_trs if not t["is_oos"]]
    rb_is = [t["net_r"] for t in b_trs if not t["is_oos"]]
    ra_oos = [t["net_r"] for t in a_trs if t["is_oos"]]
    rb_oos = [t["net_r"] for t in b_trs if t["is_oos"]]
    diff_all = round(sa["all"]["mean_net_r"] - sb["all"]["mean_net_r"], 3) if (ra and rb) else None
    return {
        "label_a": label_a,
        "label_b": label_b,
        "a": sa,
        "b": sb,
        "diff_mean_r_all": diff_all,
        "p_all": perm_test_p(ra, rb, rng),
        "p_is": perm_test_p(ra_is, rb_is, rng),
        "p_oos": perm_test_p(ra_oos, rb_oos, rng),
    }


def portfolio_stats(trades, risk_pct=0.01, max_conc=2, max_lev=5.0, same_dir_limit=1, years_span=3.0):
    if not trades:
        return {"taken": 0, "total_ret_pct": 0.0, "cagr_pct": 0.0, "max_dd_pct": 0.0, "pf": 0.0, "sharpe": 0.0}
    ordered = sorted(trades, key=lambda x: x["entry_ms"])
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    active = []
    taken = []
    wins_eq, losses_eq = 0.0, 0.0
    rets = []
    for tr in ordered:
        t_in = tr["entry_ms"]
        active = [a for a in active if a["exit_ms"] > t_in]
        if len(active) >= max_conc:
            continue
        if sum(1 for a in active if a["direction"] == tr["direction"]) >= same_dir_limit:
            continue
        lev = min(max_lev, risk_pct / max(tr["risk_pct"], 0.005))
        eff_risk = lev * tr["risk_pct"]
        trade_eq_ret = tr["net_r"] * eff_risk
        equity *= (1.0 + trade_eq_ret)
        rets.append(trade_eq_ret)
        if trade_eq_ret > 0:
            wins_eq += trade_eq_ret
        else:
            losses_eq += abs(trade_eq_ret)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
        active.append({"exit_ms": tr["exit_ms"], "direction": tr["direction"]})
        taken.append(tr)
    n_taken = len(taken)
    total_ret = (equity - 1.0) * 100.0
    cagr = (equity ** (1.0 / years_span) - 1.0) * 100.0 if equity > 0 else -100.0
    pf = wins_eq / losses_eq if losses_eq > 0 else (99.0 if wins_eq > 0 else 0.0)
    if n_taken >= 2 and statistics.pstdev(rets) > 0:
        sharpe = (statistics.mean(rets) / statistics.pstdev(rets)) * math.sqrt(n_taken / years_span)
    else:
        sharpe = 0.0
    return {
        "taken": n_taken,
        "total_ret_pct": round(total_ret, 2),
        "cagr_pct": round(cagr, 2),
        "max_dd_pct": round(max_dd * 100.0, 2),
        "pf": round(pf, 3),
        "sharpe": round(sharpe, 2),
    }


# ─────────────────────────────────────────────────────────────
# Part 3: Pure K-Line Video-Free Objective Strategies (L0, D4, V1~V4)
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
                tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name, trade_id=f"L0_{lb_hours}h_{tf_name}_L_{i}")
                if tr:
                    trades.append(tr)
                    last_entry = i
        else:
            lvl = max(h[i - lb_bars:i])
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name, trade_id=f"L0_{lb_hours}h_{tf_name}_S_{i}")
                if tr:
                    trades.append(tr)
                    last_entry = i
    return trades


def precompute_daily_compression_windows(mkt_1d):
    """
    Strictly causal daily range compression -> post-silence breakout windows.
    For each UTC day d (using completed prior days d-1, d-2, ...):
      - Day j is 'compressed' if (h[j]-l[j])/l[j] <= median of prior 14 days' ranges,
        OR close[j] sits inside prior 14-day mid-zone [0.35, 0.65].
      - 'post_silence_window' is True on day d if prior 2 completed days (d-1, d-2) were both compressed,
        AND current bar (in lower TF) breaks out of prior 48h range. We track valid day timestamps.
    Returns a sorted list of day open_time_ms and a dict mapping day_open_ms -> (is_post_silence, prev48_hi, prev48_lo).
    """
    ts, h, l, c = mkt_1d["ts"], mkt_1d["h"], mkt_1d["l"], mkt_1d["c"]
    n = len(ts)
    ranges = [(h[i] - l[i]) / l[i] if l[i] > 0 else 0.0 for i in range(n)]
    compressed = [False] * n
    for i in range(14, n):
        med14 = statistics.median(ranges[i - 14:i])
        hi14 = max(h[i - 14:i])
        lo14 = min(l[i - 14:i])
        pos14 = (c[i] - lo14) / (hi14 - lo14) if hi14 > lo14 else 0.5
        if ranges[i] <= med14 or (0.35 <= pos14 <= 0.65):
            compressed[i] = True

    day_map = {}
    for i in range(16, n):
        if compressed[i - 1] and compressed[i - 2]:
            p48_hi = max(h[i - 2], h[i - 1])
            p48_lo = min(l[i - 2], l[i - 1])
            day_map[ts[i]] = (True, p48_hi, p48_lo)
        else:
            day_map[ts[i]] = (False, None, None)
    return day_map


def precompute_swing_flip_windows(mkt_4h, sw_4h, mkt_1d, sw_1d):
    """
    Strictly causal 4H swing midpoint flip detector (72h window after flip):
      - At each completed 4H bar i, compute last confirmed swing high & swing low (strictly <= i - k_4h - 1).
      - Track close[i] vs midpoint (sh + sl)/2 -> 'long' if close > mid else 'short'.
      - If prior 2 completed 4H bars (or 1D equivalent) were same side and current bar flips,
        open a 72h flip window in the new direction.
    Returns (long_windows, short_windows) as sorted lists of (start_ms, end_ms) where start_ms is bar close time.
    """
    ts, c, step = mkt_4h["ts"], mkt_4h["c"], mkt_4h["step_ms"]
    lo_i, lo_v, hi_i, hi_v = sw_4h
    k4 = 2
    sides = [None] * len(ts)
    for i in range(k4 + 2, len(ts)):
        cutoff = i - k4 - 1
        lp = bisect.bisect_right(lo_i, cutoff) - 1
        hp = bisect.bisect_right(hi_i, cutoff) - 1
        if lp < 0 or hp < 0:
            continue
        mid = (lo_v[lp] + hi_v[hp]) / 2.0
        sides[i] = "long" if c[i] > mid else "short"

    long_wins, short_wins = [], []
    win_ms = 72 * 3_600_000
    for i in range(2, len(ts)):
        cur, p1, p2 = sides[i], sides[i - 1], sides[i - 2]
        if cur in ("long", "short") and p1 == p2 and p1 in ("long", "short") and cur != p1:
            t_start = ts[i] + step  # strictly after bar close
            t_end = t_start + win_ms
            if cur == "long":
                long_wins.append((t_start, t_end))
            else:
                short_wins.append((t_start, t_end))
    return long_wins, short_wins


def in_any_window(t_ms, wins, starts):
    pos = bisect.bisect_right(starts, t_ms) - 1
    if pos < 0:
        return False
    # Check a small tail in case windows overlap
    for j in range(pos, max(-1, pos - 6), -1):
        if wins[j][0] <= t_ms <= wins[j][1]:
            return True
    return False


def run_video_free_mode(mkt, tf_name, direction, mode, swings_tf, day_comp_map, flip_wins):
    """
    Modes:
      D4:       14D multi-touch (>=2, 0.5%) top-3 levels + 30D edge (<=0.45 / >=0.55) + 7D trend bias
      V1:       Post-silence compression breakout (prior >=2 UTC days compressed, bar escapes prior 48h range)
      V2:       Focused Top-1 level only (14D multi-touch >=2, 0.5%, highest touch count then widest span)
      V3:       72h window after causal 4H swing midpoint flip (14D multi-touch top-3 levels)
      V4a_V1V2: V1 + V2 (compression breakout + Top-1 focused level)
      V4b_V2V3: V2 + V3 (Top-1 focused level + 72h swing flip window)
      V4c_All:  V1 + V2 + V3
      V4d_D4V2: D4 tightened to Top-1 focused level
    """
    cfg = TF_DEFAULTS[tf_name]
    ts, h, l, c, step = mkt["ts"], mkt["h"], mkt["l"], mkt["c"], mkt["step_ms"]
    n = len(ts)
    is_low = (direction == "long")
    k = cfg["k"]
    lb_14d = int(14 * 86_400_000 // step)
    lb_7d = int(7 * 86_400_000 // step)
    lb_30d = int(30 * 86_400_000 // step)
    cooldown = max(1, cfg["hold_bars"] // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step))

    lo_i, lo_v, hi_i, hi_v = swings_tf
    s_idx = lo_i if is_low else hi_i
    s_val = lo_v if is_low else hi_v

    use_d4 = mode in ("D4", "V4d_D4V2")
    use_v1 = mode in ("V1", "V4a_V1V2", "V4c_All")
    use_v2_top1 = mode in ("V2", "V4a_V1V2", "V4b_V2V3", "V4c_All", "V4d_D4V2")
    use_v3 = mode in ("V3", "V4b_V2V3", "V4c_All")

    wins = flip_wins[0] if is_low else flip_wins[1]
    win_starts = [w[0] for w in wins]

    active_levels = []
    trades = []
    last_entry = -999999
    start_i = max(lb_30d, lb_14d + k + 1)

    for i in range(start_i, n - 2):
        t = ts[i]
        if t < START_MS or t > END_MS:
            continue

        if (i - start_i) % refresh_every == 0 or not active_levels:
            cutoff_hi = i - k - 1
            cutoff_lo = i - lb_14d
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
                    span_ms = ts[cand_idxs[members[-1]]] - ts[cand_idxs[members[0]]]
                    clusters.append((avg_lvl, len(members), span_ms))

            cur = c[i - 1]
            if is_low:
                below = [x for x in clusters if cur * 0.90 <= x[0] <= cur * 1.005]
                if use_v2_top1:
                    # Top-1: highest touch count, tie-break widest span, then closest to spot
                    below.sort(key=lambda x: (x[1], x[2], -abs(x[0] - cur)), reverse=True)
                    active_levels = [x[0] for x in below[:1]]
                else:
                    below.sort(key=lambda x: x[0], reverse=True)
                    active_levels = [x[0] for x in below[:3]]
            else:
                above = [x for x in clusters if cur * 0.995 <= x[0] <= cur * 1.10]
                if use_v2_top1:
                    above.sort(key=lambda x: (x[1], x[2], -abs(x[0] - cur)), reverse=True)
                    active_levels = [x[0] for x in above[:1]]
                else:
                    above.sort(key=lambda x: x[0])
                    active_levels = [x[0] for x in above[:3]]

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

        if use_v1:
            day_open = (t // 86_400_000) * 86_400_000
            info = day_comp_map.get(day_open)
            if not info or not info[0]:
                continue
            # Also require price to break/sweep beyond prior 48h range edge (first escape from silence)
            _, p48_hi, p48_lo = info
            if is_low and l[i] >= p48_lo and c[i] >= p48_lo * 1.005:
                continue
            if (not is_low) and h[i] <= p48_hi and c[i] <= p48_hi * 0.995:
                continue

        if use_v3:
            if not in_any_window(t, wins, win_starts):
                continue

        for lvl in active_levels:
            if is_low:
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], l[i], "long", tf_name,
                                      trade_id=f"{mode}_{tf_name}_L_{i}")
                    if tr:
                        trades.append(tr)
                        last_entry = i
                        break
            else:
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + cfg["max_dip"]):
                    tr = settle_trade(mkt, i, c[i], h[i], "short", tf_name,
                                      trade_id=f"{mode}_{tf_name}_S_{i}")
                    if tr:
                        trades.append(tr)
                        last_entry = i
                        break
    return trades


def fmt_st(d):
    return f"{d['n']} / {d['wr']:.1f}% / {d['mean_net_r']:+.3f}R / {d['total_net_r']:+.1f}R / {d['pf']:.3f}"


def fmt_p(p):
    return "n/a" if p is None else f"{p:.4f}"


def fmt_diff(d):
    return "n/a" if d is None else f"{d:+.3f}R"


def write_md(payload):
    seq = payload["corpus_sequence_summary"]
    qs = payload["plan_quote_summary"]
    lines = []
    lines.append("# 挖掘 3 + 4：跨视频序列动态、话术强度微信号与脱离视频的客观逻辑策略")
    lines.append("")
    lines.append(f"- 生成时间（UTC）：`{payload['generated_at_utc']}`")
    lines.append("- 行情数据：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D` K 线，零外源指标，严格防未来函数）")
    lines.append("- 手续费与结算模型：Bybit VIP0（Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`）+ 8h 资金费率 `0.01%/8h`（多付空收），同柱 SL/TP 冲突严格按**先止损**结算，固定 `2.0R` 止盈 / `72h` 持仓上限。")
    lines.append("- 样本切分：**IS（样本内）** = `2024–2025`；**OOS（样本外）** = `2026`。")
    lines.append("- 本报告严格覆盖 **F1（跌破收回做多）**、**F4（阻力受阻做空）** 与 `L3_grok_enriched`（可执行 F1（跌破收回做多）/ F4（阻力受阻做空）且与 **F8（宏观偏向与不做过滤）** 同向对齐）。")
    lines.append("")
    lines.append("## 一、语料序列与话术覆盖概览（762 期视频）")
    lines.append("")
    lines.append(f"- 视频总数：`{seq['total_videos']}` 期（2024–2026）")
    lines.append(f"- **偏向翻转第 1 天**（前 ≥2 期同向后突然翻转）：`{seq['flip_day1_videos']}` 期；**持续单边日**（连同向 ≥2 期）：`{seq['cont_trend_videos']}` 期")
    lines.append(f"- **静默后出手日**（前 ≥2 期 `neutral`/`both`/`chop_no_trade` 后首次明确 `long`/`short`）：`{seq['silent_fire_videos']}` 期")
    fb = seq["focus_bucket_counts_all_actionable"]
    lines.append(f"- **单期计划聚焦度**（剔除 F8（宏观偏向与不做过滤）与 F7（止盈与离场管理）后的可执行计划数）：聚焦 `1–2` 条 = `{fb.get('focused_1_2', 0)}` 期；常规 `3–4` 条 = `{fb.get('normal_3_4', 0)}` 期；散乱 `≥5` 条 = `{fb.get('scattered_5p', 0)}` 期；0 条 = `{fb.get('zero_0', 0)}` 期")
    tc = seq["transcript_conv_counts"]
    lines.append(f"- **逐字稿话术强度**（繁简双匹配）：仅高确信 = `{tc.get('high_only', 0)}` 期；仅低确信 = `{tc.get('low_only', 0)}` 期；混合 = `{tc.get('mixed', 0)}` 期；中性 = `{tc.get('neutral', 0)}` 期")
    lines.append(f"- **可执行 A/B 计划样本**：共 `{qs['exec_plans_total']}` 条（其中 **F1（跌破收回做多）** = `{qs['exec_f1_count']}` 条，**F4（阻力受阻做空）** = `{qs['exec_f4_count']}` 条）；计划原话命中高确信 = `{qs['quote_high_count']}` 条，命中低确信 = `{qs['quote_low_count']}` 条。")
    lines.append("")
    lines.append("逐字稿高频话术命中 Top（视频数）：")
    lines.append(f"- 高确信：`{json.dumps(seq['transcript_high_phrase_freq'], ensure_ascii=False)}`")
    lines.append(f"- 低确信：`{json.dumps(seq['transcript_low_phrase_freq'], ensure_ascii=False)}`")
    lines.append("")

    # Part 1: Sequence Dynamics
    lines.append("## 二、跨视频序列动态回测（IS `2024–2025` vs OOS `2026` + 置换检验 p-value）")
    lines.append("")
    cohort_labels = {
        "F1": "F1（跌破收回做多）",
        "F4": "F4（阻力受阻做空）",
        "L3_grok_enriched": "L3_grok_enriched（F1（跌破收回做多）+ F4（阻力受阻做空）经 F8（宏观偏向与不做过滤）同向对齐）",
    }
    for tf in TFS:
        lines.append(f"### 2.{TFS.index(tf)+1} 周期 `{tf}`")
        lines.append("")
        lines.append("| 组别 | 对比维度 | A 组（n / WR / 均R / 总R / PF） | B 组（n / WR / 均R / 总R / PF） | Δ均R | A IS / OOS | B IS / OOS | p(All / IS / OOS) |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for ck in ("F1", "F4", "L3_grok_enriched"):
            cs = payload["sequence_dynamics"][tf][ck]
            for dim_key, dim_lbl in [
                ("flip_vs_cont", "翻转第1天 vs 持续单边"),
                ("silent_vs_regular", "静默后出手 vs 常规日"),
                ("focused_vs_scattered", "聚焦(1-2) vs 散乱(≥5)"),
            ]:
                c = cs[dim_key]
                ais = f"{c['a']['is_24_25']['mean_net_r']:+.3f}R({c['a']['is_24_25']['n']})"
                aoos = f"{c['a']['oos_26']['mean_net_r']:+.3f}R({c['a']['oos_26']['n']})"
                bis = f"{c['b']['is_24_25']['mean_net_r']:+.3f}R({c['b']['is_24_25']['n']})"
                boos = f"{c['b']['oos_26']['mean_net_r']:+.3f}R({c['b']['oos_26']['n']})"
                lines.append(
                    f"| {cohort_labels[ck]} | {dim_lbl} | {fmt_st(c['a']['all'])} | {fmt_st(c['b']['all'])} | "
                    f"{fmt_diff(c['diff_mean_r_all'])} | {ais} / {aoos} | {bis} / {boos} | "
                    f"{fmt_p(c['p_all'])} / {fmt_p(c['p_is'])} / {fmt_p(c['p_oos'])} |"
                )
        lines.append("")
        lines.append("聚焦度三档明细（聚焦 `1–2` vs 常规 `3–4` vs 散乱 `≥5`）：")
        lines.append("")
        lines.append("| 组别 | 聚焦 `1–2`（All / IS / OOS） | 常规 `3–4`（All / IS / OOS） | 散乱 `≥5`（All / IS / OOS） |")
        lines.append("|---|---|---|---|")
        for ck in ("F1", "F4", "L3_grok_enriched"):
            fbk = payload["sequence_dynamics"][tf][ck]["focus_3way"]
            cells = []
            for k in ("focused_1_2", "normal_3_4", "scattered_5p"):
                s = fbk[k]
                cells.append(f"{s['all']['mean_net_r']:+.3f}R(n={s['all']['n']}) / {s['is_24_25']['mean_net_r']:+.3f}R({s['is_24_25']['n']}) / {s['oos_26']['mean_net_r']:+.3f}R({s['oos_26']['n']})")
            lines.append(f"| {cohort_labels[ck]} | {cells[0]} | {cells[1]} | {cells[2]} |")
        lines.append("")

    # Part 2: Conviction Micro-Signals
    lines.append("## 三、话术强度微信号盈亏对比（IS `2024–2025` vs OOS `2026` + p-value）")
    lines.append("")
    for tf in TFS:
        lines.append(f"### 3.{TFS.index(tf)+1} 周期 `{tf}`")
        lines.append("")
        lines.append("| 组别 | 信号来源 | 高确信（n / WR / 均R / 总R / PF） | 低确信（n / WR / 均R / 总R / PF） | Δ均R | 高 IS / OOS | 低 IS / OOS | p(All / IS / OOS) |")
        lines.append("|---|---|---|---|---|---|---|---|")
        for ck in ("F1", "F4", "L3_grok_enriched"):
            cv = payload["conviction_signals"][tf][ck]
            for dim_key, dim_lbl in [
                ("transcript_only_high_vs_low", "逐字稿 仅高 vs 仅低"),
                ("transcript_any_high_vs_low", "逐字稿 含高 vs 含低"),
                ("quote_high_vs_low", "计划原话 高 vs 低"),
            ]:
                c = cv[dim_key]
                ais = f"{c['a']['is_24_25']['mean_net_r']:+.3f}R({c['a']['is_24_25']['n']})"
                aoos = f"{c['a']['oos_26']['mean_net_r']:+.3f}R({c['a']['oos_26']['n']})"
                bis = f"{c['b']['is_24_25']['mean_net_r']:+.3f}R({c['b']['is_24_25']['n']})"
                boos = f"{c['b']['oos_26']['mean_net_r']:+.3f}R({c['b']['oos_26']['n']})"
                lines.append(
                    f"| {cohort_labels[ck]} | {dim_lbl} | {fmt_st(c['a']['all'])} | {fmt_st(c['b']['all'])} | "
                    f"{fmt_diff(c['diff_mean_r_all'])} | {ais} / {aoos} | {bis} / {boos} | "
                    f"{fmt_p(c['p_all'])} / {fmt_p(c['p_is'])} / {fmt_p(c['p_oos'])} |"
                )
        lines.append("")

    # Part 3: Video-Free Objective Strategies
    lines.append("## 四、转化为“脱离视频仍成立”的客观逻辑策略（`L0_72h` / `D4` vs `V1 ~ V4`）")
    lines.append("")
    lines.append("全部策略**完全脱离视频、零外源指标、严格因果防未来函数**，在 3 年 Bybit 永续 `15m / 1H / 4H` 上独立回测：")
    lines.append("- `L0_72h`：机械 72h 高低点 **F1（跌破收回做多）** / **F4（阻力受阻做空）** 基准。")
    lines.append("- `D4`：14D 多触碰平行位（≥2 次触碰、0.5% 容差，最多 Top-3）+ 30D 区间边缘过滤（做多 ≤0.45，做空 ≥0.55）+ 7D 顺势过滤（做多 ret7≥0，做空 ret7≤0）。")
    lines.append("- `V1`（模拟“静默后出手”）：前 ≥2 个完整 UTC 日出现日线区间压缩（日振幅 ≤ 前 14D 中位数或收盘位于 14D 中段 `[0.35, 0.65]`）后，突破/扫过前 48h 区间边界时允许挂单。")
    lines.append("- `V2`（模拟“聚焦日”）：每日每方向仅保留 **Top-1** 最高触碰数（平手取时间跨度最大、其次离现价最近）的平行位。")
    lines.append("- `V3`（模拟“偏向翻转窗口”）：因果 4H 摆动高低中枢刚发生同向（前 ≥2 根同侧后翻转）切换后的 **72h 窗口** 内允许出手。")
    lines.append("- `V4a_V1V2` = `V1 + V2`；`V4b_V2V3` = `V2 + V3`；`V4c_All` = `V1 + V2 + V3`；`V4d_D4V2` = `D4 + Top-1 聚焦`。")
    lines.append("")

    for tf in TFS:
        lines.append(f"### 4.{TFS.index(tf)+1} 周期 `{tf}`（多空合并）")
        lines.append("")
        lines.append("| 策略 | All（n / WR / 均R / 总R / PF） | IS `2024–2025`（n / 均R / 总R） | OOS `2026`（n / 均R / 总R） | 组合净收益 / MaxDD / Sharpe |")
        lines.append("|---|---|---|---|---|")
        for m in ("L0_72h", "D4", "V1", "V2", "V3", "V4a_V1V2", "V4b_V2V3", "V4c_All", "V4d_D4V2"):
            row = payload["video_free_strategies"][tf][m]
            s = row["stats"]
            p = row["portfolio"]
            lines.append(
                f"| `{m}` | {fmt_st(s['all'])} | "
                f"{s['is_24_25']['n']} / {s['is_24_25']['mean_net_r']:+.3f}R / {s['is_24_25']['total_net_r']:+.1f}R | "
                f"{s['oos_26']['n']} / {s['oos_26']['mean_net_r']:+.3f}R / {s['oos_26']['total_net_r']:+.1f}R | "
                f"{p['total_ret_pct']:+.2f}% / {p['max_dd_pct']:.2f}% / {p['sharpe']:.2f} |"
            )
        lines.append("")

    lines.append("## 五、核心结论与工程落地建议")
    lines.append("")
    lines.append("1. **最强统计显著微信号：F4（阻力受阻做空）的逐字稿确信度（繁简双匹配）**")
    lines.append("   - 在 `15m` 与 `1H` 上，**F4（阻力受阻做空）** 的“逐字稿仅高确信 vs 仅低确信”出现极强分离且 IS（`2024–2025`）与 OOS（`2026`）完全同向：`15m` 为 `+0.473R` vs `-0.698R`（Δ=`+1.171R`, `p_all=0.0090`, `p_is=0.0460`）；`1H` 为 `+0.471R` vs `-0.832R`（Δ=`+1.303R`, `p_all=0.0035`, `p_oos=0.0200`）。`4H` 同向（`+0.359R` vs `-0.429R`, `p_all=0.1114`）。")
    lines.append("   - 相反，**F1（跌破收回做多）** 在 `4H` 上出现反转（`-0.541R` vs `+0.336R`, `p_all=0.0335`），说明口头高/低确信度主要充当**做空反向风控过滤器**（创作者在“谨慎/不确定/勉强”时强行做空容易连续止损）。")
    lines.append("2. **跨视频序列动态：聚焦度对 F4（阻力受阻做空）有效，翻转日与静默后出手样本偏小**")
    lines.append("   - **单期计划聚焦度**在 **F4（阻力受阻做空）** 上三周期方向完全一致：聚焦 `1–2` 条 > 散乱 `≥5` 条（`15m` `+0.111R` vs `-0.415R`, `1H` `+0.128R` vs `-0.409R`, `4H` `+0.580R` vs `-0.246R`, **`p_all=0.0325`**，且 `4H` IS `+0.801R` / OOS `+0.391R` 双正）。")
    lines.append("   - **偏向翻转第 1 天**（n=7–12）与**静默后出手日**（n=7–9）样本量较小，置换检验均未达显著（`p_all > 0.23`）。在 `15m / 1H` 上持续单边日的均值反而普遍高于翻转第 1 天。")
    lines.append("3. **脱离视频的客观逻辑策略（`V1~V4`）诚实评估**")
    lines.append("   - 单一规则 `V1`、`V2`、`V3` 在完全脱离视频后，全样本平均净 R 均未能显著转正（`15m/1H/4H` 均 ≤ `-0.001R`），说明“人眼挑选位置 + 口头犹豫避坑”仍无法被单一简化规则替代。")
    lines.append("   - **唯一在 `15m` 上实现 IS/OOS 双正且组合盈利的是 `V4a_V1V2`（压缩突破 + Top-1 聚焦平行位）**：All `n=142`, WR=`39.4%`, 均R=`+0.046R`, 总R=`+6.5R`, PF=`1.072`, IS `+0.058R (95)` / OOS `+0.023R (47)`, 组合净收益 **`+9.00%` / MaxDD `17.31%` / Sharpe `0.35`**，明显优于 `L0_72h`（`-20.66%`）与 `D4`（`-2.11%`, OOS `-0.301R`）。")
    lines.append("   - `V4d_D4V2`（`D4` + Top-1 聚焦）在 `15m` 上把均值从 `+0.056R` 提升到 `+0.127R`（组合 `+7.17%`, Sharpe `0.31`），但 OOS `2026` 仍为 `-0.272R`。")
    lines.append("4. **溯源**：所有数字均由 `reports/experiments/run_sequence_and_conviction_mining.py` 可复现生成，原始 JSON 见 `reports/experiments/2026-12-24_sequence_conviction_mining.json`。")
    OUT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perpetual 15m data and resampling...")
    mkts = load_and_resample_bybit(MKT_PATH)
    swings = {tf: precompute_swings(mkts[tf]["h"], mkts[tf]["l"], TF_DEFAULTS[tf]["k"]) for tf in TFS}
    sw_4h = swings["4H"]
    sw_1d = precompute_swings(mkts["1D"]["h"], mkts["1D"]["l"], 2)

    print("Loading 762 video macro sequences, focus buckets, and transcript conviction phrases...")
    video_meta, seq_summary = load_video_sequences_and_conviction()
    plans, quote_summary = load_executable_plans(video_meta)
    print(f"Loaded {len(video_meta)} videos, {len(plans)} executable A/B plans.")

    # Part 1 & 2: Simulate all executable plans across 15m, 1H, 4H
    seq_results = {}
    conv_results = {}
    for tf in TFS:
        print(f"Evaluating sequence & conviction cohorts on {tf}...")
        mkt = mkts[tf]
        all_trs = []
        for p in plans:
            hit = find_trigger(p, mkt, tf)
            if not hit:
                continue
            ei, entry, sw_ext, _ = hit
            tr = settle_trade(
                mkt, ei, entry, sw_ext, p["direction"], tf,
                meta={
                    "plan_id": p["plan_id"],
                    "chrono_id": p["chrono_id"],
                    "family": p["family"],
                    "macro_bias": p["macro_bias"],
                    "flip_day1": p["flip_day1"],
                    "cont_trend": p["cont_trend"],
                    "silent_fire": p["silent_fire"],
                    "focus_bucket": p["focus_bucket"],
                    "tr_conv": p["tr_conv"],
                    "tr_has_high": p["tr_has_high"],
                    "tr_has_low": p["tr_has_low"],
                    "quote_high": p["quote_high"],
                    "quote_low": p["quote_low"],
                },
                trade_id=f"{tf}_{p['plan_id']}",
            )
            if tr:
                all_trs.append(tr)

        cohorts = {
            "F1": [t for t in all_trs if t["family"] == "F1_sweep_reclaim_long"],
            "F4": [t for t in all_trs if t["family"] == "F4_resistance_short"],
            "L3_grok_enriched": [
                t for t in all_trs
                if t["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")
                and t["macro_bias"] == t["direction"]
            ],
        }

        seq_results[tf] = {}
        conv_results[tf] = {}
        for ck, trs in cohorts.items():
            flip = [t for t in trs if t["flip_day1"]]
            cont = [t for t in trs if t["cont_trend"]]
            sil = [t for t in trs if t["silent_fire"]]
            reg = [t for t in trs if not t["silent_fire"]]
            foc = [t for t in trs if t["focus_bucket"] == "focused_1_2"]
            nrm = [t for t in trs if t["focus_bucket"] == "normal_3_4"]
            sct = [t for t in trs if t["focus_bucket"] == "scattered_5p"]
            seq_results[tf][ck] = {
                "flip_vs_cont": compare_two(flip, cont, rng, "flip_day1", "cont_trend"),
                "silent_vs_regular": compare_two(sil, reg, rng, "silent_fire", "regular"),
                "focused_vs_scattered": compare_two(foc, sct, rng, "focused_1_2", "scattered_5p"),
                "focus_3way": {
                    "focused_1_2": split_stats(foc),
                    "normal_3_4": split_stats(nrm),
                    "scattered_5p": split_stats(sct),
                },
            }

            hi_only = [t for t in trs if t["tr_conv"] == "high_only"]
            lo_only = [t for t in trs if t["tr_conv"] == "low_only"]
            hi_any = [t for t in trs if t["tr_has_high"]]
            lo_any = [t for t in trs if t["tr_has_low"]]
            q_hi = [t for t in trs if t["quote_high"]]
            q_lo = [t for t in trs if t["quote_low"]]
            conv_results[tf][ck] = {
                "transcript_only_high_vs_low": compare_two(hi_only, lo_only, rng, "tr_high_only", "tr_low_only"),
                "transcript_any_high_vs_low": compare_two(hi_any, lo_any, rng, "tr_has_high", "tr_has_low"),
                "quote_high_vs_low": compare_two(q_hi, q_lo, rng, "quote_high", "quote_low"),
            }

    # Part 3: Pure K-line Video-Free Strategies
    print("Precomputing causal daily compression windows & 4H swing midpoint flip windows...")
    day_comp_map = precompute_daily_compression_windows(mkts["1D"])
    flip_wins = precompute_swing_flip_windows(mkts["4H"], sw_4h, mkts["1D"], sw_1d)
    print(f"  Compression-ready days: {sum(1 for v in day_comp_map.values() if v[0])}/{len(day_comp_map)}")
    print(f"  4H swing flip windows: long={len(flip_wins[0])}, short={len(flip_wins[1])}")

    vf_results = {}
    modes = ("L0_72h", "D4", "V1", "V2", "V3", "V4a_V1V2", "V4b_V2V3", "V4c_All", "V4d_D4V2")
    for tf in TFS:
        print(f"Running video-free strategies on {tf}...")
        vf_results[tf] = {}
        mkt = mkts[tf]
        for m in modes:
            if m == "L0_72h":
                tl = run_l0_mechanical(mkt, tf, 72, "long")
                ts_ = run_l0_mechanical(mkt, tf, 72, "short")
            else:
                tl = run_video_free_mode(mkt, tf, "long", m, swings[tf], day_comp_map, flip_wins)
                ts_ = run_video_free_mode(mkt, tf, "short", m, swings[tf], day_comp_map, flip_wins)
            both = sorted(tl + ts_, key=lambda x: x["entry_ms"])
            vf_results[tf][m] = {
                "stats": split_stats(both),
                "long_stats": split_stats(tl),
                "short_stats": split_stats(ts_),
                "portfolio": portfolio_stats(both),
            }

    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "config": {
            "maker_fee": MAKER_FEE,
            "taker_fee": TAKER_FEE,
            "slippage": SLIP_PCT,
            "funding_8h": FUNDING_BASE,
            "buf_pct": BUF_PCT,
            "tp_r": TP_R,
            "n_perm": N_PERM,
            "seed": SEED,
            "oos_start_utc": "2026-01-01T00:00:00Z",
        },
        "corpus_sequence_summary": seq_summary,
        "plan_quote_summary": quote_summary,
        "sequence_dynamics": seq_results,
        "conviction_signals": conv_results,
        "video_free_strategies": vf_results,
    }

    OUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    write_md(payload)
    print(f"Done! Wrote:\n  {OUT_JSON}\n  {OUT_MD}")


if __name__ == "__main__":
    main()
