#!/usr/bin/env python3
"""build_plan_reports.py : from trade_plans.jsonl -> trade_plans.md, playbook_stats.json, playbook_stats.md
Covers all batches (pilot + batch2 + future). Stats by playbook family (coarse) and by variant (fine).
Outcomes: his own levels | ASSUMED tight | ASSUMED wide (separate, never merged)."""
import json, os
from collections import defaultdict, OrderedDict, Counter
B='/workspace/tiabtc-dataset/'
R=[json.loads(l) for l in open(B+'trade_plans.jsonl')]
FAM=json.load(open(B+'annotations_vision/playbook_families.json'))
ids=json.load(open(B+'annotations_vision/pilot20_ids.json'))+json.load(open(B+'annotations_vision/batch2_ids.json'))
for f in sorted(os.listdir(B+'annotations_vision')):
    if f.startswith('batch') and f.endswith('_ids.json') and f != 'batch2_ids.json':
        ids += json.load(open(B+'annotations_vision/'+f))
order={v:i for i,v in enumerate(ids)}  # 0 = newest
R.sort(key=lambda r:(order.get(r['video_id'], 9999), r['plan_id']))
NV=len(set(r['video_id'] for r in R))
_bc=Counter(r.get('batch') for r in R); _vc={b: len({r['video_id'] for r in R if r.get('batch')==b}) for b in _bc}
BATCH_DESC=' + '.join(f"{b} {_vc[b]}" for b in sorted(_vc, key=lambda b: (b!='pilot', b)))

def his_bucket(r):
    st=r['outcome_his']['status']
    if r.get('retrospective'): return 'retrospective'
    if r['direction'] in ('no_trade','none') and r['playbook_type']=='no_trade_filter': return 'filter_not_a_trade'
    if r['trigger']['kind']=='target_only':
        if st=='target_already_passed_at_publish': return 'target_level_already_passed_at_publish_stale'
        return 'target_level_' + ('reached' if st=='target_reached' else 'not_reached')
    if st.startswith('unquantifiable'): return 'unquantifiable'
    if st.startswith('already_'): return 'stale_already_past_level_at_publish'
    if st.startswith('not_triggered') or st.startswith('touched_but'): return 'not_triggered' + ('_window_incomplete' if 'incomplete' in st else '')
    if st.startswith('triggered'):
        if 'target_stale' in st: return 'triggered_target_stale'
        if 'target_first' in st: return 'target_first'
        if 'stop_first' in st: return 'stop_first'
        if 'no_exit_levels_given' in st: return 'triggered_no_exit_given'
        if 'target_not_reached_no_stop' in st: return 'triggered_target_given_not_reached'
        return st
    return st

for r in R:
    r['_his']=his_bucket(r)
    a=r.get('outcome_assumed_tight_ASSUMED', r.get('outcome_assumed_ASSUMED'))
    w=r.get('outcome_assumed_wide_ASSUMED')
    r['_tight']=a['result'] if a else None
    r['_wide']=w['result'] if w else None

groups=defaultdict(list)
for r in R: groups[(r['setup_id'], r['playbook_type'])].append(r)
rep={}
for sid, rs in groups.items():
    fwd=[x for x in rs if not x.get('retrospective')]
    pool=fwd or rs
    quant=[x for x in pool if x['_his'] not in ('unquantifiable','filter_not_a_trade')]
    pool=quant or pool
    rep[sid]=sorted(pool, key=lambda x:-order.get(x['video_id'],0))[0]['plan_id']
for r in R:
    key=(r['setup_id'], r['playbook_type'])
    r['setup_representative'] = (rep[key]==r['plan_id'])
    r['setup_repeat_count'] = len(groups[key])

HIS_COLS=['target_first','stop_first','triggered_target_given_not_reached','triggered_no_exit_given','triggered_target_stale','not_triggered','not_triggered_window_incomplete','unquantifiable','stale_already_past_level_at_publish','retrospective','filter_not_a_trade','target_level_reached','target_level_not_reached','target_level_already_passed_at_publish_stale']
ASM_COLS=['target_first','stop_first','neither','neither_window_incomplete','ambiguous_same_candle','unquantifiable_wide_no_next_structure']

