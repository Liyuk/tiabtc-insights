#!/usr/bin/env python3
"""Write README.md, .gitignore, dataset/summary.md for canonical tiabtc-insights layout."""
import os, sys, json, csv
from collections import Counter
ROOT = os.path.abspath(sys.argv[1])
P = lambda *p: os.path.join(ROOT, *p)
man = list(csv.DictReader(open(P('index', 'video_manifest.csv'))))
bm = list(csv.DictReader(open(P('index', 'batch_date_map.csv'))))
R = [json.loads(l) for l in open(P('dataset', 'records.jsonl'))]
PL = [json.loads(l) for l in open(P('dataset', 'trade_plans.jsonl'))]
skipped = json.load(open(P('index', 'skipped_videos.json')))
kf_total = sum(int(m['keyframe_count']) for m in man)
years = Counter(m['year'] for m in man)
setups = sum(1 for p in PL if p.get('setup_representative'))
extracted = sum(1 for r in R if 'logic_and_triggers' in r)

open(P('.gitignore'), 'w').write("__pycache__/\n*.pyc\n.DS_Store\n._*\n*.tmp\n*.tar\n*.tar.gz\n.venv*\n")

bm_rows = '\n'.join(f"| {b['batch_id']} | {b['legacy_batch_name']} | {b['video_count']} | {b['chrono_id_range']} | {b['date_range_utc']} | {b['plan_count']} |" for b in bm)

