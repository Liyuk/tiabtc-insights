#!/usr/bin/env python3
"""Merge Mac-pulled raw data (~/tiabtc_pull -> raw/mac_pull) into raw/tiabtc/<year>/<id>_{meta,transcript}.json
in the Round-1 normalized format; update channel_index_2y.json, summary.csv, summary.md.
Never overwrites existing Round-1 transcripts/meta."""
import json, glob, os, csv, re, shutil, collections, datetime as dt
ROOT = '/workspace/tiabtc-dataset'
RAW = ROOT + '/raw/tiabtc'
SRC = ROOT + '/raw/mac_pull/data'
PREF = ['zh-Hant', 'zh', 'zh-Hans', 'zh-TW', 'zh-HK', 'zh-CN', 'zh-SG', 'en']

def utc(ts): return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
def rss_norm(s):
    return dt.datetime.fromisoformat(s).astimezone(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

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

def parse_vtt(path):
    segs, lines = [], open(path, encoding='utf-8').read().splitlines()
    i = 0
    def ms(t):
        h, m, s = t.split(':'); return int((int(h) * 3600 + int(m) * 60 + float(s)) * 1000)
    while i < len(lines):
        m = re.match(r'(\d\d:\d\d:\d\d\.\d+) --> (\d\d:\d\d:\d\d\.\d+)', lines[i])
        if m:
            txt = []
            i += 1
            while i < len(lines) and lines[i].strip():
                txt.append(re.sub(r'<[^>]+>', '', lines[i])); i += 1
            t = ' '.join(txt).strip()
            if t and (not segs or segs[-1]['text'] != t):
                segs.append({'text': t, 'start_ms': ms(m.group(1)), 'end_ms': ms(m.group(2))})
        i += 1
    return segs

rss = {}
rp = ROOT + '/raw/mac_pull/rss_published.json'
if os.path.exists(rp): rss = json.load(open(rp))

idx_path = RAW + '/index/channel_index_2y.json'
idx = json.load(open(idx_path))
videos = idx['videos']
by_id = {v['video_id']: v for v in videos}

existing_tr = {os.path.basename(p)[:-len('_transcript.json')]: p for p in glob.glob(RAW + '/*/*_transcript.json')}
existing_meta = {os.path.basename(p)[:-len('_meta.json')]: p for p in glob.glob(RAW + '/*/*_meta.json')}

stats = collections.Counter()
report = []
for vdir in sorted(glob.glob(SRC + '/*/')):
    vid = os.path.basename(vdir.rstrip('/'))
    mp = os.path.join(vdir, vid + '_meta.json')
    if not os.path.exists(mp):
        stats['no_meta'] += 1; continue
    m = json.load(open(mp, encoding='utf-8'))
    ts = m.get('release_timestamp') or m.get('timestamp')
    if ts:
        pub, prec, src = utc(ts), 'second', 'yt-dlp timestamp'
    elif vid in rss:
        pub, prec, src = rss_norm(rss[vid]), 'second', 'channel RSS <published>'
    else:
        pub, prec, src = None, 'day', 'yt-dlp upload_date (day only)'
    ud = m.get('upload_date')
    # year dir: exact ts if known, else existing index value, else upload_date year
    known = pub or (by_id.get(vid) or {}).get('published_at_utc')
    year = known[:4] if known else (ud[:4] if ud else 'unknown')
    d = os.path.join(RAW, year); os.makedirs(d, exist_ok=True)

    if vid not in existing_meta:
        meta = {'video_id': vid, 'title': m.get('title'), 'url': 'https://www.youtube.com/watch?v=' + vid,
                'published_at_utc': pub, 'published_epoch': ts if ts else (int(dt.datetime.strptime(pub, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=dt.timezone.utc).timestamp()) if pub else None),
                'published_source': src, 'published_precision': prec,
                'upload_date': ud, 'duration_sec': m.get('duration'), 'language': m.get('language'),
                'view_count': m.get('view_count'), 'live_status': m.get('live_status'),
                'manual_subtitle_langs': m.get('manual_subtitle_langs'),
                'auto_caption_langs_sample': (m.get('auto_caption_langs') or [])[:20],
                'fetched_via': 'yt-dlp (mac, player_client=%s)' % m.get('player_client'),
                'fetched_at_utc': m.get('fetched_at_utc')}
        json.dump(meta, open(os.path.join(d, vid + '_meta.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        stats['meta_written'] += 1

    # transcript
    tstat = None; kind = lang = None; n = 0
    if vid in existing_tr:
        tstat = 'kept_existing'
    else:
        files = glob.glob(os.path.join(vdir, vid + '*.json3')) + glob.glob(os.path.join(vdir, vid + '*.vtt'))
        avail = {}
        for f in files:
            b = os.path.basename(f)[len(vid) + 1:]
            lg = b.rsplit('.', 1)[0]
            if lg not in avail or f.endswith('.json3'): avail[lg] = f
        manual = set(m.get('manual_subtitle_langs') or [])
        pick = next((l for l in PREF if l in avail and l in manual), None)
        if pick: kind = 'manual'
        else:
            pick = next((l for l in PREF if l in avail), None)
            if pick: kind = 'auto' if pick not in manual else 'manual'
        if not pick:
            tstat = 'no_subtitles'
        else:
            lang = pick
            segs = parse_json3(avail[pick]) if avail[pick].endswith('.json3') else parse_vtt(avail[pick])
            n = len(segs)
            if n == 0:
                tstat = 'empty_subtitles'
            else:
                json.dump({'video_id': vid, 'fetched_via': 'yt-dlp (mac)', 'subtitle_source': kind, 'language_code': lang,
                           'available_manual_langs': sorted(manual), 'transcript': segs,
                           'transcript_only_text': ' '.join(s['text'] for s in segs)},
                          open(os.path.join(d, vid + '_transcript.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
                txt_dir = RAW + '/text'; os.makedirs(txt_dir, exist_ok=True)
                with open(os.path.join(txt_dir, vid + '.txt'), 'w', encoding='utf-8') as fh:
                    for s in segs:
                        fh.write('[%d:%02d|%d] %s\n' % (s['start_ms'] // 60000, (s['start_ms'] // 1000) % 60, s['start_ms'] // 1000, s['text']))
                tstat = 'fetched'
    stats['tr_' + str(tstat)] += 1
    report.append({'video_id': vid, 'year': year, 'published_at_utc': pub, 'precision': prec, 'upload_date': ud,
                   'transcript': tstat, 'subtitle_source': kind, 'lang': lang, 'segments': n})

# add new video MUuiZEQq_7k to index if missing
for r in report:
    if r['video_id'] not in by_id:
        mp = os.path.join(SRC, r['video_id'], r['video_id'] + '_meta.json')
        m = json.load(open(mp, encoding='utf-8'))
        title = m.get('title') or ''
        is_btc = 'BTC' in title.upper() or '比特幣' in title
        nv = {'order': 0, 'video_id': r['video_id'], 'title': title, 'url': 'https://www.youtube.com/watch?v=' + r['video_id'],
              'published_at_utc': r['published_at_utc'], 'published_source': 'channel RSS <published>' if r['published_at_utc'] else None,
              'published_precision': 'second' if r['published_at_utc'] else None, 'published_day_tubealfred': None,
              'duration_sec': m.get('duration'), 'in_2y_window': True, 'is_btc_analysis': is_btc,
              'classification_note': 'added later: published after flat list pull', 'selected_for_sample': False, 'batch': None,
              'skip_reason': None if is_btc else '非BTC', 'subtitle_source': None, 'transcript_status': 'not_fetched', 'record_status': 'pending'}
        videos.insert(0, nv); by_id[r['video_id']] = nv
        stats['index_added_new'] += 1

rep_by = {r['video_id']: r for r in report}
# exact timestamps fetched on the box (raw/tiabtc/index/dates/<id>.json)
box_dates = {}
for p in glob.glob(RAW + '/index/dates/*.json'):
    dd = json.load(open(p, encoding='utf-8'))
    if dd.get('published_at_utc'): box_dates[dd['video_id']] = dd
for v in videos:
    dd = box_dates.get(v['video_id'])
    if dd:
        if not v.get('published_at_utc'):
            v['published_at_utc'] = dd['published_at_utc']; v['published_source'] = 'yt-dlp timestamp'; v['published_precision'] = 'second'
        if dd.get('upload_date') and not v.get('upload_date'): v['upload_date'] = dd['upload_date']
        if v.get('duration_sec') is None and dd.get('duration_sec') is not None: v['duration_sec'] = dd['duration_sec']
        # propagate exact ts into per-video meta if it was day-only
        for mp in glob.glob(RAW + '/*/' + v['video_id'] + '_meta.json'):
            mm = json.load(open(mp, encoding='utf-8'))
            if not mm.get('published_at_utc'):
                mm['published_at_utc'] = dd['published_at_utc']; mm['published_epoch'] = dd.get('timestamp')
                mm['published_source'] = 'yt-dlp timestamp'; mm['published_precision'] = 'second'
                json.dump(mm, open(mp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)

for v in videos:
    r = rep_by.get(v['video_id'])
    if r:
        if not v.get('published_at_utc') and r['published_at_utc']:
            v['published_at_utc'] = r['published_at_utc']; v['published_precision'] = 'second'
            v['published_source'] = 'channel RSS <published>'
        if r['upload_date']:
            v['upload_date'] = r['upload_date']
        if v.get('duration_sec') is None:
            pass
        if r['transcript'] == 'fetched':
            v['transcript_status'] = 'fetched:yt-dlp:mac'; v['subtitle_source'] = r['subtitle_source']
        elif r['transcript'] in ('no_subtitles', 'empty_subtitles'):
            v['transcript_status'] = r['transcript']
    # fill day precision from upload_date where no exact ts
    if not v.get('published_at_utc') and v.get('upload_date'):
        ud = v['upload_date']; v['published_day'] = '%s-%s-%s' % (ud[:4], ud[4:6], ud[6:8])
        v['published_precision'] = 'day'
    elif v.get('published_at_utc'):
        v['published_precision'] = 'second'
        v['published_day'] = v['published_at_utc'][:10]
    elif v.get('published_day_tubealfred'):
        v['published_day'] = v['published_day_tubealfred']; v['published_precision'] = 'day'
    # transcript status from disk
    vid = v['video_id']
    if not str(v.get('transcript_status', '')).startswith('fetched'):
        hits = glob.glob(RAW + '/*/' + vid + '_transcript.json')
        if hits: v['transcript_status'] = 'fetched:disk'

json.dump(idx, open(idx_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
cols = list(csv.DictReader(open(ROOT + '/summary.csv', encoding='utf-8')).fieldnames)
for c in ['upload_date', 'published_day']:
    if c not in cols: cols.append(c)
with open(ROOT + '/summary.csv', 'w', encoding='utf-8', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=cols, extrasaction='ignore'); w.writeheader()
    for v in videos: w.writerow({k: ('' if v.get(k) is None else v.get(k)) for k in cols})

json.dump({'stats': stats, 'report': report}, open(ROOT + '/raw/mac_pull/merge_report.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(dict(stats))

win = [v for v in videos if v.get('in_2y_window') and v.get('is_btc_analysis')]
print('2y BTC videos:', len(win))
print('exact second ts:', sum(1 for v in win if v.get('published_at_utc')))
print('day precision only:', sum(1 for v in win if not v.get('published_at_utc') and v.get('published_day')))
print('no date at all:', sum(1 for v in win if not v.get('published_at_utc') and not v.get('published_day')))
print('transcript fetched:', sum(1 for v in win if str(v.get('transcript_status', '')).startswith('fetched')))
print('transcript status:', collections.Counter(v.get('transcript_status') for v in win))
bym = collections.defaultdict(lambda: collections.Counter())
for v in win:
    mon = (v.get('published_day') or 'unknown')[:7]
    bym[mon]['n'] += 1
    if v.get('published_at_utc'): bym[mon]['exact'] += 1
    if str(v.get('transcript_status', '')).startswith('fetched'): bym[mon]['tr'] += 1
for mon in sorted(bym): print(mon, dict(bym[mon]))
