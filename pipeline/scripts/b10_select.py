import json,csv,os,glob
os.chdir('/workspace/tiabtc-dataset')
rows=list(csv.DictReader(open('summary.csv',encoding='utf-8')))
planned=set(json.loads(l)['video_id'] for l in open('trade_plans.jsonl'))
btc=[r for r in rows if r['is_btc_analysis']=='True' and r['in_2y_window']=='True']
print('btc in window', len(btc))
btc.sort(key=lambda r: r['published_at_utc'] or r['published_day'], reverse=True)
idxp=[i for i,r in enumerate(btc) if r['video_id'] in planned]
print('planned', len(planned), 'idx range', min(idxp), max(idxp), 'contig', idxp==list(range(len(idxp))))
rec=set(json.loads(l)['meta']['video_id'] for l in open('records.jsonl'))
sel=[r for r in btc if r['video_id'] not in planned][:20]
for i,r in enumerate(sel):
    has_meta=bool(glob.glob(f"raw/tiabtc/20??/{r['video_id']}_meta.json"))
    print(i+201, r['video_id'], r['published_at_utc'], r['published_day'], r['duration_sec'], 'rec' if r['video_id'] in rec else 'NOREC', 'meta' if has_meta else 'NOMETA', os.path.exists(f"raw/tiabtc/text/{r['video_id']}.txt"), r['title'][:40])
if '--write' in os.sys.argv:
    json.dump([r['video_id'] for r in sel], open('annotations_vision/batch10_ids.json','w'))
    print('written')
