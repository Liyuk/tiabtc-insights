import json, os
B='/workspace/tiabtc-dataset/'
ids=json.load(open(B+'annotations_vision/batch26_ids.json'))
vs=json.load(open(B+'raw/tiabtc/index/channel_index_2y.json'))['videos']
m={x['video_id']:x for x in vs}
for v in ids[:3]: print(m[v])
print(sum(1 for x in vs if x.get('published_at_utc')))
recs=[json.loads(l) for l in open(B+'records.jsonl')]
print(json.dumps(recs[-1],ensure_ascii=False)[:1500])
print(min(json.loads(l)['meta']['published_at_utc'] for l in open(B+'records.jsonl')))
