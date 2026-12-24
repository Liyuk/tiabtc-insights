# 《全量挖掘成果总图谱》

- **盘点日期**：2026-12-24
- **仓库**：`tiabtc-insights`
- **用途**：供其他下游项目做参考、特征提炼与再训练。证真、条件成立、证伪避坑、样本不足按同一标准标注。
- **只读声明**：本图谱权威副本位于 `reports/canonical/`。`dataset/`、`index/`、`market/`、`raw/` 原始语料未改动。旧草稿、中间表与研究脚本已归档，路径以本文件现存引用为准。
- **数字来源**：全部指标从 `reports/` 下实际存在的 Markdown / JSON / JSONL / CSV 读取核对。不同报告的成本口径与引擎不完全相同，引用时必须带来源路径。下游接入优先使用 `reports/canonical/` 稳定路径。

---

## 0. 顶部总览

### 0.1 语料规模

| 项目 | 数值 | 来源 |
|---|---:|---|
| 视频数 | 762（2024: 256，2025: 256，2026: 250） | `reports/profile/2026-12-24_corpus_3y_summary.json` |
| 时间窗（UTC） | 2024-01-02T06:11:10Z ～ 2026-12-22T22:44:01Z | 同上 |
| 时间窗（PT） | 2024-01-01 ～ 2026-12-22 | 同上 |
| 字幕总字数 | 1,768,826 | 同上 |
| 时长中位数 / 均值 | 404.0 s / 432.88 s | 同上 |
| 缺字幕 | 0 | 同上 |
| 原始计划 | 3,653 | `reports/profile/2026-12-24_corpus_3y_profile_and_audit.md` |
| 去重代表计划 | 3,557 | 同上 |
| 清洗后代表计划 `rep_clean` | 3,554 | `reports/profile/2026-12-24_clean_and_macro_enrichment_report.md` |
| `records.jsonl` 完整抽取 | 145（TB-618～TB-762） | `reports/profile/2026-12-24_corpus_3y_summary.json` |
| `records.jsonl` 仅元信息 | 617（TB-001～TB-617） | 同上 |
| 止损价披露 | 5 / 3,653 | `reports/profile/2026-12-24_corpus_3y_profile_and_audit.md` |
| 目标价披露 | 377 / 3,653 | 同上 |
| 去重后重复 `setup_id` | 52 | 同上 |
| 空 `frames` | 4 | 同上 |
| 方向/家族硬冲突 | 17 | 同上 |

去重家族计数（代表计划 3,557）：

| 家族 | 去重条数 |
|---|---:|
| F1（跌破收回做多） | 512 |
| F2（回踩支撑做多） | 373 |
| F3（站回关键位做多） | 104 |
| F4（阻力受阻做空） | 590 |
| F5（区间高抛低吸） | 18 |
| F6（跌破延续做空） | 292 |
| F7（出场/止盈管理） | 64 |
| F8（宏观偏向与不做过滤） | 1,340 |
| F9（突破顺势做多） | 230 |
| F10（扫低收回后的后续预期） | 34 |

清洗后 `family_clean` 计数（3,653 条清洗表）：F1（跌破收回做多）519、F2（回踩支撑做多）376、F3（站回关键位做多）106、F4（阻力受阻做空）607、F5（区间高抛低吸）20、F6（跌破延续做空）301、F7（出场/止盈管理）69、F8（宏观偏向与不做过滤）1,390、F9（突破顺势做多）231、F10（扫低收回后的后续预期）34。来源：对 `reports/canonical/trade_plans_cleaned.jsonl` 的行级核对。

### 0.2 研究覆盖时间窗与回测口径

- **语料窗**：TB-001～TB-762，2024-01-02～2026-12-22 UTC。
- **样本切分**：IS = 2024–2025；OOS = 2026。
- **行情**：Bybit BTCUSDT 永续 15m，重采样 15m / 1H / 4H / 1D；因果已收盘 K 线；同柱 SL 优先。
- **成本**：早期四周期回测为 VIP0 Maker 0.02% / Taker 0.055% + 滑点 0.03%；后续报告多数再加 0.01%/8h 资金费率（多付空收）。
- **阶梯**：L0 机械 72h；L1 择时安慰剂；L2 博主精确位；L3 独立 F8（宏观偏向与不做过滤）对齐。
- **脱离视频规则**：D4 多触碰+区间边缘+7D 偏向；D5；D6 四几何因子；D7=D5+D6；V1–V4 序列代理。
- **`L3_grok_enriched`**：清洗后 F1（跌破收回做多）+ F4（阻力受阻做空），叠加 `f8_plan` + `grok_patch`。

### 0.3 全家族终版定性一览：F1（跌破收回做多）、F2（回踩支撑做多）、F3（站回关键位做多）、F4（阻力受阻做空）、F5（区间高抛低吸）、F6（跌破延续做空）、F7（出场/止盈管理）、F8（宏观偏向与不做过滤）、F9（突破顺势做多）、F10（扫低收回后的后续预期）

| 家族 | 终版定性 | 关键证据（带来源） | 下游用法 |
|---|---|---|---|
| F1（跌破收回做多） | **条件成立**。博主精确位可独立正期望；纯机械扫位证伪。 | 早期四周期：15m +0.124R n=171；1H +0.133R n=168；4H +0.080R n=159；1D +0.214R n=159。安慰剂：完全不看视频的机械轨 10/10 负期望。来源 `reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md` | 保留博主/LLM 选位；禁止裸机械复制 |
| F2（回踩支撑做多） | **整体证伪**。Maker 优于 Taker，但净期望仍为负。 | 遗漏家族 15m Maker -0.071R n=118，IS -0.051 / OOS -0.124；叠加 F8（宏观偏向与不做过滤）后 15m -0.073R n=42。来源 `reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md` | 不作为独立策略 |
| F3（站回关键位做多） | **整体不成立 / IS-OOS 分裂**。 | 早期四周期 15m -0.234R、1H -0.135R、4H -0.166R、1D -0.078R。遗漏家族 15m fixed_2R -0.007R n=57，OOS -0.734R n=10；1H +0.048R n=59，OOS -0.482R n=11。来源同上两份报告 | 不作可执行优势 |
| F4（阻力受阻做空） | **条件成立**。无过滤多数周期负；F8（宏观偏向与不做过滤）过滤后转正。子类 `sweep_reject_prior_high` 证伪。 | 早期无过滤：15m -0.100R、1H -0.157R、1D -0.129R；4H 无过滤 +0.064R。`sweep_reject_prior_high` 15m -0.330R n=57。来源 `reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`、`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md` | 必须顺 F8（宏观偏向与不做过滤），并剔除单点扫前高空 |
| F5（区间高抛低吸） | **样本不足**。 | 去重 18 条，A/B 可执行 3 条。来源 `reports/_archive/distillation/tiabtc_3y_native_strategies_and_plans.md` | 只作语料标签，不作规则 |
| F6（跌破延续做空） | **整体证伪**；所谓“反指”高噪音、不稳健。 | 15m fixed_2R -0.282R n=117；1H -0.278R n=108。反指判定见遗漏家族报告结论。 | 禁止原方向与反手 |
| F7（出场/止盈管理） | **强势吞没早退证伪**；分批止盈在部分模式有效。 | 15m L3 强势吞没早退 Δ=-0.221R p=0.0080，触发率 78.4%。来源 `reports/experiments/2026-12-24_f7_f10_and_sar_mining.md` | 默认固定 2R 或 1R 平半+BE+2.5R |
| F8（宏观偏向与不做过滤） | **条件成立，核心过滤器**。独立 `f8_plan`/`grok_patch` 有效；同视频计划共识会稀释。 | L3_grok_enriched 15m +0.404R n=81，IS +0.359 / OOS +0.500。`plan_consensus` 扩容后 4H OOS -0.141R。来源 `reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`、`reports/profile/2026-12-24_clean_and_macro_enrichment_report.md` | 半自动/Agent 必须保留独立判向 |
| F9（突破顺势做多） | **整体证伪**；所谓“反指”高噪音、不稳健。 | 早期四周期 15m -0.319R、1H -0.241R、4H -0.092R、1D -0.384R。遗漏家族 15m fixed_2R -0.240R n=60。1H 叠加 F8（宏观偏向与不做过滤）后 +0.318R n=29，OOS +0.065R，只作局部口袋描述。 | 禁止原方向与反手 |
| F10（扫低收回后的后续预期） | **路径可描述，样本不足**。 | 14D n=32：一段到位 71.9%，两段完整兑现 62.5%；IS/OOS 各自 n<20。来源 `reports/experiments/2026-12-24_f7_f10_and_sar_mining.md` | 只作路径标签，不作外推规则 |