readme = f"""# tiabtc-insights — @tiabtc BTC 分析视频结构化语料库

把 YouTube 频道 [@tiabtc](https://www.youtube.com/@tiabtc/videos) 的每日 BTC 技术分析视频，拆解为价格点位、价格行为、分析逻辑（条件分支），并与发布后的真实 BTC K 线对齐，供 Gemini 策略蒸馏和量化回测使用。

- 覆盖：{man[0]['published_date_utc']} ~ {man[-1]['published_date_utc']}（UTC），BTC 分析视频 **{len(man)} 条**（{man[0]['chrono_id']} ~ {man[-1]['chrono_id']}）
- 交易计划卡：**{len(PL)} 个**（去重 setup {setups} 个）
- 关键帧：{kf_total} 张；年份分布：{', '.join(f'{y} 年 {n} 条' for y, n in sorted(years.items()))}
- 窗口内跳过：{skipped['count']} 条非 BTC 视频（见 @@index/skipped_videos.json@@）
- 视频级点位/逻辑抽取：{extracted} 条 records 含完整抽取；其余 {len(R)-extracted} 条 records 只含元信息与发布时现价，分析内容以 @@dataset/trade_plans.jsonl@@ 的计划卡为准

## 目录结构

§§§
tiabtc-insights/
├── README.md                  本文件
├── .gitignore
├── docs/
│   └── SCHEMA.md              数据字典与文件格式说明
├── index/                     编号-日期-路径映射
│   ├── video_manifest.csv     762 条视频总映射表（按发布时间升序）
│   ├── video_manifest.json    同上（JSON）
│   ├── batch_date_map.csv     批次 B01..B38 → 编号范围 / 日期范围 / 计划数
│   ├── skipped_videos.json    窗口内跳过的非 BTC 视频及原因
│   ├── channel_index_2y.json  频道 2 年视频列表（原始抓取）
│   ├── channel_index_2024_extra.json  2024 补齐段（2024-01-01 ~ 2024-12-22）频道视频列表（原始抓取）
│   ├── channel_summary_all.csv 频道全量列表（含窗口外视频，旧 summary.csv）
│   └── summary_legacy_rounds1-3.md  早期 Round 1–3 进度记录
├── dataset/                   结构化数据集（直接喂 Gemini / 量化）
│   ├── records.jsonl          762 行，每条视频一行，按时间升序
│   ├── trade_plans.jsonl      {len(PL)} 行计划卡，按时间升序
│   ├── summary.csv / .md      逐视频汇总索引（按时间升序）
│   ├── playbook.md            按家族整理的 playbook
│   ├── playbook_families.json 细分 playbook_type → 家族映射
│   ├── playbook_desc.json     变体说明
│   ├── playbook_stats.json/.md 家族 / 变体统计
│   └── trade_plans.md         计划卡可读版
├── market/                    对齐用 K 线
│   ├── BTCUSDT_15m.csv        Binance 现货 15m
│   ├── BTCUSDT_1h.csv         Binance 现货 1h
│   └── bybit_BTCUSDT_perp_15m.csv  Bybit USDT 永续 15m（3 年）
├── raw/                       原始材料，按 类型 → 年份 → 文件名
│   ├── meta/<year>/<stem>.json
│   ├── transcripts/<year>/<stem>.txt
│   ├── transcripts_json/<year>/<stem>.json
│   ├── keyframes/<year>/<stem>/<秒>.jpg
│   ├── ocr/<year>/<stem>.json / .txt
│   └── channel_meta/          频道列表、RSS、发布时间抓取等辅助文件
├── reports/                   后续分析报告
│   ├── profile/               语料画像 / 既有分析报告
│   ├── distillation/          Gemini 策略蒸馏报告、信号规则、结构选择 playbook
│   ├── backtests/             量化回测、止损止盈参数扫描、胜率/期望/回撤表与图
│   └── experiments/           临时的行情阶段 / 周期 / 事件研究
└── pipeline/                  工程过程文件（与数据集分离）
    ├── scripts/               采集、抽帧、OCR、计算、报表脚本
    ├── annotations/           各批次 ids、计划标注源文件、contact sheets
    ├── annotations_rounds1-3/ 早期文本标注
    ├── external_refs/         外部参考资料
    └── legacy/                历史拉取与合并前备份
§§§

## 编号与命名规则

1. **时间顺序编号 @@chrono_id@@：@@TB-001@@ ~ @@TB-762@@**，按 @@published_at_utc@@ 升序。最早一条 {man[0]['published_date_utc']} = @@TB-001@@（{man[0]['video_id']}），最新一条 {man[-1]['published_date_utc']} = @@TB-762@@（{man[-1]['video_id']}）。
2. **文件名统一前缀 @@stem = {{chrono_id}}_{{YYYY-MM-DD}}_{{video_id}}@@**，日期取 UTC 发布日。例：@@{man[0]['stem']}@@、@@{man[-1]['stem']}@@。所有逐视频文件和关键帧目录都用这个前缀，按文件名排序即按时间排序，也能直接看出编号、日期和 video_id 的对应关系。contact sheets 命名为 @@<stem>_<n>.jpg@@。
3. **@@seq_desc@@**：原始倒序抓取序号，最新 = 1，最早 = 762（= 763 − TB 编号）。@@source_order@@ 是旧 @@summary.csv@@ 的 @@order@@ 列（0 = 最新）。
4. **批次 @@batch_id@@：@@B01@@ ~ @@B38@@**。@@B01@@ = 小样 pilot20，@@B02@@ = batch2，…，@@B25@@ = batch25；@@B26@@ ~ @@B38@@ 为 2024 年补齐批次（batch26..batch38，B38 = batch38 共 9 条）。批次按处理顺序从新到旧推进，所以编号越大越早；@@B02@@ 含最新一条，与 @@B01@@ 的时间段有交叠。
5. video_id 可能以 @@-@@ 开头（如 @@-kIJ_YiEPhk@@），脚本处理时用 Python 路径操作，避免被当成命令行选项。

### 批次 → 编号 / 日期

| batch_id | 旧批次名 | 视频数 | chrono_id 范围 | 日期范围（UTC） | 计划数 |
|---|---|---|---|---|---|
{bm_rows}

## 3 年统一编号说明（2026-12-23 归档）

- 本仓库原为 2 年 513 条版本（2024-12-23 ~ 2026-12-22），编号 `TB-001` ~ `TB-513`。补齐 2024-01-02 ~ 2024-12-20 的 249 条 BTC 视频后，全部 762 条按 `published_at_utc` 升序重新编号为 `TB-001` ~ `TB-762`。
- 旧编号整体平移 **+249**：旧 `TB-k` = 新 `TB-(k+249)`（旧 `TB-001` 81lFazcicY4 → 新 `TB-250`；旧 `TB-513` MUuiZEQq_7k → 新 `TB-762`）。video_id 不变，跨版本对照请以 `video_id` 为准。
- 新增 249 条的关键帧由 Mac 本地 `~/tiabtc_pull/kf_2024/` 复制并逐文件 SHA-256 核对。

## reports/ 报告存放约定

| 目录 | 用途 |
|---|---|
| @@reports/profile/@@ | 语料画像与既有分析（如 @@2026-12-22_tiabtc_relation_forge_report.md@@） |
| @@reports/distillation/@@ | Gemini 策略蒸馏报告、信号规则、结构选择 playbook |
| @@reports/backtests/@@ | 量化回测报告、止损/止盈参数扫描、胜率 / 期望 / 回撤表与图表 |
| @@reports/experiments/@@ | 临时的行情阶段、周期、事件研究 |

命名：@@YYYY-MM-DD_<topic>.md@@ / @@.csv@@ / @@.json@@（日期为报告生成日），附图放同名子目录或同前缀文件。

## 快速读取

§§§python
import json, csv, os

# 编号-日期-路径映射
manifest = list(csv.DictReader(open("index/video_manifest.csv", encoding="utf-8")))
by_chrono = {{m["chrono_id"]: m for m in manifest}}
by_video = {{m["video_id"]: m for m in manifest}}

# 结构化记录与计划卡（已按时间升序）
records = [json.loads(l) for l in open("dataset/records.jsonl", encoding="utf-8")]
plans = [json.loads(l) for l in open("dataset/trade_plans.jsonl", encoding="utf-8")]

# 按编号取一条视频的逐字稿与关键帧
m = by_chrono["TB-001"]
transcript = open(m["transcript_txt_path"], encoding="utf-8").read()
frames = sorted(os.path.join(m["keyframes_dir"], f) for f in os.listdir(m["keyframes_dir"]))

# 某条视频的全部计划
tb1_plans = [p for p in plans if p["chrono_id"] == "TB-001"]
§§§

喂给 Gemini 时，可按 @@chrono_id@@ 把 @@records.jsonl@@ 的一行、对应 @@trade_plans.jsonl@@ 的计划、@@raw/transcripts/<year>/<stem>.txt@@ 逐字稿组合为一条样本；计划里的 @@frames@@ 字段直接给出关键帧相对路径。

校验：@@python3 pipeline/scripts/verify_repo.py .@@
"""
readme = readme.replace('§§§', '```').replace('@@', '`')
open(P('README.md'), 'w').write(readme)

