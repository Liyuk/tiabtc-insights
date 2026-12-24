#!/usr/bin/env python3
"""Resumable: fetch exact metadata + original-language subtitles for videos.
Usage: fetch_raw.py VIDEO_ID [VIDEO_ID ...]   (or --from-index channel_index_2y.json --btc-only --limit N)
Saves raw/tiabtc/<year>/<id>_meta.json and <id>_transcript.json. Skips ids already saved.
Metadata: yt-dlp -j (exact epoch timestamp). Subtitles: yt-dlp manual subs preferred (zh-Hant > zh > zh-Hans > zh-TW > zh-HK > zh-CN), else auto.
TubeAlfred-fetched transcripts already on disk are kept (not overwritten)."""
import sys, json, subprocess, pathlib, time, datetime as dt
ROOT = pathlib.Path(__file__).resolve().parents[1]; RAW = ROOT/'raw/tiabtc'
YTDLP = str(ROOT/'.venv/bin/yt-dlp')
PREF = ['zh-Hant','zh','zh-Hans','zh-TW','zh-HK','zh-CN','zh-SG','en']
def utc(ts): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def run(args, tries=3):
    for i in range(tries):
        p = subprocess.run([YTDLP, '--no-warnings', *args], capture_output=True, text=True, timeout=180)
        if p.returncode == 0: return p
        err = p.stderr[-500:]
        if 'not a bot' in err or '429' in err: time.sleep(20*(i+1))
        else: time.sleep(3)
    return p
def fetch(vid):
    p = run(['-j','--skip-download','--',vid])
    if p.returncode != 0: return {'video_id': vid, 'status': 'meta_failed', 'error': p.stderr[-400:]}
    info = json.loads(p.stdout)
    ts = info.get('release_timestamp') or info.get('timestamp')
    year = utc(ts)[:4] if ts else 'unknown'
    d = RAW/year; d.mkdir(parents=True, exist_ok=True)
    subs = info.get('subtitles') or {}; auto = info.get('automatic_captions') or {}
    manual_langs = sorted(subs.keys())
    meta = {'video_id': vid, 'title': info.get('title'), 'url': f'https://www.youtube.com/watch?v={vid}',
            'published_at_utc': utc(ts) if ts else None, 'published_epoch': ts, 'published_source': 'yt-dlp timestamp',
            'upload_date': info.get('upload_date'), 'duration_sec': info.get('duration'), 'language': info.get('language'),
            'view_count': info.get('view_count'), 'manual_subtitle_langs': manual_langs,
            'auto_caption_langs_sample': sorted(auto.keys())[:20], 'fetched_via': 'yt-dlp',
            'fetched_at_utc': dt.datetime.now(dt.timezone.utc).isoformat()}
    (d/f'{vid}_meta.json').write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    tp = d/f'{vid}_transcript.json'
    if tp.exists():
        return {'video_id': vid, 'status': 'ok_meta_transcript_exists', 'year': year}
    lang = next((l for l in PREF if l in subs), None); kind = 'manual'
    if lang is None:
        # original auto captions usually carry '-orig'
        orig = [l for l in auto if l.endswith('-orig')]
        lang = orig[0] if orig else next((l for l in PREF if l in auto), None); kind = 'auto'
    if lang is None:
        tp.write_text(json.dumps({'video_id': vid, 'subtitle_source': 'none', 'transcript': []}, ensure_ascii=False))
        return {'video_id': vid, 'status': 'no_subtitles', 'year': year}
    tmp = RAW/'_tmp'; tmp.mkdir(exist_ok=True)
    flag = '--write-subs' if kind == 'manual' else '--write-auto-subs'
    p = run(['--skip-download', flag, '--sub-langs', lang, '--sub-format', 'json3', '-o', str(tmp/'%(id)s.%(ext)s'), '--', vid])
    f = tmp/f'{vid}.{lang}.json3'
    if not f.exists():
        return {'video_id': vid, 'status': 'subtitle_download_failed', 'error': p.stderr[-300:], 'year': year}
    j = json.loads(f.read_text()); f.unlink()
    segs = []
    for e in j.get('events', []):
        if not e.get('segs'): continue
        text = ''.join(s.get('utf8','') for s in e['segs']).replace('\n',' ').strip()
        if not text: continue
        st = e.get('tStartMs', 0); segs.append({'text': text, 'start_ms': st, 'end_ms': st + e.get('dDurationMs', 0)})
    tp.write_text(json.dumps({'video_id': vid, 'fetched_via': 'yt-dlp', 'subtitle_source': kind, 'language_code': lang,
        'available_manual_langs': manual_langs, 'transcript': segs,
        'transcript_only_text': ' '.join(s['text'] for s in segs)}, ensure_ascii=False, indent=1))
    return {'video_id': vid, 'status': 'ok', 'year': year, 'subtitle_source': kind, 'lang': lang, 'segments': len(segs)}
if __name__ == '__main__':
    args = sys.argv[1:]; ids = []
    if args and args[0] == '--from-index':
        idx = json.loads((ROOT/'raw/tiabtc/index'/args[1]).read_text())
        lim = int(args[args.index('--limit')+1]) if '--limit' in args else 10**9
        for v in idx:
            if '--btc-only' in args and not v.get('is_btc_analysis'): continue
            ids.append(v['video_id'])
        ids = ids[:lim]
    else: ids = args
    log = RAW/'fetch_log.jsonl'
    for vid in ids:
        if list(RAW.glob(f'*/{vid}_meta.json')) and list(RAW.glob(f'*/{vid}_transcript.json')):
            print(vid, 'skip_exists'); continue
        r = fetch(vid); print(json.dumps(r, ensure_ascii=False), flush=True)
        with open(log, 'a') as fh: fh.write(json.dumps({**r, 'at': dt.datetime.now(dt.timezone.utc).isoformat()}, ensure_ascii=False)+'\n')
        time.sleep(1.5)
