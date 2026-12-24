# Playbook：@tiabtc 交易方法分类（762 条视频：pilot 20 + batch10 20 + batch11 20 + batch12 20 + batch13 20 + batch14 20 + batch15 20 + batch16 20 + batch17 20 + batch18 20 + batch19 20 + batch2 40 + batch20 20 + batch21 20 + batch22 20 + batch23 20 + batch24 20 + batch25 13 + batch26 20 + batch27 20 + batch28 20 + batch29 20 + batch3 20 + batch30 20 + batch31 20 + batch32 20 + batch33 20 + batch34 20 + batch35 20 + batch36 20 + batch37 20 + batch38 9 + batch4 20 + batch5 20 + batch6 20 + batch7 20 + batch8 20 + batch9 20，由数据归纳）

按家族（粗分类）组织，家族下保留细分变体；家族映射见 dataset/playbook_families.json。每个计划的明细见 trade_plans.md / trade_plans.jsonl，统计见 playbook_stats.md。

## 他怎么选位、怎么划区间（762 条视频，3653 个计划，按计划的选位描述做关键词计数）

| 选位类型 | 计划数 | 涉及视频数 |
|---|---|---|
| 区间/盘整区上下沿 | 489 | 324 |
| 前低/平行低点 | 944 | 527 |
| 前高/平行高点 | 871 | 482 |
| 缺口/空缺 | 446 | 307 |
| 成交量分布 POC/VAH/VAL | 294 | 166 |
| 斐波那契 0.618/0.66 | 270 | 195 |
| 提到“重合/叠加” | 10 | 10 |
| 趋势线/颈线/均线 | 218 | 144 |

- 价位来源：画面读取（画线/轴标签/K线极值） 1852, 未报价或无法量化 1524, 口播 277。他口播具体数字很少，绝大多数点位只画在图上，需要读截图。
- 计划所在周期：1D 1595, 1H 1172, 1W 246, 4H 251, 15m 81, 小级别 132, 5m 14, 1m 2, 1D/1H 17, 1D/4H 3, 期货1H 1, USDT.D 1, 现货盘口 8, 1W/1D 22, 1H/15m 7, 1H/4H 5, 盘口 5, 现货/合约 1, 15m/5m 2, 1D/小级别 1, 1H/盘口 18, 1D/现货盘口 1, 1H/1D 5, 15m/1H 5, 1D/盘口 11, 盘口/1H 3, 1D/1W 5, 1D/资金费率 1, 1H/期貨 1, 1D/合约 1, 1D/期貨 2, 1H/合约 1, 小级别/1H 3, 4H/1H 2, 4H/1D 1, 5m/15m 1, 1M 2, 日內 1, 短線 1, 4H/盘口 2, 小级别/盘口 4, 期货1D 4, 期货 2, 未明确说明 9, 资金费率 1；选位结构所属周期：1D 1644, 1H 1192, 1W 264, 4H 251, 15m 83, 1H/4H 1, 小级别 113, 5m 14, 1m 2, 期货1H 1, USDT.D 1, 现货盘口 9, 盘口 9, 现货/合约 1, 15m/5m 1, 1H/15m 3, 1H/1W 1, 15m/1H 3, 1D/4H 3, 1H/1D 7, 1D/1H 7, 1H/盘口 3, 1W/1D 4, 1D CME 1, 1D/小级别 3, 小级别/1H 1, 4H/1D 3, 1D/1W 2, 盘口/1H 1, 4H/1H 1, 5m/15m 1, 1M 2, 1D/盘口 5, 期货1D 3, 期货 2, 未明确说明 9, 资金费率 1, 1h(回顾截图) 1。
- 出场：3653 个计划里他给出止损价 5 个、给出目标价 377 个。

选位与区间的规律（归纳）：
1. 先用日线/周线判断是趋势还是盘整。盘整时用前期高低点或成交量分布（VAH / POC / VAL）划出上下沿；区间中间段他多次说不做。
2. 选位以“前期结构”为主：前低/平行低点、前高/平行高点、区间上下沿；其次是缺口和斐波那契 0.618/0.66；多个结构重合时更常被点名。
3. 下方看前低/平行低下方的止损：跌破后收回才考虑做多；上方看平行高点上方的止损：假突破跌回才考虑做空。突破后多次回踩被他解读为支撑被消耗。
4. 触发要等价格行为确认，不提前挂单；没站回关键位不抄底。
5. 出场常只说方向或目标一带，几乎从不给止损价，所以成败需要另用 ASSUMED 规则（紧/宽两种止损）评估，且与他本人价位分开。

## F1_sweep_reclaim_long — 跌破收回做多（扫掉前低/平行低下方止损后收回）

- 样本：计划 522 个，去重后 512 个；周期 1D 156, 1H 246, 1W 18, 4H 40, 15m 15, 小级别 26, 15m/5m 2, 1D/1H 2, 1H/15m 3, 1H/期貨 1, 1D/合约 1, 1H/合约 1, 1H/盘口 2, 小级别/1H 1, 1D/1W 2, 日內 1, 1m 1, 5m 3, 未明确说明 1
- 按他本人：raw target_first 3, triggered_target_given_not_reached 7, triggered_no_exit_given 135, not_triggered 78, not_triggered_window_incomplete 4, unquantifiable 232, stale_already_past_level_at_publish 1, retrospective 45, triggered_direction_unclear 17；去重 target_first 3, triggered_target_given_not_reached 6, triggered_no_exit_given 132, not_triggered 74, not_triggered_window_incomplete 3, unquantifiable 231, stale_already_past_level_at_publish 1, retrospective 45, triggered_direction_unclear 17
- ASSUMED tight：raw n 148, target_first 43, stop_first 90, neither 15；去重 n 144, target_first 43, stop_first 86, neither 15
- ASSUMED wide：raw n 148, target_first 10, stop_first 15, neither 10, unquantifiable_wide_no_next_structure 113；去重 n 144, target_first 10, stop_first 13, neither 10, unquantifiable_wide_no_next_structure 111
- 变体：sweep_reclaim_prior_low, sweep_reclaim_parallel_lows, final_shakeout_reclaim, sweep_then_poc_return, sweep_reclaim_range_low

### sweep_reclaim_prior_low — 前低下方扫损后收回做多

- 前提：下跌或盘整中，价格接近一个明确的前期低点；他常说前低下方聚集多头止损。
- 选位：选最近一次明显下跌的低点或前期低点一带（日线前低、区间下沿）；该低点与 VAL 重合时更常被点名。日线/周线用于底部判断，1H 用于短线。
- 触发：价格跌破该前低（扫掉下方止损），然后收回前低之上。
- 入场：收回之后；他不给具体入场价。
- 出场：多数未说明；少数提到上方流动性或区间另一侧。
- 失效：未明确说明止损价。
- 样本：计划 345 个，去重后 341 个；周期 1D 99, 1H 160, 1W 16, 15m 11, 小级别 21, 4H 22, 15m/5m 2, 1D/1H 1, 1H/期貨 1, 1D/合约 1, 1H/合约 1, 1H/盘口 2, 1D/1W 2, 日內 1, 1m 1, 5m 2, 1H/15m 2
- 按他本人：raw target_first 2, triggered_target_given_not_reached 5, triggered_no_exit_given 82, not_triggered 38, not_triggered_window_incomplete 4, unquantifiable 172, retrospective 31, triggered_direction_unclear 11；去重 target_first 2, triggered_target_given_not_reached 4, triggered_no_exit_given 81, not_triggered 38, not_triggered_window_incomplete 3, unquantifiable 171, retrospective 31, triggered_direction_unclear 11
- ASSUMED tight：raw n 92, target_first 24, stop_first 64, neither 4；去重 n 90, target_first 24, stop_first 62, neither 4
- ASSUMED wide：raw n 92, target_first 8, stop_first 9, neither 7, unquantifiable_wide_no_next_structure 68；去重 n 90, target_first 8, stop_first 8, neither 7, unquantifiable_wide_no_next_structure 67
- 例子：
  - BvTXZoX9uXk-P1（1D，setup S_BVTX_42000_SWEEP）：次级盘整下沿 42,000 左右 = 前面这一带低点（绿色水平线，像素估计 ~42,440）；触发：先把下面跌破，把 42,000 左右一带跌破收回来，甚至跌到更低位置后跌破收回；结果（他本人）not_triggered_window_incomplete；截图 raw/tiabtc/keyframes/BvTXZoX9uXk/261.jpg, raw/tiabtc/keyframes/BvTXZoX9uXk/405.jpg
  - BvTXZoX9uXk-P3（1D，setup S_BVTX_42000_SWEEP）：前面这一带低点（绿色水平线 ~42,440），或更低的低点（大盘整区下边缘 40,769.5）；触发：跌破前面这一带低点，或者甚至跌破更低的低点，然后收回来；结果（他本人）not_triggered_window_incomplete；截图 raw/tiabtc/keyframes/BvTXZoX9uXk/405.jpg
  - APmstmbjdU4-P1（1H，setup S_RANGE_VAL_44100_SWEEP）：盘整区 VAL（蓝色下沿 ~44,114）及前低；触发：再往下跌测试 VAL，在这边跌破前低然后再收回来；结果（他本人）not_triggered_window_incomplete；截图 raw/tiabtc/keyframes/APmstmbjdU4/130.jpg, raw/tiabtc/keyframes/APmstmbjdU4/214.jpg
  - APmstmbjdU4-P3（1W，setup S_APM_WEEKLY_PROBE）：下方（未指定具体前低）；触发：往下探一下没有再往下走、反而收回来；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/APmstmbjdU4/21.jpg, raw/tiabtc/keyframes/APmstmbjdU4/85.jpg
  - LI1-HBPYmnU-P3（1D，setup S_LI1_BOTTOM_SWEEP）：底部（日线低点下方绿色标记，像素估计 ~40,370）；触发：先把下面跌破收回；结果（他本人）not_triggered_window_incomplete；截图 raw/tiabtc/keyframes/LI1-HBPYmnU/40.jpg, raw/tiabtc/keyframes/LI1-HBPYmnU/51.jpg
  - 8U9E35ECy2I-P3（1H，setup S_VAL_LOW_45500）：前低 / VAL（蓝色下沿 ~45,616）；触发：盘整后往下，跌到前低的下面，跌破之后再收回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/8U9E35ECy2I/316.jpg
  - ……其余 339 个见 trade_plans.md

### sweep_reclaim_parallel_lows — 平行低点跌破收回做多

- 前提：急跌后出现两个相近的低点（平行低点），行情偏弱，预期会再来测试。
- 选位：选急跌后第一个小回踩低点与另一个低点连成的水平线（图上约 57,35x–57,75x）。
- 触发：跌破平行低点后再收回。
- 入场：收回后“可以尝试做多”。
- 出场：未明确说明。
- 失效：只碰一下、没有收回迹象，则不做多，耐心等更低。
- 样本：计划 101 个，去重后 97 个；周期 4H 13, 1H 54, 1D 24, 15m 3, 小级别 3, 1H/15m 1, 小级别/1H 1, 5m 1, 未明确说明 1
- 按他本人：raw target_first 1, triggered_no_exit_given 34, not_triggered 26, unquantifiable 29, stale_already_past_level_at_publish 1, retrospective 5, triggered_direction_unclear 5；去重 target_first 1, triggered_no_exit_given 32, not_triggered 24, unquantifiable 29, stale_already_past_level_at_publish 1, retrospective 5, triggered_direction_unclear 5
- ASSUMED tight：raw n 35, target_first 14, stop_first 16, neither 5；去重 n 33, target_first 14, stop_first 14, neither 5
- ASSUMED wide：raw n 35, target_first 2, stop_first 4, unquantifiable_wide_no_next_structure 29；去重 n 33, target_first 2, stop_first 3, unquantifiable_wide_no_next_structure 28
- 例子：
  - lREP22mf4nQ-P3（4H，setup S_PARALLEL_57350）：前面这一带的平行低点（轴标签 57,352.5）；触发：来到平行低点，跌破后迅速收回（未出现）；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/lREP22mf4nQ/38.jpg, raw/tiabtc/keyframes/lREP22mf4nQ/64.jpg
  - VB0oLGn7cTo-P3（1H，setup S_PARALLEL_57350）：平行低点：急跌后第一个小回踩的低点与另一个低点构成（橙色线，轴标签 57,352.5）；触发：来到平行低点，把前面平行低点跌破再收回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/VB0oLGn7cTo/283.jpg, raw/tiabtc/keyframes/VB0oLGn7cTo/257.jpg
  - 7jeesXFnqcA-P3（1H，setup S_PARALLEL_57350）：前面这一带低点 / 平行低点（橙色水平线，轴标签 57,755.8）；触发：跌到前面这一带低点，把前面平行低点跌破后收回；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/7jeesXFnqcA/219.jpg, raw/tiabtc/keyframes/7jeesXFnqcA/366.jpg
  - 5eRw7dzcrFg-P2（1H，setup S_PARALLEL_57350）：下方这一带的平行低点（蓝色水平线，口播 57,360 附近）；触发：测试下方平行低点，跌破之后又收回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/5eRw7dzcrFg/302.jpg, raw/tiabtc/keyframes/5eRw7dzcrFg/398.jpg
  - ZIsmFmfH3b0-P1（4H，setup S_ZISM_4H_LOW_SWEEP）：4H 一带低点：蓝色水平线（像素估计 ~58,720）；触发：4H 做出一些低点（平行底/三重底），让很多人在下面设止损，然后跌破收回；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/ZIsmFmfH3b0/158.jpg, raw/tiabtc/keyframes/ZIsmFmfH3b0/195.jpg
  - hN5RlYW53nE-P1（1H，setup S_HN5_1H_LOW_64890）：前面这一带的低点（平行低点）：1H 水平线（像素估计 ~63,678）；触发：在这边盘整一段时间，然后出现跌破了收回，盘口出现看涨背离；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/hN5RlYW53nE/311.jpg, raw/tiabtc/keyframes/hN5RlYW53nE/317.jpg
  - ……其余 95 个见 trade_plans.md

### final_shakeout_reclaim — 终极震仓后收回做多

- 前提：长期盘整吸筹。
- 选位：盘整底部下方（口播“三字头”，模糊）。
- 触发：跌破底部后在极度利空中慢慢收回。
- 入场：收回后果断做多。
- 出场：未明确说明。
- 失效：跌破后继续跌。
- 样本：计划 6 个，去重后 6 个；周期 1D 5, 1H 1
- 按他本人：raw triggered_no_exit_given 2, not_triggered 1, unquantifiable 3；去重 triggered_no_exit_given 2, not_triggered 1, unquantifiable 3
- ASSUMED tight：raw n 2, stop_first 1, neither 1；去重 n 2, stop_first 1, neither 1
- ASSUMED wide：raw n 2, unquantifiable_wide_no_next_structure 2；去重 n 2, unquantifiable_wide_no_next_structure 2
- 例子：
  - bXqo_8SGE8Q-P2（1D，setup S_BXQO_FINAL_SHAKEOUT）：盘整吸筹区底部；终极震仓看到三字头（30,000 多，未给具体价）；触发：跌破底部，看到三字头，极度利空中慢慢溜回来；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/bXqo_8SGE8Q/751.jpg
  - d71wxbRpiS8-P5（1D，setup S_D71_FINAL_SHAKEOUT_BELOW_RECLAIM_LONG_OR_DCA）：这个下面（盘整区下沿 / 前面低点，蓝色水平线 ~59,900，像素估计；价格未口播）；触发：那麼如果說那種終極震倉出現了然後又還收回去的話那我可能會考慮在這邊非常激進的去做多；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/d71wxbRpiS8/140.jpg, raw/tiabtc/keyframes/d71wxbRpiS8/152.jpg, raw/tiabtc/keyframes/d71wxbRpiS8/165.jpg
  - agSSC-xk-_c-P5（1H，setup S_AGS_1H_PANIC_SWEEP_BIG_BULL_RECLAIM_LONG）：下方 85,150 蓝色水平线一带（画面）；触发：如果說再往下面來一次，我相信毫無疑問，一定會有非常大的恐慌拋售，那那種時候，如果說我看到比較大的陽線，重新給它拉上去非常劇烈，那我會認為那這個時候可以考慮做多了；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/agSSC-xk-_c/285.jpg
  - RxBVCofqdZ8-P4（1D，setup S_RXB_ABCD_113_SWEEP_RECLAIM_A_POINT）：斐波延伸 1.13 / a 点（未报价）；触发：如果說它來到1.13然後重新又收回到這個a點的上面去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/RxBVCofqdZ8/207.jpg, raw/tiabtc/keyframes/RxBVCofqdZ8/224.jpg, raw/tiabtc/keyframes/RxBVCofqdZ8/250.jpg
  - WHF87ekqBjY-P3（1D，setup S_WHF_PANIC_SELL_BIG_VOLUME_SWEEP_RECLAIM_LONG）：前面这个低点（约 56,495）；触发：如果說有這樣非常大的陰線把它跌破然後收回去；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/WHF87ekqBjY/195.jpg, raw/tiabtc/keyframes/WHF87ekqBjY/225.jpg, raw/tiabtc/keyframes/WHF87ekqBjY/249.jpg
  - OGA7MJdxNu0-P3（1D，setup S_OGA_AMD_LOWER_LOW_RECLAIM）：这一带：前面一带高点线（橙色水平线，像素估计 ~82,786）；更低点只在画面手绘向下路径，未给价格；触发：往下面跌出一个更低点，之后重新把这一带站上去（扫低点的价位未给出）；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/OGA7MJdxNu0/269.jpg, raw/tiabtc/keyframes/OGA7MJdxNu0/275.jpg, raw/tiabtc/keyframes/OGA7MJdxNu0/285.jpg

### sweep_then_poc_return — 打掉多头止损后回归 POC

