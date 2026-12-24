#!/usr/bin/env python3
"""Patch 78 pending BTC video macro biases using local grok CLI."""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
PROFILE_DIR = REPO_ROOT / "reports" / "profile"
INPUT_MACRO_PATH = PROFILE_DIR / "2026-12-24_video_macro_bias_762.jsonl"
MANIFEST_CSV_PATH = REPO_ROOT / "index" / "video_manifest.csv"
PATCH_OUTPUT_PATH = PROFILE_DIR / "grok_macro_bias_patch.jsonl"
FINAL_OUTPUT_PATH = PROFILE_DIR / "2026-12-24_video_macro_bias_762_final.jsonl"
GROK_BIN = shutil.which("grok") or os.path.expanduser("~/.local/bin/grok")

MAX_WORKERS = 6
MAX_RETRIES = 2
TIMEOUT_SEC = 60
MAX_FAILURES_BEFORE_ABORT = 10

VALID_MACRO_BIAS = {"long", "short", "neutral", "both"}
VALID_CONFIDENCE = {"high", "medium", "low"}
VALID_BIAS_REASONS = {
    "htf_structure",
    "liquidity_target",
    "funding_orderflow",
    "gap_poc",
    "range_chop",
    "sentiment_trap",
}
VALID_REGIME_LABEL = {
    "trend_up",
    "trend_down",
    "range_wide",
    "chop_no_trade",
    "pre_breakout",
}

SYSTEM_PROMPT = """你是一个严格的交易逐字稿标注器。只根据给定 @tiabtc 视频逐字稿提取作者发布当时的 BTC 宏观偏向。
硬约束：
1. 只输出合法单行 JSON，禁止 Markdown 代码块或多余解释，总长度必须 < 500 字符。
2. 严禁使用发布之后的市场走势信息；只看作者在视频中的前瞻判断。
3. macro_bias 只能是 long / short / neutral / both：
   - 明确倾向看涨/做多 -> long
   - 明确倾向看跌/做空 -> short
   - 建议观望/休息/无明确方向 -> neutral
   - 对称双边条件情景且无明显倾斜 -> both
4. bias_reasons 仅从枚举多选 1-3 个：htf_structure, liquidity_target, funding_orderflow, gap_poc, range_chop, sentiment_trap。
5. regime_label 仅单选：trend_up, trend_down, range_wide, chop_no_trade, pre_breakout。"""

USER_PROMPT_TEMPLATE = """chrono_id: {chrono_id}
published_at_utc: {published_at_utc}
rule_draft: bias={macro_bias}, source={bias_source}, evidence={evidence}
transcript:
{transcript_text}

请按规定 JSON Schema 输出单行 JSON（<500字符）。"""

AUTH_OR_RATE_RE = re.compile(
    r"(rate[\s_-]?limit|too many requests|\b429\b|\b401\b|\b403\b|"
    r"unauthorized|authentication failed|not logged in|login required|"
    r"invalid api key|invalid token|token expired|quota exceeded)",
    re.IGNORECASE,
)

FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def load_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if s:
                rows.append(json.loads(s))
    return rows