def stats(rows, key, cols):
    c=Counter(x[key] for x in rows if x[key] is not None)
    d=OrderedDict((k,c.get(k,0)) for k in cols if c.get(k,0))
    for k,v in c.items():
        if k not in d: d[k]=v
    return d

def trig(xs): return sum(1 for x in xs if x['_his'] in ('target_first','stop_first','triggered_target_given_not_reached','triggered_no_exit_given','triggered_target_stale') or x['_his'].startswith('triggered'))

def block(rs):
    dd=[x for x in rs if x['setup_representative']]
    out=OrderedDict(plans_raw=len(rs), setups_dedup=len(set((x['setup_id'], x['playbook_type']) for x in rs)),
        videos=sorted(set(x['video_id'] for x in rs), key=lambda v: order.get(v,9999)),
        timeframes=dict(Counter(x['timeframe'] for x in rs)),
        his_raw=stats(rs,'_his',HIS_COLS), his_dedup=stats(dd,'_his',HIS_COLS),
        triggered_raw=trig(rs), triggered_dedup=trig(dd))
    for nm in ('tight','wide'):
        a=[x for x in rs if x['_'+nm] is not None]; ad=[x for x in dd if x['_'+nm] is not None]
        out['assumed_'+nm+'_raw']=dict(n=len(a), **stats(a,'_'+nm,ASM_COLS))
        out['assumed_'+nm+'_dedup']=dict(n=len(ad), **stats(ad,'_'+nm,ASM_COLS))
    out['assumed_raw']=out['assumed_tight_raw']; out['assumed_dedup']=out['assumed_tight_dedup']
    return out

by_fam=OrderedDict(); by_pb=OrderedDict()
for fid in FAM['families']:
    rs=[r for r in R if r['playbook_family']==fid]
    if not rs: continue
    b=block(rs)
    b['name']=FAM['families'][fid]['name']
    b['variants']=OrderedDict()
    for vt in FAM['families'][fid]['variants']:
        vs=[r for r in rs if r['playbook_type']==vt]
        if vs: b['variants'][vt]=block(vs)
    by_fam[fid]=b
for r in R: by_pb.setdefault(r['playbook_type'], []).append(r)
stats_out=OrderedDict((pb, block(rs)) for pb, rs in by_pb.items())
overall=block(R)
DEDUP='同一 (setup_id, playbook_type)（同一结构上的同一种计划在同一视频或连续视频中重复出现）只计一次，取最早一次（非回顾、且可量化）出现的计划作为代表；同一结构的相反分支（如跌破收回做多 vs 跌破不收回）分开计。回顾性计划（视频发布前已发生）不作为代表，除非该 setup 只有回顾。'
ASM_RULE=next(x['outcome_assumed_tight_ASSUMED']['ASSUMED_rule'] for x in R if x.get('outcome_assumed_tight_ASSUMED'))
WIDE_RULE=next(x['outcome_assumed_wide_ASSUMED']['ASSUMED_rule'] for x in R if x.get('outcome_assumed_wide_ASSUMED'))
mapping=OrderedDict((vt, fid) for fid, f in FAM['families'].items() for vt in f['variants'])
json.dump(dict(videos=NV, overall=overall, by_family=by_fam, by_playbook=stats_out, variant_to_family=mapping,
               dedup_rule=DEDUP, assumed_tight_rule=ASM_RULE, assumed_wide_rule=WIDE_RULE),
          open(B+'playbook_stats.json','w'), ensure_ascii=False, indent=1)

with open(B+'trade_plans.jsonl','w') as f:
    for r in R:
        o=OrderedDict((k,v) for k,v in r.items() if not k.startswith('_'))
        o['outcome_his_bucket']=r['_his']
        f.write(json.dumps(o, ensure_ascii=False)+'\n')