- 前提：资金费率偏高，多头拥挤。
- 选位：下方多头止损所在（VAL 一带）。
- 触发：跌破下方止损区。
- 入场：未给价。
- 出场：回归 POC。
- 失效：未明确说明。
- 样本：计划 11 个，去重后 11 个；周期 1H 6, 1D 2, 15m 1, 4H 1, 1D/1H 1
- 按他本人：raw triggered_target_given_not_reached 1, unquantifiable 7, retrospective 3；去重 triggered_target_given_not_reached 1, unquantifiable 7, retrospective 3
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, stop_first 1；去重 n 1, stop_first 1
- 例子：
  - NNHo8ER3v6w-P4（1H，setup S_VAL_LOW_44400）：下方多头止损所在（VAL 一带）→ 回归 POC；触发：打掉一些多头止损之后；结果（他本人）triggered_target_given_not_reached；截图 raw/tiabtc/keyframes/NNHo8ER3v6w/408.jpg
  - _N-SsbugEZk-P3（1D，setup S_NSS_VAL_BREAK_RECLAIM_TO_POC_VAH）：VAL（水平线 ~66,802，像素估计；价格未口播）；触发：跌破之後如果說來到這邊然後重新站回VAL上面呢；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/_N-SsbugEZk/75.jpg, raw/tiabtc/keyframes/_N-SsbugEZk/83.jpg
  - ssY6iGRCRBA-P4（15m，setup S_SSY_15M_POC_SUPPORT_SPOT_TURNOVER）：原先盘整区间的 POC（价格未口播）；触发：所以這邊會有一定的poc的支撐……目前來說有一點彈回去好像表明著說還是有人買；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/ssY6iGRCRBA/327.jpg, raw/tiabtc/keyframes/ssY6iGRCRBA/348.jpg, raw/tiabtc/keyframes/ssY6iGRCRBA/366.jpg
  - PugAR3QQbvw-P6（1D，setup S_PUG_DAILY_GAP_FILLED_RECLAIM_REVERSAL）：日线缺口：未报价；触发：如果說這個缺口補上了又收回去，它有可能就此反轉；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/PugAR3QQbvw/459.jpg, raw/tiabtc/keyframes/PugAR3QQbvw/465.jpg, raw/tiabtc/keyframes/PugAR3QQbvw/473.jpg
  - Mwbu20Qy-CA-P1（1H，setup S_MWB_VAH_REJECT_TEST_POC_RECLAIM_SHORT_TRAP）：盘整区 POC：1H 成交量分布红色 POC 线（像素标定约 99,440）；VAH 蓝色线（轴上标签 102,138.0）；触发：如果說再度站上去，毫無疑問這邊會形成一個空頭的陷阱，到時候就是一個非常明確的強勢所在；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/Mwbu20Qy-CA/24.jpg, raw/tiabtc/keyframes/Mwbu20Qy-CA/30.jpg, raw/tiabtc/keyframes/Mwbu20Qy-CA/83.jpg
  - hxIKFLEnZMo-P4（1H，setup S_HXI_VAH_REJECT_POC_TEST_RECLAIM_SHORT_TRAP）：POC：1H 成交量分布红色 POC 线（像素标定约 99,448）；VAH 蓝色线 102,138.0；触发：然後盤整一段時間，如果說再度站上去，毫無疑問這邊會形成一個空頭的陷阱，那到時候就是一個非常明確的強勢所在；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/hxIKFLEnZMo/157.jpg, raw/tiabtc/keyframes/hxIKFLEnZMo/170.jpg
  - ……其余 5 个见 trade_plans.md

### sweep_reclaim_range_low — 

- 样本：计划 59 个，去重后 57 个；周期 1D 26, 1H 25, 1W 2, 小级别 2, 4H 4
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 17, not_triggered 13, unquantifiable 21, retrospective 6, triggered_direction_unclear 1；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 17, not_triggered 11, unquantifiable 21, retrospective 6, triggered_direction_unclear 1
- ASSUMED tight：raw n 18, target_first 5, stop_first 8, neither 5；去重 n 18, target_first 5, stop_first 8, neither 5
- ASSUMED wide：raw n 18, stop_first 1, neither 3, unquantifiable_wide_no_next_structure 14；去重 n 18, stop_first 1, neither 3, unquantifiable_wide_no_next_structure 14
- 例子：
  - lJWoX9goG_g-P1（1D，setup S_LJWO_RANGE）：下面这一带低点 / 下面这条线：盘整区间下线（蓝色水平线，像素估计 ~80,614–80,660）；触发：如果说它要出现那种短多的机会……下面这一带低点，是大概率会跌掉了之后，再出现比较大幅度的反弹；如果说要有比较大一点幅度的反弹，那么你至少把下面这条线跌破收回；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/lJWoX9goG_g/71.jpg, raw/tiabtc/keyframes/lJWoX9goG_g/168.jpg, raw/tiabtc/keyframes/lJWoX9goG_g/195.jpg
  - 57HpmjvhEwc-P3（1H，setup S_57H_RANGE）：下面的低点 / 下边缘（像素估计 ~82,780）；目标为前面的 VAH（成交量分布，未精确读取）；触发：那么做多机会只有一种，就是把下面的低点出现了跌破，迅速地收回；而且看到有比较大的阳线；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/57HpmjvhEwc/236.jpg, raw/tiabtc/keyframes/57HpmjvhEwc/601.jpg
  - cLLX0tRwm1Y-P2（1D，setup S_CLL_RANGE）：盘整区下沿 / 前面的这条线（橙色水平线，像素估计 ~82,810）；触发：如果说在这边盘整盘整，然后跌破，迅速收回；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/cLLX0tRwm1Y/95.jpg
  - toUD4UKEvGY-P3（1H，setup S_TOU_RANGE）：下面：1H 盘整区下沿橙色水平线（像素估计 ~82,810）；触发：或者来到这个下面呢，跌破然后收回，再往上面冲；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/toUD4UKEvGY/372.jpg
  - rAXyv3Vtm7U-P3（1H，setup S_RAX_RANGE）：这下面底部 / 下面的低点 / 前面的低点：盘整区下沿（1H 像素估计 ~82,900）；触发：如果说盘整盘整，然后盘整更多时间，把这下面底部跌破，迅速地收回；把这下面低点跌破收回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/rAXyv3Vtm7U/178.jpg
  - 4n1szmbbZsU-P3（1D，setup S_4N1_VAL_SUPPORT_BREAK_RECLAIM_MORE_CONFIDENT）：VAL（水平线 ~66,118，像素估计；价格未口播）；触发：如果說這樣子跌破然後再收回來回到這樣一個區間可能會更有把握一些；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/4n1szmbbZsU/66.jpg, raw/tiabtc/keyframes/4n1szmbbZsU/73.jpg
  - ……其余 53 个见 trade_plans.md

## F2_support_pullback_long — 回踩支撑/缺口/斐波那契后看强势做多

- 样本：计划 378 个，去重后 373 个；周期 4H 35, 15m 20, 1D 141, 1H 130, 1W 12, 小级别 27, 1H/4H 2, 1D/1H 1, 1D/4H 1, 1D/期貨 2, 1H/15m 2, 5m/15m 1, 5m 3, 1D/盘口 1
- 按他本人：raw target_first 3, stop_first 1, triggered_target_given_not_reached 3, triggered_no_exit_given 40, not_triggered 26, unquantifiable 272, stale_already_past_level_at_publish 8, retrospective 20, triggered_direction_unclear 5；去重 target_first 2, stop_first 1, triggered_target_given_not_reached 3, triggered_no_exit_given 40, not_triggered 26, unquantifiable 269, stale_already_past_level_at_publish 8, retrospective 19, triggered_direction_unclear 5
- ASSUMED tight：raw n 51, target_first 6, stop_first 43, neither 2；去重 n 49, target_first 6, stop_first 41, neither 2
- ASSUMED wide：raw n 51, target_first 7, stop_first 19, neither 5, unquantifiable_wide_no_next_structure 20；去重 n 49, target_first 5, stop_first 19, neither 5, unquantifiable_wide_no_next_structure 20
- 变体：prior_low_retest_strength, two_step_support_strength, pullback_gap_fib_divergence, pullback_to_support_continuation, confluence_support_long, support_retest_divergence, pattern_at_level, breakout_retest_long, pullback_retest_long, pullback_to_level, support_hold_long, rebound_without_sweep

### prior_low_retest_strength — 回踩前低看强势

- 前提：价格再度回到前低一带测试。
- 选位：日线/1H 前低水平线。
- 触发：在前低处出现强势：放量、长下影、收回的阳线、看涨吞没。
- 入场：出现强势后偏多（未给价）。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 13 个，去重后 11 个；周期 1D 9, 1H 3, 5m 1
- 按他本人：raw unquantifiable 11, retrospective 2；去重 unquantifiable 9, retrospective 2
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - 6KTpAlCYLtA-P1（1D，setup S_PRIORLOW_57760_RETEST）：前低：11-20 低点一带的橙色水平线（轴上标签 57,755.8）；触发：回踩前低并出现强势（长下影/收阳）；若最后收看涨吞没则更强；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/9.jpg, raw/tiabtc/keyframes/6KTpAlCYLtA/100.jpg
  - 6KTpAlCYLtA-P2（1D，setup S_PRIORLOW_57760_RETEST）：前低橙色水平线；触发：日线最后收一根看涨吞没，吃掉前面阴线；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/145.jpg
  - 6KTpAlCYLtA-P4（1H，setup S_PRIORLOW_57760_RETEST）：两条线中较低的一条：橙色前低线；其下为急跌留下的空白（画门区域回踩低点）；触发：来到第二条线，出现放量、长下影、收回的阳线；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/244.jpg, raw/tiabtc/keyframes/6KTpAlCYLtA/310.jpg
  - QHT0btdfohk-P2（1D，setup S_QHT_AMD_LOW_STRENGTH）：AMD 下方一带：蓝色矩形下沿（轴标签 ~54,031.6）；触发：跌到这边出现了强势；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/QHT0btdfohk/332.jpg
  - _G9t_A2sKbg-P2（1D，setup S_G9T_FIB_0618）：斐波那契 0.618（轴标签 71,076.1）/ 0.66（轴标签 70,928.1）一带，从 8 月低点到高点拉；触发：到时候来到这边出现强势了，在出现强势了之后再介入；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/_G9t_A2sKbg/22.jpg
  - IdUwpGRDQHI-P2（1D，setup S_IDUW_WAVE4_BOTTOM）：4 浪底部：下方黄色水平线（像素估计 ~74,680）；触发：它来到这边出现迅速的反弹；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/IdUwpGRDQHI/404.jpg, raw/tiabtc/keyframes/IdUwpGRDQHI/651.jpg
  - ……其余 7 个见 trade_plans.md

### two_step_support_strength — 两条支撑线依次观察

- 前提：预期下探，下方有两条线。
- 选位：先看较高的一条（中间低点），没有强势再看较低的一条（前低）。
- 触发：到达某条线时出现强势。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 1 个，去重后 1 个；周期 1H 1
- 按他本人：raw unquantifiable 1；去重 unquantifiable 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - 6KTpAlCYLtA-P3（1H，setup S_6KTP_TWO_LINES）：两条线中较高的一条：蓝色水平线，对应中间的一个低点；触发：来到第一条线时看有没有强势；有足够强势可能就从这边反弹；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/190.jpg, raw/tiabtc/keyframes/6KTpAlCYLtA/210.jpg

### pullback_gap_fib_divergence — 回踩缺口 + 斐波那契 0.618/0.66（+VAL）做多

- 前提：上涨后留下真空缺口；上涨燃料消耗后容易回踩。
- 选位：选缺口与 0.618/0.66 重合处，若同时是盘整区 VAL 更好；4H 与 1H 分别画。
- 触发：回踩到该区域，最好盘口出现看涨背离。
- 入场：强势回踩时（未给价）。
- 出场：有时给第一目标 POC、第二目标上方位置。
- 失效：直接贯穿区域且无支撑，则继续下探前低。
- 样本：计划 56 个，去重后 54 个；周期 4H 5, 1H 24, 1D 20, 小级别 5, 15m 2
- 按他本人：raw target_first 2, stop_first 1, triggered_no_exit_given 5, not_triggered 11, unquantifiable 31, retrospective 6；去重 target_first 1, stop_first 1, triggered_no_exit_given 5, not_triggered 11, unquantifiable 31, retrospective 5
- ASSUMED tight：raw n 10, target_first 1, stop_first 8, neither 1；去重 n 8, target_first 1, stop_first 6, neither 1
- ASSUMED wide：raw n 10, target_first 4, stop_first 1, neither 2, unquantifiable_wide_no_next_structure 3；去重 n 8, target_first 2, stop_first 1, neither 2, unquantifiable_wide_no_next_structure 3
- 例子：
  - LI1-HBPYmnU-P1（4H，setup S_LI1_FIB_VAL_SUPPORT）：斐波那契 0.618/0.66（~44,109 / ~43,993 / ~43,825 蓝色带）同时是盘整区 VAL；触发：回踩到 0.618、0.66 与 VAL，得到支撑后继续上涨（已发生）；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/LI1-HBPYmnU/99.jpg, raw/tiabtc/keyframes/LI1-HBPYmnU/112.jpg
  - tDNxi6LLqeE-P1（4H，setup S_TDN_PULLBACK_GAP）：缺口（前低与 VAL 之间）以及 VAL（蓝色下沿 ~44,162）；下方白色前低线 ~43,050；触发：回调动，回踩缺口，可能跌破前低补缺口，甚至测试 VAL；结果（他本人）target_first；截图 raw/tiabtc/keyframes/tDNxi6LLqeE/216.jpg, raw/tiabtc/keyframes/tDNxi6LLqeE/224.jpg
  - tDNxi6LLqeE-P2（1H，setup S_TDN_PULLBACK_GAP）：1H 真空缺口与 VAL（蓝色 ~44,119）；触发：往下面来把追多的人的止损打掉，测试空缺，甚至 VAL，然后再继续往上漲；结果（他本人）target_first；截图 raw/tiabtc/keyframes/tDNxi6LLqeE/233.jpg
  - 6ziBAWGwa7o-P2（1H，setup S_GAP_FIB_58800）：缺口 + 0.618 (58,927.8) / 0.66 (58,744.1) 重合区；触发：回踩缺口与 0.618/0.66 后出现反弹（已发生）；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/6ziBAWGwa7o/149.jpg, raw/tiabtc/keyframes/6ziBAWGwa7o/162.jpg
  - dG5H0wVtx9s-P1（1H，setup S_GAP_FIB_58800）：下方缺口 + 斐波那契 0.618/0.66 区域（图上标注 0.618=58,927.8 / 0.66=58,744.1，区域约 58,744–58,928）；触发：盘整后往下补充裸 K 线、测试 0.618/0.66，盘口出现明确看涨背离；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/dG5H0wVtx9s/128.jpg, raw/tiabtc/keyframes/dG5H0wVtx9s/146.jpg
  - xhEVwsPzOuM-P1（1D，setup S_XHE_GAP_FIB）：上方缺口一带与 0.618/0.66 一带：红色水平线（像素估计 ~81,916）；上方盘整区上沿 high ~84,360；触发：如果说回来回抽，测试一下 0.618、0.66 可能会比较好；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/xhEVwsPzOuM/126.jpg, raw/tiabtc/keyframes/xhEVwsPzOuM/135.jpg
  - ……其余 50 个见 trade_plans.md

### pullback_to_support_continuation — 回踩突破前平台/密集区继续

- 前提：上涨突破后。
- 选位：突破前盘整的高点（15m 水平线）或反弹途中成交密集一带。
- 触发：回踩该位并获得支撑。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 112 个，去重后 112 个；周期 15m 8, 1H 39, 1W 3, 1D 37, 4H 9, 小级别 11, 1D/4H 1, 1H/4H 1, 5m 2, 1D/盘口 1
- 按他本人：raw triggered_target_given_not_reached 2, triggered_no_exit_given 14, not_triggered 10, unquantifiable 75, stale_already_past_level_at_publish 1, retrospective 9, triggered_direction_unclear 1；去重 triggered_target_given_not_reached 2, triggered_no_exit_given 14, not_triggered 10, unquantifiable 75, stale_already_past_level_at_publish 1, retrospective 9, triggered_direction_unclear 1
- ASSUMED tight：raw n 16, target_first 3, stop_first 13；去重 n 16, target_first 3, stop_first 13
- ASSUMED wide：raw n 16, target_first 3, stop_first 3, neither 2, unquantifiable_wide_no_next_structure 8；去重 n 16, target_first 3, stop_first 3, neither 2, unquantifiable_wide_no_next_structure 8
- 例子：
  - LI1-HBPYmnU-P2（15m，setup S_LI1_PRIOR_HIGH_RETEST）：前面这一带的高点：15m 绿色水平线（~44,524），此前在此盘整换手后拉升；触发：周末没有继续往上的动力，回来测试前面的这样的一段；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/LI1-HBPYmnU/186.jpg, raw/tiabtc/keyframes/LI1-HBPYmnU/204.jpg
  - 6KTpAlCYLtA-P5（1H，setup S_6KTP_PULLBACK_DENSE）：反弹途中比较密集的一带（成交密集区）；触发：回踩较密集一带后再继续上涨；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/486.jpg
  - XqGtGPIMH0Y-P4（1W，setup S_XQG_GAP_BUY）：这样的一带补充空缺：周线画圈的缺口一带（未量化）；触发：如果说你是一个多头，那我也会觉得尽量来到这样的一带，补充空缺的时候；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/XqGtGPIMH0Y/258.jpg
  - hS2E9tEBQaY-P2（1H，setup S_HS2_PULLBACK_ZONE）：前面的这样一带 / 小波折：1H 画的蓝色矩形区域（像素估计约 80,600–81,490）；触发：如果说，回踩前面的这样一带，也就是这种小波折，回踩到这样一带的时候，我觉得可能会有一定的支撑；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/hS2E9tEBQaY/195.jpg, raw/tiabtc/keyframes/hS2E9tEBQaY/202.jpg
  - 6ggSNpr_SGI-P1（1D，setup S_6GG_DAILY_GAP_FILL_PRIOR_LOW_HOLD_CONTINUE_UP）：原先这一带的低点 / 缺口附近（图上标注 low 的棕色水平线 ~65,045，像素/刻度估计；价格未口播；轴上红色标签 65,508 为当前价，非该线）；触发：如果說這一帶能夠撐住；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6ggSNpr_SGI/21.jpg, raw/tiabtc/keyframes/6ggSNpr_SGI/45.jpg
  - oh0nDqRiHD4-P1（1D，setup S_OH0_DAILY_HIGHER_LOW_SUPPORT_PULLBACK）：更高的低点 / 这样的一些地方（价格未口播）；触发：如果說延續這樣的一個趨勢的話它仍然有可能會保留一個更高的低點；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oh0nDqRiHD4/53.jpg, raw/tiabtc/keyframes/oh0nDqRiHD4/62.jpg
  - ……其余 106 个见 trade_plans.md

### confluence_support_long — 多重因素汇聚的支撑做多

