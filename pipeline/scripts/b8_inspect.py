import json,glob,os
os.chdir('/workspace/tiabtc-dataset')
R=[json.loads(l) for l in open('records.jsonl')]
print(len(R), list(R[0].keys()))
planned=set(json.loads(l)['video_id'] for l in open('trade_plans.jsonl'))
print('planned videos',len(planned))
alls=set()
for f in sorted(glob.glob('annotations_vision/batch*_ids.json')+glob.glob('scripts/round*_ids.json')):
    ids=json.load(open(f)); alls|=set(ids)
    print(f,len(ids), sum(i in planned for i in ids))
print('in batch ids not planned:',sorted(alls-planned))
Ms=sorted((r['meta'] for r in R), key=lambda m: m['published_at_utc'] or '', reverse=True)
btc=[m for m in Ms if m.get('is_btc_analysis')]
print('btc',len(btc), 'btc w/o date', sum(1 for m in btc if not m['published_at_utc']))
rem=[m for m in btc if m['video_id'] not in planned]
print('remaining btc',len(rem))
for i,m in enumerate(btc):
    if m['video_id'] in planned or i>185:
        pass
# show order index of planned
idx=[i for i,m in enumerate(btc) if m['video_id'] in planned]
print('planned indices min/max', min(idx), max(idx), 'contiguous?', idx==list(range(len(idx))))
for i in range(max(0,min(idx)-0), min(len(btc), max(idx)+25)):
    m=btc[i]; print(i, m['video_id'], m['published_at_utc'], 'PLANNED' if m['video_id'] in planned else '-', m['title'][:50])
