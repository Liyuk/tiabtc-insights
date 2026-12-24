#!/usr/bin/env python3
"""
F8 Multi-Timeframe Structure Semantics Breakdown & Pure-Price Proxy Modeling

3 Core Analyses:
  1. Multi-timeframe & 6-pillar semantic classification of 1,363 non-retro F8 plans
  2. F8 semantic pillar & timeframe Alpha attribution on L3 (F1+F4 aligned w/ VIDEO_F8_BIAS)
  3. Pure-price multi-timeframe F8 proxy model (ZERO exogenous indicators, IS 2024-2025 vs OOS 2026)

Hard constraints:
  - Relative paths from repo root only (no hardcoded /workspace/... paths)
  - ZERO exogenous indicators (NO EMA/MA/RSI/ATR/BB)
  - Strictly causal (closed past bars only, no lookahead bias)
  - Market data locked to market/bybit_BTCUSDT_perp_15m.csv
  - Same-bar SL/TP conflict => SL first; Bybit VIP0 Maker 0.02% / Taker 0.055% + slippage 0.03%
"""
import bisect
import csv
import datetime as dt
import json
import os
import random
from collections import Counter, defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
PLANS_JSONL = os.path.join(REPO_ROOT, "dataset", "trade_plans.jsonl")
PLANS_CSV = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_f8_mtf_semantics_results.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_f8_mtf_semantics.md")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030
SEED = 42
N_PERM = 1000

PILLAR_ORDER = [
    "trend_structure",
    "liquidity_magnet",
    "range_no_trade",
    "orderflow_funding_div",
    "volume_profile_gap",
    "sentiment_trap",
]

PILLAR_LABELS = {
    "trend_structure": "大周期趋势结构",
    "liquidity_magnet": "关键流动性目标/磁吸位",
    "range_no_trade": "盘整区间与中段不做过滤",
    "orderflow_funding_div": "资金费率/盘口/持仓背离",
    "volume_profile_gap": "成交量分布POC/VAH/VAL/缺口",
    "sentiment_trap": "情绪/诱多诱空叙事",
}

PILLAR_KEYWORDS = {
    "trend_structure": (
        "hh", "hl", "lh", "ll", "higher high", "higher low", "lower high", "lower low",
        "更高高点", "更高低点", "更低高点", "更低低点", "更高高點", "更高低點", "更低高點", "更低低點",
        "未跌破", "没跌破", "沒跌破", "没有跌破", "沒有跌破", "跌破", "破位",
        "走坏", "走壞", "走好", "强势", "強勢", "颓势", "頹勢", "弱势", "弱勢",
        "趋势", "趨勢", "单边", "單邊", "多头趋势", "空头趋势", "上涨趋势", "下跌趋势",
        "上升趋势", "下降趋势", "多頭趨勢", "空頭趨勢", "上漲趨勢", "下跌趨勢",
        "站稳", "站穩", "企稳", "企穩", "延续", "延續", "结构", "結構", "收线", "收線",
        "牛市", "熊市", "大方向", "多空临界", "多空臨界", "趋势线", "趨勢線", "斜线", "斜線",
        "突破", "回踩", "回抽", "反弹", "反彈", "支撑", "支撐", "阻力", "压制", "壓制",
    ),
    "liquidity_magnet": (
        "流动性", "流動性", "止损", "止損", "猎杀", "獵殺", "磁吸", "吸引力",
        "目标位", "目標位", "目标", "目標", "前高", "前低", "历史新高", "歷史新高",
        "历史前高", "歷史前高", "平行顶", "平行頂", "平行底", "等高", "等低",
        "扫掉", "掃掉", "打掉", "扫损", "掃損", "清算", "高点之上", "低点之下",
        "上方空头", "下方多头", "空头止损", "多头止损", "空頭止損", "多頭止損",
        "上面还有", "下面还有", "测试", "測試",
    ),
    "range_no_trade": (
        "盘整", "盤整", "区间", "區間", "震荡", "震盪", "箱体", "箱體",
        "三角形", "三角盘整", "通道", "中间", "中間", "中段", "中枢", "中樞",
        "休息", "耐心", "观望", "觀望", "不做", "不要做", "不交易", "不建议",
        "磨损", "磨損", "垃圾时间", "垃圾時間", "走一步看一步", "等待",
        "追多", "追空", "别急", "別急", "错过", "錯過", "没有机会", "沒有機會",
        "不是特别好", "不太好做", "不好做", "观望为主", "觀望為主", "多看少动",
    ),
    "orderflow_funding_div": (
        "资金费率", "資金費率", "费率", "費率", "cvd", "盘口", "盤口",
        "持仓", "持倉", "oi", "背离", "背離", "订单流", "訂單流",
        "现货", "現貨", "合约", "合約", "期货", "期貨", "主动买", "主動買",
        "主动卖", "主動賣", "买盘", "買盤", "卖盘", "賣盤", "溢价", "溢價",
        "负费率", "負費率", "正费率", "usdt.d", "大单", "大單", "委单", "掛單", "挂单",
        "挂卖", "挂买", "买墙", "卖墙", "賣牆", "買牆", "吸收",
    ),
    "volume_profile_gap": (
        "poc", "vah", "val", "缺口", "fvg", "cme", "筹码", "籌碼",
        "密集区", "密集區", "真空", "空缺", "巨量", "放量", "缩量", "縮量",
        "量能", "成交量", "失衡", "回补", "回補", "补缺", "補缺", "补一下", "補一下",
        "vpvr", "价值区", "價值區", "供应量", "供應量", "需求量", "派发量", "派發量",
        "成交分布", "筹码分布", "籌碼分布", "高成交", "低成交",
    ),
    "sentiment_trap": (
        "散户", "散戶", "陷阱", "诱多", "誘多", "诱空", "誘空",
        "假突破", "假跌破", "恐慌", "贪婪", "貪婪", "fomo", "套牢", "套住",
        "套了", "被套", "追涨杀跌", "追漲殺跌", "情绪", "情緒", "踩踏",
        "爆仓", "爆倉", "洗盘", "洗盤", "骗炮", "騙炮", "庄家", "莊家",
        "主力", "燃料", "拥挤", "擁擠", "韭菜", "绝望", "絕望", "乐观", "樂觀",
        "悲观", "悲觀", "疯狂", "瘋狂", "喊单", "喊單", "大多数人", "大多數人",
        "很多人", "情绪面", "情緒面",
    ),
}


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


