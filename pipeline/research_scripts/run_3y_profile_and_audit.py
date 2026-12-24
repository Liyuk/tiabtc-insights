#!/usr/bin/env python3
"""
3-Year Full Corpus Profile (762 videos, 2024-2026) & Systematic Data Quality Audit.

Strictly read-only with respect to dataset/, index/, market/, raw/.
All paths are resolved relative to the repository root.

Outputs:
  - reports/profile/2026-12-24_corpus_3y_summary.json
  - reports/profile/2026-12-24_corpus_3y_profile_and_audit.md
"""
from __future__ import annotations

import csv
import json
import math
import re
import statistics
from bisect import bisect_right
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
MANIFEST_PATH = ROOT / "index" / "video_manifest.csv"
RECORDS_PATH = ROOT / "dataset" / "records.jsonl"
PLANS_PATH = ROOT / "dataset" / "trade_plans.jsonl"
FAMILIES_PATH = ROOT / "dataset" / "playbook_families.json"
MARKET_1H_PATH = ROOT / "market" / "BTCUSDT_1h.csv"
PREV_SUMMARY_PATH = ROOT / "reports" / "profile" / "2026-12-22_corpus_summary.json"
MAPPED_CSV_PATH = ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"

OUT_JSON = ROOT / "reports" / "profile" / "2026-12-24_corpus_3y_summary.json"
OUT_MD = ROOT / "reports" / "profile" / "2026-12-24_corpus_3y_profile_and_audit.md"

TS_PREFIX_RE = re.compile(r"^\[\d+:\d+(?::\d+)?\|\d+(?:\.\d+)?\]\s*")

# Core lexicons requested (plus full previous lexicon loaded from 2026-12-22 summary)
METHOD_KEYS = [
    ("gap", "缺口/空缺"),
    ("fake_breakout", "假突破"),
    ("sweep_reclaim", "跌破收回/假跌破/破底翻"),
    ("funding", "资金费率"),
    ("fib", "斐波那契/0.618/0.66"),
    ("liquidity", "流动性"),
    ("volume_profile", "POC/VAH/VAL/成交量分布"),
]

BEHAVIOR_KEYS = [
    ("hedge", "保留词 (可能/好像/我覺得/應該...)"),
    ("conditional_if", "条件词 (“如果”)"),
    ("certainty", "确定词 (一定/肯定/絕對...)"),
    ("stoploss_all", "止损 (全部)"),
    ("stoploss_liquidity", "止损 (流动性/猎杀)"),
    ("stoploss_placement", "止损 (位置/设置)"),
    ("patience_rest", "耐心/休息/观望"),
    ("emotion", "情绪词 (情緒/心態/貪婪/恐懼/FOMO/恐慌)"),
    ("wrong_admit", "出错/打脸"),
    ("target_tp", "止盈/目标"),
    ("yesterday_ref", "提及昨天/前天"),
    ("yesterday_self", "提及自己昨天判断"),
    ("chase", "追多/追空"),
    ("trap", "陷阱/诱多/诱空"),
    ("retail", "散户"),
    ("community", "社群/Discord/会员"),
    ("exchange_promo", "交易所/注册推广"),
]

LONG_FAMILIES = {
    "F1_sweep_reclaim_long",
    "F2_support_pullback_long",
    "F3_reclaim_level_long",
    "F9_breakout_continuation_long",
}
SHORT_FAMILIES = {
    "F4_resistance_short",
    "F6_breakdown_continuation",
}
LONG_DIRS = {"long", "long_bias", "long_small", "pullback_then_long"}
SHORT_DIRS = {"short", "short_bias", "short_scenario", "bearish_continuation", "down_target"}
CONFLICT_SHORT_DIRS = SHORT_DIRS | {"exit_long"}
CONFLICT_LONG_DIRS = LONG_DIRS | {"exit_short"}


def parse_iso_utc_ms(s: str) -> int:
    s = s.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(round(dt.timestamp() * 1000))