- 前提：盘整区内或回落后。
- 选位：多个因素重合处：平行低点跌破处 + VAL + 缺口 + W 颈线；或日线 0.618/0.66 + 成交密集。
- 触发：来到汇聚位，配合盘口与资金费率。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 26 个，去重后 26 个；周期 1D 12, 1H 7, 小级别 2, 1D/期貨 2, 1W 1, 1H/15m 1, 4H 1
- 按他本人：raw triggered_no_exit_given 6, not_triggered 1, unquantifiable 16, stale_already_past_level_at_publish 1, retrospective 2；去重 triggered_no_exit_given 6, not_triggered 1, unquantifiable 16, stale_already_past_level_at_publish 1, retrospective 2
- ASSUMED tight：raw n 8, stop_first 8；去重 n 8, stop_first 8
- ASSUMED wide：raw n 8, stop_first 5, unquantifiable_wide_no_next_structure 3；去重 n 8, stop_first 5, unquantifiable_wide_no_next_structure 3
- 例子：
  - NNHo8ER3v6w-P1（1D，setup S_NNHO_DAILY_FIB）：日线斐波那契 0.618/0.66（蓝色区域，图上 0.618=44,719.4 / 0.66=44,283.5）+ 小级别成交量密集分布；触发：跌到 0.618/0.66 撑住（已发生）；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/NNHo8ER3v6w/14.jpg
  - Due33Vdc4fU-P4（1H，setup S_DUE_LOWER_LINE）：下方一条白线：平行低点跌破处 + VAL + 缺口 + 底部 W 颈线汇聚（白线 ~45,510）；触发：来到这样的一条线附近，盘口与资金费率条件成熟；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/Due33Vdc4fU/323.jpg, raw/tiabtc/keyframes/Due33Vdc4fU/340.jpg
  - ElDMlyLsrCQ-P6（小级别，setup S_ELD_TEST_TURNOVER_DENSE_AREA_SHRINKING_VOLUME_ADD_LONG）：这一带：交易换手的密集区（价格未口播）；触发：如果說往下面跌的時候成交量逐漸逐漸的縮小比如說來測試這一帶；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/ElDMlyLsrCQ/333.jpg, raw/tiabtc/keyframes/ElDMlyLsrCQ/345.jpg
  - SdXt8dMEgX0-P2（1H，setup S_SDX_WEEKLY_OPEN_SMALL_RANGE_SUPPORT_LONG）：周线开盘价/拉升前小盘整区：1H 蓝色水平线（轴上校核约 78,376），重叠 0.618/0.66；触发：如果說它跌下來測試周線級別同時也是測試拉升之前的盤整區我會認為它有可能會得到支撐；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/SdXt8dMEgX0/183.jpg, raw/tiabtc/keyframes/SdXt8dMEgX0/208.jpg, raw/tiabtc/keyframes/SdXt8dMEgX0/264.jpg
  - Mwbu20Qy-CA-P4（1H，setup S_MWB_POC_OVERLAP_LANDMARK_HIGH_BREAK_PRIOR_LOW_RECLAIM）：POC 与 10 万之前标志性高点重叠：红色 POC 线（约 99,440）；触发：所以說來到這邊，把前面的低點跌破測試poc站回去，然後早盤時間再度來測試一下，然後繼續往上漲；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/Mwbu20Qy-CA/186.jpg, raw/tiabtc/keyframes/Mwbu20Qy-CA/194.jpg
  - San2WMM-e8Y-P1（1D，setup S_SAN_COIN_MARGIN_NEGATIVE_FUNDING_DCA_SPOT）：币本位资金费率为负（无价格点位）；举例 50,000 左右定投、现价 70,000 多；触发：如果說它確實跌到了一個位置，資金費率又確實為負，這個時候就可以開始定投起來；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/San2WMM-e8Y/15.jpg, raw/tiabtc/keyframes/San2WMM-e8Y/135.jpg, raw/tiabtc/keyframes/San2WMM-e8Y/165.jpg, raw/tiabtc/keyframes/San2WMM-e8Y/195.jpg
  - ……其余 20 个见 trade_plans.md

### support_retest_divergence — 反复测试 VAL 后看涨背离

- 前提：盘整区间，价格在 POC 下方。
- 选位：盘整区 VAL（常与前低或小三角支撑重合）。
- 触发：再测试 VAL，出现看涨背离或强势支撑。
- 入场：未给价。
- 出场：目标 POC。
- 失效：未明确说明。
- 样本：计划 9 个，去重后 8 个；周期 1H 4, 1D 2, 4H 2, 小级别 1
- 按他本人：raw triggered_target_given_not_reached 1, unquantifiable 8；去重 triggered_target_given_not_reached 1, unquantifiable 7
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, stop_first 1；去重 n 1, stop_first 1
- 例子：
  - NNHo8ER3v6w-P2（1H，setup S_VAL_LOW_44400）：下面的 VAL（蓝色下沿 ~44,420），与小三角形盘整的支撑重合；触发：盘整后再往下跌，再测试这一带（VAL），出现看涨背离；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/NNHo8ER3v6w/193.jpg, raw/tiabtc/keyframes/NNHo8ER3v6w/201.jpg
  - NNHo8ER3v6w-P3（1H，setup S_VAL_LOW_44400）：下面的 VAL（蓝色下沿 ~44,420）；触发：反复测试 VAL，在这边得到强势支撑；结果（他本人）triggered_target_given_not_reached；截图 raw/tiabtc/keyframes/NNHo8ER3v6w/352.jpg, raw/tiabtc/keyframes/NNHo8ER3v6w/378.jpg
  - bAos5-tXJuQ-P3（1D，setup S_BAOS_BELOW_PRIORLOW_DIV）：前面这一带（4 浪底部）的下面：日线橙色水平线（像素估计 ~74,919）下方；触发：跌到前面这一带的下面，然后在这个下面进入一段时间的盘整，从盘口这边发现它出现明显的看涨背离；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/bAos5-tXJuQ/458.jpg, raw/tiabtc/keyframes/bAos5-tXJuQ/555.jpg
  - iwsvD2x3wN8-P10（1H，setup S_IWS_1H_PULLBACK_TO_LINE_BULL_DIVERGENCE_TRY_LONG）：这边（AMD 临界线 / Val 一带，约 109,400，像素估计）；触发：如果說到時候跌下來在這邊你發現有一些盤口的看漲背離或者說你在這邊小級別有一些非常清晰的可以嘗試做多的信號那麼在這個地方嘗試做多是可以的；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/iwsvD2x3wN8/325.jpg, raw/tiabtc/keyframes/iwsvD2x3wN8/333.jpg
  - pY0k3UFanFs-P4（4H，setup S_PY0_4H_PRE_BULL_RANGE_TEST_BULLISH_DIVERGENCE_LONG_POC）：大阳线之前的盘整区：未报价；触发：如果說在這邊盤整來測試這樣一帶，我會留意小級別，比如說15分鐘甚至5分鐘級別，有沒有看漲的背離，如果說有的話我會考慮在這個地方再做多看看；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/pY0k3UFanFs/357.jpg, raw/tiabtc/keyframes/pY0k3UFanFs/379.jpg, raw/tiabtc/keyframes/pY0k3UFanFs/490.jpg
  - KuvTzEsU3Po-P3（4H，setup S_KUV_RANGE_POC_VAH_TEST_BULLISH_DIVERGENCE_LONG）：盘整区间 POC / 91,000：口播“往下面來一點點，也就是91,000這個位置，是尤為重要的”；触发：但如果說這邊往下面跌跌不下來，但這邊創出背離，我覺得就可以嘗試一下看看；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/KuvTzEsU3Po/315.jpg, raw/tiabtc/keyframes/KuvTzEsU3Po/345.jpg, raw/tiabtc/keyframes/KuvTzEsU3Po/370.jpg
  - ……其余 3 个见 trade_plans.md

### pattern_at_level — 形态必须出现在关键位

- 前提：盘整区。
- 选位：VAL。
- 触发：看涨吞没出现在 VAL（出现在别处不算）。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 11 个，去重后 11 个；周期 1H 4, 4H 2, 1H/15m 1, 小级别 1, 15m 1, 1D 2
- 按他本人：raw triggered_no_exit_given 2, not_triggered 1, unquantifiable 8；去重 triggered_no_exit_given 2, not_triggered 1, unquantifiable 8
- ASSUMED tight：raw n 2, target_first 1, stop_first 1；去重 n 2, target_first 1, stop_first 1
- ASSUMED wide：raw n 2, stop_first 1, unquantifiable_wide_no_next_structure 1；去重 n 2, stop_first 1, unquantifiable_wide_no_next_structure 1
- 例子：
  - Due33Vdc4fU-P3（1H，setup S_DUE_VAL_ENGULF）：盘整区 VAL（蓝色下沿 ~44,940）；触发：看涨吞没出现在 VAL 这边（当前未出现）；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/Due33Vdc4fU/292.jpg
  - rQCKlkTRrzI-P1（1H，setup S_RQC_STRENGTH_FIRST）：前面的低点（4 浪底部）：日线橙色水平线（像素估计 ~74,924）；触发：小级别价格行为出现强势，比如说至少创出一个更高的高点，或者说有根大阳线给它拉上去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rQCKlkTRrzI/8.jpg, raw/tiabtc/keyframes/rQCKlkTRrzI/172.jpg
  - rzWLpuKoKvA-P1（1H，setup S_RZWL_BREAK_PRIOR_HIGH）：前面一带高点：1H 手绘橙色波浪线所标高点（像素估计 ~76,200）；触发：盘整了之后，有一根阳线给它拉上去，把前面的一带高点都给它突破了，创出了第一个高点；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/rzWLpuKoKvA/174.jpg, raw/tiabtc/keyframes/rzWLpuKoKvA/181.jpg
  - OcYMI2a5CRU-P4（4H，setup S_OCYM_TWO_SMALL_HIGHS）：前面的两个小高点：4H 橙色水平线（像素估计 ~81,901）；触发：前面的这两个小高点的上面没有做出价格反应；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/OcYMI2a5CRU/200.jpg
  - Djd_ZnBKagw-P3（4H，setup S_DJD_SMALLRANGE）：这下面：小级别盘整区间下沿（蓝色水平线，像素估计 ~80,001–80,006）；触发：如果说再盘整个一两天……这下面，如果说好像有那么一点筑底的感觉，比如说画出了双重底或者三重底，然后跌破收回的时候；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/Djd_ZnBKagw/255.jpg, raw/tiabtc/keyframes/Djd_ZnBKagw/261.jpg
  - gkL9_fUzk9I-P4（1H，setup S_GKL_1H_W_BOTTOM_HOLD_CHALLENGE_PRIOR_HIGH）：这一带（W 底支撑，价格未口播）；触发：那麼如果說這一帶能夠撐住的話我會覺得它有可能會來挑戰前面這一帶的高點；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/gkL9_fUzk9I/118.jpg, raw/tiabtc/keyframes/gkL9_fUzk9I/128.jpg
  - ……其余 5 个见 trade_plans.md

### breakout_retest_long — 盘整突破后回踩做多

- 前提：盘整蓄能，负资金费率密集。
- 选位：盘整区上沿（未报价）。
- 触发：大阳线突破后回踩。
- 入场：回踩尝试做多。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 48 个，去重后 48 个；周期 1D 14, 1H 16, 15m 6, 小级别 4, 4H 5, 1H/4H 1, 1D/1H 1, 5m/15m 1
- 按他本人：raw triggered_no_exit_given 5, not_triggered 2, unquantifiable 36, stale_already_past_level_at_publish 4, retrospective 1；去重 triggered_no_exit_given 5, not_triggered 2, unquantifiable 36, stale_already_past_level_at_publish 4, retrospective 1
- ASSUMED tight：raw n 5, stop_first 5；去重 n 5, stop_first 5
- ASSUMED wide：raw n 5, stop_first 4, unquantifiable_wide_no_next_structure 1；去重 n 5, stop_first 4, unquantifiable_wide_no_next_structure 1
- 例子：
  - LI1-HBPYmnU-P4（1D，setup S_LI1_BREAKOUT_RETEST）：盘整区间上沿（未报价）；触发：盘整时密集负资金费率、抛压消失，大阳线拉升突破，回踩时；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/LI1-HBPYmnU/260.jpg
  - rQCKlkTRrzI-P2（1H，setup S_RQC_BREAKOUT_RETEST）：前面这一带低点：1H 橙色水平线（像素估计 ~74,912）；触发：在这边盘整，然后有一根大阳线收回去，看市场框架有没有创出更高的高点，之后任何时候回踩测试；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rQCKlkTRrzI/172.jpg
  - cv_vtPJmWtI-P3（1H，setup S_CVVT_1H_BREAKOUT_RETEST）：大阳线的空白区域（缺口，位置取决于之后的大阳线，未能量化）；触发：在这边盘整盘整，然后有一根大阳线直接拉上去，完成了市场框架的转变，任何时候回踩测试这样一根大阳线的空白区域；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/cv_vtPJmWtI/304.jpg
  - rzWLpuKoKvA-P3（15m，setup S_RZWL_HH_RETEST）：前面的高点：1H 手绘高点一带（像素估计 ~76,200）；触发：把小级别创出一个更高的高点，把前面的高点创出一个更高的高点，那么回踩的时候；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rzWLpuKoKvA/181.jpg, raw/tiabtc/keyframes/rzWLpuKoKvA/414.jpg
  - emszskcK9FM-P4（15m，setup S_EMS_15M_AFTER_STAND_PULLBACK_SUPPORT_SMALL_REBOUND）：这一带（回踩位置，价格未口播）；触发：如果說它後來站上去之後我會覺得回踩這一帶有可能會得到一定的支撐；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/emszskcK9FM/195.jpg
  - 1h8GwbwC8to-P4（1D，setup S_1H8_STAND_BACK_PULLBACK_HOLD_REVERSAL_LONG_STOP_BELOW）：站回去（前面低点，蓝色水平线 ~80,600）；触发：但是如果說盤整了之後給它站回去然後回踩一下好像還踩穩那就不得了了那麼它會有一個反轉的；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/1h8GwbwC8to/195.jpg, raw/tiabtc/keyframes/1h8GwbwC8to/223.jpg
  - ……其余 42 个见 trade_plans.md

### pullback_retest_long — 

- 样本：计划 4 个，去重后 4 个；周期 1H 2, 小级别 1, 15m 1
- 按他本人：raw triggered_no_exit_given 1, unquantifiable 2, stale_already_past_level_at_publish 1；去重 triggered_no_exit_given 1, unquantifiable 2, stale_already_past_level_at_publish 1
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, unquantifiable_wide_no_next_structure 1；去重 n 1, unquantifiable_wide_no_next_structure 1
- 例子：
  - O9PhzzCwRi4-P2（1H，setup S_O9PH_PULLBACK_ZONE）：回踩前面的区域：1H 下方盘整框下沿一带（像素估计 ~73,365，126s 画面圈出）；触发：在收回去之前先回踩这样的一个区域再往上涨，或拉上去后再回踩前面的区域；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/O9PhzzCwRi4/126.jpg, raw/tiabtc/keyframes/O9PhzzCwRi4/190.jpg
  - 4JNhvwJOlTM-P3（小级别，setup S_4JN_SMALL_TF_BIG_BULL_PULLBACK_PRIOR_LOW_LONG）：前面这一带的低点（未给具体价格）；触发：如果說在這邊盤整一段時間，有一根大陽線拉回去，我會覺得這邊有一些空缺，剛好是前面這一帶的低點，那麼任何時候在這邊回踩，我會認為是一個做多的機會；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/4JNhvwJOlTM/105.jpg, raw/tiabtc/keyframes/4JNhvwJOlTM/118.jpg
  - C0hFsk4DuZY-P3（1H，setup S_C0H_1H_HIGHER_HIGH_THEN_PULLBACK_LONG）：临界点一带：蓝色水平线 85,150（轴上标签 85,150.0）；触发：回踩這一帶的時候然後去做多，一定要先看到強勢，然後再回踩的時候去做多；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/C0hFsk4DuZY/95.jpg, raw/tiabtc/keyframes/C0hFsk4DuZY/101.jpg
  - MItA2oVPLio-P5（15m，setup S_MIT_BIG_BULL_PULLBACK_LONG）：不适用；触发：看到一根大阳线直接拉上去，任何时候回补这样一个大阳线的时候；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/MItA2oVPLio/209.jpg

### pullback_to_level — 

- 样本：计划 4 个，去重后 4 个；周期 1D 2, 4H 2
- 按他本人：raw unquantifiable 4；去重 unquantifiable 4
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - XJkEhwUCeIE-P4（1D，setup S_XJK_WAVE2）：2 浪的底部（未量化）；触发：如果说这边证明是一个上涨的一浪，然后下跌……做一个小小的回调 2 浪，然后在 2 浪的底部的时候；结果（他本人）unquantifiable；截图 —
  - oh0nDqRiHD4-P2（4H，setup S_OH0_4H_FILL_VACUUM_GAP_THEN_UP）：前面这样一个低点下方 / 真空缺口（价格未口播）；触发：我是想看到前面這樣一個低點下方尤其是把這邊再來給它補一下；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oh0nDqRiHD4/88.jpg, raw/tiabtc/keyframes/oh0nDqRiHD4/95.jpg
  - oh0nDqRiHD4-P4（4H，setup S_OH0_4H_PULLBACK_TEST_LONG_TO_PRIOR_TARGET）：这样一带（回踩测试处，价格未口播）；触发：如果說你要去嘗試這邊做多的話那麼來到這樣一帶的話是可以嘗試一下的；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oh0nDqRiHD4/152.jpg, raw/tiabtc/keyframes/oh0nDqRiHD4/161.jpg
  - DBpE9WcC11E-P6（1D，setup S_DBP_WAVE2_SPOT）：二浪回调的位置（价格未给出）；触发：一浪上涨后还有二浪回调；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/DBpE9WcC11E/290.jpg

### support_hold_long — 

