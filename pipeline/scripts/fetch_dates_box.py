#!/usr/bin/env python3
"""Resumable: exact publish timestamp via yt-dlp -j on the box for 2y BTC videos lacking published_at_utc.
Writes raw/tiabtc/index/dates/<id>.json (same format as before). Polite single thread."""
import json, subprocess, pathlib, time, datetime as dt, random, sys
ROOT = pathlib.Path('/workspace/tiabtc-dataset'); D = ROOT/'raw/tiabtc/index/dates'; D.mkdir(parents=True, exist_ok=True)
YT = str(ROOT/'.venv/bin/yt-dlp')
idx = json.load(open(ROOT/'raw/tiabtc/index/channel_index_2y.json'))['videos']
ids = [v['video_id'] for v in idx if v.get('in_2y_window') and not v.get('published_at_utc')]
if 'MUuiZEQq_7k' not in ids and not (D/'MUuiZEQq_7k.json').exists(): ids.insert(0, 'MUuiZEQq_7k')
todo = [i for i in ids if not (D/f'{i}.json').exists()]
print('todo', len(todo), flush=True)
ok = fail = 0; consec = 0
for n, vid in enumerate(todo, 1):
    res = None
    for i in range(3):
        p = subprocess.run([YT, '--no-warnings', '--ignore-no-formats-error', '-j', '--skip-download', '--', vid], capture_output=True, text=True, timeout=180)
        if p.returncode == 0:
            res = p; break
        if 'not a bot' in p.stderr or '429' in p.stderr:
            time.sleep(30 * (i + 1))
        else:
            time.sleep(3)
    if res is None:
        fail += 1; consec += 1
        open(D.parent/'dates_failed.log', 'a').write(vid + ' ' + p.stderr[-200:].replace('\n', ' ') + '\n')
        if consec >= 5:
            print('5 consecutive failures, stopping', flush=True); break
    else:
        consec = 0; ok += 1
        info = json.loads(res.stdout); ts = info.get('release_timestamp') or info.get('timestamp')
        (D/f'{vid}.json').write_text(json.dumps({'video_id': vid, 'timestamp': ts, 'published_at_utc': dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if ts else None,
            'upload_date': info.get('upload_date'), 'duration_sec': info.get('duration'), 'title': info.get('title'),
            'manual_subtitle_langs': sorted((info.get('subtitles') or {}).keys()), 'live_status': info.get('live_status'),
            'fetched_via': 'yt-dlp box'}, ensure_ascii=False))
    if n % 10 == 0: print(f'[{n}/{len(todo)}] ok={ok} fail={fail}', flush=True)
    time.sleep(random.uniform(1.5, 3.0))
print('DONE ok', ok, 'fail', fail, flush=True)