### 0.4 本次盘点收录规模

| 类别 | 数量 |
|---|---:|
| Markdown 挖掘报告 | 22 |
| 配套 JSON | 20 |
| JSONL | 4 |
| CSV | 3 |
| 本图谱 Tier 1 条目 | 9 |
| 本图谱 Tier 2 条目 | 20 |
| 本图谱 Tier 3 条目 | 28 |
| 本图谱 Tier 4 条目 | 22 |
| **条目合计** | **79** |

Markdown 报告清单：

1. `reports/_archive/profile/2026-12-22_tiabtc_relation_forge_report.md`（2 年 513 条基线，规模已被 3 年画像覆盖）
2. `reports/profile/2026-12-24_corpus_3y_profile_and_audit.md`
3. `reports/profile/2026-12-24_clean_and_macro_enrichment_report.md`
4. `reports/_archive/profile/2026-12-24_grok_missing_macro_prompt.md`
5. `reports/_archive/distillation/tiabtc_3y_native_strategies_and_plans.md`
6. `reports/_archive/distillation/2026-12-24_timing_level_distillation.md`
7. `reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`
8. `reports/distillation/2026-12-24_f8_mtf_semantics.md`
9. `reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`
10. `reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`
11. `reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`
12. `reports/backtests/2026-12-24_realism_oos_exit_backtest.md`
13. `reports/backtests/2026-12-24_final_01_distilled_strategy_backtest.md`
14. `reports/backtests/2026-12-24_final_02_follow_tiabtc_backtest.md`
15. `reports/_archive/experiments/2026-12-24_strategy_vs_human_attribution.md`
16. `reports/experiments/2026-12-24_final_03_human_alpha_attribution.md`
17. `reports/experiments/2026-12-24_deep_engine_alpha_mining.md`
18. `reports/experiments/2026-12-24_microstructure_mfe_mae.md`
19. `reports/experiments/2026-12-24_spot_perp_basis_and_volume_alpha.md`
20. `reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md`
21. `reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`
22. `reports/experiments/2026-12-24_f7_f10_and_sar_mining.md`

---

## 1. Tier 1：脱离视频独立成立（IS + OOS 双正）

入选标准：零视频信息，且 IS 与 OOS 净期望同时为正。多数条目 OOS n 偏小或 p 未过 0.05，因此标注为“可直接用于新策略研发 / 特征工程参考”，同时保留样本与显著性风险。D4 / D6 基线本身未达 IS+OOS 双正，不进入本层。

### T1-01 1H D4 + 现货-永续基差偏移 + 现货放量>1.0

- **所属模块**：experiments / 现货-永续基差与放量
- **核心结论**：在 1H D4 上，基差 7D 偏移方向对齐且现货相对成交量 >1.0 时，IS 与 OOS 均正，且 OOS 显著优于未通过组。
- **关键量化指标**：全量 n=39，净期望 +0.4183R，胜率 53.8%，PF 1.851；IS +0.2136R n=25；OOS +0.7838R n=14；pass vs fail p=0.0630；OOS p=0.0030。
- **局限/风险**：全样本 p=0.0630 未过 0.05；OOS n=14。同一过滤器叠到 L0 / D6 上经常转负，不能无方向保护地复用。
- **来源**：`reports/experiments/2026-12-24_spot_perp_basis_and_volume_alpha.md`；JSON `reports/experiments/2026-12-24_spot_perp_basis_alpha.json`

### T1-02 1H D4 + 三因子共振（基差偏移 + 放量 + 现货领涨/领跌）

- **所属模块**：experiments / 现货-永续基差与放量
- **核心结论**：1H D4 三因子同时对齐时，IS 与 OOS 均正。
- **关键量化指标**：全量 n=24，净期望 +0.5011R，胜率 58.3%，PF 2.154；IS +0.3007R n=13；OOS +0.7380R n=11；pass vs fail p=0.0775；OOS p=0.0090。
- **局限/风险**：IS n=13、OOS n=11，均低于 20。全样本 p=0.0775。
- **来源**：`reports/experiments/2026-12-24_spot_perp_basis_and_volume_alpha.md`；JSON `reports/experiments/2026-12-24_spot_perp_basis_alpha.json`

### T1-03 4H D4 + Maker 回踩中价 / 刺穿<=1.5% / 放量>=1.5x

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：4H D4 用 Maker 中价回踩 4 根，并限制刺穿深度与放量后，IS 与 OOS 均正，相对基线显著。
- **关键量化指标**：n=22，净期望 +0.9099R，胜率 68.2%，PF 3.934；IS +0.7666R n=17；OOS +1.3972R n=5；p_vs_base=0.0055；成交率 45.8%（信号 48）。
- **局限/风险**：OOS 仅 5 笔。成交率不足一半。适合作为执行层特征，不适合单独放大仓位。
- **来源**：`reports/experiments/2026-12-24_microstructure_mfe_mae.md`；JSON `reports/experiments/2026-12-24_microstructure_mfe_mae.json`

### T1-04 4H D4 + Maker 挂关键位 / 刺穿<=1.5% / 放量>=1.5x

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：4H D4 的 `combo_mkr4_p1.5_v1.5` 同样 IS/OOS 双正，样本量略大于中价回踩组合。
- **关键量化指标**：n=31，净期望 +0.4202R，胜率 51.6%，PF 1.847；IS +0.3760R n=23；OOS +0.5475R n=8；p_vs_base=0.1329。
- **局限/风险**：OOS n=8；相对基线 p 未过 0.05。
- **来源**：JSON `reports/experiments/2026-12-24_microstructure_mfe_mae.json`

### T1-05 4H D4 + Maker 中价回踩 4 根

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：不加刺穿/放量过滤时，4H D4 `maker_mid_4b` 仍保持 IS/OOS 双正。
- **关键量化指标**：n=52，净期望 +0.3432R，胜率 48.1%，PF 1.681；IS +0.3545R n=37；OOS +0.3154R n=15；p_vs_base=0.1539。
- **局限/风险**：OOS n=15；p 未过 0.05。D4 追价基线在后续资金费率口径下 OOS 为负，说明优势主要来自挂单执行，而不是 D4 几何本身。
- **来源**：JSON `reports/experiments/2026-12-24_microstructure_mfe_mae.json`；对照基线见 `reports/backtests/2026-12-24_final_01_distilled_strategy_backtest.md`

### T1-06 4H D4 + 7D 基差方向对齐

- **所属模块**：experiments / 现货-永续基差与放量
- **核心结论**：4H D4 仅叠加基差 7D 方向对齐后，IS 与 OOS 均正。
- **关键量化指标**：n=41，净期望 +0.3055R，胜率 53.7%，PF 1.635；IS +0.4258R n=27；OOS +0.0737R n=14；pass vs fail p=0.0690；OOS p=0.1419。
- **局限/风险**：OOS 期望接近零；OOS p 不显著。
- **来源**：JSON `reports/experiments/2026-12-24_spot_perp_basis_alpha.json`

