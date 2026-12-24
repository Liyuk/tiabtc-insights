# Grok 极简宏观偏向精补包（仅针对 `needs_llm_review=True` 子集）

> 生成日期：2026-12-24｜目标文件：`reports/profile/2026-12-24_video_macro_bias_762.jsonl`
> 原则：**零冗余**、单条 JSON 输出 `< 500` 字符、严禁引入视频外行情知识或事后复盘视角。

## 1. 待精补队列统计

- **全量视频**：762 条
- **无需重跑（规则/F8/完整 records 已确定）**：**684 条**（89.8%）
- **待 Grok 精补队列（`needs_llm_review=True`）**：**78 条**（10.2%）
  - 年份分布：`2024`: 24 条，`2025`: 20 条，`2026`: 34 条
  - 来源分布：`plan_consensus`: 50, `records_bias`: 21, `transcript_lexicon`: 7
  - 初判偏向：`both`: 50, `long`: 6, `neutral`: 21, `short`: 1
  - 队列逐字稿总字数：**356,625 字**（平均 4,572 字/条）

### Token 与美元成本估算（基于当前队列）

- 输入估算：`total_chars × 0.95 + N × 220`（系统/用户模板开销）
- 输出估算：`N × 160` tokens（严格约束单条 JSON `< 500` 字符）

| 参考模型档位（单价：输入/输出 per 1M tokens） | 估算输入 Tokens | 估算输出 Tokens | 估算总成本 (USD) |
| :--- | ---: | ---: | ---: |
| Grok Fast / Mini (参考 $0.30 / $0.50 per 1M) | 355,953 | 12,480 | **$0.1130** |
| Grok Standard (参考 $2.00 / $10.00 per 1M) | 355,953 | 12,480 | **$0.8367** |
| Grok Reasoning (参考 $3.00 / $15.00 per 1M) | 355,953 | 12,480 | **$1.2551** |

## 2. 极简输出 JSON Schema（单条 < 500 字符）

```json
{
  "chrono_id": "TB-001",
  "macro_bias": "long | short | neutral | both",
  "confidence": "high | medium | low",
  "bias_reasons": ["htf_structure", "liquidity_target", "funding_orderflow", "gap_poc", "range_chop", "sentiment_trap"],
  "regime_label": "trend_up | trend_down | range_wide | chop_no_trade | pre_breakout",
  "note": "<=60字一句话依据，仅引用博主原话立场"
}
```

## 3. System Prompt 模板（即用）

```text
你是一个严格的交易逐字稿标注器。只根据给定 @tiabtc 视频逐字稿提取作者发布当时的 BTC 宏观偏向。
硬约束：
1. 只输出合法单行 JSON，禁止 Markdown 代码块或多余解释，总长度必须 < 500 字符。
2. 严禁使用发布之后的市场走势信息；只看作者在视频中的前瞻判断。
3. macro_bias 只能是 long / short / neutral / both：
   - 明确倾向看涨/做多 -> long
   - 明确倾向看跌/做空 -> short
   - 建议观望/休息/无明确方向 -> neutral
   - 对称双边条件情景且无明显倾斜 -> both
4. bias_reasons 仅从枚举多选 1-3 个：htf_structure, liquidity_target, funding_orderflow, gap_poc, range_chop, sentiment_trap。
5. regime_label 仅单选：trend_up, trend_down, range_wide, chop_no_trade, pre_breakout。
```

## 4. User Prompt 模板（逐条填入）

```text
chrono_id: {chrono_id}
published_at_utc: {published_at_utc}
rule_draft: bias={macro_bias}, source={bias_source}, evidence={evidence}
transcript:
{transcript_text}

请按规定 JSON Schema 输出单行 JSON（<500字符）。
```

## 5. 待精补队列清单（`chrono_id` 索引）

```text
TB-026, TB-046, TB-048, TB-051, TB-107, TB-109, TB-110, TB-112, TB-120, TB-128, TB-133, TB-134, TB-136, TB-140, TB-144, TB-148, TB-175, TB-181, TB-182, TB-188, TB-191, TB-218, TB-227, TB-236, TB-287, TB-289, TB-291, TB-303, TB-332, TB-341, TB-356, TB-408, TB-420, TB-436, TB-444, TB-445, TB-446, TB-448, TB-452, TB-459, TB-461, TB-462, TB-465, TB-493, TB-514, TB-516, TB-527, TB-533, TB-537, TB-542, TB-575, TB-576, TB-580, TB-589, TB-604, TB-609, TB-613, TB-648, TB-650, TB-651, TB-658, TB-671, TB-674, TB-679, TB-686, TB-701, TB-714, TB-716, TB-721, TB-740, TB-743, TB-745, TB-753, TB-754, TB-755, TB-756, TB-759, TB-760
```
