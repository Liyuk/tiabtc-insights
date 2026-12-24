# 清洗派生表 + 762 条轻量宏观偏向扩充 + `L3_expanded` 实测报告

> 生成日期：2026-12-24｜仓库：`tiabtc-insights`（原始 `dataset/`、`index/`、`market/`、`raw/` 均保持只读未改）
> 约束：零外源指标、严格防未来函数、Bybit `BTCUSDT` 永续 UTC 对齐完整 `15m / 1H / 4H / 1D`、同柱冲突先止损、VIP0 Maker `0.02%` / Taker `0.055%` + 滑点 `0.03%`。

## 一、清洗派生表 `2026-12-24_trade_plans_cleaned_v1.jsonl` 修复明细

- **原始计划总数**：3653 条
- **修复前 `setup_representative=True` 冲突**：`3557` 条 vs `3505` 个唯一 `setup_id`（重复多出 **52 条**）
- **拆分异质 `setup_id`**：**38 个**（同 `setup_id` 混杂不同家族/方向时拼接 `__F?_dir` 后缀）
- **修复后一致性校验**：`sum(rep_clean) = 3554` == `unique(setup_id_clean) = 3554`（冲突归零：`0`）
- **`rep_clean` 状态变更行数**：11 行
- **17 条方向/家族硬冲突**：已逐条核查并修正 **17 条**（剩余硬冲突：**0 条**）
- **`F4` 纯多单止盈项标记 `is_tp_only=True`**：共 **30 条**（其中原 `direction in {exit_long, take_profit}` 25 条 + 17 条硬冲突中重判为纯多单止盈 5 条）

### 17 条硬冲突逐条处理结果