- 样本：计划 93 个，去重后 93 个；周期 1H 30, 1D 42, 1W 8, 4H 9, 小级别 2, 15m 2
- 按他本人：raw target_first 1, triggered_no_exit_given 7, not_triggered 1, unquantifiable 79, stale_already_past_level_at_publish 1, triggered_direction_unclear 4；去重 target_first 1, triggered_no_exit_given 7, not_triggered 1, unquantifiable 79, stale_already_past_level_at_publish 1, triggered_direction_unclear 4
- ASSUMED tight：raw n 8, target_first 1, stop_first 6, neither 1；去重 n 8, target_first 1, stop_first 6, neither 1
- ASSUMED wide：raw n 8, stop_first 4, neither 1, unquantifiable_wide_no_next_structure 3；去重 n 8, stop_first 4, neither 1, unquantifiable_wide_no_next_structure 3
- 例子：
  - LIZNFl7WQsY-P4（1H，setup S_LIZ_PULLBACK_SUPPORT）：这一带：回踩的 0.618/0.66、原先盘整区间与 1H 缺口重合处（蓝色带，像素估计约 80,730–81,440）；触发：如果说这边能够撑住；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/LIZNFl7WQsY/52.jpg, raw/tiabtc/keyframes/LIZNFl7WQsY/105.jpg, raw/tiabtc/keyframes/LIZNFl7WQsY/205.jpg
  - 6ggSNpr_SGI-P3（1H，setup S_6GG_VAL_SUPPORT_TO_POC_VAH）：盘整区 VAL（水平线 ~65,417，像素估计；价格未口播）；触发：然後在這一帶如果說得到支撐的話；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6ggSNpr_SGI/95.jpg, raw/tiabtc/keyframes/6ggSNpr_SGI/113.jpg
  - lHGU6EEllNo-P2（1D，setup S_LHG_DAILY_SUPPORT_HOLD_CONSOLIDATE）：这一带支撑（价格未口播；价格 ~91,740 位于蓝色线 ~94,550 与下方橙色线 ~90,590 之间，具体指哪条线未明确）；触发：所以目前測試測試仍然是沒有跌破；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/lHGU6EEllNo/45.jpg, raw/tiabtc/keyframes/lHGU6EEllNo/66.jpg
  - 3xj6HxXl8eA-P1（1D，setup S_3XJ_SUPPORT_HOLD_REBOUND_TO_PRIOR_HIGH）：前面的这一带支撑：橙色水平线 ~90,580（像素估计）；触发：如果說這一帶能夠撐住的話；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/3xj6HxXl8eA/13.jpg, raw/tiabtc/keyframes/3xj6HxXl8eA/34.jpg
  - 3xj6HxXl8eA-P2（1H，setup S_3XJ_1H_PRIOR_HIGH_SUPPORT_HOLD_TARGET_FIB）：前面这一带的支撑/前面这一带的高点：橙色水平线 ~90,570（像素估计）；触发：那麼如果說撐住的話；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/3xj6HxXl8eA/63.jpg, raw/tiabtc/keyframes/3xj6HxXl8eA/75.jpg
  - -kIJ_YiEPhk-P4（1D，setup S_KIJ_DAILY_SUPPORT_SMALL_VOLUME_LIFT_OPTIMISTIC）：黄线一带（轴上标签 90,555.3）；触发：這邊有可能會撐住；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/-kIJ_YiEPhk/232.jpg
  - ……其余 87 个见 trade_plans.md

### rebound_without_sweep — 

- 样本：计划 1 个，去重后 1 个；周期 1D 1
- 按他本人：raw unquantifiable 1；去重 unquantifiable 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - lJWoX9goG_g-P2（1D，setup S_LJWO_RANGE）：前面的这一带：日线缺口一带（绿色/红色水平线 ~81,822–82,013，像素估计）；触发：如果说没有跌掉的话；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/lJWoX9goG_g/105.jpg, raw/tiabtc/keyframes/lJWoX9goG_g/112.jpg

## F3_reclaim_level_long — 重新站回跌破的关键位才做多

- 样本：计划 108 个，去重后 104 个；周期 1D 43, 1H 41, 15m 1, 1W 5, 4H 9, 5m 1, 1D/1H 1, 1H/盘口 1, 15m/1H 2, 4H/1H 1, 4H/1D 1, 1M 1, 4H/盘口 1
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 24, not_triggered 12, unquantifiable 48, stale_already_past_level_at_publish 6, retrospective 3, triggered_direction_unclear 14；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 23, not_triggered 10, unquantifiable 48, stale_already_past_level_at_publish 5, retrospective 3, triggered_direction_unclear 14
- ASSUMED tight：raw n 25, target_first 4, stop_first 21；去重 n 24, target_first 4, stop_first 20
- ASSUMED wide：raw n 25, target_first 1, stop_first 11, neither 1, unquantifiable_wide_no_next_structure 12；去重 n 24, target_first 1, stop_first 10, neither 1, unquantifiable_wide_no_next_structure 12
- 变体：reclaim_broken_level

### reclaim_broken_level — 跌破的关键位重新站回才做多

- 前提：价格已跌破前低/VAL，该位变成阻力。
- 选位：选被跌破的前低或前期盘整区 VAL（支撑阻力互换位）。
- 触发：重新站回该线之上（如 1H 较大阳线站上）。
- 入场：站回后才考虑做多。
- 出场：未明确说明；有时提上方小盘整区或上方流动性。
- 失效：未站回之前不做多。
- 样本：计划 108 个，去重后 104 个；周期 1D 43, 1H 41, 15m 1, 1W 5, 4H 9, 5m 1, 1D/1H 1, 1H/盘口 1, 15m/1H 2, 4H/1H 1, 4H/1D 1, 1M 1, 4H/盘口 1
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 24, not_triggered 12, unquantifiable 48, stale_already_past_level_at_publish 6, retrospective 3, triggered_direction_unclear 14；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 23, not_triggered 10, unquantifiable 48, stale_already_past_level_at_publish 5, retrospective 3, triggered_direction_unclear 14
- ASSUMED tight：raw n 25, target_first 4, stop_first 21；去重 n 24, target_first 4, stop_first 20
- ASSUMED wide：raw n 25, target_first 1, stop_first 11, neither 1, unquantifiable_wide_no_next_structure 12；去重 n 24, target_first 1, stop_first 10, neither 1, unquantifiable_wide_no_next_structure 12
- 例子：
  - 8uXNmjLIVtg-P1（1D，setup S_PRIORLOW_43500）：前面这一带的低点（1H 图标为白色水平线，标签 43,625.2）；触发：站上前面这一带，且为大一些的阳线，阴线逐渐变小；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/8uXNmjLIVtg/52.jpg, raw/tiabtc/keyframes/8uXNmjLIVtg/217.jpg
  - 8uXNmjLIVtg-P3（1H，setup S_PRIORLOW_43500）：前面的低点（白色水平线 43,625.2）；触发：把前面的低点收回去，创出更高的高点；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/8uXNmjLIVtg/233.jpg, raw/tiabtc/keyframes/8uXNmjLIVtg/245.jpg
  - 0NxKbDNBgvQ-P1（1H，setup S_VAL_50950_RECLAIM）：前期盘整区 VAL（橙色/虚线，~50,951；轴标签 VAL 50,950.6）；触发：一根一小时级别稍微大一点的阳线站回到 VAL 上面；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/0NxKbDNBgvQ/182.jpg, raw/tiabtc/keyframes/0NxKbDNBgvQ/243.jpg
  - er3v9YhOF_Y-P2（1H，setup S_LREP_55100_RECLAIM）：之前的低点线（轴标签 55,100.0）；触发：重新站上这边（之前低点线）；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/er3v9YhOF_Y/90.jpg, raw/tiabtc/keyframes/er3v9YhOF_Y/132.jpg
  - lREP22mf4nQ-P1（1H，setup S_LREP_55100_RECLAIM）：前低 / 这条线：蓝色水平线（轴标签 55,100.0），现为支撑阻力互换位；触发：跌破之后收回（站回这条线）；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/lREP22mf4nQ/76.jpg, raw/tiabtc/keyframes/lREP22mf4nQ/103.jpg
  - KkhYAwHxvvg-P4（1H，setup S_KKHY_1H_LOW_63700）：这个地方：前面这一带水平线（~63,706）；触发：这个地方能够收回去；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/KkhYAwHxvvg/455.jpg
  - ……其余 102 个见 trade_plans.md

## F4_resistance_short — 阻力/区间上沿/前高/斐波那契受阻做空或止盈

- 样本：计划 613 个，去重后 590 个；周期 1H 229, 1D 239, 4H 52, 1W 22, 小级别 35, 15m 12, 1D/1H 3, 1H/15m 2, 1D/小级别 1, 1H/盘口 1, 1D/现货盘口 1, 1H/1D 2, 1W/1D 2, 盘口/1H 1, 15m/1H 1, 现货盘口 2, 1D/1W 1, 5m 3, 小级别/盘口 1, 未明确说明 3
- 按他本人：raw target_first 3, triggered_target_given_not_reached 3, triggered_no_exit_given 111, triggered_target_stale 2, not_triggered 172, unquantifiable 277, stale_already_past_level_at_publish 7, retrospective 31, target_level_reached 2, target_level_not_reached 2, target_level_already_passed_at_publish_stale 1, triggered_direction_unclear 2；去重 target_first 3, triggered_target_given_not_reached 3, triggered_no_exit_given 109, triggered_target_stale 2, not_triggered 156, unquantifiable 273, stale_already_past_level_at_publish 7, retrospective 30, target_level_reached 2, target_level_not_reached 2, target_level_already_passed_at_publish_stale 1, triggered_direction_unclear 2
- ASSUMED tight：raw n 123, target_first 25, stop_first 85, neither 12, neither_window_incomplete 1；去重 n 121, target_first 25, stop_first 83, neither 12, neither_window_incomplete 1
- ASSUMED wide：raw n 123, target_first 7, stop_first 10, neither 15, unquantifiable_wide_no_next_structure 91；去重 n 121, target_first 7, stop_first 10, neither 15, unquantifiable_wide_no_next_structure 89
- 变体：range_high_reject_or_takeprofit, sweep_reject_range_high, resistance_reject_after_weakness, fib_resistance_short, prior_high_reject_short, sweep_reject_prior_high, pullback_to_gap_short, rebound_retest_resistance, breakdown_retest_short

### range_high_reject_or_takeprofit — 区间上沿/VAH/阻力受阻或止盈

- 前提：反弹到区间上沿。
- 选位：VAH，常与前高、缺口重合。
- 触发：在上沿受阻；或作为此前多单的止盈位。
- 入场：未给价。
- 出场：作为止盈位时即为此处。
- 失效：站上。
- 样本：计划 79 个，去重后 77 个；周期 1H 16, 4H 5, 1D 49, 1W 2, 1D/1H 1, 1W/1D 1, 1H/1D 1, 1D/1W 1, 小级别 2, 未明确说明 1
- 按他本人：raw triggered_no_exit_given 9, triggered_target_stale 1, not_triggered 14, unquantifiable 37, stale_already_past_level_at_publish 2, retrospective 11, target_level_reached 2, target_level_not_reached 2, triggered_direction_unclear 1；去重 triggered_no_exit_given 9, triggered_target_stale 1, not_triggered 13, unquantifiable 36, stale_already_past_level_at_publish 2, retrospective 11, target_level_reached 2, target_level_not_reached 2, triggered_direction_unclear 1
- ASSUMED tight：raw n 10, target_first 1, stop_first 7, neither 2；去重 n 10, target_first 1, stop_first 7, neither 2
- ASSUMED wide：raw n 10, neither 1, unquantifiable_wide_no_next_structure 9；去重 n 10, neither 1, unquantifiable_wide_no_next_structure 9
- 例子：
  - 0NxKbDNBgvQ-P2（1H，setup S_VAL_50950_REJECT）：前期盘整区 VAL；触发：在这边盘整一段时间，阳线变少、阴线出现；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/0NxKbDNBgvQ/381.jpg
  - rbq7D3gCN50-P1（1H，setup S_RBQ_VAH_SHORT）：小盘整区 VAH（蓝色上沿 ~48,665），或前面的高点；触发：往上冲测试 VAH 或前高，然后跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/rbq7D3gCN50/62.jpg, raw/tiabtc/keyframes/rbq7D3gCN50/69.jpg
  - VB0oLGn7cTo-P1（4H，setup S_VAH_61300）：盘整区 VAH（蓝色上沿 ~61,185），与前高、缺口重合；触发：VAH 受阻（已发生），之后看下跌时阴线量；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/VB0oLGn7cTo/176.jpg, raw/tiabtc/keyframes/VB0oLGn7cTo/185.jpg
  - 7jeesXFnqcA-P2（1H，setup S_VAH_61300）：盘整区 VAH（轴标签 61,312.8），与前高、真空缺口重合；触发：原先在 VAL 做多，来到这个位置；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/7jeesXFnqcA/219.jpg, raw/tiabtc/keyframes/7jeesXFnqcA/235.jpg
  - MUuiZEQq_7k-P2（1D，setup S_RANGE_HIGH_49000）：盘整区上沿：绿色水平线（像素估计 ~49,042，口播 49,000）；触发：来到 49,000 没有任何颓势、且有更多利好渲染 → 可能继续上涨；否则再看有没有可能跌回来；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/MUuiZEQq_7k/110.jpg, raw/tiabtc/keyframes/MUuiZEQq_7k/124.jpg, raw/tiabtc/keyframes/MUuiZEQq_7k/141.jpg
  - jiY3DIVSQJY-P2（1W，setup S_JIY_WEEKLY_GAP_RESISTANCE）：周线级别空缺一带（画出的蓝色矩形区，约 81k–83.5k，未给单一价位）；触发：如果說來到這邊；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/jiY3DIVSQJY/81.jpg, raw/tiabtc/keyframes/jiY3DIVSQJY/89.jpg
  - ……其余 73 个见 trade_plans.md

### sweep_reject_range_high — VAH 上方扫空头止损后跌回做短空

- 前提：盘整区间。
- 选位：VAH，接近上方流动性（如 49,000）。
- 触发：突破 VAH 打掉空头流动性后跌回前高下方。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 76 个，去重后 63 个；周期 1H 29, 1D 37, 4H 5, 1H/1D 1, 小级别 3, 5m 1
- 按他本人：raw target_first 1, triggered_target_given_not_reached 1, triggered_no_exit_given 13, not_triggered 43, unquantifiable 15, retrospective 3；去重 target_first 1, triggered_target_given_not_reached 1, triggered_no_exit_given 13, not_triggered 31, unquantifiable 14, retrospective 3
- ASSUMED tight：raw n 16, target_first 5, stop_first 7, neither 3, neither_window_incomplete 1；去重 n 16, target_first 5, stop_first 7, neither 3, neither_window_incomplete 1
- ASSUMED wide：raw n 16, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 14；去重 n 16, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 14
- 例子：
  - APmstmbjdU4-P2（1H，setup S_RANGE_VAH_48570_REJECT）：盘整区 VAH（蓝色上沿 ~48,572），接近 49,000；触发：慢慢上涨到 VAH，打掉空头流动性后又跌回前面高点下方；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/APmstmbjdU4/214.jpg, raw/tiabtc/keyframes/APmstmbjdU4/224.jpg
  - OcYMI2a5CRU-P1（1H，setup S_OCYM_SMALL_RANGE）：小盘整区间（两条线）：上沿 ~78,765、下沿 ~76,265（像素估计）；触发：在这样的一个小盘整区间内，先来到上面，然后做出假突破，然后跌回来；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/OcYMI2a5CRU/62.jpg, raw/tiabtc/keyframes/OcYMI2a5CRU/71.jpg
  - WgUw34Lruyg-P1（1D，setup S_WGUW_DAILY_RANGE）：上方空缺 / 平行高点一带（蓝色线 ~80,129，像素估计）；下方为上涨 4 浪底部（蓝线 low ~80,1xx 一带，未单独量化）；触发：在这边盘整一段时间，先往上面来，来到这边补充空缺，后来又跌下来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/WgUw34Lruyg/47.jpg
  - WgUw34Lruyg-P4（1H，setup S_WGUW_1H_RANGE）：上面的高点（上线）：1H 橙色水平线（像素估计 ~78,737，轴标签 78,774.5）；触发：来到这边迅速的突破，但是又迅速的跌回；结果（他本人）target_first；截图 raw/tiabtc/keyframes/WgUw34Lruyg/149.jpg, raw/tiabtc/keyframes/WgUw34Lruyg/159.jpg
  - 57HpmjvhEwc-P1（1D，setup S_57H_RANGE）：上边缘：盘整区上沿橙色水平线（像素估计 ~87,300–87,500）；触发：如果说它继续盘整，盘整了之后，假突破跌回；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/57HpmjvhEwc/23.jpg
  - cLLX0tRwm1Y-P1（1D，setup S_CLL_RANGE）：上面 / 前面的高点：盘整区上沿橙色水平线（像素估计 ~87,370），平行高点所在；触发：如果说突破了，跌回来；冲一下之后会不会跌回来……如果说跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/cLLX0tRwm1Y/19.jpg, raw/tiabtc/keyframes/cLLX0tRwm1Y/95.jpg
  - ……其余 70 个见 trade_plans.md

### resistance_reject_after_weakness — 阻力处看到颓势再空

- 前提：反弹到阻力。
- 选位：前期小盘整区 VAL（虚线）。
- 触发：阻力处出现颓势（大阴线、看跌吞没、看跌背离），不提前挂单。
- 入场：看到颓势后。
- 出场：POC 一带第一止盈，之后看下方 VAL。
- 失效：未明确说明。
- 样本：计划 35 个，去重后 34 个；周期 1D 14, 1H 13, 15m 1, 4H 3, 1W 1, 小级别 3
- 按他本人：raw triggered_no_exit_given 5, not_triggered 4, unquantifiable 24, retrospective 1, target_level_already_passed_at_publish_stale 1；去重 triggered_no_exit_given 5, not_triggered 4, unquantifiable 24, target_level_already_passed_at_publish_stale 1
- ASSUMED tight：raw n 5, target_first 1, stop_first 3, neither 1；去重 n 5, target_first 1, stop_first 3, neither 1
- ASSUMED wide：raw n 5, target_first 1, neither 1, unquantifiable_wide_no_next_structure 3；去重 n 5, target_first 1, neither 1, unquantifiable_wide_no_next_structure 3
- 例子：
  - EpF7X--bAxs-P1（1D，setup S_VAL_50950_REJECT）：上面的一条虚线 = 之前小小盘整区的 VAL（轴标签 50,950.6）；触发：在阻力处看到颓势（大阴线跌回）；不直接挂单赌阻力；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/EpF7X--bAxs/12.jpg, raw/tiabtc/keyframes/EpF7X--bAxs/133.jpg
  - EpF7X--bAxs-P4（1H，setup S_VAL_50950_REJECT）：POC 一带（红色 POC 线 ~47,530）；触发：做空后跌回 POC 一带；结果（他本人）target_level_already_passed_at_publish_stale；截图 raw/tiabtc/keyframes/EpF7X--bAxs/249.jpg, raw/tiabtc/keyframes/EpF7X--bAxs/577.jpg
  - OcYMI2a5CRU-P3（1D，setup S_OCYM_PARALLEL_HIGHS）：前面这一带的平行高点（蓝色水平线一带，~80,121–80,392，像素估计）；触发：把前面的高点给它突破，然后测试这一带，看看它有没有可能会在这边受到阻碍；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/OcYMI2a5CRU/145.jpg, raw/tiabtc/keyframes/OcYMI2a5CRU/151.jpg
  - xhEVwsPzOuM-P2（1H，setup S_XHE_SECOND_SHORT）：前面的这一带：盘整区间上沿（蓝色水平线 high，像素估计 ~84,390）；触发：如果说它有可能回弹到更高的位置，比如说前面的这一带；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/xhEVwsPzOuM/183.jpg, raw/tiabtc/keyframes/xhEVwsPzOuM/190.jpg, raw/tiabtc/keyframes/xhEVwsPzOuM/198.jpg
  - EXCs-ypVg24-P1（1D，setup S_EXC_S2R）：回抽测试这样的一带 / 支撑转阻力一带：日线橙色水平线（像素估计，轴标签 82,242.1）；触发：目前来说毫无疑问就是受到了阻碍；那么从日线级别的交易考虑；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/EXCs-ypVg24/15.jpg, raw/tiabtc/keyframes/EXCs-ypVg24/128.jpg
  - jiY3DIVSQJY-P4（1D，setup S_JIY_RISING_WEDGE_FALL_BACK_SHORT）：反向趋势线一带（斜线）；触发：如果說來到這邊重新跌回來；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/jiY3DIVSQJY/191.jpg, raw/tiabtc/keyframes/jiY3DIVSQJY/204.jpg
  - ……其余 29 个见 trade_plans.md

