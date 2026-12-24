import json
rs=[json.loads(l) for l in open('/workspace/tiabtc-dataset/records.jsonl')]
ids=[r['meta']['video_id'] for r in rs]
print(len(ids),len(set(ids)))
b8=json.load(open('/workspace/tiabtc-dataset/annotations_vision/batch8_ids.json'))
for r in rs:
  if r['meta']['video_id'] in b8: print(r['meta']['video_id'], r['meta']['published_at_utc'], r['meta']['title'], r['freshness_check']['publish_spot_price'], r['meta']['transcript_path'])
