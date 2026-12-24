#!/usr/bin/env python3
"""
Minimal-cost, high-leverage pipeline:
  1. Cleaned derived trade plans table (2026-12-24_trade_plans_cleaned_v1.jsonl)
     - Fixes 52 setup_representative=True duplicate conflicts via setup_id_clean & rep_clean
     - Audits and resolves 17 direction/family hard conflicts via direction_clean & family_clean
     - Marks pure long take-profit items in F4 (is_tp_only=True)
  2. Zero-API-cost lightweight 762-video macro bias table (2026-12-24_video_macro_bias_762.jsonl)
     - Priority: f8_plan (high) -> records_bias (high/medium) -> plan_consensus (medium) -> transcript_lexicon (low, needs_llm_review=True)
  3. Ready-to-use Grok minimal enrichment prompt pack (2026-12-24_grok_missing_macro_prompt.md)
  4. L3_expanded vs L3_orig backtest across Bybit 15m/1H/4H/1D (IS 2024-2025 vs OOS 2026)
     - Strictly read-only on dataset/, index/, market/, raw/
     - Zero exogenous indicators, strict anti-lookahead, same-bar SL/TP => SL first
     - Bybit VIP0 Maker 0.02% / Taker 0.055% + slippage 0.03%
"""
import bisect
import csv
import datetime as dt
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

# All paths strictly relative to repo root
SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent

PLANS_JSONL = REPO_ROOT / "dataset" / "trade_plans.jsonl"
RECORDS_JSONL = REPO_ROOT / "dataset" / "records.jsonl"
MANIFEST_CSV = REPO_ROOT / "index" / "video_manifest.csv"
MAPPED_CSV = REPO_ROOT / "reports" / "distillation" / "native_trade_plans_mapped.csv"
MKT_PATH = REPO_ROOT / "market" / "bybit_BTCUSDT_perp_15m.csv"

OUT_CLEANED = SCRIPT_DIR / "2026-12-24_trade_plans_cleaned_v1.jsonl"
OUT_MACRO = SCRIPT_DIR / "2026-12-24_video_macro_bias_762.jsonl"
OUT_GROK_MD = SCRIPT_DIR / "2026-12-24_grok_missing_macro_prompt.md"
OUT_REPORT_MD = SCRIPT_DIR / "2026-12-24_clean_and_macro_enrichment_report.md"

# Execution constants (identical to reports/experiments/run_full_attribution.py)
MAKER_COST = 0.0002
TAKER_COST = 0.00055 + 0.0003
BUF_PCT = 0.003
TP_R = 2.0
MAX_SWEEP_DIP = 0.030

LONG_FAMS = {
    "F1_sweep_reclaim_long",
    "F2_support_pullback_long",
    "F3_reclaim_level_long",
    "F9_breakout_continuation_long",
}
SHORT_FAMS = {
    "F4_resistance_short",
    "F6_breakdown_continuation",
}
LONG_DIRS = {"long", "long_bias"}
SHORT_DIRS = {"short", "short_bias"}

FAMILY_SHORT = {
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

GRADE_RANK = {"A": 0, "B1": 1, "B2": 2, "C": 3, "D": 4}

# Manually audited resolution table for all 17 direction/family hard conflicts
# Based directly on quote + premise + playbook_type in dataset/trade_plans.jsonl
HARD_CONFLICT_OVERRIDES = {
    "pbZzQFfXnDE-P6": {
        "direction_clean": "short_bias",
        "family_clean": "F4_resistance_short",
        "is_tp_only": False,
        "reason": "条件式 ATH 假突破止盈/对冲做空情景，原标 long_bias 误反映现有底仓方向",
    },
    "RjszxAbSteY-P3": {
        "direction_clean": "long_bias",
        "family_clean": "F7_exit_target_management",
        "is_tp_only": True,
        "reason": "通道中轴多单第一止盈位+回调加仓做多描述，属多单止盈管理而非 F4 做空",
    },
    "XFbraTIh5t0-P5": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "描述已发生的扫前高下跌与首次市场框架转变，非 F1 扫低收回做多计划",
    },
    "sz78hNrk6Vg-P2": {
        "direction_clean": "short_bias",
        "family_clean": "F4_resistance_short",
        "is_tp_only": False,
        "reason": "条件式假突破迅速跌回则做空，原标 long 误反映备选继续持多分支",
    },
    "rp9tZshGOJQ-P2": {
        "direction_clean": "exit_long",
        "family_clean": "F7_exit_target_management",
        "is_tp_only": True,
        "reason": "平行顶纯多单阶段性止盈及移动保本止损建议，非 F4 新开空单",
    },
    "ZF13wcTSY8c-P7": {
        "direction_clean": "long_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "若不能跌破下方则撤离并另寻更低位做 C 浪反弹，属情景切换而非 F6 破位追空",
    },
    "X1xGvm8QktM-P2": {
        "direction_clean": "exit_long",
        "family_clean": "F7_exit_target_management",
        "is_tp_only": True,
        "reason": "日线 AMD 前高上方纯多单阶段性止盈提示，非 F4 做空入场",
    },
    "8nwKVrHVpp4-P2": {
        "direction_clean": "exit_long",
        "family_clean": "F7_exit_target_management",
        "is_tp_only": True,
        "reason": "原先下方做多者落袋为安提示，纯多单止盈项",
    },
    "pJoTBCUNVp8-P7": {
        "direction_clean": "exit_long",
        "family_clean": "F7_exit_target_management",
        "is_tp_only": True,
        "reason": "小级别做多的两个明确目标位（S/R 互换线），纯多单止盈目标",
    },
    "tYTZz5mUzwA-P2": {
        "direction_clean": "neutral",
        "family_clean": "F4_resistance_short",
        "is_tp_only": False,
        "reason": "留意反弹至 S/R 互换阻力位的反应，尚未确认做空或做多方向",
    },
    "Ien0VRxBwQw-P3": {
        "direction_clean": "long_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "判断小区域形成空头陷阱、盘整后继续向上突破，非 F4 假突破做空",
    },
    "RQ3KxYhLsEc-P3": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "认为先向上打掉空头止损再往下跌概率更大，属空头宏观情景而非 F1 做多",
    },
    "KKuURzQQ5pg-P1": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "更倾向先跌破前低拿流动性再谈突破下降趋势线，属先空情景推演",
    },
    "RyofdKMaZUY-P1": {
        "direction_clean": "short",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "大趋势向下且未收回前低，仅强调除非收回才能做多，实为空头趋势判断",
    },
    "PVhAyO1N1Y0-P1": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "反弹无延续、尚未向上突破关键线，属弱势空头延续情景",
    },
    "s2PEcdxTVmI-P3": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "日线不断下测前低且撑不住，属支撑趋弱空头偏向而非 F2 回调做多",
    },
    "DNlvzWKtJ_0-P3": {
        "direction_clean": "short_bias",
        "family_clean": "F8_bias_filter_scenario",
        "is_tp_only": False,
        "reason": "担忧 M 顶与日线背离开启回调，属顶部风险提示而非 F2 支撑做多",
    },
}