### T1-07 15m D6 + Maker 中价回踩 4 根

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：15m D6 追价基线为负，改为 Maker 中价回踩后 IS 与 OOS 均转正。
- **关键量化指标**：n=154，净期望 +0.0669R，胜率 41.6%，PF 1.11；IS +0.0874R n=100；OOS +0.0290R n=54；p_vs_base=0.4873。
- **局限/风险**：全样本与 OOS 期望都很薄；p 不显著。适合作为执行特征，不适合单独当主策略。
- **来源**：`reports/experiments/2026-12-24_microstructure_mfe_mae.md`；JSON `reports/experiments/2026-12-24_microstructure_mfe_mae.json`

### T1-08 15m D6 + Maker 中价回踩 / 刺穿<=1.5% / 放量>=1.5x

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：15m D6 组合挂单过滤后 IS 与 OOS 均正。
- **关键量化指标**：n=122，净期望 +0.0918R，胜率 41.8%，PF 1.154；IS +0.1336R n=79；OOS +0.0150R n=43；p_vs_base=0.3803。
- **局限/风险**：OOS +0.015R 接近零；p 不显著。
- **来源**：`reports/experiments/2026-12-24_microstructure_mfe_mae.md`；JSON `reports/experiments/2026-12-24_microstructure_mfe_mae.json`

### T1-09 15m V4a_V1V2：区间压缩脱离 + Top-1 聚焦

- **所属模块**：experiments / 序列、确信度与脱离视频规则
- **核心结论**：15m 上唯一同时满足 IS/OOS 双正且组合盈利的序列规则是 V4a_V1V2。1H / 4H 同规则为负。
- **关键量化指标**：n=142，净期望 +0.046R，胜率 39.4%，PF 1.072；IS +0.058R n=95；OOS +0.023R n=47；组合 +9.00% / MaxDD 17.31% / Sharpe 0.35。空头腿 IS/OOS 双正（全量 +0.120R n=65）；多头腿全量 -0.017R n=77，OOS -0.086R n=24。
- **局限/风险**：期望很薄。多头腿 OOS 为负。V1 / V2 / V3 单独均未正期望。
- **来源**：`reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md`；JSON `reports/experiments/2026-12-24_sequence_conviction_mining.json`

---

## 2. Tier 2：条件成立（需人工/LLM 宏观判向或博主特征过滤）

本层依赖视频、F8（宏观偏向与不做过滤）或博主选位，适合半自动、Agent 提炼与 Prompt 蒸馏。

### T2-01 L3_grok_enriched

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：清洗后 F1（跌破收回做多）+ F4（阻力受阻做空），叠加独立 F8（宏观偏向与不做过滤）与 Grok 精补后，15m / 1H / 4H / 1D 全量与 IS/OOS 均为正。
- **关键量化指标**：15m +0.4044R n=81，IS +0.3592R n=55，OOS +0.4999R n=26，组合 +29.58% / DD 5.79% / Sharpe 1.08。1H +0.319R n=80，IS +0.288R，OOS +0.381R。4H +0.237R n=75。1D +0.207R n=73。
- **局限/风险**：依赖视频计划与宏观判向。另一引擎口径给出 15m +0.393R n=80，引用时必须带来源。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`；JSON `reports/distillation/2026-12-24_hybrid_playbook_results.json`。对照口径：`reports/experiments/2026-12-24_final_03_human_alpha_attribution.md`

### T2-02 L3_orig：独立非回顾 F8（宏观偏向与不做过滤）

- **所属模块**：experiments / 人机 Alpha 归因
- **核心结论**：只用原版独立 F8（宏观偏向与不做过滤）时，L3 已在四周期正期望；Grok 精补扩大覆盖，增量本身不显著，但相对 L0 的总增量在 15m / 1H 显著。
- **关键量化指标**：15m L3_orig +0.351R n=72，IS +0.284 / OOS +0.501；L3_grok_enriched +0.393R n=80。15m L3_grok − L0 = +0.453R，p=0.0030；1H +0.354R，p=0.0330。F8（宏观偏向与不做过滤）相对 L2 的增量 p 均不显著。
- **局限/风险**：F8（宏观偏向与不做过滤）贡献方向稳定，但相对 L2 的单独显著性不足。
- **来源**：`reports/experiments/2026-12-24_final_03_human_alpha_attribution.md`

### T2-03 TTL<=96h + 触发距离 1%–7%

- **所属模块**：experiments / 深挖隐性规则
- **核心结论**：在 15m / 1H L3_grok_enriched 上，挂单时效上限 96h 与黄金距离带叠加后，期望与组合指标同时改善。
- **关键量化指标**：15m n 80→43，净期望 +0.393R→+0.614R，胜率 51.2%→60.5%，PF 1.81→2.46；IS +0.496R n=31；OOS +0.918R n=12。1H n 79→42，+0.254R→+0.383R；IS +0.267R n=30；OOS +0.672R n=12。
- **局限/风险**：OOS n=12。单独 TTL 置换检验不显著（15m `<=96h vs >96h` p=0.2214）。不建议把 TTL 砍到 24h。
- **来源**：`reports/experiments/2026-12-24_deep_engine_alpha_mining.md`

### T2-04 模式 B：人工/LLM 判向 + D6 自动选位（锁定 1H）

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：丢掉博主具体价位后，仅保留宏观判向并由 D6 在 1H 扫描平行位，IS 与 OOS 双正。15m / 4H 转负。
- **关键量化指标**：1H ModeB_d6_fix2R +0.169R n=59，IS +0.161R n=40，OOS +0.188R n=19，组合 +9.8% / DD 5.3% / Sharpe 0.55。15m -0.039R n=65；4H -0.062R n=55。
- **局限/风险**：必须锁定 1H。OOS n=19。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`

### T2-05 模式 C：博主计划 + 剔除负期望子类 + 顺 F8（宏观偏向与不做过滤）

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：剔除 F4（阻力受阻做空）单点扫前高空与 `structure_tf ∈ {1W, 15m}` 后，15m 分批出场是综合稳健性最高的半自动路径。
- **关键量化指标**：15m ModeC_noD6_part +0.4462R n=67，胜率 70.15%，PF 2.523；IS +0.3623R n=45；OOS +0.6178R n=22；组合 +30.75% / DD 3.54% / Sharpe 1.52。1H ModeC_noD6_part +0.368R n=66，IS +0.291R，OOS +0.522R。
- **局限/风险**：仍依赖博主计划。年均约 22 笔。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`；JSON `reports/distillation/2026-12-24_hybrid_playbook_results.json`

### T2-06 模式 C + D6 四因子 A+ 层

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：在模式 C 上再叠加 D6 后，15m / 1H 期望显著抬升，但样本极小。
- **关键量化指标**：15m ModeC_D6_fix2R +1.104R n=16，IS +0.785R n=8，OOS +1.423R n=8。1H +0.927R n=16。
- **局限/风险**：3 年仅 16 笔，IS/OOS 各 8 笔。只适合作为高置信标记，不能替代主力层。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`

### T2-07 F8（宏观偏向与不做过滤）语义：range_no_trade