### fib_resistance_short — 反弹至 0.618/0.66 阻力做空

- 前提：急跌后的反弹。
- 选位：0.618/0.66 + 框架转变颈线 + 缺口重合。
- 触发：打到该区后跌回。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 32 个，去重后 31 个；周期 1D 15, 1W 2, 4H 3, 1H 9, 小级别 2, 小级别/盘口 1
- 按他本人：raw triggered_no_exit_given 2, not_triggered 10, unquantifiable 19, retrospective 1；去重 triggered_no_exit_given 2, not_triggered 9, unquantifiable 19, retrospective 1
- ASSUMED tight：raw n 2, target_first 1, stop_first 1；去重 n 2, target_first 1, stop_first 1
- ASSUMED wide：raw n 2, unquantifiable_wide_no_next_structure 2；去重 n 2, unquantifiable_wide_no_next_structure 2
- 例子：
  - 8U9E35ECy2I-P1（1D，setup S_FIB_49100_RESIST）：0.618/0.66（图上 0.618≈49,236 / 0.66≈49,007）+ 市场框架转变后的颈线 + 真空缺口；触发：反弹来到 0.618/0.66，打到一下然后再跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/8U9E35ECy2I/189.jpg, raw/tiabtc/keyframes/8U9E35ECy2I/192.jpg
  - cv_vtPJmWtI-P4（1W，setup S_CVVT_B_WAVE_RESIST）：前高一带：周线橙色水平线（像素估计 ~82,807）；或反弹 0.618/0.66（未画出价格）；触发：留意资金费率依然非常高，如果说美股反弹到一个位置也反弹不动了；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/cv_vtPJmWtI/8.jpg, raw/tiabtc/keyframes/cv_vtPJmWtI/208.jpg
  - AaqUQgSNulU-P1（4H，setup S_AAQ_FIB_PRIORHIGH）：0.618/0.66 一带：日线大阴线缺口处画的斐波那契（蓝色带，轴标签 0.66 82,939.7 / 0.618 82,750.0）；前面这一带的高点在其下方（1H 橙色水平线 ~82,003）；触发：如果说它有机会上涨，来到前面这一带的高点的上方，来测试 0.618、0.66，在这边你不用去挂单，那么你要看在这边有没有可能受到阻碍然后跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/AaqUQgSNulU/98.jpg, raw/tiabtc/keyframes/AaqUQgSNulU/111.jpg, raw/tiabtc/keyframes/AaqUQgSNulU/124.jpg
  - AaqUQgSNulU-P2（1H，setup S_AAQ_FIB_PRIORHIGH）：0.618/0.66 一带（蓝色带，轴标签 82,939.7 / 82,750.0）；触发：如果说来到这边，来测试这样一个地方，然后刚好 0.618、0.66 这边，你可以去关注一下，然后在这边受到阻碍；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/AaqUQgSNulU/130.jpg, raw/tiabtc/keyframes/AaqUQgSNulU/138.jpg
  - H12O7Wg3qoc-P1（1D，setup S_H12_FIB_113_REVERSAL_FALL_BACK_NEXT_TARGET）：斐波那契 1.13（绿色水平线 ~73,531，像素估计；口播 1.13）；触发：來到1.13呢通常是一個反轉的位置來到這邊我們發現它跌回來；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/H12O7Wg3qoc/42.jpg, raw/tiabtc/keyframes/H12O7Wg3qoc/53.jpg, raw/tiabtc/keyframes/H12O7Wg3qoc/75.jpg
  - oYcJrATQp28-P1（1D，setup S_OYC_FIB_113_FAKE_BREAK_REVERSAL）：斐波那契 1.13 延伸位（白色水平线 ~73,535，像素估计；口播 1.13）；触发：但是來到1.13這樣的一個延伸位的時候我提醒大家通常1.13或者說1.27是最經常的假突破的反轉點；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oYcJrATQp28/37.jpg, raw/tiabtc/keyframes/oYcJrATQp28/85.jpg
  - ……其余 26 个见 trade_plans.md

### prior_high_reject_short — 

- 样本：计划 10 个，去重后 10 个；周期 1D 4, 1H 2, 现货盘口 2, 4H 2
- 按他本人：raw triggered_no_exit_given 2, not_triggered 3, unquantifiable 5；去重 triggered_no_exit_given 2, not_triggered 3, unquantifiable 5
- ASSUMED tight：raw n 2, stop_first 2；去重 n 2, stop_first 2
- ASSUMED wide：raw n 2, stop_first 1, unquantifiable_wide_no_next_structure 1；去重 n 2, stop_first 1, unquantifiable_wide_no_next_structure 1
- 例子：
  - YTKudTgsqsg-P2（1D，setup S_YTK_TIGER_AREA_RETEST_SELLING_SHORT）：老虎的屁股这一带（前高附近，未报价）；触发：如果說它漲上來再嘗試一下看到這邊如果仍然有拋壓它會馬上的跌回來這個時候我們就可以跟隨趨勢嘗試去做空再度漲上來就止損；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/YTKudTgsqsg/296.jpg
  - YTKudTgsqsg-P4（1H，setup S_YTK_1H_BEARISH_ULTRA_SHORT_SHORT）：前面这个高点（1小时橙色水平线，约 117,877，像素估计）；触发：你可以看到來到這邊然後一小時級別出現了一個看跌然後你在這邊嘗試去做空然後止損放在這個上面；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/YTKudTgsqsg/337.jpg
  - NTBELD9V-04-P1（1D，setup S_NTB_RETEST_THREE_HIGHS_BOX_WATCH_SMALL_TF）：这一带 / 三个临近高点的箱体上沿：蓝色水平线（轴上标签 121,044.0）；触发：我是覺得反彈再度來測試這一帶的時候我們應該留意它的小級別到底在這邊會不會受到阻礙；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/NTBELD9V-04/90.jpg, raw/tiabtc/keyframes/NTBELD9V-04/113.jpg
  - mV8nX8VPPZ0-P3（现货盘口，setup S_MV8_PRIOR_HIGH_70K_SPOT_SELL_WALL）：前高/VAH 附近 69,300–70,000 整数位现货挂单；触发：如果說再度漲到70000附近，這樣的一些單還沒有撤掉的話；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/mV8nX8VPPZ0/334.jpg, raw/tiabtc/keyframes/mV8nX8VPPZ0/345.jpg, raw/tiabtc/keyframes/mV8nX8VPPZ0/353.jpg
  - ZwMtJp7sehM-P4（1D，setup S_ZWM_RANGE_POC_RESIST_PRIOR_HIGH_FAKE_BREAK）：上方最后一个 POC（未给具体价位）；触发：那麼這個地方其實是之前的一個poc；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/ZwMtJp7sehM/544.jpg, raw/tiabtc/keyframes/ZwMtJp7sehM/555.jpg
  - gBaURrIGoLs-P3（4H，setup S_GBA_4H_PRIOR_HIGH_TEST_FAIL_SHORT_SCALP_ON_REBOUND）：前高这一带（轴上蓝色标签 43,936.2）；触发：但是任何時候反彈到這一帶的時候可以去留意看看有沒有小級別的盤口追多那麼在這個地方嘗試去做個短空看看；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/gBaURrIGoLs/135.jpg
  - ……其余 4 个见 trade_plans.md

### sweep_reject_prior_high — 

- 样本：计划 233 个，去重后 228 个；周期 1H 96, 1D 71, 4H 18, 小级别 19, 1W 15, 15m 4, 1D/小级别 1, 1H/15m 1, 1H/盘口 1, 1D/现货盘口 1, 15m/1H 1, 5m 2, 1W/1D 1, 未明确说明 2
- 按他本人：raw target_first 1, triggered_target_given_not_reached 1, triggered_no_exit_given 57, not_triggered 67, unquantifiable 93, retrospective 13, triggered_direction_unclear 1；去重 target_first 1, triggered_target_given_not_reached 1, triggered_no_exit_given 56, not_triggered 65, unquantifiable 91, retrospective 13, triggered_direction_unclear 1
- ASSUMED tight：raw n 61, target_first 10, stop_first 48, neither 3；去重 n 60, target_first 10, stop_first 47, neither 3
- ASSUMED wide：raw n 61, target_first 3, stop_first 5, neither 6, unquantifiable_wide_no_next_structure 47；去重 n 60, target_first 3, stop_first 5, neither 6, unquantifiable_wide_no_next_structure 46
- 例子：
  - lJWoX9goG_g-P3（1H，setup S_LJWO_MULTITOP）：前面的高点：盘整区间上线（蓝色水平线，像素估计 ~84,399–84,437）及上方 0.618/0.66 一带（未能量化）；触发：如果说盘整了之后，再继续往上回抽，把前面的高点给它突破，来到 0.618、0.66 这一带，然后再跌下来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/lJWoX9goG_g/127.jpg, raw/tiabtc/keyframes/lJWoX9goG_g/162.jpg, raw/tiabtc/keyframes/lJWoX9goG_g/168.jpg
  - WNinrjbF_wA-P1（1H，setup S_WNIN_TARGET_LINE）：前面这样一条线 / 目标位：盘整区上沿 high（蓝色水平线，像素估计 ~84,335–84,354）；触发：如果说来到这边一根插针，然后迅速地跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/WNinrjbF_wA/173.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/282.jpg
  - WNinrjbF_wA-P5（1H，setup S_WNIN_HIGHER_GAP）：前面这一带缺口 / 平行高点：上方水平线（像素估计 ~87,199）；触发：那么除非说来到这边，把前面这一带缺口给它补充了之后，又跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/WNinrjbF_wA/282.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/334.jpg
  - A-Ij0gtM334-P2（1D，setup S_AIJ_PARALLEL_HIGH）：上面这一带的高点 / 平行高点（蓝色水平线，像素估计 ~84,313–84,331）；触发：那至于来到这边，突破了，然后跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/A-Ij0gtM334/337.jpg, raw/tiabtc/keyframes/A-Ij0gtM334/375.jpg
  - XqGtGPIMH0Y-P3（1D，setup S_XQG_UPPER_STOPS）：上面的止损：上方 high 一带（蓝色水平线，像素估计 ~84,361），热力图上方止损较多；触发：如果说它之前把前面的低点出现跌破收回，然后再来到上面，把上面的止损打一下，然后结合现在那么高的资金费率；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/XqGtGPIMH0Y/118.jpg
  - LIZNFl7WQsY-P2（1H，setup S_LIZ_UPPER_HIGH）：来到这边：上方平行高点（蓝色水平线，像素估计 ~84,374）；标题'平行高点'；触发：如果说来到这边，做出了假突破跌回；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/LIZNFl7WQsY/150.jpg
  - ……其余 227 个见 trade_plans.md

### pullback_to_gap_short — 

- 样本：计划 48 个，去重后 47 个；周期 4H 7, 1H 26, 1D 12, 小级别 1, 15m 2
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 10, not_triggered 15, unquantifiable 20, stale_already_past_level_at_publish 2；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 9, not_triggered 15, unquantifiable 20, stale_already_past_level_at_publish 2
- ASSUMED tight：raw n 11, stop_first 9, neither 2；去重 n 10, stop_first 8, neither 2
- ASSUMED wide：raw n 11, target_first 2, stop_first 1, neither 3, unquantifiable_wide_no_next_structure 5；去重 n 10, target_first 2, stop_first 1, neither 3, unquantifiable_wide_no_next_structure 4
- 例子：
  - Djd_ZnBKagw-P2（4H，setup S_DJD_GAP_RETEST）：原先一带急跌的缺口 / 前面这一带：4H 橙色水平线（像素估计 ~82,735，与周线'前面这一带' ~82,810 相近）；触发：慢慢的来到这边来测试原先这一带急跌的缺口；如果说它来测试前面的这一带，那么这样子，然后又往下面走的话；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/Djd_ZnBKagw/113.jpg, raw/tiabtc/keyframes/Djd_ZnBKagw/232.jpg
  - zinUNCV30Ew-P2（1H，setup S_ZIN_YELLOW_GAP）：前面的这一带：黄色水平线（像素估计 ~82,966，轴标签 82,985.3）；日线上重叠前一日线开盘价，1H 上刚好是急跌缺口；触发：那么任何时候，回抽测试前面的这一带，我会觉得它会有一定的阻碍在；如果说下一周有没有可能会来测试一下，如果说来测试一下；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/zinUNCV30Ew/349.jpg, raw/tiabtc/keyframes/zinUNCV30Ew/377.jpg
  - csanr9y61tg-P1（4H，setup S_CSAN_GAP_RETEST）：这一带的空缺：上方急跌空缺（已被补足），位于盘整区上沿 high 附近（蓝色水平线，像素估计 ~84,338）；触发：如果说行情跌回来，之前你在重新跌回的时候，你还有一点犹豫，或者说你在睡觉，没有在这个位置去做空，任何时候，回抽测试这一带的空缺时；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/csanr9y61tg/313.jpg, raw/tiabtc/keyframes/csanr9y61tg/329.jpg
  - csanr9y61tg-P4（1H，setup S_CSAN_1H_GAP）：前面的这一带：1H 急跌缺口处的水平线（像素估计 ~82,962–82,983），可再画 0.618 之类位置；触发：如果有反弹来测试前面的这一带，刚好你自己再去画一下什么 0.618 之类的位置，你看一看这些位置有没有可能会来一下，然后跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/csanr9y61tg/550.jpg, raw/tiabtc/keyframes/csanr9y61tg/556.jpg, raw/tiabtc/keyframes/csanr9y61tg/564.jpg
  - rkwyvvPRug4-P2（1H，setup S_RKW_1H_MTOP_NECKLINE_GAP_FAKE_BREAK_SHORT）：M 顶颈线 / 缺口一带（1 小时蓝色水平线，轴上标签 71,546.0；价格未口播）；触发：那麼如果說你在這樣一個關鍵的位置假突破看到尤其是在第三根陰線的時候；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/rkwyvvPRug4/181.jpg, raw/tiabtc/keyframes/rkwyvvPRug4/231.jpg, raw/tiabtc/keyframes/rkwyvvPRug4/255.jpg
  - gR_qt5NEGWg-P3（1H，setup S_GRQ_1H_FILL_HIGHER_GAP_FAKE_BREAK_ADD_SHORT）：上面一带的缺口（1 小时棕色水平线 ~71,537，轴上标签 71,536.6；价格未口播）；触发：如果說它再繼續反彈更多比如說反彈到這邊來補充這一帶的缺口出現假突破然後跌回；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/gR_qt5NEGWg/236.jpg, raw/tiabtc/keyframes/gR_qt5NEGWg/255.jpg, raw/tiabtc/keyframes/gR_qt5NEGWg/286.jpg
  - ……其余 42 个见 trade_plans.md

### rebound_retest_resistance — 

- 样本：计划 60 个，去重后 60 个；周期 1H 20, 1D 26, 4H 7, 1W 1, 15m 3, 1D/1H 1, 盘口/1H 1, 小级别 1
- 按他本人：raw target_first 1, triggered_no_exit_given 6, triggered_target_stale 1, not_triggered 14, unquantifiable 38；去重 target_first 1, triggered_no_exit_given 6, triggered_target_stale 1, not_triggered 14, unquantifiable 38
- ASSUMED tight：raw n 8, target_first 3, stop_first 4, neither 1；去重 n 8, target_first 3, stop_first 4, neither 1
- ASSUMED wide：raw n 8, target_first 1, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 5；去重 n 8, target_first 1, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 5
- 例子：
  - UOcipVSjbMs-P3（1H，setup S_UOC_RANGE_BOTTOM_RETEST）：原先这一带的底部：原盘整区间下沿（蓝色水平线，像素估计 ~80,154）；触发：如果说这边有出现反弹的话；结果（他本人）triggered_target_stale；截图 raw/tiabtc/keyframes/UOcipVSjbMs/417.jpg, raw/tiabtc/keyframes/UOcipVSjbMs/425.jpg
  - H12O7Wg3qoc-P3（1H，setup S_H12_1H_RETEST_PRIOR_AREA_ABOVE_SHORT）：前面这一带的上面 / 这样的一带（价格未口播）；触发：如果說有機會來測試前面這一帶的上面；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/H12O7Wg3qoc/190.jpg, raw/tiabtc/keyframes/H12O7Wg3qoc/207.jpg
  - H12O7Wg3qoc-P6（1D，setup S_H12_RETEST_SWEEP_STOPS_SHORT_CLEAR_STOP）：这边（回抽测试把这一带止损打掉的位置，价格未口播）；触发：如果說有回抽測試那麼也就是說把這一帶的止損給它打掉的話來到這邊的話；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/H12O7Wg3qoc/345.jpg, raw/tiabtc/keyframes/H12O7Wg3qoc/357.jpg
  - JZFowGKvEwU-P3（1D，setup S_JZF_REBOUND_TO_PRIOR_POSITIONS_RESISTANCE_SWEEP_THEN_DOWN）：前面这样的一些位置（价格未口播；图上未确认具体线）；触发：那麼來到前面這樣的一些位置我依然是認為這邊會有強大的阻礙在；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/JZFowGKvEwU/180.jpg, raw/tiabtc/keyframes/JZFowGKvEwU/190.jpg
  - tl_4Mxn0MBs-P1（1D，setup S_TL_DAILY_SUNDAY_FAKE_BREAK_REBOUND_RESIST_SHORT）：前面这个位置（平行高点一带，黄色水平线 ~94,540，像素估计；价格未口播）；触发：或者說哪怕漲得更高一些來到前面這個位置去做一個對稱的1.13的假突破那麼跌回來將會是比較好做空的位置；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/tl_4Mxn0MBs/7.jpg, raw/tiabtc/keyframes/tl_4Mxn0MBs/35.jpg, raw/tiabtc/keyframes/tl_4Mxn0MBs/45.jpg
  - LQSjldjhiqw-P1（1D，setup S_LQS_DAILY_REBOUND_LOWER_HIGH_RESISTANCE_ZONE）：这一带这附近（黄色水平线 ~94,540，像素估计；价格未口播）；触发：那麼反彈的話我個人可能會認為它有可能做出一個更高的低點（口誤：更低的高點）那麼這一帶這附近我會覺得它有比較大的阻礙作用；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/LQSjldjhiqw/15.jpg, raw/tiabtc/keyframes/LQSjldjhiqw/45.jpg
  - ……其余 54 个见 trade_plans.md