def fmt(d): return ', '.join(f'{k} {v}' for k,v in d.items()) or '-'
L=[]
L.append(f'# 各 playbook 成败统计（{NV} 条视频：{BATCH_DESC}，@tiabtc）\n')
L.append('- 数据：trade_plans.jsonl；K 线：Binance BTCUSDT 15m，自 published_at_utc 之后开始回放，窗口 7 天；行情数据截至 '+R[0]['data_end_utc']+'（UTC）。')
L.append('- 去重：'+DEDUP)
L.append('- 他本人的出场：他几乎不给止损价，目标价也只在少数计划里给出，所以按他的价位大多只能统计触发/未触发/目标是否到达。')
L.append('- 过期目标：目标位在发布时（或触发时）已被价格越过的，标为 stale / already passed，不计为 target_reached。')
L.append('- ASSUMED 紧止损（tight）：'+ASM_RULE)
L.append('- ASSUMED 宽止损（wide）：'+WIDE_RULE)
L.append('- 家族归并：细分 playbook_type → 家族，映射见 playbook_stats.json 的 variant_to_family。\n')
L.append('## 总计\n')
L.append(f"- 计划数（raw）{overall['plans_raw']}，去重后 setup 数 {overall['setups_dedup']}")
L.append(f"- 按他本人：raw {fmt(overall['his_raw'])}；dedup {fmt(overall['his_dedup'])}")
L.append(f"- ASSUMED tight：raw {fmt(overall['assumed_tight_raw'])}；dedup {fmt(overall['assumed_tight_dedup'])}")
L.append(f"- ASSUMED wide：raw {fmt(overall['assumed_wide_raw'])}；dedup {fmt(overall['assumed_wide_dedup'])}\n")
L.append('## 按家族\n')
L.append('| 家族 | 计划 raw | setup 去重 | 周期 | 触发 raw/去重 | 他本人 raw | 他本人 去重 | tight raw | tight 去重 | wide raw | wide 去重 |')
L.append('|---|---|---|---|---|---|---|---|---|---|---|')
for fid, s in by_fam.items():
    L.append(f"| {fid} {s['name']} | {s['plans_raw']} | {s['setups_dedup']} | {fmt(s['timeframes'])} | {s['triggered_raw']}/{s['triggered_dedup']} | {fmt(s['his_raw'])} | {fmt(s['his_dedup'])} | {fmt(s['assumed_tight_raw'])} | {fmt(s['assumed_tight_dedup'])} | {fmt(s['assumed_wide_raw'])} | {fmt(s['assumed_wide_dedup'])} |")
L.append('\n## 按细分变体\n')
L.append('| 变体 | 家族 | 计划 raw | setup 去重 | 周期 | 触发 raw/去重 | 他本人 raw | 他本人 去重 | tight raw | tight 去重 | wide raw | wide 去重 |')
L.append('|---|---|---|---|---|---|---|---|---|---|---|---|')
for pb, s in stats_out.items():
    L.append(f"| {pb} | {mapping.get(pb,'?')} | {s['plans_raw']} | {s['setups_dedup']} | {fmt(s['timeframes'])} | {s['triggered_raw']}/{s['triggered_dedup']} | {fmt(s['his_raw'])} | {fmt(s['his_dedup'])} | {fmt(s['assumed_tight_raw'])} | {fmt(s['assumed_tight_dedup'])} | {fmt(s['assumed_wide_raw'])} | {fmt(s['assumed_wide_dedup'])} |")
L.append('\n## setup_id 去重对照\n')
L.append('| setup_id | playbook_type | 出现次数 | 代表计划 | 涉及计划 |')
L.append('|---|---|---|---|---|')
for sid, rs in sorted(groups.items(), key=lambda kv: -len(kv[1])):
    L.append(f"| {sid[0]} | {sid[1]} | {len(rs)} | {rep[sid]} | {', '.join(x['plan_id'] for x in rs)} |")
open(B+'playbook_stats.md','w').write('\n'.join(L)+'\n')

