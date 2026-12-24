#!/usr/bin/env python3
"""Convert Mac-pulled 2024-01-01..2024-12-22 raw (raw/mac_pull_2024extra) into raw/tiabtc/2024/<id>_{meta,transcript}.json
and raw/tiabtc/text/<id>.txt using the same schema/logic as merge_mac_pull.py. Never overwrites the existing 2y files."""
import json, glob, os, csv, datetime as dt, collections
ROOT = '/workspace/tiabtc-dataset'
RAW = ROOT + '/raw/tiabtc'
SRC = ROOT + '/raw/mac_pull_2024extra/data'
PREF = ['zh-Hant', 'zh', 'zh-Hans', 'zh-TW', 'zh-HK', 'zh-CN', 'zh-SG', 'en']
dates = json.load(open(ROOT + '/raw/mac_pull_2024extra/dates_oregon.json'))
todo = json.load(open(ROOT + '/raw/mac_pull_2024extra/todo_2024_extra.json'))
S = {r['video_id']: r for r in csv.DictReader(open(ROOT + '/summary.csv'))}

def utc(s): return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc)
def parse_json3(path):
    j = json.load(open(path, encoding='utf-8'))
    segs = []
    for e in j.get('events', []):
        if not e.get('segs'): continue
        text = ''.join(x.get('utf8', '') for x in e['segs']).replace('\n', ' ').strip()
        if not text: continue
        st = e.get('tStartMs', 0)
        segs.append({'text': text, 'start_ms': st, 'end_ms': st + e.get('dDurationMs', 0)})
    return segs