| `plan_id` | 日期 | 原家族 | 原方向 | `family_clean` | `direction_clean` | `is_tp_only` | 处理说明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :---: | :--- |
| `pbZzQFfXnDE-P6` | 2024-04-08 | `F4_resistance_short` | `long_bias` | `F4_resistance_short` | `short_bias` | `False` | 条件式 ATH 假突破止盈/对冲做空情景，原标 long_bias 误反映现有底仓方向 |
| `RjszxAbSteY-P3` | 2024-05-06 | `F4_resistance_short` | `long_bias` | `F7_exit_target_management` | `long_bias` | `True` | 通道中轴多单第一止盈位+回调加仓做多描述，属多单止盈管理而非 F4 做空 |
| `XFbraTIh5t0-P5` | 2024-11-25 | `F1_sweep_reclaim_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 描述已发生的扫前高下跌与首次市场框架转变，非 F1 扫低收回做多计划 |
| `sz78hNrk6Vg-P2` | 2025-01-15 | `F4_resistance_short` | `long` | `F4_resistance_short` | `short_bias` | `False` | 条件式假突破迅速跌回则做空，原标 long 误反映备选继续持多分支 |
| `rp9tZshGOJQ-P2` | 2025-02-07 | `F4_resistance_short` | `long` | `F7_exit_target_management` | `exit_long` | `True` | 平行顶纯多单阶段性止盈及移动保本止损建议，非 F4 新开空单 |
| `ZF13wcTSY8c-P7` | 2025-06-13 | `F6_breakdown_continuation` | `long` | `F8_bias_filter_scenario` | `long_bias` | `False` | 若不能跌破下方则撤离并另寻更低位做 C 浪反弹，属情景切换而非 F6 破位追空 |
| `X1xGvm8QktM-P2` | 2025-06-24 | `F4_resistance_short` | `long` | `F7_exit_target_management` | `exit_long` | `True` | 日线 AMD 前高上方纯多单阶段性止盈提示，非 F4 做空入场 |
| `8nwKVrHVpp4-P2` | 2025-07-10 | `F4_resistance_short` | `long` | `F7_exit_target_management` | `exit_long` | `True` | 原先下方做多者落袋为安提示，纯多单止盈项 |
| `pJoTBCUNVp8-P7` | 2025-11-24 | `F4_resistance_short` | `long` | `F7_exit_target_management` | `exit_long` | `True` | 小级别做多的两个明确目标位（S/R 互换线），纯多单止盈目标 |
| `tYTZz5mUzwA-P2` | 2025-11-25 | `F4_resistance_short` | `long_bias` | `F4_resistance_short` | `neutral` | `False` | 留意反弹至 S/R 互换阻力位的反应，尚未确认做空或做多方向 |
| `Ien0VRxBwQw-P3` | 2025-11-26 | `F4_resistance_short` | `long_bias` | `F8_bias_filter_scenario` | `long_bias` | `False` | 判断小区域形成空头陷阱、盘整后继续向上突破，非 F4 假突破做空 |
| `RQ3KxYhLsEc-P3` | 2025-12-16 | `F1_sweep_reclaim_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 认为先向上打掉空头止损再往下跌概率更大，属空头宏观情景而非 F1 做多 |
| `KKuURzQQ5pg-P1` | 2025-12-24 | `F1_sweep_reclaim_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 更倾向先跌破前低拿流动性再谈突破下降趋势线，属先空情景推演 |
| `RyofdKMaZUY-P1` | 2026-02-04 | `F3_reclaim_level_long` | `short` | `F8_bias_filter_scenario` | `short` | `False` | 大趋势向下且未收回前低，仅强调除非收回才能做多，实为空头趋势判断 |
| `PVhAyO1N1Y0-P1` | 2026-06-05 | `F3_reclaim_level_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 反弹无延续、尚未向上突破关键线，属弱势空头延续情景 |
| `s2PEcdxTVmI-P3` | 2026-08-13 | `F2_support_pullback_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 日线不断下测前低且撑不住，属支撑趋弱空头偏向而非 F2 回调做多 |
| `DNlvzWKtJ_0-P3` | 2026-09-24 | `F2_support_pullback_long` | `short_bias` | `F8_bias_filter_scenario` | `short_bias` | `False` | 担忧 M 顶与日线背离开启回调，属顶部风险提示而非 F2 支撑做多 |

## 二、762 条轻量宏观偏向表 `2026-12-24_video_macro_bias_762.jsonl` 分布

### 来源 × 置信度分布

| 来源 (`bias_source`) | `high` | `medium` | `low` | 合计 | 占比 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `f8_plan` | 494 | 0 | 0 | **494** | 64.8% |
| `records_bias` | 15 | 58 | 0 | **73** | 9.6% |
| `plan_consensus` | 0 | 188 | 0 | **188** | 24.7% |
| `transcript_lexicon` | 0 | 0 | 7 | **7** | 0.9% |
| **合计** | **509** | **246** | **7** | **762** | **100.0%** |

- **偏向分布 (`macro_bias`)**：`long`=398, `short`=187, `both`=141, `neutral`=36
- **市场状态分布 (`regime_label`)**：`range_wide`=581, `chop_no_trade`=109, `pre_breakout`=50, `trend_down`=13, `trend_up`=9
- **多标签依据 (`bias_reasons` 频次)**：`htf_structure`=762, `range_chop`=753, `liquidity_target`=733, `gap_poc`=574, `funding_orderflow`=570, `sentiment_trap`=386
- **待 Grok 精补队列 (`needs_llm_review=True`)**：**78 条**（占 762 条的 **10.2%**）
  - 估算输入 Tokens：`355,953`，输出 Tokens：`12,480`
  - 估算总成本：Fast/Mini 档约 **$0.1130**｜Standard 档约 **$0.8367**

## 三、`L3_expanded` vs 原版 `L3_orig` 实测（`F1+F4` 顺势过滤组合）

- 可量化 `rep_clean=True` 且非 `is_tp_only` 的 `A/B1/B2` 候选计划：**F1 = 255** 条，**F4 = 267** 条（共 **522** 条）
- 对比口径：
  - `L2_exact`：不过滤（基准）
  - `L3_orig`：原版非回顾 `F8` 单边偏向对齐
  - `L3_high`：`video_macro_bias_762` 中 `confidence == high`
  - `L3_high_med`：`video_macro_bias_762` 中 `confidence in {high, medium}`
  - `L3_all_762`：全部 762 条轻量宏观偏向对齐

### 3.1 四周期全样本 + IS (`2024–2025`) vs OOS (`2026`) 总表（`F1+F4`）

| TF | 版本 | 总笔数 | 净胜率 | 净期望 R | 累计净 R | PF | IS `24–25` (n / 期望R / 累计R / PF) | OOS `2026` (n / 期望R / 累计R / PF) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: |
| 15m | `L2_exact` | 280 | 42.5% | +0.086R | +23.95R | 1.14 | 171 / +0.067R / +11.52R / 1.11 | 109 / +0.114R / +12.43R / 1.20 |
| 15m | `L3_orig` | 73 | 53.4% | +0.385R | +28.10R | 1.80 | 52 / +0.299R / +15.55R / 1.60 | 21 / +0.597R / +12.54R / 2.35 |
| 15m | `L3_high` | 75 | 52.0% | +0.345R | +25.91R | 1.69 | 52 / +0.299R / +15.55R / 1.60 | 23 / +0.450R / +10.35R / 1.90 |
| 15m | `L3_high_med` | 114 | 49.1% | +0.236R | +26.93R | 1.44 | 82 / +0.259R / +21.24R / 1.49 | 32 / +0.178R / +5.69R / 1.31 |
| 15m | `L3_all_762` | 114 | 49.1% | +0.236R | +26.93R | 1.44 | 82 / +0.259R / +21.24R / 1.49 | 32 / +0.178R / +5.69R / 1.31 |
| 1H | `L2_exact` | 271 | 40.6% | +0.043R | +11.80R | 1.07 | 168 / +0.029R / +4.85R / 1.05 | 103 / +0.067R / +6.95R / 1.11 |
| 1H | `L3_orig` | 72 | 48.6% | +0.262R | +18.88R | 1.49 | 51 / +0.203R / +10.35R / 1.38 | 21 / +0.406R / +8.53R / 1.79 |
| 1H | `L3_high` | 74 | 47.3% | +0.225R | +16.67R | 1.41 | 51 / +0.203R / +10.35R / 1.38 | 23 / +0.275R / +6.33R / 1.49 |
| 1H | `L3_high_med` | 114 | 45.6% | +0.152R | +17.29R | 1.26 | 82 / +0.200R / +16.40R / 1.36 | 32 / +0.028R / +0.89R / 1.04 |
| 1H | `L3_all_762` | 114 | 45.6% | +0.152R | +17.29R | 1.26 | 82 / +0.200R / +16.40R / 1.36 | 32 / +0.028R / +0.89R / 1.04 |
| 4H | `L2_exact` | 247 | 38.9% | +0.017R | +4.22R | 1.03 | 152 / +0.087R / +13.17R / 1.14 | 95 / -0.094R / -8.95R / 0.86 |
| 4H | `L3_orig` | 68 | 42.6% | +0.188R | +12.77R | 1.31 | 47 / +0.173R / +8.12R / 1.29 | 21 / +0.221R / +4.65R / 1.36 |
| 4H | `L3_high` | 70 | 41.4% | +0.151R | +10.58R | 1.25 | 47 / +0.173R / +8.12R / 1.29 | 23 / +0.107R / +2.46R / 1.16 |
| 4H | `L3_high_med` | 107 | 39.2% | +0.023R | +2.44R | 1.04 | 76 / +0.089R / +6.79R / 1.15 | 31 / -0.141R / -4.36R / 0.81 |
| 4H | `L3_all_762` | 107 | 39.2% | +0.023R | +2.44R | 1.04 | 76 / +0.089R / +6.79R / 1.15 | 31 / -0.141R / -4.36R / 0.81 |
| 1D | `L2_exact` | 250 | 39.6% | +0.092R | +23.12R | 1.14 | 151 / +0.057R / +8.55R / 1.08 | 99 / +0.147R / +14.56R / 1.23 |
| 1D | `L3_orig` | 65 | 44.6% | +0.243R | +15.81R | 1.40 | 43 / +0.108R / +4.63R / 1.16 | 22 / +0.508R / +11.18R / 2.02 |
| 1D | `L3_high` | 67 | 43.3% | +0.203R | +13.62R | 1.33 | 43 / +0.108R / +4.63R / 1.16 | 24 / +0.375R / +9.00R / 1.69 |
| 1D | `L3_high_med` | 106 | 37.7% | +0.028R | +2.96R | 1.04 | 72 / -0.057R / -4.12R / 0.92 | 34 / +0.208R / +7.08R / 1.34 |
| 1D | `L3_all_762` | 106 | 37.7% | +0.028R | +2.96R | 1.04 | 72 / -0.057R / -4.12R / 0.92 | 34 / +0.208R / +7.08R / 1.34 |

### 3.2 分策略拆解（`F1` 与 `F4`，全样本净期望 R & 笔数）

| TF | 版本 | `F1` (n / 期望R / 累计R / PF) | `F4` (n / 期望R / 累计R / PF) |
| :--- | :--- | :---: | :---: |
| 15m | `L3_orig` | 50 / +0.392R / +19.59R / 1.79 | 23 / +0.370R / +8.50R / 1.82 |
| 15m | `L3_high` | 50 / +0.392R / +19.59R / 1.79 | 25 / +0.253R / +6.31R / 1.50 |
| 15m | `L3_high_med` | 75 / +0.320R / +24.03R / 1.61 | 39 / +0.074R / +2.90R / 1.13 |
| 15m | `L3_all_762` | 75 / +0.320R / +24.03R / 1.61 | 39 / +0.074R / +2.90R / 1.13 |
| 1H | `L3_orig` | 50 / +0.299R / +14.94R / 1.57 | 22 / +0.179R / +3.94R / 1.32 |
| 1H | `L3_high` | 50 / +0.299R / +14.94R / 1.57 | 24 / +0.072R / +1.74R / 1.12 |
| 1H | `L3_high_med` | 76 / +0.233R / +17.70R / 1.41 | 38 / -0.011R / -0.41R / 0.98 |
| 1H | `L3_all_762` | 76 / +0.233R / +17.70R / 1.41 | 38 / -0.011R / -0.41R / 0.98 |
| 4H | `L3_orig` | 47 / +0.214R / +10.04R / 1.36 | 21 / +0.130R / +2.73R / 1.22 |
| 4H | `L3_high` | 47 / +0.214R / +10.04R / 1.36 | 23 / +0.024R / +0.54R / 1.04 |
| 4H | `L3_high_med` | 70 / +0.099R / +6.95R / 1.16 | 37 / -0.122R / -4.52R / 0.82 |
| 4H | `L3_all_762` | 70 / +0.099R / +6.95R / 1.16 | 37 / -0.122R / -4.52R / 0.82 |
| 1D | `L3_orig` | 45 / +0.302R / +13.61R / 1.52 | 20 / +0.110R / +2.20R / 1.17 |
| 1D | `L3_high` | 45 / +0.302R / +13.61R / 1.52 | 22 / +0.001R / +0.01R / 1.00 |
| 1D | `L3_high_med` | 67 / +0.142R / +9.50R / 1.22 | 39 / -0.168R / -6.54R / 0.78 |
| 1D | `L3_all_762` | 67 / +0.142R / +9.50R / 1.22 | 39 / -0.168R / -6.54R / 0.78 |

### 3.3 诚实评估：扩容是否保持高净期望与样本外稳健性？

- **15m**：`L3_orig` `+0.385R` (n=73, OOS `+0.597R`) → `L3_high` `+0.345R` (n=75, OOS `+0.450R`) → `L3_high_med` `+0.236R` (n=114, OOS `+0.178R`) → `L3_all_762` `+0.236R` (n=114, OOS `+0.178R`)
- **1H**：`L3_orig` `+0.262R` (n=72, OOS `+0.406R`) → `L3_high` `+0.225R` (n=74, OOS `+0.275R`) → `L3_high_med` `+0.152R` (n=114, OOS `+0.028R`) → `L3_all_762` `+0.152R` (n=114, OOS `+0.028R`)
- **4H**：`L3_orig` `+0.188R` (n=68, OOS `+0.221R`) → `L3_high` `+0.151R` (n=70, OOS `+0.107R`) → `L3_high_med` `+0.023R` (n=107, OOS `-0.141R`) → `L3_all_762` `+0.023R` (n=107, OOS `-0.141R`)
- **1D**：`L3_orig` `+0.243R` (n=65, OOS `+0.508R`) → `L3_high` `+0.203R` (n=67, OOS `+0.375R`) → `L3_high_med` `+0.028R` (n=106, OOS `+0.208R`) → `L3_all_762` `+0.028R` (n=106, OOS `+0.208R`)

**诚实结论**：
1. **扩容并未提升净期望，反而明显稀释了原版 `L3_orig`（独立非回顾 `F8` 偏向）的优势**：四周期上 `L3_high_med` 的净期望全线低于 `L3_orig`（15m: `+0.385R → +0.236R`；1H: `+0.262R → +0.152R`；4H: `+0.188R → +0.023R` 且 OOS 转负 `-0.141R`；1D: `+0.243R → +0.028R` 且 IS 转负 `-0.057R`）。
2. **核心原因**：`plan_consensus`（中置信度）由同视频交易计划方向多数投票得出，与被过滤的 F1/F4 计划本身存在同源循环，缺乏独立 `F8` 宏观框架的过滤力；而 `L3_all_762` 与 `L3_high_med` 完全一致，说明 7 条 `transcript_lexicon` 兜底视频本身未产出可触发的 F1/F4 A/B1/B2 计划。
3. **实操建议**：保留原版 `L3_orig`（或仅使用独立高置信度宏观判断）作为主过滤信号；若希望进一步扩充样本，应优先用 Grok 精补包跑完 `needs_llm_review=True` 的 **78 条**待审视频，或补充 `TB-001..TB-617` 缺失的独立 `F8`/宏观 `bias` 字段，而非用 `plan_consensus` 替代独立宏观过滤。

## 四、产出文件清单

- `reports/profile/run_clean_and_lightweight_macro.py`
- `reports/profile/2026-12-24_trade_plans_cleaned_v1.jsonl`
- `reports/profile/2026-12-24_video_macro_bias_762.jsonl`
- `reports/profile/2026-12-24_grok_missing_macro_prompt.md`
- `reports/profile/2026-12-24_clean_and_macro_enrichment_report.md`
