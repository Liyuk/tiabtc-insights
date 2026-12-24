import json,os,glob,sys
"""b26_select.py : verify the 2024 backfill batch28 ids (41st-60th BTC videos of 2024-01-01..2024-12-22 window,
newest first) against channel_index_2024_extra.json and list meta/transcript/keyframe status.
--write regenerates annotations_vision/batch28_ids.json from the index (only if it differs)."""
os.chdir('/workspace/tiabtc-dataset')
idx=json.load(open('raw/tiabtc/index/channel_index_2024_extra.json'))['videos']
btc=[v for v in idx if v['is_btc_analysis']]
btc.sort(key=lambda r: r['published_at_utc'], reverse=True)
sel=btc[40:60]
cur=json.load(open('annotations_vision/batch28_ids.json'))
print('btc in 2024 window', len(btc), 'sel', len(sel), 'matches existing batch28_ids', [r['video_id'] for r in sel]==cur)
rec=set(json.loads(l)['meta']['video_id'] for l in open('records.jsonl'))
for i,r in enumerate(sel):
    v=r['video_id']
    has_meta=os.path.exists(f"raw/tiabtc/2024/{v}_meta.json")
    has_kf=os.path.isdir(f"raw/tiabtc/keyframes/{v}")
    print(i+1, v, r['published_at_utc'], r['published_day'], r['duration_sec'], 'rec' if v in rec else 'NOREC', 'meta' if has_meta else 'NOMETA', 'txt' if os.path.exists(f"raw/tiabtc/text/{v}.txt") else 'NOTXT', 'KFEXIST' if has_kf else '', r['title'][:40])
if '--write' in sys.argv:
    assert len(sel)==20
    json.dump([r['video_id'] for r in sel], open('annotations_vision/batch28_ids.json','w'))
    print('written')
