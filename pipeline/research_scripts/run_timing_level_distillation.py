#!/usr/bin/env python3
"""
Task 2: Mainline A — Timing, Level Selection & F8 Bias Rule Distillation
        + Video-Free Independent Algorithm Verification (3Y Bybit BTCUSDT Perp)

ZERO exogenous indicators (NO EMA/MA/RSI/ATR/BB).
Strict anti-lookahead: all features & swing levels strictly use closed past bars.
Same-bar SL/TP conflict => SL first. Bybit VIP0 fees (Maker 0.02%, Taker 0.055% + slip 0.03%).
"""
import bisect
import csv
import datetime as dt
import json
import os
import random
import statistics
from collections import Counter, defaultdict

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))

MKT_PATH = os.path.join(REPO_ROOT, "market", "bybit_BTCUSDT_perp_15m.csv")
PLANS_CSV = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")
PLANS_JSONL = os.path.join(REPO_ROOT, "dataset", "trade_plans.jsonl")
ATTR_JSON = os.path.join(REPO_ROOT, "reports", "experiments", "2026-12-24_full_attribution_results.json")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_distillation_rules_results.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_timing_level_distillation.md")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030
SEED = 42
N_PERM = 1000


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
    if na == 0 or nb == 0:
        return None, None, None
    ma, mb = sum(a) / na, sum(b) / nb
    obs = ma - mb
    pooled = list(a) + list(b)
    ext = 0
    abs_obs = abs(obs)
    for _ in range(n_perm):
        rng.shuffle(pooled)
        pa = sum(pooled[:na]) / na
        pb = sum(pooled[na:]) / nb
        if abs(pa - pb) >= abs_obs - 1e-12:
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


def compute_price_features(bars_1h, pub_ms):
    """Strictly causal pre-publish price structure features on closed 1H bars."""
    ts, o, h, l, c, step, _, _ = bars_1h
    # last fully closed 1H bar has open_time_ms <= pub_ms - step
    idx = bisect.bisect_right(ts, pub_ms - step) - 1
    if idx < 720:
        return None
    cur = c[idx]

    def ret_lb(lb):
        return (cur - c[idx - lb]) / c[idx - lb] * 100.0

    def rng_lb(lb):
        hi = max(h[idx - lb + 1:idx + 1])
        lo = min(l[idx - lb + 1:idx + 1])
        return (hi - lo) / cur * 100.0

    def pos_lb(lb):
        hi = max(h[idx - lb + 1:idx + 1])
        lo = min(l[idx - lb + 1:idx + 1])
        return (cur - lo) / (hi - lo) if hi > lo else 0.5

    return {
        "spot": cur,
        "ret_24h": ret_lb(24),
        "ret_72h": ret_lb(72),
        "ret_7d": ret_lb(168),
        "range_24h": rng_lb(24),
        "range_72h": rng_lb(72),
        "range_7d": rng_lb(168),
        "pos_7d": pos_lb(168),
        "pos_30d": pos_lb(720),
    }


LEVEL_TAGS = [
    ("equal_hl", ("平行", "等低", "等高", "双底", "双顶", "多重底", "多重顶")),
    ("prior_hl", ("前低", "前高", "前面这个低点", "前面低点", "前面高点", "前面这样一个低点", "前面这样一个高点")),
    ("iconic_hl", ("标志性", "关键低点", "关键高点", "重要低点", "重要高点")),
    ("range_edge", ("盘整", "区间", "震荡", "箱体", "三角形", "通道", "边界", "上沿", "下沿", "上边", "下边")),
    ("fib", ("0.618", "0.66", "0.5", "0.382", "0.786", "斐波那契", "fib")),
    ("poc_va", ("POC", "VAL", "VAH", "成交量", "筹码", "密集区")),
    ("gap_fvg", ("缺口", "CME", "FVG", "失衡")),
    ("neckline_tl", ("颈线", "M ", "M顶", "W底", "斜线", "趋势线")),
    ("impulse_hl", ("急跌", "自然反弹", "插针", "针尖")),
    ("sr_label", ("支撑", "阻力", "压力", "互换", "顶底")),
    ("round_num", ("整数", "000", "40k", "50k", "60k", "70k", "80k", "90k", "100k")),
]


def tag_structure(text):
    t = (text or "").strip()
    tl = t.lower()
    tags = []
    for name, kws in LEVEL_TAGS:
        if any(kw.lower() in tl for kw in kws):
            tags.append(name)
    return tags if tags else ["other"]


