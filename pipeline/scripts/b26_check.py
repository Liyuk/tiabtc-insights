import json, os
B='/workspace/tiabtc-dataset/'
ids=json.load(open(B+'annotations_vision/batch26_ids.json'))
for f in ['raw/tiabtc/index/channel_index_2y.json','raw/tiabtc/index/channel_index_2024_extra.json','raw/tiabtc/index/channel_index.json']:
    d=json.load(open(B+f)); vs=d['videos'] if isinstance(d,dict) else d
    m={x['video_id']:x for x in vs}
    print(f,len(vs),sum(v in m for v in ids))
    for v in ids:
        if v in m: print(' ',v,m[v].get('published_at_utc'),m[v].get('title'),m[v].get('duration_sec'),m[v].get('is_btc_analysis'))
print(list(vs[0].keys()))
for v in ids:
    print(v, os.path.exists(B+f'raw/tiabtc/text/{v}.txt'), os.path.exists(B+f'annotations_vision/frames_ocr/{v}.txt'), len(os.listdir(B+f'raw/tiabtc/keyframes/{v}')) if os.path.isdir(B+f'raw/tiabtc/keyframes/{v}') else None)
d=json.load(open(B+'annotations_vision/playbook_families.json'))
print(json.dumps(d,ensure_ascii=False)[:4000])
print([s for s in os.listdir(B+'annotations_vision/sheets') if any(v in s for v in ids)])
