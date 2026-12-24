#!/usr/bin/env python3
"""Build compact GitHub Pages JSON for the static trading dashboard.

Reads only:
  - market/bybit_BTCUSDT_perp_15m.csv
  - reports/canonical/trade_plans_cleaned.jsonl
  - reports/canonical/video_macro_bias_762.jsonl
  - reports/canonical/mining_catalog.json
  - index/video_manifest.csv

Writes only under docs/data/. Repo root is derived from __file__.
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
import os
import re
from collections import defaultdict
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
PLANS_PATH = os.path.join(REPO_ROOT, "reports", "canonical", "trade_plans_cleaned.jsonl")
MACRO_PATH = os.path.join(REPO_ROOT, "reports", "canonical", "video_macro_bias_762.jsonl")
CATALOG_PATH = os.path.join(REPO_ROOT, "reports", "canonical", "mining_catalog.json")
MANIFEST_PATH = os.path.join(REPO_ROOT, "index", "video_manifest.csv")
OUT_DIR = os.path.join(REPO_ROOT, "docs", "data")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
FUNDING_RATE_8H = 0.0001
FUNDING_STEP_MS = 8 * 3_600_000
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030
TRIG_BARS_1H = 168
HOLD_BARS_1H = 72
STEP_1H_MS = 3_600_000

FAMILY_ZH = {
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

FAMILY_CODE = {
    "F1_sweep_reclaim_long": "F1",
    "F2_support_pullback_long": "F2",
    "F3_reclaim_level_long": "F3",
    "F4_resistance_short": "F4",
    "F5_range_fade": "F5",
    "F6_breakdown_continuation": "F6",
    "F7_exit_target_management": "F7",
    "F8_bias_filter_scenario": "F8",
    "F9_breakout_continuation_long": "F9",
    "F10_post_sweep_followthrough": "F10",
}

PATH_RE = re.compile(
    r"(/Users/[^\s\"']+|raw/(?:keyframes|ocr|meta|transcripts)[^\s\"']*|"
    r"[A-Za-z]:\\[^\s\"']+|\.jpg|\.png|\.jpeg)",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
YT_ID_RE = re.compile(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})")


def parse_iso_ms(s: str) -> int:
    return int(dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() * 1000)


def parse_float(x) -> Optional[float]:
    if x is None or x == "":
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    if v != v or v <= 0:
        return None
    return v


def r1(x: Optional[float]) -> Optional[float]:
    if x is None:
        return None
    return round(float(x) + 0.0, 1)


def r4(x: Optional[float]) -> Optional[float]:
    if x is None:
        return None
    return round(float(x) + 0.0, 4)


def family_code(raw: str) -> str:
    if not raw:
        return "F8"
    if raw in FAMILY_CODE:
        return FAMILY_CODE[raw]
    m = re.match(r"(F(?:10|[1-9]))", raw)
    return m.group(1) if m else "F8"


def canon_dir(raw: str) -> str:
    d = (raw or "").strip().lower()
    if d in ("long", "long_bias", "long_small", "pullback_then_long"):
        return "long" if d == "long" else d
    if d in ("short", "short_bias", "short_scenario", "bearish_continuation", "down_target"):
        return "short" if d == "short" else d
    if d in ("neutral", "no_trade", "none", "range", "both", "unclear", "fade_edges"):
        return d
    if d in ("exit_long", "exit_short", "take_profit", "short_management"):
        return d
    return d or "none"


def infer_grade(trig: Optional[float], stop: Optional[float], target: Optional[float], kind: str) -> str:
    k = (kind or "").strip().lower()
    if trig is None:
        if k in ("unquant", "pattern_unquant", "zone_hold_divergence_unquant", "volume", "divergence"):
            return "D"
        return "C"
    if k in ("scenario", "scenario_either"):
        return "C"
    if stop is not None and target is not None:
        return "A"
    if stop is not None or target is not None:
        return "B1"
    return "B2"


def clip_structure(text: str) -> str:
    s = (text or "").replace("\n", " ").strip()
    s = PATH_RE.sub("", s)
    s = EMAIL_RE.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > 80:
        s = s[:79] + "…"
    return s


def public_youtube_url(url: str, video_id: str) -> str:
    vid = video_id
    if url:
        m = YT_ID_RE.search(url)
        if m:
            vid = m.group(1)
    return "https://www.youtube.com/watch?v=%s" % vid


def dump_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        f.write("\n")


def load_15m(path: str):
    ts, o, h, l, c = [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ts.append(int(r["open_time_ms"]))
            o.append(float(r["open"]))
            h.append(float(r["high"]))
            l.append(float(r["low"]))
            c.append(float(r["close"]))
    return ts, o, h, l, c


def resample(ts15, o15, h15, l15, c15, step_ms: int, expected_sub: int):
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


def candles_payload(ts, o, h, l, c) -> List[list]:
    out = []
    for i in range(len(ts)):
        out.append([
            ts[i] // 1000,
            r1(o[i]),
            r1(h[i]),
            r1(l[i]),
            r1(c[i]),
        ])
    return out


def funding_count(entry_ts_ms: int, exit_ts_ms: int) -> int:
    if exit_ts_ms <= entry_ts_ms:
        return 0
    return (exit_ts_ms // FUNDING_STEP_MS) - (entry_ts_ms // FUNDING_STEP_MS)


def empty_bt(reason: str) -> dict:
    return {
        "triggered": False,
        "entry_ts": None,
        "entry": None,
        "sl": None,
        "tp": None,
        "exit_ts": None,
        "exit": None,
        "net_r": None,
        "reason": reason,
    }


def sim_f1_f4_1h(bars, pub_ms: int, lvl: float, family: str) -> dict:
    ts, o, h, l, c = bars
    n = len(ts)
    start_idx = bisect.bisect_right(ts, pub_ms)
    if start_idx >= n - 2:
        return empty_bt("no_bars")
    direction = "long" if family == "F1" else "short"
    if direction == "long":
        if o[start_idx] < lvl * 0.985:
            return empty_bt("skip_far")
        entry_idx = sweep_ext = None
        end_trig = min(n - 1, start_idx + TRIG_BARS_1H)
        for i in range(start_idx, end_trig):
            if c[i] >= lvl:
                lo_win = min(l[max(start_idx, i - 3):i + 1])
                if lo_win < lvl and lo_win >= lvl * (1.0 - MAX_SWEEP_DIP):
                    entry_idx, sweep_ext = i, lo_win
                    break
    else:
        if o[start_idx] > lvl * 1.015:
            return empty_bt("skip_far")
        entry_idx = sweep_ext = None
        end_trig = min(n - 1, start_idx + TRIG_BARS_1H)
        for i in range(start_idx, end_trig):
            if c[i] <= lvl:
                hi_win = max(h[max(start_idx, i - 3):i + 1])
                if hi_win > lvl and hi_win <= lvl * (1.0 + MAX_SWEEP_DIP):
                    entry_idx, sweep_ext = i, hi_win
                    break
    if entry_idx is None:
        return empty_bt("no_trigger")

    entry = c[entry_idx]
    raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
    if raw_dist <= 0:
        return empty_bt("bad_sweep")
    if raw_dist < 0.008 or raw_dist > 0.025:
        raw_dist = 0.015
    stop_dist = raw_dist + BUF_PCT
    if direction == "long":
        sl = entry * (1.0 - stop_dist)
        tp = entry * (1.0 + TP_R * stop_dist)
    else:
        sl = entry * (1.0 + stop_dist)
        tp = entry * (1.0 - TP_R * stop_dist)

    end_hold = min(n, entry_idx + 1 + HOLD_BARS_1H)
    if end_hold <= entry_idx + 1:
        return empty_bt("no_hold_bars")
    exit_idx = end_hold - 1
    exit_px = c[exit_idx]
    reason = "time"
    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if l[j] <= sl:
                exit_idx, exit_px, reason = j, sl, "sl"
                break
            if h[j] >= tp:
                exit_idx, exit_px, reason = j, tp, "tp"
                break
        else:
            if h[j] >= sl:
                exit_idx, exit_px, reason = j, sl, "sl"
                break
            if l[j] <= tp:
                exit_idx, exit_px, reason = j, tp, "tp"
                break

    entry_ts = ts[entry_idx] + STEP_1H_MS
    exit_ts = ts[exit_idx] + STEP_1H_MS
    gross_pct = ((exit_px - entry) / entry) if direction == "long" else ((entry - exit_px) / entry)
    exit_cost = MAKER_COST if reason == "tp" else TAKER_COST
    sign = 1.0 if direction == "long" else -1.0
    fund_cost_pct = funding_count(entry_ts, exit_ts) * FUNDING_RATE_8H * sign
    net_pct = gross_pct - TAKER_COST - exit_cost - fund_cost_pct
    return {
        "triggered": True,
        "entry_ts": entry_ts // 1000,
        "entry": r1(entry),
        "sl": r1(sl),
        "tp": r1(tp),
        "exit_ts": exit_ts // 1000,
        "exit": r1(exit_px),
        "net_r": r4(net_pct / stop_dist),
        "reason": reason,
    }


def load_jsonl(path: str) -> List[dict]:
    rows = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def slim_metrics(metrics):
    if not isinstance(metrics, dict):
        return metrics
    keep = {}
    for k, v in metrics.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            keep[k] = v
        elif isinstance(v, dict):
            nested = slim_metrics(v)
            if nested:
                keep[k] = nested
        elif isinstance(v, list) and v and all(isinstance(x, (str, int, float, bool)) or x is None for x in v):
            keep[k] = v
    return keep


def slim_tier_item(item: dict) -> dict:
    out = {
        "id": item.get("id"),
        "name": item.get("name"),
        "module": item.get("module"),
        "conclusion": item.get("conclusion"),
        "metrics": slim_metrics(item.get("metrics") or {}),
        "limitations": item.get("limitations"),
    }
    return out


def slim_overview(ov: dict) -> dict:
    corpus = dict(ov.get("corpus") or {})
    corpus.pop("source", None)
    fam_clean = dict(ov.get("family_clean_counts") or {})
    fam_clean.pop("source", None)
    return {
        "corpus": corpus,
        "family_dedup_counts": ov.get("family_dedup_counts"),
        "family_clean_counts": fam_clean,
        "research_window": ov.get("research_window"),
        "inventory_counts": ov.get("inventory_counts"),
    }


def slim_verdicts(rows: List[dict]) -> List[dict]:
    out = []
    for r in rows:
        out.append({
            "family": r.get("family"),
            "verdict": r.get("verdict"),
            "summary": r.get("summary"),
            "key_metrics": r.get("key_metrics"),
        })
    return out


def assert_safe_text(blob: str, label: str) -> None:
    if "/Users/" in blob:
        raise SystemExit("forbidden local path in %s" % label)
    if "raw/keyframes" in blob or ".jpg" in blob:
        raise SystemExit("forbidden screenshot path in %s" % label)
    if EMAIL_RE.search(blob):
        raise SystemExit("forbidden email in %s" % label)


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)

    ts15, o15, h15, l15, c15 = load_15m(MKT_PATH)
    bars_1h = resample(ts15, o15, h15, l15, c15, 3_600_000, 4)
    bars_4h = resample(ts15, o15, h15, l15, c15, 14_400_000, 16)
    bars_1d = resample(ts15, o15, h15, l15, c15, 86_400_000, 96)

    dump_json(os.path.join(OUT_DIR, "candles_1d.json"), candles_payload(*bars_1d))
    dump_json(os.path.join(OUT_DIR, "candles_4h.json"), candles_payload(*bars_4h))
    dump_json(os.path.join(OUT_DIR, "candles_1h.json"), candles_payload(*bars_1h))

    manifest = {}
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            manifest[r["video_id"]] = r

    macro_by_cid = {}
    for r in load_jsonl(MACRO_PATH):
        macro_by_cid[r["chrono_id"]] = r

    plans_out = []
    n_bt = 0
    n_trig = 0
    for p in load_jsonl(PLANS_PATH):
        fam = family_code(p.get("family_clean") or p.get("playbook_family") or "")
        trig_obj = p.get("trigger") or {}
        ls = p.get("level_selection") or {}
        he = p.get("his_exit") or {}
        trig = parse_float(trig_obj.get("level"))
        if trig is None:
            trig = parse_float(ls.get("price"))
        his_sl = parse_float(he.get("stop_price"))
        his_tp = parse_float(he.get("target_price"))
        grade = infer_grade(trig, his_sl, his_tp, trig_obj.get("kind") or "")
        cid = p["chrono_id"]
        mf = macro_by_cid.get(cid) or {}
        man = manifest.get(p["video_id"]) or {}
        pub_ms = parse_iso_ms(p["published_at_utc"])
        title = man.get("title") or p.get("title") or ""
        title = EMAIL_RE.sub("", PATH_RE.sub("", title)).strip()
        structure = clip_structure(ls.get("structure") or "")
        url = public_youtube_url(p.get("url") or man.get("url") or "", p["video_id"])
        ts_sec = p.get("quote_ts_sec")
        try:
            ts_sec = int(ts_sec) if ts_sec is not None else 0
        except (TypeError, ValueError):
            ts_sec = 0
        if ts_sec < 0:
            ts_sec = 0

        bt = None
        executable = (
            fam in ("F1", "F4")
            and grade in ("A", "B1", "B2")
            and trig is not None
            and not bool(p.get("is_tp_only"))
        )
        if executable:
            bt = sim_f1_f4_1h(bars_1h, pub_ms, trig, fam)
            n_bt += 1
            if bt.get("triggered"):
                n_trig += 1

        rec = {
            "plan_id": p["plan_id"],
            "chrono_id": cid,
            "video_id": p["video_id"],
            "pub_ts": pub_ms // 1000,
            "date": p.get("published_date_utc") or man.get("published_date_utc"),
            "title": title,
            "url": url,
            "ts_sec": ts_sec,
            "family": fam,
            "family_zh": FAMILY_ZH[fam],
            "playbook_type": p.get("playbook_type") or "",
            "dir": canon_dir(p.get("direction_clean") or p.get("direction") or ""),
            "grade": grade,
            "trig": r1(trig) if trig is not None else None,
            "his_sl": r1(his_sl) if his_sl is not None else None,
            "his_tp": r1(his_tp) if his_tp is not None else None,
            "macro_bias": mf.get("macro_bias") or "neutral",
            "bias_source": mf.get("bias_source") or "none",
            "structure": structure,
            "rep": bool(p.get("rep_clean")),
            "is_tp_only": bool(p.get("is_tp_only")),
            "bt": bt,
        }
        plans_out.append(rec)

    dump_json(os.path.join(OUT_DIR, "plans_all.json"), plans_out)

    catalog = json.load(open(CATALOG_PATH, "r", encoding="utf-8"))
    summary = {
        "title": catalog.get("title"),
        "generated_date": catalog.get("generated_date"),
        "overview": slim_overview(catalog.get("overview") or {}),
        "family_final_verdicts": slim_verdicts(catalog.get("family_final_verdicts") or []),
        "tier1": [slim_tier_item(x) for x in catalog.get("tier1") or []],
        "tier2": [slim_tier_item(x) for x in catalog.get("tier2") or []],
        "tier3": [slim_tier_item(x) for x in catalog.get("tier3") or []],
        "tier4": [slim_tier_item(x) for x in catalog.get("tier4") or []],
    }
    n_entries = sum(len(summary[k]) for k in ("tier1", "tier2", "tier3", "tier4"))
    if n_entries != 79:
        raise SystemExit("catalog entries != 79: %d" % n_entries)
    dump_json(os.path.join(OUT_DIR, "catalog_summary.json"), summary)

    for fn in (
        "candles_1d.json",
        "candles_4h.json",
        "candles_1h.json",
        "plans_all.json",
        "catalog_summary.json",
    ):
        path = os.path.join(OUT_DIR, fn)
        blob = open(path, "r", encoding="utf-8").read()
        json.loads(blob)
        assert_safe_text(blob, fn)
        size = os.path.getsize(path)
        if size >= 10 * 1024 * 1024:
            raise SystemExit("%s too large: %d" % (fn, size))
        print("%s  %d bytes" % (fn, size))

    print("plans_all.json count=%d  executable_bt=%d  triggered=%d" % (len(plans_out), n_bt, n_trig))
    print("candles 1d/4h/1h = %d / %d / %d" % (len(bars_1d[0]), len(bars_4h[0]), len(bars_1h[0])))


if __name__ == "__main__":
    main()
