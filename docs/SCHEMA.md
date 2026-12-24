# 数据字典与文件格式说明

所有路径均为相对仓库根目录的路径。时间除特别注明外均为 UTC（ISO 8601，后缀 `Z`）。

## 命名约定

- `chrono_id`：`TB-001` ~ `TB-762`，按 `published_at_utc` 升序（`TB-001` = 2024-01-02 W6SKSWgvrXs，`TB-762` = 2026-12-22 MUuiZEQq_7k）。3 年统一归档时，原 2 年版本的旧编号整体 +249（旧 `TB-k` = 新 `TB-(k+249)`），video_id 不变。
- `stem`：`<chrono_id>_<YYYY-MM-DD>_<video_id>`，日期为 UTC 发布日，例如 `TB-001_2024-12-23_81lFazcicY4`。逐视频文件与关键帧目录均以此命名。
- `batch_id`：`B01`（pilot20）~ `B38`（batch38）；`B26` ~ `B38` 为 2024 年补齐批次。
- 原视频未说明的内容记为 `null` 或“未明确说明”，不做推断补全。

## index/video_manifest.csv / index/video_manifest.json

762 行，按 `published_at_utc` 严格升序。CSV 为 UTF-8（无 BOM），首行为表头；JSON 为对象数组，字段相同。

| 字段 | 说明 |
|---|---|
| chrono_id | 时间顺序编号 TB-001..TB-762 |
| seq_desc | 倒序序号，最新 1，最早 762 |
| source_order | 旧 summary.csv 的 order（0 = 最新；窗口内非 BTC 视频 adKF95DhOhQ 占 order 3） |
| batch_id | 处理批次 B01..B38 |
| video_id | YouTube 视频 ID |
| published_date_utc | UTC 发布日 YYYY-MM-DD |
| published_at_utc | 精确发布时间（UTC） |
| published_date_pt | 美西时间（America/Los_Angeles）发布日 |
| year | published_date_utc 的年份，即 raw 下的年份目录 |
| duration_sec | 时长（秒） |
| title / url | 标题 / 链接 |
| is_btc | 是否 BTC 分析视频（本表均为 true） |
| plan_count | 该视频在 trade_plans.jsonl 中的计划数 |
| keyframe_count | 该视频关键帧张数 |
| stem | 文件名前缀 |
| meta_path | `raw/meta/<year>/<stem>.json` |
| transcript_txt_path | `raw/transcripts/<year>/<stem>.txt` |
| transcript_json_path | `raw/transcripts_json/<year>/<stem>.json` |
| keyframes_dir | `raw/keyframes/<year>/<stem>` |
| ocr_json_path / ocr_txt_path | `raw/ocr/<year>/<stem>.json` / `.txt` |

## index/ 其他文件

- `batch_date_map.csv`：`batch_id, legacy_batch_name, video_count, chrono_id_range, chrono_ids, date_range_utc, seq_desc_range, plan_count`。`chrono_ids` 仅在编号不连续时列出（B02）。
- `skipped_videos.json`：3 年窗口内跳过的 6 条非 BTC 视频（video_id、title、日期、原因）：2024 补齐段 5 条 + 2 年窗口 1 条。
- `channel_index_2y.json`：频道 2 年视频列表原始抓取（channel / window / videos）。
- `channel_index_2024_extra.json`：2024 补齐段（2024-01-01 ~ 2024-12-22 UTC）频道视频列表原始抓取（254 条，其中 BTC 249 条、非 BTC 5 条）。
- `channel_summary_all.csv`：旧 `summary.csv`，频道全量列表（含窗口外视频）及抓取状态。
- `summary_legacy_rounds1-3.md`：旧 `summary.md`，早期进度记录。

## dataset/records.jsonl

762 行，每行一条视频，按 `published_at_utc` 升序。

新增顶层字段：`chrono_id`、`published_date_utc`、`published_date_pt`、`batch_id`。其余字段保持原样，仅 `meta.transcript_path` 改为新路径 `raw/transcripts_json/<year>/<stem>.json`。

| 字段 | 说明 |
|---|---|
| meta | video_id、title、url、published_at_utc、duration_sec、is_btc_analysis、skip_reason、字幕来源、transcript_path 等 |
| freshness_check | 发布时现货价 publish_spot_price（发布前最后一根已收完 15m K 线收盘价）、视频口播参考价及偏差 |
| analysis_methods | 使用的分析方法（完整抽取的记录才有） |
| market_structure | 盘面结构描述 |
| bias | 方向偏向 |
| conviction_overall | 整体确定性：明确方向 / 条件观望 / 模糊两头堵 |
| price_and_structure | timeframes、levels（support / resistance / prior_high_low / range_bounds / entry_zones / targets / invalidation）、external_indicators（资金费率、持仓量、成交量、情绪等） |
| structural_levels | 结构化关键价位列表（label、price、approx、type、timestamp_sec） |
| price_action | 价格行为描述列表 |
| logic_and_triggers | 规则列表：premise_state → trigger_if / trigger_type / trigger_level → expected_then（direction、target、invalidation）→ conviction，附 quote 与 timestamp_sec，以及 path_replay |
| other_assets_mentioned | 提到的其他资产 |
| market_outcome | publish_spot_price、data_end_utc、t1_24h / t3_72h / t7_168h（close、pct_change、mfe_high/mfe_pct、mae_low/mae_pct、complete_window）、path_replay、key_levels_touched |

注意：145 条记录含完整抽取（上述全部字段）；其余 617 条只有 `meta` 与 `freshness_check`（元信息记录），其分析内容见 `trade_plans.jsonl`。

## dataset/trade_plans.jsonl

3,653 行计划卡（去重 setup 3,557 个），按 `published_at_utc`、`video_id`、计划序号升序。