def load_manifest_transcripts(path: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            cid = row.get("chrono_id", "").strip()
            tp = row.get("transcript_txt_path", "").strip()
            if cid and tp:
                mapping[cid] = tp
    return mapping


def extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    m = FENCE_RE.match(text)
    if m:
        text = m.group(1).strip()

    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        candidate = text[start : end + 1]
        obj = json.loads(candidate)
        if isinstance(obj, dict):
            return obj

    raise ValueError(f"Could not extract JSON object from output: {text[:240]!r}")


def validate_patch_record(obj: dict[str, Any], expected_chrono_id: str) -> dict[str, Any]:
    cid = obj.get("chrono_id")
    if cid != expected_chrono_id:
        raise ValueError(f"chrono_id mismatch: got {cid!r}, expected {expected_chrono_id!r}")

    macro_bias = obj.get("macro_bias")
    if macro_bias not in VALID_MACRO_BIAS:
        raise ValueError(f"invalid macro_bias: {macro_bias!r}")

    confidence = obj.get("confidence")
    if confidence not in VALID_CONFIDENCE:
        raise ValueError(f"invalid confidence: {confidence!r}")

    reasons_raw = obj.get("bias_reasons")
    if not isinstance(reasons_raw, list):
        raise ValueError(f"bias_reasons is not a list: {reasons_raw!r}")
    reasons: list[str] = []
    seen: set[str] = set()
    for r in reasons_raw:
        if not isinstance(r, str) or r not in VALID_BIAS_REASONS:
            raise ValueError(f"invalid bias_reason item: {r!r}")
        if r not in seen:
            seen.add(r)
            reasons.append(r)
    if not (1 <= len(reasons) <= 3):
        raise ValueError(f"bias_reasons length must be 1..3, got {len(reasons)}: {reasons!r}")

    regime_label = obj.get("regime_label")
    if regime_label not in VALID_REGIME_LABEL:
        raise ValueError(f"invalid regime_label: {regime_label!r}")

    note = obj.get("note")
    if not isinstance(note, str) or not note.strip():
        raise ValueError(f"invalid note: {note!r}")
    note_clean = " ".join(note.strip().split())
    if len(note_clean) > 60:
        note_clean = note_clean[:60]

    return {
        "chrono_id": expected_chrono_id,
        "macro_bias": macro_bias,
        "confidence": confidence,
        "bias_reasons": reasons,
        "regime_label": regime_label,
        "note": note_clean,
    }


def call_grok_once(user_prompt: str, timeout_sec: int = TIMEOUT_SEC) -> tuple[str, str, int]:
    cmd = [
        GROK_BIN,
        "-p",
        user_prompt,
        "--system-prompt",
        SYSTEM_PROMPT,
        "--output-format",
        "plain",
        "--no-memory",
        "--no-plan",
        "--no-subagents",
        "--disable-web-search",
        "--tools",
        "",
    ]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout_sec,
        stdin=subprocess.DEVNULL,
    )
    return proc.stdout, proc.stderr, proc.returncode


def check_fatal_error(text: str) -> str | None:
    m = AUTH_OR_RATE_RE.search(text)
    if m:
        return m.group(0)
    return None


def print_dist(label: str, rows: list[dict[str, Any]], field: str) -> None:
    cnt = Counter(str(r.get(field, "<missing>")) for r in rows)
    ordered = ", ".join(f"{k}={v}" for k, v in sorted(cnt.items(), key=lambda x: (-x[1], x[0])))
    print(f"  {label} {field}: {ordered}")


