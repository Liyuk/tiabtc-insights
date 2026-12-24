import json
rows={}
for l in open('records.jsonl',encoding='utf-8'):
    o=json.loads(l); rows[o['meta']['video_id']]=o
r3=json.load(open('scripts/round3_ids.json'))
def pct(h):
    if not h['complete_window'] or h['pct_change'] is None: return '未满窗口'
    return h['pct_change']
bt=chr(96)
L=['','## Round 3（Batch 3：接下来最新的 65 条 BTC）','','更新时间：2026-12-22 PT。累计结构化记录 **145 / 513**，剩余 **368**。','']
L.append(f'- 选取：2 年窗口内 BTC 分析视频中，尚未进入 {bt}records.jsonl{bt} 的记录，按 {bt}published_at_utc{bt} 从新到旧取前 65 条（{bt}scripts/round3_ids.json{bt}）。')
L.append('- 发布时间范围：2026-09-02T19:04:44Z（QcQO2xpEcbY）→ 2026-06-02T18:44:24Z（MBWktWkJx5w）。')
L.append(f'- 标注文件：{bt}annotations/batch3_part1.json{bt} … {bt}batch3_part17.json{bt}（65 条）。{bt}batch1_*{bt}、{bt}batch2_*{bt} 未改动。')
L.append('- 字幕：65/65 人工繁体中文（manual zh-Hant）。读字幕后没有发现非 BTC 视频。')
L.append(f'- 校验：{bt}records.jsonl{bt} 145 行，video_id 无重复，UTF-8 有效；路径回放入场/目标/失效触及时间与关键位首次触及时间均不早于发布时间（0 未来函数）；65 条 T+1/T+3/T+7 窗口均已走完。')
L += ['', "- 视频整体观点确定性：{'条件观望': 55, '明确方向': 10}", "- 规则级确定性（共 377 条规则）：{'条件观望': 345, '明确方向': 32}",
'- 口播给出数字价位的视频：26 / 65（以 68,000 / 68K 为主；另有 67,000、66,000、65,000、64,500、64,000、63,600、61,152、60,000、58,000）。',
'- 口播当前参考价：1 / 65（zag336YTlwo 「現在比特幣的價格來到了68,000」，偏差 +0.411%），stale_or_expired = 0。',
'- 15m 路径回放 72h / 168h：377 条规则中 371 条 unquantifiable，6 条 not_triggered（x_G1q5K5Cac R2、if2W3VEyBYM R4、sivUcit77Ro R1/R3、rGv-nVbrQaM R1、o0mRpYv2270 R5，均为上方 67,000/68,000 假突破跌回做空，窗口内未触发）。',
'- 关键位触及（发布后 7 天内，仅统计口播数字价位）：31 个价位中 8 个触及。',
'- 65 条均标记 needs_keyframe_check=true，关键帧尚未抽取。',
'- 边界：MOkpWKlQiN8 字幕夹有时间码残留「136 00:03:42,600 -->」，非价位。R157VRN2Vu8 字幕「6萬44,000美金」识别不清，未作为价位。标题中的价位（如 V5qWreZycGc 的 60000）口播未出现，未采用。',
'', '| # | video_id | published_at_utc | 发布时现价 | T+1 % | T+3 % | T+7 % | 整体确定性 | 需关键帧 |', '|---|---|---|---|---|---|---|---|---|']
for i,v in enumerate(r3,1):
    r=rows[v]; m=r['market_outcome']
    L.append(f"| {i} | {v} | {r['meta']['published_at_utc']} | {m['publish_spot_price']} | {pct(m['t1_24h'])} | {pct(m['t3_72h'])} | {pct(m['t7_168h'])} | {r['conviction_overall']} | {r['meta']['needs_keyframe_check']} |")
open('summary.md','a',encoding='utf-8').write('\n'.join(L)+'\n')
print('\n'.join(L[:20]))
