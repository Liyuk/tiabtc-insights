#!/usr/bin/env python3
"""
Strict-Native Distillation & Original Text + Screenshot Mapping Script
ZERO exogenous indicators. Maps all 3,557 deduped plans to original quotes, timestamps,
screenshot paths, and Bybit Perp 15m/1H/4H/1D outcomes.
"""
import csv
import json
import os
from collections import Counter, defaultdict

BASE_IN = "/workspace/t6_3y_analysis"
BT_DIR = "/workspace/t6_native_4tf/backtests"
OUT_DIR = "/workspace/t6_native_4tf/distillation"
os.makedirs(OUT_DIR, exist_ok=True)

with open(os.path.join(BASE_IN, "trade_plans.jsonl"), "r", encoding="utf-8") as f:
    RAW_PLANS = {p["plan_id"]: p for p in (json.loads(line) for line in f)}

with open(os.path.join(BASE_IN, "playbook_families.json"), "r", encoding="utf-8") as f:
    FAM_META = json.load(f)["families"]

with open(os.path.join(BASE_IN, "distillation", "plan_audit_per_plan.csv"), "r", encoding="utf-8") as f:
    AUDIT_ROWS = list(csv.DictReader(f))

with open(os.path.join(BASE_IN, "distillation", "audit_summary_stats.json"), "r", encoding="utf-8") as f:
    AUDIT_STATS = json.load(f)