- **所属模块**：distillation / F8（宏观偏向与不做过滤）多周期语义
- **核心结论**：盘整区间与中段不做过滤在 15m / 1H 上相对无该标签样本有显著增益。
- **关键量化指标**：非回顾 F8（宏观偏向与不做过滤）计划 1,363 条中，`range_no_trade` 978 条（71.8%）。15m n=48，+0.717R，Δ+0.745R，p=0.04；1H n=47，+0.550R，Δ+0.745R，p=0.04。4H / 1D 的 Δ 未过 0.05。
- **局限/风险**：标签可多选。纯价格代理不能替代博主 F8（宏观偏向与不做过滤）。
- **来源**：`reports/distillation/2026-12-24_f8_mtf_semantics.md`

### T2-08 F8（宏观偏向与不做过滤）语义：liquidity_magnet

- **所属模块**：distillation / F8（宏观偏向与不做过滤）多周期语义
- **核心结论**：关键流动性目标/磁吸位标签对应的 L3 交易在四周期均为正期望，但相对无该标签的差值不显著。
- **关键量化指标**：语料 710 条（52.1%）。15m n=47，+0.553R，PF 2.34，Δ+0.214R p=0.57；1H n=46，+0.400R；4H n=44，+0.214R；1D n=40，+0.347R。
- **局限/风险**：正期望成立，增量显著性不足。适合作为 Prompt 语义，不适合单独硬过滤。
- **来源**：`reports/distillation/2026-12-24_f8_mtf_semantics.md`

### T2-09 F8（宏观偏向与不做过滤）语义：trend_structure

- **所属模块**：distillation / F8（宏观偏向与不做过滤）多周期语义
- **核心结论**：大周期趋势结构是最高频语义，对应交易正期望，但相对无该标签并不显著更好。
- **关键量化指标**：语料 1,032 条（75.7%）。15m n=62，+0.444R，Δ-0.344R p=0.55；1H n=61，+0.299R；4H n=57，+0.215R；1D n=55，+0.339R。
- **局限/风险**：几乎覆盖大多数计划，区分度弱。
- **来源**：`reports/distillation/2026-12-24_f8_mtf_semantics.md`

### T2-10 D6 四因子作为博主计划过滤器

- **所属模块**：distillation / 有效关键位
- **核心结论**：D6 四条件在博主已选计划上能切出显著增益；放到全市场无视频扫描时不能独立成立。
- **关键量化指标**：满足 D6 的计划 n=76，+0.416R，胜率 53.9%；不满足 n=211，+0.016R；Δ+0.4001R，p=0.032。
- **局限/风险**：过滤器 ≠ 无视频选位器。无视频 D6 基线 IS 为负。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T2-11 划线颜色富集与看盘动线

- **所属模块**：distillation / 划线风格与引擎规范
- **核心结论**：彩色水平线相对背景更常落在口播触发价上；灰色线更像网格噪声。看盘顺序是先大周期 F8（宏观偏向与不做过滤），再在 1H / 15m 找 F1（跌破收回做多）或 F4（阻力受阻做空）。
- **关键量化指标**：总水平线 143,512 条。Lift：yellow 2.71x，orange 2.50x，blue 1.42x，grey 0.66x。OCR 有效周期按钮 436 / 762。
- **局限/风险**：Lift 是富集描述，不是交易期望。跨视频持久度检验 p 不显著，见 T3-27。
- **来源**：`reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`

### T2-12 S/A 级结构位与多结构共振

- **所属模块**：distillation / 划线风格与引擎规范
- **核心结论**：缺口/FVG、测量目标、斐波那契 0.618/0.66、支撑阻力互换列为 S 级；单一前高前低、盘整边界、平行高低点、订单块列为 A 级。`fib` / `range_edge` / `equal_hl` 优于 `prior_hl`。
- **关键量化指标**：有效关键位报告：`fib` +0.747R，`range_edge` +0.524R，`equal_hl` +0.204R，`prior_hl` +0.019R。`structure_tf=1D` 15m +0.302R；`1W` -0.511R；`15m` -0.590R。
- **局限/风险**：部分 S 级格子 n 很小，例如斐波那契 15m n=13。
- **来源**：`reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`；`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T2-13 话术确信度作为 F4（阻力受阻做空）风控

- **所属模块**：experiments / 序列与确信度
- **核心结论**：逐字稿低确信时的 F4（阻力受阻做空）显著更差；该信号主要充当做空风控，而不是做多加分。
- **关键量化指标**：15m 高确信 +0.473R n=16 vs 低确信 -0.698R n=17，Δ+1.171R，p=0.0090；1H +0.471R vs -0.832R，p=0.0035。4H 同向但 p=0.1114。F1（跌破收回做多）在 4H 出现反转：高确信 -0.541R vs 低确信 +0.336R，p=0.0335。
- **局限/风险**：高低确信格子 n 均小于 20。计划原话命中高确信仅 15 条、低确信 2 条。
- **来源**：`reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md`

### T2-14 计划聚焦度

- **所属模块**：experiments / 序列与确信度
- **核心结论**：F4（阻力受阻做空）在 4H 上，单期聚焦 1–2 条优于散乱 ≥5 条；其他家族与周期多数不显著。
- **关键量化指标**：4H F4（阻力受阻做空）聚焦 +0.580R n=39 vs 散乱 -0.246R n=22，Δ+0.826R，p=0.0325。15m / 1H 同对比 p 分别为 0.1464 / 0.1434。
- **局限/风险**：OOS 分侧 n 常小于 20。不能写成全家族硬过滤。
- **来源**：`reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md`

### T2-15 F10（扫低收回后的后续预期）两段路径

- **所属模块**：experiments / F7（出场/止盈管理）、F10（扫低收回后的后续预期）与 SAR
- **核心结论**：扫低收回后先上测目标、再回落的两段路径在 14 日窗内有可描述兑现率。
- **关键量化指标**：非回顾 n=32；14D 一段到位 71.9%，二段回落 62.5%，两段完整兑现 62.5%。子变体 `sweep_then_test_then_down` n=8，完整兑现 37.5%。
- **局限/风险**：**样本不足**。IS/OOS 各自 n<20。14 日前高因果补全会抬高一段到位率。只能描述，不能外推。
- **来源**：`reports/experiments/2026-12-24_f7_f10_and_sar_mining.md`

### T2-16 F1（跌破收回做多）博主精确位

- **所属模块**：backtests / 四周期与安慰剂
- **核心结论**：F1（跌破收回做多）的正期望来自博主择时与选位，而不是“跌破前低收回”这一机械形态本身。
- **关键量化指标**：早期四周期独立信号 15m +0.124R n=171；1H +0.133R n=168；4H +0.080R n=159；1D +0.214R n=159。同日精确点位 15m +0.283R n=166；同日盲抓 72h 低点仅 +0.078R。
- **局限/风险**：早期回测未计资金费率。4H 同规则精确点位在安慰剂表中为 -0.016R n=147，周期敏感。
- **来源**：`reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`

### T2-17 口播价优于轴标签单点

- **所属模块**：distillation / 有效关键位
- **核心结论**：高信度结构区域更多由口播/框定给出；被精确轴标签盯死的单点更容易拥挤。
- **关键量化指标**：`price_source=spoken` +0.524R；`axis_label` -0.096R。`axis_near_trigger_05` 在 15m 亏损单上更高：0.421 vs 0.268，p=0.006。
- **局限/风险**：这是选位质量特征，不是独立策略。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T2-18 周一窗口仅作标签

- **所属模块**：experiments / 深挖隐性规则
- **核心结论**：周一发布的 L3 计划期望更高，但跳过周一会摧毁收益。
- **关键量化指标**：15m L3_grok_enriched 周一 n=23，胜率 69.6%，+0.879R；IS +1.120R n=15；OOS +0.427R n=8。Mon_vs_rest Δ+0.683R p=0.0595。
- **局限/风险**：p 未过 0.05；OOS n=8。只作高优先级标签。
- **来源**：`reports/experiments/2026-12-24_deep_engine_alpha_mining.md`

### T2-19 F4（阻力受阻做空）有效子类：缺口回抽 / 反弹再测 / 区间上沿扫高拒绝

- **所属模块**：distillation / 有效关键位
- **核心结论**：F4（阻力受阻做空）内部并不均匀；真正较好的是回抽缺口、反弹再测阻力、区间上沿扫高拒绝。
- **关键量化指标**：`pullback_to_gap_short` 15m +0.490R；`rebound_retest_resistance` 15m +0.418R；`sweep_reject_range_high` 1H +0.311R，4H +0.206R。
- **局限/风险**：子类样本需回源表核对 n；不能把整个 F4（阻力受阻做空）家族当成同质信号。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T2-20 F1（跌破收回做多）+ F4（阻力受阻做空）+ 同视频 F8（宏观偏向与不做过滤）真实性加固

- **所属模块**：backtests / 资金费率、IS/OOS、动态出场
- **核心结论**：加入资金费率后，同视频 F8（宏观偏向与不做过滤）过滤的 F1（跌破收回做多）+ F4（阻力受阻做空）在四周期组合口径仍为正，且 IS/OOS 双正。
- **关键量化指标**：含 0.01%/8h 后：15m +0.099R；1H +0.182R；4H +0.202R；1D +0.263R。组合口径 IS/OOS：15m +0.019R n=47 / +0.333R n=16；1H +0.093R n=44 / +0.427R n=16；4H +0.196R n=44 / +0.221R n=16；1D +0.274R n=37 / +0.238R n=16。
- **局限/风险**：OOS 各周期 n=16。这是同视频 F8（宏观偏向与不做过滤），后续独立偏向口径更干净。
- **来源**：`reports/backtests/2026-12-24_realism_oos_exit_backtest.md`

---

## 3. Tier 3：明确证伪 / 负期望避坑清单

下游项目必须避开这些坑。样本不足单独标明。

### T3-01 裸机械扫位 L0

- **所属模块**：backtests / 蒸馏策略与安慰剂
- **核心结论**：不看视频、按 72h 前高前低机械扫位，四周期扣费后为负。
- **关键量化指标**：资金费率口径：15m L0 -0.060R n=563，IS -0.127 / OOS +0.073；1H -0.100R n=535；4H -0.087R n=493，IS/OOS 双负。F1（跌破收回做多）安慰剂机械轨 10/10 负期望。
- **局限/风险**：15m / 1H 的 L0 在 2026 偶发转正，不能据此翻案。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`；`reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`