L = ["# @tiabtc BTC 数据集汇总索引", "",
     f"- 视频：{len(man)} 条 BTC 分析视频，{man[0]['published_date_utc']} ~ {man[-1]['published_date_utc']}（UTC），按时间升序编号 {man[0]['chrono_id']} ~ {man[-1]['chrono_id']}。",
     f"- 计划卡：{len(PL)} 个；关键帧：{kf_total} 张。",
     "- 完整映射（含全部路径）见 `index/video_manifest.csv`；逐视频指标见 `dataset/summary.csv`。",
     f"- records 完整抽取点位/逻辑的视频：{extracted} 条；仅元信息的视频：{len(R)-extracted} 条（分析内容见 `dataset/trade_plans.jsonl`）。",
     f"- 跳过：{skipped['count']} 条（{', '.join(v['video_id'] + ' ' + v['title'] for v in skipped['videos'])}）。", "",
     "| chrono_id | 日期(UTC) | 批次 | video_id | 计划数 | 关键帧 | 标题 |", "|---|---|---|---|---|---|---|"]
for m in man:
    L.append(f"| {m['chrono_id']} | {m['published_date_utc']} | {m['batch_id']} | {m['video_id']} | {m['plan_count']} | {m['keyframe_count']} | {m['title'].replace('|', '/')} |")
open(P('dataset', 'summary.md'), 'w').write('\n'.join(L) + '\n')
print('README/.gitignore/summary.md written')