def classify_tf_bucket(tf_raw, struct_tf_raw):
    s = f"{tf_raw or ''} | {struct_tf_raw or ''}".upper()
    if "1W" in s or "1M" in s or "周" in s:
        return "1W"
    if "1D" in s or "日" in s:
        return "1D"
    if "4H" in s:
        return "4H"
    if "1H" in s:
        return "1H"
    if "15M" in s or "5M" in s or "小级别" in (tf_raw or "") or "小级别" in (struct_tf_raw or ""):
        return "15m/小级别"
    return "盘口/其他"


def tf_macro_group(tf_bucket):
    if tf_bucket in ("1W", "1D"):
        return "HTF_1W_1D"
    if tf_bucket in ("4H", "1H", "15m/小级别"):
        return "LTF_4H_1H"
    return "OTHER"


def normalize_dir_f8(d):
    dl = (d or "").lower().strip()
    if dl in ("long", "long_bias", "long_small"):
        return "long"
    if dl in ("short", "short_bias", "short_scenario", "down_target"):
        return "short"
    return "non_directional"


def classify_f8_pillars(plan):
    ls = plan.get("level_selection") or {}
    text = " ".join([
        plan.get("premise") or "",
        plan.get("quote") or "",
        ls.get("structure") or "",
        ls.get("why_or_condition") or "",
    ]).lower()
    pb_type = plan.get("playbook_type") or ""
    d_raw = (plan.get("direction") or "").lower()

    pillars = []
    for pname in PILLAR_ORDER:
        hit = any(kw in text for kw in PILLAR_KEYWORDS[pname])
        if pname == "range_no_trade" and (pb_type == "no_trade_filter" or d_raw in ("no_trade", "neutral", "range")):
            hit = True
        if pname == "orderflow_funding_div" and pb_type == "orderflow_divergence":
            hit = True
        if pname == "volume_profile_gap" and pb_type == "volume_dominance_bias":
            hit = True
        if hit:
            pillars.append(pname)
    return pillars if pillars else ["unclassified"]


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