### T3-02 无方向保护下叠加现货放量确认

- **所属模块**：experiments / 现货-永续基差与放量
- **核心结论**：放量/基差过滤只有叠在已有方向结构（如 1H D4）上才可能成立；叠到 L0 或无保护轨道上经常更差。
- **关键量化指标**：1H L0 基差偏移+现货放量>1.0：n=105，-0.243R，p=0.0719。4H D6 同过滤：n=42，-0.642R，p=0.0070，IS -0.468 / OOS -0.925。
- **局限/风险**：不要把 T1-01 的过滤器无条件迁移。
- **来源**：`reports/experiments/2026-12-24_spot_perp_basis_and_volume_alpha.md`

### T3-03 F2（回踩支撑做多）整体

- **所属模块**：experiments / 遗漏家族
- **核心结论**：F2（回踩支撑做多）四周期 Maker 基线为负；叠加 F8（宏观偏向与不做过滤）后 15m 仍为负。
- **关键量化指标**：15m -0.071R n=118，IS -0.051 / OOS -0.124；1H -0.053R n=115；4H -0.019R n=109；1D -0.043R n=117。15m + F8（宏观偏向与不做过滤）long：-0.073R n=42。
- **局限/风险**：`support_hold_long` 15m +0.090R n=49 只是相对最好，未构成独立正期望家族。早期“原生周期匹配 F2（回踩支撑做多）+0.081R”主要由 2026 拉动，后续 Maker 口径未复现为稳定优势。
- **来源**：`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`

### T3-04 F3（站回关键位做多）整体

- **所属模块**：backtests + experiments
- **核心结论**：早期四周期全负；后续无过滤虽在部分周期全样本转正，但 OOS 全面转负。
- **关键量化指标**：早期 15m -0.234R n=60。遗漏家族 15m fixed_2R -0.007R n=57，OOS -0.734R n=10；1H +0.048R n=59，OOS -0.482R n=11；4H +0.198R n=57，OOS -0.520R n=10。
- **局限/风险**：OOS n 均小于 20，但方向一致为负，不能写成可执行优势。
- **来源**：`reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`；`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`

### T3-05 F6（跌破延续做空）整体

- **所属模块**：experiments / 遗漏家族
- **核心结论**：F6（跌破延续做空）15m / 1H 显著为负；4H 全样本微正但 OOS 转负。
- **关键量化指标**：15m -0.282R n=117，p=0.016；1H -0.278R n=108，p=0.0215；4H +0.031R n=94，OOS -0.104R n=65。
- **局限/风险**：叠加 F8（宏观偏向与不做过滤）后样本掉到约 20 附近，且 IS 仍负。
- **来源**：`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`

### T3-06 F9（突破顺势做多）整体

- **所属模块**：backtests + experiments
- **核心结论**：F9（突破顺势做多）多数周期为负。1H 叠加 F8（宏观偏向与不做过滤）后出现局部正期望口袋，但家族整体仍不能当主策略。
- **关键量化指标**：早期 15m -0.319R n=44；1H -0.241R n=44；1D -0.384R n=42。遗漏家族 15m -0.240R n=60；1H +0.001R n=53，OOS -0.578R n=14。1H + F8（宏观偏向与不做过滤）+0.318R n=29，OOS +0.065R。
- **局限/风险**：局部口袋样本小，且 15m 叠加 F8（宏观偏向与不做过滤）后仍为 -0.021R n=31。
- **来源**：`reports/_archive/backtests/tiabtc_3y_bybit_perp_4tf_backtest.md`；`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`

### T3-07 所谓“反指”

- **所属模块**：experiments / 遗漏家族
- **核心结论**：F6（跌破延续做空）/ F9（突破顺势做多）以及 72h 机械突破跌破的反手，均未同时满足稳健反指门槛。
- **关键量化指标**：15m F6（跌破延续做空）反手做多 +0.073R n=117，但 IS -0.231R；15m F9（突破顺势做多）反手做空 +0.069R n=60，IS -0.046R。报告判定为高噪音。
- **局限/风险**：全样本偶发转正不能写成反指策略。
- **来源**：`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.md`

### T3-08 F7（出场/止盈管理）强势吞没早退

- **所属模块**：experiments / F7（出场/止盈管理）、F10（扫低收回后的后续预期）与 SAR
- **核心结论**：15m 上按强势吞没提前离场显著伤害 L3 净期望。
- **关键量化指标**：15m L3 Δ=-0.221R，p=0.0080，触发率 78.4%；早退后净期望 -0.026R。1H Δ=-0.030R p=0.6067；4H Δ=+0.001R p=0.9630。
- **局限/风险**：1H 出现 IS 变差、OOS 变好的分裂，不能写成稳定规则。
- **来源**：`reports/experiments/2026-12-24_f7_f10_and_sar_mining.md`

### T3-09 止损反手 SAR

- **所属模块**：experiments / F7（出场/止盈管理）、F10（扫低收回后的后续预期）与 SAR
- **核心结论**：L3 失败后立刻反手，三周期反手腿期望均为负。
- **关键量化指标**：15m L3 对侧 2R 反手期望 -0.133R，组合增量 -0.065R，p=0.3208；1H 反手 -0.068R；4H 反手 -0.107R。
- **局限/风险**：脱离视频轨个别格子增量微正，但 p 均不显著。
- **来源**：`reports/experiments/2026-12-24_f7_f10_and_sar_mining.md`