M=[]
M.append(f'# 交易计划明细（{NV} 条视频：{BATCH_DESC}，按视频逐条，含截图核对）\n')
M.append('字段说明：timeframe=该计划所在周期；level_selection=他选的结构/周期/理由（price_source 标明价格来源：spoken 口播、axis_label 图上价格标签、pixel_est 画线按坐标轴换算约 ±0.3%、kline_ref 指向的 K 线极值）；outcome_his=按他本人给出的价位；outcome_assumed_tight_ASSUMED / outcome_assumed_wide_ASSUMED=统一机械规则的两种假设止损版本，单独列出，不与他的价位混用。仓位不记录。\n')
cur=None
for r in R:
    if r['video_id']!=cur:
        cur=r['video_id']
        M.append(f"\n## {cur} — {r['title']}\n")
        M.append(f"发布 {r['published_at_utc']}（UTC），发布时现价 {r['publish_spot']}；{r['url']}；批次 {r.get('batch')}\n")
    ls=r['level_selection']
    M.append(f"### {r['plan_id']} ｜ {r['timeframe']} ｜ {r['playbook_family']} / {r['playbook_type']} ｜ setup {r['setup_id']}{'（回顾）' if r.get('retrospective') else ''}")
    M.append(f"- 方向：{r['direction']}；确定性：{r['conviction']}")
    M.append(f"- 前提：{r['premise']}")
    M.append(f"- 选位：{ls['structure']}（结构周期 {ls['structure_timeframe']}；价位 {ls['price']}{('，区间 '+str(ls['zone'])) if ls.get('zone') else ''}；来源 {ls['price_source']}）；理由/条件：{ls['why_or_condition']}")
    M.append(f"- 触发：{r['trigger']['text']}" + (f"（量化：{r['trigger']['kind']} @ {r['trigger']['level']}）" if r['trigger']['level'] else f"（量化：{r['trigger']['kind']}）"))
    M.append(f"- 入场：{r['entry']}")
    he=r['his_exit']
    M.append(f"- 出场（他本人）：目标 {he['target_price'] if he['target_price'] else '—'}，{he['target_text']}；止损 {he['stop_price'] if he['stop_price'] else '—'}，{he['stop_text']}")
    M.append(f"- 原话 [{r['quote_ts_sec']}s]：{r['quote']}")
    M.append(f"- 截图：{', '.join(r['frames']) if r['frames'] else '—'}")
    w=r['market_after_publish']
    ws=[]
    for k in ('T+1','T+3','T+7'):
        x=w.get(k)
        ws.append(f"{k} " + (f"收 {x['close']}（{x['pct']:+}%），高 {x['high']}，低 {x['low']}" if x else '窗口不足'))
    if 'level_touch' in w:
        lt=w['level_touch']; ws.append(f"关键位 {lt['level']} " + (f"于 {lt['touched_at_utc']} 触及（发布后 {lt['hours_after_publish']}h）" if lt['touched_at_utc'] else '窗口内未触及'))
    M.append(f"- 发布后走盘：{'；'.join(ws)}")
    h=r['outcome_his']
    hs=h['status'] + (f"，触发于 {h['triggered_at_utc']}，入场代理 {h['entry_price_proxy']}" if h.get('triggered_at_utc') else '')
    if h.get('mfe_pct_to_7d') is not None: hs += f"，MFE {h['mfe_pct_to_7d']}% / MAE {h['mae_pct_to_7d']}%"
    if h.get('target_stale'): hs += '（' + h['target_stale']['note'] + '）'
    M.append(f"- 结果（按他本人）：{hs}")
    for nm, lab in (('tight','紧'), ('wide','宽')):
        a=r.get('outcome_assumed_'+nm+'_ASSUMED')
        if not a: continue
        if 'assumed_stop' not in a:
            M.append(f"- 结果（ASSUMED {lab}）：{a['result']}"); continue
        M.append(f"- 结果（ASSUMED {lab}）：{a['side']} 入场 {a['entry_price_proxy']}，假设止损 {a['assumed_stop']}，假设目标 {a['assumed_target']}（{a['assumed_target_source']}）→ {a['result']}，{a['R_multiple']}R")
    M.append('')
open(B+'trade_plans.md','w').write('\n'.join(M)+'\n')
print(NV, 'videos', len(R), 'plans')