def main() -> int:
    t0 = time.monotonic()
    print(f"REPO_ROOT: {REPO_ROOT}")

    if not INPUT_MACRO_PATH.is_file():
        print(f"ERROR: Missing input file: {INPUT_MACRO_PATH}", file=sys.stderr)
        return 1
    if not MANIFEST_CSV_PATH.is_file():
        print(f"ERROR: Missing manifest file: {MANIFEST_CSV_PATH}", file=sys.stderr)
        return 1
    if not Path(GROK_BIN).exists():
        print(f"ERROR: Missing grok CLI: {GROK_BIN}", file=sys.stderr)
        return 1

    all_rows = load_jsonl(INPUT_MACRO_PATH)
    pending_rows = [r for r in all_rows if r.get("needs_llm_review") is True]
    manifest = load_manifest_transcripts(MANIFEST_CSV_PATH)
    print(f"Loaded {len(all_rows)} rows; pending needs_llm_review=True: {len(pending_rows)}")

    # Checkpoint resume
    completed: dict[str, dict[str, Any]] = {}
    if PATCH_OUTPUT_PATH.is_file():
        for rec in load_jsonl(PATCH_OUTPUT_PATH):
            cid = rec.get("chrono_id")
            if isinstance(cid, str):
                try:
                    completed[cid] = validate_patch_record(rec, cid)
                except ValueError as e:
                    print(f"WARN: Skipping invalid cached record {cid}: {e}", file=sys.stderr)
    print(f"Resumed completed patch records from checkpoint: {len(completed)}")

    todo_rows = [r for r in pending_rows if r["chrono_id"] not in completed]
    print(f"Remaining to process: {len(todo_rows)}")

    lock = threading.Lock()
    stop_event = threading.Event()
    fatal_reason: list[str] = []
    failures: list[tuple[str, str]] = []
    newly_done = 0

    def process_item(row: dict[str, Any]) -> tuple[str, dict[str, Any] | None, str | None]:
        cid = row["chrono_id"]
        if stop_event.is_set():
            return cid, None, "aborted"

        rel_tp = manifest.get(cid)
        if not rel_tp:
            return cid, None, f"missing transcript_txt_path in manifest for {cid}"
        tp_path = REPO_ROOT / rel_tp
        if not tp_path.is_file():
            return cid, None, f"transcript file not found: {tp_path}"

        transcript_text = tp_path.read_text(encoding="utf-8")
        user_prompt = USER_PROMPT_TEMPLATE.format(
            chrono_id=cid,
            published_at_utc=row.get("published_at_utc", ""),
            macro_bias=row.get("macro_bias", ""),
            bias_source=row.get("bias_source", ""),
            evidence=row.get("evidence", ""),
            transcript_text=transcript_text,
        )

        last_err = ""
        for attempt in range(1, MAX_RETRIES + 2):
            if stop_event.is_set():
                return cid, None, "aborted"
            attempt_prompt = user_prompt
            attempt_timeout = TIMEOUT_SEC
            if attempt >= 2:
                attempt_prompt += (
                    "\n注意：不要调用任何工具或核对外部文件，也不要输出说明文字，直接基于以上逐字稿输出一行合法 JSON。"
                    "必须包含全部 6 个字段：chrono_id, macro_bias (long|short|neutral|both), "
                    "confidence (high|medium|low), bias_reasons (1-3个枚举数组), "
                    "regime_label (trend_up|trend_down|range_wide|chop_no_trade|pre_breakout), note (<=60字一句话依据)。"
                )
                attempt_timeout = max(TIMEOUT_SEC, 120)
            try:
                stdout, stderr, rc = call_grok_once(attempt_prompt, timeout_sec=attempt_timeout)
            except subprocess.TimeoutExpired:
                last_err = f"attempt {attempt}: timeout after {attempt_timeout}s"
                continue
            except Exception as exc:
                last_err = f"attempt {attempt}: subprocess error: {exc}"
                continue

            combined_err = f"{stderr}\n{stdout}"
            if rc != 0:
                fatal = check_fatal_error(combined_err)
                if fatal:
                    with lock:
                        if not fatal_reason:
                            fatal_reason.append(f"auth/rate-limit detected ({fatal}) on {cid}: {combined_err[:300]}")
                    stop_event.set()
                    return cid, None, f"fatal auth/rate-limit: {fatal}"
                last_err = f"attempt {attempt}: rc={rc}, stderr={stderr.strip()[:200]!r}"
                time.sleep(1.5 * attempt)
                continue

            try:
                obj = extract_json_object(stdout)
                validated = validate_patch_record(obj, cid)
                return cid, validated, None
            except Exception as exc:
                fatal = check_fatal_error(stdout + "\n" + stderr)
                if fatal:
                    with lock:
                        if not fatal_reason:
                            fatal_reason.append(f"auth/rate-limit detected ({fatal}) on {cid}: {stdout[:300]}")
                    stop_event.set()
                    return cid, None, f"fatal auth/rate-limit: {fatal}"
                last_err = f"attempt {attempt}: parse/validate error: {exc} | raw={stdout.strip()[:200]!r}"
                time.sleep(1.0 * attempt)

        return cid, None, last_err

    if todo_rows:
        PATCH_OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
        with PATCH_OUTPUT_PATH.open("a", encoding="utf-8") as out_f:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                future_map = {executor.submit(process_item, row): row["chrono_id"] for row in todo_rows}
                for idx, future in enumerate(as_completed(future_map), start=1):
                    cid = future_map[future]
                    try:
                        ret_cid, record, err = future.result()
                    except Exception as exc:
                        ret_cid, record, err = cid, None, f"unexpected worker exception: {exc}"

                    if record is not None:
                        with lock:
                            completed[ret_cid] = record
                            out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
                            out_f.flush()
                            newly_done += 1
                            total_done = len(completed)
                        if total_done % 10 == 0 or total_done == len(pending_rows):
                            elapsed = time.monotonic() - t0
                            print(f"[{total_done}/{len(pending_rows)}] completed {ret_cid} ({elapsed:.1f}s elapsed)")
                    elif err != "aborted":
                        with lock:
                            failures.append((ret_cid, err or "unknown error"))
                            fail_count = len(failures)
                        print(f"FAIL {ret_cid} ({fail_count}): {err}", file=sys.stderr)
                        if fail_count > MAX_FAILURES_BEFORE_ABORT:
                            with lock:
                                if not fatal_reason:
                                    fatal_reason.append(
                                        f"exceeded {MAX_FAILURES_BEFORE_ABORT} failures ({fail_count})"
                                    )
                            stop_event.set()
                            for f_pending in future_map:
                                f_pending.cancel()

    elapsed_total = time.monotonic() - t0
    print(f"\nRun summary: total_pending={len(pending_rows)}, succeeded={len(completed)}, newly_done={newly_done}, failed={len(failures)}, elapsed={elapsed_total:.1f}s")

    if fatal_reason:
        print(f"ABORTED: {fatal_reason[0]}", file=sys.stderr)
        return 2

    if len(completed) != len(pending_rows):
        missing_cids = [r["chrono_id"] for r in pending_rows if r["chrono_id"] not in completed]
        print(f"INCOMPLETE: {len(missing_cids)} items still missing: {missing_cids[:15]}", file=sys.stderr)
        return 3

    # Re-write patch file cleanly in pending chrono_id order (deduped)
    ordered_patches = [completed[r["chrono_id"]] for r in pending_rows]
    with PATCH_OUTPUT_PATH.open("w", encoding="utf-8") as f:
        for rec in ordered_patches:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # Merge into final 762 jsonl
    final_rows: list[dict[str, Any]] = []
    for row in all_rows:
        cid = row["chrono_id"]
        if row.get("needs_llm_review") is True and cid in completed:
            patch = completed[cid]
            merged = dict(row)
            merged["rule_draft_bias"] = row.get("macro_bias")
            merged["rule_draft_source"] = row.get("bias_source")
            merged["macro_bias"] = patch["macro_bias"]
            merged["confidence"] = patch["confidence"]
            merged["bias_reasons"] = patch["bias_reasons"]
            merged["regime_label"] = patch["regime_label"]
            merged["note"] = patch["note"]
            merged["bias_source"] = "grok_patch"
            merged["needs_llm_review"] = False
            merged["grok_patched"] = True
            final_rows.append(merged)
        else:
            final_rows.append(row)

    with FINAL_OUTPUT_PATH.open("w", encoding="utf-8") as f:
        for row in final_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    pending_after = [r for r in final_rows if r.get("grok_patched") is True]
    print(f"\nWrote patch file: {PATCH_OUTPUT_PATH} ({len(ordered_patches)} rows)")
    print(f"Wrote final file: {FINAL_OUTPUT_PATH} ({len(final_rows)} rows)")

    print("\n--- Distribution: 78 Pending Subset (Before -> After) ---")
    print_dist("BEFORE", pending_rows, "macro_bias")
    print_dist("AFTER ", pending_after, "macro_bias")
    print_dist("BEFORE", pending_rows, "confidence")
    print_dist("AFTER ", pending_after, "confidence")
    print_dist("BEFORE", pending_rows, "regime_label")
    print_dist("AFTER ", pending_after, "regime_label")

    print("\n--- Distribution: Full 762 Corpus (Before -> After) ---")
    print_dist("BEFORE", all_rows, "macro_bias")
    print_dist("AFTER ", final_rows, "macro_bias")
    print_dist("BEFORE", all_rows, "confidence")
    print_dist("AFTER ", final_rows, "confidence")
    print_dist("BEFORE", all_rows, "regime_label")
    print_dist("AFTER ", final_rows, "regime_label")

    print("\n--- Sample 3 Grok Patch Outputs ---")
    for sample in ordered_patches[:3]:
        print(" ", json.dumps(sample, ensure_ascii=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