### breakdown_retest_short — 

- 样本：计划 40 个，去重后 40 个；周期 1D 11, 1H 18, 1W 1, 4H 2, 小级别 4, 15m 2, 1H/15m 1, 1D/1H 1
- 按他本人：raw triggered_no_exit_given 7, not_triggered 2, unquantifiable 26, stale_already_past_level_at_publish 3, retrospective 2；去重 triggered_no_exit_given 7, not_triggered 2, unquantifiable 26, stale_already_past_level_at_publish 3, retrospective 2
- ASSUMED tight：raw n 8, target_first 4, stop_first 4；去重 n 8, target_first 4, stop_first 4
- ASSUMED wide：raw n 8, stop_first 1, neither 2, unquantifiable_wide_no_next_structure 5；去重 n 8, stop_first 1, neither 2, unquantifiable_wide_no_next_structure 5
- 例子：
  - A_QUreSRFxU-P2（1D，setup S_AQU_BIG_BEAR）：这边 / 测试的一带：橙色水平线（像素估计 ~82,054–82,068）；大阴线彻底跌下来的确认位；触发：如果说看到，有一根比较大的阴线，彻底给它跌下来；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/A_QUreSRFxU/206.jpg, raw/tiabtc/keyframes/A_QUreSRFxU/224.jpg
  - haawGIy-WaU-P3（1D，setup S_HAAW_BIG_BEAR_GAP）：大阴线画出的空缺一带（尚未出现，未量化）；触发：第二种，就是在这边等一等，看有没有可能会出现那种比较大一些的这种阴线，画出一个空缺的样子……然后任何时候回补这一带空缺的时候；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/haawGIy-WaU/405.jpg
  - QSVufMs0p14-P3（1H，setup S_QSV_RETEST_SHORT）：这样的一带：跌破后回抽的位置（1H 橙色水平线，像素估计 ~82,506）；日线前面一带高点线 ~82,717；触发：那么这样的一带，任何时候，再回抽这样的一带的时候；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/QSVufMs0p14/665.jpg, raw/tiabtc/keyframes/QSVufMs0p14/741.jpg
  - XJkEhwUCeIE-P2（1D，setup S_XJK_NARROW）：前面的这条线 / 这样的一条线：橙色水平线（日线、1H 均可见，像素估计 ~82,800），区间下沿约 83,000；触发：你最好就是留意前面的这条线，如果说跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/XJkEhwUCeIE/201.jpg, raw/tiabtc/keyframes/XJkEhwUCeIE/451.jpg
  - Vj1bSVTWN_4-P3（1H，setup S_VJ1_1H_STRUCTURE_SHIFT_RETEST_ADD_SHORT）：这一带（回抽位置，价格未口播）；触发：如果說它沒有來到這邊那麼直接這樣子走出了這種市場框架的轉變那麼任何時候回抽這一帶；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/Vj1bSVTWN_4/225.jpg, raw/tiabtc/keyframes/Vj1bSVTWN_4/234.jpg
  - oYcJrATQp28-P3（1H，setup S_OYC_1H_STRUCTURE_SHIFT_TOUCH_FALL_NOT_STAND）：这一带（1 小时回抽位置，价格未口播）；触发：如果說來這邊摸一下然後迅速往下跌；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oYcJrATQp28/310.jpg, raw/tiabtc/keyframes/oYcJrATQp28/319.jpg
  - ……其余 34 个见 trade_plans.md

## F5_range_fade — 盘整区上下边缘高抛低吸

- 样本：计划 20 个，去重后 18 个；周期 1D 9, 1H 9, 4H 1, 小级别 1
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 4, not_triggered 3, not_triggered_window_incomplete 1, unquantifiable 10, triggered_direction_unclear 1；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 4, not_triggered 2, not_triggered_window_incomplete 1, unquantifiable 9, triggered_direction_unclear 1
- ASSUMED tight：raw n 5, stop_first 5；去重 n 5, stop_first 5
- ASSUMED wide：raw n 5, unquantifiable_wide_no_next_structure 5；去重 n 5, unquantifiable_wide_no_next_structure 5
- 变体：range_edge_fade

### range_edge_fade — 盘整区上下边缘反向（高抛低吸）

- 前提：盘整区形成，画出上下边缘。
- 选位：上边缘常是前期 VAL/VAH，下边缘常是前低/VAL；中间（POC 附近）不做。
- 触发：冲到边缘站不住、跌回或收回。
- 入场：反向（未给价）。
- 出场：未明说（隐含回到 POC）。
- 失效：站稳突破边缘。
- 样本：计划 20 个，去重后 18 个；周期 1D 9, 1H 9, 4H 1, 小级别 1
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 4, not_triggered 3, not_triggered_window_incomplete 1, unquantifiable 10, triggered_direction_unclear 1；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 4, not_triggered 2, not_triggered_window_incomplete 1, unquantifiable 9, triggered_direction_unclear 1
- ASSUMED tight：raw n 5, stop_first 5；去重 n 5, stop_first 5
- ASSUMED wide：raw n 5, unquantifiable_wide_no_next_structure 5；去重 n 5, unquantifiable_wide_no_next_structure 5
- 例子：
  - BvTXZoX9uXk-P2（1D，setup S_BVTX_RANGE_HIGH_FADE）：大盘整区上边缘（矩形上沿，轴标签 51,100.0）= 之前的 VAL；下边缘 40,769.5；触发：情绪上来往上冲到上边缘但站不住、跌回来；结果（他本人）not_triggered_window_incomplete；截图 raw/tiabtc/keyframes/BvTXZoX9uXk/209.jpg, raw/tiabtc/keyframes/BvTXZoX9uXk/389.jpg
  - Due33Vdc4fU-P1（1D，setup S_DUE_RANGE_EDGES）：盘整区上边缘 = 虚线 VAL（轴标签 50,950.6）；下边缘为前面一带低点（指向 12-05 低点一带 ~40,800，未画线）；触发：守好这两条线（未给具体触发）；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/Due33Vdc4fU/47.jpg, raw/tiabtc/keyframes/Due33Vdc4fU/50.jpg
  - Due33Vdc4fU-P2（1H，setup S_DUE_RANGE_EDGES）：上边缘 VAH = 虚线 50,950.6；下边缘 VAL = 蓝色下沿 ~44,940；POC 红色 ~47,525；触发：来到 VAH 和 VAL 这样一些位置，考虑做反向；POC 附近尽量少交易；结果（他本人）triggered_target_given_not_reached；截图 raw/tiabtc/keyframes/Due33Vdc4fU/255.jpg, raw/tiabtc/keyframes/Due33Vdc4fU/219.jpg
  - 57HpmjvhEwc-P4（1H，setup S_57H_RANGE）：下方 / 下边缘（像素估计 ~82,780），VAL 一带；触发：也就是说，只要是没有突破，只要是没有跌破，那么来到下方的时候；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/57HpmjvhEwc/601.jpg
  - rAXyv3Vtm7U-P4（1H，setup S_RAX_RANGE）：下面：盘整区下沿（1H 像素估计 ~82,900）；触发：如果说你要去做一些盘整区的短线交易，那么依然就是高抛低吸，也就是说来到下面的时候呢；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/rAXyv3Vtm7U/178.jpg
  - rAXyv3Vtm7U-P5（1H，setup S_RAX_RANGE）：上面：盘整区上沿（1H 像素估计 ~87,400）；触发：来到上面的时候；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/rAXyv3Vtm7U/178.jpg
  - ……其余 14 个见 trade_plans.md

## F6_breakdown_continuation — 跌破支撑/收回失败后继续下行（方向判断）

- 样本：计划 302 个，去重后 292 个；周期 1H 89, 1D 152, 1W 20, 15m 10, 4H 20, 小级别 5, 1D/1H 4, 小级别/1H 1, 小级别/盘口 1
- 按他本人：raw target_first 2, triggered_target_given_not_reached 3, triggered_no_exit_given 68, not_triggered 22, unquantifiable 191, stale_already_past_level_at_publish 12, retrospective 3, triggered_direction_unclear 1；去重 target_first 2, triggered_target_given_not_reached 3, triggered_no_exit_given 64, not_triggered 22, unquantifiable 185, stale_already_past_level_at_publish 12, retrospective 3, triggered_direction_unclear 1
- ASSUMED tight：raw n 73, target_first 22, stop_first 49, neither 2；去重 n 69, target_first 21, stop_first 46, neither 2
- ASSUMED wide：raw n 73, target_first 7, stop_first 17, neither 26, unquantifiable_wide_no_next_structure 23；去重 n 69, target_first 7, stop_first 14, neither 25, unquantifiable_wide_no_next_structure 23
- 变体：breakdown_continuation, breakout_retest_fail_short

### breakdown_continuation — 跌破支撑后继续下行（方向判断）

- 前提：价格在支撑、区间下沿或回踩区附近。
- 选位：前低、小盘整区下沿、缺口+0.618 区域下沿、平行低点。
- 触发：跌破且没有强势支撑或没有收回。
- 入场：方向判断，未给入场。
- 出场：目标常为下一个前低或下方 VAL。
- 失效：跌破后收回。
- 样本：计划 261 个，去重后 252 个；周期 1H 75, 1D 136, 1W 18, 4H 17, 小级别 4, 15m 7, 1D/1H 3, 小级别/1H 1
- 按他本人：raw target_first 2, triggered_target_given_not_reached 3, triggered_no_exit_given 62, not_triggered 14, unquantifiable 167, stale_already_past_level_at_publish 11, retrospective 1, triggered_direction_unclear 1；去重 target_first 2, triggered_target_given_not_reached 3, triggered_no_exit_given 58, not_triggered 14, unquantifiable 162, stale_already_past_level_at_publish 11, retrospective 1, triggered_direction_unclear 1
- ASSUMED tight：raw n 67, target_first 21, stop_first 44, neither 2；去重 n 63, target_first 20, stop_first 41, neither 2
- ASSUMED wide：raw n 67, target_first 7, stop_first 15, neither 24, unquantifiable_wide_no_next_structure 21；去重 n 63, target_first 7, stop_first 12, neither 23, unquantifiable_wide_no_next_structure 21
- 例子：
  - 8uXNmjLIVtg-P2（1H，setup S_PRIORLOW_43500）：前面这一带低点（白色水平线 43,625.2）；触发：仍在这一带下方，没有大阳线拉回去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/8uXNmjLIVtg/217.jpg
  - 8uXNmjLIVtg-P4（1H，setup S_PRIORLOW_43500）：前面的低点（白色水平线 43,625.2）；触发：没有把前面低点迅速翻转上去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/8uXNmjLIVtg/466.jpg
  - rbq7D3gCN50-P2（1H，setup S_RBQ_BREAK_PRIOR_LOW）：前面这一带（小盘整区下沿 = VAL，蓝色下沿 ~43,994）；目标下方 VAL 一带 43,000–44,000；触发：盘整后（上冲受阻或直接）把前面这一带跌破；结果（他本人）triggered_target_given_not_reached；截图 raw/tiabtc/keyframes/rbq7D3gCN50/136.jpg, raw/tiabtc/keyframes/rbq7D3gCN50/152.jpg
  - 5eRw7dzcrFg-P3（1H，setup S_PARALLEL_57350）：平行低点 57,360 附近；触发：只是下来碰一下，丝毫没有收回迹象；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/5eRw7dzcrFg/398.jpg
  - dG5H0wVtx9s-P2（1H，setup S_GAP_FIB_58800）：缺口 + 0.618/0.66 区域下沿；触发：来到这边直接贯穿下来，没有任何强势支撑；结果（他本人）target_first；截图 raw/tiabtc/keyframes/dG5H0wVtx9s/146.jpg, raw/tiabtc/keyframes/dG5H0wVtx9s/174.jpg
  - ZIsmFmfH3b0-P2（1H，setup S_ZISM_1H_GAP_BREAK）：1H 一带低点：蓝色水平线（像素估计 ~58,717）；触发：来到这边跌破了，慢慢的没有着急收回去；结果（他本人）target_first；截图 raw/tiabtc/keyframes/ZIsmFmfH3b0/219.jpg, raw/tiabtc/keyframes/ZIsmFmfH3b0/232.jpg
  - ……其余 255 个见 trade_plans.md

### breakout_retest_fail_short — 

- 样本：计划 41 个，去重后 40 个；周期 1H 14, 15m 3, 1D 16, 4H 3, 1W 2, 1D/1H 1, 小级别/盘口 1, 小级别 1
- 按他本人：raw triggered_no_exit_given 6, not_triggered 8, unquantifiable 24, stale_already_past_level_at_publish 1, retrospective 2；去重 triggered_no_exit_given 6, not_triggered 8, unquantifiable 23, stale_already_past_level_at_publish 1, retrospective 2
- ASSUMED tight：raw n 6, target_first 1, stop_first 5；去重 n 6, target_first 1, stop_first 5
- ASSUMED wide：raw n 6, stop_first 2, neither 2, unquantifiable_wide_no_next_structure 2；去重 n 6, stop_first 2, neither 2, unquantifiable_wide_no_next_structure 2
- 例子：
  - WNinrjbF_wA-P2（1H，setup S_WNIN_TARGET_LINE）：突破回踩的位置：目标位 / 盘整区上沿 high（像素估计 ~84,340）；触发：但如果说来到这边回踩，然后这样子，然后再跌下来；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/WNinrjbF_wA/189.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/195.jpg
  - WNinrjbF_wA-P3（15m，setup S_WNIN_TARGET_LINE）：这个下面：突破的目标位 / 盘整区上沿（蓝色水平线，像素估计 ~84,361）；触发：如果说它再度地回踩，一、二、三、四，再回踩那么多次的话，你就可以去做好做空的准备；一旦它开盘、收盘都在这个下面，有一根一小时级别的 K 线；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/WNinrjbF_wA/218.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/239.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/251.jpg
  - icSVcuTxH8s-P2（1H，setup S_ICS_1H_DESC_TRENDLINE_FAKE_BREAK_FALLBACK_SHORT）：下降趋势线（斜线，非水平价位）；触发：那麼只要是跌回來這邊都是非常好的做空的機會；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/icSVcuTxH8s/75.jpg, raw/tiabtc/keyframes/icSVcuTxH8s/84.jpg, raw/tiabtc/keyframes/icSVcuTxH8s/105.jpg
  - 1h8GwbwC8to-P3（1D，setup S_1H8_RETEST_FAIL_LIKE_2022_CONTINUE_DOWN）：这边（前面低点，蓝色水平线 ~80,600）；触发：我會認為只要是跌下來之後沒有站上去那麼依然是一個看空為主它有可能還會繼續下跌；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/1h8GwbwC8to/165.jpg, raw/tiabtc/keyframes/1h8GwbwC8to/181.jpg, raw/tiabtc/keyframes/1h8GwbwC8to/211.jpg
  - 0ygT4SNtnNM-P3（1D，setup S_0YG_PULLBACK_LONGS_THEN_DROP_SHORT）：回踩这边（前面高点蓝色线 96,777.0 一带）；触发：如果說回踩這邊……發現很多的人做多結果反彈反彈結果又掉下來了；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/0ygT4SNtnNM/323.jpg, raw/tiabtc/keyframes/0ygT4SNtnNM/329.jpg
  - LcX3kFd4kAY-P5（1H，setup S_LCX_1H_PRIOR_HIGH_BREAK_FALLBACK_SHORT_BELOW_LINE）：这条线/前面这一带的高点：蓝色水平线 ~94,560（像素估计）；触发：但如果說前面的這一帶的高點給它跌破了然後跌回到這樣一個位置……只要是守住這條線沒有站回來；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/LcX3kFd4kAY/165.jpg
  - ……其余 35 个见 trade_plans.md

## F7_exit_target_management — 出场/止盈管理

- 样本：计划 64 个，去重后 64 个；周期 1H 28, 1D 26, 4H 5, 15m 2, 小级别 1, 1W 1, 5m 1
- 按他本人：raw triggered_no_exit_given 1, unquantifiable 34, stale_already_past_level_at_publish 5, retrospective 5, target_level_reached 9, target_level_not_reached 6, target_level_already_passed_at_publish_stale 2, triggered_direction_unclear 2；去重 triggered_no_exit_given 1, unquantifiable 34, stale_already_past_level_at_publish 5, retrospective 5, target_level_reached 9, target_level_not_reached 6, target_level_already_passed_at_publish_stale 2, triggered_direction_unclear 2
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, neither 1；去重 n 1, neither 1
- 变体：target_takeprofit_at_support, exit_on_engulf_of_strength_candle

### target_takeprofit_at_support — 下方 VAL/前低作为空单止盈

- 前提：持有空单。
- 选位：下方 VAL，若与前低重合更重要。
- 触发：价格到达。
- 入场：不适用。
- 出场：阶段止盈或完全止盈。
- 失效：不适用。
- 样本：计划 50 个，去重后 50 个；周期 1H 21, 1D 22, 15m 2, 4H 3, 1W 1, 5m 1
- 按他本人：raw unquantifiable 23, stale_already_past_level_at_publish 4, retrospective 5, target_level_reached 9, target_level_not_reached 6, target_level_already_passed_at_publish_stale 2, triggered_direction_unclear 1；去重 unquantifiable 23, stale_already_past_level_at_publish 4, retrospective 5, target_level_reached 9, target_level_not_reached 6, target_level_already_passed_at_publish_stale 2, triggered_direction_unclear 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - 8U9E35ECy2I-P2（1H，setup S_VAL_LOW_45500）：下面的 VAL（蓝色下沿 ~45,616），目前 VAL 就在前低附近；触发：慢慢往下跌到下面的 VAL；结果（他本人）target_level_reached；截图 raw/tiabtc/keyframes/8U9E35ECy2I/294.jpg, raw/tiabtc/keyframes/8U9E35ECy2I/297.jpg
  - A_QUreSRFxU-P3（1D，setup S_AQU_SHORT_EXIT）：0.618、0.66 这样的位置（画面未能量化）；触发：如果说回调到，比如说 0.618、0.66 这样的位置；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/A_QUreSRFxU/206.jpg
  - H12O7Wg3qoc-P4（1D，setup S_H12_POC_FIRST_TAKEPROFIT_SHORT）：盘整区间的 POC（价格未口播，未在图上核实到标签）；触发：那麼在這樣的一些盤整區間的比如說POC啊什麼的去做一些止盈比如說在這邊你可以做個第一止盈是沒有問題的；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/H12O7Wg3qoc/238.jpg, raw/tiabtc/keyframes/H12O7Wg3qoc/251.jpg
  - 6O7_21V06v4-P3（1H，setup S_6O7_REBOUND_TWO_TARGETS_HARMONIC）：原先的这一带 / 前面的这里（小高点，重叠盘整后急跌的缺口；图上蓝色水平线标签 ~91,208.5 一带，像素/标签估计；价格未口播）；触发：那麼如果說這邊得到了反彈的機會它會反彈到什麼位置呢當然我們有兩個小小的目標位；结果（他本人）target_level_not_reached；截图 raw/tiabtc/keyframes/6O7_21V06v4/108.jpg, raw/tiabtc/keyframes/6O7_21V06v4/117.jpg, raw/tiabtc/keyframes/6O7_21V06v4/126.jpg
  - oN6RX4HSvKE-P6（1D，setup S_ON6_SHORT_SMALL_TP_HOLD_REST）：一些关键的位置（价格未口播）；触发：那麼如果說做空的話來到一些關鍵的位置做一個小小的止盈之後持有剩下的倉位看它最後能夠去到哪裡；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/oN6RX4HSvKE/465.jpg
  - qhIjRjsyJZA-P4（1D，setup S_QHI_FIRST_TP_PROTECTIVE_STOP）：这一带（前面低点一带，紫色水平线 ~89,500，像素估计）；触发：然後目前來到這邊我個人是覺得來到這一帶你可以做一個第一止盈；结果（他本人）target_level_reached；截图 raw/tiabtc/keyframes/qhIjRjsyJZA/235.jpg, raw/tiabtc/keyframes/qhIjRjsyJZA/248.jpg
  - ……其余 44 个见 trade_plans.md

