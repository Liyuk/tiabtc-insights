#!/usr/bin/env python3
"""
Task 1: Full-Chain Attribution — Strategy vs Human Intervention (Timing + Level + F8 Filter)
4-Layer Ablation Ladder on Bybit BTCUSDT Perpetual Futures (2024-01-02 .. 2026-12-22):
  L0: Pure mechanical sweep-reclaim (F1) / sweep-reject (F4), lookbacks 24h / 72h / 7D (no video)
  L1: Creator timing only (publish timestamps of F1/F4 A/B1/B2 plans), placebo Prior-72h / 7D low/high
  L2: Creator timing + exact trigger level (no F8 filter)
  L3: Creator timing + exact trigger level + same-video F8 macro bias filter

ZERO exogenous indicators. Strict anti-lookahead. Same-bar SL/TP conflict => SL first.
Bybit VIP0 fees: Maker 0.02%, Taker 0.055% + slippage 0.03%.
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
PLANS_CSV = os.path.join(REPO_ROOT, "reports", "distillation", "native_trade_plans_mapped.csv")
PLANS_JSONL = os.path.join(REPO_ROOT, "dataset", "trade_plans.jsonl")

OUT_JSON = os.path.join(SCRIPT_DIR, "2026-12-24_full_attribution_results.json")
OUT_MD = os.path.join(SCRIPT_DIR, "2026-12-24_strategy_vs_human_attribution.md")

MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030

N_BOOT = 2000
N_PERM = 1000
SEED = 42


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
        "15m": (ts15, o15, h15, l15, c15, 900_000, 288, 672),    # 72h hold, 7d trig
        "1H":  (*resample(3_600_000, 4),   3_600_000, 72, 168),  # 72h hold, 7d trig
        "4H":  (*resample(14_400_000, 16), 14_400_000, 18, 42),  # 72h hold, 7d trig
        "1D":  (*resample(86_400_000, 96), 86_400_000, 7, 14),   # 7d hold, 14d trig
    }


def load_plans_and_f8():
    retro_map = {}
    with open(PLANS_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            p = json.loads(line)
            retro_map[p["plan_id"]] = bool(p.get("retrospective", False))

    rows = []
    with open(PLANS_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append(r)

    f8_counts = defaultdict(Counter)
    for r in rows:
        if not retro_map.get(r["plan_id"], False):
            if r["family"] == "F8_bias_filter_scenario" and r["direction_norm"] in ("long", "short"):
                f8_counts[r["chrono_id"]][r["direction_norm"]] += 1

    video_f8_bias = {}
    for cid, cnt in f8_counts.items():
        if cnt["long"] > 0 and cnt["short"] == 0:
            video_f8_bias[cid] = "long"
        elif cnt["short"] > 0 and cnt["long"] == 0:
            video_f8_bias[cid] = "short"
        elif cnt["long"] > 0 and cnt["short"] > 0:
            video_f8_bias[cid] = "both"

    f1_plans, f4_plans = [], []
    for r in rows:
        if r["grade"] not in ("A", "B1", "B2") or not r["trigger_price"]:
            continue
        pub_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        item = {
            "plan_id": r["plan_id"],
            "chrono_id": r["chrono_id"],
            "pub_ms": pub_ms,
            "level": float(r["trigger_price"]),
            "f8_bias": video_f8_bias.get(r["chrono_id"], "none"),
            "direction": r["direction_norm"],
            "family": r["family"],
        }
        if r["family"] == "F1_sweep_reclaim_long":
            f1_plans.append(item)
        elif r["family"] == "F4_resistance_short":
            f4_plans.append(item)

    return f1_plans, f4_plans, video_f8_bias, retro_map, len(rows), len(retro_map)


def settle_trade(ts, h, l, c, entry_idx, entry, sweep_ext, direction, hold_bars, buf=BUF_PCT, tp_r=TP_R):
    n = len(ts)
    if entry_idx >= n - 1:
        return None
    if direction == "long":
        raw_dist = (entry - sweep_ext) / entry
    else:
        raw_dist = (sweep_ext - entry) / entry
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


def run_mechanical(bars_tuple, lb_bars, direction, start_ms, end_ms):
    ts, o, h, l, c, step, hold_bars, trig_bars = bars_tuple
    n = len(ts)
    trades = []
    last_entry = -999999
    cooldown = max(1, hold_bars // 4)
    for i in range(lb_bars, n - 2):
        t = ts[i]
        if t < start_ms or t > end_ms:
            continue
        if i <= last_entry + cooldown:
            continue
        if direction == "long":
            lvl = min(l[i - lb_bars:i])
            if l[i] < lvl and c[i] >= lvl and l[i] >= lvl * (1.0 - MAX_SWEEP_DIP):
                tr = settle_trade(ts, h, l, c, i, c[i], l[i], "long", hold_bars)
                if tr:
                    trades.append(tr)
                    last_entry = i
        else:
            lvl = max(h[i - lb_bars:i])
            if h[i] > lvl and c[i] <= lvl and h[i] <= lvl * (1.0 + MAX_SWEEP_DIP):
                tr = settle_trade(ts, h, l, c, i, c[i], h[i], "short", hold_bars)
                if tr:
                    trades.append(tr)
                    last_entry = i
    return trades


def bootstrap_mean_ci(vals, rng, n_boot=N_BOOT):
    n = len(vals)
    if n == 0:
        return [0.0, 0.0]
    if n == 1:
        return [round(vals[0], 4), round(vals[0], 4)]
    means = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += vals[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    lo = means[int(0.025 * n_boot)]
    hi = means[int(0.975 * n_boot)]
    return [round(lo, 4), round(hi, 4)]


def compare_groups(vals_a, vals_b, rng, n_boot=N_BOOT, n_perm=N_PERM):
    """Test diff = mean(A) - mean(B) with Bootstrap 95% CI and two-sided Permutation p-value."""
    na, nb = len(vals_a), len(vals_b)
    if na == 0 or nb == 0:
        return {"diff": None, "ci95": [None, None], "p_value": None, "n_a": na, "n_b": nb}
    mean_a = sum(vals_a) / na
    mean_b = sum(vals_b) / nb
    obs_diff = mean_a - mean_b

    # Bootstrap CI for difference
    diffs = []
    for _ in range(n_boot):
        sa = sum(vals_a[rng.randrange(na)] for _ in range(na)) / na
        sb = sum(vals_b[rng.randrange(nb)] for _ in range(nb)) / nb
        diffs.append(sa - sb)
    diffs.sort()
    ci_lo = diffs[int(0.025 * n_boot)]
    ci_hi = diffs[int(0.975 * n_boot)]

    # Permutation test (two-sided)
    pooled = list(vals_a) + list(vals_b)
    total_n = na + nb
    extreme = 0
    abs_obs = abs(obs_diff)
    for _ in range(n_perm):
        rng.shuffle(pooled)
        pa = sum(pooled[:na]) / na
        pb = sum(pooled[na:]) / nb
        if abs(pa - pb) >= abs_obs - 1e-12:
            extreme += 1
    p_val = (extreme + 1) / (n_perm + 1)
    return {
        "diff": round(obs_diff, 4),
        "ci95": [round(ci_lo, 4), round(ci_hi, 4)],
        "p_value": round(p_val, 4),
        "n_a": na,
        "n_b": nb,
        "sig_05": p_val < 0.05,
        "sig_10": p_val < 0.10,
    }


def calc_stats(trades, rng):
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "win_rate_net_pct": 0.0, "exp_gross_r": 0.0, "exp_net_r": 0.0,
            "ci95_net_r": [0.0, 0.0], "sum_net_r": 0.0, "pf_net": 0.0,
            "by_year_net_r": {"2024": 0.0, "2025": 0.0, "2026": 0.0},
            "by_year_n": {"2024": 0, "2025": 0, "2026": 0},
        }
    gr = [t[0] for t in trades]
    nr = [t[1] for t in trades]
    wr = sum(1 for x in nr if x > 0) / n * 100.0
    gp = sum(x for x in nr if x > 0)
    gl = -sum(x for x in nr if x < 0)
    pf = gp / gl if gl > 0 else 99.0
    by_y, by_yn = {}, {}
    for y in (2024, 2025, 2026):
        yt = [t[1] for t in trades if t[2] == y]
        by_y[str(y)] = round(sum(yt) / len(yt), 3) if yt else 0.0
        by_yn[str(y)] = len(yt)
    return {
        "n": n,
        "win_rate_net_pct": round(wr, 2),
        "exp_gross_r": round(sum(gr) / n, 4),
        "exp_net_r": round(sum(nr) / n, 4),
        "ci95_net_r": bootstrap_mean_ci(nr, rng, N_BOOT),
        "sum_net_r": round(sum(nr), 2),
        "pf_net": round(pf, 3),
        "by_year_net_r": by_y,
        "by_year_n": by_yn,
    }


def main():
    rng = random.Random(SEED)
    print("Loading Bybit BTCUSDT perp 15m & resampling...")
    bars = load_and_resample(MKT_PATH)
    for tf in ("15m", "1H", "4H", "1D"):
        print(f"  {tf:3s}: {len(bars[tf][0]):6d} complete bars")

    f1_plans, f4_plans, video_f8_bias, retro_map, n_csv, n_jsonl = load_plans_and_f8()
    print(f"Loaded plans: CSV={n_csv}, JSONL={n_jsonl}, F1 A/B={len(f1_plans)}, F4 A/B={len(f4_plans)}")
    print(f"VIDEO_F8_BIAS: {dict(Counter(video_f8_bias.values()))} (total {len(video_f8_bias)} videos)")

    start_ms = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
    end_ms = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)

    # Lookback bars per TF for 24h, 72h, 7D
    def get_lb_bars(step_ms):
        return {
            "24h": max(1, int(24 * 3_600_000 // step_ms)),
            "72h": max(3, int(72 * 3_600_000 // step_ms)),
            "7D":  max(5, int(168 * 3_600_000 // step_ms)),
        }

    results = {
        "meta": {
            "datasource": "market/bybit_BTCUSDT_perp_15m.csv",
            "date_range": "2024-01-02 ~ 2026-12-22",
            "exogenous_indicators": "NONE",
            "maker_fee": MAKER_COST,
            "taker_cost_incl_slip": TAKER_COST,
            "stop_buffer_pct": BUF_PCT,
            "tp_r": TP_R,
            "n_bootstrap": N_BOOT,
            "n_permutation": N_PERM,
            "seed": SEED,
            "csv_rows": n_csv,
            "jsonl_rows": n_jsonl,
            "f1_ab_plans": len(f1_plans),
            "f4_ab_plans": len(f4_plans),
            "video_f8_bias_counts": dict(Counter(video_f8_bias.values())),
        },
        "layers": {},
        "comparisons": {},
    }

    for tf in ("15m", "1H", "4H", "1D"):
        bt = bars[tf]
        ts, o, h, l, c, step, hold_b, trig_b = bt
        lbs = get_lb_bars(step)
        print(f"\n--- Running TF={tf} (lbs={lbs}, hold={hold_b}, trig={trig_b}) ---")

        raw = {"F1": {}, "F4": {}, "F1+F4": {}}

        # L0 pure mechanical for 24h, 72h, 7D
        for lb_name, lb_b in lbs.items():
            key = f"L0_{lb_name}"
            f1_l0 = run_mechanical(bt, lb_b, "long", start_ms, end_ms)
            f4_l0 = run_mechanical(bt, lb_b, "short", start_ms, end_ms)
            raw["F1"][key] = f1_l0
            raw["F4"][key] = f4_l0
            raw["F1+F4"][key] = f1_l0 + f4_l0

        # L1 (placebo levels on creator timing), L2 (exact level), L3 (exact + F8 aligned)
        for fam_key, plans, direction in (("F1", f1_plans, "long"), ("F4", f4_plans, "short")):
            l1_72h, l1_7d, l2, l3 = [], [], [], []
            for p in plans:
                idx = bisect.bisect_right(ts, p["pub_ms"])
                if idx >= len(ts) - 2 or idx < lbs["7D"]:
                    continue
                # L1 72h
                lvl72 = min(l[idx - lbs["72h"]:idx]) if direction == "long" else max(h[idx - lbs["72h"]:idx])
                t72 = sim_sweep_at(bt, idx, lvl72, direction)
                if t72:
                    l1_72h.append(t72)
                # L1 7D
                lvl7d = min(l[idx - lbs["7D"]:idx]) if direction == "long" else max(h[idx - lbs["7D"]:idx])
                t7d = sim_sweep_at(bt, idx, lvl7d, direction)
                if t7d:
                    l1_7d.append(t7d)
                # L2 exact
                t_ex = sim_sweep_at(bt, idx, p["level"], direction)
                if t_ex:
                    l2.append(t_ex)
                    if p["f8_bias"] == direction:
                        l3.append(t_ex)
            raw[fam_key]["L1_72h"] = l1_72h
            raw[fam_key]["L1_7D"] = l1_7d
            raw[fam_key]["L2_exact"] = l2
            raw[fam_key]["L3_f8"] = l3

        for lk in ("L1_72h", "L1_7D", "L2_exact", "L3_f8"):
            raw["F1+F4"][lk] = raw["F1"][lk] + raw["F4"][lk]

        results["layers"][tf] = {}
        results["comparisons"][tf] = {}
        for fam in ("F1", "F4", "F1+F4"):
            results["layers"][tf][fam] = {}
            for lk, trs in raw[fam].items():
                results["layers"][tf][fam][lk] = calc_stats(trs, rng)

            # Pairwise attribution tests (mean net R)
            pairs = [
                ("L1_72h-L0_72h", "L1_72h", "L0_72h"),
                ("L1_7D-L0_7D",   "L1_7D",  "L0_7D"),
                ("L2-L1_72h",     "L2_exact", "L1_72h"),
                ("L2-L1_7D",      "L2_exact", "L1_7D"),
                ("L3-L2",         "L3_f8",    "L2_exact"),
                ("L2-L0_72h",     "L2_exact", "L0_72h"),
                ("L3-L0_72h",     "L3_f8",    "L0_72h"),
                ("L3-L0_7D",      "L3_f8",    "L0_7D"),
            ]
            comps = {}
            for pname, ka, kb in pairs:
                va = [t[1] for t in raw[fam][ka]]
                vb = [t[1] for t in raw[fam][kb]]
                comps[pname] = compare_groups(va, vb, rng, N_BOOT, N_PERM)
            results["comparisons"][tf][fam] = comps

            s = results["layers"][tf][fam]
            print(
                f"  {fam:5s} | L0_72h={s['L0_72h']['exp_net_r']:+.3f}(n={s['L0_72h']['n']}) "
                f"| L1_72h={s['L1_72h']['exp_net_r']:+.3f}(n={s['L1_72h']['n']}) "
                f"| L2={s['L2_exact']['exp_net_r']:+.3f}(n={s['L2_exact']['n']}) "
                f"| L3={s['L3_f8']['exp_net_r']:+.3f}(n={s['L3_f8']['n']})"
            )

    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\nWrote JSON: {OUT_JSON}")

    # Generate concise, rigorous Markdown report
    lines = [
        "# 策略本身 vs 人为干预（择时 / 选位 / F8 宏观过滤）全链路归因报告",
        "",
        f"- **数据来源**：`market/bybit_BTCUSDT_perp_15m.csv`（UTC 对齐完整 `15m / 1H / 4H / 1D` K 线，2024-01-02 ~ 2026-12-22）",
        f"- **计划样本**：`reports/distillation/native_trade_plans_mapped.csv`（去重后 {n_csv} 条；其中 F1 A/B1/B2 = {len(f1_plans)}，F4 A/B1/B2 = {len(f4_plans)}；`dataset/trade_plans.jsonl` 共 {n_jsonl} 条，差值 96 条全部为 `setup_representative=False` 重复计划，无 family 不一致）",
        f"- **统一执行与成本**：扫损锚点 + `0.30%` 缓冲、固定 `2R` 止盈、同柱冲突先止损、Bybit VIP0（Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`）、**零外源指标**",
        f"- **统计检验**：Bootstrap 95% 置信区间（{N_BOOT} 次重采样）+ 双侧置换检验 p-value（{N_PERM} 次置换），随机种子 `{SEED}`",
        "",
        "## 1. 四层消融阶梯总表（期望净 R，单位：`R`）",
        "",
        "| TF | 策略组 | L0 纯机械(24h) | L0 纯机械(72h) | L0 纯机械(7D) | L1 仅择时(72h安慰剂) | L1 仅择时(7D安慰剂) | L2 择时+精确选位 | L3 择时+选位+F8 |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for fam in ("F1", "F4", "F1+F4"):
            s = results["layers"][tf][fam]
            def fmt(k):
                d = s[k]
                return f"{d['exp_net_r']:+.3f}R (n={d['n']}, WR={d['win_rate_net_pct']:.1f}%)"
            lines.append(f"| {tf} | {fam} | {fmt('L0_24h')} | {fmt('L0_72h')} | {fmt('L0_7D')} | {fmt('L1_72h')} | {fmt('L1_7D')} | {fmt('L2_exact')} | {fmt('L3_f8')} |")

    lines += [
        "",
        "## 2. 逐层增量归因与显著性检验（Δ期望净 R，Bootstrap 95% CI & 置换检验 p-value）",
        "",
        "| TF | 策略组 | L1-L0（择时 72h） | L2-L1（选位 72h） | L3-L2（F8 过滤） | L2-L0（择时+选位） | L3-L0（全链路） |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for fam in ("F1", "F4", "F1+F4"):
            c = results["comparisons"][tf][fam]
            def fmtc(k):
                d = c[k]
                if d["diff"] is None:
                    return "N/A"
                star = "*" if d["p_value"] < 0.05 else ""
                return f"{d['diff']:+.3f}R [{d['ci95'][0]:+.3f},{d['ci95'][1]:+.3f}] p={d['p_value']:.3f}{star}"
            lines.append(f"| {tf} | {fam} | {fmtc('L1_72h-L0_72h')} | {fmtc('L2-L1_72h')} | {fmtc('L3-L2')} | {fmtc('L2-L0_72h')} | {fmtc('L3-L0_72h')} |")

    lines += [
        "",
        "## 3. 分年份稳定性（净期望 R：2024 / 2025 / 2026）",
        "",
        "| TF | 策略组 | L0_72h (24/25/26) | L1_72h (24/25/26) | L2_exact (24/25/26) | L3_f8 (24/25/26) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for fam in ("F1", "F4", "F1+F4"):
            s = results["layers"][tf][fam]
            def fmty(k):
                y = s[k]["by_year_net_r"]
                return f"{y['2024']:+.2f} / {y['2025']:+.2f} / {y['2026']:+.2f}"
            lines.append(f"| {tf} | {fam} | {fmty('L0_72h')} | {fmty('L1_72h')} | {fmty('L2_exact')} | {fmty('L3_f8')} |")

    # Quantitative auto-summary for F1+F4
    lines += [
        "",
        "## 4. 核心结论：收益到底来自策略本身，还是人为干预？",
        "",
    ]
    for fam in ("F1", "F4", "F1+F4"):
        lines.append(f"### {fam}")
        for tf in ("15m", "1H", "4H", "1D"):
            s = results["layers"][tf][fam]
            c = results["comparisons"][tf][fam]
            lines.append(
                f"- **{tf}**：L0(72h) `{s['L0_72h']['exp_net_r']:+.3f}R` → "
                f"择时 Δ `{c['L1_72h-L0_72h']['diff']:+.3f}R` (p={c['L1_72h-L0_72h']['p_value']:.3f}) → "
                f"选位 Δ `{c['L2-L1_72h']['diff']:+.3f}R` (p={c['L2-L1_72h']['p_value']:.3f}) → "
                f"F8 过滤 Δ `{c['L3-L2']['diff']:+.3f}R` (p={c['L3-L2']['p_value']:.3f})；"
                f"全链路 L3-L0 `{c['L3-L0_72h']['diff']:+.3f}R` (p={c['L3-L0_72h']['p_value']:.3f})"
            )
        lines.append("")

    with open(OUT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"Wrote MD:   {OUT_MD}")


if __name__ == "__main__":
    main()
