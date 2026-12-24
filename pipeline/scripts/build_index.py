#!/usr/bin/env python3
"""Build channel index from flat playlist + public RSS (exact publish time for latest 15).
Resumable: merges per-video metadata already saved under raw/tiabtc/<year>/<video_id>.meta.json if present."""
import csv, json, re, pathlib, xml.etree.ElementTree as ET
from datetime import datetime, timezone
ROOT = pathlib.Path(__file__).resolve().parents[1]
flat = json.load(open(ROOT/'raw/tiabtc/flat_list.json'))
ns={'a':'http://www.w3.org/2005/Atom','yt':'http://www.youtube.com/xml/schemas/2015'}
rss={}
rssf = ROOT/'raw/tiabtc/index/channel_rss.xml'
if rssf.exists():
    for e in ET.parse(rssf).getroot().findall('a:entry',ns):
        rss[e.find('yt:videoId',ns).text]=e.find('a:published',ns).text
NONBTC = re.compile(r'^\s*\$(NVDA|TSLA|AAPL|SNDK)|八字', re.I)
rows=[]; btc=0
for i,x in enumerate(flat['entries']):
    vid=x['id']; title=x.get('title') or ''
    pub=rss.get(vid); src='rss' if pub else None
    year = pub[:4] if pub else 'unknown'
    mf = ROOT/'raw/tiabtc'/year/f'{vid}.meta.json'
    if mf.exists():
        m=json.load(open(mf)); ts=m.get('timestamp') or m.get('release_timestamp')
        if ts: pub=datetime.fromtimestamp(ts,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'); src='yt-dlp'
    if pub and pub.endswith('+00:00'): pub=pub[:-6]+'Z'
    is_btc = bool(re.search(r'BTC|比特幣|比特币', title, re.I))
    skip=None; selected=False
    if not is_btc:
        skip='非BTC：标题为个股/八字内容' if NONBTC.search(title) else '非BTC'
    elif btc<20:
        btc+=1; selected=True
    else:
        skip='BTC 但超出最近20条样本范围'
    rows.append(dict(order=i+1, video_id=vid, title=title, url=f'https://www.youtube.com/watch?v={vid}',
        published_at_utc=pub, published_source=src, duration_sec=x.get('duration'),
        is_btc_analysis=is_btc, selected_for_sample=selected, skip_reason=skip,
        subtitle_source=None, transcript_status='blocked_youtube_ip'))
with open(ROOT/'summary.csv','w',newline='') as f:
    w=csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
json.dump(rows, open(ROOT/'raw/tiabtc/index/channel_index.json','w'), ensure_ascii=False, indent=1)
print(len(rows), 'rows; sample', sum(r['selected_for_sample'] for r in rows))
