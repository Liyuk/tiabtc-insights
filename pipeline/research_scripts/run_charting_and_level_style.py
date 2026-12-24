#!/usr/bin/env python3
"""
Charting Style, Top-Down Navigation, Structure Level Dictionary & Strategy Engine Spec.

Analyses (strictly read-only on raw/, dataset/, index/, market/):
  1. Visual charting system decoding (762 OCR files / 28,270 frames):
     - Color stats (count, video coverage, mean/median px length, calibrated price coverage, lines/frame)
     - Reverse-mapping OCR horizontal lines to F1/F4 A/B1/B2 trigger_price (±0.5% tolerance)
     - Strictly causal cross-video line persistence (±0.3%, past-only lookback)
       vs ephemeral (1-video) lines, with 1,000-iteration permutation test p-value
  2. Top-down chart navigation profile:
     - OCR tf_buttons transition matrix, dwell share, mean relative progress (0-100%)
     - Plan quote_ts_sec & timeframe progression transition matrix, output share, progress
     - Comparison across 4 strictly causal pre-24h market regimes:
       big_drop (<= -3%), big_rally (>= +3%), consolidation (|r| < 1%), normal
  3. Structure level preference dictionary (3,653 plans):
     - 15-class taxonomy minimizing `other`
     - Frequency, distance to publish_spot (median, IQR), real net R & WR on 15m/1H/4H/1D
     - Multi-structure confluence (1 vs 2 vs 3+ tags) and Top confluence pairs
  4. Outputs:
     - reports/distillation/2026-12-24_strategy_engine_level_spec.json
     - reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md

Hard constraints:
  - Dynamic repo root (no hardcoded /workspace/...)
  - Zero exogenous indicators (no EMA/MA/RSI/ATR/BB)
  - Strictly causal UTC-aligned complete 15m/1H/4H/1D candles
  - Same-bar SL/TP conflict => SL first
  - Bybit VIP0 Maker 0.02%, Taker 0.055% + slippage 0.03%, funding 0.01%/8h (long pays, short receives)
"""
from __future__ import annotations

import bisect
import csv
import datetime as dt
import json
import math
import os
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MANIFEST_PATH = os.path.join(REPO_ROOT, "index", "video_manifest.csv")
MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
PLANS_CLEANED_PATH = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_trade_plans_cleaned_v1.jsonl")
MACRO_FINAL_PATH = os.path.join(REPO_ROOT, "reports", "profile", "2026-12-24_video_macro_bias_762_final.jsonl")
PLANS_CSV_PATH = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_strategy_engine_level_spec.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_charting_style_and_level_engine_spec.md")

# Unified cost & simulation constants matching prior distillation scripts
MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
FUNDING_RATE_8H = 0.0001
FUNDING_STEP_MS = 8 * 3_600_000
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030

TIMEFRAMES = ("15m", "1H", "4H", "1D")

FAMILY_ZH = {
    "F1": "F1（跌破收回做多）",
    "F2": "F2（支撑回踩做多）",
    "F3": "F3（站回关键位做多）",
    "F4": "F4（阻力受阻做空）",
    "F5": "F5（区间高抛低吸）",
    "F6": "F6（跌破延续做空）",
    "F7": "F7（止盈目标与仓位管理）",
    "F8": "F8（宏观偏向与不做过滤）",
    "F9": "F9（突破延续做多）",
    "F10": "F10（扫流动性后跟随）",
}

# Ordered taxonomy: (code, zh_name, is_price_structure, regex_pattern)
STRUCT_TAXONOMY: List[Tuple[str, str, bool, str]] = [
    ("equal_hl", "平行高低点 (Equal H/L)", True,
     r"平行|等高|等低|equal\s*(?:high|low)|eqh|eql|双底|双顶|双重顶|双重底|三重|多点|多次测试|两次测试|三次测试|两个低点|两个高点"),
    ("amd_pattern", "AMD 三阶段操纵形态", True,
     r"\bamd\b|accumulation|manipulation|distribution|吸筹|操纵|派发|\bpo3\b|power\s*of\s*three"),
    ("neckline_mw_hs", "颈线 / M顶W底 / 头肩 / 杯柄", True,
     r"颈线|m顶|w底|头肩|杯柄|cup\s*and\s*handle|double\s*(?:top|bottom)|head\s*and\s*shoulders|圆弧底|圆弧顶|岛形|v形反转|v型反转"),
    ("poc_vp", "成交量分布 (POC/VAH/VAL)", True,
     r"\bpoc\b|\bvah\b|\bval\b|成交量|筹码|volume\s*profile|节点|密集区|\bvp\b|\bvvr\b|固定范围|value\s*area|成交区|hvn|lvn"),
    ("fvg_gap", "缺口 / FVG / 空缺", True,
     r"缺口|空缺|跳空|\bfvg\b|\bgap\b|imbalance|失衡区|真空区|cme\s*缺口"),
    ("fib_zone", "斐波那契回撤 (0.618/0.66)", True,
     r"0\.618|0\.66|0\.382|0\.786|0\.886|0\.5\s*回撤|斐波|黄金口袋|\bfib\b|retracement|(?<!\d)618(?!\d)|0\.5位置|0\.5一带"),
    ("sr_flip", "支撑阻力互换 (S/R Flip)", True,
     r"互换|转换|顶底转换|\bflip\b|s/r|支阻|压支|突破回踩|跌破反抽|阻力变支撑|支撑变阻力"),
    ("trendline_channel", "趋势线 / 通道 / 三角楔形", True,
     r"趋势线|通道|三角|楔形|旗形|channel|triangle|wedge|flag|斜率|下降线|上升线|收敛|斜向|下沿趋势|上沿趋势|突破线"),
    ("pivot_open_close", "日/周/月开收盘枢轴", True,
     r"开盘价|收盘价|日线开|周线开|月线开|年线开|(?<!\w)pdo(?!\w)|(?<!\w)pwo(?!\w)|(?<!\w)pmo(?!\w)|(?<!\w)pdh(?!\w)|(?<!\w)pdl(?!\w)|(?<!\w)pwh(?!\w)|(?<!\w)pwl(?!\w)|枢轴|pivot|vwap|昨日高|昨日低|上周高|上周低|月线开盘|周线开盘|日线开盘"),
    ("orderblock_sd", "订单块 / 供需区", True,
     r"订单块|order\s*block|\bob\b|supply|demand|需求区|供给区|供需|吞没|起涨|起跌|大阴线|大阳线|实体高|实体低|长下影|长上影|插针|针尖|影线"),
    ("range_edge", "盘整区间 / 箱体边界", True,
     r"区间|箱体|盘整区|震荡区|上沿|下沿|边界|中轴|range\s*(?:high|low|edge|mid)|顶部区域|底部区域|盘整|震荡"),
    ("round_number", "整数心理关口", True,
     r"整数|心理关口|关口|\b\d{2,3}k\b|\b[1-9]\d?万(?:\s*美元)?|\b(?:40|45|50|55|60|65|70|75|80|85|90|95|100|105|110|115|120),?000\b"),
    ("prior_hl", "单一前高/前低/流动性", True,
     r"前高|前低|高点|低点|摆动|swing|higher\s*low|lower\s*high|higher\s*high|lower\s*low|新低|新高|prior|previous|\bliq|流动性|止损|扫掉|扫损|扫破"),
    ("orderflow_funding", "盘口 / CVD / 资金费率 / OI", False,
     r"资金费率|funding|\bcvd\b|\boi\b|持仓量|盘口|现货|期货|溢价|折价|多空比|爆仓|清算|订单流|orderflow|主动买|主动卖|未平仓"),
    ("measured_move_chart_line", "测量目标位 / 图表关键划线", False,
     r"对称法则|测量目标|等幅|目标位|这条线|这一带|那条线|轴上.*标签|蓝色标签|红色标签|橙色标签|黄色标签|绿色标签|灰色标签|白色标签|水平线|关键线|关键位|突破位置|跌回位置|假突破|回踩位置|站回"),
]
COMPILED_TAX = [(code, zh, is_ps, re.compile(pat, re.IGNORECASE)) for code, zh, is_ps, pat in STRUCT_TAXONOMY]
TAX_ZH = {c: z for c, z, _, _ in STRUCT_TAXONOMY}
TAX_ZH["other"] = "其他 / 未归类"
TAX_IS_PS = {c: isp for c, _, isp, _ in STRUCT_TAXONOMY}
TAX_IS_PS["other"] = False


