# 纯数据源接入指南

本仓库是面向下游项目、特征工程与模型再训练的**纯数据源与客观实证支撑仓库**，不含策略引擎代码。下游只需读取稳定路径上的原始语料与 `reports/canonical/` 权威纯数据，不必进入研究脚本或归档草稿。

字段字典见 [`docs/SCHEMA.md`](SCHEMA.md)。完整性校验：`python3 -B pipeline/scripts/verify_repo.py .`

## 1. 两层数据架构

### 第一层：原始语料层（只读）

| 路径 | 内容 |
|---|---|
| `index/video_manifest.csv` | 762 条视频编号、日期、raw 路径总映射 |
| `dataset/records.jsonl` | 762 条视频级记录 |
| `dataset/trade_plans.jsonl` | 3,653 条原始计划卡 |
| `raw/` | 元信息、逐字稿、关键帧、OCR |
| `market/bybit_BTCUSDT_perp_15m.csv` | Bybit BTCUSDT 永续 15m |
| `market/BTCUSDT_15m.csv` | Binance BTCUSDT 现货 15m |

编号规则：`chrono_id` 为 `TB-001`～`TB-762`，文件名前缀 `stem = {chrono_id}_{YYYY-MM-DD}_{video_id}`。

### 第二层：`reports/canonical/` 权威纯数据入口

路径无日期前缀，供下游固定引用。清单与哈希见 `reports/canonical/manifest.json`。

| 路径 | 内容 |
|---|---|
| `reports/canonical/trade_plans_cleaned.jsonl` | 清洗后计划主表，3,653 行 |
| `reports/canonical/video_macro_bias_762.jsonl` | 762 条终版宏观偏向 |
| `reports/canonical/level_preferences_spec.json` | 结构位分层与看盘顺序规范 |
| `reports/canonical/mining_catalog.json` | Tier 1–4 实证索引（机器可读） |
| `reports/canonical/mining_catalog.md` | Tier 1–4 实证图谱（可读） |
| `reports/canonical/manifest.json` | 10 个核心文件的路径、层、字节、行数、SHA-256 |

终版专题报告仍留在 `reports/profile/`、`reports/distillation/`、`reports/backtests/`、`reports/experiments/`。旧草稿在 `reports/_archive/`，研究脚本在 `pipeline/research_scripts/`。

家族标签每次引用都带中文含义：

- F1（跌破收回做多）
- F2（回踩支撑做多）
- F3（站回关键位做多）
- F4（阻力受阻做空）
- F5（区间高抛低吸）
- F6（跌破延续做空）
- F7（出场/止盈管理）
- F8（宏观偏向与不做过滤）
- F9（突破顺势做多）
- F10（扫低收回后的后续预期）

## 2. 即抄即用读取示例

在仓库根目录运行。

### 2.1 读取 manifest 与原始语料

```python
import csv, json, os

manifest = json.load(open("reports/canonical/manifest.json", encoding="utf-8"))
for item in manifest["files"]:
    assert os.path.exists(item["path"]), item["path"]
    print(item["layer"], item["path"], item["rows_or_count"], item["sha256"][:12])

videos = list(csv.DictReader(open("index/video_manifest.csv", encoding="utf-8")))
by_chrono = {m["chrono_id"]: m for m in videos}
m = by_chrono["TB-001"]
transcript = open(m["transcript_txt_path"], encoding="utf-8").read()
records = [json.loads(line) for line in open("dataset/records.jsonl", encoding="utf-8")]
raw_plans = [json.loads(line) for line in open("dataset/trade_plans.jsonl", encoding="utf-8")]
print(len(videos), len(records), len(raw_plans), m["stem"], len(transcript))
```

### 2.2 读取清洗计划表

```python
import json

plans = [json.loads(line) for line in open("reports/canonical/trade_plans_cleaned.jsonl", encoding="utf-8")]
rep = [p for p in plans if p.get("rep_clean")]
f1 = [p for p in rep if p.get("family_clean") == "F1_sweep_reclaim_long"]  # F1（跌破收回做多）
f4 = [p for p in rep if p.get("family_clean") == "F4_resistance_short"]     # F4（阻力受阻做空）
print(len(plans), len(rep), len(f1), len(f4))
print(plans[0]["plan_id"], plans[0]["family_clean"], plans[0]["frames"][:1])
```