# Load Bybit 4-TF per-trade detail keyed by (plan_id, tf)
BT_MAP = {}
with open(os.path.join(BT_DIR, "bybit_4tf_trades_detail.csv"), "r", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        BT_MAP[(row["plan_id"], row["tf"])] = row

def fmt_hms(sec):
    sec = int(sec or 0)
    m, s = divmod(sec, 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

mapped_rows = []
by_family = defaultdict(list)

for r in AUDIT_ROWS:
    if r["setup_representative"] != "True":
        continue
    pid = r["plan_id"]
    p = RAW_PLANS[pid]
    he = p.get("his_exit") or {}
    ls = p.get("level_selection") or {}
    trig = p.get("trigger") or {}
    frames = list(p.get("frames") or [])
    if ls.get("frame") and ls["frame"] not in frames:
        frames.insert(0, ls["frame"])

    row = {
        "chrono_id": r["chrono_id"],
        "video_id": r["video_id"],
        "published_at_utc": p["published_at_utc"],
        "plan_id": pid,
        "family": r["playbook_family"],
        "playbook_type": r["playbook_type"],
        "direction": r["direction"],
        "direction_norm": r["direction_norm"],
        "conviction": r["conviction"],
        "grade": r["executability_grade"],
        "stated_tf": r["timeframe"],
        "structure_tf": r["structure_timeframe"],
        "trigger_kind": r["trigger_kind"],
        "trigger_price": r["trig_price"],
        "stop_price_raw": he.get("stop_price") if he.get("stop_price") is not None else "",
        "stop_text_raw": he.get("stop_text") or "",
        "target_price_raw": he.get("target_price") if he.get("target_price") is not None else "",
        "target_text_raw": he.get("target_text") or "",
        "timestamp_sec": p.get("quote_ts_sec"),
        "timestamp_hms": fmt_hms(p.get("quote_ts_sec")),
        "original_quote": (p.get("quote") or "").strip(),
        "trigger_text": (trig.get("text") or "").strip(),
        "premise": (p.get("premise") or "").strip(),
        "screenshot_paths": " | ".join(frames),
    }
    for tf in ("15m", "1H", "4H", "1D"):
        tr = BT_MAP.get((pid, tf))
        row[f"bybit_{tf}_triggered"] = "True" if tr else "False"
        row[f"bybit_{tf}_net_r"] = tr["net_r"] if tr else ""
        row[f"bybit_{tf}_exit"] = tr["exit_reason"] if tr else ""

    mapped_rows.append(row)
    by_family[r["playbook_family"]].append(row)

# Write native_trade_plans_mapped.csv
csv_path = os.path.join(OUT_DIR, "native_trade_plans_mapped.csv")
with open(csv_path, "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(mapped_rows[0].keys()))
    w.writeheader()
    w.writerows(mapped_rows)

# Build per-family native profile + 3-4 representative real examples with verbatim quote + timestamp + screenshot
family_profiles = {}
for fam in sorted(FAM_META.keys()):
    rows = by_family.get(fam, [])
    tfs = Counter(r["stated_tf"] for r in rows).most_common(5)
    tks = Counter(r["trigger_kind"] for r in rows).most_common(5)
    ab_rows = [r for r in rows if r["grade"] in ("A", "B1", "B2") and r["screenshot_paths"] and r["original_quote"]]
    # Pick spread across 2024, 2025, 2026 where possible
    picks = []
    seen_vid = set()
    pool = ab_rows if len(ab_rows) >= 3 else [r for r in rows if r["screenshot_paths"] and r["original_quote"]]
    for yr in ("2024", "2025", "2026"):
        for r in pool:
            if r["published_at_utc"].startswith(yr) and r["chrono_id"] not in seen_vid:
                # Prefer rows with trigger_price and/or target_price
                picks.append(r)
                seen_vid.add(r["chrono_id"])
                break
    # Top up to 3-4 examples
    for r in pool:
        if len(picks) >= 4:
            break
        if r["chrono_id"] not in seen_vid:
            picks.append(r)
            seen_vid.add(r["chrono_id"])

    family_profiles[fam] = {
        "name": FAM_META[fam]["name"],
        "n_dedup": len(rows),
        "n_ab_exec": sum(1 for r in rows if r["grade"] in ("A", "B1", "B2")),
        "top_stated_tfs": tfs,
        "top_trigger_kinds": tks,
        "num_stop_n": sum(1 for r in rows if r["stop_price_raw"] != ""),
        "num_target_n": sum(1 for r in rows if r["target_price_raw"] != ""),
        "examples": [
            {
                "chrono_id": x["chrono_id"],
                "plan_id": x["plan_id"],
                "published_at_utc": x["published_at_utc"],
                "grade": x["grade"],
                "direction": x["direction"],
                "stated_tf": x["stated_tf"],
                "trigger_price": x["trigger_price"],
                "stop_price_raw": x["stop_price_raw"],
                "target_price_raw": x["target_price_raw"],
                "timestamp_hms": x["timestamp_hms"],
                "original_quote": x["original_quote"],
                "trigger_text": x["trigger_text"],
                "screenshot": x["screenshot_paths"].split(" | ")[0],
            }
            for x in picks
        ],
    }

stats = {
    "scope": AUDIT_STATS["dataset_scope"],
    "exogenous_indicators": "NONE",
    "mapping_coverage_dedup": {
        "total_dedup": len(mapped_rows),
        "with_quote": sum(1 for r in mapped_rows if r["original_quote"]),
        "with_timestamp": sum(1 for r in mapped_rows if r["timestamp_sec"] is not None),
        "with_screenshot": sum(1 for r in mapped_rows if r["screenshot_paths"]),
        "ab_exec_total": sum(1 for r in mapped_rows if r["grade"] in ("A", "B1", "B2")),
        "ab_exec_with_screenshot": sum(1 for r in mapped_rows if r["grade"] in ("A", "B1", "B2") and r["screenshot_paths"]),
    },
    "audit_dedup": AUDIT_STATS["audit_dedup"],
    "video_two_scenarios_all": AUDIT_STATS["video_two_scenarios_all"],
    "family_profiles": family_profiles,
}

json_path = os.path.join(OUT_DIR, "native_distillation_stats.json")
with open(json_path, "w", encoding="utf-8") as f:
    json.dump(stats, f, ensure_ascii=False, indent=2)

print("Wrote:", csv_path, json_path)
print("Mapping coverage:", stats["mapping_coverage_dedup"])
for fam, fp in family_profiles.items():
    print(f"  {fam:32s}: n={fp['n_dedup']:4d} AB={fp['n_ab_exec']:3d} ex={len(fp['examples'])} sample={fp['examples'][0]['chrono_id']}/{fp['examples'][0]['plan_id']} @{fp['examples'][0]['timestamp_hms']} img={fp['examples'][0]['screenshot']}")