NONBTC = {
    'b14PRbV679E': '非BTC：订单流/盘口教学课程，非行情分析',
    'RFWC2pmIOsk': '非BTC：读书节目《思想致富》',
    '3ou2LWojnx4': '非BTC：读书节目《思想致富》',
    '-3weyeJDadM': '非BTC：Tesla 特斯拉个股分析',
    '1WpTDM8NM5g': '非BTC：读书节目《富人是怎么想的》',
}
NOTES = {
    'ORFNtMqcCXI': 'BTC 行情分析（开场“我们来更新比特币的行情”，周线/日线分析）；旧 summary.csv 误标 is_btc_analysis=False，已按字幕更正',
    '5HQhzyZqT4o': 'BTC 行情分析（开场“我们来更新比特币的行情”，日线分析）；旧 summary.csv 误标 is_btc_analysis=False，已按字幕更正',
    'San2WMM-e8Y': 'BTC 相关加更：讲资金费率过滤的定投策略，非当日行情分析；沿用旧 summary.csv 的 is_btc_analysis=True',
}
stats = collections.Counter()
entries = []
for it in todo:
    vid = it['video_id']; order = it['order']
    vdir = os.path.join(SRC, vid)
    m = json.load(open(os.path.join(vdir, vid + '_meta.json'), encoding='utf-8'))
    pd = dates[vid]['publishDate']
    t = utc(pd)
    pub = t.strftime('%Y-%m-%dT%H:%M:%SZ')
    epoch = int(t.timestamp())
    assert '2024-01-01T00:00:00Z' <= pub < '2024-12-23T00:00:00Z', (vid, pub)
    assert t.year == 2024
    d = RAW + '/2024'
    mp = os.path.join(d, vid + '_meta.json')
    assert not os.path.exists(mp) or json.load(open(mp)).get('published_source', '').startswith('YouTube innertube'), vid
    meta = {'video_id': vid, 'title': m.get('title'), 'url': 'https://www.youtube.com/watch?v=' + vid,
            'published_at_utc': pub, 'published_epoch': epoch,
            'published_source': 'YouTube innertube playerMicroformatRenderer.publishDate (fetched via oregon; yt-dlp web_embedded omits timestamp)',
            'published_precision': 'second',
            'upload_date': m.get('upload_date'), 'duration_sec': m.get('duration'), 'language': m.get('language'),
            'view_count': m.get('view_count'), 'live_status': m.get('live_status'),
            'manual_subtitle_langs': m.get('manual_subtitle_langs'),
            'auto_caption_langs_sample': (m.get('auto_caption_langs') or [])[:20],
            'fetched_via': 'yt-dlp (mac, player_client=%s)' % m.get('player_client'),
            'fetched_at_utc': m.get('fetched_at_utc')}
    json.dump(meta, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    stats['meta_written'] += 1

    files = glob.glob(os.path.join(vdir, vid + '*.json3'))
    avail = {os.path.basename(f)[len(vid) + 1:-len('.json3')]: f for f in files}
    manual = set(m.get('manual_subtitle_langs') or [])
    pick = next((l for l in PREF if l in avail and l in manual), None)
    kind = 'manual' if pick else None
    if not pick:
        pick = next((l for l in PREF if l in avail), None)
        if pick: kind = 'auto'
    n = 0; tstat = 'no_subtitles'
    if pick:
        segs = parse_json3(avail[pick]); n = len(segs)
        if n == 0: tstat = 'empty_subtitles'
        else:
            json.dump({'video_id': vid, 'fetched_via': 'yt-dlp (mac)', 'subtitle_source': kind, 'language_code': pick,
                       'available_manual_langs': sorted(manual), 'transcript': segs,
                       'transcript_only_text': ' '.join(s['text'] for s in segs)},
                      open(os.path.join(d, vid + '_transcript.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
            with open(RAW + '/text/' + vid + '.txt', 'w', encoding='utf-8') as fh:
                for s in segs:
                    fh.write('[%d:%02d|%d] %s\n' % (s['start_ms'] // 60000, (s['start_ms'] // 1000) % 60, s['start_ms'] // 1000, s['text']))
            tstat = 'fetched'
    stats['tr_' + tstat] += 1
    is_btc = vid not in NONBTC
    entries.append({'order': order, 'video_id': vid, 'title': m.get('title'), 'url': 'https://www.youtube.com/watch?v=' + vid,
        'published_at_utc': pub, 'published_source': meta['published_source'], 'published_precision': 'second',
        'published_day_tubealfred': S[vid]['published_day_tubealfred'] or None,
        'duration_sec': m.get('duration'), 'in_2y_window': False, 'in_2024_extra_window': True,
        'is_btc_analysis': is_btc, 'classification_note': NONBTC.get(vid) or NOTES.get(vid),
        'legacy_is_btc_analysis': S[vid]['is_btc_analysis'] == 'True',
        'selected_for_sample': False, 'batch': None,
        'skip_reason': None if is_btc else NONBTC[vid],
        'subtitle_source': kind, 'transcript_status': ('fetched:yt-dlp:mac' if tstat == 'fetched' else tstat),
        'record_status': 'pending', 'upload_date': m.get('upload_date'),
        'published_day': pub[:10], 'transcript_segments': n,
        'meta_path': 'raw/tiabtc/2024/%s_meta.json' % vid,
        'transcript_path': ('raw/tiabtc/2024/%s_transcript.json' % vid) if tstat == 'fetched' else None,
        'text_path': ('raw/tiabtc/text/%s.txt' % vid) if tstat == 'fetched' else None})

entries.sort(key=lambda e: e['published_at_utc'], reverse=True)
btc = [e for e in entries if e['is_btc_analysis']]
skipped = [e for e in entries if not e['is_btc_analysis']]
batches = []
for i in range(0, len(btc), 20):
    bid = 'batch%d' % (26 + i // 20)
    chunk = btc[i:i + 20]
    for e in chunk: e['batch'] = bid
    json.dump([e['video_id'] for e in chunk], open(ROOT + '/annotations_vision/%s_ids.json' % bid, 'w'), ensure_ascii=False)
    batches.append({'batch_id': bid, 'count': len(chunk), 'newest_published_at_utc': chunk[0]['published_at_utc'],
                    'oldest_published_at_utc': chunk[-1]['published_at_utc'], 'ids_file': 'annotations_vision/%s_ids.json' % bid})

idx = {'channel': 'tiabtc', 'window': '2024-01-01T00:00:00Z..2024-12-22T23:59:59Z (2024 videos not in the 2y dataset)',
       'window_rule': 'published_at_utc >= 2024-01-01T00:00:00Z and < 2024-12-23T00:00:00Z; source_order 514..767 of channel /videos flat list; newest 7acqwNqpCRI, oldest W6SKSWgvrXs; next older fIFBcXFpMfI (order 768) = 2023-12-30T08:13:45Z',
       'sort': 'published_at_utc descending (newest first), matching batch26.. order',
       'total_videos_in_window': len(entries), 'btc_count': len(btc), 'skipped_non_btc_count': len(skipped),
       'batches': batches, 'videos': entries}
json.dump(idx, open(RAW + '/index/channel_index_2024_extra.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
json.dump({'note': '2024-01-01..2024-12-22 UTC 窗口内的非 BTC 视频（不进入 BTC 蒸馏批次）', 'count': len(skipped),
           'videos': [{'video_id': e['video_id'], 'title': e['title'], 'url': e['url'], 'published_at_utc': e['published_at_utc'],
                       'published_day': e['published_day'], 'source_order': e['order'], 'is_btc': False, 'reason': e['skip_reason'],
                       'subtitle_status': e['transcript_status']} for e in skipped]},
          open(RAW + '/index/skipped_2024_extra.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(dict(stats)); print('entries', len(entries), 'btc', len(btc), 'skipped', len(skipped)); print(json.dumps(batches, ensure_ascii=False, indent=0))