### 2.3 读取 762 宏观偏向表

```python
import json

bias = [json.loads(line) for line in open("reports/canonical/video_macro_bias_762.jsonl", encoding="utf-8")]
independent = [r for r in bias if r.get("bias_source") in ("f8_plan", "grok_patch")]
print(len(bias), len(independent))
print(bias[0]["chrono_id"], bias[0]["macro_bias"], bias[0]["bias_source"], bias[0]["confidence"])
# 训练独立 F8（宏观偏向与不做过滤）时，优先 f8_plan + grok_patch，不要把 plan_consensus 当成独立宏观标签。
```

### 2.4 读取 Tier 1–4 实证索引

```python
import json

cat = json.load(open("reports/canonical/mining_catalog.json", encoding="utf-8"))
print(cat["title"], len(cat["tier1"]), len(cat["tier2"]), len(cat["tier3"]), len(cat["tier4"]))
for row in cat["tier1"]:
    print(row["id"], row["name"], row["sources"])
for row in cat["family_final_verdicts"]:
    print(row["family"], row["verdict"])
# family 字段已带中文含义，例如 F1（跌破收回做多）、F4（阻力受阻做空）、F8（宏观偏向与不做过滤）。
```

### 2.5 读取 Bybit / Binance 15m K 线

```python
import csv

def load_ohlcv(path):
    rows = list(csv.DictReader(open(path, encoding="utf-8")))
    return rows

bybit = load_ohlcv("market/bybit_BTCUSDT_perp_15m.csv")
binance = load_ohlcv("market/BTCUSDT_15m.csv")
print("bybit", len(bybit), bybit[0]["open_time_utc"], bybit[-1]["open_time_utc"])
print("binance", len(binance), binance[0]["open_time_utc"], binance[-1]["open_time_utc"])
```

## 3. 数据边界与已知瑕疵

1. **`dataset/records.jsonl` 抽取不完整**：762 条中仅 145 条（TB-618～TB-762）含完整点位/逻辑抽取；其余 617 条（TB-001～TB-617）只有元信息与发布时现价。完整分析内容以计划卡为准。
2. **止损几乎全部缺失**：3,653 条计划中仅 5 条披露数值止损，缺失率 99.86%。`his_exit.stop_price` 为空时，不得把假设止损字段当成博主原话。
3. **目标价稀疏**：数值目标价仅 377 / 3,653。
4. **触发价缺失**：`trigger.level` 缺失 2,046 条（56.01%）。
5. **清洗口径与原始口径不同**：原始去重代表计划 3,557；清洗表 `rep_clean=3554`。下游必须声明使用原始表还是清洗表。
6. **宏观偏向仍含计划共识**：终版 762 条中 `plan_consensus` 138 条。独立 F8（宏观偏向与不做过滤）训练应优先 `f8_plan` + `grok_patch`。
7. **样本量限制**：F5（区间高抛低吸）去重仅 18 条；F10（扫低收回后的后续预期）路径样本 n=32。多条 Tier 1 条目 OOS n<20，或全样本 p 未过 0.05，只能作特征参考，不能直接放大为可交易规则。
8. **家族终版定性必须一起带走**：F1（跌破收回做多）与 F4（阻力受阻做空）为条件成立；F2（回踩支撑做多）、F6（跌破延续做空）、F9（突破顺势做多）整体证伪；F3（站回关键位做多）IS/OOS 分裂；F7（出场/止盈管理）强势吞没早退证伪；F8（宏观偏向与不做过滤）是核心过滤器。完整证据路径见 `reports/canonical/mining_catalog.md`。
9. **行情口径**：主回测使用 Bybit 永续 15m；Binance 现货 15m 用于对照与基差。两份文件起点同为 `2023-12-23T00:00:00Z`，行数不同，不可按行号直接对齐。
10. **本仓库不提供策略引擎**：回测脚本与中间结果仅作证据归档。下游若要复现，应自行实现引擎，并以 `reports/canonical/` 与终版专题报告中的数字为对照。