新增字段：`chrono_id`、`published_date_utc`、`batch_id`。路径字段已更新：
- `frames[]`：`raw/keyframes/<year>/<stem>/<秒>.jpg`
- `level_selection.frame`：同上（原来是 `<video_id>/<秒>.jpg`）

| 字段 | 说明 |
|---|---|
| plan_id | `<video_id>-P<n>`，全局唯一 |
| video_id / title / url / published_at_utc | 来源视频 |
| publish_spot | 发布时现货价 |
| batch | 旧批次名（pilot、batch2 …） |
| timeframe | 计划所依据周期 |
| setup_id | 同一结构的 setup 标识，用于去重 |
| playbook_type / playbook_family | 细分变体 / 家族（F1..F10，映射见 playbook_families.json） |
| direction | long / short / none 等 |
| premise | 前提状态 |
| level_selection | 选位依据：structure、structure_timeframe、price、zone、why_or_condition、price_source、frame |
| trigger | 触发条件：kind、level、zone、text |
| entry | 入场描述 |
| his_exit | 博主给出的 target_price / target_text、stop_price / stop_text |
| conviction | 明确方向 / 条件观望 / 模糊两头堵 |
| quote / quote_ts_sec | 关键原话与时间戳（秒） |
| frames | 相关关键帧路径 |
| market_after_publish | 发布后 T+1 / T+3 / T+7 走盘与触发位触及情况（只用发布之后的数据） |
| window_complete_7d / data_end_utc | 7 天窗口是否完整、行情数据截止时间 |
| outcome_his | 按博主自己给出的价位判定的结果 |
| outcome_assumed_tight_ASSUMED / outcome_assumed_wide_ASSUMED / outcome_assumed_ASSUMED | 假设止损口径的结果，字段名带 ASSUMED 表示非博主原话 |
| retrospective | 是否回顾已发生走势 |
| setup_representative / setup_repeat_count | 去重代表 / 重复次数 |
| outcome_his_bucket | outcome_his 的归类 |

## dataset/playbook_families.json

`families.<家族ID>` = {name, variants[]}，variants 为细分 `playbook_type`。F9 含 `breakout_continuation`、`breakout_hold_continuation`。

## dataset/playbook_stats.json

`videos`、`overall`、`by_family`、`by_playbook`、`variant_to_family`、`dedup_rule`、`assumed_tight_rule`、`assumed_wide_rule`。统计分 raw 与去重（dedup）两套。

## dataset/summary.csv

762 行，按时间升序：chrono_id、seq_desc、batch_id、video_id、发布日期、title、duration_sec、publish_spot_price、t1/t3/t7 收盘与涨跌幅、t7 MFE/MAE、bias、conviction_overall、n_structural_levels、n_rules、record_has_extraction、plan_count、keyframe_count、stem。仅元信息的记录，T+ 与抽取相关列为空。

## market/

| 文件 | 来源 | 列 |
|---|---|---|
| BTCUSDT_15m.csv | Binance 现货（data-api.binance.vision），2023-12-23 起，105,317 行，来源见 BTCUSDT_15m.source.json | open_time_ms, open_time_utc, open, high, low, close, volume, close_time_ms |
| BTCUSDT_1h.csv | Binance 现货，2023-12-23 起，26,330 行，来源见 BTCUSDT_1h.source.json | 同上 |
| bybit_BTCUSDT_perp_15m.csv | Bybit USDT 永续 BTCUSDT 15m，2023-12-23 ~ 2026-12-23（UTC），来源见 bybit_BTCUSDT_perp_15m.source.json | open_time_ms, open_time_utc, open, high, low, close, volume, turnover |

`open_time_ms` 为 K 线开盘时间的 Unix 毫秒。

## raw/

| 路径 | 内容 |
|---|---|
| raw/meta/<year>/<stem>.json | 视频元信息（video_id、title、published_at_utc、duration_sec、字幕语言、抓取来源等） |
| raw/transcripts/<year>/<stem>.txt | 带时间戳逐字稿，每行 `[分:秒\|秒] 文本` |
| raw/transcripts_json/<year>/<stem>.json | 逐字稿原始 JSON（transcript 分段、transcript_only_text 等） |
| raw/keyframes/<year>/<stem>/<秒>.jpg | 关键帧，文件名为视频内秒数 |
| raw/ocr/<year>/<stem>.json | 关键帧 OCR / 轴线校准结果（每帧 frame、calib、ticks、lines、axis_labels） |
| raw/ocr/<year>/<stem>.txt | 上述结果的文本版；其中 60 个（B02、B03 批次）由 JSON 按 scripts/ocr_txt.py 同样格式生成 |
| raw/channel_meta/ | 频道列表、RSS、发布时间抓取日志等 |

## pipeline/

- `scripts/`：采集、抽帧、OCR、结果计算与报表脚本（保留原样，内部仍写的是旧路径 `/workspace/tiabtc-dataset/` 与旧目录结构，重跑前需改路径）。`verify_repo.py` 为本仓库校验脚本（3 年版：762 条 / 3,653 计划）；`archive_3y_mac.py` 为 3 年统一归档与重新编号脚本；`reorganize_repo.py`、`write_docs.py` 为本次规整脚本。
- `annotations/`：各批次 `*_ids.json`、`batch*_plans/`、`batch*_plans.py`、`pilot20_plans_v2.py`、`sheets/`（contact sheets，命名 `<stem>_<n>.jpg`）等标注过程文件。
- `annotations_rounds1-3/`：早期文本标注。
- `legacy/`：mac_pull、pre_merge_backup_20261222、tiabtc_2y_raw.tar.gz 历史数据。
- `external_refs/`：外部参考资料（如有）。