### T3-10 早段机械时间止损

- **所属模块**：experiments / 微观结构与 MFE/MAE
- **核心结论**：12h/24h 且未达 0.3R 就离场的机械时间止损，多数情况下不优于原出场。
- **关键量化指标**：15m L3_grok_enriched `early_ts_12h_0.3R` 净期望 +0.280R，相对基线 -0.113R，p=0.5727；`early_ts_24h_0.3R` +0.281R，Δ-0.112R。15m F1（跌破收回做多）`early_ts_12h_0.3R` Δ-0.166R。
- **局限/风险**：个别 `early_ts_12h_0.0R` 格子全样本略升，但 p 不显著，且 OOS 不稳定。
- **来源**：`reports/experiments/2026-12-24_microstructure_mfe_mae.md`

### T3-11 跨日重复提及

- **所属模块**：experiments / 深挖隐性规则
- **核心结论**：7 日内同一结构位重复提及既不是蓄势加分，也不是稳定疲劳信号。
- **关键量化指标**：15m F1（跌破收回做多）+ F4（阻力受阻做空）`same_>=2_vs_1` p=0.6632；15m L3_grok_enriched p=0.2289。L3 的 2 次提及 15m 仅 +0.015R n=20。
- **局限/风险**：IS/OOS 符号会反转。
- **来源**：`reports/experiments/2026-12-24_deep_engine_alpha_mining.md`

### T3-12 发布前 72h 波动率压缩

- **所属模块**：experiments / 深挖隐性规则
- **核心结论**：72h 振幅过滤置换检验不显著，叠到 L3 后 IS 与 OOS 双降。
- **关键量化指标**：15m L3 `vol_72h>=4%` ΔIS -0.011R / ΔOOS -0.184R；`vol_72h_4-8%` ΔIS -0.073R / ΔOOS -0.232R。p 范围约 0.33～0.86。
- **局限/风险**：U 型噪声，不能当压缩突破过滤器。
- **来源**：`reports/experiments/2026-12-24_deep_engine_alpha_mining.md`

### T3-13 极端基差错位

- **所属模块**：experiments / 现货-永续基差与放量
- **核心结论**：强基差偏移（多头 <-2bps / 空头 >+2bps）叠到 L3 上为负。
- **关键量化指标**：15m L3 强基差偏移 n=25，-0.208R，Δ-0.588R，p=0.0595；IS -0.132R / OOS -1.087R n=2。1H n=19，-0.170R；4H n=21，-0.307R。
- **局限/风险**：OOS n 很小，但方向与温和基差对齐相反。
- **来源**：`reports/experiments/2026-12-24_spot_perp_basis_and_volume_alpha.md`

### T3-14 拥挤轴价签单点

- **所属模块**：distillation / 有效关键位
- **核心结论**：精确轴标签单点更容易出现在亏损交易附近。
- **关键量化指标**：15m `axis_near_trigger_05` 亏损单 0.421 vs 盈利单 0.268，p=0.006。`axis_label` -0.096R。
- **局限/风险**：这是拥挤特征，不是单独开仓信号。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T3-15 F4（阻力受阻做空）单点扫前高空

- **所属模块**：distillation / 有效关键位
- **核心结论**：`sweep_reject_prior_high` 在 15m / 1H 全面亏损，模式 C 已将其剔除。
- **关键量化指标**：15m -0.330R n=57；1H -0.318R n=57；4H -0.051R n=51；1D -0.034R n=57。
- **局限/风险**：不要与 `sweep_reject_range_high` 混为一谈。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T3-16 POC / VAH / VAL 单用

- **所属模块**：distillation / 划线风格与有效关键位
- **核心结论**：成交量分布位单独使用为负期望，引擎规范列为 C 级黑名单。
- **关键量化指标**：有效关键位 `poc_va` 15m -0.400R n=27。划线报告 POC/VAH/VAL：15m -0.221R n=27；1H -0.081R n=25。
- **局限/风险**：两份报告口径不同，数字不完全相同，但方向一致为负。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`；`reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`

### T3-17 颈线 / M顶W底 / 头肩 / 杯柄

- **所属模块**：distillation / 划线风格
- **核心结论**：形态颈线类结构为负期望，且样本很小。
- **关键量化指标**：15m -0.516R n=5；1H -0.517R n=5；4H -0.348R n=6；1D +0.414R n=6。
- **局限/风险**：**样本不足**，但 15m / 1H 方向为负，规范仍建议过滤。
- **来源**：`reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`

### T3-18 F8（宏观偏向与不做过滤）资金费率主观背离

- **所属模块**：distillation / F8（宏观偏向与不做过滤）多周期语义
- **核心结论**：`orderflow_funding_div` 对应交易期望弱，4H / 1D 为负，相对无该标签更差。
- **关键量化指标**：15m n=29，+0.125R，Δ-0.611R p=0.08；1H +0.049R；4H -0.176R n=27，Δ-0.711R p=0.06；1D -0.139R n=19。
- **局限/风险**：主观费率叙事不能替代价格结构过滤。
- **来源**：`reports/distillation/2026-12-24_f8_mtf_semantics.md`

### T3-19 F8（宏观偏向与不做过滤）情绪诱空叙事

- **所属模块**：distillation / F8（宏观偏向与不做过滤）多周期语义
- **核心结论**：`sentiment_trap` 在 1H / 4H 为负，4H 相对无该标签显著更差。
- **关键量化指标**：15m +0.360R n=27；1H -0.022R n=27；4H -0.276R n=27，Δ-0.882R p=0.02；1D +0.235R n=25。
- **局限/风险**：情绪故事不稳定，不能当独立过滤器。
- **来源**：`reports/distillation/2026-12-24_f8_mtf_semantics.md`

### T3-20 用同视频计划共识代替独立 F8（宏观偏向与不做过滤）

- **所属模块**：profile / 清洗与宏观扩充
- **核心结论**：`plan_consensus` 与被过滤计划同源，扩容后稀释原版 L3。
- **关键量化指标**：15m L3_orig +0.385R n=73 → L3_high_med +0.236R n=114。4H L3_orig +0.188R → L3_high_med +0.023R，OOS -0.141R n=31。
- **局限/风险**：轻量偏向 762 条中 `plan_consensus` 188 条，不能当独立宏观标签。
- **来源**：`reports/profile/2026-12-24_clean_and_macro_enrichment_report.md`

### T3-21 无视频 D4 / D5 / D6 / D7 基线

- **所属模块**：distillation + backtests
- **核心结论**：这些几何规则能解释一部分相对 L0 的改善，但没有一条在追价基线下同时做到 IS 与 OOS 双正。
- **关键量化指标**：资金费率口径 D4 15m -0.004R，IS +0.125 / OOS -0.313；D4 1H +0.025R，IS +0.113 / OOS -0.164。D6 15m -0.032R，IS -0.110 / OOS +0.112。D7 15m -0.149R。
- **局限/风险**：全样本接近零或微正，不能写成脱离视频主策略。有效变体见 Tier 1。
- **来源**：`reports/backtests/2026-12-24_final_01_distilled_strategy_backtest.md`；`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

