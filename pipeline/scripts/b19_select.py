import json,os,glob,sys
os.chdir('/workspace/tiabtc-dataset')
idx=json.load(open('raw/tiabtc/index/channel_index_2y.json'))['videos']
cov=set()
for f in ['pilot20_ids.json']+[f'batch{i}_ids.json' for i in range(2,19)]:
    ids=json.load(open('annotations_vision/'+f))
    if isinstance(ids,dict): ids=list(ids)
    cov|=set(ids)
tp=set(json.loads(l)['video_id'] for l in open('trade_plans.jsonl'))
print('covered', len(cov), 'trade_plans', len(tp), 'same', cov==tp)
btc=[v for v in idx if v['is_btc_analysis'] and v['in_2y_window'] and v['video_id']!='adKF95DhOhQ']
print('btc in window', len(btc))
btc.sort(key=lambda r: r['published_at_utc'] or r['published_day'], reverse=True)
idxp=[i for i,r in enumerate(btc) if r['video_id'] in cov]
print('covered idx range', min(idxp), max(idxp), 'contig', idxp==list(range(len(idxp))))
rec=set(json.loads(l)['meta']['video_id'] for l in open('records.jsonl'))
sel=[r for r in btc if r['video_id'] not in cov][:20]
for i,r in enumerate(sel):
    has_meta=bool(glob.glob(f"raw/tiabtc/20??/{r['video_id']}_meta.json"))
    has_kf=os.path.isdir(f"raw/tiabtc/keyframes/{r['video_id']}")
    print(i+381, r['video_id'], r['published_at_utc'], r['published_day'], r['duration_sec'], 'rec' if r['video_id'] in rec else 'NOREC', 'meta' if has_meta else 'NOMETA', 'txt' if os.path.exists(f"raw/tiabtc/text/{r['video_id']}.txt") else 'NOTXT', 'KFEXIST' if has_kf else '', r['title'][:40])
if '--write' in sys.argv:
    assert len(sel)==20
    json.dump([r['video_id'] for r in sel], open('annotations_vision/batch19_ids.json','w'))
    print('written')
