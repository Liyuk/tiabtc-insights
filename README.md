# tiabtc-insights — 公开数据清洗与结构化语料项目（3 年 BTC 行情分析视频，不含策略引擎）

[![GitHub Pages](https://img.shields.io/badge/GitHub%20Pages-Structured%20Corpus-2563eb?logo=github)](https://liyuk.github.io/tiabtc-insights/)
[![Window](https://img.shields.io/badge/Coverage-2024--01--02%20~%202026--12--22-0f766e)](#数据完备性与清洗修复汇总)
[![Dataset](https://img.shields.io/badge/Videos%20%2F%20Plans-762%20%2F%203%2C653-475569)](#数据完备性与清洗修复汇总)
[![Project](https://img.shields.io/badge/Public%20Data%20Cleaning-Structured%20Source-7c3aed)](#)
[![Disclaimer](https://img.shields.io/badge/Not%20A%20Strategy%20Engine-Not%20Financial%20Advice-b45309)](#使用与免责声明)

> **在线结构化数据浏览器（GitHub Pages）**：https://liyuk.github.io/tiabtc-insights/  
> 默认展示清洗后的交易计划点位与 3 年 `1D / 4H / 1H` BTC K 线；数据完备性与资产清单为第二页；实证挖掘记录退居附录。

本仓库是**公开数据清洗与结构化语料项目（3 年 BTC 行情分析视频，不含策略引擎）**。它把 YouTube 频道 [@tiabtc](https://www.youtube.com/@tiabtc/videos) 的每日 BTC 技术分析视频，整理为可供下游项目、特征工程与模型再训练直接读取的结构化语料。优先级为：数据完备性 > 交易计划可视化 > 实证挖掘参考。本仓库只提供清洗后的结构化数据，不包含可运行的策略引擎。

## 数据完备性与清洗修复汇总

下列数字均从仓库现有文件核对读取。

| 项目 | 核对结果 |
|---|---|
| 3 年覆盖 | 2024-01-02 ~ 2026-12-22，**762/762** 视频，覆盖率 **100%** |
| 清洗修复 | **3,653** 条原始计划 → **3,554** 条唯一去重代表；**52** 条去重冲突归零；**17** 条硬冲突归零；**30** 条纯止盈显式标出 |
| 宏观偏向 | **762/762（100%）**，含 **78** 条精补，`confidence=low` 为 **0** |
| 行情对齐 | Bybit 永续与 Binance 现货重叠窗口 **105,312** 根 15m，对齐率 **100.0%** |
| 已知边界 | `dataset/records.jsonl` 前 **617** 条仅元信息；原视频 **99.86%** 未报止损价、**89.68%** 未报目标价，缺失字段如实留空；公开仓排除 `raw/` 原始截图与逐字稿 |

- 年份分布：2024 年 256 条，2025 年 256 条，2026 年 250 条
- 窗口内跳过：6 条非 BTC 视频（见 `index/skipped_videos.json`）
- 关键帧：28,270 张（原始截图不在公开仓分发）

下游接入请先读 [`docs/DATA_SOURCE_GUIDE.md`](docs/DATA_SOURCE_GUIDE.md)。字段字典见 [`docs/SCHEMA.md`](docs/SCHEMA.md)。

## 两层目录速查

### 原始语料层

```
tiabtc-insights/
├── README.md
├── .gitignore
├── docs/
│   ├── SCHEMA.md                 数据字典与文件格式说明
│   └── DATA_SOURCE_GUIDE.md      下游纯数据接入指南
├── index/                        编号-日期-路径映射
│   ├── video_manifest.csv        762 条视频总映射表（按发布时间升序）
│   ├── video_manifest.json
│   ├── batch_date_map.csv
│   └── skipped_videos.json
├── dataset/                      结构化原始数据集
│   ├── records.jsonl             762 行，每条视频一行
│   ├── trade_plans.jsonl         3653 行计划卡
│   ├── summary.csv / .md
│   └── playbook*.json / .md
├── market/                       对齐用 K 线
│   ├── BTCUSDT_15m.csv           Binance 现货 15m
│   ├── BTCUSDT_1h.csv            Binance 现货 1h
│   └── bybit_BTCUSDT_perp_15m.csv  Bybit USDT 永续 15m
├── raw/                          原始材料，按 类型 → 年份 → 文件名
│   ├── meta/<year>/<stem>.json
│   ├── transcripts/<year>/<stem>.txt
│   ├── transcripts_json/<year>/<stem>.json
│   ├── keyframes/<year>/<stem>/<秒>.jpg
│   └── ocr/<year>/<stem>.json / .txt
└── pipeline/                     工程过程文件（与数据集分离）
    ├── scripts/verify_repo.py    仓库完整性校验
    ├── research_scripts/         已收纳的研究脚本（只归档，不作为下游入口）
    └── annotations/              批次标注与 contact sheets
```

### `reports/canonical/` 纯数据支撑入口

稳定路径、无日期前缀。下游项目固定从这里读取终版核心数据。

| 路径 | 用途 |
|---|---|
| `reports/canonical/manifest.json` | 10 个核心文件的路径、层、字节、行数、SHA-256 |
| `reports/canonical/trade_plans_cleaned.jsonl` | 清洗后计划主表 |
| `reports/canonical/video_macro_bias_762.jsonl` | 762 条终版宏观偏向 |
| `reports/canonical/level_preferences_spec.json` | 结构位分层与看盘顺序规范 |
| `reports/canonical/mining_catalog.json` | 数据资产与附录实证索引 |
| `reports/canonical/mining_catalog.md` | 数据资产与附录实证图谱 |

### `reports/` 终版精简专题报告

| 目录 | 用途 |
|---|---|
| `reports/profile/` | 3 年语料画像、清洗与宏观扩充终版 |
| `reports/distillation/` | 有效关键位、F8（宏观偏向与不做过滤）语义、划线规范、人机协同手册 |
| `reports/backtests/` | 终版蒸馏策略回测、跟随博主回测、真实性加固 |
| `reports/experiments/` | 遗漏家族、微观结构、基差放量、序列确信度、F7（出场/止盈管理）/F10（扫低收回后的后续预期）等终版实验 |
| `reports/_archive/` | 已被终版替代的旧草稿、早期 2 年版、中间表与 CSV（只归档，不删除） |

家族标签：F1（跌破收回做多）、F2（回踩支撑做多）、F3（站回关键位做多）、F4（阻力受阻做空）、F5（区间高抛低吸）、F6（跌破延续做空）、F7（出场/止盈管理）、F8（宏观偏向与不做过滤）、F9（突破顺势做多）、F10（扫低收回后的后续预期）。分类计数见下方词典；附录实证记录见 `reports/canonical/mining_catalog.md`。

### 家族客观分类词典：F1（跌破收回做多）、F2（回踩支撑做多）、F3（站回关键位做多）、F4（阻力受阻做空）、F5（区间高抛低吸）、F6（跌破延续做空）、F7（出场/止盈管理）、F8（宏观偏向与不做过滤）、F9（突破顺势做多）、F10（扫低收回后的后续预期）

| 家族 | 中文含义 | 原始条数 | 去重代表条数 | 占比 |
|---|---|---:|---:|---:|
| F1（跌破收回做多） | 跌破收回做多 | 519 | 508 | 14.21% |
| F2（回踩支撑做多） | 回踩支撑做多 | 376 | 371 | 10.29% |
| F3（站回关键位做多） | 站回关键位做多 | 106 | 102 | 2.90% |
| F4（阻力受阻做空） | 阻力受阻做空 | 607 | 580 | 16.62% |
| F5（区间高抛低吸） | 区间高抛低吸 | 20 | 19 | 0.55% |
| F6（跌破延续做空） | 跌破延续做空 | 301 | 291 | 8.24% |
| F7（出场/止盈管理） | 出场/止盈管理 | 69 | 69 | 1.89% |
| F8（宏观偏向与不做过滤） | 宏观偏向与不做过滤 | 1,390 | 1,350 | 38.05% |
| F9（突破顺势做多） | 突破顺势做多 | 231 | 230 | 6.32% |
| F10（扫低收回后的后续预期） | 扫低收回后的后续预期 | 34 | 34 | 0.93% |

上表只做分类统计。原始条数按清洗后 `family_clean` 计，合计 3,653；去重代表按 `rep_clean=True` 计，合计 3,554。

## 编号与命名规则

1. **时间顺序编号 `chrono_id`：`TB-001` ~ `TB-762`**，按 `published_at_utc` 升序。最早一条 2024-01-02 = `TB-001`（W6SKSWgvrXs），最新一条 2026-12-22 = `TB-762`（MUuiZEQq_7k）。
2. **文件名统一前缀 `stem = {chrono_id}_{YYYY-MM-DD}_{video_id}`**，日期取 UTC 发布日。例：`TB-001_2024-01-02_W6SKSWgvrXs`、`TB-762_2026-12-22_MUuiZEQq_7k`。所有逐视频文件和关键帧目录都用这个前缀，按文件名排序即按时间排序，也能直接看出编号、日期和 video_id 的对应关系。contact sheets 命名为 `<stem>_<n>.jpg`。
3. **`seq_desc`**：原始倒序抓取序号，最新 = 1，最早 = 762（= 763 − TB 编号）。`source_order` 是旧 `summary.csv` 的 `order` 列（0 = 最新）。
4. **批次 `batch_id`：`B01` ~ `B38`**。`B01` = 小样 pilot20，`B02` = batch2，…，`B25` = batch25；`B26` ~ `B38` 为 2024 年补齐批次（batch26..batch38，B38 = batch38 共 9 条）。批次按处理顺序从新到旧推进，所以编号越大越早；`B02` 含最新一条，与 `B01` 的时间段有交叠。
5. video_id 可能以 `-` 开头（如 `-kIJ_YiEPhk`），脚本处理时用 Python 路径操作，避免被当成命令行选项。

### 批次 → 编号 / 日期

| batch_id | 旧批次名 | 视频数 | chrono_id 范围 | 日期范围（UTC） | 计划数 |
|---|---|---|---|---|---|
| B01 | pilot20 | 20 | TB-742..TB-761 | 2026-11-25 ~ 2026-12-22 | 70 |
| B02 | batch2 | 40 | TB-703..TB-762 (不连续) | 2026-10-01 ~ 2026-12-22 | 150 |
| B03 | batch3 | 20 | TB-683..TB-702 | 2026-09-03 ~ 2026-09-30 | 103 |
| B04 | batch4 | 20 | TB-663..TB-682 | 2026-08-05 ~ 2026-09-02 | 76 |
| B05 | batch5 | 20 | TB-643..TB-662 | 2026-07-07 ~ 2026-08-04 | 73 |
| B06 | batch6 | 20 | TB-623..TB-642 | 2026-06-09 ~ 2026-07-06 | 91 |
| B07 | batch7 | 20 | TB-603..TB-622 | 2026-05-12 ~ 2026-06-08 | 94 |
| B08 | batch8 | 20 | TB-583..TB-602 | 2026-04-14 ~ 2026-05-11 | 121 |
| B09 | batch9 | 20 | TB-563..TB-582 | 2026-03-17 ~ 2026-04-13 | 91 |
| B10 | batch10 | 20 | TB-543..TB-562 | 2026-02-17 ~ 2026-03-16 | 87 |
| B11 | batch11 | 20 | TB-523..TB-542 | 2026-01-19 ~ 2026-02-13 | 103 |
| B12 | batch12 | 20 | TB-503..TB-522 | 2025-12-15 ~ 2026-01-16 | 105 |
| B13 | batch13 | 20 | TB-483..TB-502 | 2025-11-17 ~ 2025-12-12 | 114 |
| B14 | batch14 | 20 | TB-463..TB-482 | 2025-10-20 ~ 2025-11-14 | 173 |
| B15 | batch15 | 20 | TB-443..TB-462 | 2025-09-22 ~ 2025-10-17 | 70 |
| B16 | batch16 | 20 | TB-423..TB-442 | 2025-08-25 ~ 2025-09-19 | 92 |
| B17 | batch17 | 20 | TB-403..TB-422 | 2025-07-28 ~ 2025-08-22 | 96 |
| B18 | batch18 | 20 | TB-383..TB-402 | 2025-06-30 ~ 2025-07-25 | 92 |
| B19 | batch19 | 20 | TB-363..TB-382 | 2025-06-03 ~ 2025-06-27 | 90 |
| B20 | batch20 | 20 | TB-343..TB-362 | 2025-05-06 ~ 2025-06-02 | 92 |
| B21 | batch21 | 20 | TB-323..TB-342 | 2025-04-03 ~ 2025-05-03 | 93 |
| B22 | batch22 | 20 | TB-303..TB-322 | 2025-03-06 ~ 2025-04-02 | 89 |
| B23 | batch23 | 20 | TB-283..TB-302 | 2025-02-06 ~ 2025-03-05 | 73 |
| B24 | batch24 | 20 | TB-263..TB-282 | 2025-01-09 ~ 2025-02-05 | 75 |
| B25 | batch25 | 13 | TB-250..TB-262 | 2024-12-23 ~ 2025-01-08 | 89 |
| B26 | batch26 | 20 | TB-230..TB-249 | 2024-11-26 ~ 2024-12-20 | 117 |
| B27 | batch27 | 20 | TB-210..TB-229 | 2024-10-29 ~ 2024-11-25 | 85 |
| B28 | batch28 | 20 | TB-190..TB-209 | 2024-10-01 ~ 2024-10-28 | 90 |
| B29 | batch29 | 20 | TB-170..TB-189 | 2024-08-30 ~ 2024-09-27 | 90 |
| B30 | batch30 | 20 | TB-150..TB-169 | 2024-08-01 ~ 2024-08-29 | 78 |
| B31 | batch31 | 20 | TB-130..TB-149 | 2024-07-04 ~ 2024-07-31 | 85 |
| B32 | batch32 | 20 | TB-110..TB-129 | 2024-06-04 ~ 2024-07-03 | 93 |
| B33 | batch33 | 20 | TB-090..TB-109 | 2024-05-07 ~ 2024-06-03 | 115 |
| B34 | batch34 | 20 | TB-070..TB-089 | 2024-04-09 ~ 2024-05-06 | 99 |
| B35 | batch35 | 20 | TB-050..TB-069 | 2024-03-12 ~ 2024-04-08 | 116 |
| B36 | batch36 | 20 | TB-030..TB-049 | 2024-02-13 ~ 2024-03-11 | 79 |
| B37 | batch37 | 20 | TB-010..TB-029 | 2024-01-13 ~ 2024-02-09 | 124 |
| B38 | batch38 | 9 | TB-001..TB-009 | 2024-01-02 ~ 2024-01-12 | 80 |

## 3 年统一编号说明（2026-12-23 归档）

- 本仓库原为 2 年 513 条版本（2024-12-23 ~ 2026-12-22），编号 `TB-001` ~ `TB-513`。补齐 2024-01-02 ~ 2024-12-20 的 249 条 BTC 视频后，全部 762 条按 `published_at_utc` 升序重新编号为 `TB-001` ~ `TB-762`。
- 旧编号整体平移 **+249**：旧 `TB-k` = 新 `TB-(k+249)`（旧 `TB-001` 81lFazcicY4 → 新 `TB-250`；旧 `TB-513` MUuiZEQq_7k → 新 `TB-762`）。video_id 不变，跨版本对照请以 `video_id` 为准。
- 新增 249 条的关键帧由 Mac 本地 `~/tiabtc_pull/kf_2024/` 复制并逐文件 SHA-256 核对。

## 快速读取

```python
import json, csv, os

manifest = json.load(open("reports/canonical/manifest.json", encoding="utf-8"))
plans = [json.loads(l) for l in open("reports/canonical/trade_plans_cleaned.jsonl", encoding="utf-8")]
bias = [json.loads(l) for l in open("reports/canonical/video_macro_bias_762.jsonl", encoding="utf-8")]
catalog = json.load(open("reports/canonical/mining_catalog.json", encoding="utf-8"))

videos = list(csv.DictReader(open("index/video_manifest.csv", encoding="utf-8")))
by_chrono = {m["chrono_id"]: m for m in videos}
m = by_chrono["TB-001"]
transcript = open(m["transcript_txt_path"], encoding="utf-8").read()
print(len(plans), len(bias), len(catalog["tier1"]), m["stem"], len(transcript))
```

更多即抄即用示例见 `docs/DATA_SOURCE_GUIDE.md`。

校验：`python3 -B pipeline/scripts/verify_repo.py .`

## 附录：实证挖掘参考

实证挖掘结论退居第三顺位，仅作下游特征工程与避坑参考，**不构成策略推荐或投资建议**。GitHub Pages 第三页保留原 Tier 1（9 条）/ Tier 2（20 条）/ Tier 3（28 条）客观实证记录。机器可读索引见 `reports/canonical/mining_catalog.json`。

## 使用与免责声明

- **内容边界**：本公开仓库仅包含结构化衍生数据、公开行情 K 线与交互式可视化；原始视频截图、完整逐字稿与工程过程备份已通过 `.gitignore` 排除，不在本公开仓库内分发。
- **版权与引用**：原视频版权归 YouTube 频道 [@tiabtc](https://www.youtube.com/@tiabtc/videos) 所有，看板内视频链接均直接指向原公开视频及对应时间戳。
- **研究用途**：仓库全部内容仅用于量化研究、特征工程与模型训练参考，**不构成任何投资建议或实盘交易指令**。