### T3-22 模式 A 纯客观零视频

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：模式 A 样本骤降，15m 偶发正期望，1H / 4H 大多为负，IS/OOS 不稳。
- **关键量化指标**：15m ModeA_h4mid_fix2R +0.392R n=11，但 IS -0.075R n=6。1H -0.043R n=17。4H -0.121R n=14。
- **局限/风险**：n 普遍小于 20。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`

### T3-23 模式 B 用于 15m / 4H

- **所属模块**：distillation / 人机协同作战手册
- **核心结论**：模式 B 只在 1H 成立；15m / 4H 全量为负。
- **关键量化指标**：15m -0.039R n=65，IS -0.432R；4H -0.062R n=55，IS -0.159R。
- **局限/风险**：15m OOS +0.845R 不能掩盖 IS 深亏。
- **来源**：`reports/distillation/2026-12-24_final_04_human_guided_playbook_and_backtest.md`

### T3-24 跳过周一 / 周五

- **所属模块**：experiments / 深挖隐性规则
- **核心结论**：星期跳过规则摧毁收益或丢掉正期望样本。
- **关键量化指标**：`skip_Mon` 使 15m L3 组合收益从 +17.10% 降到 +4.19%。周五在 F1（跌破收回做多）+ F4（阻力受阻做空）上净期望 +0.247R n=57。
- **局限/风险**：周一只能当标签，见 T2-18。
- **来源**：`reports/experiments/2026-12-24_deep_engine_alpha_mining.md`

### T3-25 F5（区间高抛低吸）样本不足

- **所属模块**：distillation / 原生策略
- **核心结论**：F5（区间高抛低吸）去重仅 18 条，A/B 可执行 3 条，无法形成可回测家族。
- **关键量化指标**：去重 18；A/B 3；数值止损 0；数值目标 1。
- **局限/风险**：**样本不足**。
- **来源**：`reports/_archive/distillation/tiabtc_3y_native_strategies_and_plans.md`

### T3-26 F1（跌破收回做多）高确信反向

- **所属模块**：experiments / 序列与确信度
- **核心结论**：4H 上 F1（跌破收回做多）高确信反而更差，说明口头高确信不能直接当加分项。
- **关键量化指标**：4H F1（跌破收回做多）高确信 -0.541R n=25 vs 低确信 +0.336R n=16，p=0.0335。
- **局限/风险**：低确信 n=16。该结果与 F4（阻力受阻做空）风控方向相反。
- **来源**：`reports/experiments/2026-12-24_sequence_conviction_and_video_free_rules.md`

### T3-27 把划线持久度当成 Alpha

- **所属模块**：distillation / 划线风格
- **核心结论**：高持久度线相对单期线的期望差在四周期均不显著。规范中“仅采信 ≥3 期线”缺少交易期望支持。
- **关键量化指标**：≥3 期减 1 期：15m -0.067R p=0.9820；1H -0.282R p=0.6394；4H +0.030R p=0.8931；1D +0.090R p=0.9491。单期匹配样本仅 n=3。
- **局限/风险**：颜色 Lift 仍可作视觉特征；持久度不能当硬过滤。
- **来源**：`reports/distillation/2026-12-24_charting_style_and_level_engine_spec.md`

### T3-28 structure_tf = 1W / 15m

- **所属模块**：distillation / 有效关键位
- **核心结论**：结构周期落在 1W 或 15m 的计划为负期望，模式 C 已剔除。
- **关键量化指标**：15m 执行下，`structure_tf=1W` -0.511R；`structure_tf=15m` -0.590R；`structure_tf=1D` +0.302R。
- **局限/风险**：这是结构周期过滤，不是否定 15m 执行周期本身。
- **来源**：`reports/distillation/2026-12-24_valid_level_and_alpha_gap.md`

---

## 4. Tier 4：可直接用于下游模型再训练 / 提示词蒸馏的结构化数据资产

行数均经 `python3 -B` 对文件逐行核对，或直接读取 JSON `meta`。

### T4-01 `reports/canonical/trade_plans_cleaned.jsonl`

- **规模**：3,653 行
- **用途**：清洗后计划主表；含 `family_clean`、`rep_clean`、冲突修复标记。`rep_clean=3554`，`is_tp_only=30`。
- **已知瑕疵**：清洗后家族计数与原始去重计数不同；下游必须声明用的是原始表还是清洗表。

### T4-02 `reports/_archive/profile/2026-12-24_video_macro_bias_762.jsonl`

- **规模**：762 行
- **用途**：轻量宏观偏向初版。来源计数：`f8_plan` 494，`records_bias` 73，`plan_consensus` 188，`transcript_lexicon` 7；`needs_llm_review` 78。
- **已知瑕疵**：含 `plan_consensus`，不能直接当独立 F8（宏观偏向与不做过滤）。

### T4-03 `reports/canonical/video_macro_bias_762.jsonl`

- **规模**：762 行
- **用途**：终版宏观偏向。来源：`f8_plan` 494，`plan_consensus` 138，`grok_patch` 78，`records_bias` 52。置信度 high 546 / medium 216。方向：both 111，long 416，short 200，neutral 35。
- **已知瑕疵**：仍残留 138 条 `plan_consensus`；训练独立判向时应优先 `f8_plan` + `grok_patch`。

### T4-04 `reports/_archive/profile/grok_macro_bias_patch.jsonl`

- **规模**：78 行
- **用途**：补齐 `needs_llm_review=True` 的 78 条视频宏观偏向。
- **已知瑕疵**：覆盖面有限；与 `f8_plan` 合并后才构成 L3_grok_enriched 的偏向源。

### T4-05 `reports/_archive/profile/2026-12-24_grok_missing_macro_prompt.md`

- **规模**：提示词与 78 条待审队列说明
- **用途**：复现 Grok 宏观精补的 Prompt 蒸馏模板。
- **已知瑕疵**：这是流程资产，不是回测结果。

### T4-06 `reports/canonical/level_preferences_spec.json`

- **规模**：videos 762；ocr_frames 28,270；ocr_calib_frames 17,712；total_plans 3,653；f14_quant_candidates 522
- **用途**：结构位分层、黑名单、看盘顺序的机器可读规范。
- **已知瑕疵**：其中“高持久度线优先”与持久度检验 p 不显著并存，下游应拆开使用。

### T4-07 `reports/_archive/distillation/native_trade_plans_mapped.csv`

- **规模**：3,557 行
- **用途**：去重代表计划的原话、时间戳、截图路径映射。
- **已知瑕疵**：对应清洗前去重口径；4 条缺截图。

### T4-08 `reports/profile/2026-12-24_corpus_3y_summary.json`

- **规模**：3 年画像与审计汇总
- **用途**：语料规模、家族演化、records 完整/残缺切分、计划缺失字段。
- **已知瑕疵**：`trigger.level` 缺失 2,046（56.01%）；`his_exit.stop_price` 缺失 3,648（99.86%）。

### T4-09 `reports/_archive/profile/2026-12-22_corpus_summary.json` 与 `reports/_archive/profile/2026-12-22_corpus_video_metrics.json`

- **规模**：2 年 513 条基线
- **用途**：历史对照。
- **已知瑕疵**：已被 3 年 762 条画像覆盖，不能再当终版规模。

### T4-10 `reports/_archive/backtests/bybit_4tf_strategy_matrix.csv`

- **规模**：162 行
- **用途**：早期四周期策略矩阵。
- **已知瑕疵**：未含后续资金费率与 Grok 精补口径。

### T4-11 `reports/_archive/backtests/bybit_4tf_trades_detail.csv`

- **规模**：2,315 行
- **用途**：早期四周期逐笔明细。
- **已知瑕疵**：同上，成本口径早于后续报告。

### T4-12 `reports/_archive/backtests/bybit_4tf_summary.json` 与 `reports/_archive/backtests/f1_placebo_ablation_results.json`

- **规模**：早期四周期汇总 + F1（跌破收回做多）安慰剂
- **用途**：复现 F1（跌破收回做多）正期望与机械轨证伪。
- **已知瑕疵**：早期口径。

### T4-13 `reports/backtests/2026-12-24_realism_oos_results.json`

- **规模**：资金费率 / IS-OOS / 体制 / 出场扫描
- **用途**：真实性加固结果。
- **已知瑕疵**：F8（宏观偏向与不做过滤）仍为同视频口径。

### T4-14 `reports/backtests/2026-12-24_final_wrapup_results.json`

- **规模**：交付件 1/2/3 汇总
- **用途**：脱离视频蒸馏、跟随博主、人机归因的统一结果入口。
- **已知瑕疵**：与 hybrid 手册的 n / 期望因引擎与计划集合略有差异。

### T4-15 `reports/distillation/2026-12-24_hybrid_playbook_results.json`

- **规模**：L0 / L3_grok_enriched / Mode A/B/C 四周期
- **用途**：半自动作战手册的主结果表。`l3_grok_enriched_plans=161`；`mode_c_nod6_plans=124`；`mode_c_d6_plans=38`。
- **已知瑕疵**：Mode C D6 层 n=16，只可作标记。

### T4-16 `reports/distillation/2026-12-24_f8_mtf_semantics_results.json`

- **规模**：1,363 条非回顾 F8（宏观偏向与不做过滤）语义分析
- **用途**：Prompt 蒸馏与语义标签训练。
- **已知瑕疵**：多标签；部分语义增量不显著。

### T4-17 `reports/_archive/distillation/2026-12-24_distillation_rules_results.json`、`reports/distillation/2026-12-24_valid_level_and_d7_results.json`、`reports/_archive/distillation/native_distillation_stats.json`

- **规模**：择时选位蒸馏、有效关键位/D7、原生统计
- **用途**：特征工程与规则对照。
- **已知瑕疵**：D4/D6/D7 无视频基线未达 IS+OOS 双正。

### T4-18 `reports/experiments/2026-12-24_microstructure_mfe_mae.json`

- **规模**：博主轨 + 脱离视频 L0/D4/D6 的挂单、刺穿、放量、早退扫描
- **用途**：Tier 1 执行层特征的主数据源。
- **已知瑕疵**：对应 Markdown 在路径体检后结束，缺少独立结论章；数字以 JSON 为准。

### T4-19 `reports/experiments/2026-12-24_spot_perp_basis_alpha.json`

- **规模**：博主信号与 L0/D4/D6 的基差/放量过滤
- **用途**：Tier 1 基差共振与 Tier 3 无保护叠加的主数据源。
- **已知瑕疵**：同一过滤器在不同底仓上符号会反转。

### T4-20 `reports/experiments/2026-12-24_sequence_conviction_mining.json`

- **规模**：序列、确信度、聚焦度、V1–V4
- **用途**：话术风控与 15m V4a 特征。
- **已知瑕疵**：确信度高低组 n 常小于 20。

### T4-21 `reports/experiments/2026-12-24_deep_engine_alpha_mining.json`、`reports/experiments/2026-12-24_omitted_families_f2_f3_f6_f9.json`、`reports/experiments/2026-12-24_f7_f10_sar_mining.json`、`reports/_archive/experiments/2026-12-24_full_attribution_results.json`

- **规模**：TTL/距离/提及/星期/波动率；F2（回踩支撑做多）/F3（站回关键位做多）/F6（跌破延续做空）/F9（突破顺势做多）；F7（出场/止盈管理）/F10（扫低收回后的后续预期）/SAR；早期归因
- **用途**：条件规则与避坑清单的机器可读结果。
- **已知瑕疵**：F10（扫低收回后的后续预期）n=32；F5（区间高抛低吸）未形成独立回测表。

### T4-22 `dataset/records.jsonl`（只读引用，不在 reports/ 内）

- **规模**：762 行；完整抽取 145；仅元信息 617
- **用途**：完整视频级结构、偏向、路径回放。训练完整字段模型时只能用 TB-618～TB-762。
- **已知瑕疵**：617 条缺完整抽取。本盘点未改动该文件。

---

## 5. 下游项目接入建议速查表

### 5.1 如果你要做量化策略

**直接抄：**

- T1-01 / T1-02：1H D4 + 基差/放量共振，作为脱离视频候选，但先做样本外扩容。
- T1-03 / T1-04 / T1-05：4H D4 的 Maker 回踩执行层。
- T1-07 / T1-08：15m D6 的 Maker 回踩，只作薄期望执行特征。
- T1-09：15m V4a_V1V2，注意多头腿 OOS 为负。
- 若允许半自动：T2-05 模式 C 15m 分批出场；T2-04 模式 B 锁定 1H。

**必须避开：**

- T3-01 裸 L0；T3-02 无方向保护的放量确认；T3-03～T3-07 的 F2（回踩支撑做多）/ F3（站回关键位做多）/ F6（跌破延续做空）/ F9（突破顺势做多）与反指；T3-08 F7（出场/止盈管理）强势吞没早退；T3-09 SAR；T3-15 单点扫前高空；T3-16 / T3-17 POC 与颈线；T3-21 无视频 D4/D6 追价基线；T3-22 模式 A。

### 5.2 如果你要做 LLM 交易 Agent

**直接抄：**

- T2-01 / T2-02：独立 F8（宏观偏向与不做过滤）+ Grok 精补，禁止用同视频计划共识。
- T2-07 / T2-08：`range_no_trade` 与 `liquidity_magnet` 作为不做/目标语义。
- T2-05 / T2-06：模式 C 主力层 + D6 A+ 标记。
- T2-10：D6 四因子只作博主/LLM 已选位后的硬过滤。
- T2-13：低确信时限制 F4（阻力受阻做空）。
- T2-03：TTL<=96h 与距离 1%–7%。
- T4-03 / T4-04 / T4-05：终版偏向、Grok 补丁与提示词。

**必须避开：**

- T3-18 / T3-19：资金费率主观背离与情绪诱空叙事当主过滤；T3-20 计划共识冒充 F8（宏观偏向与不做过滤）；T3-11 / T3-12 重复提及与 72h 压缩；T3-24 跳过周一；T3-27 把持久度当 Alpha。

### 5.3 如果你要做模型微调与再训练

**直接抄：**

- T4-01 清洗计划主表；T4-03 终版宏观偏向；T4-04 Grok 补丁；T4-06 结构位规范；T4-07 原话映射；T4-16 F8（宏观偏向与不做过滤）语义结果。
- 标签体系必须同时保留 F1（跌破收回做多）、F2（回踩支撑做多）、F3（站回关键位做多）、F4（阻力受阻做空）、F5（区间高抛低吸）、F6（跌破延续做空）、F7（出场/止盈管理）、F8（宏观偏向与不做过滤）、F9（突破顺势做多）、F10（扫低收回后的后续预期），并把终版定性写入标签说明。

**必须避开 / 先清洗：**

- T4-02 初版偏向中的 `plan_consensus`；T4-09 2 年 513 条旧规模；T4-22 的 617 条残缺 records 若被误当成完整抽取；T3-25 F5（区间高抛低吸）与 T2-15 F10（扫低收回后的后续预期）样本不足，不宜做过采样后当主任务。

---

## 6. 口径冲突与阅读约定

1. L3_grok_enriched 15m 在手册中为 +0.404R n=81，在归因/深挖中为 +0.393R n=80。两者都来自真实报告，差异来自计划集合与引擎，引用时带来源。
2. 早期四周期回测未计资金费率；2026-12-24 之后的主结论默认含 0.01%/8h。
3. 清洗前后家族计数不同：去重代表计划用 3,557 口径，清洗表用 3,653 / `family_clean` 口径。
4. 2 年 513 条报告只作历史基线。
5. 凡 OOS n<20 或全样本 n<20，本图谱保留数字，但不把该条上升为可单独放大的规则。
