#!/usr/bin/env python3
"""Resumable: fetch exact publish timestamp (yt-dlp -j) for every id in flat_list_2y.json -> raw/tiabtc/index/dates/<id>.json"""
import json, subprocess, pathlib, time, datetime as dt, sys
from concurrent.futures import ThreadPoolExecutor
ROOT = pathlib.Path(__file__).resolve().parents[1]; D = ROOT/'raw/tiabtc/index/dates'; D.mkdir(parents=True, exist_ok=True)
YT = str(ROOT/'.venv/bin/yt-dlp')
ids = [e['id'] for e in json.load(open(ROOT/'raw/tiabtc/flat_list_2y.json'))['entries']]
if len(sys.argv) > 1: ids = ids[:int(sys.argv[1])]
def one(vid):
    p = D/f'{vid}.json'
    if p.exists(): return 'skip'
    for i in range(3):
        r = subprocess.run([YT,'--no-warnings','-j','--skip-download','--',vid], capture_output=True, text=True, timeout=180)
        if r.returncode == 0:
            info = json.loads(r.stdout); ts = info.get('release_timestamp') or info.get('timestamp')
            p.write_text(json.dumps({'video_id': vid, 'timestamp': ts, 'published_at_utc': dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if ts else None,
                'upload_date': info.get('upload_date'), 'duration_sec': info.get('duration'), 'title': info.get('title'),
                'manual_subtitle_langs': sorted((info.get('subtitles') or {}).keys()), 'live_status': info.get('live_status')}, ensure_ascii=False))
            return 'ok'
        time.sleep(10*(i+1))
    (D.parent/'dates_failed.log').open('a').write(vid+' '+r.stderr[-200:]+'\n'); return 'fail'
with ThreadPoolExecutor(4) as ex:
    res = list(ex.map(one, ids))
print({k: res.count(k) for k in set(res)})