def find_swing_levels(h, l, end_idx, lookback_bars, k=3, is_low=True):
    """Strictly causal local k-bar swing lows/highs strictly closed before end_idx."""
    start = max(k, end_idx - lookback_bars)
    stop = end_idx - k  # ensures all k right-side bars are strictly < end_idx
    pts = []
    for i in range(start, stop):
        if is_low:
            v = l[i]
            if all(v <= l[j] for j in range(i - k, i + k + 1) if j != i):
                pts.append((i, v))
        else:
            v = h[i]
            if all(v >= h[j] for j in range(i - k, i + k + 1) if j != i):
                pts.append((i, v))
    return pts


def match_level_geometry(level, bars_tuple, pub_ms, is_low=True, k=3, lb_days=14):
    ts, o, h, l, c, step, _, _ = bars_tuple
    idx = bisect.bisect_right(ts, pub_ms)
    lb_bars = int(lb_days * 86_400_000 // step)
    if idx < lb_bars + k + 1:
        return None
    pts = find_swing_levels(h, l, idx, lb_bars, k=k, is_low=is_low)
    if not pts:
        return {"match_03": False, "match_05": False, "cluster_03": 0, "cluster_05": 0, "nearest_dist_pct": None}
    dists = [abs(v - level) / level * 100.0 for _, v in pts]
    nearest = min(dists)
    c03 = sum(1 for d in dists if d <= 0.3)
    c05 = sum(1 for d in dists if d <= 0.5)
    return {
        "match_03": c03 >= 1,
        "match_05": c05 >= 1,
        "cluster_03": c03,
        "cluster_05": c05,
        "nearest_dist_pct": nearest,
    }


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
    return (gross_pct / stop_dist, net_pct / stop_dist, yr, reason)


def run_distilled_algo(bars_tuple, tf_name, direction, mode, start_ms, end_ms):
    """
    Completely video-free distilled algorithm backtest.
    Uses ONLY closed past bars:
      - Swing low/high points (k bars each side) in prior 14D window
      - Multi-touch equal low/high cluster: >=2 swing points within 0.5% tolerance
      - Timing filters (zero exogenous indicators):
          D1_multitouch: pure multi-touch swing level sweep-reclaim/reject
          D2_mt_range_edge: D1 + 30D normalized position (<=0.45 long, >=0.55 short)
          D3_mt_7d_bias: D1 + 7D return bias proxy for F8 (>=0 long, <=0 short)
          D4_mt_edge_bias: D1 + both range-edge (<=0.45/>=0.55) and 7D bias (>=0/<=0)
    """
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    is_low = (direction == "long")

    # TF-scaled swing & lookback counts (pure time, zero indicators)
    k_map = {"15m": 4, "1H": 3, "4H": 2, "1D": 2}
    k = k_map[tf_name]
    lb_14d = int(14 * 86_400_000 // step)
    lb_7d = int(7 * 86_400_000 // step)
    lb_30d = int(30 * 86_400_000 // step)
    cooldown = max(1, hold_bars // 4)
    refresh_every = max(1, int(24 * 3_600_000 // step) if tf_name != "1D" else 1)

    # Precompute causal swing indices once for speed
    swing_idxs = []
    swing_vals = []
    for i in range(k, n - k):
        if is_low:
            v = l[i]
            if all(v <= l[j] for j in range(i - k, i + k + 1) if j != i):
                swing_idxs.append(i)
                swing_vals.append(v)
        else:
            v = h[i]
            if all(v >= h[j] for j in range(i - k, i + k + 1) if j != i):
                swing_idxs.append(i)
                swing_vals.append(v)

    # Cache multi-touch cluster levels periodically (strictly causal: swing_idx <= i - k - 1)
    active_levels = []
    trades = []
    last_entry = -999999
    start_i = max(lb_30d, lb_14d + k + 1)

    for i in range(start_i, n - 2):
        t = ts[i]
        if t < start_ms or t > end_ms:
            continue

        if (i - start_i) % refresh_every == 0 or not active_levels:
            cutoff_hi = i - k - 1
            cutoff_lo = i - lb_14d
            hi_pos = bisect.bisect_right(swing_idxs, cutoff_hi)
            lo_pos = bisect.bisect_left(swing_idxs, cutoff_lo)
            cand_vals = swing_vals[lo_pos:hi_pos]
            cand_idxs = swing_idxs[lo_pos:hi_pos]
            clusters = []
            used = [False] * len(cand_vals)
            for a in range(len(cand_vals)):
                if used[a]:
                    continue
                ref = cand_vals[a]
                members = [a]
                for b in range(a + 1, len(cand_vals)):
                    if not used[b] and abs(cand_vals[b] - ref) / ref <= 0.005:
                        # ensure distinct swings separated by >= max(2, k) bars
                        if abs(cand_idxs[b] - cand_idxs[members[-1]]) >= max(2, k):
                            members.append(b)
                            used[b] = True
                if len(members) >= 2:
                    used[a] = True
                    avg_lvl = sum(cand_vals[m] for m in members) / len(members)
                    clusters.append((avg_lvl, len(members)))
            # Keep closest active cluster levels below (for long) or above (for short) current price
            cur = c[i - 1]
            if is_low:
                below = [lvl for lvl, cnt in clusters if lvl <= cur * 1.005 and lvl >= cur * 0.90]
                below.sort(reverse=True)
                active_levels = below[:3]
            else:
                above = [lvl for lvl, cnt in clusters if lvl >= cur * 0.995 and lvl <= cur * 1.10]
                above.sort()
                active_levels = above[:3]

        if not active_levels or i <= last_entry + cooldown:
            continue

        # Check timing filter strictly from closed bars ending at i-1
        if mode in ("D2_mt_range_edge", "D4_mt_edge_bias"):
            hi30 = max(h[i - lb_30d:i])
            lo30 = min(l[i - lb_30d:i])
            pos30 = (c[i - 1] - lo30) / (hi30 - lo30) if hi30 > lo30 else 0.5
            if direction == "long" and pos30 > 0.45:
                continue
            if direction == "short" and pos30 < 0.55:
                continue
        if mode in ("D3_mt_7d_bias", "D4_mt_edge_bias"):
            ret7 = (c[i - 1] - c[i - 1 - lb_7d]) / c[i - 1 - lb_7d]
            if direction == "long" and ret7 < 0:
                continue
            if direction == "short" and ret7 > 0:
                continue

        # Sweep & reclaim / reject on bar i against active multi-touch levels
        for lvl in active_levels:
            if is_low:
                if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                    tr = settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars)
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break
            else:
                if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                    tr = settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars)
                    if tr:
                        trades.append(tr)
                        last_entry = i
                    break

    return trades


def calc_stats(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "win_rate_net_pct": 0.0, "exp_gross_r": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf_net": 0.0,
                "by_year_net_r": {"2024": 0.0, "2025": 0.0, "2026": 0.0}}
    gr = [t[0] for t in trades]
    nr = [t[1] for t in trades]
    wr = sum(1 for x in nr if x > 0) / n * 100.0
    gp = sum(x for x in nr if x > 0)
    gl = -sum(x for x in nr if x < 0)
    pf = gp / gl if gl > 0 else 99.0
    by_y = {}
    for y in (2024, 2025, 2026):
        yt = [t[1] for t in trades if t[2] == y]
        by_y[str(y)] = round(sum(yt) / len(yt), 3) if yt else 0.0
    return {
        "n": n,
        "win_rate_net_pct": round(wr, 2),
        "exp_gross_r": round(sum(gr) / n, 4),
        "exp_net_r": round(sum(nr) / n, 4),
        "sum_net_r": round(sum(nr), 2),
        "pf_net": round(pf, 3),
        "by_year_net_r": by_y,
    }


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perp 15m & resampling...")
    bars = load_and_resample(MKT_PATH)

    with open(PLANS_JSONL, "r", encoding="utf-8") as f:
        jmap = {p["plan_id"]: p for p in (json.loads(line) for line in f)}

    with open(PLANS_CSV, "r", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    # Build video-level metadata & F8 bias
    f8_counts = defaultdict(Counter)
    videos = {}
    for r in rows:
        cid = r["chrono_id"]
        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        if cid not in videos:
            videos[cid] = {
                "chrono_id": cid,
                "pub_ms": pub_ms,
                "has_f1_ab": False,
                "has_f4_ab": False,
                "has_f1f4_ab": False,
                "f8_bias": "none",
            }
        if r["grade"] in ("A", "B1", "B2") and r["trigger_price"]:
            if r["family"] == "F1_sweep_reclaim_long":
                videos[cid]["has_f1_ab"] = True
                videos[cid]["has_f1f4_ab"] = True
            elif r["family"] == "F4_resistance_short":
                videos[cid]["has_f4_ab"] = True
                videos[cid]["has_f1f4_ab"] = True
        if not jmap[r["plan_id"]].get("retrospective", False):
            if r["family"] == "F8_bias_filter_scenario" and r["direction_norm"] in ("long", "short"):
                f8_counts[cid][r["direction_norm"]] += 1

    for cid, cnt in f8_counts.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            videos[cid]["f8_bias"] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            videos[cid]["f8_bias"] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            videos[cid]["f8_bias"] = "both"

    # Compute causal 1H price structure features per video
    feat_keys = ["ret_24h", "ret_72h", "ret_7d", "range_24h", "range_72h", "range_7d", "pos_7d", "pos_30d"]
    vid_feats = {}
    for cid, v in videos.items():
        ft = compute_price_features(bars["1H"], v["pub_ms"])
        if ft:
            vid_feats[cid] = ft

    def compare_video_sets(name, cids_a, cids_b):
        out = {"n_a": len(cids_a), "n_b": len(cids_b), "features": {}}
        for fk in feat_keys:
            va = [vid_feats[c][fk] for c in cids_a if c in vid_feats]
            vb = [vid_feats[c][fk] for c in cids_b if c in vid_feats]
            ma, mb, p = perm_diff_p(va, vb, rng, N_PERM)
            out["features"][fk] = {
                "a": summary_vec(va),
                "b": summary_vec(vb),
                "diff_mean": round(ma - mb, 4) if ma is not None else None,
                "p_value": p,
            }
        return out

    all_cids = list(vid_feats.keys())
    timing_comparisons = {
        "f1f4_video_vs_non": compare_video_sets(
            "F1/F4 Video vs Non",
            [c for c in all_cids if videos[c]["has_f1f4_ab"]],
            [c for c in all_cids if not videos[c]["has_f1f4_ab"]],
        ),
        "f1_video_vs_non": compare_video_sets(
            "F1 Video vs Non",
            [c for c in all_cids if videos[c]["has_f1_ab"]],
            [c for c in all_cids if not videos[c]["has_f1_ab"]],
        ),
        "f4_video_vs_non": compare_video_sets(
            "F4 Video vs Non",
            [c for c in all_cids if videos[c]["has_f4_ab"]],
            [c for c in all_cids if not videos[c]["has_f4_ab"]],
        ),
        "f8_long_vs_short": compare_video_sets(
            "F8 Long vs Short",
            [c for c in all_cids if videos[c]["f8_bias"] == "long"],
            [c for c in all_cids if videos[c]["f8_bias"] == "short"],
        ),
    }

    # Plan-level features: win vs loss (15m outcome from CSV mapped or causal re-sim)
    f1f4_plans = [r for r in rows if r["family"] in ("F1_sweep_reclaim_long", "F4_resistance_short")
                  and r["grade"] in ("A", "B1", "B2") and r["trigger_price"]]
    win_cids_15m, loss_cids_15m = [], []
    tag_win, tag_loss = Counter(), Counter()
    tag_counts = {"F1": Counter(), "F4": Counter()}
    dist_stats = {"F1": [], "F4": []}
    geom_stats = {"F1": {"1H_14d": [], "1H_30d": [], "4H_30d": []}, "F4": {"1H_14d": [], "1H_30d": [], "4H_30d": []}}

    for r in f1f4_plans:
        fam = "F1" if r["family"] == "F1_sweep_reclaim_long" else "F4"
        is_low = (fam == "F1")
        p_json = jmap[r["plan_id"]]
        ls = p_json.get("level_selection") or {}
        tags = tag_structure(ls.get("structure", ""))
        for t in tags:
            tag_counts[fam][t] += 1

        cid = r["chrono_id"]
        lvl = float(r["trigger_price"])
        if cid in vid_feats:
            spot = vid_feats[cid]["spot"]
            dist_pct = (lvl - spot) / spot * 100.0
            dist_stats[fam].append(dist_pct)

        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        g1 = match_level_geometry(lvl, bars["1H"], pub_ms, is_low=is_low, k=3, lb_days=14)
        g2 = match_level_geometry(lvl, bars["1H"], pub_ms, is_low=is_low, k=3, lb_days=30)
        g3 = match_level_geometry(lvl, bars["4H"], pub_ms, is_low=is_low, k=2, lb_days=30)
        if g1:
            geom_stats[fam]["1H_14d"].append(g1)
        if g2:
            geom_stats[fam]["1H_30d"].append(g2)
        if g3:
            geom_stats[fam]["4H_30d"].append(g3)

        if r["bybit_15m_triggered"] == "True" and r["bybit_15m_net_r"]:
            nr = float(r["bybit_15m_net_r"])
            if nr > 0:
                win_cids_15m.append(cid)
                for t in tags:
                    tag_win[t] += 1
            else:
                loss_cids_15m.append(cid)
                for t in tags:
                    tag_loss[t] += 1

    timing_comparisons["f1f4_win_vs_loss_15m"] = compare_video_sets(
        "F1/F4 Win vs Loss (15m)", win_cids_15m, loss_cids_15m
    )

    def summarize_geom(glist):
        n = len(glist)
        if not n:
            return {"n": 0}
        return {
            "n": n,
            "match_03_pct": round(sum(1 for g in glist if g["match_03"]) / n * 100, 1),
            "match_05_pct": round(sum(1 for g in glist if g["match_05"]) / n * 100, 1),
            "multitouch_03_pct": round(sum(1 for g in glist if g["cluster_03"] >= 2) / n * 100, 1),
            "multitouch_05_pct": round(sum(1 for g in glist if g["cluster_05"] >= 2) / n * 100, 1),
            "median_nearest_dist_pct": round(statistics.median(g["nearest_dist_pct"] for g in glist), 3),
        }

    level_distillation = {}
    for fam in ("F1", "F4"):
        abs_d = [abs(x) for x in dist_stats[fam]]
        level_distillation[fam] = {
            "n_plans": len(dist_stats[fam]),
            "signed_dist_pct": summary_vec(dist_stats[fam]),
            "abs_dist_pct": summary_vec(abs_d),
            "structure_tags": dict(tag_counts[fam].most_common()),
            "geometry_match": {k: summarize_geom(v) for k, v in geom_stats[fam].items()},
        }
    level_distillation["tag_win_vs_loss_15m"] = {
        "win": dict(tag_win.most_common()),
        "loss": dict(tag_loss.most_common()),
    }

    # Video-free independent algorithm backtest across 4 TFs
    print("\nRunning video-free distilled algorithm backtests (3Y Bybit Perp, 4 TFs)...")
    start_ms = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
    end_ms = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

    modes = ["D1_multitouch", "D2_mt_range_edge", "D3_mt_7d_bias", "D4_mt_edge_bias"]
    algo_results = {}
    for tf in ("15m", "1H", "4H", "1D"):
        algo_results[tf] = {"F1": {}, "F4": {}, "F1+F4": {}}
        for mode in modes:
            f1_tr = run_distilled_algo(bars[tf], tf, "long", mode, start_ms, end_ms)
            f4_tr = run_distilled_algo(bars[tf], tf, "short", mode, start_ms, end_ms)
            algo_results[tf]["F1"][mode] = calc_stats(f1_tr)
            algo_results[tf]["F4"][mode] = calc_stats(f4_tr)
            algo_results[tf]["F1+F4"][mode] = calc_stats(f1_tr + f4_tr)
        print(f"  TF={tf:3s} | " + " | ".join(
            f"{m[:2]}={algo_results[tf]['F1+F4'][m]['exp_net_r']:+.3f}(n={algo_results[tf]['F1+F4'][m]['n']})"
            for m in modes
        ))

    # Load Task 1 attribution results for direct comparison if present
    baseline_ref = {}
    if os.path.exists(ATTR_JSON):
        with open(ATTR_JSON, "r", encoding="utf-8") as f:
            attr = json.load(f)
        for tf in ("15m", "1H", "4H", "1D"):
            baseline_ref[tf] = {}
            for fam in ("F1", "F4", "F1+F4"):
                baseline_ref[tf][fam] = {
                    k: attr["layers"][tf][fam][k]
                    for k in ("L0_72h", "L2_exact", "L3_f8")
                }

    out = {
        "meta": {
            "datasource": "market/bybit_BTCUSDT_perp_15m.csv",
            "exogenous_indicators": "NONE",
            "n_videos_total": len(videos),
            "n_videos_with_1h_features": len(vid_feats),
            "n_f1_ab": len(dist_stats["F1"]),
            "n_f4_ab": len(dist_stats["F4"]),
            "seed": SEED,
        },
        "timing_and_f8_features": timing_comparisons,
        "level_distillation": level_distillation,
        "distilled_algo_backtest": algo_results,
        "baseline_comparison_ref": baseline_ref,
    }
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\nWrote JSON: {OUT_JSON}")

    # Build Markdown report
    lines = [
        "# 主线 A：择时、选位与 F8 偏向规则蒸馏 + 无视频独立算法验证",
        "",
        f"- **数据来源**：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D` K 线，2024-01-02 ~ 2026-12-22）",
        f"- **样本规模**：{len(videos)} 期视频（其中 {len(vid_feats)} 期有完整 30D 历史 `1H` 特征）；F1 A/B1/B2 = {len(dist_stats['F1'])}，F4 A/B1/B2 = {len(dist_stats['F4'])}",
        f"- **硬约束**：**零外源指标**（无 EMA/MA/RSI/ATR/布林带）、严格因果（仅使用已收盘历史 K 线）、Bybit VIP0 费率 + 滑点、同柱冲突先止损",
        "",
        "## 1. 择时与 F8 偏向特征蒸馏（纯价格结构，均值对比与置换检验 p-value）",
        "",
        "### 1.1 发 F1/F4 视频日 vs 不发 F1/F4 视频日",
        "| 特征 | F1/F4 视频日均值 (n={}) | 非 F1/F4 视频日均值 (n={}) | Δ 均值 | p-value |".format(
            timing_comparisons["f1f4_video_vs_non"]["n_a"], timing_comparisons["f1f4_video_vs_non"]["n_b"]
        ),
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for fk in feat_keys:
        d = timing_comparisons["f1f4_video_vs_non"]["features"][fk]
        star = "*" if (d["p_value"] is not None and d["p_value"] < 0.05) else ""
        lines.append(f"| `{fk}` | {d['a']['mean']} | {d['b']['mean']} | {d['diff_mean']:+.4f} | {d['p_value']:.3f}{star} |")

    lines += [
        "",
        "### 1.2 F8 宏观判多 vs 判空视频日",
        "| 特征 | F8 判多均值 (n={}) | F8 判空均值 (n={}) | Δ 均值 | p-value |".format(
            timing_comparisons["f8_long_vs_short"]["n_a"], timing_comparisons["f8_long_vs_short"]["n_b"]
        ),
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for fk in feat_keys:
        d = timing_comparisons["f8_long_vs_short"]["features"][fk]
        star = "*" if (d["p_value"] is not None and d["p_value"] < 0.05) else ""
        lines.append(f"| `{fk}` | {d['a']['mean']} | {d['b']['mean']} | {d['diff_mean']:+.4f} | {d['p_value']:.3f}{star} |")

    lines += [
        "",
        "### 1.3 F1/F4 盈利样本 vs 亏损样本（15m 结算口径）",
        "| 特征 | 盈利样本均值 (n={}) | 亏损样本均值 (n={}) | Δ 均值 | p-value |".format(
            timing_comparisons["f1f4_win_vs_loss_15m"]["n_a"], timing_comparisons["f1f4_win_vs_loss_15m"]["n_b"]
        ),
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for fk in feat_keys:
        d = timing_comparisons["f1f4_win_vs_loss_15m"]["features"][fk]
        star = "*" if (d["p_value"] is not None and d["p_value"] < 0.05) else ""
        lines.append(f"| `{fk}` | {d['a']['mean']} | {d['b']['mean']} | {d['diff_mean']:+.4f} | {d['p_value']:.3f}{star} |")

    lines += [
        "",
        "## 2. 选位特征蒸馏（结构标签与几何摆动点映射）",
        "",
        "### 2.1 距发布现价距离分布（%）",
        "| 策略组 | n | 有符号距离中位数 | 有符号 IQR | 绝对距离中位数 | 绝对距离 IQR |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for fam in ("F1", "F4"):
        sd = level_distillation[fam]["signed_dist_pct"]
        ad = level_distillation[fam]["abs_dist_pct"]
        lines.append(f"| {fam} | {level_distillation[fam]['n_plans']} | {sd['median']:+.2f}% | [{sd['p25']:+.2f}%, {sd['p75']:+.2f}%] | {ad['median']:.2f}% | [{ad['p25']:.2f}%, {ad['p75']:.2f}%] |")

    lines += [
        "",
        "### 2.2 触发位与历史局部摆动点 / 多触碰聚簇重合度",
        "| 策略组 | 映射窗口 | 0.3% 内命中摆动点 | 0.5% 内命中摆动点 | 0.3% 内≥2次聚簇 | 0.5% 内≥2次聚簇 | 最近摆动点中位距 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for fam in ("F1", "F4"):
        for wk in ("1H_14d", "1H_30d", "4H_30d"):
            g = level_distillation[fam]["geometry_match"][wk]
            lines.append(f"| {fam} | {wk} | {g['match_03_pct']}% | {g['match_05_pct']}% | {g['multitouch_03_pct']}% | {g['multitouch_05_pct']}% | {g['median_nearest_dist_pct']}% |")

    lines += [
        "",
        "### 2.3 `level_selection.structure` 标签分布（多标签计次）",
        f"- **F1 Top 标签**：{', '.join(f'`{k}` ({v})' for k, v in list(level_distillation['F1']['structure_tags'].items())[:8])}",
        f"- **F4 Top 标签**：{', '.join(f'`{k}` ({v})' for k, v in list(level_distillation['F4']['structure_tags'].items())[:8])}",
        "",
        "## 3. 无视频独立算法回测 vs L0 / 博主 L2 / 博主 L3（3 年 Bybit 永续）",
        "",
        "| TF | 策略组 | L0 纯机械(72h) | D1 多触碰 | D2 多触碰+区间边缘 | D3 多触碰+7D顺势 | D4 多触碰+边缘+7D | 博主 L2 精确位 | 博主 L3 精确+F8 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for fam in ("F1", "F4", "F1+F4"):
            def fmtd(d):
                return f"{d['exp_net_r']:+.3f}R (n={d['n']})"
            l0 = fmtd(baseline_ref[tf][fam]["L0_72h"]) if tf in baseline_ref else "N/A"
            l2 = fmtd(baseline_ref[tf][fam]["L2_exact"]) if tf in baseline_ref else "N/A"
            l3 = fmtd(baseline_ref[tf][fam]["L3_f8"]) if tf in baseline_ref else "N/A"
            ar = algo_results[tf][fam]
            lines.append(
                f"| {tf} | {fam} | {l0} | {fmtd(ar['D1_multitouch'])} | {fmtd(ar['D2_mt_range_edge'])} | "
                f"{fmtd(ar['D3_mt_7d_bias'])} | {fmtd(ar['D4_mt_edge_bias'])} | {l2} | {l3} |"
            )

    lines += [
        "",
        "### 3.1 Alpha 复现率量化（无视频最优规则 vs 博主 L2-L0 / L3-L0，以 `F1+F4` 为例）",
        "",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        if tf not in baseline_ref:
            continue
        l0_r = baseline_ref[tf]["F1+F4"]["L0_72h"]["exp_net_r"]
        l2_r = baseline_ref[tf]["F1+F4"]["L2_exact"]["exp_net_r"]
        l3_r = baseline_ref[tf]["F1+F4"]["L3_f8"]["exp_net_r"]
        best_m = max(modes, key=lambda m: algo_results[tf]["F1+F4"][m]["exp_net_r"])
        best_r = algo_results[tf]["F1+F4"][best_m]["exp_net_r"]
        gap_l2 = l2_r - l0_r
        gap_l3 = l3_r - l0_r
        rep_l2 = f"{(best_r - l0_r) / gap_l2 * 100:.1f}%" if abs(gap_l2) > 1e-4 else "N/A"
        rep_l3 = f"{(best_r - l0_r) / gap_l3 * 100:.1f}%" if abs(gap_l3) > 1e-4 else "N/A"
        lines.append(
            f"- **{tf}**：最优无视频规则 `{best_m}` (`{best_r:+.3f}R`, n={algo_results[tf]['F1+F4'][best_m]['n']}) "
            f"vs L0 (`{l0_r:+.3f}R`)；相对 L2-L0 (`{gap_l2:+.3f}R`) 复现率 **{rep_l2}**；"
            f"相对 L3-L0 (`{gap_l3:+.3f}R`) 复现率 **{rep_l3}**"
        )

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
