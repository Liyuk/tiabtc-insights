import json, glob, os
B='/workspace/tiabtc-dataset/'
ids=json.load(open(B+'annotations_vision/batch33_ids.json'))
R={json.loads(l)['meta']['video_id']:json.loads(l) for l in open(B+'records.jsonl')}
for v in ids:
  m=R[v]['meta'] if v in R else json.load(open(glob.glob(B+f'raw/tiabtc/20??/{v}_meta.json')[0]))
  print(v, m.get('published_at_utc'), m.get('duration_sec'), m.get('is_btc_analysis'), (m.get('title') or '')[:60], 'rec' if v in R else 'norec', 'kf-exists' if os.path.isdir(B+'raw/tiabtc/keyframes/'+v) else '')
