#!/usr/bin/env python3
"""build_playbook.py : trade_plans.jsonl + playbook_stats.json -> playbook.md (families with variants, level-selection summary)."""
import json, re
from collections import OrderedDict, Counter
B='/workspace/tiabtc-dataset/'
R=[json.loads(l) for l in open(B+'trade_plans.jsonl')]
S=json.load(open(B+'playbook_stats.json'))
FAM=json.load(open(B+'annotations_vision/playbook_families.json'))
DESC=json.load(open(B+'annotations_vision/playbook_desc.json'))
NV=len(set(r['video_id'] for r in R))
_vc={}
for r in R: _vc.setdefault(r.get('batch'), set()).add(r['video_id'])
BATCH_DESC=' + '.join(f"{b} {len(_vc[b])}" for b in sorted(_vc, key=lambda b: (b!='pilot', b)))
def fmt(d): return ', '.join(f'{k} {v}' for k,v in d.items()) or '-'

cats=OrderedDict([
 ('区间/盘整区上下沿', r'区间|盤整|上沿|下沿|上边缘|下边缘|上邊緣|下邊緣|边缘|邊緣|箱体'),
 ('前低/平行低点', r'前低|低点|低點|平行低'),
 ('前高/平行高点', r'前高|高点|高點|平行高|三重顶'),
 ('缺口/空缺', r'缺口|空缺|空白'),
 ('成交量分布 POC/VAH/VAL', r'POC|VAH|VAL|成交量分布|成交密集'),
 ('斐波那契 0.618/0.66', r'斐波那契|0\.618|0\.66|fib'),
 ('提到“重合/叠加”', r'重合|叠加|疊加|共振'),
 ('趋势线/颈线/均线', r'趋势线|趨勢線|颈线|頸線|均线'),
])
cnt=[]
for k,pat in cats.items():
    vids=set(); n=0
    for r in R:
        s=r['level_selection']['structure']+' '+r['level_selection']['why_or_condition']
        if re.search(pat,s,re.I): n+=1; vids.add(r['video_id'])
    cnt.append((k,n,len(vids)))
src=Counter()
for r in R:
    s=r['level_selection']['price_source']
    if 'pixel' in s or 'axis' in s or 'kline' in s: src['画面读取（画线/轴标签/K线极值）']+=1
    elif 'spoken' in s: src['口播']+=1
    else: src['未报价或无法量化']+=1
stf=Counter(r['level_selection']['structure_timeframe'] for r in R)
ptf=Counter(r['timeframe'] for r in R)
nstops=sum(1 for r in R if r['his_exit']['stop_price']); ntg=sum(1 for r in R if r['his_exit']['target_price'])

L=[f'# Playbook：@tiabtc 交易方法分类（{NV} 条视频：{BATCH_DESC}，由数据归纳）\n',
 '按家族（粗分类）组织，家族下保留细分变体；家族映射见 annotations_vision/playbook_families.json。每个计划的明细见 trade_plans.md / trade_plans.jsonl，统计见 playbook_stats.md。\n',
 f'## 他怎么选位、怎么划区间（{NV} 条视频，{len(R)} 个计划，按计划的选位描述做关键词计数）\n']
L.append('| 选位类型 | 计划数 | 涉及视频数 |')
L.append('|---|---|---|')
for k,n,v in cnt: L.append(f'| {k} | {n} | {v} |')
L.append('')
L.append(f"- 价位来源：{fmt(src)}。他口播具体数字很少，绝大多数点位只画在图上，需要读截图。")
L.append(f"- 计划所在周期：{fmt(ptf)}；选位结构所属周期：{fmt(stf)}。")
L.append(f"- 出场：{len(R)} 个计划里他给出止损价 {nstops} 个、给出目标价 {ntg} 个。")
L.append('')
L.append('选位与区间的规律（归纳）：')
L.append('1. 先用日线/周线判断是趋势还是盘整。盘整时用前期高低点或成交量分布（VAH / POC / VAL）划出上下沿；区间中间段他多次说不做。')
L.append('2. 选位以“前期结构”为主：前低/平行低点、前高/平行高点、区间上下沿；其次是缺口和斐波那契 0.618/0.66；多个结构重合时更常被点名。')
L.append('3. 下方看前低/平行低下方的止损：跌破后收回才考虑做多；上方看平行高点上方的止损：假突破跌回才考虑做空。突破后多次回踩被他解读为支撑被消耗。')
L.append('4. 触发要等价格行为确认，不提前挂单；没站回关键位不抄底。')
L.append('5. 出场常只说方向或目标一带，几乎从不给止损价，所以成败需要另用 ASSUMED 规则（紧/宽两种止损）评估，且与他本人价位分开。\n')

for fid, f in S['by_family'].items():
    L.append(f"## {fid} — {f['name']}\n")
    L.append(f"- 样本：计划 {f['plans_raw']} 个，去重后 {f['setups_dedup']} 个；周期 {fmt(f['timeframes'])}")
    L.append(f"- 按他本人：raw {fmt(f['his_raw'])}；去重 {fmt(f['his_dedup'])}")
    L.append(f"- ASSUMED tight：raw {fmt(f['assumed_tight_raw'])}；去重 {fmt(f['assumed_tight_dedup'])}")
    L.append(f"- ASSUMED wide：raw {fmt(f['assumed_wide_raw'])}；去重 {fmt(f['assumed_wide_dedup'])}")
    L.append(f"- 变体：{', '.join(f['variants'])}\n")
    for vt in f['variants']:
        rs=[r for r in R if r['playbook_type']==vt]
        d=DESC.get(vt, {})
        st=f['variants'][vt]
        L.append(f"### {vt} — {d.get('name','')}\n")
        for k,lab in (('premise','前提'),('level','选位'),('trigger','触发'),('entry','入场'),('exit','出场'),('inval','失效')):
            if d.get(k): L.append(f"- {lab}：{d[k]}")
        L.append(f"- 样本：计划 {st['plans_raw']} 个，去重后 {st['setups_dedup']} 个；周期 {fmt(st['timeframes'])}")
        L.append(f"- 按他本人：raw {fmt(st['his_raw'])}；去重 {fmt(st['his_dedup'])}")
        L.append(f"- ASSUMED tight：raw {fmt(st['assumed_tight_raw'])}；去重 {fmt(st['assumed_tight_dedup'])}")
        L.append(f"- ASSUMED wide：raw {fmt(st['assumed_wide_raw'])}；去重 {fmt(st['assumed_wide_dedup'])}")
        L.append('- 例子：')
        for r in rs[:6]:
            ls=r['level_selection']
            L.append(f"  - {r['plan_id']}（{r['timeframe']}，setup {r['setup_id']}）：{ls['structure']}；触发：{r['trigger']['text']}；结果（他本人）{r['outcome_his_bucket']}；截图 {', '.join(r['frames']) or '—'}")
        if len(rs) > 6: L.append(f"  - ……其余 {len(rs)-6} 个见 trade_plans.md")
        L.append('')
open(B+'playbook.md','w').write('\n'.join(L)+'\n')
print(len(S['by_family']), 'families')