def trade_stats(net_rs):
    n = len(net_rs)
    if n == 0:
        return {"n": 0, "win_rate_pct": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf_net": 0.0}
    wr = sum(1 for x in net_rs if x > 0) / n * 100.0
    gp = sum(x for x in net_rs if x > 0)
    gl = -sum(x for x in net_rs if x < 0)
    pf = gp / gl if gl > 0 else 99.0
    return {
        "n": n,
        "win_rate_pct": round(wr, 2),
        "exp_net_r": round(sum(net_rs) / n, 4),
        "sum_net_r": round(sum(net_rs), 2),
        "pf_net": round(pf, 3),
    }


def perm_diff_p(a, b, rng, n_perm=N_PERM):
    na, nb = len(a), len(b)
    if na == 0 or nb == 0:
        return None, None
    obs = (sum(a) / na) - (sum(b) / nb)
    pooled = list(a) + list(b)
    abs_obs = abs(obs)
    ext = 0
    for _ in range(n_perm):
        rng.shuffle(pooled)
        diff = (sum(pooled[:na]) / na) - (sum(pooled[na:]) / nb)
        if abs(diff) >= abs_obs - 1e-12:
            ext += 1
    return round(obs, 4), round((ext + 1) / (n_perm + 1), 4)


def find_confirmed_swings(h, l, idx_closed, lookback, k=2):
    """
    Strictly causal swing highs and lows among closed bars in [idx_closed - lookback + 1, idx_closed].
    A bar i is confirmed as a swing pivot only if all k bars to its right satisfy i + k <= idx_closed.
    """
    start = max(k, idx_closed - lookback + 1)
    stop = idx_closed - k + 1  # exclusive; max i is idx_closed - k
    sh, sl = [], []
    for i in range(start, stop):
        vh = h[i]
        if all(vh >= h[j] for j in range(i - k, i + k + 1) if j != i):
            sh.append((i, vh))
        vl = l[i]
        if all(vl <= l[j] for j in range(i - k, i + k + 1) if j != i):
            sl.append((i, vl))
    return sh, sl


def swing_structure_state(sh, sl):
    """Returns +1 for HH/HL, -1 for LH/LL, 0 otherwise."""
    if len(sh) < 2 or len(sl) < 2:
        return 0
    hh = sh[-1][1] > sh[-2][1]
    hl = sl[-1][1] > sl[-2][1]
    lh = sh[-1][1] < sh[-2][1]
    ll = sl[-1][1] < sl[-2][1]
    if hh and hl:
        return 1
    if lh and ll:
        return -1
    return 0


def compute_mtf_proxy_features(bars, pub_ms):
    """Strictly causal pure-price multi-timeframe structural features before pub_ms."""
    ts1h, o1h, h1h, l1h, c1h, step1h, _, _ = bars["1H"]
    ts4h, o4h, h4h, l4h, c4h, step4h, _, _ = bars["4H"]
    ts1d, o1d, h1d, l1d, c1d, step1d, _, _ = bars["1D"]

    # Last fully closed bar indices
    i1h = bisect.bisect_right(ts1h, pub_ms - step1h) - 1
    i4h = bisect.bisect_right(ts4h, pub_ms - step4h) - 1
    i1d = bisect.bisect_right(ts1d, pub_ms - step1d) - 1
    if i1h < 720 or i4h < 180 or i1d < 35:
        return None

    cur_1h = c1h[i1h]
    ret_7d = (cur_1h - c1h[i1h - 168]) / c1h[i1h - 168]
    ret_14d = (cur_1h - c1h[i1h - 336]) / c1h[i1h - 336]
    ret_30d = (cur_1h - c1h[i1h - 720]) / c1h[i1h - 720]

    def pos_on_1h(lb):
        hi = max(h1h[i1h - lb + 1:i1h + 1])
        lo = min(l1h[i1h - lb + 1:i1h + 1])
        return (cur_1h - lo) / (hi - lo) if hi > lo else 0.5

    pos_7d = pos_on_1h(168)
    pos_14d = pos_on_1h(336)
    pos_30d = pos_on_1h(720)

    # 1D swing structure (lookback 45 closed daily bars, k=2)
    cur_1d = c1d[i1d]
    sh1d, sl1d = find_confirmed_swings(h1d, l1d, i1d, lookback=45, k=2)
    d1_hh_hl = swing_structure_state(sh1d, sl1d)
    # 1D BOS vs last confirmed swing high/low
    d1_bos = 0
    if sh1d and cur_1d > sh1d[-1][1]:
        d1_bos = 1
    elif sl1d and cur_1d < sl1d[-1][1]:
        d1_bos = -1
    # 1D close vs last swing midpoint
    d1_swing_mid_dir = 0
    if sh1d and sl1d:
        mid = 0.5 * (sh1d[-1][1] + sl1d[-1][1])
        d1_swing_mid_dir = 1 if cur_1d >= mid else -1

    # 14D / 30D key swing pivot hold/break on closed 1D bars
    sh14, sl14 = find_confirmed_swings(h1d, l1d, i1d, lookback=14, k=1)
    sh30, sl30 = find_confirmed_swings(h1d, l1d, i1d, lookback=30, k=2)
    pivot_14d_break = 0
    if sh14 and cur_1d > max(v for _, v in sh14):
        pivot_14d_break = 1
    elif sl14 and cur_1d < min(v for _, v in sl14):
        pivot_14d_break = -1
    pivot_14d_hold_mid = 1 if (cur_1d >= 0.5 * (max(h1d[i1d - 14:i1d]) + min(l1d[i1d - 14:i1d]))) else -1

    pivot_30d_break = 0
    if sh30 and cur_1d > max(v for _, v in sh30):
        pivot_30d_break = 1
    elif sl30 and cur_1d < min(v for _, v in sl30):
        pivot_30d_break = -1
    pivot_30d_hold_mid = 1 if (cur_1d >= 0.5 * (max(h1d[i1d - 30:i1d]) + min(l1d[i1d - 30:i1d]))) else -1

    # Holding above prior 14D/30D confirmed swing low (never broke down) vs broken below
    # Also check close >= most recent prior 14D/30D swing low/high
    hold_14d_sl = 1 if (sl14 and cur_1d > sl14[-1][1] and (not sh14 or cur_1d >= 0.5 * (sh14[-1][1] + sl14[-1][1]))) else -1
    hold_30d_sl = 1 if (sl30 and cur_1d > sl30[-1][1] and (not sh30 or cur_1d >= 0.5 * (sh30[-1][1] + sl30[-1][1]))) else -1

    # 4H swing structure (lookback 60 closed 4H bars = 10 days, k=2)
    cur_4h = c4h[i4h]
    sh4h, sl4h = find_confirmed_swings(h4h, l4h, i4h, lookback=60, k=2)
    h4_hh_hl = swing_structure_state(sh4h, sl4h)
    h4_bos = 0
    if sh4h and cur_4h > sh4h[-1][1]:
        h4_bos = 1
    elif sl4h and cur_4h < sl4h[-1][1]:
        h4_bos = -1
    h4_mid_dir = 0
    if sh4h and sl4h:
        h4_mid_dir = 1 if cur_4h >= 0.5 * (sh4h[-1][1] + sl4h[-1][1]) else -1

    # Daily-level sweep low & reclaim / sweep high & reject within last 3 closed 1D bars
    # against the 14D window strictly prior to bar j
    d1_sweep_sig = 0
    for j in range(i1d - 2, i1d + 1):
        if j < 14:
            continue
        p_lo = min(l1d[j - 14:j])
        p_hi = max(h1d[j - 14:j])
        swept_lo = (l1d[j] < p_lo and c1d[j] >= p_lo)
        swept_hi = (h1d[j] > p_hi and c1d[j] <= p_hi)
        if swept_lo and not swept_hi:
            d1_sweep_sig = 1
        elif swept_hi and not swept_lo:
            d1_sweep_sig = -1

    return {
        "ret_7d": ret_7d,
        "ret_14d": ret_14d,
        "ret_30d": ret_30d,
        "pos_7d": pos_7d,
        "pos_14d": pos_14d,
        "pos_30d": pos_30d,
        "d1_hh_hl": d1_hh_hl,
        "d1_bos": d1_bos,
        "d1_swing_mid_dir": d1_swing_mid_dir,
        "pivot_14d_break": pivot_14d_break,
        "pivot_14d_hold_mid": pivot_14d_hold_mid,
        "pivot_30d_break": pivot_30d_break,
        "pivot_30d_hold_mid": pivot_30d_hold_mid,
        "hold_14d_sl": hold_14d_sl,
        "hold_30d_sl": hold_30d_sl,
        "h4_hh_hl": h4_hh_hl,
        "h4_bos": h4_bos,
        "h4_mid_dir": h4_mid_dir,
        "d1_sweep_sig": d1_sweep_sig,
    }


def eval_rule(items, pred_fn):
    """items: list of (year, label_str, feat_dict). pred_fn(feat) -> 'long'|'short'|None."""
    total = len(items)
    tp_l = fn_l = tn_s = fp_s = 0
    for _, y, f in items:
        pred = pred_fn(f)
        if pred is None:
            continue
        if y == "long":
            if pred == "long":
                tp_l += 1
            else:
                fn_l += 1
        else:
            if pred == "short":
                tn_s += 1
            else:
                fp_s += 1
    n_act = tp_l + fn_l + tn_s + fp_s
    cov = (n_act / total * 100.0) if total else 0.0
    acc = ((tp_l + tn_s) / n_act * 100.0) if n_act else 0.0
    tpr = (tp_l / (tp_l + fn_l) * 100.0) if (tp_l + fn_l) else 0.0
    tnr = (tn_s / (tn_s + fp_s) * 100.0) if (tn_s + fp_s) else 0.0
    bal = 0.5 * (tpr + tnr) if ((tp_l + fn_l) > 0 and (tn_s + fp_s) > 0) else 0.0
    return {
        "n_total": total,
        "n_active": n_act,
        "coverage_pct": round(cov, 1),
        "accuracy_pct": round(acc, 2),
        "balanced_acc_pct": round(bal, 2),
        "tpr_long_pct": round(tpr, 2),
        "tnr_short_pct": round(tnr, 2),
    }


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perp 15m & resampling...")
    bars = load_and_resample(MKT_PATH)

    with open(PLANS_JSONL, "r", encoding="utf-8") as f:
        jsonl_plans = [json.loads(line) for line in f]
    jmap = {p["plan_id"]: p for p in jsonl_plans}

    with open(PLANS_CSV, "r", encoding="utf-8") as f:
        csv_rows = list(csv.DictReader(f))

    # =========================================================================
    # Analysis 1: 1,363 non-retro F8 plans multi-timeframe semantic breakdown
    # =========================================================================
    f8_non_retro = [
        p for p in jsonl_plans
        if p.get("playbook_family") == "F8_bias_filter_scenario" and not p.get("retrospective", False)
    ]
    print(f"Analysis 1: Classifying {len(f8_non_retro)} non-retro F8 plans...")

    pillar_counts = Counter()
    pillar_by_tf = defaultdict(Counter)
    pillar_by_macro = defaultdict(Counter)
    pillar_by_dir = defaultdict(Counter)
    pillar_by_pb = defaultdict(Counter)
    tf_counts = Counter()
    macro_counts = Counter()
    dir_counts = Counter()
    pb_counts = Counter()

    # Map plan_id -> classification for Analysis 2
    f8_plan_meta = {}
    vid_f8_plans = defaultdict(list)

    for p in f8_non_retro:
        ls = p.get("level_selection") or {}
        tf_b = classify_tf_bucket(p.get("timeframe"), ls.get("structure_timeframe"))
        mg = tf_macro_group(tf_b)
        dn = normalize_dir_f8(p.get("direction"))
        pb = p.get("playbook_type") or "unknown"
        pillars = classify_f8_pillars(p)

        tf_counts[tf_b] += 1
        macro_counts[mg] += 1
        dir_counts[dn] += 1
        pb_counts[pb] += 1

        for pl in pillars:
            pillar_counts[pl] += 1
            pillar_by_tf[pl][tf_b] += 1
            pillar_by_macro[pl][mg] += 1
            pillar_by_dir[pl][dn] += 1
            pillar_by_pb[pl][pb] += 1

        meta = {
            "plan_id": p["plan_id"],
            "chrono_id": p["chrono_id"],
            "tf_bucket": tf_b,
            "macro_group": mg,
            "direction_norm": dn,
            "playbook_type": pb,
            "pillars": pillars,
        }
        f8_plan_meta[p["plan_id"]] = meta
        vid_f8_plans[p["chrono_id"]].append(meta)

    n_f8 = len(f8_non_retro)
    analysis_1 = {
        "n_f8_non_retro": n_f8,
        "tf_bucket_counts": dict(tf_counts.most_common()),
        "macro_group_counts": dict(macro_counts.most_common()),
        "direction_counts": dict(dir_counts.most_common()),
        "playbook_type_counts": dict(pb_counts.most_common()),
        "pillars": {},
    }
    for pl in PILLAR_ORDER + ["unclassified"]:
        c = pillar_counts[pl]
        if c == 0:
            continue
        analysis_1["pillars"][pl] = {
            "label": PILLAR_LABELS.get(pl, "未分类"),
            "count": c,
            "pct_of_f8": round(c / n_f8 * 100.0, 2),
            "by_tf_bucket": dict(pillar_by_tf[pl]),
            "by_macro_group": dict(pillar_by_macro[pl]),
            "by_direction": dict(pillar_by_dir[pl]),
            "by_playbook_type": dict(pillar_by_pb[pl]),
        }

    # =========================================================================
    # Analysis 2: L3 Alpha attribution by F8 semantic pillar & timeframe
    # =========================================================================
    print("Analysis 2: Running L3 Alpha attribution by F8 pillar & timeframe...")
    f8_csv_counts = defaultdict(Counter)
    vid_pub_ms = {}
    vid_year = {}
    for r in csv_rows:
        cid = r["chrono_id"]
        if cid not in vid_pub_ms:
            vid_pub_ms[cid] = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
            vid_year[cid] = int(r["published_at_utc"][:4])
        if not jmap.get(r["plan_id"], {}).get("retrospective", False):
            if r["family"] == "F8_bias_filter_scenario" and r["direction_norm"] in ("long", "short"):
                f8_csv_counts[cid][r["direction_norm"]] += 1

    video_f8_bias = {}
    for cid, cnt in f8_csv_counts.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            video_f8_bias[cid] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            video_f8_bias[cid] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            video_f8_bias[cid] = "both"

    # Build video-level semantic profile from aligned non-retro F8 plans
    # Also track any_no_trade across all non-retro F8 plans of that video
    vid_semantic_profile = {}
    for cid, bias in video_f8_bias.items():
        if bias not in ("long", "short"):
            continue
        all_p = vid_f8_plans.get(cid, [])
        aligned = [m for m in all_p if m["direction_norm"] == bias]
        if not aligned:
            aligned = all_p
        pillars_aligned = set()
        tfs_aligned = set()
        macros_aligned = set()
        for m in aligned:
            pillars_aligned.update(m["pillars"])
            tfs_aligned.add(m["tf_bucket"])
            macros_aligned.add(m["macro_group"])
        has_htf = "HTF_1W_1D" in macros_aligned
        has_ltf = "LTF_4H_1H" in macros_aligned
        primary_macro = "HTF_1W_1D" if has_htf else ("LTF_4H_1H" if has_ltf else "OTHER")
        tf_combo = "HTF_only" if (has_htf and not has_ltf) else (
            "LTF_only" if (has_ltf and not has_htf) else (
                "HTF+LTF" if (has_htf and has_ltf) else "OTHER"
            )
        )
        has_no_trade_co = any(m["playbook_type"] == "no_trade_filter" for m in all_p)
        vid_semantic_profile[cid] = {
            "bias": bias,
            "pillars": pillars_aligned,
            "tfs": tfs_aligned,
            "macros": macros_aligned,
            "primary_macro": primary_macro,
            "tf_combo": tf_combo,
            "has_no_trade_co": has_no_trade_co,
            "n_aligned_f8": len(aligned),
        }

    # Gather F1/F4 A/B1/B2 plans
    f1_plans, f4_plans = [], []
    for r in csv_rows:
        if r["grade"] not in ("A", "B1", "B2") or not r["trigger_price"]:
            continue
        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        item = {
            "plan_id": r["plan_id"],
            "chrono_id": r["chrono_id"],
            "pub_ms": pub_ms,
            "year": int(r["published_at_utc"][:4]),
            "level": float(r["trigger_price"]),
            "f8_bias": video_f8_bias.get(r["chrono_id"], "none"),
            "family": r["family"],
        }
        if r["family"] == "F1_sweep_reclaim_long":
            f1_plans.append(item)
        elif r["family"] == "F4_resistance_short":
            f4_plans.append(item)

    analysis_2 = {}
    l2_trades_by_tf = {}  # Saved for optional pure-price proxy backtest verification

    for tf in ("15m", "1H", "4H", "1D"):
        bt = bars[tf]
        ts, o, h, l, c, step, hold_b, trig_b = bt
        lb_7d = max(5, int(168 * 3_600_000 // step))

        l2_recs = []
        l3_recs = []
        for plans, direction in ((f1_plans, "long"), (f4_plans, "short")):
            for p in plans:
                idx = bisect.bisect_right(ts, p["pub_ms"])
                if idx >= len(ts) - 2 or idx < lb_7d:
                    continue
                tr = sim_sweep_at(bt, idx, p["level"], direction)
                if not tr:
                    continue
                rec = {
                    "chrono_id": p["chrono_id"],
                    "pub_ms": p["pub_ms"],
                    "year": p["year"],
                    "direction": direction,
                    "net_r": tr[1],
                    "f8_bias": p["f8_bias"],
                }
                l2_recs.append(rec)
                if p["f8_bias"] == direction:
                    l3_recs.append(rec)

        l2_trades_by_tf[tf] = l2_recs
        l2_base = trade_stats([r["net_r"] for r in l2_recs])
        l3_base = trade_stats([r["net_r"] for r in l3_recs])

        by_pillar = {}
        for pl in PILLAR_ORDER:
            w_in = [r["net_r"] for r in l3_recs if pl in vid_semantic_profile[r["chrono_id"]]["pillars"]]
            w_out = [r["net_r"] for r in l3_recs if pl not in vid_semantic_profile[r["chrono_id"]]["pillars"]]
            diff, pval = perm_diff_p(w_in, w_out, rng, N_PERM)
            st = trade_stats(w_in)
            st["diff_vs_without_r"] = diff
            st["perm_p_vs_without"] = pval
            by_pillar[pl] = st

        by_tf_macro = {}
        for mg in ("HTF_1W_1D", "LTF_4H_1H", "HTF_only", "LTF_only", "HTF+LTF"):
            if mg in ("HTF_1W_1D", "LTF_4H_1H"):
                vals = [r["net_r"] for r in l3_recs if vid_semantic_profile[r["chrono_id"]]["primary_macro"] == mg]
            else:
                vals = [r["net_r"] for r in l3_recs if vid_semantic_profile[r["chrono_id"]]["tf_combo"] == mg]
            by_tf_macro[mg] = trade_stats(vals)

        by_tf_detail = {}
        for tb in ("1W", "1D", "4H", "1H"):
            vals = [r["net_r"] for r in l3_recs if tb in vid_semantic_profile[r["chrono_id"]]["tfs"]]
            by_tf_detail[tb] = trade_stats(vals)

        by_pillar_x_macro = {}
        for pl in PILLAR_ORDER:
            for mg in ("HTF_1W_1D", "LTF_4H_1H"):
                vals = [
                    r["net_r"] for r in l3_recs
                    if pl in vid_semantic_profile[r["chrono_id"]]["pillars"]
                    and vid_semantic_profile[r["chrono_id"]]["primary_macro"] == mg
                ]
                by_pillar_x_macro[f"{pl}__{mg}"] = trade_stats(vals)

        with_nt = [r["net_r"] for r in l3_recs if vid_semantic_profile[r["chrono_id"]]["has_no_trade_co"]]
        without_nt = [r["net_r"] for r in l3_recs if not vid_semantic_profile[r["chrono_id"]]["has_no_trade_co"]]
        nt_diff, nt_p = perm_diff_p(with_nt, without_nt, rng, N_PERM)

        analysis_2[tf] = {
            "L2_base": l2_base,
            "L3_base": l3_base,
            "by_pillar": by_pillar,
            "by_tf_macro": by_tf_macro,
            "by_tf_detail": by_tf_detail,
            "by_pillar_x_macro": by_pillar_x_macro,
            "co_no_trade_filter": {
                "with_no_trade": trade_stats(with_nt),
                "without_no_trade": trade_stats(without_nt),
                "diff_r": nt_diff,
                "perm_p": nt_p,
            },
        }
        print(f"  TF={tf:3s} | L2={l2_base['exp_net_r']:+.3f}R(n={l2_base['n']}) | L3={l3_base['exp_net_r']:+.3f}R(n={l3_base['n']})")

    # =========================================================================
    # Analysis 3: Pure-price MTF F8 proxy model (IS 2024-2025 vs OOS 2026)
    # =========================================================================
    print("Analysis 3: Evaluating pure-price MTF F8 proxy rules (IS 2024-2025 vs OOS 2026)...")
    dataset_all = []
    for cid, bias in sorted(video_f8_bias.items()):
        if bias not in ("long", "short"):
            continue
        ft = compute_mtf_proxy_features(bars, vid_pub_ms[cid])
        if ft is None:
            continue
        dataset_all.append((vid_year[cid], bias, ft))

    ds_is = [x for x in dataset_all if x[0] in (2024, 2025)]
    ds_oos = [x for x in dataset_all if x[0] == 2026]
    print(f"  Proxy dataset: IS={len(ds_is)} (L={sum(1 for _,y,_ in ds_is if y=='long')}, S={sum(1 for _,y,_ in ds_is if y=='short')}) | "
          f"OOS={len(ds_oos)} (L={sum(1 for _,y,_ in ds_oos if y=='long')}, S={sum(1 for _,y,_ in ds_oos if y=='short')})")

    def sign_pred(v):
        if v > 0:
            return "long"
        if v < 0:
            return "short"
        return None

    def vote_pred(vals, min_abs=1):
        s = sum(vals)
        if s >= min_abs:
            return "long"
        if s <= -min_abs:
            return "short"
        return None

    # Candidate pure-price rules (single & composite, with/without mid-range 0.35-0.65 filter)
    rules = [
        ("baseline_ret_7d",              "旧版朴素 ret_7d > 0",                          lambda f: sign_pred(f["ret_7d"])),
        ("single_ret_14d",               "纯收益 ret_14d > 0",                            lambda f: sign_pred(f["ret_14d"])),
        ("single_ret_30d",               "纯收益 ret_30d > 0",                            lambda f: sign_pred(f["ret_30d"])),
        ("single_d1_hh_hl",              "1D 摆动 HH/HL vs LH/LL",                        lambda f: sign_pred(f["d1_hh_hl"])),
        ("single_d1_bos",                "1D 突破/跌破最近摆动枢轴 (BOS)",                lambda f: sign_pred(f["d1_bos"])),
        ("single_d1_swing_mid",          "1D 收盘 vs 最近摆动高低中位",                   lambda f: sign_pred(f["d1_swing_mid_dir"])),
        ("single_pivot_14d_hold_mid",    "1D 站稳/跌破前 14D 区间中枢",                   lambda f: sign_pred(f["pivot_14d_hold_mid"])),
        ("single_pivot_30d_hold_mid",    "1D 站稳/跌破前 30D 区间中枢",                   lambda f: sign_pred(f["pivot_30d_hold_mid"])),
        ("single_hold_14d_sl",           "1D 站稳 14D 摆动低点且过中枢",                  lambda f: sign_pred(f["hold_14d_sl"])),
        ("single_hold_30d_sl",           "1D 站稳 30D 摆动低点且过中枢",                  lambda f: sign_pred(f["hold_30d_sl"])),
        ("single_pivot_14d_break",       "1D 突破/跌破前 14D 摆动极值",                   lambda f: sign_pred(f["pivot_14d_break"])),
        ("single_pivot_30d_break",       "1D 突破/跌破前 30D 摆动极值",                   lambda f: sign_pred(f["pivot_30d_break"])),
        ("single_h4_hh_hl",              "4H 摆动 HH/HL vs LH/LL",                        lambda f: sign_pred(f["h4_hh_hl"])),
        ("single_h4_bos",                "4H 突破/跌破最近摆动枢轴 (BOS)",                lambda f: sign_pred(f["h4_bos"])),
        ("single_h4_mid_dir",            "4H 收盘 vs 最近摆动高低中位",                   lambda f: sign_pred(f["h4_mid_dir"])),
        ("single_pos_7d_050",            "7D 区间分位 > 0.50",                            lambda f: "long" if f["pos_7d"] >= 0.50 else "short"),
        ("single_pos_14d_050",           "14D 区间分位 > 0.50",                           lambda f: "long" if f["pos_14d"] >= 0.50 else "short"),
        ("single_pos_30d_050",           "30D 区间分位 > 0.50",                           lambda f: "long" if f["pos_30d"] >= 0.50 else "short"),
        ("single_d1_sweep_3d",           "日线近 3D 扫低收回 / 扫高回落",                 lambda f: sign_pred(f["d1_sweep_sig"])),
        ("single_pos_14d_nomid",         "14D 分位（剔除 0.35~0.65 中段）",               lambda f: "long" if f["pos_14d"] > 0.65 else ("short" if f["pos_14d"] < 0.35 else None)),
        ("single_pos_30d_nomid",         "30D 分位（剔除 0.35~0.65 中段）",               lambda f: "long" if f["pos_30d"] > 0.65 else ("short" if f["pos_30d"] < 0.35 else None)),
        # Composite multi-timeframe pure-price rules
        ("combo_ret7_nomid30",           "ret_7d + 剔除 30D 中段(0.35~0.65)",             lambda f: None if 0.35 <= f["pos_30d"] <= 0.65 else sign_pred(f["ret_7d"])),
        ("combo_ret7_nomid14",           "ret_7d + 剔除 14D 中段(0.35~0.65)",             lambda f: None if 0.35 <= f["pos_14d"] <= 0.65 else sign_pred(f["ret_7d"])),
        ("combo_d1_h4_struct_vote",      "1D结构+1D摆动中枢+4H摆动中枢 投票",             lambda f: vote_pred([f["d1_hh_hl"], f["d1_swing_mid_dir"], f["h4_mid_dir"]], 1)),
        ("combo_mtf_pivot_vote",         "1D(HH/HL)+14D枢轴+30D枢轴+4H中枢 投票",         lambda f: vote_pred([f["d1_hh_hl"], f["pivot_14d_hold_mid"], f["pivot_30d_hold_mid"], f["h4_mid_dir"]], 2)),
        ("combo_d1_14d_30d_all",         "14D枢轴+30D枢轴 同向一致",                      lambda f: vote_pred([f["pivot_14d_hold_mid"], f["pivot_30d_hold_mid"]], 2)),
        ("combo_d1_h4_agree",            "1D摆动中枢 与 4H摆动中枢 同向一致",             lambda f: vote_pred([f["d1_swing_mid_dir"], f["h4_mid_dir"]], 2)),
        ("combo_mtf_vote_nomid30",       "MTF投票(1D/14D/30D/4H) + 剔除30D中段",          lambda f: None if 0.35 <= f["pos_30d"] <= 0.65 else vote_pred([f["d1_hh_hl"], f["pivot_14d_hold_mid"], f["pivot_30d_hold_mid"], f["h4_mid_dir"]], 1)),
        ("combo_mtf_ret7_d1_h4",         "ret_7d + 1D中枢 + 4H中枢 多数投票",             lambda f: vote_pred([1 if f["ret_7d"] > 0 else -1, f["d1_swing_mid_dir"], f["h4_mid_dir"]], 1)),
        ("combo_mtf_ret7_p14_p30",       "ret_7d + 14D分位 + 30D分位 多数投票",           lambda f: vote_pred([1 if f["ret_7d"] > 0 else -1, 1 if f["pos_14d"] >= 0.5 else -1, 1 if f["pos_30d"] >= 0.5 else -1], 1)),
        ("combo_mtf_ret7_p14_p30_nomid", "多数投票(ret7/14D/30D) + 剔除14D中段",          lambda f: None if 0.35 <= f["pos_14d"] <= 0.65 else vote_pred([1 if f["ret_7d"] > 0 else -1, 1 if f["pos_14d"] >= 0.5 else -1, 1 if f["pos_30d"] >= 0.5 else -1], 1)),
        ("combo_ret7_plus_sweep",        "ret_7d 同向或被 1D扫低收回/扫高回落 覆盖",      lambda f: sign_pred(f["d1_sweep_sig"]) if f["d1_sweep_sig"] != 0 else sign_pred(f["ret_7d"])),
        ("combo_d1_30d_plus_sweep",      "30D中枢 + 1D扫低收回/扫高回落 投票",            lambda f: vote_pred([f["pivot_30d_hold_mid"], f["d1_sweep_sig"]], 1)),
        ("combo_d1_hh_hl_ret7_nomid14",  "1D(HH/HL)+ret_7d+4H中枢 + 剔除14D中段",         lambda f: None if 0.35 <= f["pos_14d"] <= 0.65 else vote_pred([f["d1_hh_hl"], 1 if f["ret_7d"] > 0 else -1, f["h4_mid_dir"]], 1)),
    ]

    rule_results = {}
    base_is_bal = base_oos_bal = None
    for rkey, rdesc, rfn in rules:
        m_is = eval_rule(ds_is, rfn)
        m_oos = eval_rule(ds_oos, rfn)
        m_all = eval_rule(dataset_all, rfn)
        if rkey == "baseline_ret_7d":
            base_is_bal = m_is["balanced_acc_pct"]
            base_oos_bal = m_oos["balanced_acc_pct"]
        rule_results[rkey] = {
            "desc": rdesc,
            "IS_2024_2025": m_is,
            "OOS_2026": m_oos,
            "ALL_3Y": m_all,
        }

    for rkey, d in rule_results.items():
        d["IS_2024_2025"]["delta_bal_acc_vs_ret7d"] = round(d["IS_2024_2025"]["balanced_acc_pct"] - base_is_bal, 2)
        d["OOS_2026"]["delta_bal_acc_vs_ret7d"] = round(d["OOS_2026"]["balanced_acc_pct"] - base_oos_bal, 2)

    # Check top proxy rules as L2 trade filters (how much of L3-L2 Alpha do they capture?)
    top_proxy_keys = [
        "baseline_ret_7d",
        "single_pivot_14d_hold_mid",
        "single_pivot_30d_hold_mid",
        "single_d1_swing_mid",
        "single_h4_mid_dir",
        "combo_d1_h4_struct_vote",
        "combo_mtf_ret7_d1_h4",
        "combo_mtf_ret7_p14_p30",
        "combo_ret7_nomid14",
        "combo_mtf_ret7_p14_p30_nomid",
    ]
    rule_fn_map = {k: fn for k, _, fn in rules}
    proxy_l2_filter_test = {}
    for pk in top_proxy_keys:
        fn = rule_fn_map[pk]
        proxy_l2_filter_test[pk] = {}
        for tf in ("15m", "1H", "4H", "1D"):
            all_v, is_v, oos_v = [], [], []
            for r in l2_trades_by_tf[tf]:
                ft = compute_mtf_proxy_features(bars, r["pub_ms"])
                if ft is None:
                    continue
                pred = fn(ft)
                if pred == r["direction"]:
                    all_v.append(r["net_r"])
                    if r["year"] in (2024, 2025):
                        is_v.append(r["net_r"])
                    elif r["year"] == 2026:
                        oos_v.append(r["net_r"])
            proxy_l2_filter_test[pk][tf] = {
                "ALL": trade_stats(all_v),
                "IS_2024_2025": trade_stats(is_v),
                "OOS_2026": trade_stats(oos_v),
            }

    # Save JSON
    output = {
        "meta": {
            "datasource": "market/bybit_BTCUSDT_perp_15m.csv",
            "exogenous_indicators": "NONE",
            "strict_causal": True,
            "maker_fee": MAKER_COST,
            "taker_cost_incl_slip": TAKER_COST,
            "stop_buffer_pct": BUF_PCT,
            "tp_r": TP_R,
            "seed": SEED,
            "n_f8_non_retro": n_f8,
            "n_videos_f8_dir": len(dataset_all),
            "n_is_2024_2025": len(ds_is),
            "n_oos_2026": len(ds_oos),
        },
        "analysis_1_f8_semantics": analysis_1,
        "analysis_2_l3_alpha_by_semantics": analysis_2,
        "analysis_3_pure_price_proxy": {
            "rules": rule_results,
            "l2_trade_filter_check": proxy_l2_filter_test,
        },
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"\nWrote JSON: {OUT_JSON}")

    # Build Markdown Report
    md = [
        "# F8 多周期结构语义拆解与纯价格代理建模报告",
        "",
        f"- **数据来源**：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D` K 线）",
        f"- **硬约束**：**零外源指标**（无 EMA/MA/RSI/ATR/布林带）、严格因果（仅使用发布前已收盘 K 线）、扫损锚点+`0.30%`缓冲、固定 `2R`、同柱冲突先止损、Bybit VIP0（Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`）",
        f"- **样本规模**：非回顾 F8 计划 **{n_f8}** 条；方向明确的 `VIDEO_F8_BIAS` 视频 **{len(dataset_all)}** 期（IS `2024–2025` = **{len(ds_is)}** 期 [L={sum(1 for _,y,_ in ds_is if y=='long')}, S={sum(1 for _,y,_ in ds_is if y=='short')}]；OOS `2026` = **{len(ds_oos)}** 期 [L={sum(1 for _,y,_ in ds_oos if y=='long')}, S={sum(1 for _,y,_ in ds_oos if y=='short')}]）",
        "",
        "## 1. 1,363 条非回顾 F8 计划的多周期语义分类（可多标签）",
        "",
        "### 1.1 周期分布与方向分布",
        f"- **周期桶**：{', '.join(f'`{k}`={v} ({v/n_f8*100:.1f}%)' for k, v in tf_counts.most_common())}",
        f"- **宏/微观分组**：`HTF_1W_1D`={macro_counts['HTF_1W_1D']} ({macro_counts['HTF_1W_1D']/n_f8*100:.1f}%), `LTF_4H_1H`={macro_counts['LTF_4H_1H']} ({macro_counts['LTF_4H_1H']/n_f8*100:.1f}%), `OTHER`={macro_counts['OTHER']} ({macro_counts['OTHER']/n_f8*100:.1f}%)",
        f"- **方向归一化**：{', '.join(f'`{k}`={v} ({v/n_f8*100:.1f}%)' for k, v in dir_counts.most_common())}",
        "",
        "### 1.2 六大语义支柱分布",
        "| 语义支柱 | 命中计划数 | 占比 | 1W | 1D | 4H | 1H | 15m/小级别 | 盘口/其他 | long | short | non_dir |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for pl in PILLAR_ORDER:
        d = analysis_1["pillars"][pl]
        btf = d["by_tf_bucket"]
        bdr = d["by_direction"]
        md.append(
            f"| `{pl}` ({d['label']}) | {d['count']} | {d['pct_of_f8']:.1f}% | "
            f"{btf.get('1W', 0)} | {btf.get('1D', 0)} | {btf.get('4H', 0)} | {btf.get('1H', 0)} | "
            f"{btf.get('15m/小级别', 0)} | {btf.get('盘口/其他', 0)} | "
            f"{bdr.get('long', 0)} | {bdr.get('short', 0)} | {bdr.get('non_directional', 0)} |"
        )
    if "unclassified" in analysis_1["pillars"]:
        du = analysis_1["pillars"]["unclassified"]
        md.append(f"| `unclassified` (未分类) | {du['count']} | {du['pct_of_f8']:.1f}% | - | - | - | - | - | - | - | - | - |")

    md += [
        "",
        "## 2. F8 语义支柱与周期的 Alpha 贡献拆解（基于 `L3` 实盘交易）",
        "",
        "### 2.1 四周期基准：`L2`（精确触发位）vs `L3`（顺同视频 `VIDEO_F8_BIAS`）",
        "| 执行周期 | L2 基准 (n / WR / 净期望 R / PF) | L3 基准 (n / WR / 净期望 R / PF) | L3 - L2 |",
        "| :--- | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        l2 = analysis_2[tf]["L2_base"]
        l3 = analysis_2[tf]["L3_base"]
        md.append(
            f"| {tf} | n={l2['n']} / {l2['win_rate_pct']:.1f}% / `{l2['exp_net_r']:+.3f}R` / PF={l2['pf_net']:.2f} | "
            f"n={l3['n']} / {l3['win_rate_pct']:.1f}% / `{l3['exp_net_r']:+.3f}R` / PF={l3['pf_net']:.2f} | "
            f"`{l3['exp_net_r'] - l2['exp_net_r']:+.3f}R` |"
        )

    md += [
        "",
        "### 2.2 按六大语义支柱分组（`15m / 1H / 4H / 1D`）",
        "| 语义支柱 | 15m (n / WR / 净R / PF / Δvs无) | 1H (n / WR / 净R / PF / Δvs无) | 4H (n / WR / 净R / PF / Δvs无) | 1D (n / WR / 净R / PF / Δvs无) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for pl in PILLAR_ORDER:
        cells = []
        for tf in ("15m", "1H", "4H", "1D"):
            s = analysis_2[tf]["by_pillar"][pl]
            ds = f"{s['diff_vs_without_r']:+.3f}R(p={s['perm_p_vs_without']:.2f})" if s["diff_vs_without_r"] is not None else "N/A"
            cells.append(f"n={s['n']}, {s['win_rate_pct']:.1f}%, `{s['exp_net_r']:+.3f}R`, PF={s['pf_net']:.2f}, {ds}")
        md.append(f"| `{pl}` ({PILLAR_LABELS[pl]}) | " + " | ".join(cells) + " |")

    md += [
        "",
        "### 2.3 按 F8 依据周期分组（`HTF_1W_1D` vs `LTF_4H_1H` 及细分周期）",
        "| F8 周期分组 | 15m (n / WR / 净R / PF) | 1H (n / WR / 净R / PF) | 4H (n / WR / 净R / PF) | 1D (n / WR / 净R / PF) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for mg in ("HTF_1W_1D", "LTF_4H_1H", "HTF_only", "LTF_only", "HTF+LTF"):
        cells = []
        for tf in ("15m", "1H", "4H", "1D"):
            s = analysis_2[tf]["by_tf_macro"][mg]
            cells.append(f"n={s['n']}, {s['win_rate_pct']:.1f}%, `{s['exp_net_r']:+.3f}R`, PF={s['pf_net']:.2f}")
        md.append(f"| `{mg}` | " + " | ".join(cells) + " |")
    for tb in ("1W", "1D", "4H", "1H"):
        cells = []
        for tf in ("15m", "1H", "4H", "1D"):
            s = analysis_2[tf]["by_tf_detail"][tb]
            cells.append(f"n={s['n']}, {s['win_rate_pct']:.1f}%, `{s['exp_net_r']:+.3f}R`, PF={s['pf_net']:.2f}")
        md.append(f"| 含 `{tb}` | " + " | ".join(cells) + " |")

    md += [
        "",
        "## 3. 纯价格多周期 F8 代理模型（零外源指标，IS `2024–2025` vs OOS `2026`）",
        "",
        "| 规则键 | 描述 | IS 覆盖率 | IS Acc | IS BalAcc (Δvs ret7d) | OOS 覆盖率 | OOS Acc | OOS BalAcc (Δvs ret7d) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    sorted_rules = sorted(
        rule_results.items(),
        key=lambda kv: (kv[1]["OOS_2026"]["balanced_acc_pct"], kv[1]["IS_2024_2025"]["balanced_acc_pct"]),
        reverse=True,
    )
    for rkey, d in sorted_rules:
        mis, moos = d["IS_2024_2025"], d["OOS_2026"]
        md.append(
            f"| `{rkey}` | {d['desc']} | {mis['coverage_pct']:.1f}% | {mis['accuracy_pct']:.1f}% | "
            f"**{mis['balanced_acc_pct']:.1f}%** ({mis['delta_bal_acc_vs_ret7d']:+.1f}) | "
            f"{moos['coverage_pct']:.1f}% | {moos['accuracy_pct']:.1f}% | "
            f"**{moos['balanced_acc_pct']:.1f}%** ({moos['delta_bal_acc_vs_ret7d']:+.1f}) |"
        )

    md += [
        "",
        "### 3.1 Top 纯价格代理规则作为 `L2` 过滤器的实盘期望净 R 检验（全周期 / IS / OOS）",
        "| 代理规则 | 15m (ALL / IS / OOS) | 1H (ALL / IS / OOS) | 4H (ALL / IS / OOS) | 1D (ALL / IS / OOS) |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for pk in top_proxy_keys:
        cells = []
        for tf in ("15m", "1H", "4H", "1D"):
            a = proxy_l2_filter_test[pk][tf]["ALL"]
            i = proxy_l2_filter_test[pk][tf]["IS_2024_2025"]
            o = proxy_l2_filter_test[pk][tf]["OOS_2026"]
            cells.append(f"`{a['exp_net_r']:+.3f}`(n={a['n']}) / `{i['exp_net_r']:+.2f}` / `{o['exp_net_r']:+.2f}`")
        md.append(f"| `{pk}` | " + " | ".join(cells) + " |")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print(f"Wrote MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