### exit_on_engulf_of_strength_candle — 强势大阳线被吞没则离场

- 前提：反弹中。
- 选位：1H 大阳线实体。
- 触发：大阳线被彻底吞没且无反弹。
- 入场：不适用。
- 出场：多头先走。
- 失效：不适用。
- 样本：计划 14 个，去重后 14 个；周期 1H 7, 1D 4, 4H 2, 小级别 1
- 按他本人：raw triggered_no_exit_given 1, unquantifiable 11, stale_already_past_level_at_publish 1, triggered_direction_unclear 1；去重 triggered_no_exit_given 1, unquantifiable 11, stale_already_past_level_at_publish 1, triggered_direction_unclear 1
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, neither 1；去重 n 1, neither 1
- 例子：
  - 6KTpAlCYLtA-P6（1H，setup S_6KTP_ENGULF_EXIT）：反弹中的 1H 大阳线实体（非价位线）；触发：1H 大阳线被彻底吞没且没有有效反弹；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6KTpAlCYLtA/536.jpg
  - 3g0B6_Oapks-P4（1D，setup S_3G0_BREAKOUT_FAIL_ENGULF_STOP_OUT）：突破的下降趋势线（斜线）；触发：如果說它來到這邊之後是一個假突破然後往下面跌；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/3g0B6_Oapks/225.jpg, raw/tiabtc/keyframes/3g0B6_Oapks/255.jpg
  - RQ3KxYhLsEc-P5（4H，setup S_RQ3_EXISTING_SHORT_STOP_ON_STAND_ABOVE）：这条线附近（价格未口播）；触发：那麼站上去還是果斷的止損比較好；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/RQ3KxYhLsEc/204.jpg, raw/tiabtc/keyframes/RQ3KxYhLsEc/214.jpg
  - PqbpptSmfDQ-P3（1H，setup S_PQB_ELEVATOR_NO_MOVE_EXIT）：不适用（持仓管理）；触发：如果說你持有這樣一個倉位，發現一天之後它仍然在這裡，我建議你就原價離場算了；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/PqbpptSmfDQ/101.jpg
  - Kq8WlMu6UkE-P3（1H，setup S_KQW_1H_BACK_BELOW_100K_TAKE_PROFIT_HALF_NO_CATCH_KNIFE）：10 万：口播；画面蓝色水平线 99,950；触发：但是如果說它重新跌回10萬以下，我會考慮止盈至少一半的多頭倉位；结果（他本人）stale_already_past_level_at_publish；截图 raw/tiabtc/keyframes/Kq8WlMu6UkE/82.jpg, raw/tiabtc/keyframes/Kq8WlMu6UkE/105.jpg, raw/tiabtc/keyframes/Kq8WlMu6UkE/113.jpg
  - pY0k3UFanFs-P5（小级别，setup S_PY0_SHORT_CANDLES_NOT_BEARISH_ENOUGH_NEED_ENGULF）：TP2 附近：未报价；触发：我想要看到的頹勢是什麼呢，就是就來到這邊有比較大的陰線看跌吞沒，然後跌破，比如說市場框架急速的轉變；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/pY0k3UFanFs/405.jpg, raw/tiabtc/keyframes/pY0k3UFanFs/418.jpg, raw/tiabtc/keyframes/pY0k3UFanFs/431.jpg
  - ……其余 8 个见 trade_plans.md

## F8_bias_filter_scenario — 非入场计划：方向偏向、不做的过滤、情景描述

- 样本：计划 1381 个，去重后 1340 个；周期 1D 712, 4H 66, 1H 321, 1W 153, 15m 10, 小级别 34, 1m 1, 1D/4H 2, 期货1H 1, USDT.D 1, 现货盘口 5, 1W/1D 18, 1H/4H 2, 盘口 5, 现货/合约 1, 1H/盘口 14, 1D/1H 2, 1H/1D 2, 1D/盘口 9, 15m/1H 1, 1D/1W 2, 1D/资金费率 1, 盘口/1H 2, 4H/盘口 1, 小级别/盘口 2, 1M 1, 4H/1H 1, 期货1D 4, 期货 2, 5m 1, 未明确说明 3, 资金费率 1
- 按他本人：raw triggered_no_exit_given 6, triggered_target_stale 2, not_triggered 6, unquantifiable 1071, stale_already_past_level_at_publish 5, retrospective 18, filter_not_a_trade 254, target_level_reached 6, target_level_not_reached 6, triggered_direction_unclear 7；去重 triggered_no_exit_given 6, triggered_target_stale 1, not_triggered 6, unquantifiable 1037, stale_already_past_level_at_publish 5, retrospective 18, filter_not_a_trade 248, target_level_reached 6, target_level_not_reached 6, triggered_direction_unclear 7
- ASSUMED tight：raw n 8, target_first 2, stop_first 6；去重 n 7, target_first 2, stop_first 5
- ASSUMED wide：raw n 8, stop_first 3, neither 1, unquantifiable_wide_no_next_structure 4；去重 n 7, stop_first 2, neither 1, unquantifiable_wide_no_next_structure 4
- 变体：volume_dominance_bias, orderflow_divergence, no_trade_filter, scenario_only, scenario_short_medium

### volume_dominance_bias — 成交量主导判断方向（非价位计划）

- 前提：盘整。
- 选位：不选价位，看阳线/阴线成交量谁主导（日线、1H、15m 分别看）。
- 触发：阳线放量主导，或阴线缩量。
- 入场：偏多（未给价）。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 81 个，去重后 81 个；周期 1H 4, 1D 54, 15m 1, 1W 14, 小级别 1, USDT.D 1, 盘口 2, 现货盘口 2, 1W/1D 2
- 按他本人：raw unquantifiable 80, retrospective 1；去重 unquantifiable 80, retrospective 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - VB0oLGn7cTo-P2（1H，setup S_VB0_VCP）：无特定价位；回落过程阴线成交量；触发：下跌时阴线成交量非常小（VCP）；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/VB0oLGn7cTo/235.jpg
  - 7jeesXFnqcA-P1（1D，setup S_7JEE_VOL_LONG）：无特定价位；日线阴线成交量；触发：交易日连续两天几乎没有阴线；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/7jeesXFnqcA/181.jpg
  - 6ziBAWGwa7o-P1（1D，setup S_6ZI_DAILY_VOL_LONG）：无特定价位；看日线成交量中阳线/阴线的主导关系；触发：日线出现阳线主导、阴线弱的量能特征；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6ziBAWGwa7o/70.jpg, raw/tiabtc/keyframes/6ziBAWGwa7o/99.jpg
  - 6ziBAWGwa7o-P3（15m，setup S_6ZI_15M_VOL_LONG）：无特定价位；看 15m 阴线/阳线成交量；触发：15m 阴线一直没什么量、阳线比前面多；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6ziBAWGwa7o/302.jpg, raw/tiabtc/keyframes/6ziBAWGwa7o/319.jpg
  - kA_I1joliVM-P1（1W，setup S_KA_WEEKLY_HUGE_VOLUME_RANGE_BIAS_DOWN）：下面（前面低点一带，蓝色水平线轴上标签 59,900.7；价格未在此处口播）；触发：也就是說我還是認為它有可能盤整了之後還是會選擇往下走；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/kA_I1joliVM/26.jpg, raw/tiabtc/keyframes/kA_I1joliVM/45.jpg
  - P8G4rL6R7KE-P1（1D，setup S_P8G_DAILY_HUGE_VOLUME_SLOW_RISE_RANGE_THEN_TREND）：不适用（巨量）；触发：日線級別我在這邊看到了它是放出了巨量然後可能單邊下跌要緩一緩進入一個緩緩上升的盤整；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/P8G4rL6R7KE/7.jpg, raw/tiabtc/keyframes/P8G4rL6R7KE/59.jpg
  - ……其余 75 个见 trade_plans.md

### orderflow_divergence — 盘口背离

- 前提：盘整区内方向无序。
- 选位：不选价位。
- 触发：盘口出现明显看跌或看涨背离。
- 入场：未给价。
- 出场：未明确说明。
- 失效：未明确说明。
- 样本：计划 107 个，去重后 106 个；周期 1H 49, 1D 20, 1W 3, 15m 2, 4H 4, 小级别 4, 1m 1, 1D/4H 1, 盘口 1, 1H/盘口 11, 现货盘口 1, 1D/资金费率 1, 盘口/1H 1, 1D/盘口 7, 4H/盘口 1
- 按他本人：raw triggered_no_exit_given 1, unquantifiable 97, retrospective 7, triggered_direction_unclear 2；去重 triggered_no_exit_given 1, unquantifiable 96, retrospective 7, triggered_direction_unclear 2
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, unquantifiable_wide_no_next_structure 1；去重 n 1, unquantifiable_wide_no_next_structure 1
- 例子：
  - EpF7X--bAxs-P3（1H，setup S_EPF_DIVERGENCE）：盘整区内，无特定价位；触发：盘口突然出现明显看跌背离 / 之后出现看涨背离；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/EpF7X--bAxs/267.jpg
  - wTQ3Su98HFk-P3（1H，setup S_WTQ_ORDERFLOW_SHORT）：无特定价位；看盘口是否出现情绪化追空；触发：盘整更多时间，盘口出现情绪化的追空迹象；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/wTQ3Su98HFk/283.jpg
  - rQCKlkTRrzI-P3（1H，setup S_RQC_CONTRACT_COND）：无特定价位；看小级别大阳线与资金费率；触发：小级别出现大阳线，而且资金费率不断不断地往下降；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rQCKlkTRrzI/435.jpg
  - SQ8i1FXQ3lk-P6（1D，setup S_SQ8_FUNDING_TURN_POSITIVE_DIVERGENCE_DROP）：未指明价位；触发：這邊的資金費率這個負的情況會給它消耗掉變成正的那麼有可能就會出現比較順暢的下跌；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/SQ8i1FXQ3lk/537.jpg, raw/tiabtc/keyframes/SQ8i1FXQ3lk/547.jpg
  - rKO11VtS1dE-P4（1H，setup S_RKO_1H_OI_CVD_DIVERGENCE_WATCH）：1 小时级别的高点（价格未口播）；触发：如果出現這邊更多的人做多價格卻還是沒有往上走；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rKO11VtS1dE/134.jpg, raw/tiabtc/keyframes/rKO11VtS1dE/151.jpg
  - F5UjEPPIEiI-P2（1H，setup S_F5U_OI_UP_CVD_DOWN_SHORTS_TRAPPED_GOOD）：盘口持仓量与 CVD（指标，无价格）；触发：這邊的持倉其實有一個小小的增長然後CVD是往下走的這還算是一個比較好的情況；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/F5UjEPPIEiI/65.jpg, raw/tiabtc/keyframes/F5UjEPPIEiI/75.jpg
  - ……其余 101 个见 trade_plans.md

### no_trade_filter — 不做的条件（过滤）

- 前提：关键位未站回、盘整中间段、资金费率极端、离止盈空间小等。
- 选位：相关关键位或区间中段。
- 触发：满足“不做”的状态。
- 入场：不做/不追。
- 出场：不适用。
- 失效：不适用。
- 样本：计划 392 个，去重后 376 个；周期 1D 200, 1H 130, 4H 20, 1W 14, 小级别 10, 15m 2, 现货盘口 1, 1W/1D 2, 1H/盘口 3, 1H/1D 1, 1H/4H 1, 1D/盘口 1, 盘口/1H 1, 盘口 2, 小级别/盘口 2, 4H/1H 1, 期货1D 1
- 按他本人：raw triggered_no_exit_given 1, unquantifiable 136, retrospective 1, filter_not_a_trade 254；去重 triggered_no_exit_given 1, unquantifiable 126, retrospective 1, filter_not_a_trade 248
- ASSUMED tight：raw n 1, stop_first 1；去重 n 1, stop_first 1
- ASSUMED wide：raw n 1, stop_first 1；去重 n 1, stop_first 1
- 例子：
  - BvTXZoX9uXk-P4（1D，setup S_BVTX_MID_NO_TRADE）：盘整区中间段（上下边缘之间）；触发：价格处于盘整区中间段；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/BvTXZoX9uXk/268.jpg
  - tDNxi6LLqeE-P4（1D，setup S_TDN_NO_SHORT_LOW）：下方（区间下部）；触发：价格来到下方；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/tDNxi6LLqeE/315.jpg
  - 0NxKbDNBgvQ-P3（1H，setup S_0NX_NO_SHORT）：无特定价位；触发：没有看到任何颓势；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/0NxKbDNBgvQ/500.jpg
  - bXqo_8SGE8Q-P3（1H，setup S_BXQO_TRENDLINE）：上升趋势线（斜线，非水平价位）；触发：资金费率打到负的；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/bXqo_8SGE8Q/797.jpg, raw/tiabtc/keyframes/bXqo_8SGE8Q/819.jpg
  - er3v9YhOF_Y-P1（1D，setup S_LREP_55100_RECLAIM）：之前的低点：蓝色水平线（轴标签 55,100.0），这条线非常清晰；触发：没有重新站回这条线（之前低点）；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/er3v9YhOF_Y/11.jpg, raw/tiabtc/keyframes/er3v9YhOF_Y/69.jpg
  - lREP22mf4nQ-P2（1H，setup S_LREP_55100_RECLAIM）：55,000 一带支撑阻力互换位（轴标签 55,100.0）；触发：没有站回这条线 / 除非能站上 55,000 一带；结果（他本人）filter_not_a_trade；截图 raw/tiabtc/keyframes/lREP22mf4nQ/148.jpg, raw/tiabtc/keyframes/lREP22mf4nQ/171.jpg
  - ……其余 386 个见 trade_plans.md

### scenario_only — 情景描述（非交易计划）

- 前提：历史类比或未来情景。
- 选位：未报价或仅目标位。
- 触发：无明确触发。
- 入场：非入场计划。
- 出场：仅目标位时记录是否到达。
- 失效：不适用。
- 样本：计划 778 个，去重后 754 个；周期 4H 42, 1H 136, 1W 117, 1D 425, 小级别 19, 15m 5, 期货1H 1, 1W/1D 14, 现货/合约 1, 1D/4H 1, 1D/1H 2, 15m/1H 1, 1H/1D 1, 1D/1W 1, 1D/盘口 1, 1M 1, 期货1D 3, 现货盘口 1, 期货 2, 5m 1, 未明确说明 2, 资金费率 1
- 按他本人：raw triggered_no_exit_given 4, triggered_target_stale 2, not_triggered 6, unquantifiable 735, stale_already_past_level_at_publish 5, retrospective 9, target_level_reached 6, target_level_not_reached 6, triggered_direction_unclear 5；去重 triggered_no_exit_given 4, triggered_target_stale 1, not_triggered 6, unquantifiable 712, stale_already_past_level_at_publish 5, retrospective 9, target_level_reached 6, target_level_not_reached 6, triggered_direction_unclear 5
- ASSUMED tight：raw n 6, target_first 2, stop_first 4；去重 n 5, target_first 2, stop_first 3
- ASSUMED wide：raw n 6, stop_first 2, neither 1, unquantifiable_wide_no_next_structure 3；去重 n 5, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 3
- 例子：
  - tDNxi6LLqeE-P3（4H，setup S_TDN_49000_BEARFLAG）：49,000：POC/VAH 一带、原先 M 头突破回踩的颈线、前高上方流动性；触发：49,000 一带没有受到阻碍，走出逐步反弹形态（熊旗）；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/tDNxi6LLqeE/99.jpg
  - EpF7X--bAxs-P2（1H，setup S_EPF_LOWER_VAL_44600）：下面一带盘整区间的 VAL（蓝色下沿，图上打叉 ~44,752；口播 44,600 左右）；触发：无序盘整之后再来到这边（未给触发）；结果（他本人）target_level_reached；截图 raw/tiabtc/keyframes/EpF7X--bAxs/249.jpg, raw/tiabtc/keyframes/EpF7X--bAxs/340.jpg
  - bXqo_8SGE8Q-P1（1W，setup S_BXQO_RETEST_PRIOR_AREA）：前面这一带（历史类比中的前期位置，未报价）；触发：反弹测试前面这一带，没站上再下跌；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/bXqo_8SGE8Q/324.jpg
  - QHT0btdfohk-P3（1D，setup S_QHT_BOTTOM_FUNDING）：底部盘整区（仅画面，未能量化）；触发：跌到下面出现一段时间盘整区，出现负的资金费率；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/QHT0btdfohk/660.jpg
  - hN5RlYW53nE-P4（1W，setup S_HN5_BOTTOM_FUNDING）：无特定价位；看资金费率与价格无聊程度；触发：走入一段时间非常负的资金费率，且价格非常无聊；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/hN5RlYW53nE/761.jpg
  - rQCKlkTRrzI-P4（1D，setup S_RQC_GAP_DCA）：下面的平行高点 / 大的空缺一带：日线橙色水平线（像素估计 ~57,106）；触发：在这样的位置回补缺口，甚至没撑住测试前低；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rQCKlkTRrzI/408.jpg, raw/tiabtc/keyframes/rQCKlkTRrzI/477.jpg
  - ……其余 772 个见 trade_plans.md

