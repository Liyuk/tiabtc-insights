#!/usr/bin/env python3
"""
F1 Placebo & Ablation Test on Bybit BTCUSDT Perpetual Futures (2024-01-02 .. 2026-12-22)
Compares:
  1. TiaBTC exact F1 level on publish date
  2. Placebo: same publish date, level replaced by blind Prior-72h / Prior-7D Low (isolates timing vs level selection)
  3. Pure mechanical F1 sweep-reclaim strategy across whole 3-year period without watching TiaBTC at all
ZERO exogenous indicators. Locked to market/bybit_BTCUSDT_perp_15m.csv.
"""
import bisect, csv, datetime as dt, json, os
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MKT = "/workspace/tiabtc-dataset/market/bybit_BTCUSDT_perp_15m.csv"
PLANS_CSV = "/workspace/t6_native_4tf/distillation/native_trade_plans_mapped.csv"
OUT_JSON = os.path.join(BASE_DIR, "f1_placebo_ablation_results.json")

TAKER_COST = 0.00055 + 0.0003
MAKER_COST = 0.0002

ts15, o15, h15, l15, c15 = [], [], [], [], []
with open(MKT) as f:
    for r in csv.DictReader(f):
        ts15.append(int(r["open_time_ms"]))
        o15.append(float(r["open"]))
        h15.append(float(r["high"]))
        l15.append(float(r["low"]))
        c15.append(float(r["close"]))