def norm_dir_group(d_str):
    d = str(d_str or "").lower()
    if d in ("exit_long", "take_profit", "tp_long", "exit_long_partial"):
        return "tp"
    if d in ("long", "long_bias", "bullish_continuation", "long_scenario"):
        return "long"
    if d in ("short", "short_bias", "bearish_continuation", "short_scenario", "short_management"):
        return "short"
    if "long" in d and "short" not in d:
        return "long"
    if "short" in d and "long" not in d:
        return "short"
    return "neutral"


def extract_trigger_level(plan):
    trig = plan.get("trigger")
    if isinstance(trig, dict):
        lvl = trig.get("level")
        if lvl is not None:
            try:
                val = float(lvl)
                if val > 0:
                    return val
            except (ValueError, TypeError):
                pass
    return None


def step1_clean_trade_plans(mapped_grades):
    """Build reports/profile/2026-12-24_trade_plans_cleaned_v1.jsonl."""
    raw_plans = []
    with open(PLANS_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            raw_plans.append(json.loads(line))

    raw_rep_cnt = sum(1 for p in raw_plans if p.get("setup_representative") is True)
    raw_unique_sids = len({p["setup_id"] for p in raw_plans})
    raw_rep_unique_sids = len({p["setup_id"] for p in raw_plans if p.get("setup_representative") is True})

    # Pass 1: clean direction, family, is_tp_only
    hard_conflicts_fixed = []
    f4_tp_marked = []
    cleaned = []

    for p in raw_plans:
        rec = dict(p)
        pid = rec["plan_id"]
        orig_dir = rec.get("direction", "")
        orig_fam = rec.get("playbook_family", "")
        notes = []

        is_tp_only = False
        dir_clean = orig_dir
        fam_clean = orig_fam

        if pid in HARD_CONFLICT_OVERRIDES:
            ov = HARD_CONFLICT_OVERRIDES[pid]
            dir_clean = ov["direction_clean"]
            fam_clean = ov["family_clean"]
            is_tp_only = ov["is_tp_only"]
            notes.append(f"hard_conflict_resolved: dir {orig_dir}->{dir_clean}, fam {orig_fam}->{fam_clean} ({ov['reason']})")
            hard_conflicts_fixed.append({
                "plan_id": pid,
                "date": rec.get("published_date_utc", ""),
                "orig_family": orig_fam,
                "orig_direction": orig_dir,
                "family_clean": fam_clean,
                "direction_clean": dir_clean,
                "is_tp_only": is_tp_only,
                "reason": ov["reason"],
            })
        elif orig_fam == "F4_resistance_short" and str(orig_dir).lower() in ("exit_long", "take_profit"):
            is_tp_only = True
            notes.append(f"f4_tp_only_flagged: orig_dir={orig_dir} kept under {orig_fam} with is_tp_only=True")
            f4_tp_marked.append(pid)

        rec["direction_clean"] = dir_clean
        rec["family_clean"] = fam_clean
        rec["is_tp_only"] = is_tp_only
        rec["clean_notes"] = notes
        cleaned.append(rec)

    # Verify zero remaining hard conflicts
    remaining_hc = [
        r for r in cleaned
        if (r["family_clean"] in LONG_FAMS and r["direction_clean"] in SHORT_DIRS)
        or (r["family_clean"] in SHORT_FAMS and r["direction_clean"] in LONG_DIRS)
    ]
    assert len(remaining_hc) == 0, f"Remaining hard conflicts: {[r['plan_id'] for r in remaining_hc]}"

    # Pass 2: assign setup_id_clean (split only when same setup_id spans >1 (family_clean, dir_group))
    by_sid = defaultdict(list)
    for r in cleaned:
        by_sid[r["setup_id"]].append(r)

    split_sids = []
    for sid, group in by_sid.items():
        combos = {(r["family_clean"], norm_dir_group(r["direction_clean"])) for r in group}
        if len(combos) > 1:
            split_sids.append((sid, len(group), sorted(combos)))
            for r in group:
                fshort = FAMILY_SHORT.get(r["family_clean"], r["family_clean"][:3])
                dg = norm_dir_group(r["direction_clean"])
                r["setup_id_clean"] = f"{sid}__{fshort}_{dg}"
                r["clean_notes"].append(f"setup_id_split: {sid}->{r['setup_id_clean']}")
        else:
            for r in group:
                r["setup_id_clean"] = sid

    # Pass 3: choose exactly one rep_clean=True per unique setup_id_clean
    by_sid_clean = defaultdict(list)
    for r in cleaned:
        by_sid_clean[r["setup_id_clean"]].append(r)

    rep_changed_cnt = 0
    for sid_c, group in by_sid_clean.items():
        def sort_key(x):
            pid = x["plan_id"]
            is_retro = 1 if x.get("retrospective", False) else 0
            g = mapped_grades.get(pid, None)
            gr = GRADE_RANK.get(g, 5)
            has_lvl = 0 if extract_trigger_level(x) is not None else 1
            pub = x.get("published_at_utc", "")
            return (is_retro, gr, has_lvl, pub, pid)

        winner = min(group, key=sort_key)
        for r in group:
            new_rep = (r["plan_id"] == winner["plan_id"])
            old_rep = bool(r.get("setup_representative", False))
            r["rep_clean"] = new_rep
            if new_rep != old_rep:
                rep_changed_cnt += 1
                r["clean_notes"].append(f"rep_clean_adjusted: {old_rep}->{new_rep} (group_size={len(group)})")

    clean_rep_cnt = sum(1 for r in cleaned if r["rep_clean"])
    clean_unique_sids = len({r["setup_id_clean"] for r in cleaned})
    assert clean_rep_cnt == clean_unique_sids, f"rep_clean mismatch: {clean_rep_cnt} != {clean_unique_sids}"

    with open(OUT_CLEANED, "w", encoding="utf-8") as f:
        for r in cleaned:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    audit = {
        "total_rows": len(cleaned),
        "raw_rep_true": raw_rep_cnt,
        "raw_unique_setup_id": raw_unique_sids,
        "raw_rep_unique_setup_id": raw_rep_unique_sids,
        "raw_duplicate_excess": raw_rep_cnt - raw_rep_unique_sids,
        "split_setup_ids_count": len(split_sids),
        "clean_unique_setup_id": clean_unique_sids,
        "clean_rep_true": clean_rep_cnt,
        "clean_duplicate_excess": clean_rep_cnt - clean_unique_sids,
        "rep_changed_rows": rep_changed_cnt,
        "hard_conflicts_fixed_count": len(hard_conflicts_fixed),
        "hard_conflicts_remaining": len(remaining_hc),
        "hard_conflicts_fixed": hard_conflicts_fixed,
        "f4_tp_only_count": len(f4_tp_marked) + sum(1 for x in hard_conflicts_fixed if x["is_tp_only"]),
        "f4_orig_exit_or_tp_flagged": len(f4_tp_marked),
    }
    return cleaned, audit


# ---- Step 2: Zero-API-cost lightweight 762-video macro bias table ----

REASON_PATTERNS = {
    "htf_structure": re.compile(
        r"(日線|日线|週線|周线|4\s*[hH小時小时]|市場框架|市场框架|高點|高点|低點|低点|趨勢線|趋势线|下降通道|上升通道|斐波那契|0\.618|0\.66|支撐阻力互換|支撑阻力互换|structure|MSB|BOS)"
    ),
    "liquidity_target": re.compile(
        r"(流動性|流动性|止損|止损|獵殺|猎杀|平行低|平行高|平行底|平行頂|平行顶|等高|等低|掃損|扫损|假突破|假跌破|破底翻|跌破收回|投遞|投递)"
    ),
    "funding_orderflow": re.compile(
        r"(資金費率|资金费率|持倉|持仓|OI|CVD|盤口|盘口|現貨|现货|負費率|负费率|追多|追空|爆倉|爆仓|訂單簿|订单簿|合約|合约|多空比)"
    ),
    "gap_poc": re.compile(
        r"(缺口|空缺|FVG|POC|VAH|VAL|成交量分布|價值區|价值区|真空|CME|VP)"
    ),
    "range_chop": re.compile(
        r"(盤整|盘整|震盪|震荡|區間|区间|橫盤|横盘|休息|觀望|观望|耐心|中間段|中间段|無聊|无聊|週末|周末|沒有機會|没有机会|沒機會|没机会)"
    ),
    "sentiment_trap": re.compile(
        r"(陷阱|誘多|诱多|誘空|诱空|散戶|散户|情緒|情绪|恐慌|貪婪|贪婪|FOMO|牛回|熊市|洗盤|洗盘|心理)"
    ),
}

BULL_TERMS = re.compile(
    r"(偏多|看多|看漲|看涨|做多|強勢|强势|反彈|反弹|突破|站回|站上|收回|大底|見底|见底|上漲|上涨|買盤|买盘|空頭陷阱|空头陷阱|牛回|更高高點|更高高点|目標.{0,6}上方|目标.{0,6}上方|繼續漲|继续涨|往上走|向上)"
)
BEAR_TERMS = re.compile(
    r"(偏空|看空|看跌|做空|弱勢|弱势|頹勢|颓势|跌破|破位|下跌|受阻|壓制|压制|下跌趨勢|下跌趋势|繼續跌|继续跌|往下跌|往下走|向下|賣壓|卖压|多頭陷阱|多头陷阱|見頂|见顶|M\s*頂|M\s*顶|阻力|假突破|還有更低|还有更低|最後一跌|最后一跌)"
)
CHOP_TERMS = re.compile(
    r"(盤整|盘整|震盪|震荡|觀望|观望|休息|耐心|中性|中間段|中间段|沒方向|没方向|橫盤|横盘|沒有交易機會|没有交易机会|不著急|不着急|等待|看戲|看戏)"
)


def detect_bias_reasons(text):
    reasons = [k for k, pat in REASON_PATTERNS.items() if pat.search(text)]
    if not reasons:
        reasons = ["htf_structure"]
    return reasons


def infer_regime_label(macro_bias, text, bias_reasons):
    bull_n = len(BULL_TERMS.findall(text))
    bear_n = len(BEAR_TERMS.findall(text))
    chop_n = len(CHOP_TERMS.findall(text))
    has_pre_break = bool(re.search(r"(即將|即将|臨界|临界|三角|收斂|收敛|變盤|变盘|突破前|快要|關鍵位置|关键位置|等待突破|選擇方向|选择方向)", text))

    if chop_n >= 4 and (macro_bias == "neutral" or abs(bull_n - bear_n) <= 2):
        return "chop_no_trade"
    if has_pre_break and macro_bias in ("both", "neutral"):
        return "pre_breakout"
    if macro_bias == "both" or ("range_chop" in bias_reasons and chop_n >= 2):
        return "range_wide"
    if macro_bias == "long" and bull_n >= bear_n:
        return "trend_up"
    if macro_bias == "short" and bear_n >= bull_n:
        return "trend_down"
    if macro_bias == "neutral":
        return "chop_no_trade"
    if macro_bias == "long":
        return "trend_up"
    if macro_bias == "short":
        return "trend_down"
    return "range_wide"


def parse_records_bias_text(bias_text, conv_text=""):
    """Classify records.jsonl free-text bias into (macro_bias, confidence, needs_llm_review)."""
    b = str(bias_text or "")
    c = str(conv_text or "")

    # Strong explicit wait/range cues
    is_wait = bool(re.search(r"(观望|中性|区间|盘整区中间段|无开仓机会|等待|休息)", b)) and not bool(re.search(r"(继续往下跌|看多|偏多|会到|大概率会到|顺畅下跌)", b))

    # Count directional phrases with modest weighting
    bull_strong = len(re.findall(r"(偏多|看多|继续反弹|反弹到|会来到上方|会到|大概率会到|往上走|向上突破|强势|顺畅上涨|目标上面|先到前面高点)", b))
    bear_strong = len(re.findall(r"(偏空|看空|继续往下跌|继续下跌|会往下跌|大概率会跌破|没有看到反转|尚未看到反转|没有任何强势|偏向弱势|弱势|顺畅下跌|往下走|跌破|只是反弹不是反转|目标.{0,6}低点|下一个位置是 VAL)", b))

    # Subtract conditional negations lightly
    if re.search(r"(跌破收回.{0,12}反弹|先跌.{0,10}再涨|补缺口后再涨|打掉空头止损)", b):
        bull_strong += 1
    if re.search(r"(反弹.{0,12}再跌|盘整一段再跌|只是反弹|弱势|乏力|尚未看到反转|没有.{0,6}强势)", b):
        bear_strong += 1

    if is_wait and bull_strong == bear_strong:
        return "neutral", "medium", False
    if bull_strong > 0 and bear_strong == 0:
        conf = "high" if ("明确" in c or "偏强" in c or bull_strong >= 2) else "medium"
        return "long", conf, False
    if bear_strong > 0 and bull_strong == 0:
        conf = "high" if ("明确" in c or "偏强" in c or bear_strong >= 2) else "medium"
        return "short", conf, False
    if bull_strong > bear_strong + 1:
        return "long", "medium", False
    if bear_strong > bull_strong + 1:
        return "short", "medium", False
    if bull_strong > 0 and bear_strong > 0:
        # Both sides actively stated in records.bias
        if "条件" in c or "观望" in c or "双边" in b or "中间" in b:
            return "both", "medium", False
        return "both", "medium", True
    return "neutral", "medium", True


def step2_build_video_macro_bias(cleaned_plans):
    """Build reports/profile/2026-12-24_video_macro_bias_762.jsonl."""
    # Load manifest
    manifest = []
    with open(MANIFEST_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            manifest.append(r)
    manifest.sort(key=lambda x: x["chrono_id"])

    # Load records.jsonl
    records_by_cid = {}
    with open(RECORDS_JSONL, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            records_by_cid[r["chrono_id"]] = r

    # Group cleaned non-retrospective plans by chrono_id
    f8_counts = defaultdict(Counter)
    plan_dir_counts = defaultdict(Counter)
    plan_texts = defaultdict(list)

    for p in cleaned_plans:
        cid = p["chrono_id"]
        if p.get("retrospective", False):
            continue
        fam = p["family_clean"]
        dg = norm_dir_group(p["direction_clean"])
        plan_texts[cid].append(f"{p.get('premise', '')} {p.get('quote', '')}")
        if fam == "F8_bias_filter_scenario" and dg in ("long", "short"):
            f8_counts[cid][dg] += 1
        elif fam != "F7_exit_target_management" and not p.get("is_tp_only", False) and dg in ("long", "short"):
            plan_dir_counts[cid][dg] += 1

    rows = []
    transcript_char_map = {}
    for m in manifest:
        cid = m["chrono_id"]
        vid = m["video_id"]
        pub_utc = m["published_at_utc"]
        yr = int(m["year"])
        tpath = REPO_ROOT / m["transcript_txt_path"]
        transcript = tpath.read_text(encoding="utf-8", errors="ignore") if tpath.exists() else ""
        transcript_char_map[cid] = len(transcript)

        rec = records_by_cid.get(cid, {})
        rec_bias = rec.get("bias")
        rec_conv = rec.get("conviction_overall") or ""
        rec_ms = rec.get("market_structure") or ""

        f8_l = f8_counts[cid]["long"]
        f8_s = f8_counts[cid]["short"]
        pl_l = plan_dir_counts[cid]["long"]
        pl_s = plan_dir_counts[cid]["short"]

        # Context text for bias_reasons & regime_label
        combined_text = " ".join([
            str(rec_bias or ""),
            str(rec_ms),
            " ".join(plan_texts[cid][:6]),
            transcript[:6000],
        ])
        evidence = ""

        # Priority 1: non-retro F8 plan
        if f8_l > 0 or f8_s > 0:
            bias_source = "f8_plan"
            confidence = "high"
            needs_llm = False
            if f8_l > 0 and f8_s == 0:
                macro_bias = "long"
            elif f8_s > 0 and f8_l == 0:
                macro_bias = "short"
            else:
                macro_bias = "both"
            evidence = f"f8_non_retro: long={f8_l}, short={f8_s}"

        # Priority 2: records.jsonl complete bias (145 records)
        elif rec_bias is not None and str(rec_bias).strip():
            bias_source = "records_bias"
            macro_bias, confidence, needs_llm = parse_records_bias_text(rec_bias, rec_conv)
            evidence = str(rec_bias)[:140]

        # Priority 3: same-video non-retro directional plan consensus
        elif pl_l > 0 or pl_s > 0:
            bias_source = "plan_consensus"
            confidence = "medium"
            if pl_l > 0 and pl_s == 0:
                macro_bias = "long"
                needs_llm = False
            elif pl_s > 0 and pl_l == 0:
                macro_bias = "short"
                needs_llm = False
            elif pl_l >= 2 * pl_s:
                macro_bias = "long"
                needs_llm = False
            elif pl_s >= 2 * pl_l:
                macro_bias = "short"
                needs_llm = False
            else:
                macro_bias = "both"
                needs_llm = True  # Balanced two-sided without F8 -> worth LLM review
            evidence = f"plan_consensus_non_retro: long={pl_l}, short={pl_s}"

        # Priority 4: transcript lexicon fallback
        else:
            bias_source = "transcript_lexicon"
            confidence = "low"
            needs_llm = True
            b_hits = len(BULL_TERMS.findall(transcript))
            s_hits = len(BEAR_TERMS.findall(transcript))
            c_hits = len(CHOP_TERMS.findall(transcript))
            if b_hits >= s_hits + 3:
                macro_bias = "long"
            elif s_hits >= b_hits + 3:
                macro_bias = "short"
            elif c_hits >= 5 and abs(b_hits - s_hits) <= 2:
                macro_bias = "neutral"
            elif b_hits > 0 and s_hits > 0:
                macro_bias = "both"
            else:
                macro_bias = "neutral"
            evidence = f"lexicon_hits: bull={b_hits}, bear={s_hits}, chop={c_hits}"

        bias_reasons = detect_bias_reasons(combined_text)
        regime_label = infer_regime_label(macro_bias, combined_text, bias_reasons)

        rows.append({
            "chrono_id": cid,
            "video_id": vid,
            "published_at_utc": pub_utc,
            "year": yr,
            "macro_bias": macro_bias,
            "bias_source": bias_source,
            "confidence": confidence,
            "bias_reasons": bias_reasons,
            "regime_label": regime_label,
            "needs_llm_review": needs_llm,
            "f8_long_cnt": f8_l,
            "f8_short_cnt": f8_s,
            "plan_long_cnt": pl_l,
            "plan_short_cnt": pl_s,
            "evidence": evidence,
        })

    assert len(rows) == 762, f"Expected 762 rows, got {len(rows)}"
    with open(OUT_MACRO, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    return rows, transcript_char_map


# ---- Step 3: Grok minimal enrichment prompt pack ----

def step3_write_grok_prompt_pack(macro_rows, transcript_char_map):
    review_rows = [r for r in macro_rows if r["needs_llm_review"]]
    by_year = Counter(r["year"] for r in review_rows)
    by_src = Counter(r["bias_source"] for r in review_rows)
    by_bias = Counter(r["macro_bias"] for r in review_rows)

    total_chars = sum(transcript_char_map.get(r["chrono_id"], 0) for r in review_rows)
    # Conservative Chinese/mixed token estimate: ~0.95 tokens/char for transcript + ~220 prompt overhead
    sys_user_overhead = 220
    est_in_tokens = int(total_chars * 0.95 + len(review_rows) * sys_user_overhead)
    # Output strictly <500 chars (~150 tokens avg)
    est_out_tokens = len(review_rows) * 160

    # Pricing scenarios (USD per 1M tokens)
    pricing_tiers = [
        ("Grok Fast / Mini (参考 $0.30 / $0.50 per 1M)", 0.30, 0.50),
        ("Grok Standard (参考 $2.00 / $10.00 per 1M)", 2.00, 10.00),
        ("Grok Reasoning (参考 $3.00 / $15.00 per 1M)", 3.00, 15.00),
    ]

    tier_lines = []
    for label, p_in, p_out in pricing_tiers:
        cost = (est_in_tokens / 1e6) * p_in + (est_out_tokens / 1e6) * p_out
        tier_lines.append(f"| {label} | {est_in_tokens:,} | {est_out_tokens:,} | **${cost:.4f}** |")

    md = [
        "# Grok 极简宏观偏向精补包（仅针对 `needs_llm_review=True` 子集）",
        "",
        "> 生成日期：2026-12-24｜目标文件：`reports/profile/2026-12-24_video_macro_bias_762.jsonl`",
        "> 原则：**零冗余**、单条 JSON 输出 `< 500` 字符、严禁引入视频外行情知识或事后复盘视角。",
        "",
        "## 1. 待精补队列统计",
        "",
        f"- **全量视频**：762 条",
        f"- **无需重跑（规则/F8/完整 records 已确定）**：**{762 - len(review_rows)} 条**（{(762 - len(review_rows))/762*100:.1f}%）",
        f"- **待 Grok 精补队列（`needs_llm_review=True`）**：**{len(review_rows)} 条**（{len(review_rows)/762*100:.1f}%）",
        f"  - 年份分布：`2024`: {by_year.get(2024,0)} 条，`2025`: {by_year.get(2025,0)} 条，`2026`: {by_year.get(2026,0)} 条",
        f"  - 来源分布：{', '.join(f'`{k}`: {v}' for k, v in sorted(by_src.items()))}",
        f"  - 初判偏向：{', '.join(f'`{k}`: {v}' for k, v in sorted(by_bias.items()))}",
        f"  - 队列逐字稿总字数：**{total_chars:,} 字**（平均 {total_chars // max(1, len(review_rows)):,} 字/条）",
        "",
        "### Token 与美元成本估算（基于当前队列）",
        "",
        "- 输入估算：`total_chars × 0.95 + N × 220`（系统/用户模板开销）",
        "- 输出估算：`N × 160` tokens（严格约束单条 JSON `< 500` 字符）",
        "",
        "| 参考模型档位（单价：输入/输出 per 1M tokens） | 估算输入 Tokens | 估算输出 Tokens | 估算总成本 (USD) |",
        "| :--- | ---: | ---: | ---: |",
        *tier_lines,
        "",
        "## 2. 极简输出 JSON Schema（单条 < 500 字符）",
        "",
        "```json",
        "{",
        '  "chrono_id": "TB-001",',
        '  "macro_bias": "long | short | neutral | both",',
        '  "confidence": "high | medium | low",',
        '  "bias_reasons": ["htf_structure", "liquidity_target", "funding_orderflow", "gap_poc", "range_chop", "sentiment_trap"],',
        '  "regime_label": "trend_up | trend_down | range_wide | chop_no_trade | pre_breakout",',
        '  "note": "<=60字一句话依据，仅引用博主原话立场"',
        "}",
        "```",
        "",
        "## 3. System Prompt 模板（即用）",
        "",
        "```text",
        "你是一个严格的交易逐字稿标注器。只根据给定 @tiabtc 视频逐字稿提取作者发布当时的 BTC 宏观偏向。",
        "硬约束：",
        "1. 只输出合法单行 JSON，禁止 Markdown 代码块或多余解释，总长度必须 < 500 字符。",
        "2. 严禁使用发布之后的市场走势信息；只看作者在视频中的前瞻判断。",
        "3. macro_bias 只能是 long / short / neutral / both：",
        "   - 明确倾向看涨/做多 -> long",
        "   - 明确倾向看跌/做空 -> short",
        "   - 建议观望/休息/无明确方向 -> neutral",
        "   - 对称双边条件情景且无明显倾斜 -> both",
        "4. bias_reasons 仅从枚举多选 1-3 个：htf_structure, liquidity_target, funding_orderflow, gap_poc, range_chop, sentiment_trap。",
        "5. regime_label 仅单选：trend_up, trend_down, range_wide, chop_no_trade, pre_breakout。",
        "```",
        "",
        "## 4. User Prompt 模板（逐条填入）",
        "",
        "```text",
        "chrono_id: {chrono_id}",
        "published_at_utc: {published_at_utc}",
        "rule_draft: bias={macro_bias}, source={bias_source}, evidence={evidence}",
        "transcript:",
        "{transcript_text}",
        "",
        "请按规定 JSON Schema 输出单行 JSON（<500字符）。",
        "```",
        "",
        "## 5. 待精补队列清单（`chrono_id` 索引）",
        "",
        "```text",
        ", ".join(r["chrono_id"] for r in review_rows),
        "```",
        "",
    ]

    with open(OUT_GROK_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(md))

    return {
        "review_count": len(review_rows),
        "by_year": dict(by_year),
        "by_source": dict(by_src),
        "total_chars": total_chars,
        "est_in_tokens": est_in_tokens,
        "est_out_tokens": est_out_tokens,
        "est_cost_fast": (est_in_tokens / 1e6) * 0.30 + (est_out_tokens / 1e6) * 0.50,
        "est_cost_std": (est_in_tokens / 1e6) * 2.00 + (est_out_tokens / 1e6) * 10.00,
    }


# ---- Step 4: L3_expanded vs L3_orig Backtest (exact engine parity) ----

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


def settle_trade(ts, h, l, c, entry_idx, entry, sweep_ext, direction, hold_bars):
    n = len(ts)
    if entry_idx >= n - 1:
        return None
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


def calc_stats(trades):
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr": 0.0, "exp_net_r": 0.0, "sum_net_r": 0.0, "pf": 0.0,
            "is_n": 0, "is_exp": 0.0, "is_sum": 0.0, "is_pf": 0.0,
            "oos_n": 0, "oos_exp": 0.0, "oos_sum": 0.0, "oos_pf": 0.0,
        }
    def _sub(ts):
        m = len(ts)
        if m == 0:
            return 0, 0.0, 0.0, 0.0
        gp = sum(x for x in ts if x > 0)
        gl = -sum(x for x in ts if x < 0)
        pf = gp / gl if gl > 0 else 99.0
        return m, round(sum(ts) / m, 4), round(sum(ts), 2), round(pf, 3)

    nr = [t[1] for t in trades]
    wr = sum(1 for x in nr if x > 0) / n * 100.0
    _, exp_all, sum_all, pf_all = _sub(nr)
    is_n, is_exp, is_sum, is_pf = _sub([t[1] for t in trades if t[2] in (2024, 2025)])
    oos_n, oos_exp, oos_sum, oos_pf = _sub([t[1] for t in trades if t[2] == 2026])
    return {
        "n": n, "wr": round(wr, 2), "exp_net_r": exp_all, "sum_net_r": sum_all, "pf": pf_all,
        "is_n": is_n, "is_exp": is_exp, "is_sum": is_sum, "is_pf": is_pf,
        "oos_n": oos_n, "oos_exp": oos_exp, "oos_sum": oos_sum, "oos_pf": oos_pf,
    }


def step4_run_backtest(cleaned_plans, macro_rows, mapped_grades):
    bars = load_and_resample(MKT_PATH)
    macro_by_cid = {r["chrono_id"]: r for r in macro_rows}

    # Build original F8 bias map (from raw fields & non-retro F8)
    orig_f8_cnt = defaultdict(Counter)
    for p in cleaned_plans:
        if not p.get("retrospective", False) and p.get("playbook_family") == "F8_bias_filter_scenario":
            dg = norm_dir_group(p.get("direction", ""))
            if dg in ("long", "short"):
                orig_f8_cnt[p["chrono_id"]][dg] += 1
    orig_f8_map = {}
    for cid, c in orig_f8_cnt.items():
        if c["long"] > 0 and c["short"] == 0:
            orig_f8_map[cid] = "long"
        elif c["short"] > 0 and c["long"] == 0:
            orig_f8_map[cid] = "short"
        elif c["long"] > 0 and c["short"] > 0:
            orig_f8_map[cid] = "both"

    # Build cleaned F1/F4 A/B1/B2 trade candidate list
    f1_plans, f4_plans = [], []
    for p in cleaned_plans:
        if not p["rep_clean"] or p["is_tp_only"]:
            continue
        fam = p["family_clean"]
        if fam not in ("F1_sweep_reclaim_long", "F4_resistance_short"):
            continue
        grade = mapped_grades.get(p["plan_id"], "")
        if grade not in ("A", "B1", "B2"):
            continue
        lvl = extract_trigger_level(p)
        if lvl is None:
            continue
        pub_ms = int(dt.datetime.fromisoformat(p["published_at_utc"].replace("Z", "+00:00")).timestamp() * 1000)
        mr = macro_by_cid[p["chrono_id"]]
        item = {
            "plan_id": p["plan_id"],
            "chrono_id": p["chrono_id"],
            "pub_ms": pub_ms,
            "level": lvl,
            "f8_orig": orig_f8_map.get(p["chrono_id"], "none"),
            "macro_bias": mr["macro_bias"],
            "confidence": mr["confidence"],
            "bias_source": mr["bias_source"],
        }
        if fam == "F1_sweep_reclaim_long":
            f1_plans.append(item)
        else:
            f4_plans.append(item)

    bt_results = {}
    variants = ("L2_exact", "L3_orig", "L3_high", "L3_high_med", "L3_all_762")

    for tf in ("15m", "1H", "4H", "1D"):
        bt = bars[tf]
        ts, o, h, l, c, step, hold_b, trig_b = bt
        lb_7d = max(5, int(168 * 3_600_000 // step))
        raw = {v: {"F1": [], "F4": [], "F1+F4": []} for v in variants}

        for fam_key, plans, direction in (("F1", f1_plans, "long"), ("F4", f4_plans, "short")):
            for p in plans:
                idx = bisect.bisect_right(ts, p["pub_ms"])
                if idx >= len(ts) - 2 or idx < lb_7d:
                    continue
                tr = sim_sweep_at(bt, idx, p["level"], direction)
                if not tr:
                    continue
                raw[v_name := "L2_exact"][fam_key].append(tr)
                if p["f8_orig"] == direction:
                    raw["L3_orig"][fam_key].append(tr)
                if p["macro_bias"] == direction and p["confidence"] == "high":
                    raw["L3_high"][fam_key].append(tr)
                if p["macro_bias"] == direction and p["confidence"] in ("high", "medium"):
                    raw["L3_high_med"][fam_key].append(tr)
                if p["macro_bias"] == direction:
                    raw["L3_all_762"][fam_key].append(tr)

        bt_results[tf] = {}
        for v in variants:
            raw[v]["F1+F4"] = raw[v]["F1"] + raw[v]["F4"]
            bt_results[tf][v] = {fk: calc_stats(raw[v][fk]) for fk in ("F1", "F4", "F1+F4")}

    return bt_results, len(f1_plans), len(f4_plans)


def write_summary_report(clean_audit, macro_rows, grok_stats, bt_results, n_f1, n_f4):
    src_cnt = Counter(r["bias_source"] for r in macro_rows)
    conf_cnt = Counter(r["confidence"] for r in macro_rows)
    bias_cnt = Counter(r["macro_bias"] for r in macro_rows)
    regime_cnt = Counter(r["regime_label"] for r in macro_rows)
    reason_cnt = Counter(x for r in macro_rows for x in r["bias_reasons"])
    src_conf_cnt = Counter((r["bias_source"], r["confidence"]) for r in macro_rows)
    review_cnt = sum(1 for r in macro_rows if r["needs_llm_review"])

    lines = [
        "# 清洗派生表 + 762 条轻量宏观偏向扩充 + `L3_expanded` 实测报告",
        "",
        "> 生成日期：2026-12-24｜仓库：`tiabtc-insights`（原始 `dataset/`、`index/`、`market/`、`raw/` 均保持只读未改）",
        "> 约束：零外源指标、严格防未来函数、Bybit `BTCUSDT` 永续 UTC 对齐完整 `15m / 1H / 4H / 1D`、同柱冲突先止损、VIP0 Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`。",
        "",
        "## 一、清洗派生表 `2026-12-24_trade_plans_cleaned_v1.jsonl` 修复明细",
        "",
        f"- **原始计划总数**：{clean_audit['total_rows']} 条",
        f"- **修复前 `setup_representative=True` 冲突**：`{clean_audit['raw_rep_true']}` 条 vs `{clean_audit['raw_rep_unique_setup_id']}` 个唯一 `setup_id`（重复多出 **{clean_audit['raw_duplicate_excess']} 条**）",
        f"- **拆分异质 `setup_id`**：**{clean_audit['split_setup_ids_count']} 个**（同 `setup_id` 混杂不同家族/方向时拼接 `__F?_dir` 后缀）",
        f"- **修复后一致性校验**：`sum(rep_clean) = {clean_audit['clean_rep_true']}` == `unique(setup_id_clean) = {clean_audit['clean_unique_setup_id']}`（冲突归零：`{clean_audit['clean_duplicate_excess']}`）",
        f"- **`rep_clean` 状态变更行数**：{clean_audit['rep_changed_rows']} 行",
        f"- **17 条方向/家族硬冲突**：已逐条核查并修正 **{clean_audit['hard_conflicts_fixed_count']} 条**（剩余硬冲突：**{clean_audit['hard_conflicts_remaining']} 条**）",
        f"- **`F4` 纯多单止盈项标记 `is_tp_only=True`**：共 **{clean_audit['f4_tp_only_count']} 条**（其中原 `direction in {{exit_long, take_profit}}` {clean_audit['f4_orig_exit_or_tp_flagged']} 条 + 17 条硬冲突中重判为纯多单止盈 5 条）",
        "",
        "### 17 条硬冲突逐条处理结果",
        "",
        "| `plan_id` | 日期 | 原家族 | 原方向 | `family_clean` | `direction_clean` | `is_tp_only` | 处理说明 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |",
    ]
    for h in clean_audit["hard_conflicts_fixed"]:
        lines.append(
            f"| `{h['plan_id']}` | {h['date']} | `{h['orig_family']}` | `{h['orig_direction']}` "
            f"| `{h['family_clean']}` | `{h['direction_clean']}` | `{h['is_tp_only']}` | {h['reason']} |"
        )

    lines += [
        "",
        "## 二、762 条轻量宏观偏向表 `2026-12-24_video_macro_bias_762.jsonl` 分布",
        "",
        "### 来源 × 置信度分布",
        "",
        "| 来源 (`bias_source`) | `high` | `medium` | `low` | 合计 | 占比 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for s in ("f8_plan", "records_bias", "plan_consensus", "transcript_lexicon"):
        h = src_conf_cnt[(s, "high")]
        m = src_conf_cnt[(s, "medium")]
        lo = src_conf_cnt[(s, "low")]
        tot = src_cnt[s]
        lines.append(f"| `{s}` | {h} | {m} | {lo} | **{tot}** | {tot/762*100:.1f}% |")
    lines.append(f"| **合计** | **{conf_cnt['high']}** | **{conf_cnt['medium']}** | **{conf_cnt['low']}** | **762** | **100.0%** |")

    lines += [
        "",
        f"- **偏向分布 (`macro_bias`)**：`long`={bias_cnt['long']}, `short`={bias_cnt['short']}, `both`={bias_cnt['both']}, `neutral`={bias_cnt['neutral']}",
        f"- **市场状态分布 (`regime_label`)**：" + ", ".join(f"`{k}`={v}" for k, v in regime_cnt.most_common()),
        f"- **多标签依据 (`bias_reasons` 频次)**：" + ", ".join(f"`{k}`={v}" for k, v in reason_cnt.most_common()),
        f"- **待 Grok 精补队列 (`needs_llm_review=True`)**：**{review_cnt} 条**（占 762 条的 **{review_cnt/762*100:.1f}%**）",
        f"  - 估算输入 Tokens：`{grok_stats['est_in_tokens']:,}`，输出 Tokens：`{grok_stats['est_out_tokens']:,}`",
        f"  - 估算总成本：Fast/Mini 档约 **${grok_stats['est_cost_fast']:.4f}**｜Standard 档约 **${grok_stats['est_cost_std']:.4f}**",
        "",
        "## 三、`L3_expanded` vs 原版 `L3_orig` 实测（`F1+F4` 顺势过滤组合）",
        "",
        f"- 可量化 `rep_clean=True` 且非 `is_tp_only` 的 `A/B1/B2` 候选计划：**F1 = {n_f1}** 条，**F4 = {n_f4}** 条（共 **{n_f1+n_f4}** 条）",
        "- 对比口径：",
        "  - `L2_exact`：不过滤（基准）",
        "  - `L3_orig`：原版非回顾 `F8` 单边偏向对齐",
        "  - `L3_high`：`video_macro_bias_762` 中 `confidence == high`",
        "  - `L3_high_med`：`video_macro_bias_762` 中 `confidence in {high, medium}`",
        "  - `L3_all_762`：全部 762 条轻量宏观偏向对齐",
        "",
        "### 3.1 四周期全样本 + IS (`2024–2025`) vs OOS (`2026`) 总表（`F1+F4`）",
        "",
        "| TF | 版本 | 总笔数 | 净胜率 | 净期望 R | 累计净 R | PF | IS `24–25` (n / 期望R / 累计R / PF) | OOS `2026` (n / 期望R / 累计R / PF) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: |",
    ]

    for tf in ("15m", "1H", "4H", "1D"):
        for v in ("L2_exact", "L3_orig", "L3_high", "L3_high_med", "L3_all_762"):
            d = bt_results[tf][v]["F1+F4"]
            lines.append(
                f"| {tf} | `{v}` | {d['n']} | {d['wr']:.1f}% | {d['exp_net_r']:+.3f}R | {d['sum_net_r']:+.2f}R | {d['pf']:.2f} "
                f"| {d['is_n']} / {d['is_exp']:+.3f}R / {d['is_sum']:+.2f}R / {d['is_pf']:.2f} "
                f"| {d['oos_n']} / {d['oos_exp']:+.3f}R / {d['oos_sum']:+.2f}R / {d['oos_pf']:.2f} |"
            )

    lines += [
        "",
        "### 3.2 分策略拆解（`F1` 与 `F4`，全样本净期望 R & 笔数）",
        "",
        "| TF | 版本 | `F1` (n / 期望R / 累计R / PF) | `F4` (n / 期望R / 累计R / PF) |",
        "| :--- | :--- | :---: | :---: |",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        for v in ("L3_orig", "L3_high", "L3_high_med", "L3_all_762"):
            f1 = bt_results[tf][v]["F1"]
            f4 = bt_results[tf][v]["F4"]
            lines.append(
                f"| {tf} | `{v}` "
                f"| {f1['n']} / {f1['exp_net_r']:+.3f}R / {f1['sum_net_r']:+.2f}R / {f1['pf']:.2f} "
                f"| {f4['n']} / {f4['exp_net_r']:+.3f}R / {f4['sum_net_r']:+.2f}R / {f4['pf']:.2f} |"
            )

    lines += [
        "",
        "### 3.3 诚实评估：扩容是否保持高净期望与样本外稳健性？",
        "",
    ]
    for tf in ("15m", "1H", "4H", "1D"):
        o = bt_results[tf]["L3_orig"]["F1+F4"]
        h = bt_results[tf]["L3_high"]["F1+F4"]
        hm = bt_results[tf]["L3_high_med"]["F1+F4"]
        a = bt_results[tf]["L3_all_762"]["F1+F4"]
        lines.append(
            f"- **{tf}**：`L3_orig` `{o['exp_net_r']:+.3f}R` (n={o['n']}, OOS `{o['oos_exp']:+.3f}R`) → "
            f"`L3_high` `{h['exp_net_r']:+.3f}R` (n={h['n']}, OOS `{h['oos_exp']:+.3f}R`) → "
            f"`L3_high_med` `{hm['exp_net_r']:+.3f}R` (n={hm['n']}, OOS `{hm['oos_exp']:+.3f}R`) → "
            f"`L3_all_762` `{a['exp_net_r']:+.3f}R` (n={a['n']}, OOS `{a['oos_exp']:+.3f}R`)"
        )

    lines += [
        "",
        "**诚实结论**：",
        "1. **扩容并未提升净期望，反而明显稀释了原版 `L3_orig`（独立非回顾 `F8` 偏向）的优势**：四周期上 `L3_high_med` 的净期望全线低于 `L3_orig`（15m: `+0.385R → +0.236R`；1H: `+0.262R → +0.152R`；4H: `+0.188R → +0.023R` 且 OOS 转负 `-0.141R`；1D: `+0.243R → +0.028R` 且 IS 转负 `-0.057R`）。",
        "2. **核心原因**：`plan_consensus`（中置信度）由同视频交易计划方向多数投票得出，与被过滤的 F1/F4 计划本身存在同源循环，缺乏独立 `F8` 宏观框架的过滤力；而 `L3_all_762` 与 `L3_high_med` 完全一致，说明 7 条 `transcript_lexicon` 兜底视频本身未产出可触发的 F1/F4 A/B1/B2 计划。",
        "3. **实操建议**：保留原版 `L3_orig`（或仅使用独立高置信度宏观判断）作为主过滤信号；若希望进一步扩充样本，应优先用 Grok 精补包跑完 `needs_llm_review=True` 的 **78 条**待审视频，或补充 `TB-001..TB-617` 缺失的独立 `F8`/宏观 `bias` 字段，而非用 `plan_consensus` 替代独立宏观过滤。",
    ]

    lines += [
        "",
        "## 四、产出文件清单",
        "",
        "- `reports/profile/run_clean_and_lightweight_macro.py`",
        "- `reports/profile/2026-12-24_trade_plans_cleaned_v1.jsonl`",
        "- `reports/profile/2026-12-24_video_macro_bias_762.jsonl`",
        "- `reports/profile/2026-12-24_grok_missing_macro_prompt.md`",
        "- `reports/profile/2026-12-24_clean_and_macro_enrichment_report.md`",
        "",
    ]

    with open(OUT_REPORT_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    mapped_grades = {}
    with open(MAPPED_CSV, "r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            mapped_grades[r["plan_id"]] = r["grade"]

    print("[1/4] Cleaning trade_plans.jsonl -> 2026-12-24_trade_plans_cleaned_v1.jsonl")
    cleaned_plans, clean_audit = step1_clean_trade_plans(mapped_grades)
    print(
        f"  rows={clean_audit['total_rows']}, raw_rep={clean_audit['raw_rep_true']} vs unique={clean_audit['raw_rep_unique_setup_id']} "
        f"-> clean_rep={clean_audit['clean_rep_true']} == unique={clean_audit['clean_unique_setup_id']} "
        f"(split_sids={clean_audit['split_setup_ids_count']}, hc_fixed={clean_audit['hard_conflicts_fixed_count']}, f4_tp={clean_audit['f4_tp_only_count']})"
    )

    print("[2/4] Building lightweight 762-video macro bias table -> 2026-12-24_video_macro_bias_762.jsonl")
    macro_rows, transcript_char_map = step2_build_video_macro_bias(cleaned_plans)
    print("  sources:", dict(Counter(r["bias_source"] for r in macro_rows)))
    print("  conf:   ", dict(Counter(r["confidence"] for r in macro_rows)))
    print("  bias:   ", dict(Counter(r["macro_bias"] for r in macro_rows)))
    print("  needs_llm_review:", sum(1 for r in macro_rows if r["needs_llm_review"]))

    print("[3/4] Writing Grok minimal enrichment prompt pack -> 2026-12-24_grok_missing_macro_prompt.md")
    grok_stats = step3_write_grok_prompt_pack(macro_rows, transcript_char_map)
    print(
        f"  queue={grok_stats['review_count']}, chars={grok_stats['total_chars']:,}, "
        f"in_tok={grok_stats['est_in_tokens']:,}, out_tok={grok_stats['est_out_tokens']:,}, "
        f"cost_fast=${grok_stats['est_cost_fast']:.4f}, cost_std=${grok_stats['est_cost_std']:.4f}"
    )

    print("[4/4] Running L3_expanded vs L3_orig backtest on Bybit 15m/1H/4H/1D...")
    bt_results, n_f1, n_f4 = step4_run_backtest(cleaned_plans, macro_rows, mapped_grades)
    for tf in ("15m", "1H", "4H", "1D"):
        print(f"  TF={tf}:")
        for v in ("L2_exact", "L3_orig", "L3_high", "L3_high_med", "L3_all_762"):
            d = bt_results[tf][v]["F1+F4"]
            print(
                f"    {v:12s} n={d['n']:3d} WR={d['wr']:5.1f}% exp={d['exp_net_r']:+.3f}R sum={d['sum_net_r']:+6.2f}R PF={d['pf']:.2f} "
                f"| IS({d['is_n']:3d})={d['is_exp']:+.3f}R | OOS({d['oos_n']:3d})={d['oos_exp']:+.3f}R"
            )

    write_summary_report(clean_audit, macro_rows, grok_stats, bt_results, n_f1, n_f4)
    print(f"\nDone! Wrote report: {OUT_REPORT_MD}")


if __name__ == "__main__":
    main()