### scenario_short_medium — 

- 样本：计划 23 个，去重后 23 个；周期 1D 13, 1W 5, 1H/4H 1, 1D/1W 1, 1H 2, 未明确说明 1
- 按他本人：raw unquantifiable 23；去重 unquantifiable 23
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - rAXyv3Vtm7U-P6（1D，setup S_RAX_RANGE）：这边（上沿）假突破跌回 / 这边（下沿）彻底跌破；触发：要么呢这边假突破跌回，要么呢这边彻底地给它跌破，开盘收盘都在这个下面；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/rAXyv3Vtm7U/178.jpg
  - kA_I1joliVM-P4（1W，setup S_KA_PRIOR_LOW_59000_REVISIT_MONTHS）：前面这一个低点（口播 59,000；蓝色水平线轴上标签 59,900.7）；触发：我會認為前面這一個低點可能會在幾個月的時間內給人一種感覺非常的遺憾當時跌到了59,000啊；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/kA_I1joliVM/315.jpg, raw/tiabtc/keyframes/kA_I1joliVM/382.jpg
  - iNlX_CosApM-P3（1D，setup S_INL_DRAWN_LINE_74456_BOTTOM_WATCH_AFTER_BORING）：这边画的一条线（蓝色水平线，轴上蓝色标签 74,456.2；价格未口播）；触发：那麼等到它無聊之後再往下面跌甚至再往下面跌跌到大概我有在這邊畫一條線；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/iNlX_CosApM/232.jpg, raw/tiabtc/keyframes/iNlX_CosApM/244.jpg
  - ttUAgovDasg-P3（1D，setup S_TTU_DRAWN_LINE_BOTTOM_WATCH_TOO_EARLY）：最近行情更新中一再画的一条线（价格未口播，本视频画面中未能确认该线）；触发：那麼在這一帶我會看一看是不是可以抄底了目前來說大級別的抄底還真的是有一點早；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/ttUAgovDasg/163.jpg, raw/tiabtc/keyframes/ttUAgovDasg/170.jpg
  - jKWeWY-aqeY-P2（1D，setup S_JKW_SHORT_TERM_UP_MIDLONG_SHORT_HIGHER）：更高的位置（未报价）；触发：短線來說我是覺得有一個上漲的預期但中長線來說我個人是覺得可以考慮去布局一些空頭的倉位尤其是它漲到更高的位置；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/jKWeWY-aqeY/165.jpg
  - QmYtzvdkXDE-P6（1D，setup S_QMY_SHORT_LONG_LONG_SHORT_BIAS）：未涉及具体价位；触发：反倒認為長線來說有可能是空的方向短線來說可能比如說有一些反彈那麼是短多長空；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/QmYtzvdkXDE/735.jpg
  - ……其余 17 个见 trade_plans.md

## F9_breakout_continuation_long — 突破关键位后站稳/不跌回，顺势做多

- 样本：计划 231 个，去重后 230 个；周期 1H 64, 1D 104, 4H 19, 1W 15, 15m 10, 小级别 2, 5m 2, 1D/1H 4, 现货盘口 1, 1W/1D 2, 15m/1H 1, 1H/4H 1, 1H/1D 1, 1D/盘口 1, 短線 1, 未明确说明 2, 小级别/1H 1
- 按他本人：raw target_first 1, triggered_target_given_not_reached 5, triggered_no_exit_given 22, triggered_target_stale 1, not_triggered 17, unquantifiable 160, stale_already_past_level_at_publish 1, retrospective 9, triggered_direction_unclear 15；去重 target_first 1, triggered_target_given_not_reached 5, triggered_no_exit_given 22, triggered_target_stale 1, not_triggered 17, unquantifiable 159, stale_already_past_level_at_publish 1, retrospective 9, triggered_direction_unclear 15
- ASSUMED tight：raw n 30, target_first 6, stop_first 22, neither 2；去重 n 30, target_first 6, stop_first 22, neither 2
- ASSUMED wide：raw n 30, target_first 3, stop_first 13, neither 4, unquantifiable_wide_no_next_structure 10；去重 n 30, target_first 3, stop_first 13, neither 4, unquantifiable_wide_no_next_structure 10
- 变体：breakout_continuation, breakout_hold_continuation

### breakout_continuation — 

- 样本：计划 197 个，去重后 196 个；周期 1H 57, 1D 89, 4H 17, 1W 9, 15m 9, 小级别 2, 5m 1, 1D/1H 3, 现货盘口 1, 1W/1D 2, 15m/1H 1, 1H/4H 1, 1H/1D 1, 1D/盘口 1, 短線 1, 未明确说明 1, 小级别/1H 1
- 按他本人：raw target_first 1, triggered_target_given_not_reached 4, triggered_no_exit_given 19, triggered_target_stale 1, not_triggered 14, unquantifiable 140, retrospective 7, triggered_direction_unclear 11；去重 target_first 1, triggered_target_given_not_reached 4, triggered_no_exit_given 19, triggered_target_stale 1, not_triggered 14, unquantifiable 139, retrospective 7, triggered_direction_unclear 11
- ASSUMED tight：raw n 26, target_first 5, stop_first 19, neither 2；去重 n 26, target_first 5, stop_first 19, neither 2
- ASSUMED wide：raw n 26, target_first 3, stop_first 12, neither 3, unquantifiable_wide_no_next_structure 8；去重 n 26, target_first 3, stop_first 12, neither 3, unquantifiable_wide_no_next_structure 8
- 例子：
  - WNinrjbF_wA-P4（1H，setup S_WNIN_HIGHER_GAP）：更高的位置 / 前面这一带缺口：上方平行高点与急跌空缺处画的水平线（像素估计 ~87,199）；触发：如果说突破了这边，它没有跌回来；结果（他本人）triggered_target_given_not_reached；截图 raw/tiabtc/keyframes/WNinrjbF_wA/262.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/270.jpg, raw/tiabtc/keyframes/WNinrjbF_wA/334.jpg
  - A-Ij0gtM334-P3（1H，setup S_AIJ_PARALLEL_HIGH）：上面这一带的高点 / 平行高点（像素估计 ~84,320）；更上面的流动性未量化；触发：如果说突破了，一时半会，还没有跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/A-Ij0gtM334/375.jpg, raw/tiabtc/keyframes/A-Ij0gtM334/381.jpg
  - LIZNFl7WQsY-P3（1H，setup S_LIZ_UPPER_HIGH）：来到这边：上方平行高点（像素估计 ~84,374）；触发：但如果说来到这边直接贯穿，没有任何跌回来；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/LIZNFl7WQsY/150.jpg, raw/tiabtc/keyframes/LIZNFl7WQsY/165.jpg
  - hS2E9tEBQaY-P4（1H，setup S_HS2_FIRST_TARGET）：上面一带平行高点：上面一条线 high（蓝色水平线，像素估计 ~84,296–84,309），上方止损；触发：如果说没有突破跌回；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/hS2E9tEBQaY/202.jpg, raw/tiabtc/keyframes/hS2E9tEBQaY/275.jpg
  - toUD4UKEvGY-P4（1H，setup S_TOU_RANGE）：上面：盘整区上沿（像素估计 ~87,390）；触发：当然了，如果说突破了，没有跌回来；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/toUD4UKEvGY/372.jpg
  - jiY3DIVSQJY-P3（1D，setup S_JIY_DAILY_REVERSE_TRENDLINE_BREAK_HIGHER）：反向趋势线（斜线，无固定价位）；触发：如果說今天的日線是一根大陽線站到這一條線反向的趨勢線的上面去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/jiY3DIVSQJY/155.jpg, raw/tiabtc/keyframes/jiY3DIVSQJY/183.jpg
  - ……其余 191 个见 trade_plans.md

### breakout_hold_continuation — 

- 样本：计划 34 个，去重后 34 个；周期 15m 1, 1D 15, 1H 7, 1D/1H 1, 4H 2, 5m 1, 1W 6, 未明确说明 1
- 按他本人：raw triggered_target_given_not_reached 1, triggered_no_exit_given 3, not_triggered 3, unquantifiable 20, stale_already_past_level_at_publish 1, retrospective 2, triggered_direction_unclear 4；去重 triggered_target_given_not_reached 1, triggered_no_exit_given 3, not_triggered 3, unquantifiable 20, stale_already_past_level_at_publish 1, retrospective 2, triggered_direction_unclear 4
- ASSUMED tight：raw n 4, target_first 1, stop_first 3；去重 n 4, target_first 1, stop_first 3
- ASSUMED wide：raw n 4, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 2；去重 n 4, stop_first 1, neither 1, unquantifiable_wide_no_next_structure 2
- 例子：
  - Fk_RHZ0PbvI-P3（15m，setup S_FK_M_TOP_NECKLINE_TEST_NO_REJECT_CONTINUE_REBOUND）：M 顶颈线：15m 白色水平线（像素标定约 102,300）；触发：如果說來到這裡沒有看到任何的價格行為，也就是像這個地方一樣站上去，沒有什麼假突破，這邊毫無疑問沒有任何做空的機會，它就有可能繼續反彈；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/Fk_RHZ0PbvI/165.jpg, raw/tiabtc/keyframes/Fk_RHZ0PbvI/195.jpg, raw/tiabtc/keyframes/Fk_RHZ0PbvI/225.jpg
  - ba0rN1g9HTY-P1（1D，setup S_BAO_DAILY_HOLD_ABOVE_100K_ELSE_STOPS）：前面 10 万美金这一带：口播“前面10萬美金這一帶”；触发：但是我是覺得，只要是不跌回，前面10萬美金這一帶，我都覺得還好；结果（他本人）triggered_no_exit_given；截图 raw/tiabtc/keyframes/ba0rN1g9HTY/6.jpg, raw/tiabtc/keyframes/ba0rN1g9HTY/35.jpg
  - 2D-PKKEzFHM-P1（1D，setup S_2DP_BREAKOUT_HOLD_THIN_SELLS_PRICE_DISCOVERY）：突破的横盘盘整区（未报价）；触发：但它一旦突破了之後，而且它沒有在這個地方迅速跌回，表明著說這是一次非常強勢的真實的突破；结果（他本人）retrospective；截图 raw/tiabtc/keyframes/2D-PKKEzFHM/7.jpg, raw/tiabtc/keyframes/2D-PKKEzFHM/75.jpg, raw/tiabtc/keyframes/2D-PKKEzFHM/105.jpg
  - P8fb7UjatNA-P1（1D，setup S_P8F_DAILY_ABOVE_PRIOR_HIGH_BULLISH）：前高这条线：日线蓝色水平线（轴上标签 73,949.0）；触发：我個人是覺得只要是在前高這條線的上方，都是一個繼續看漲的預期；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/P8fb7UjatNA/7.jpg, raw/tiabtc/keyframes/P8fb7UjatNA/15.jpg, raw/tiabtc/keyframes/P8fb7UjatNA/21.jpg
  - namfgcagrow-P1（1D，setup S_NAM_ATH_ABOVE_PRIOR_HIGH_VOLUME_FOLLOWS）：前高：日线蓝色水平线（轴上标签 73,949）；触发：目前來說是站到了前高之上；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/namfgcagrow/88.jpg, raw/tiabtc/keyframes/namfgcagrow/105.jpg, raw/tiabtc/keyframes/namfgcagrow/165.jpg
  - rf-0i1aJ71g-P3（1D，setup S_RF0_PRIOR_HIGH_BREAK_HOLD_MEASURED_MOVE_90K）：前面这一带/前高：日线蓝色水平线（轴上标签 73,949.0）；N 字目标 90,000 多（口播）；触发：就是前面這一帶如果說把這一帶突破了，沒有跌回來，我會認為天高任鳥飛；结果（他本人）not_triggered；截图 raw/tiabtc/keyframes/rf-0i1aJ71g/295.jpg, raw/tiabtc/keyframes/rf-0i1aJ71g/315.jpg, raw/tiabtc/keyframes/rf-0i1aJ71g/332.jpg, raw/tiabtc/keyframes/rf-0i1aJ71g/394.jpg
  - ……其余 28 个见 trade_plans.md

## F10_post_sweep_followthrough — 已完成跌破收回之后的后续预期（先测上方再…，方向不一）

- 样本：计划 34 个，去重后 34 个；周期 1D 13, 1H 15, 4H 4, 15m 1, 小级别 1
- 按他本人：raw unquantifiable 29, retrospective 2, target_level_reached 1, target_level_not_reached 1, triggered_direction_unclear 1；去重 unquantifiable 29, retrospective 2, target_level_reached 1, target_level_not_reached 1, triggered_direction_unclear 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 变体：sweep_then_target_parallel_high, sweep_then_test_then_down

### sweep_then_target_parallel_high — 

- 样本：计划 24 个，去重后 24 个；周期 1D 10, 1H 9, 4H 3, 15m 1, 小级别 1
- 按他本人：raw unquantifiable 21, target_level_reached 1, target_level_not_reached 1, triggered_direction_unclear 1；去重 unquantifiable 21, target_level_reached 1, target_level_not_reached 1, triggered_direction_unclear 1
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - A-Ij0gtM334-P1（1D，setup S_AIJ_PARALLEL_HIGH）：上面的这一条线 / 上面这一带的高点：平行高点（蓝色水平线，像素估计 ~84,314–84,315），热力图显示上方止损多、流动性大；触发：而且因为它是先把前面的平行的低点出现了跌破收回；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/A-Ij0gtM334/94.jpg, raw/tiabtc/keyframes/A-Ij0gtM334/100.jpg
  - tq4gtramMx4-P1（1D，setup S_TQ4_AMD_PARALLEL_HIGH_THEN_UPPER_FAKE_BREAK_SHORT）：前面的平行高点 / 小小的高点 / 前面这个高点（价格未口播）；触发：那麼我仍然是認為前面的這個平行的高點是大概率會來到的；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/tq4gtramMx4/24.jpg, raw/tiabtc/keyframes/tq4gtramMx4/54.jpg
  - tq4gtramMx4-P4（1H，setup S_TQ4_1H_SWEEP_OBVIOUS_HIGHS_THEN_BACK_TO_RANGE）：70,000（口播）；上方一些显而易见的高点（价格未口播）；触发：它有可能就會再繼續往上面漲把這上面的一些顯而易見的高點給它打掉；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/tq4gtramMx4/159.jpg, raw/tiabtc/keyframes/tq4gtramMx4/183.jpg
  - 6ggSNpr_SGI-P5（1D，setup S_6GG_SUPPORT_HOLDS_REBOUND_TO_UPPER_EDGE）：这一带（价格未口播）；触发：如果說這邊仍然是撐住的話；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/6ggSNpr_SGI/149.jpg
  - HqWDa2Tk8Og-P2（1D，setup S_HQW_RANGE_FAKE_BREAKDOWN_TO_ABOVE_SWEEP_HIGHS）：这个上方（价格未口播）；触发：我會覺得它有可能會來到這個上方做一個獵殺止損；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/HqWDa2Tk8Og/67.jpg, raw/tiabtc/keyframes/HqWDa2Tk8Og/75.jpg
  - HqWDa2Tk8Og-P3（4H，setup S_HQW_4H_SECOND_SMALL_HIGH_NEXT_TARGET_THIRD_HIGH）：第二个小高点（下一个目标位，价格未口播）；触发：我個人仍然是認為它就是下一個目標位；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/HqWDa2Tk8Og/103.jpg, raw/tiabtc/keyframes/HqWDa2Tk8Og/112.jpg
  - ……其余 18 个见 trade_plans.md

### sweep_then_test_then_down — 

- 样本：计划 10 个，去重后 10 个；周期 1D 3, 1H 6, 4H 1
- 按他本人：raw unquantifiable 8, retrospective 2；去重 unquantifiable 8, retrospective 2
- ASSUMED tight：raw n 0；去重 n 0
- ASSUMED wide：raw n 0；去重 n 0
- 例子：
  - XqGtGPIMH0Y-P2（1D，setup S_XQG_TEST_THEN_DOWN）：这边（测试位）：前面一带高点 / 中间蓝色水平线（像素估计 ~82,815–82,817）；触发：我们上个礼拜看到，它是把前面的平行的低点出现了跌破，然后收了回去；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/XqGtGPIMH0Y/112.jpg, raw/tiabtc/keyframes/XqGtGPIMH0Y/118.jpg
  - tl_4Mxn0MBs-P2（1H，setup S_TL_1H_SWEEP_RECLAIM_HOLD_REBOUND_THEN_SHORT_GAP）：这一带（黄色水平线 ~87,200，像素估计；价格未口播）；触发：那麼如果說這一帶能夠撐住我會覺得還行那麼本周就稍微反彈一下；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/tl_4Mxn0MBs/58.jpg, raw/tiabtc/keyframes/tl_4Mxn0MBs/75.jpg, raw/tiabtc/keyframes/tl_4Mxn0MBs/83.jpg
  - hg1xUMQYgZQ-P4（1D，setup S_HG1_AFTER_SWEEP_UP_TEST_PRIOR_ZONE_NOT_NEW_HIGH）：原先的这一带（价格未口播；179s 轴上蓝色标签 90,197.9 经放大核对是上升趋势线右端点的价格标签，不是水平线，故不采用）；触发：那麼如果說到時候再往上面漲；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/hg1xUMQYgZQ/179.jpg
  - C80E7LGD9xM-P3（1H，setup S_C80_1H_SWEEP_SHORTS_ABOVE_THEN_DROP_NO_LONG）：这样一些地方（下方，价格未口播）；触发：我會覺得它會慢慢的來到這樣的一些地方；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/C80E7LGD9xM/148.jpg, raw/tiabtc/keyframes/C80E7LGD9xM/160.jpg, raw/tiabtc/keyframes/C80E7LGD9xM/176.jpg
  - hF1ZCvJj83Y-P2（4H，setup S_HF1_DESCENDING_HIGHS_LIQUIDITY_SWEEP_THEN_DROP）：上方流动性（逐渐降低的高点）：未报价；触发：我仍然是認為它有可能會繼續出現反彈一下，把這個上方的流動性拿掉了，再下跌的可能性；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/hF1ZCvJj83Y/50.jpg, raw/tiabtc/keyframes/hF1ZCvJj83Y/67.jpg
  - C19hcghG3FQ-P5（1H，setup S_C19_VOLUME_SHRINK_PAUSE_SUPPORT_SWEEP_HIGHS_THEN_DOWN）：前面的这些高点：未报价；触发：它有可能會在這邊得到支撐，然後再出現反彈，把前面的這些高點獵殺一下獵殺一下，然後再選擇往下走；结果（他本人）unquantifiable；截图 raw/tiabtc/keyframes/C19hcghG3FQ/314.jpg, raw/tiabtc/keyframes/C19hcghG3FQ/320.jpg
  - ……其余 4 个见 trade_plans.md

