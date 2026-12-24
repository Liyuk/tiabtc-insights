#!/usr/bin/env python3
"""(batch38: is_btc_analysis taken from channel_index_2024_extra.json when present, because the 2y index marks two 2024-extra videos False as out-of-window.) Append metadata-only records to records.jsonl for batch38 videos missing from it (meta + publish spot price), so compute_plans.py can align market data."""
import json, csv, datetime as dt, os
B = '/workspace/tiabtc-dataset/'
recs = {json.loads(l)['meta']['video_id'] for l in open(B + 'records.jsonl')}
idx = {x['video_id']: x for x in json.load(open(B + 'raw/tiabtc/index/channel_index_2y.json'))['videos']}
extra = {x['video_id']: x for x in json.load(open(B + 'raw/tiabtc/index/channel_index_2024_extra.json'))['videos']}
for k, e in extra.items():
    if k in idx and not idx[k].get('published_at_utc'):
        idx[k] = dict(idx[k], published_at_utc=e['published_at_utc'], subtitle_source=idx[k].get('subtitle_source') or e.get('subtitle_source'))
    elif k not in idx:
        idx[k] = e
rows = sorted((int(r['open_time_ms']), float(r['close'])) for r in csv.DictReader(open(B + 'market/BTCUSDT_15m.csv')))
def spot(pub):
    p = int(dt.datetime.fromisoformat(pub.replace('Z', '+00:00')).timestamp() * 1000)
    return [cl for t, cl in rows if t + 900000 <= p][-1]
add = []
for v in json.load(open(B + 'annotations_vision/batch38_ids.json')):
    if v in recs:
        continue
    x = idx[v]
    tp = next((f"raw/tiabtc/{y}/{v}_transcript.json" for y in ('2026','2025','2024') if os.path.exists(B + f"raw/tiabtc/{y}/{v}_transcript.json")), f"raw/tiabtc/2026/{v}_transcript.json")
    add.append({"meta": {"video_id": v, "title": x['title'], "url": x['url'], "published_at_utc": x['published_at_utc'], "duration_sec": x['duration_sec'],
                         "is_btc_analysis": extra.get(v, {}).get('is_btc_analysis', x['is_btc_analysis']), "skip_reason": None, "subtitle_source": x.get('subtitle_source'),
                         "transcript_path": tp if os.path.exists(B + tp) else None,
                         "record_note": "元信息记录（batch38 补充）：仅含元信息与发布时现货价，未抽取点位/逻辑；计划卡见 trade_plans.jsonl"},
                "freshness_check": {"video_reference_price": None, "publish_spot_price": spot(x['published_at_utc']),
                                    "publish_spot_rule": "close of last 15m candle fully closed before published_at_utc"}})
with open(B + 'records.jsonl', 'a') as f:
    for a in add:
        f.write(json.dumps(a, ensure_ascii=False) + '\n')
print(len(add), 'added')