def load_market_1h() -> tuple[list[int], list[dict[str, float]]]:
    bars = []
    with open(MARKET_1H_PATH, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            bars.append({
                "open_time_ms": int(row["open_time_ms"]),
                "close_time_ms": int(row["close_time_ms"]),
                "open": float(row["open"]),
                "high": float(row["high"]),
                "low": float(row["low"]),
                "close": float(row["close"]),
            })
    bars.sort(key=lambda x: x["close_time_ms"])
    close_times = [b["close_time_ms"] for b in bars]
    return close_times, bars


def pre_publish_regime(pub_ms: int, close_times: list[int], bars: list[dict[str, float]]) -> dict[str, Any]:
    # Strictly only bars already closed strictly before publish timestamp
    idx = bisect_right(close_times, pub_ms - 1) - 1
    if idx < 72:
        return {"regime": "unknown", "ret_24h": None, "ret_72h": None, "range_72h": None, "close_pre": None}
    c_now = bars[idx]["close"]
    c_24 = bars[idx - 24]["close"]
    c_72 = bars[idx - 72]["close"]
    window_72 = bars[idx - 71 : idx + 1]
    hi_72 = max(b["high"] for b in window_72)
    lo_72 = min(b["low"] for b in window_72)
    ret_24h = (c_now / c_24) - 1.0
    ret_72h = (c_now / c_72) - 1.0
    range_72h = (hi_72 - lo_72) / lo_72 if lo_72 > 0 else 0.0

    if ret_24h <= -0.05 or ret_72h <= -0.05:
        regime = "dump"
    elif ret_24h >= 0.05 or ret_72h >= 0.05:
        regime = "pump"
    elif abs(ret_72h) < 0.02 and range_72h < 0.05:
        regime = "chop"
    else:
        regime = "normal"

    return {
        "regime": regime,
        "ret_24h": round(ret_24h, 6),
        "ret_72h": round(ret_72h, 6),
        "range_72h": round(range_72h, 6),
        "close_pre": c_now,
    }


def strip_transcript(text: str) -> str:
    lines = []
    for line in text.splitlines():
        line = TS_PREFIX_RE.sub("", line).strip()
        if line:
            lines.append(line)
    return "".join(lines)


def avg_ranks(values: list[float]) -> list[float]:
    n = len(values)
    order = sorted(range(n), key=lambda i: values[i])
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and values[order[j + 1]] == values[order[i]]:
            j += 1
        avg_r = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def spearman(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3 or len(xs) != len(ys):
        return None
    rx = avg_ranks(xs)
    ry = avg_ranks(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    dx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    dy = math.sqrt(sum((b - my) ** 2 for b in ry))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 4)


def safe_stats(vals: list[float | int]) -> dict[str, Any]:
    if not vals:
        return {"n": 0, "median": None, "mean": None, "min": None, "max": None}
    return {
        "n": len(vals),
        "median": round(statistics.median(vals), 2),
        "mean": round(statistics.mean(vals), 2),
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
    }


def is_empty(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, str):
        return val.strip() in {"", "未明确说明", "null", "None", "N/A", "n/a"}
    if isinstance(val, (list, dict)):
        return len(val) == 0
    return False


def to_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(val) else None
    if isinstance(val, str):
        s = val.strip().replace(",", "").replace("$", "")
        if not s:
            return None
        try:
            v = float(s)
            return v if math.isfinite(v) else None
        except ValueError:
            return None
    return None


def main() -> None:
    # Load inputs
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = list(csv.DictReader(f))
    manifest.sort(key=lambda r: r["published_at_utc"])

    with open(RECORDS_PATH, encoding="utf-8") as f:
        records = [json.loads(line) for line in f if line.strip()]

    with open(PLANS_PATH, encoding="utf-8") as f:
        plans = [json.loads(line) for line in f if line.strip()]

    with open(FAMILIES_PATH, encoding="utf-8") as f:
        families_meta = json.load(f)["families"]

    with open(PREV_SUMMARY_PATH, encoding="utf-8") as f:
        prev_summary = json.load(f)
    lexicon_patterns: dict[str, str] = prev_summary["lexicon"]
    compiled_lex = {k: re.compile(pat) for k, pat in lexicon_patterns.items()}

    # Load A/B executable grade mapping if available
    plan_grade: dict[str, str] = {}
    if MAPPED_CSV_PATH.exists():
        with open(MAPPED_CSV_PATH, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                plan_grade[row["plan_id"]] = row.get("grade", "")

    close_times, bars = load_market_1h()

    # =========================================================
    # PART 1: 3-YEAR FULL CORPUS PROFILE (762 VIDEOS)
    # =========================================================
    video_metrics = []
    prev_pub_ms = None
    missing_transcripts = []

    for row in manifest:
        pub_ms = parse_iso_utc_ms(row["published_at_utc"])
        gap_h = (pub_ms - prev_pub_ms) / 3600000.0 if prev_pub_ms is not None else None
        prev_pub_ms = pub_ms
        after_weekend = (gap_h is not None and gap_h > 48.0)

        t_path = ROOT / row["transcript_txt_path"]
        if t_path.exists():
            raw_txt = t_path.read_text(encoding="utf-8")
            clean_txt = strip_transcript(raw_txt)
        else:
            missing_transcripts.append(row["chrono_id"])
            clean_txt = ""

        chars = len(clean_txt)
        counts = {k: len(rx.findall(clean_txt)) for k, rx in compiled_lex.items()}
        reg = pre_publish_regime(pub_ms, close_times, bars)

        dur = int(float(row["duration_sec"])) if row["duration_sec"] else 0
        video_metrics.append({
            "chrono_id": row["chrono_id"],
            "batch_id": row["batch_id"],
            "video_id": row["video_id"],
            "year": row["year"],
            "published_at_utc": row["published_at_utc"],
            "published_date_utc": row["published_date_utc"],
            "published_date_pt": row["published_date_pt"],
            "duration_sec": dur,
            "chars": chars,
            "gap_hours": round(gap_h, 2) if gap_h is not None else None,
            "after_weekend": after_weekend,
            "regime": reg["regime"],
            "ret_24h": reg["ret_24h"],
            "ret_72h": reg["ret_72h"],
            "range_72h": reg["range_72h"],
            "title": row["title"],
            "counts": counts,
        })

    # Yearly corpus stats
    yearly_corpus = {}
    for yr in ["2024", "2025", "2026"]:
        sub = [v for v in video_metrics if v["year"] == yr]
        gaps = [v["gap_hours"] for v in sub if v["gap_hours"] is not None]
        wk_end = [v["duration_sec"] for v in sub if v["after_weekend"]]
        wk_day = [v["duration_sec"] for v in sub if not v["after_weekend"] and v["gap_hours"] is not None]
        total_chars = sum(v["chars"] for v in sub)
        yearly_corpus[yr] = {
            "n_videos": len(sub),
            "duration": safe_stats([v["duration_sec"] for v in sub]),
            "chars": {
                **safe_stats([v["chars"] for v in sub]),
                "total": total_chars,
            },
            "gap_hours_median": round(statistics.median(gaps), 2) if gaps else None,
            "after_weekend_count": len(wk_end),
            "after_weekend_duration": safe_stats(wk_end),
            "weekday_duration": safe_stats(wk_day),
            "title_has_question": sum(1 for v in sub if "？" in v["title"] or "?" in v["title"]),
            "title_has_exclam": sum(1 for v in sub if "！" in v["title"] or "!" in v["title"]),
        }

    all_gaps = [v["gap_hours"] for v in video_metrics if v["gap_hours"] is not None]
    all_wk_end = [v["duration_sec"] for v in video_metrics if v["after_weekend"]]
    all_wk_day = [v["duration_sec"] for v in video_metrics if not v["after_weekend"] and v["gap_hours"] is not None]
    total_chars_all = sum(v["chars"] for v in video_metrics)

    overall_corpus = {
        "n_videos": len(video_metrics),
        "range_utc": [video_metrics[0]["published_at_utc"], video_metrics[-1]["published_at_utc"]],
        "range_pt": [video_metrics[0]["published_date_pt"], video_metrics[-1]["published_date_pt"]],
        "missing_transcripts": missing_transcripts,
        "duration": safe_stats([v["duration_sec"] for v in video_metrics]),
        "chars": {**safe_stats([v["chars"] for v in video_metrics]), "total": total_chars_all},
        "gap_hours_median": round(statistics.median(all_gaps), 2) if all_gaps else None,
        "after_weekend_count": len(all_wk_end),
        "after_weekend_duration": safe_stats(all_wk_end),
        "weekday_duration": safe_stats(all_wk_day),
        "title_has_question": sum(1 for v in video_metrics if "？" in v["title"] or "?" in v["title"]),
        "title_has_exclam": sum(1 for v in video_metrics if "！" in v["title"] or "!" in v["title"]),
    }

    # Market regime breakdown
    by_regime = {}
    regime_keys = [
        "hedge", "conditional_if", "certainty", "subj_strength", "subj_weakness",
        "patience_rest", "emotion", "chase", "stoploss_all", "stoploss_liquidity",
        "stoploss_placement", "target_tp", "wrong_admit",
    ]
    for reg_name in ["dump", "pump", "chop", "normal", "unknown"]:
        sub = [v for v in video_metrics if v["regime"] == reg_name]
        if not sub:
            continue
        reg_chars = sum(v["chars"] for v in sub)
        dens = {
            k: round(sum(v["counts"][k] for v in sub) / (reg_chars / 1000.0), 3) if reg_chars else 0.0
            for k in regime_keys
        }
        by_regime[reg_name] = {
            "n_videos": len(sub),
            "pct": round(100.0 * len(sub) / len(video_metrics), 2),
            "duration": safe_stats([v["duration_sec"] for v in sub]),
            "chars": safe_stats([v["chars"] for v in sub]),
            "per_1k_chars": dens,
        }

    # Spearman correlations
    valid_ret = [v for v in video_metrics if v["ret_24h"] is not None and v["chars"] > 0]
    spearman_stats = {
        "n": len(valid_ret),
        "abs_pre24h_vs_duration_sec": spearman(
            [abs(v["ret_24h"]) for v in valid_ret],
            [v["duration_sec"] for v in valid_ret],
        ),
        "pre24h_vs_duration_sec": spearman(
            [v["ret_24h"] for v in valid_ret],
            [v["duration_sec"] for v in valid_ret],
        ),
        "pre24h_vs_hedge_per1k": spearman(
            [v["ret_24h"] for v in valid_ret],
            [v["counts"]["hedge"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
        "pre24h_vs_certainty_per1k": spearman(
            [v["ret_24h"] for v in valid_ret],
            [v["counts"]["certainty"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
        "pre24h_vs_patience_rest_per1k": spearman(
            [v["ret_24h"] for v in valid_ret],
            [v["counts"]["patience_rest"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
        "pre24h_vs_emotion_per1k": spearman(
            [v["ret_24h"] for v in valid_ret],
            [v["counts"]["emotion"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
        "abs_pre24h_vs_emotion_per1k": spearman(
            [abs(v["ret_24h"]) for v in valid_ret],
            [v["counts"]["emotion"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
        "abs_pre24h_vs_hedge_per1k": spearman(
            [abs(v["ret_24h"]) for v in valid_ret],
            [v["counts"]["hedge"] / (v["chars"] / 1000.0) for v in valid_ret],
        ),
    }

    # Lexicon totals, coverage, and yearly per-1k density
    lexicon_stats = {}
    for k in lexicon_patterns:
        total_cnt = sum(v["counts"][k] for v in video_metrics)
        vid_cnt = sum(1 for v in video_metrics if v["counts"][k] > 0)
        yr_dens = {}
        yr_cnts = {}
        for yr in ["2024", "2025", "2026"]:
            sub = [v for v in video_metrics if v["year"] == yr]
            yc = sum(v["counts"][k] for v in sub)
            ychars = sum(v["chars"] for v in sub)
            yr_cnts[yr] = yc
            yr_dens[yr] = round(yc / (ychars / 1000.0), 3) if ychars else 0.0
        lexicon_stats[k] = {
            "total": total_cnt,
            "videos": vid_cnt,
            "video_pct": round(100.0 * vid_cnt / len(video_metrics), 2),
            "per_video_mean": round(total_cnt / len(video_metrics), 2),
            "per_1k_all": round(total_cnt / (total_chars_all / 1000.0), 3) if total_chars_all else 0.0,
            "year_counts": yr_cnts,
            "year_per_1k": yr_dens,
        }

    # Trade plans 3-year evolution (2024 / 2025 / 2026)
    plans_by_year: dict[str, list[dict[str, Any]]] = defaultdict(list)
    vid_year = {v["video_id"]: v["year"] for v in video_metrics}
    for p in plans:
        yr = (p.get("published_date_utc") or "")[:4] or vid_year.get(p.get("video_id", ""), "unknown")
        plans_by_year[yr].append(p)

    all_fams = sorted(families_meta.keys())
    plan_evolution = {}
    for yr in ["2024", "2025", "2026", "all"]:
        sub = plans if yr == "all" else plans_by_year[yr]
        dedup = [p for p in sub if p.get("setup_representative") is True]
        fam_raw = Counter(p.get("playbook_family") for p in sub)
        fam_dedup = Counter(p.get("playbook_family") for p in dedup)

        # Video-level single vs dual direction & multi-TF
        by_vid: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for p in sub:
            by_vid[p["video_id"]].append(p)

        dual_dir_vids = 0
        single_long_vids = 0
        single_short_vids = 0
        neutral_only_vids = 0
        multi_tf_vids = 0
        for vid, vplans in by_vid.items():
            dirs = {p.get("direction", "") for p in vplans}
            has_long = any(d in LONG_DIRS for d in dirs)
            has_short = any(d in SHORT_DIRS for d in dirs)
            if has_long and has_short:
                dual_dir_vids += 1
            elif has_long:
                single_long_vids += 1
            elif has_short:
                single_short_vids += 1
            else:
                neutral_only_vids += 1
            tfs = {p.get("timeframe", "") for p in vplans if p.get("timeframe")}
            if len(tfs) > 1:
                multi_tf_vids += 1

        n_vids = len(by_vid)
        stop_cnt = sum(1 for p in sub if (p.get("his_exit") or {}).get("stop_price") is not None)
        tgt_cnt = sum(1 for p in sub if (p.get("his_exit") or {}).get("target_price") is not None)
        stop_dedup = sum(1 for p in dedup if (p.get("his_exit") or {}).get("stop_price") is not None)
        tgt_dedup = sum(1 for p in dedup if (p.get("his_exit") or {}).get("target_price") is not None)
        ab_dedup = sum(1 for p in dedup if plan_grade.get(p["plan_id"], "") in {"A", "B", "B1", "B2"})

        plan_evolution[yr] = {
            "n_videos": n_vids,
            "n_plans_raw": len(sub),
            "n_plans_dedup": len(dedup),
            "plans_per_video_mean": round(len(sub) / n_vids, 2) if n_vids else 0.0,
            "ab_dedup_count": ab_dedup,
            "ab_per_video_mean": round(ab_dedup / n_vids, 2) if n_vids else 0.0,
            "dual_dir_videos": dual_dir_vids,
            "dual_dir_pct": round(100.0 * dual_dir_vids / n_vids, 2) if n_vids else 0.0,
            "single_long_videos": single_long_vids,
            "single_long_pct": round(100.0 * single_long_vids / n_vids, 2) if n_vids else 0.0,
            "single_short_videos": single_short_vids,
            "single_short_pct": round(100.0 * single_short_vids / n_vids, 2) if n_vids else 0.0,
            "neutral_only_videos": neutral_only_vids,
            "neutral_only_pct": round(100.0 * neutral_only_vids / n_vids, 2) if n_vids else 0.0,
            "multi_tf_videos": multi_tf_vids,
            "multi_tf_pct": round(100.0 * multi_tf_vids / n_vids, 2) if n_vids else 0.0,
            "stop_price_raw_count": stop_cnt,
            "stop_price_raw_pct": round(100.0 * stop_cnt / len(sub), 3) if sub else 0.0,
            "target_price_raw_count": tgt_cnt,
            "target_price_raw_pct": round(100.0 * tgt_cnt / len(sub), 2) if sub else 0.0,
            "stop_price_dedup_count": stop_dedup,
            "target_price_dedup_count": tgt_dedup,
            "family_raw": {f: fam_raw.get(f, 0) for f in all_fams},
            "family_raw_pct": {
                f: round(100.0 * fam_raw.get(f, 0) / len(sub), 2) if sub else 0.0 for f in all_fams
            },
            "family_dedup": {f: fam_dedup.get(f, 0) for f in all_fams},
            "family_dedup_pct": {
                f: round(100.0 * fam_dedup.get(f, 0) / len(dedup), 2) if dedup else 0.0 for f in all_fams
            },
        }

    # =========================================================
    # PART 2: SYSTEMATIC DATA QUALITY AUDIT
    # =========================================================
    # 2.1 records.jsonl audit
    all_rec_fields = sorted({k for r in records for k in r.keys()})
    full_recs = [r for r in records if "analysis_methods" in r]
    meta_only_recs = [r for r in records if "analysis_methods" not in r]

    rec_field_coverage = {}
    for k in all_rec_fields:
        present = sum(1 for r in records if k in r and not is_empty(r.get(k)))
        present_full = sum(1 for r in full_recs if k in r and not is_empty(r.get(k)))
        rec_field_coverage[k] = {
            "present_all": present,
            "pct_all": round(100.0 * present / len(records), 2),
            "present_in_full_145": present_full,
            "pct_in_full_145": round(100.0 * present_full / len(full_recs), 2) if full_recs else 0.0,
        }

    # Priority suggestions for backfilling TB-001..TB-617
    vm_by_chrono = {v["chrono_id"]: v for v in video_metrics}
    ab_by_chrono = Counter(
        p["chrono_id"]
        for p in plans
        if p.get("setup_representative") is True and plan_grade.get(p["plan_id"], "") in {"A", "B", "B1", "B2"}
    )
    meta_only_regimes = Counter(vm_by_chrono[r["chrono_id"]]["regime"] for r in meta_only_recs)
    meta_only_years = Counter(vm_by_chrono[r["chrono_id"]]["year"] for r in meta_only_recs)
    meta_only_with_ab = sum(1 for r in meta_only_recs if ab_by_chrono.get(r["chrono_id"], 0) > 0)
    meta_only_high_vol = sum(
        1 for r in meta_only_recs if vm_by_chrono[r["chrono_id"]]["regime"] in {"dump", "pump"}
    )
    full_conviction = Counter(r.get("conviction_overall") for r in full_recs)

    records_audit = {
        "total": len(records),
        "full_count": len(full_recs),
        "full_chrono_range": [full_recs[0]["chrono_id"], full_recs[-1]["chrono_id"]],
        "full_date_range_utc": [full_recs[0]["published_date_utc"], full_recs[-1]["published_date_utc"]],
        "meta_only_count": len(meta_only_recs),
        "meta_only_chrono_range": [meta_only_recs[0]["chrono_id"], meta_only_recs[-1]["chrono_id"]],
        "meta_only_date_range_utc": [meta_only_recs[0]["published_date_utc"], meta_only_recs[-1]["published_date_utc"]],
        "field_coverage": rec_field_coverage,
        "full_conviction_dist": dict(full_conviction),
        "meta_only_by_year": dict(sorted(meta_only_years.items())),
        "meta_only_by_regime": dict(meta_only_regimes),
        "meta_only_videos_with_ab_plans": meta_only_with_ab,
        "meta_only_high_vol_dump_pump": meta_only_high_vol,
    }

    # 2.2 trade_plans.jsonl audit
    n_raw = len(plans)
    dedup_plans = [p for p in plans if p.get("setup_representative") is True]
    n_dedup = len(dedup_plans)
    setup_counts = Counter(p.get("setup_id") for p in plans)
    setup_rep_counts = Counter(p.get("setup_id") for p in dedup_plans)
    dup_rep_setups = {sid: cnt for sid, cnt in setup_rep_counts.items() if cnt > 1}

    # Null/missing stats
    miss = Counter()
    missing_frame_records = []
    outliers_25 = []
    outliers_50 = []
    hard_conflicts = []
    soft_conflicts = []

    for p in plans:
        trig = p.get("trigger") or {}
        he = p.get("his_exit") or {}
        ls = p.get("level_selection") or {}
        frames = p.get("frames")
        spot = to_float(p.get("publish_spot"))

        t_lvl = trig.get("level")
        t_zone = trig.get("zone")
        t_lvl_empty = is_empty(t_lvl)
        t_zone_empty = is_empty(t_zone)
        if t_lvl_empty:
            miss["trigger.level"] += 1
        if t_zone_empty:
            miss["trigger.zone"] += 1
        if t_lvl_empty and t_zone_empty:
            miss["trigger.level_and_zone_both"] += 1
        if is_empty(he.get("stop_price")):
            miss["his_exit.stop_price"] += 1
        if is_empty(he.get("target_price")):
            miss["his_exit.target_price"] += 1
        if is_empty(p.get("quote")):
            miss["quote"] += 1
        if p.get("quote_ts_sec") is None:
            miss["quote_ts_sec"] += 1
        if not frames:
            miss["frames_empty"] += 1
            missing_frame_records.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "batch_id": p["batch_id"],
                "published_date_utc": p["published_date_utc"],
                "playbook_family": p.get("playbook_family"),
                "direction": p.get("direction"),
                "setup_representative": p.get("setup_representative"),
                "quote_ts_sec": p.get("quote_ts_sec"),
                "level_selection_frame": ls.get("frame"),
                "grade": plan_grade.get(p["plan_id"], ""),
            })
        if is_empty(ls.get("frame")):
            miss["level_selection.frame"] += 1
        if spot is None or spot <= 0:
            miss["publish_spot"] += 1
        if is_empty(p.get("entry")):
            miss["entry_unspecified"] += 1
        if is_empty(p.get("setup_id")):
            miss["setup_id"] += 1

        # Outlier price deviations vs publish_spot
        if spot and spot > 0:
            checked_fields = [
                ("trigger.level", to_float(t_lvl)),
                ("his_exit.target_price", to_float(he.get("target_price"))),
                ("his_exit.stop_price", to_float(he.get("stop_price"))),
            ]
            for fname, val in checked_fields:
                if val is None:
                    continue
                dev = (val - spot) / spot
                if abs(dev) > 0.25:
                    rec_out = {
                        "plan_id": p["plan_id"],
                        "chrono_id": p["chrono_id"],
                        "batch_id": p["batch_id"],
                        "published_date_utc": p["published_date_utc"],
                        "field": fname,
                        "value": val,
                        "publish_spot": spot,
                        "dev_pct": round(dev * 100.0, 2),
                        "playbook_family": p.get("playbook_family"),
                        "direction": p.get("direction"),
                        "timeframe": p.get("timeframe"),
                        "setup_representative": p.get("setup_representative"),
                    }
                    outliers_25.append(rec_out)
                    if abs(dev) > 0.50:
                        outliers_50.append(rec_out)

        # Direction vs family conflict detection
        fam = p.get("playbook_family") or ""
        direc = p.get("direction") or ""
        if fam in LONG_FAMILIES and direc in CONFLICT_SHORT_DIRS:
            hard_conflicts.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "batch_id": p["batch_id"],
                "published_date_utc": p["published_date_utc"],
                "playbook_family": fam,
                "playbook_type": p.get("playbook_type"),
                "direction": direc,
                "setup_representative": p.get("setup_representative"),
                "conflict_type": "long_family_vs_short_dir",
                "quote": (p.get("quote") or "")[:120],
            })
        elif fam in SHORT_FAMILIES and direc in CONFLICT_LONG_DIRS:
            hard_conflicts.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "batch_id": p["batch_id"],
                "published_date_utc": p["published_date_utc"],
                "playbook_family": fam,
                "playbook_type": p.get("playbook_type"),
                "direction": direc,
                "setup_representative": p.get("setup_representative"),
                "conflict_type": "short_family_vs_long_dir",
                "quote": (p.get("quote") or "")[:120],
            })
        elif (fam in LONG_FAMILIES or fam in SHORT_FAMILIES) and direc in {"neutral", "no_trade", "none", "range", "unclear", "both", "fade_edges"}:
            soft_conflicts.append({
                "plan_id": p["plan_id"],
                "chrono_id": p["chrono_id"],
                "batch_id": p["batch_id"],
                "playbook_family": fam,
                "direction": direc,
            })

    # Outlier breakdown by field
    out25_by_field = Counter(o["field"] for o in outliers_25)
    out50_by_field = Counter(o["field"] for o in outliers_50)
    out25_plans = {o["plan_id"] for o in outliers_25}
    out50_plans = {o["plan_id"] for o in outliers_50}
    out25_sorted = sorted(outliers_25, key=lambda x: abs(x["dev_pct"]), reverse=True)

    # Top 15 repeated setup_ids
    plans_by_setup: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in plans:
        plans_by_setup[p.get("setup_id", "")].append(p)

    top_15_setups = []
    for sid, cnt in setup_counts.most_common(15):
        s_plans = sorted(plans_by_setup[sid], key=lambda x: x["published_date_utc"])
        top_15_setups.append({
            "setup_id": sid,
            "count": cnt,
            "rep_count": sum(1 for x in s_plans if x.get("setup_representative") is True),
            "date_min": s_plans[0]["published_date_utc"],
            "date_max": s_plans[-1]["published_date_utc"],
            "batches": sorted({x["batch_id"] for x in s_plans}),
            "families": sorted({x.get("playbook_family", "") for x in s_plans}),
            "example_plan_id": s_plans[0]["plan_id"],
        })

    # Batch audit B01..B38
    vids_by_batch: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for v in video_metrics:
        vids_by_batch[v["batch_id"]].append(v)

    plans_by_batch: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in plans:
        plans_by_batch[p["batch_id"]].append(p)

    out25_by_batch = Counter(o["batch_id"] for o in outliers_25)
    conflict_by_batch = Counter(c["batch_id"] for c in hard_conflicts)

    batch_rows = []
    for bid in sorted(set(vids_by_batch.keys()) | set(plans_by_batch.keys())):
        bvids = vids_by_batch[bid]
        bplans = plans_by_batch[bid]
        bdedup = [p for p in bplans if p.get("setup_representative") is True]
        n_bv = len(bvids)
        n_bp = len(bplans)
        n_bd = len(bdedup)
        n_ab = sum(1 for p in bdedup if plan_grade.get(p["plan_id"], "") in {"A", "B", "B1", "B2"})
        q_ok = sum(1 for p in bplans if not is_empty(p.get("quote")))
        ts_ok = sum(1 for p in bplans if p.get("quote_ts_sec") is not None)
        fr_ok = sum(1 for p in bplans if bool(p.get("frames")))
        lsf_ok = sum(1 for p in bplans if not is_empty((p.get("level_selection") or {}).get("frame")))
        stop_ok = sum(1 for p in bplans if (p.get("his_exit") or {}).get("stop_price") is not None)
        tgt_ok = sum(1 for p in bplans if (p.get("his_exit") or {}).get("target_price") is not None)
        dates = sorted(v["published_date_utc"] for v in bvids)
        batch_rows.append({
            "batch_id": bid,
            "date_min": dates[0] if dates else None,
            "date_max": dates[-1] if dates else None,
            "n_videos": n_bv,
            "n_plans_raw": n_bp,
            "n_plans_dedup": n_bd,
            "plans_per_video": round(n_bp / n_bv, 2) if n_bv else 0.0,
            "ab_dedup": n_ab,
            "ab_per_video": round(n_ab / n_bv, 2) if n_bv else 0.0,
            "quote_cov_pct": round(100.0 * q_ok / n_bp, 2) if n_bp else 0.0,
            "ts_cov_pct": round(100.0 * ts_ok / n_bp, 2) if n_bp else 0.0,
            "frames_cov_pct": round(100.0 * fr_ok / n_bp, 2) if n_bp else 0.0,
            "ls_frame_cov_pct": round(100.0 * lsf_ok / n_bp, 2) if n_bp else 0.0,
            "stop_count": stop_ok,
            "target_count": tgt_ok,
            "outlier_25_hits": out25_by_batch.get(bid, 0),
            "hard_conflicts": conflict_by_batch.get(bid, 0),
        })

    # Outlier batch detection via IQR on plans_per_video and ab_per_video
    def iqr_bounds(vals: list[float]) -> tuple[float, float]:
        s = sorted(vals)
        q1 = s[len(s) // 4]
        q3 = s[(3 * len(s)) // 4]
        iqr = q3 - q1
        return (round(q1 - 1.5 * iqr, 3), round(q3 + 1.5 * iqr, 3))

    ppv_lo, ppv_hi = iqr_bounds([b["plans_per_video"] for b in batch_rows])
    abv_lo, abv_hi = iqr_bounds([b["ab_per_video"] for b in batch_rows])
    outlier_batches = []
    for b in batch_rows:
        reasons = []
        if b["plans_per_video"] < ppv_lo or b["plans_per_video"] > ppv_hi:
            reasons.append(f"plans_per_video={b['plans_per_video']} outside [{ppv_lo}, {ppv_hi}]")
        if b["ab_per_video"] < abv_lo or b["ab_per_video"] > abv_hi:
            reasons.append(f"ab_per_video={b['ab_per_video']} outside [{abv_lo}, {abv_hi}]")
        if b["frames_cov_pct"] < 99.0:
            reasons.append(f"frames_cov_pct={b['frames_cov_pct']}%")
        if b["ls_frame_cov_pct"] < 95.0:
            reasons.append(f"ls_frame_cov_pct={b['ls_frame_cov_pct']}%")
        if b["quote_cov_pct"] < 99.0 or b["ts_cov_pct"] < 99.0:
            reasons.append(f"quote/ts cov={b['quote_cov_pct']}%/{b['ts_cov_pct']}%")
        if reasons:
            outlier_batches.append({"batch_id": b["batch_id"], "reasons": reasons})

    trade_plans_audit = {
        "n_raw": n_raw,
        "n_dedup_representative": n_dedup,
        "n_distinct_setup_id": len(setup_counts),
        "n_dup_representative_setup_ids": len(dup_rep_setups),
        "dup_representative_extra_rows": n_dedup - len(setup_counts),
        "dup_representative_examples": sorted(dup_rep_setups.items(), key=lambda x: -x[1])[:15],
        "missing": {
            k: {"count": v, "pct": round(100.0 * v / n_raw, 2)} for k, v in miss.items()
        },
        "missing_frames_detail": missing_frame_records,
        "price_outliers": {
            "gt_25pct_field_hits": len(outliers_25),
            "gt_25pct_unique_plans": len(out25_plans),
            "gt_25pct_by_field": dict(out25_by_field),
            "gt_50pct_field_hits": len(outliers_50),
            "gt_50pct_unique_plans": len(out50_plans),
            "gt_50pct_by_field": dict(out50_by_field),
            "top_30_largest_deviations": out25_sorted[:30],
        },
        "direction_family_conflicts": {
            "hard_conflict_count": len(hard_conflicts),
            "hard_conflict_by_type": dict(Counter(c["conflict_type"] for c in hard_conflicts)),
            "hard_conflicts_by_family": dict(Counter(c["playbook_family"] for c in hard_conflicts)),
            "hard_conflicts_sample": hard_conflicts[:30],
            "soft_neutral_in_directional_family_count": len(soft_conflicts),
            "soft_by_family": dict(Counter(c["playbook_family"] for c in soft_conflicts)),
        },
        "top_15_repeated_setups": top_15_setups,
        "batch_audit": {
            "n_batches": len(batch_rows),
            "iqr_bounds": {
                "plans_per_video": [ppv_lo, ppv_hi],
                "ab_per_video": [abv_lo, abv_hi],
            },
            "batches": batch_rows,
            "outlier_batches": outlier_batches,
        },
    }

    summary = {
        "generated_at": "2026-12-24",
        "corpus": {
            "overall": overall_corpus,
            "yearly": yearly_corpus,
            "regime_rule": prev_summary["regime_rule"],
            "by_regime": by_regime,
            "spearman": spearman_stats,
            "lexicon_patterns": lexicon_patterns,
            "lexicon_stats": lexicon_stats,
        },
        "trade_plans_evolution": plan_evolution,
        "audit": {
            "records_jsonl": records_audit,
            "trade_plans_jsonl": trade_plans_audit,
        },
    }

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    # =========================================================
    # BUILD MARKDOWN REPORT
    # =========================================================
    md: list[str] = []
    md.append("# @tiabtc 3 年全量语料画像（762 条）+ 系统性数据质量审计")
    md.append("")
    md.append("> 生成日期：2026-12-24｜样本范围：**762 条 BTC 视频**（`2024-01-02` ～ `2026-12-22` UTC / `2024-01-01` ～ `2026-12-22` PT）")
    md.append("> 原始数据只读，未修改 `dataset/`、`index/`、`market/`、`raw/` 任何文件。")
    md.append("> 升级自 2 年 513 条基线报告 `reports/profile/2026-12-22_tiabtc_relation_forge_report.md`。")
    md.append("")
    md.append("## 核心结论摘要")
    md.append("")
    md.append(f"- **语料规模**：762 条视频（2024: {yearly_corpus['2024']['n_videos']}，2025: {yearly_corpus['2025']['n_videos']}，2026: {yearly_corpus['2026']['n_videos']}），总字幕字数 {total_chars_all:,} 字，中位时长 {overall_corpus['duration']['median']:.0f}s，缺字幕 {len(missing_transcripts)} 条。")
    md.append(f"- **行情状态与时长**：大跌后（n={by_regime['dump']['n_videos']}）中位时长 **{by_regime['dump']['duration']['median']:.0f}s**、大涨后（n={by_regime['pump']['n_videos']}）**{by_regime['pump']['duration']['median']:.0f}s**，显著长于盘整（n={by_regime['chop']['n_videos']}）**{by_regime['chop']['duration']['median']:.0f}s**；发布前 24h 绝对涨跌幅与时长的 Spearman ρ = **{spearman_stats['abs_pre24h_vs_duration_sec']}**。")
    md.append(f"- **计划演化**：3,653 条原始 / 3,557 条 `setup_representative=True` 去重计划。2024→2026 年，止损价披露率始终极低（2024: {plan_evolution['2024']['stop_price_raw_count']} 条 / 2025: {plan_evolution['2025']['stop_price_raw_count']} 条 / 2026: {plan_evolution['2026']['stop_price_raw_count']} 条），目标价披露率 {plan_evolution['2024']['target_price_raw_pct']}% → {plan_evolution['2025']['target_price_raw_pct']}% → {plan_evolution['2026']['target_price_raw_pct']}%。")
    md.append(f"- **数据质量关键发现**：")
    md.append(f"  - `records.jsonl`：仅 `TB-618..TB-762`（**{records_audit['full_count']} 条**，19.0%）有完整抽取字段，其余 `TB-001..TB-617`（**{records_audit['meta_only_count']} 条**，81.0%）仅含元信息。")
    md.append(f"  - `trade_plans.jsonl`：去重后仍存在 **{trade_plans_audit['dup_representative_extra_rows']} 条**重复 `setup_id`（{n_dedup} representative vs {len(setup_counts)} distinct `setup_id`）；缺 `frames` **{len(missing_frame_records)} 条**；偏离 `publish_spot` > ±25% 的价位 **{len(out25_plans)} 条计划（{len(outliers_25)} 处字段）**，> ±50% **{len(out50_plans)} 条计划（{len(outliers_50)} 处字段）**；方向与家族硬冲突 **{len(hard_conflicts)} 条**；离群批次 **{len(outlier_batches)} 个**。")
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 一、3 年全量语料画像（762 条视频）")
    md.append("")
    md.append("### 1.1 年度视频数、时长、字数与发布节奏")
    md.append("")
    md.append("| 指标 | 2024 | 2025 | 2026 | 全量 3 年 |")
    md.append("|---|---:|---:|---:|---:|")
    md.append(f"| 视频数 | {yearly_corpus['2024']['n_videos']} | {yearly_corpus['2025']['n_videos']} | {yearly_corpus['2026']['n_videos']} | {overall_corpus['n_videos']} |")
    md.append(f"| 时长中位数 (s) | {yearly_corpus['2024']['duration']['median']} | {yearly_corpus['2025']['duration']['median']} | {yearly_corpus['2026']['duration']['median']} | {overall_corpus['duration']['median']} |")
    md.append(f"| 时长均值 (s) | {yearly_corpus['2024']['duration']['mean']} | {yearly_corpus['2025']['duration']['mean']} | {yearly_corpus['2026']['duration']['mean']} | {overall_corpus['duration']['mean']} |")
    md.append(f"| 时长 min / max (s) | {yearly_corpus['2024']['duration']['min']} / {yearly_corpus['2024']['duration']['max']} | {yearly_corpus['2025']['duration']['min']} / {yearly_corpus['2025']['duration']['max']} | {yearly_corpus['2026']['duration']['min']} / {yearly_corpus['2026']['duration']['max']} | {overall_corpus['duration']['min']} / {overall_corpus['duration']['max']} |")
    md.append(f"| 字幕字数中位数 | {yearly_corpus['2024']['chars']['median']} | {yearly_corpus['2025']['chars']['median']} | {yearly_corpus['2026']['chars']['median']} | {overall_corpus['chars']['median']} |")
    md.append(f"| 字幕总字数 | {yearly_corpus['2024']['chars']['total']:,} | {yearly_corpus['2025']['chars']['total']:,} | {yearly_corpus['2026']['chars']['total']:,} | {overall_corpus['chars']['total']:,} |")
    md.append(f"| 发布间隔中位数 (h) | {yearly_corpus['2024']['gap_hours_median']} | {yearly_corpus['2025']['gap_hours_median']} | {yearly_corpus['2026']['gap_hours_median']} | {overall_corpus['gap_hours_median']} |")
    md.append(f"| 周末后首条视频数 (gap>48h) | {yearly_corpus['2024']['after_weekend_count']} | {yearly_corpus['2025']['after_weekend_count']} | {yearly_corpus['2026']['after_weekend_count']} | {overall_corpus['after_weekend_count']} |")
    md.append(f"| 周末后首条时长均值/中位数 (s) | {yearly_corpus['2024']['after_weekend_duration']['mean']} / {yearly_corpus['2024']['after_weekend_duration']['median']} | {yearly_corpus['2025']['after_weekend_duration']['mean']} / {yearly_corpus['2025']['after_weekend_duration']['median']} | {yearly_corpus['2026']['after_weekend_duration']['mean']} / {yearly_corpus['2026']['after_weekend_duration']['median']} | {overall_corpus['after_weekend_duration']['mean']} / {overall_corpus['after_weekend_duration']['median']} |")
    md.append(f"| 其余工作日时长均值/中位数 (s) | {yearly_corpus['2024']['weekday_duration']['mean']} / {yearly_corpus['2024']['weekday_duration']['median']} | {yearly_corpus['2025']['weekday_duration']['mean']} / {yearly_corpus['2025']['weekday_duration']['median']} | {yearly_corpus['2026']['weekday_duration']['mean']} / {yearly_corpus['2026']['weekday_duration']['median']} | {overall_corpus['weekday_duration']['mean']} / {overall_corpus['weekday_duration']['median']} |")
    md.append(f"| 标题含问号 (%) | {round(100*yearly_corpus['2024']['title_has_question']/yearly_corpus['2024']['n_videos'],1)}% | {round(100*yearly_corpus['2025']['title_has_question']/yearly_corpus['2025']['n_videos'],1)}% | {round(100*yearly_corpus['2026']['title_has_question']/yearly_corpus['2026']['n_videos'],1)}% | {round(100*overall_corpus['title_has_question']/overall_corpus['n_videos'],1)}% |")
    md.append(f"| 标题含叹号 (%) | {round(100*yearly_corpus['2024']['title_has_exclam']/yearly_corpus['2024']['n_videos'],1)}% | {round(100*yearly_corpus['2025']['title_has_exclam']/yearly_corpus['2025']['n_videos'],1)}% | {round(100*yearly_corpus['2026']['title_has_exclam']/yearly_corpus['2026']['n_videos'],1)}% | {round(100*overall_corpus['title_has_exclam']/overall_corpus['n_videos'],1)}% |")
    md.append("")
    md.append("### 1.2 发布前行情状态与话术密度（严格使用发布前已收盘 1h K 线）")
    md.append("")
    md.append(f"口径：{prev_summary['regime_rule']}")
    md.append("")
    md.append("| 指标 | 大跌 dump | 大涨 pump | 盘整 chop | 常态 normal |")
    md.append("|---|---:|---:|---:|---:|")
    regs = [by_regime["dump"], by_regime["pump"], by_regime["chop"], by_regime["normal"]]
    md.append("| 视频数 (%) | " + " | ".join(f"{r['n_videos']} ({r['pct']}%)" for r in regs) + " |")
    md.append("| 时长中位数 (s) | " + " | ".join(f"{r['duration']['median']}" for r in regs) + " |")
    md.append("| 时长均值 (s) | " + " | ".join(f"{r['duration']['mean']}" for r in regs) + " |")
    md.append("| 字数中位数 | " + " | ".join(f"{r['chars']['median']}" for r in regs) + " |")
    for rk, label in [
        ("hedge", "保留词 / 千字"),
        ("conditional_if", "“如果” / 千字"),
        ("certainty", "确定词 / 千字"),
        ("subj_strength", "“強勢” / 千字"),
        ("subj_weakness", "“頹勢/弱勢” / 千字"),
        ("patience_rest", "耐心/休息/观望 / 千字"),
        ("emotion", "情绪词 / 千字"),
        ("chase", "追多/追空 / 千字"),
        ("stoploss_all", "止损(全部) / 千字"),
        ("stoploss_liquidity", "止损(流动性) / 千字"),
        ("stoploss_placement", "止损(位置) / 千字"),
    ]:
        md.append(f"| {label} | " + " | ".join(f"{r['per_1k_chars'][rk]}" for r in regs) + " |")
    md.append("")
    md.append("**Spearman 秩相关系数（n = " + str(spearman_stats["n"]) + "）**")
    md.append("")
    for sk, sv in spearman_stats.items():
        if sk == "n":
            continue
        md.append(f"- `{sk}`: **{sv}**")
    md.append("")
    md.append("### 1.3 核心方法词与行为词（3 年总量、覆盖率与年度每千字密度）")
    md.append("")
    md.append("**核心方法词**")
    md.append("")
    md.append("| 词项 | 总次数 | 视频数 | 覆盖率 | 2024 /千字 | 2025 /千字 | 2026 /千字 | 全量 /千字 |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k, label in METHOD_KEYS:
        ls = lexicon_stats[k]
        md.append(f"| {label} | {ls['total']:,} | {ls['videos']} | {ls['video_pct']}% | {ls['year_per_1k']['2024']} | {ls['year_per_1k']['2025']} | {ls['year_per_1k']['2026']} | {ls['per_1k_all']} |")
    md.append("")
    md.append("**核心行为与语言信号词**")
    md.append("")
    md.append("| 词项 | 总次数 | 视频数 | 覆盖率 | 2024 /千字 | 2025 /千字 | 2026 /千字 | 全量 /千字 |")
    md.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for k, label in BEHAVIOR_KEYS:
        ls = lexicon_stats[k]
        md.append(f"| {label} | {ls['total']:,} | {ls['videos']} | {ls['video_pct']}% | {ls['year_per_1k']['2024']} | {ls['year_per_1k']['2025']} | {ls['year_per_1k']['2026']} | {ls['per_1k_all']} |")
    md.append("")
    md.append("### 1.4 交易计划年度演变（2024 / 2025 / 2026）")
    md.append("")
    md.append("| 指标 | 2024 | 2025 | 2026 | 全量 |")
    md.append("|---|---:|---:|---:|---:|")
    yrs = ["2024", "2025", "2026", "all"]
    md.append("| 视频数 | " + " | ".join(str(plan_evolution[y]["n_videos"]) for y in yrs) + " |")
    md.append("| 原始计划数 / 去重计划数 | " + " | ".join(f"{plan_evolution[y]['n_plans_raw']} / {plan_evolution[y]['n_plans_dedup']}" for y in yrs) + " |")
    md.append("| 每视频平均计划数 | " + " | ".join(str(plan_evolution[y]["plans_per_video_mean"]) for y in yrs) + " |")
    md.append("| 去重 A/B 可执行数 (条/视频) | " + " | ".join(f"{plan_evolution[y]['ab_dedup_count']} ({plan_evolution[y]['ab_per_video_mean']})" for y in yrs) + " |")
    md.append("| 双边情景视频 (同视频含多+空) | " + " | ".join(f"{plan_evolution[y]['dual_dir_videos']} ({plan_evolution[y]['dual_dir_pct']}%)" for y in yrs) + " |")
    md.append("| 单边偏多视频 | " + " | ".join(f"{plan_evolution[y]['single_long_videos']} ({plan_evolution[y]['single_long_pct']}%)" for y in yrs) + " |")
    md.append("| 单边偏空视频 | " + " | ".join(f"{plan_evolution[y]['single_short_videos']} ({plan_evolution[y]['single_short_pct']}%)" for y in yrs) + " |")
    md.append("| 仅观望/中性视频 | " + " | ".join(f"{plan_evolution[y]['neutral_only_videos']} ({plan_evolution[y]['neutral_only_pct']}%)" for y in yrs) + " |")
    md.append("| 多周期视频占比 | " + " | ".join(f"{plan_evolution[y]['multi_tf_videos']} ({plan_evolution[y]['multi_tf_pct']}%)" for y in yrs) + " |")
    md.append("| 止损价披露率 (raw) | " + " | ".join(f"{plan_evolution[y]['stop_price_raw_count']} ({plan_evolution[y]['stop_price_raw_pct']}%)" for y in yrs) + " |")
    md.append("| 目标价披露率 (raw) | " + " | ".join(f"{plan_evolution[y]['target_price_raw_count']} ({plan_evolution[y]['target_price_raw_pct']}%)" for y in yrs) + " |")
    md.append("")
    md.append("**策略家族 F1–F10 年度占比变化（基于去重 `setup_representative=True` 计划）**")
    md.append("")
    md.append("| 策略家族 | 2024 (n / %) | 2025 (n / %) | 2026 (n / %) | 全量 (n / %) |")
    md.append("|---|---:|---:|---:|---:|")
    for f in all_fams:
        md.append(
            f"| `{f}` | "
            + " | ".join(f"{plan_evolution[y]['family_dedup'][f]} ({plan_evolution[y]['family_dedup_pct'][f]}%)" for y in yrs)
            + " |"
        )
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 二、系统性数据质量审计")
    md.append("")
    md.append("### 2.1 `records.jsonl` 完整度审计")
    md.append("")
    md.append(f"- 总记录数：**{records_audit['total']}**")
    md.append(f"- 完整抽取记录：**{records_audit['full_count']} 条**（`{records_audit['full_chrono_range'][0]}..{records_audit['full_chrono_range'][1]}`，`{records_audit['full_date_range_utc'][0]}` ～ `{records_audit['full_date_range_utc'][1]}`）")
    md.append(f"- 仅元信息记录：**{records_audit['meta_only_count']} 条**（`{records_audit['meta_only_chrono_range'][0]}..{records_audit['meta_only_chrono_range'][1]}`，`{records_audit['meta_only_date_range_utc'][0]}` ～ `{records_audit['meta_only_date_range_utc'][1]}`）")
    md.append("")
    md.append("| 字段 | 全量 762 条非空 (n / %) | 完整 145 条非空 (n / %) |")
    md.append("|---|---:|---:|")
    for k, v in rec_field_coverage.items():
        md.append(f"| `{k}` | {v['present_all']} ({v['pct_all']}%) | {v['present_in_full_145']} ({v['pct_in_full_145']}%) |")
    md.append("")
    md.append("**补全优先级建议（针对 TB-001..TB-617 共 617 条元信息记录）**")
    md.append("")
    md.append(f"- 年份分布：`2024` {meta_only_years.get('2024', 0)} 条、`2025` {meta_only_years.get('2025', 0)} 条、`2026` {meta_only_years.get('2026', 0)} 条。")
    md.append(f"- 行情状态分布：`dump` {meta_only_regimes.get('dump', 0)}、`pump` {meta_only_regimes.get('pump', 0)}、`chop` {meta_only_regimes.get('chop', 0)}、`normal` {meta_only_regimes.get('normal', 0)}。")
    md.append(f"- **P0（最优先）**：含 A/B 可执行计划且处于 `dump/pump` 的高波动视频（先补全 **{meta_only_high_vol}** 条高波动视频中的 A/B 交集，再覆盖全部 **{meta_only_with_ab}** 条含 A/B 计划的元信息视频），以便将 `bias`/`conviction_overall` 过滤验证从 145 条扩展至 3 年全周期。")
    md.append("- **P1（次优先）**：补全 2025 全年和 2026-01..05 区间，优先打通最近 24 个月的连续样本。")
    md.append("- **P2（最后）**：补全其余 `chop/normal` 2024 年记录，完成 100% 语料对齐。")
    md.append("")
    md.append("### 2.2 `trade_plans.jsonl` 字段缺失与空值审计（N=3,653 原始 / 3,557 去重）")
    md.append("")
    md.append("| 字段 | 缺失/空值条数 | 占原始 3,653 比例 |")
    md.append("|---|---:|---:|")
    for k in [
        "trigger.level",
        "trigger.zone",
        "trigger.level_and_zone_both",
        "his_exit.stop_price",
        "his_exit.target_price",
        "entry_unspecified",
        "quote",
        "quote_ts_sec",
        "frames_empty",
        "level_selection.frame",
        "publish_spot",
        "setup_id",
    ]:
        mv = trade_plans_audit["missing"].get(k, {"count": 0, "pct": 0.0})
        md.append(f"| `{k}` | {mv['count']} | {mv['pct']}% |")
    md.append("")
    md.append(f"**去重结构异常（重要）**：`setup_representative == True` 共有 **{n_dedup} 条**，但 `setup_id` 去重后仅 **{len(setup_counts)} 个唯一值**，相差 **{trade_plans_audit['dup_representative_extra_rows']} 条**（涉及 {trade_plans_audit['n_dup_representative_setup_ids']} 个 `setup_id` 在多个记录中同时被标记为 `setup_representative=True`）。")
    md.append("")
    md.append("### 2.3 疑似异常点位检测（相对 `publish_spot` 偏离 > ±25% / ±50%）")
    md.append("")
    md.append(f"- 偏离 > ±25%：**{len(out25_plans)} 条计划 / {len(outliers_25)} 处字段**，分布：{dict(out25_by_field)}")
    md.append(f"- 偏离 > ±50%：**{len(out50_plans)} 条计划 / {len(outliers_50)} 处字段**，分布：{dict(out50_by_field)}")
    md.append("")
    md.append("偏离幅度 Top 15 案例：")
    md.append("")
    md.append("| `plan_id` | `batch` | 日期 | 字段 | 抽取价 | `publish_spot` | 偏离 % | 家族 | 周期 |")
    md.append("|---|---|---|---|---:|---:|---:|---|---|")
    for o in out25_sorted[:15]:
        md.append(f"| `{o['plan_id']}` | {o['batch_id']} | {o['published_date_utc']} | `{o['field']}` | {o['value']} | {o['publish_spot']} | {o['dev_pct']}% | `{o['playbook_family']}` | {o['timeframe']} |")
    md.append("")
    md.append("### 2.4 缺帧记录详情（`frames` 为空）")
    md.append("")
    if not missing_frame_records:
        md.append("无缺帧记录。")
    else:
        md.append(f"共 **{len(missing_frame_records)} 条**记录缺少 `frames`：")
        md.append("")
        md.append("| `plan_id` | `chrono_id` | `batch` | 日期 | 家族 | 方向 | `rep` | `quote_ts_sec` | `level_selection.frame` | Grade |")
        md.append("|---|---|---|---|---|---|---|---:|---|---|")
        for r in missing_frame_records:
            md.append(f"| `{r['plan_id']}` | {r['chrono_id']} | {r['batch_id']} | {r['published_date_utc']} | `{r['playbook_family']}` | `{r['direction']}` | {r['setup_representative']} | {r['quote_ts_sec']} | `{r['level_selection_frame']}` | {r['grade']} |")
    md.append("")
    md.append("### 2.5 方向与策略家族潜在冲突检测")
    md.append("")
    md.append(f"- **硬冲突（多头家族标空头方向 / 空头家族标多头方向）**：共 **{len(hard_conflicts)} 条**（{dict(Counter(c['conflict_type'] for c in hard_conflicts))}）")
    md.append(f"  - 按家族分布：{dict(Counter(c['playbook_family'] for c in hard_conflicts))}")
    md.append(f"- **软异常（方向性家族标 `neutral/no_trade/none/range/both/unclear/fade_edges`）**：共 **{len(soft_conflicts)} 条**（{dict(Counter(c['playbook_family'] for c in soft_conflicts))}）")
    md.append("")
    if hard_conflicts:
        md.append("硬冲突案例（前 20 条）：")
        md.append("")
        md.append("| `plan_id` | `batch` | 日期 | 家族 | `playbook_type` | `direction` | `rep` | 冲突类型 |")
        md.append("|---|---|---|---|---|---|---|---|")
        for c in hard_conflicts[:20]:
            md.append(f"| `{c['plan_id']}` | {c['batch_id']} | {c['published_date_utc']} | `{c['playbook_family']}` | `{c['playbook_type']}` | `{c['direction']}` | {c['setup_representative']} | `{c['conflict_type']}` |")
    md.append("")
    md.append("### 2.6 高频重复 `setup_id` Top 15")
    md.append("")
    md.append("| # | `setup_id` | 原始条数 | `rep=True` 条数 | 日期范围 | 批次 | 家族 |")
    md.append("|---:|---|---:|---:|---|---|---|")
    for idx, s in enumerate(top_15_setups, 1):
        md.append(f"| {idx} | `{s['setup_id']}` | {s['count']} | {s['rep_count']} | {s['date_min']}..{s['date_max']} | {','.join(s['batches'])} | {','.join(s['families'])} |")
    md.append("")
    md.append("### 2.7 批次一致性审计（B01..B38）")
    md.append("")
    md.append(f"- IQR 正常区间：`plans_per_video` ∈ `[{ppv_lo}, {ppv_hi}]`；`ab_per_video` ∈ `[{abv_lo}, {abv_hi}]`。")
    md.append(f"- 标记为离群/需关注批次：**{len(outlier_batches)} 个**")
    for ob in outlier_batches:
        md.append(f"  - `{ob['batch_id']}`: " + "；".join(ob["reasons"]))
    md.append("")
    md.append("| 批次 | 日期范围 | 视频 | 原始计划 | 去重 | 计划/视频 | A/B | A/B/视频 | `quote%` | `ts%` | `frames%` | `ls.frame%` | >25%偏离 | 硬冲突 |")
    md.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for b in batch_rows:
        md.append(
            f"| `{b['batch_id']}` | {b['date_min']}..{b['date_max']} | {b['n_videos']} | {b['n_plans_raw']} | {b['n_plans_dedup']} | "
            f"{b['plans_per_video']} | {b['ab_dedup']} | {b['ab_per_video']} | {b['quote_cov_pct']}% | {b['ts_cov_pct']}% | "
            f"{b['frames_cov_pct']}% | {b['ls_frame_cov_pct']}% | {b['outlier_25_hits']} | {b['hard_conflicts']} |"
        )
    md.append("")

    OUT_MD.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"OK: wrote {OUT_JSON.relative_to(ROOT)} and {OUT_MD.relative_to(ROOT)}")
    print(f"Videos: {overall_corpus['n_videos']}, Missing transcripts: {len(missing_transcripts)}")
    print(f"Plans: {n_raw} raw / {n_dedup} rep / {len(setup_counts)} distinct setup_id")
    print(f"Missing frames: {len(missing_frame_records)}, >25% outlier plans: {len(out25_plans)}, >50%: {len(out50_plans)}")
    print(f"Hard conflicts: {len(hard_conflicts)}, Soft conflicts: {len(soft_conflicts)}, Outlier batches: {len(outlier_batches)}")


if __name__ == "__main__":
    main()