def resample(step_ms, sub):
    bk = defaultdict(list)
    for i, t in enumerate(ts15):
        bk[(t // step_ms) * step_ms].append(i)
    ts, o, h, l, c = [], [], [], [], []
    for b in sorted(bk):
        ix = bk[b]
        if len(ix) < sub:
            continue
        ts.append(b)
        o.append(o15[ix[0]])
        h.append(max(h15[j] for j in ix))
        l.append(min(l15[j] for j in ix))
        c.append(c15[ix[-1]])
    return ts, o, h, l, c

BARS = {
    "15m": (ts15, o15, h15, l15, c15, 900_000, 288, 672),
    "1H":  (*resample(3_600_000, 4),   3_600_000, 72, 168),
    "4H":  (*resample(14_400_000, 16), 14_400_000, 18, 42),
    "1D":  (*resample(86_400_000, 96), 86_400_000, 7, 14),
}

def sim_f1_at(tf_name, start_idx, L, buf=0.003, tp_r=2.0):
    ts, o, h, l, c, step, hold_bars, trig_bars = BARS[tf_name]
    n = len(ts)
    if start_idx >= n - 2 or o[start_idx] < L * 0.985:
        return None
    entry_idx = sweep_low = None
    for i in range(start_idx, min(n - 1, start_idx + trig_bars)):
        if c[i] >= L:
            lo_win = min(l[max(start_idx, i - 3):i + 1])
            if lo_win < L and lo_win >= L * 0.97:
                entry_idx = i
                sweep_low = lo_win
                break
    if entry_idx is None:
        return None
    entry = c[entry_idx]
    raw_dist = (entry - sweep_low) / entry
    if raw_dist < 0.008 or raw_dist > 0.025:
        raw_dist = 0.015
    stop_dist = raw_dist + buf
    sl = entry * (1.0 - stop_dist)
    tp = entry * (1.0 + tp_r * stop_dist)
    end_hold = min(n, entry_idx + 1 + hold_bars)
    exit_price, reason = c[end_hold - 1], "time"
    for j in range(entry_idx + 1, end_hold):
        if l[j] <= sl:
            exit_price, reason = sl, "sl"
            break
        if h[j] >= tp:
            exit_price, reason = tp, "tp"
            break
    gross_pct = (exit_price - entry) / entry
    exit_cost = MAKER_COST if reason == "tp" else TAKER_COST
    net_pct = gross_pct - TAKER_COST - exit_cost
    yr = dt.datetime.fromtimestamp(ts[entry_idx] / 1000, dt.timezone.utc).year
    return (gross_pct / stop_dist, net_pct / stop_dist, yr)

def calc_stats(label, tf, kind, trades):
    n = len(trades)
    wr = round(sum(1 for t in trades if t[1] > 0) / n * 100, 2) if n else 0.0
    eg = round(sum(t[0] for t in trades) / n, 4) if n else 0.0
    en = round(sum(t[1] for t in trades) / n, 4) if n else 0.0
    sn = round(sum(t[1] for t in trades), 2)
    gp = sum(t[1] for t in trades if t[1] > 0)
    gl = -sum(t[1] for t in trades if t[1] < 0)
    pf = round(gp / gl, 3) if gl > 0 else 99.0
    by_y = {}
    for y in (2024, 2025, 2026):
        yt = [t[1] for t in trades if t[2] == y]
        by_y[str(y)] = round(sum(yt) / len(yt), 3) if yt else 0.0
    return {"label": label, "tf": tf, "kind": kind, "n": n, "win_rate_net_pct": wr,
            "exp_gross_r": eg, "exp_net_r": en, "sum_net_r": sn, "pf_net": pf, "by_year_net_r": by_y}

f1_plans = []
with open(PLANS_CSV) as f:
    for r in csv.DictReader(f):
        if r["family"] == "F1_sweep_reclaim_long" and r["grade"] in ("A", "B1", "B2") and r["trigger_price"]:
            dt_ms = int(dt.datetime.fromisoformat(r["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
            f1_plans.append((dt_ms, float(r["trigger_price"])))

results = {"same_day_placebo": [], "pure_mechanical": []}
for tf in ("15m", "1H", "4H", "1D"):
    ts, o, h, l, c, step, hold_b, trig_b = BARS[tf]
    lb72 = max(3, int(72 * 3600 * 1000 // step))
    lb7d = max(5, int(168 * 3600 * 1000 // step))
    t_tia, t_72h, t_7d = [], [], []
    for pub_ms, L_tia in f1_plans:
        idx = bisect.bisect_right(ts, pub_ms)
        if idx >= len(ts) - 2 or idx < lb7d:
            continue
        r1 = sim_f1_at(tf, idx, L_tia)
        if r1: t_tia.append(r1)
        r2 = sim_f1_at(tf, idx, min(l[idx - lb72:idx]))
        if r2: t_72h.append(r2)
        r3 = sim_f1_at(tf, idx, min(l[idx - lb7d:idx]))
        if r3: t_7d.append(r3)
    results["same_day_placebo"].append(calc_stats("TiaBTC F1 exact level", tf, "tia_exact", t_tia))
    results["same_day_placebo"].append(calc_stats("Placebo: same-day Prior-72h Low", tf, "placebo_72h", t_72h))
    results["same_day_placebo"].append(calc_stats("Placebo: same-day Prior-7D Low", tf, "placebo_7d", t_7d))

start_2024 = int(dt.datetime(2024, 1, 2, 0, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
end_2026 = int(dt.datetime(2026, 12, 22, 23, 59, tzinfo=dt.timezone.utc).timestamp() * 1000)
for tf, lookbacks in [("15m", [96, 288]), ("1H", [24, 72, 168]), ("4H", [18, 42]), ("1D", [5, 10, 20])]:
    ts, o, h, l, c, step, hold_b, trig_b = BARS[tf]
    for lb in lookbacks:
        trades, last_entry = [], -999999
        for i in range(lb, len(ts) - 2):
            if ts[i] < start_2024 or ts[i] > end_2026:
                continue
            if i <= last_entry + max(1, hold_b // 4):
                continue
            L_mech = min(l[i - lb:i])
            if l[i] < L_mech and c[i] >= L_mech and l[i] >= L_mech * 0.97:
                entry = c[i]
                raw_dist = (entry - l[i]) / entry
                if raw_dist < 0.008 or raw_dist > 0.025:
                    raw_dist = 0.015
                stop_dist = raw_dist + 0.003
                sl, tp = entry * (1.0 - stop_dist), entry * (1.0 + 2.0 * stop_dist)
                end_hold = min(len(ts), i + 1 + hold_b)
                exit_p, reason = c[end_hold - 1], "time"
                for j in range(i + 1, end_hold):
                    if l[j] <= sl: exit_p, reason = sl, "sl"; break
                    if h[j] >= tp: exit_p, reason = tp, "tp"; break
                gpct = (exit_p - entry) / entry
                npct = gpct - TAKER_COST - (MAKER_COST if reason == "tp" else TAKER_COST)
                yr = dt.datetime.fromtimestamp(ts[i] / 1000, dt.timezone.utc).year
                trades.append((gpct / stop_dist, npct / stop_dist, yr))
                last_entry = i
        results["pure_mechanical"].append(calc_stats(f"Pure Mechanical Sweep Low (LB={lb} bars)", tf, f"mech_lb{lb}", trades))

with open(OUT_JSON, "w", encoding="utf-8") as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
print("Wrote", OUT_JSON)