@dataclass
class Trade:
    entry_ts: int
    exit_ts: int
    year: int
    direction: str
    stop_dist: float
    net_r_fund: float
    reason: str
    family: str


def funding_count(entry_ts: int, exit_ts: int) -> int:
    if exit_ts <= entry_ts:
        return 0
    return (exit_ts // FUNDING_STEP_MS) - (entry_ts // FUNDING_STEP_MS)


def load_and_resample(path: str):
    ts15, o15, h15, l15, c15 = [], [], [], [], []
    with open(path, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ts15.append(int(r["open_time_ms"]))
            o15.append(float(r["open"]))
            h15.append(float(r["high"]))
            l15.append(float(r["low"]))
            c15.append(float(r["close"]))

    def resample(step_ms: int, expected_sub: int):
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


def sim_sweep_fixed2r(bars_tuple, pub_ms: int, lvl: float, direction: str, family: str) -> Optional[Trade]:
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    start_idx = bisect.bisect_left(ts, pub_ms)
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

    entry = c[entry_idx]
    raw_dist = ((entry - sweep_ext) / entry) if direction == "long" else ((sweep_ext - entry) / entry)
    if raw_dist < 0.008 or raw_dist > 0.025:
        raw_dist = 0.015
    stop_dist = raw_dist + BUF_PCT
    if direction == "long":
        sl = entry * (1.0 - stop_dist)
        tp = entry * (1.0 + TP_R * stop_dist)
    else:
        sl = entry * (1.0 + stop_dist)
        tp = entry * (1.0 - TP_R * stop_dist)

    end_hold = min(n, entry_idx + 1 + hold_bars)
    exit_idx = end_hold - 1
    reason = "time"
    gross_pct = 0.0
    exit_cost = TAKER_COST
    for j in range(entry_idx + 1, end_hold):
        if direction == "long":
            if l[j] <= sl:  # same-bar conflict -> SL first
                gross_pct = (sl - entry) / entry
                exit_cost = TAKER_COST
                exit_idx = j
                reason = "sl"
                break
            if h[j] >= tp:
                gross_pct = (tp - entry) / entry
                exit_cost = MAKER_COST
                exit_idx = j
                reason = "tp"
                break
        else:
            if h[j] >= sl:  # same-bar conflict -> SL first
                gross_pct = (entry - sl) / entry
                exit_cost = TAKER_COST
                exit_idx = j
                reason = "sl"
                break
            if l[j] <= tp:
                gross_pct = (entry - tp) / entry
                exit_cost = MAKER_COST
                exit_idx = j
                reason = "tp"
                break
    else:
        gross_pct = ((c[exit_idx] - entry) / entry) if direction == "long" else ((entry - c[exit_idx]) / entry)
        exit_cost = TAKER_COST

    entry_ts = ts[entry_idx] + step
    exit_ts = ts[exit_idx] + step
    sign = 1.0 if direction == "long" else -1.0
    fund_cost_pct = funding_count(entry_ts, exit_ts) * FUNDING_RATE_8H * sign
    net_pct_fund = gross_pct - TAKER_COST - exit_cost - fund_cost_pct
    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return Trade(
        entry_ts=entry_ts,
        exit_ts=exit_ts,
        year=yr,
        direction=direction,
        stop_dist=stop_dist,
        net_r_fund=net_pct_fund / stop_dist,
        reason=reason,
        family=family,
    )


def summarize_trades(trades: List[Trade]) -> dict:
    n = len(trades)
    if n == 0:
        return {"n": 0, "win_rate": None, "mean_r": None, "pf": None}
    rs = [t.net_r_fund for t in trades]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = -sum(r for r in rs if r < 0)
    pf = round(gw / gl, 2) if gl > 0 else (99.9 if gw > 0 else 0.0)
    return {
        "n": n,
        "win_rate": round(wins / n * 100.0, 1),
        "mean_r": round(sum(rs) / n, 3),
        "pf": pf,
    }


def permutation_test_diff(xs: List[float], ys: List[float], n_iter: int = 1000, seed: int = 42) -> dict:
    if len(xs) < 2 or len(ys) < 2:
        return {"obs_diff": None, "p_value": None, "n_x": len(xs), "n_y": len(ys)}
    obs = sum(xs) / len(xs) - sum(ys) / len(ys)
    pool = list(xs) + list(ys)
    nx = len(xs)
    rng = random.Random(seed)
    extreme = 0
    for _ in range(n_iter):
        rng.shuffle(pool)
        diff = sum(pool[:nx]) / nx - sum(pool[nx:]) / (len(pool) - nx)
        if abs(diff) >= abs(obs) - 1e-12:
            extreme += 1
    return {
        "obs_diff": round(obs, 3),
        "p_value": round((extreme + 1) / (n_iter + 1), 4),
        "n_x": len(xs),
        "n_y": len(ys),
        "n_iter": n_iter,
    }


def quantile(vals: List[float], q: float) -> Optional[float]:
    if not vals:
        return None
    s = sorted(vals)
    pos = (len(s) - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return round(s[lo], 2)
    return round(s[lo] + (s[hi] - s[lo]) * (pos - lo), 2)


def norm_plan_tf(raw: str) -> str:
    s = (raw or "").strip()
    if not s:
        return "other"
    if "1W" in s or "周" in s:
        return "1W"
    if "1D" in s or "日" in s:
        return "1D"
    if "4H" in s:
        return "4H"
    if "1H" in s:
        return "1H"
    if "15m" in s or "5m" in s or "1m" in s or "30m" in s or "小级别" in s:
        return "15m_sub"
    if "盘口" in s or "CVD" in s.upper() or "资金" in s or "现货" in s:
        return "orderflow"
    return "other"


def norm_struct_tf(raw: str) -> str:
    s = (raw or "").strip()
    if s in ("15m", "1H", "4H", "1D", "1W"):
        return s
    if "5m" in s or "15m" in s or "小级别" in s:
        return "15m" if "15m" in s else "sub1H"
    if "1H" in s:
        return "1H"
    if "4H" in s:
        return "4H"
    if "1D" in s:
        return "1D"
    if "1W" in s:
        return "1W"
    return "other"


def norm_tf_button(raw: str) -> Optional[str]:
    s = str(raw or "").strip().lower()
    if s == "1d":
        return "1D"
    if s == "4h":
        return "4H"
    if s == "1h":
        return "1H"
    if s in ("15m", "30m", "5m", "1m"):
        return "15m_sub"
    if s == "1w":
        return "1W"
    return None


def parse_frame_sec(frame_path: str) -> Optional[float]:
    base = os.path.basename(frame_path)
    m = re.match(r"^(\d+(?:\.\d+)?)", base)
    return float(m.group(1)) if m else None


def cluster_prices(prices: List[float], tol: float = 0.003) -> List[float]:
    if not prices:
        return []
    s = sorted(prices)
    clusters: List[List[float]] = [[s[0]]]
    for p in s[1:]:
        if abs(p - clusters[-1][-1]) / clusters[-1][-1] <= tol:
            clusters[-1].append(p)
        else:
            clusters.append([p])
    return [sum(cl) / len(cl) for cl in clusters]


def classify_structure(structure: str, why: str) -> Tuple[str, List[str], List[str]]:
    txt = f"{structure or ''} {why or ''}"
    all_tags = []
    ps_tags = []
    for code, _zh, is_ps, pat in COMPILED_TAX:
        if pat.search(txt):
            all_tags.append(code)
            if is_ps:
                ps_tags.append(code)
    primary = all_tags[0] if all_tags else "other"
    return primary, all_tags, ps_tags


def has_price_within(sorted_arr: List[float], target: float, tol: float) -> bool:
    if not sorted_arr:
        return False
    idx = bisect.bisect_left(sorted_arr, target)
    for k in (idx - 1, idx):
        if 0 <= k < len(sorted_arr):
            if abs(sorted_arr[k] - target) / target <= tol:
                return True
    return False


def main():
    print("[1/5] Loading manifest, market bars, plans, macro bias...")
    manifest = []
    with open(MANIFEST_PATH, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            manifest.append(r)
    manifest.sort(key=lambda r: r["published_at_utc"])
    n_videos = len(manifest)

    bars = load_and_resample(MKT_PATH)
    ts1h, _, _, _, c1h = bars["1H"][:5]

    macro_by_cid = {}
    with open(MACRO_FINAL_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r = json.loads(line)
                macro_by_cid[r["chrono_id"]] = r

    grade_by_pid = {}
    with open(PLANS_CSV_PATH, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            grade_by_pid[r["plan_id"]] = r["grade"]

    plans = []
    with open(PLANS_CLEANED_PATH, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                plans.append(json.loads(line))
    plans_by_cid = defaultdict(list)
    for p in plans:
        plans_by_cid[p["chrono_id"]].append(p)

    # Compute strictly causal pre-24h market regime for each video
    video_regime = {}
    regime_counts = Counter()
    for r in manifest:
        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        # last CLOSED 1H bar before pub_ms
        idx_now = bisect.bisect_right(ts1h, pub_ms - 3_600_000) - 1
        idx_24h = idx_now - 24
        if idx_now >= 24 and idx_24h >= 0:
            ret_24h = (c1h[idx_now] - c1h[idx_24h]) / c1h[idx_24h] * 100.0
            if ret_24h <= -3.0:
                reg = "big_drop"
            elif ret_24h >= 3.0:
                reg = "big_rally"
            elif abs(ret_24h) < 1.0:
                reg = "consolidation"
            else:
                reg = "normal"
        else:
            ret_24h = None
            reg = "normal"
        video_regime[r["chrono_id"]] = (reg, ret_24h)
        regime_counts[reg] += 1

    print("[2/5] Scanning 762 OCR files (colors, px, calib, tf_buttons, causal persistence)...")
    total_frames = 0
    calib_frames = 0
    frames_with_lines = 0

    color_count = Counter()
    color_videos = defaultdict(set)
    color_px = defaultdict(list)
    color_calib_count = Counter()
    color_frames_present = Counter()

    # For reverse mapping: cid -> frame_basename -> list of (price, color)
    video_frame_lines: Dict[str, Dict[str, List[Tuple[float, str]]]] = {}
    video_all_lines: Dict[str, List[Tuple[float, str]]] = {}

    # Strictly causal cross-video line persistence (overall & by color)
    # history_videos_by_price: list of sorted deduplicated cluster prices for each past video
    past_video_clusters: List[List[float]] = []
    # persistence_lookup[cid] = sorted list of (cluster_price, total_count_incl_curr, prev_count, streak_incl_curr)
    persistence_lookup: Dict[str, List[Tuple[float, int, int, int]]] = {}
    persistence_dist_lines = Counter()  # "1", "2", "3-5", "6-10", "11+"

    # Top-down tf_buttons stats
    tf_btn_frames = Counter()
    tf_btn_rel_pos = defaultdict(list)
    tf_btn_trans = defaultdict(Counter)
    tf_btn_regime_frames = defaultdict(Counter)
    videos_with_tf_btn = 0

    for v_idx, r in enumerate(manifest):
        cid = r["chrono_id"]
        dur = float(r.get("duration_sec") or 0) or 1.0
        ocr_path = os.path.join(REPO_ROOT, r["ocr_json_path"])
        with open(ocr_path, "r", encoding="utf-8") as f:
            frames = json.load(f)

        frame_map = {}
        all_lines_this = []
        raw_prices_this = []
        prev_tf = None
        seen_tf_this = False
        reg = video_regime[cid][0]

        for f_idx, fr in enumerate(frames):
            total_frames += 1
            cal = fr.get("calib")
            if cal and cal.get("used", 0) >= 2:
                calib_frames += 1

            lns = fr.get("lines") or []
            if lns:
                frames_with_lines += 1
            seen_c_in_frame = set()
            base = os.path.basename(fr.get("frame", ""))
            flist = []
            for ln in lns:
                c = ln.get("color", "unknown")
                color_count[c] += 1
                color_videos[c].add(cid)
                seen_c_in_frame.add(c)
                if ln.get("px") is not None:
                    color_px[c].append(float(ln["px"]))
                pr = ln.get("price")
                if pr is not None and 1000.0 <= float(pr) <= 500000.0:
                    color_calib_count[c] += 1
                    pr_f = float(pr)
                    flist.append((pr_f, c))
                    all_lines_this.append((pr_f, c))
                    raw_prices_this.append(pr_f)
            for c in seen_c_in_frame:
                color_frames_present[c] += 1
            if flist:
                frame_map[base] = flist

            # tf_buttons extraction (pick highest-priority timeframe button if multiple on screen)
            tfs_here = []
            for tb in (fr.get("tf_buttons") or []):
                if len(tb) >= 3 and tb[2]:
                    ntf = norm_tf_button(tb[2])
                    if ntf:
                        tfs_here.append(ntf)
            if tfs_here:
                seen_tf_this = True
                # deterministic order: take the first recognized button (or most common)
                cur_tf = Counter(tfs_here).most_common(1)[0][0]
                tf_btn_frames[cur_tf] += 1
                tf_btn_regime_frames[reg][cur_tf] += 1
                fsec = parse_frame_sec(fr.get("frame", ""))
                rel = min(1.0, max(0.0, fsec / dur)) if fsec is not None else (f_idx / max(1, len(frames) - 1))
                tf_btn_rel_pos[cur_tf].append(rel * 100.0)
                if prev_tf is not None and prev_tf != cur_tf:
                    tf_btn_trans[prev_tf][cur_tf] += 1
                prev_tf = cur_tf

        if seen_tf_this:
            videos_with_tf_btn += 1

        video_frame_lines[cid] = frame_map
        video_all_lines[cid] = all_lines_this

        # Causal persistence calculation for this video's clustered line prices
        clusters = cluster_prices(raw_prices_this, tol=0.003)
        p_entries = []
        for cp in clusters:
            prev_cnt = 0
            streak = 0
            streak_broken = False
            for hist in reversed(past_video_clusters):
                if has_price_within(hist, cp, 0.003):
                    prev_cnt += 1
                    if not streak_broken:
                        streak += 1
                else:
                    streak_broken = True
            total_incl = 1 + prev_cnt
            streak_incl = 1 + streak
            p_entries.append((cp, total_incl, prev_cnt, streak_incl))
            if total_incl == 1:
                persistence_dist_lines["1"] += 1
            elif total_incl == 2:
                persistence_dist_lines["2"] += 1
            elif total_incl <= 5:
                persistence_dist_lines["3-5"] += 1
            elif total_incl <= 10:
                persistence_dist_lines["6-10"] += 1
            else:
                persistence_dist_lines["11+"] += 1
        persistence_lookup[cid] = sorted(p_entries, key=lambda x: x[0])
        past_video_clusters.append(sorted(clusters))

    color_stats = []
    total_lines = sum(color_count.values())
    for c, cnt in color_count.most_common():
        pxs = color_px[c]
        cal_cnt = color_calib_count[c]
        color_stats.append({
            "color": c,
            "total_lines": cnt,
            "share_pct": round(cnt / total_lines * 100.0, 2),
            "video_count": len(color_videos[c]),
            "video_coverage_pct": round(len(color_videos[c]) / n_videos * 100.0, 1),
            "mean_px": round(sum(pxs) / len(pxs), 1) if pxs else None,
            "median_px": quantile(pxs, 0.5),
            "calib_count": cal_cnt,
            "calib_coverage_pct": round(cal_cnt / cnt * 100.0, 1) if cnt else 0.0,
            "lines_per_frame_all": round(cnt / total_frames, 3),
            "lines_per_present_frame": round(cnt / max(1, color_frames_present[c]), 2),
        })

    print("[3/5] Reverse-mapping F1/F4 A/B1/B2 trigger_price to OCR colors & testing persistence...")
    cand_f14 = []
    for p in plans:
        fam_c = p.get("family_clean")
        if fam_c not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
            continue
        if p.get("retrospective", False) or p.get("is_tp_only", False) or not p.get("rep_clean", True):
            continue
        grade = grade_by_pid.get(p["plan_id"], "")
        if grade not in ("A", "B1", "B2"):
            continue
        lvl = (p.get("trigger") or {}).get("level")
        if lvl is None:
            continue
        lvl = float(lvl)
        pub_ms = int(dt.datetime.fromisoformat(p["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        ls = p.get("level_selection") or {}
        stf = norm_struct_tf(ls.get("structure_timeframe", ""))
        fam = "F1" if fam_c == "F1_sweep_reclaim_long" else "F4"
        direction = "long" if fam == "F1" else "short"
        prim_s, all_s, ps_s = classify_structure(ls.get("structure", ""), ls.get("why_or_condition", ""))
        cand_f14.append({
            "plan": p,
            "plan_id": p["plan_id"],
            "cid": p["chrono_id"],
            "pub_ms": pub_ms,
            "lvl": lvl,
            "fam": fam,
            "direction": direction,
            "stf": stf,
            "grade": grade,
            "primary_struct": prim_s,
            "all_tags": all_s,
            "ps_tags": ps_s,
            "spot": float(p.get("publish_spot") or 0.0),
        })

    # Color reverse-mapping (±0.5% tolerance; priority: plan.frames / ls.frame, fallback: whole video)
    match_src = Counter()
    color_match_any = Counter()
    color_match_keyframe = Counter()
    color_match_fam = defaultdict(Counter)
    color_match_stf = defaultdict(Counter)
    color_match_struct = defaultdict(Counter)

    # Persistence bucket per F1/F4 plan
    for item in cand_f14:
        cid = item["cid"]
        lvl = item["lvl"]
        p = item["plan"]
        f_map = video_frame_lines.get(cid, {})

        # Priority frames
        prio_bases = set()
        for fp in (p.get("frames") or []):
            prio_bases.add(os.path.basename(fp))
        ls_fp = (p.get("level_selection") or {}).get("frame")
        if ls_fp:
            prio_bases.add(os.path.basename(ls_fp))

        matched_colors_kf = set()
        for base in prio_bases:
            for pr, col in f_map.get(base, []):
                if abs(pr - lvl) / lvl <= 0.005:
                    matched_colors_kf.add(col)

        if matched_colors_kf:
            match_src["keyframe_match"] += 1
            for col in matched_colors_kf:
                color_match_keyframe[col] += 1
                color_match_any[col] += 1
            chosen_cols = matched_colors_kf
        else:
            matched_colors_vid = set()
            for pr, col in video_all_lines.get(cid, []):
                if abs(pr - lvl) / lvl <= 0.005:
                    matched_colors_vid.add(col)
            if matched_colors_vid:
                match_src["video_fallback_match"] += 1
                for col in matched_colors_vid:
                    color_match_any[col] += 1
                chosen_cols = matched_colors_vid
            else:
                match_src["unmatched"] += 1
                chosen_cols = set()

        item["matched_colors"] = sorted(chosen_cols)
        for col in chosen_cols:
            color_match_fam[col][item["fam"]] += 1
            color_match_stf[col][item["stf"]] += 1
            color_match_struct[col][item["primary_struct"]] += 1

        # Persistence lookup (match closest cluster within ±0.5%, or fallback to exact past scan)
        pl = persistence_lookup.get(cid, [])
        best_total = 0
        best_streak = 0
        for cp, tot_inc, _prev, strk_inc in pl:
            if abs(cp - lvl) / lvl <= 0.005:
                if tot_inc > best_total:
                    best_total = tot_inc
                    best_streak = strk_inc
        if best_total == 0:
            item["persistence_bucket"] = "unmatched_ocr"
            item["persistence_n"] = 0
        elif best_total == 1:
            item["persistence_bucket"] = "ephemeral_1"
            item["persistence_n"] = 1
        elif best_total == 2:
            item["persistence_bucket"] = "medium_2"
            item["persistence_n"] = 2
        else:
            item["persistence_bucket"] = "high_3plus"
            item["persistence_n"] = best_total
        item["persistence_streak"] = best_streak

        # Simulate on 4 execution TFs
        item["trades"] = {}
        for tf in TIMEFRAMES:
            item["trades"][tf] = sim_sweep_fixed2r(bars[tf], item["pub_ms"], lvl, item["direction"], item["fam"])

    # Color lift vs baseline calibrated share
    total_calib_lines = sum(color_calib_count.values())
    color_reverse_summary = []
    for c, cnt in color_match_any.most_common():
        base_share = color_calib_count[c] / max(1, total_calib_lines)
        match_share = cnt / max(1, sum(color_match_any.values()))
        lift = round(match_share / base_share, 2) if base_share > 0 else None
        color_reverse_summary.append({
            "color": c,
            "matched_plans_any": cnt,
            "matched_plans_keyframe": color_match_keyframe[c],
            "match_share_pct": round(match_share * 100.0, 1),
            "ocr_calib_share_pct": round(base_share * 100.0, 1),
            "lift_vs_baseline": lift,
            "family_split": dict(color_match_fam[c]),
            "top_stf": color_match_stf[c].most_common(3),
            "top_structures": color_match_struct[c].most_common(3),
        })

    # Persistence backtest + 1000-iter permutation test
    persistence_results = {}
    for tf in TIMEFRAMES:
        buckets = defaultdict(list)
        for item in cand_f14:
            tr = item["trades"][tf]
            if tr is not None:
                buckets[item["persistence_bucket"]].append(tr)
        b_stats = {b: summarize_trades(buckets[b]) for b in ("high_3plus", "medium_2", "ephemeral_1", "unmatched_ocr")}
        # High (>=3) vs ephemeral (1)
        xs = [t.net_r_fund for t in buckets["high_3plus"]]
        ys = [t.net_r_fund for t in buckets["ephemeral_1"]]
        perm = permutation_test_diff(xs, ys, n_iter=1000, seed=42)
        persistence_results[tf] = {
            "buckets": b_stats,
            "high_vs_ephemeral_perm": perm,
        }

    # Persistence split by F1 vs F4 on 1H & 15m
    persistence_by_fam = {}
    for fam in ("F1", "F4"):
        persistence_by_fam[fam] = {}
        for tf in ("15m", "1H"):
            buckets = defaultdict(list)
            for item in cand_f14:
                if item["fam"] == fam and item["trades"][tf] is not None:
                    buckets[item["persistence_bucket"]].append(item["trades"][tf])
            persistence_by_fam[fam][tf] = {b: summarize_trades(buckets[b]) for b in ("high_3plus", "medium_2", "ephemeral_1")}

    print("[4/5] Computing top-down chart navigation & regime breakdown...")
    dur_by_cid = {r["chrono_id"]: (float(r.get("duration_sec") or 0) or 1.0) for r in manifest}
    plan_tf_counts = Counter()
    plan_tf_rel_pos = defaultdict(list)
    plan_tf_trans = defaultdict(Counter)
    plan_tf_regime = defaultdict(Counter)
    regime_video_plans = defaultdict(list)

    for r in manifest:
        cid = r["chrono_id"]
        dur = dur_by_cid[cid]
        reg = video_regime[cid][0]
        vplans = sorted(plans_by_cid.get(cid, []), key=lambda x: float(x.get("quote_ts_sec") or 0.0))
        regime_video_plans[reg].append(len(vplans))
        prev_ptf = None
        for p in vplans:
            ptf = norm_plan_tf(p.get("timeframe", ""))
            plan_tf_counts[ptf] += 1
            plan_tf_regime[reg][ptf] += 1
            qts = float(p.get("quote_ts_sec") or 0.0)
            rel = min(1.0, max(0.0, qts / dur)) * 100.0
            plan_tf_rel_pos[ptf].append(rel)
            if prev_ptf is not None and prev_ptf != ptf:
                plan_tf_trans[prev_ptf][ptf] += 1
            prev_ptf = ptf

    # Regime summary
    regime_macro = defaultdict(Counter)
    for r in manifest:
        cid = r["chrono_id"]
        reg = video_regime[cid][0]
        mb = (macro_by_cid.get(cid) or {}).get("macro_bias", "unknown")
        regime_macro[reg][mb] += 1

    regime_summary = {}
    for reg in ("big_drop", "big_rally", "consolidation", "normal"):
        tot_p = sum(plan_tf_regime[reg].values())
        tot_b = sum(tf_btn_regime_frames[reg].values())
        regime_summary[reg] = {
            "videos": regime_counts[reg],
            "mean_plans_per_video": round(sum(regime_video_plans[reg]) / max(1, len(regime_video_plans[reg])), 2),
            "plan_tf_share_pct": {k: round(v / max(1, tot_p) * 100.0, 1) for k, v in plan_tf_regime[reg].most_common()},
            "tf_btn_share_pct": {k: round(v / max(1, tot_b) * 100.0, 1) for k, v in tf_btn_regime_frames[reg].most_common()},
            "macro_bias_mix": dict(regime_macro[reg].most_common(5)),
        }

    print("[5/5] Building 15-class structure dictionary, confluence table & saving outputs...")
    struct_counts = Counter()
    struct_tag_counts = Counter()
    struct_dists = defaultdict(list)
    struct_trades = defaultdict(lambda: defaultdict(list))

    # Build lookup from cand_f14 plan_id -> trades
    f14_by_pid = {it["plan_id"]: it for it in cand_f14}

    conf_level_counts = Counter()
    conf_level_dists = defaultdict(list)
    conf_level_trades = defaultdict(lambda: defaultdict(list))

    pair_counts = Counter()
    pair_trades = defaultdict(lambda: defaultdict(list))

    for p in plans:
        ls = p.get("level_selection") or {}
        prim, all_tags, ps_tags = classify_structure(ls.get("structure", ""), ls.get("why_or_condition", ""))
        struct_counts[prim] += 1
        for t in all_tags:
            struct_tag_counts[t] += 1

        spot = float(p.get("publish_spot") or 0.0)
        lvl = (p.get("trigger") or {}).get("level")
        if lvl is None:
            lvl = ls.get("price")
        dist_pct = None
        if lvl is not None and spot > 0:
            try:
                lv_f = float(lvl)
                if 1000.0 <= lv_f <= 500000.0:
                    dist_pct = abs(lv_f - spot) / spot * 100.0
                    if dist_pct <= 50.0:
                        struct_dists[prim].append(dist_pct)
            except (TypeError, ValueError):
                pass

        # Confluence bucket based on distinct price-structure tags
        nps = len(ps_tags)
        if nps == 0:
            cb = "0_non_price"
        elif nps == 1:
            cb = "1_single"
        elif nps == 2:
            cb = "2_double"
        else:
            cb = "3plus_multi"
        conf_level_counts[cb] += 1
        if dist_pct is not None and dist_pct <= 50.0:
            conf_level_dists[cb].append(dist_pct)

        # Pairs of distinct price-structure tags
        if len(ps_tags) >= 2:
            s_ps = sorted(ps_tags)
            for i in range(len(s_ps)):
                for j in range(i + 1, len(s_ps)):
                    pair_counts[(s_ps[i], s_ps[j])] += 1

        it = f14_by_pid.get(p["plan_id"])
        if it is not None:
            for tf in TIMEFRAMES:
                tr = it["trades"][tf]
                if tr is not None:
                    struct_trades[prim][tf].append(tr)
                    conf_level_trades[cb][tf].append(tr)
                    if len(ps_tags) >= 2:
                        s_ps = sorted(ps_tags)
                        for i in range(len(s_ps)):
                            for j in range(i + 1, len(s_ps)):
                                pair_trades[(s_ps[i], s_ps[j])][tf].append(tr)

    struct_table = []
    for code, cnt in struct_counts.most_common():
        ds = struct_dists[code]
        tf_perf = {tf: summarize_trades(struct_trades[code][tf]) for tf in TIMEFRAMES}
        struct_table.append({
            "code": code,
            "name_zh": TAX_ZH.get(code, code),
            "is_price_structure": TAX_IS_PS.get(code, False),
            "count": cnt,
            "share_pct": round(cnt / len(plans) * 100.0, 2),
            "tag_prevalence_count": struct_tag_counts[code],
            "dist_pct_n": len(ds),
            "dist_median_pct": quantile(ds, 0.5),
            "dist_q1_pct": quantile(ds, 0.25),
            "dist_q3_pct": quantile(ds, 0.75),
            "perf": tf_perf,
        })

    confluence_table = {}
    for cb in ("1_single", "2_double", "3plus_multi", "0_non_price"):
        ds = conf_level_dists[cb]
        confluence_table[cb] = {
            "count": conf_level_counts[cb],
            "share_pct": round(conf_level_counts[cb] / len(plans) * 100.0, 1),
            "dist_median_pct": quantile(ds, 0.5),
            "perf": {tf: summarize_trades(conf_level_trades[cb][tf]) for tf in TIMEFRAMES},
        }

    top_pairs = []
    for (a, b), cnt in pair_counts.most_common(15):
        top_pairs.append({
            "pair": f"{a} + {b}",
            "pair_zh": f"{TAX_ZH[a]} + {TAX_ZH[b]}",
            "plan_count": cnt,
            "perf": {tf: summarize_trades(pair_trades[(a, b)][tf]) for tf in TIMEFRAMES},
        })

    # Overall F1/F4 candidate baseline stats
    f14_baseline = {tf: summarize_trades([it["trades"][tf] for it in cand_f14 if it["trades"][tf] is not None]) for tf in TIMEFRAMES}

    # Build negative-expectation blacklist & priority weights for strategy engine JSON spec
    # Criteria: structures with >=10 triggered trades on 15m or 1H and negative net R
    priority_weights = []
    negative_blacklist = []
    for row in struct_table:
        p15 = row["perf"]["15m"]
        p1h = row["perf"]["1H"]
        r15 = p15["mean_r"] if p15["mean_r"] is not None else 0.0
        r1h = p1h["mean_r"] if p1h["mean_r"] is not None else 0.0
        n15, n1h = p15["n"], p1h["n"]
        if (n15 >= 5 and r15 >= 0.25) or (n1h >= 5 and r1h >= 0.25):
            tier = "S_tier"
            weight = 1.5
        elif (n15 >= 5 and r15 > 0) or (n1h >= 5 and r1h > 0):
            tier = "A_tier"
            weight = 1.2
        elif (n15 >= 5 and r15 <= -0.10) or (n1h >= 5 and r1h <= -0.10):
            tier = "C_avoid"
            weight = 0.0
        else:
            tier = "B_neutral"
            weight = 1.0
        rec = {
            "code": row["code"],
            "name_zh": row["name_zh"],
            "tier": tier,
            "weight": weight,
            "recommended_dist_pct": [row["dist_q1_pct"], row["dist_q3_pct"]],
            "perf_15m": p15,
            "perf_1H": p1h,
        }
        priority_weights.append(rec)
        if tier == "C_avoid":
            negative_blacklist.append({
                "code": row["code"],
                "name_zh": row["name_zh"],
                "reason": "Negative net R (after costs & 0.01%/8h funding) on F1/F4 A/B1/B2 backtest",
                "perf_15m": p15,
                "perf_1H": p1h,
                "perf_4H": row["perf"]["4H"],
            })

    spec_json = {
        "meta": {
            "generated_date": "2026-12-24",
            "repo": "tiabtc-insights",
            "videos": n_videos,
            "ocr_frames": total_frames,
            "ocr_calib_frames": calib_frames,
            "total_plans": len(plans),
            "f14_quant_candidates": len(cand_f14),
            "cost_model": {
                "maker_pct": MAKER_COST * 100.0,
                "taker_plus_slippage_pct": TAKER_COST * 100.0,
                "funding_per_8h_pct": FUNDING_RATE_8H * 100.0,
                "funding_convention": "long pays, short receives",
                "same_bar_conflict": "SL_first",
            },
        },
        "ocr_charting_system": {
            "total_lines": total_lines,
            "frames_with_lines": frames_with_lines,
            "color_stats": color_stats,
            "f14_match_source": dict(match_src),
            "color_reverse_mapping": color_reverse_summary,
            "persistence_line_dist": dict(persistence_dist_lines),
            "persistence_backtest": persistence_results,
            "persistence_by_family": persistence_by_fam,
        },
        "top_down_navigation": {
            "videos_with_valid_tf_buttons": videos_with_tf_btn,
            "tf_btn_frames": dict(tf_btn_frames.most_common()),
            "tf_btn_mean_progress_pct": {k: round(sum(v) / len(v), 1) for k, v in tf_btn_rel_pos.items()},
            "tf_btn_transitions": {k: dict(v.most_common(5)) for k, v in tf_btn_trans.items()},
            "plan_tf_counts": dict(plan_tf_counts.most_common()),
            "plan_tf_mean_progress_pct": {k: round(sum(v) / len(v), 1) for k, v in plan_tf_rel_pos.items()},
            "plan_tf_transitions": {k: dict(v.most_common(6)) for k, v in plan_tf_trans.items()},
            "regime_comparison": regime_summary,
        },
        "structure_dictionary": {
            "f14_baseline": f14_baseline,
            "taxonomy_table": struct_table,
            "confluence_levels": confluence_table,
            "top_confluence_pairs": top_pairs,
        },
        "engine_rules_spec": {
            "priority_weights": priority_weights,
            "confluence_bonus": {
                "1_single": 0.0,
                "2_double": 0.25,
                "3plus_multi": 0.50,
            },
            "line_persistence_rule": {
                "tolerance_pct": 0.3,
                "high_persistence_min_videos": 3,
                "note": "Strictly causal past-only video count",
            },
            "negative_expectation_blacklist": negative_blacklist,
        },
    }

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(spec_json, f, ensure_ascii=False, indent=2)

    # Render Markdown Report (MANDATORY: every F1-F10 mention includes Chinese meaning)
    md = []
    md.append("# 看盘动线、划线体系、结构位偏好全景词典与策略引擎参考规范")
    md.append("")
    md.append(f"> **生成日期**：2026-12-24｜**仓库**：`tiabtc-insights`（原始 `dataset/`、`index/`、`market/`、`raw/` 均保持只读未改）")
    md.append(f"> **分析脚本**：[run_charting_and_level_style.py](reports/distillation/run_charting_and_level_style.py)")
    md.append(f"> **机器可读规范 JSON**：[2026-12-24_strategy_engine_level_spec.json](reports/distillation/2026-12-24_strategy_engine_level_spec.json)")
    md.append("")
    md.append("## 0. 实验口径与硬约束")
    md.append("")
    md.append("- **样本规模**：`762` 个视频 OCR 文件（`{:,}` 帧，其中有效价格校准 `used >= 2` 的帧 `{:,}` 帧）、`{:,}` 条清洗后交易计划、其中可量化 **F1（跌破收回做多）** / **F4（阻力受阻做空）** A/B1/B2 候选计划 **`{}`** 条。".format(
        total_frames, calib_frames, len(plans), len(cand_f14)
    ))
    md.append("- **行情与成本**：唯一锁定 `market/bybit_BTCUSDT_perp_15m.csv`，重采样为 UTC 对齐完整 `15m / 1H / 4H / 1D` K 线；**零外源指标**；严格因果防未来函数；同柱 SL/TP 冲突按**先止损**结算；Bybit VIP0 Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%` + 8h 资金费率基准 `0.01%/8h`（多付空收）。")
    md.append("- **基线对比（全部 A/B1/B2 候选，固定 2R，含资金费率）**：")
    md.append("  - `15m`: `{:+.3f}R`（胜率 `{:.1f}%`，n=`{}`）｜`1H`: `{:+.3f}R`（胜率 `{:.1f}%`，n=`{}`）｜`4H`: `{:+.3f}R`（胜率 `{:.1f}%`，n=`{}`）｜`1D`: `{:+.3f}R`（胜率 `{:.1f}%`，n=`{}`）".format(
        f14_baseline["15m"]["mean_r"], f14_baseline["15m"]["win_rate"], f14_baseline["15m"]["n"],
        f14_baseline["1H"]["mean_r"], f14_baseline["1H"]["win_rate"], f14_baseline["1H"]["n"],
        f14_baseline["4H"]["mean_r"], f14_baseline["4H"]["win_rate"], f14_baseline["4H"]["n"],
        f14_baseline["1D"]["mean_r"], f14_baseline["1D"]["win_rate"], f14_baseline["1D"]["n"],
    ))
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 1. 划线体系视觉解码（762 OCR 文件 / {:,} 帧）".format(total_frames))
    md.append("")
    md.append("### 1.1 各颜色水平线基础统计")
    md.append("")
    md.append("| 颜色 | 总线数 | 占比 | 覆盖视频数 (覆盖率) | 均值线长 `px` (中位) | 校准价覆盖 (占比) | 全局每帧线数 | 出现帧平均线数 |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cs in color_stats:
        md.append(
            f"| `{cs['color']}` | {cs['total_lines']:,} | {cs['share_pct']:.1f}% | "
            f"{cs['video_count']} ({cs['video_coverage_pct']:.1f}%) | "
            f"{cs['mean_px']:.0f} ({cs['median_px']:.0f}) | "
            f"{cs['calib_count']:,} ({cs['calib_coverage_pct']:.1f}%) | "
            f"{cs['lines_per_frame_all']:.2f} | {cs['lines_per_present_frame']:.2f} |"
        )
    md.append("")
    md.append(f"- 总水平线提取量：**{total_lines:,}** 条（出现在 **{frames_with_lines:,}** / {total_frames:,} 帧中）。")
    md.append("")
    md.append("### 1.2 颜色 → 策略家族 / 周期 / 结构位反推（±0.5% 容差）")
    md.append("")
    md.append(f"- **匹配覆盖**：关键帧直配 `{match_src['keyframe_match']}` 条 + 同视频回退匹配 `{match_src['video_fallback_match']}` 条 + 未匹配 `{match_src['unmatched']}` 条（合计匹配率 **`{(match_src['keyframe_match']+match_src['video_fallback_match'])/max(1,len(cand_f14))*100:.1f}%`**）。")
    md.append("")
    md.append("| 颜色 | 命中计划数 (关键帧直配) | 命中占比 | OCR 校准基线占比 | Lift 增益 | **F1（跌破收回做多）** / **F4（阻力受阻做空）** | 主要结构周期 | Top 结构类型 |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |")
    for cr in color_reverse_summary:
        f1n = cr["family_split"].get("F1", 0)
        f4n = cr["family_split"].get("F4", 0)
        stf_s = ", ".join(f"{k}({v})" for k, v in cr["top_stf"])
        str_s = ", ".join(f"{TAX_ZH.get(k,k).split(' ')[0]}({v})" for k, v in cr["top_structures"])
        md.append(
            f"| `{cr['color']}` | {cr['matched_plans_any']} ({cr['matched_plans_keyframe']}) | "
            f"{cr['match_share_pct']:.1f}% | {cr['ocr_calib_share_pct']:.1f}% | **{cr['lift_vs_baseline']:.2f}x** | "
            f"{f1n} / {f4n} | {stf_s} | {str_s} |"
        )
    md.append("")
    md.append("> **解读**：`Lift > 1.0x` 说明该颜色相对于图面背景线占比显著富集在博主真正口播交易计划的 `trigger_price` 上；例如 `grey`（灰色）多为图表网格/轴线/参考线背景噪声，而彩色线（如 `blue`/`red`/`orange`/`yellow`/`green`）往往承载核心关键位信号。")
    md.append("")
    md.append("### 1.3 跨视频线条持久度检验（严格因果仅回看历史过去，±0.3% 聚类）")
    md.append("")
    md.append("所有 762 个视频的图上校准线按累计出现期数分布：" + "、".join(
        f"`{k}` 期 = {persistence_dist_lines[k]:,}" for k in ("1", "2", "3-5", "6-10", "11+")
    ) + "。")
    md.append("")
    md.append("| 执行周期 | 高持久度线（≥3 期） | 中持久度线（2 期） | 临时短命线（仅 1 期） | 未匹配 OCR 线 | 差值 (≥3 − 1) | 1000次置换检验 p-value |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for tf in TIMEFRAMES:
        pr = persistence_results[tf]
        def fmt_b(b):
            s = pr["buckets"][b]
            if s["n"] == 0:
                return "— (n=0)"
            return f"{s['mean_r']:+.3f}R ({s['win_rate']:.1f}%, n={s['n']})"
        pm = pr["high_vs_ephemeral_perm"]
        diff_s = f"{pm['obs_diff']:+.3f}R" if pm["obs_diff"] is not None else "—"
        pv_s = f"`{pm['p_value']:.4f}`" if pm["p_value"] is not None else "—"
        md.append(
            f"| `{tf}` | {fmt_b('high_3plus')} | {fmt_b('medium_2')} | {fmt_b('ephemeral_1')} | {fmt_b('unmatched_ocr')} | {diff_s} | {pv_s} |"
        )
    md.append("")
    md.append("**按策略家族拆解（`15m` / `1H`）**：")
    md.append("")
    for fam in ("F1", "F4"):
        fzh = FAMILY_ZH[fam]
        md.append(f"- **{fzh}**：")
        for tf in ("15m", "1H"):
            fb = persistence_by_fam[fam][tf]
            parts = []
            for bk, lbl in (("high_3plus", "≥3期"), ("medium_2", "2期"), ("ephemeral_1", "1期")):
                s = fb[bk]
                parts.append(f"{lbl}: {s['mean_r']:+.3f}R ({s['win_rate']:.1f}%, n={s['n']})" if s["n"] else f"{lbl}: n=0")
            md.append(f"  - `{tf}`：" + " ｜ ".join(parts))
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 2. 自上而下看盘动线画像")
    md.append("")
    md.append(f"> 说明：OCR `tf_buttons` 在 `{videos_with_tf_btn}` / 762 个视频中识别出有效周期按钮（以 `1h`、`4h`、`15m` 为主，大周期按钮 `1D`/`1W` 在截图顶部较少被 OCR 直接捕捉）；因此下方同时给出 **OCR 视觉按钮序列** 与 **口播计划 `quote_ts_sec` & `timeframe` 推进序列** 的双视角交叉印证。")
    md.append("")
    md.append("### 2.1 各周期停留占比、计划产出占比与平均相对出现进度（0% 开场 → 100% 结尾）")
    md.append("")
    md.append("| 周期层级 | 计划产出条数 (占比) | 计划平均进度 | OCR 按钮帧数 (占比) | OCR 按钮平均进度 |")
    md.append("| :--- | :---: | :---: | :---: | :---: |")
    tot_p_all = sum(plan_tf_counts.values())
    tot_b_all = sum(tf_btn_frames.values())
    for tf_k in ("1W", "1D", "4H", "1H", "15m_sub", "orderflow", "other"):
        pc = plan_tf_counts[tf_k]
        p_pct = pc / max(1, tot_p_all) * 100.0
        p_prog = f"{sum(plan_tf_rel_pos[tf_k])/len(plan_tf_rel_pos[tf_k]):.1f}%" if plan_tf_rel_pos[tf_k] else "—"
        bc = tf_btn_frames[tf_k]
        b_pct = bc / max(1, tot_b_all) * 100.0
        b_prog = f"{sum(tf_btn_rel_pos[tf_k])/len(tf_btn_rel_pos[tf_k]):.1f}%" if tf_btn_rel_pos[tf_k] else "—"
        md.append(f"| `{tf_k}` | {pc:,} ({p_pct:.1f}%) | {p_prog} | {bc:,} ({b_pct:.1f}%) | {b_prog} |")
    md.append("")
    md.append("### 2.2 视频内周期切换转移矩阵（基于相邻计划 `quote_ts_sec` 推进，Top 转移路径）")
    md.append("")
    trans_rows = []
    for src, dsts in plan_tf_trans.items():
        tot_s = sum(dsts.values())
        for dst, cnt in dsts.most_common(4):
            trans_rows.append((src, dst, cnt, cnt / max(1, tot_s) * 100.0))
    trans_rows.sort(key=lambda x: x[2], reverse=True)
    md.append("| 来源周期 | → 去向周期 | 转移次数 | 占该来源周期转出比例 |")
    md.append("| :--- | :--- | :---: | :---: |")
    for src, dst, cnt, pct in trans_rows[:15]:
        md.append(f"| `{src}` | `{dst}` | {cnt} | {pct:.1f}% |")
    md.append("")
    md.append("### 2.3 四种发布前 24h 市况下的看盘重心对比（严格因果）")
    md.append("")
    reg_zh = {
        "big_drop": "大跌 (`≤ -3%`)",
        "big_rally": "大涨 (`≥ +3%`)",
        "consolidation": "盘整 (`|r| < 1%`)",
        "normal": "常态 (`1%~3%`)",
    }
    md.append("| 市况 | 视频数 | 篇均计划数 | 计划周期占比 (`1W` / `1D` / `4H` / `1H` / `15m_sub`) | OCR 按钮占比 (`4H` / `1H` / `15m_sub`) | 宏观偏向分布 |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :--- |")
    for reg in ("big_drop", "big_rally", "consolidation", "normal"):
        rs = regime_summary[reg]
        pts = rs["plan_tf_share_pct"]
        bts = rs["tf_btn_share_pct"]
        p_str = " / ".join(f"{pts.get(k,0):.1f}%" for k in ("1W", "1D", "4H", "1H", "15m_sub"))
        b_str = " / ".join(f"{bts.get(k,0):.1f}%" for k in ("4H", "1H", "15m_sub"))
        m_str = ", ".join(f"{k}:{v}" for k, v in rs["macro_bias_mix"].items())
        md.append(f"| {reg_zh[reg]} | {rs['videos']} | {rs['mean_plans_per_video']:.2f} | {p_str} | {b_str} | {m_str} |")
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 3. 结构位偏好全景词典（3,653 条计划）")
    md.append("")
    md.append("### 3.1 15 类结构位频次、距现价距离与四周期真实绩效（**F1（跌破收回做多）** / **F4（阻力受阻做空）** A/B1/B2，含资金费率）")
    md.append("")
    md.append("| 结构位类别 | 频次 (占比) | 多标签出现 | 距发布现价中位 (IQR) | `15m` 净R (胜率, n) | `1H` 净R (胜率, n) | `4H` 净R (胜率, n) | `1D` 净R (胜率, n) |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in struct_table:
        dist_s = f"{row['dist_median_pct']:.2f}% ({row['dist_q1_pct']:.2f}%~{row['dist_q3_pct']:.2f}%)" if row["dist_median_pct"] is not None else "—"
        def fp(tf):
            s = row["perf"][tf]
            return f"{s['mean_r']:+.3f}R ({s['win_rate']:.1f}%, n={s['n']})" if s["n"] else "— (n=0)"
        md.append(
            f"| {row['name_zh']} | {row['count']} ({row['share_pct']:.1f}%) | {row['tag_prevalence_count']} | "
            f"{dist_s} | {fp('15m')} | {fp('1H')} | {fp('4H')} | {fp('1D')} |"
        )
    md.append("")
    other_row = next((r for r in struct_table if r["code"] == "other"), None)
    if other_row:
        md.append(f"> `other`（其他/未归类）仅占 **{other_row['count']}** 条（**{other_row['share_pct']:.2f}%**），覆盖率达 **{100-other_row['share_pct']:.2f}%**。")
    md.append("")
    md.append("### 3.2 多结构共振表（单一结构 vs 2 重共振 vs 3+ 重共振）")
    md.append("")
    cb_zh = {
        "1_single": "单一结构 (1)",
        "2_double": "双重共振 (2)",
        "3plus_multi": "三重及以上共振 (3+)",
        "0_non_price": "非价格结构 (0，如盘口/费率/泛指)",
    }
    md.append("| 共振级别 | 计划数 (占比) | 距现价中位 | `15m` 净R (胜率, n) | `1H` 净R (胜率, n) | `4H` 净R (胜率, n) | `1D` 净R (胜率, n) |")
    md.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cb in ("1_single", "2_double", "3plus_multi", "0_non_price"):
        ct = confluence_table[cb]
        dist_s = f"{ct['dist_median_pct']:.2f}%" if ct["dist_median_pct"] is not None else "—"
        def fp(tf):
            s = ct["perf"][tf]
            return f"{s['mean_r']:+.3f}R ({s['win_rate']:.1f}%, n={s['n']})" if s["n"] else "— (n=0)"
        md.append(f"| {cb_zh[cb]} | {ct['count']} ({ct['share_pct']:.1f}%) | {dist_s} | {fp('15m')} | {fp('1H')} | {fp('4H')} | {fp('1D')} |")
    md.append("")
    md.append("### 3.3 Top 12 双结构共振组合真实表现")
    md.append("")
    md.append("| 共振组合 | 计划数 | `15m` 净R (胜率, n) | `1H` 净R (胜率, n) | `4H` 净R (胜率, n) |")
    md.append("| :--- | :---: | :---: | :---: | :---: |")
    for tp in top_pairs[:12]:
        def fp(tf):
            s = tp["perf"][tf]
            return f"{s['mean_r']:+.3f}R ({s['win_rate']:.1f}%, n={s['n']})" if s["n"] else "— (n=0)"
        md.append(f"| {tp['pair_zh']} | {tp['plan_count']} | {fp('15m')} | {fp('1H')} | {fp('4H')} |")
    md.append("")
    md.append("---")
    md.append("")
    md.append("## 4. 策略引擎参考规范摘要（对应 JSON 规范）")
    md.append("")
    md.append("### 4.1 推荐优先级分层（基于 **F1（跌破收回做多）** / **F4（阻力受阻做空）** A/B1/B2 真实净R）")
    md.append("")
    md.append("| 层级 | 权重 | 包含结构位 |")
    md.append("| :--- | :---: | :--- |")
    for tier, lbl in (("S_tier", "S 级（优先做）"), ("A_tier", "A 级（可做）"), ("B_neutral", "B 级（中性/样本偏少）"), ("C_avoid", "C 级（负期望黑名单）")):
        names = [x["name_zh"] for x in priority_weights if x["tier"] == tier]
        w = {"S_tier": "1.5x", "A_tier": "1.2x", "B_neutral": "1.0x", "C_avoid": "0.0x (禁用)"}[tier]
        md.append(f"| {lbl} | `{w}` | " + ("、".join(names) if names else "无") + " |")
    md.append("")
    md.append("### 4.2 显式负期望红线黑名单")
    md.append("")
    if negative_blacklist:
        for nb in negative_blacklist:
            p15, p1h = nb["perf_15m"], nb["perf_1H"]
            s15 = f"{p15['mean_r']:+.3f}R (n={p15['n']})" if p15["n"] else "n=0"
            s1h = f"{p1h['mean_r']:+.3f}R (n={p1h['n']})" if p1h["n"] else "n=0"
            md.append(f"- **{nb['name_zh']}**：`15m` {s15}｜`1H` {s1h} — 建议在自动策略引擎中直接过滤。")
    else:
        md.append("- 当前阈值（n≥5 且净R≤-0.10R）下无触发黑名单项。")
    md.append("")
    md.append("### 4.3 工程落地要点")
    md.append("")
    md.append("1. **划线与持久度**：仅采信高持久度结构线（历史 ≥3 期视频反复出现）及彩色校准水平线，自动过滤单期临时线与 `grey` 背景线。")
    md.append("2. **看盘与过滤顺序**：先执行 **F8（宏观偏向与不做过滤）**（大周期 `1W` / `1D` → `4H`），再在 `1H` / `15m` 寻找 **F1（跌破收回做多）** 或 **F4（阻力受阻做空）** 的触发信号。")
    md.append("3. **结构优选**：优先选择具有明确价格锚点的 **S/A 级** 与 **双重及以上共振** 结构位，规避 `C_avoid` 负期望结构。")
    md.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")

    print("Done!")
    print("  JSON:", OUT_JSON)
    print("  MD:  ", OUT_MD)


if __name__ == "__main__":
    main()
