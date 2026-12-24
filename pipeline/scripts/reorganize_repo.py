#!/usr/bin/env python3
"""Reorganize tiabtc-insights into canonical layout. Idempotent: safe to re-run.
Usage: python3 reorganize_repo.py <repo_root> [--dry-run]
"""
import os, sys, json, csv, shutil, re, glob, subprocess, hashlib
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter, OrderedDict, defaultdict

ROOT = os.path.abspath(sys.argv[1])
DRY = '--dry-run' in sys.argv
LOG = []
def log(*a):
    s = ' '.join(str(x) for x in a); LOG.append(s); print(s)
def P(*p): return os.path.join(ROOT, *p)
def exists(*p): return os.path.exists(P(*p))
def mv(src, dst):
    """move src -> dst (paths relative to ROOT); no-op if src missing and dst present."""
    s, d = P(src), P(dst)
    if not os.path.exists(s):
        if os.path.exists(d): return 'already'
        raise FileNotFoundError(f'missing both {src} and {dst}')
    if os.path.exists(d):
        raise FileExistsError(f'target exists: {dst}')
    if not DRY:
        os.makedirs(os.path.dirname(d), exist_ok=True)
        os.rename(s, d)
    return 'moved'
def is_ad(n): return n.startswith('._')

# ---------- 0. locate legacy vs new ----------
LEGACY = exists('records.jsonl') or exists('raw', 'tiabtc')
log('legacy layout present:', LEGACY)

# ---------- 1. playbook family fix (F9 <- breakout_hold_continuation) ----------
fam_path = 'annotations_vision/playbook_families.json' if exists('annotations_vision', 'playbook_families.json') else 'dataset/playbook_families.json'
plans_path = 'trade_plans.jsonl' if exists('trade_plans.jsonl') else 'dataset/trade_plans.jsonl'
fam = json.load(open(P(fam_path)))
v9 = fam['families']['F9_breakout_continuation_long']['variants']
if 'breakout_hold_continuation' not in v9:
    v9.append('breakout_hold_continuation')
    if not DRY: json.dump(fam, open(P(fam_path), 'w'), ensure_ascii=False, indent=1)
    log('added breakout_hold_continuation to F9 in', fam_path)
mapping = {vt: fid for fid, f in fam['families'].items() for vt in f['variants']}
lines = open(P(plans_path)).read().splitlines()
fixed = 0; out = []
for l in lines:
    p = json.loads(l)
    want = mapping.get(p['playbook_type'])
    if want and p.get('playbook_family') != want:
        p['playbook_family'] = want; fixed += 1
        l = json.dumps(p, ensure_ascii=False)
    out.append(l)
if fixed and not DRY:
    open(P(plans_path), 'w').write('\n'.join(out) + '\n')
log('plans family corrected:', fixed)

if LEGACY and not DRY:
    # rebuild reports in legacy layout with patched base path
    for s in ['scripts/build_plan_reports.py', 'scripts/build_playbook.py']:
        code = open(P(s)).read().replace("'/workspace/tiabtc-dataset/'", repr(ROOT + '/'))
        r = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, cwd=ROOT)
        log('ran', s, 'rc', r.returncode, r.stdout.strip()[-200:], r.stderr.strip()[-300:])
        if r.returncode: sys.exit(1)

# ---------- 2. mapping ----------
recs_path = 'records.jsonl' if exists('records.jsonl') else 'dataset/records.jsonl'
R = [json.loads(l) for l in open(P(recs_path))]
assert len(R) == 513, len(R)
R.sort(key=lambda r: r['meta']['published_at_utc'])
ann = 'annotations_vision' if exists('annotations_vision') else 'pipeline/annotations'
batch_of = {}
for i, f in enumerate(['pilot20_ids.json'] + [f'batch{k}_ids.json' for k in range(2, 26)], 1):
    fp = P(ann, f)
    if not os.path.exists(fp): fp = P('pipeline', 'annotations', f)
    for v in json.load(open(fp)):
        assert v not in batch_of, v
        batch_of[v] = f'B{i:02d}'
assert len(batch_of) == 513
summ_path = next(p for p in ['summary.csv', 'index/channel_summary_all.csv', 'dataset/summary_legacy.csv'] if exists(p))
summ = {r['video_id']: r for r in csv.DictReader(open(P(summ_path)))}
PT = ZoneInfo('America/Los_Angeles')
M = OrderedDict()  # video_id -> info
N = len(R)
for i, r in enumerate(R, 1):
    m = r['meta']; vid = m['video_id']
    dt = datetime.fromisoformat(m['published_at_utc'].replace('Z', '+00:00'))
    d_utc = dt.strftime('%Y-%m-%d')
    info = dict(chrono_id=f'TB-{i:03d}', seq_desc=N - i + 1, source_order=int(summ[vid]['order']) if vid in summ else None,
                batch_id=batch_of[vid], video_id=vid, published_date_utc=d_utc, published_at_utc=m['published_at_utc'],
                published_date_pt=dt.astimezone(PT).strftime('%Y-%m-%d'), year=d_utc[:4], duration_sec=m.get('duration_sec'),
                title=m['title'], url=m['url'], is_btc=bool(m.get('is_btc_analysis', True)),
                legacy_year=None)
    info['stem'] = f"{info['chrono_id']}_{d_utc}_{vid}"
    M[vid] = info
# sanity: chronological & seq
assert [M[v]['chrono_id'] for v in M] == [f'TB-{i:03d}' for i in range(1, 514)]
log('mapping built', len(M), 'first', next(iter(M.values()))['stem'], 'last', list(M.values())[-1]['stem'])

def stem_dir(kind, vid):
    x = M[vid]; return f"raw/{kind}/{x['year']}/{x['stem']}"

# ---------- 3. create dirs ----------
for d in ['index', 'dataset', 'docs', 'reports/profile', 'reports/distillation', 'reports/backtests', 'reports/experiments',
          'pipeline/scripts', 'pipeline/annotations', 'pipeline/legacy', 'raw/meta', 'raw/transcripts', 'raw/transcripts_json',
          'raw/keyframes', 'raw/ocr', 'raw/channel_meta']:
    if not DRY: os.makedirs(P(d), exist_ok=True)

# ---------- 4. move per-video raw files ----------
cnt = Counter()
if exists('raw', 'tiabtc'):
    # locate meta/transcript json per video
    loc = {}
    for y in ['2024', '2025', '2026']:
        dd = P('raw', 'tiabtc', y)
        if os.path.isdir(dd):
            for f in os.listdir(dd):
                if is_ad(f): continue
                if f.endswith('_meta.json'): loc.setdefault(f[:-len('_meta.json')], {})['meta'] = f'raw/tiabtc/{y}/{f}'; loc[f[:-10]]['year'] = y
                elif f.endswith('_transcript.json'): loc.setdefault(f[:-len('_transcript.json')], {})['tj'] = f'raw/tiabtc/{y}/{f}'
    assert set(loc) == set(M), (len(loc), set(loc) ^ set(M))
    for vid, x in M.items():
        x['legacy_year'] = loc[vid]['year']
        cnt['meta:' + mv(loc[vid]['meta'], stem_dir('meta', vid) + '.json')] += 1
        cnt['tj:' + mv(loc[vid]['tj'], stem_dir('transcripts_json', vid) + '.json')] += 1
        cnt['txt:' + mv(f'raw/tiabtc/text/{vid}.txt', stem_dir('transcripts', vid) + '.txt')] += 1
        cnt['kf:' + mv(f'raw/tiabtc/keyframes/{vid}', stem_dir('keyframes', vid))] += 1
    ocr_src = f'{ann}/frames_ocr'
    for vid in M:
        cnt['ocrj:' + mv(f'{ocr_src}/{vid}.json', stem_dir('ocr', vid) + '.json')] += 1
        src_txt = P(ocr_src, vid + '.txt')
        if os.path.exists(src_txt):
            cnt['ocrt:' + mv(f'{ocr_src}/{vid}.txt', stem_dir('ocr', vid) + '.txt')] += 1
        elif not exists(stem_dir('ocr', vid) + '.txt'):
            # generate missing txt from json with the same format as scripts/ocr_txt.py
            rs = json.load(open(P(stem_dir('ocr', vid) + '.json')))
            L = []
            for f in rs:
                fr = f.get('frame', '').replace('/workspace/tiabtc-dataset/', '')
                if 'error' in f:
                    L.append(f"== {fr} | ERROR {f['error']}"); continue
                tf = ' | '.join(f"{a}-{b}:{t}" for a, b, t in f.get('tf_buttons', []))
                L.append(f"== {fr} | tf: {tf} | calib {f.get('calib')}")
                L.append('   lines: ' + '; '.join(f"{l['color']}@{l['y']}={l.get('price')}({l.get('px')})" for l in f.get('lines', [])))
                L.append('   axlbl: ' + '; '.join(f"{a.get('bg')}:{a.get('text')}@{a.get('y')}~{a.get('price_at_row')}" for a in f.get('axis_labels', [])))
            if not DRY: open(P(stem_dir('ocr', vid) + '.txt'), 'w').write('\n'.join(L) + '\n')
            cnt['ocrt:generated'] += 1
log('per-video moves:', dict(cnt))

# ---------- 5. rewrite frame paths inside OCR files ----------
def new_kf_rel(vid): return stem_dir('keyframes', vid)
ocr_changed = 0
if not DRY:
    for vid in M:
        for ext in ['.json', '.txt']:
            fp = P(stem_dir('ocr', vid) + ext)
            s = open(fp).read()
            t = s.replace('/workspace/tiabtc-dataset/raw/tiabtc/keyframes/', 'raw/keyframes/')
            t = re.sub(r'raw/tiabtc/keyframes/([A-Za-z0-9_-]{11})/', lambda mm: (new_kf_rel(mm.group(1)) + '/') if mm.group(1) in M else mm.group(0), t)
            t = t.replace('raw/keyframes/', '\x00')
            # map raw/keyframes/<vid>/ (legacy) -> new
            t = re.sub(r'\x00([A-Za-z0-9_-]{11})/', lambda mm: (new_kf_rel(mm.group(1)) + '/') if mm.group(1) in M else 'raw/keyframes/' + mm.group(1) + '/', t)
            t = t.replace('\x00', 'raw/keyframes/')
            if t != s:
                open(fp, 'w').write(t); ocr_changed += 1
log('ocr files with paths rewritten:', ocr_changed)

# ---------- 6. sheets rename ----------
sheets = f'{ann}/sheets' if exists(ann, 'sheets') else 'pipeline/annotations/sheets'
sc = Counter()
if exists(sheets):
    for f in sorted(os.listdir(P(sheets))):
        if is_ad(f) or f.startswith('.'): continue
        mm = re.match(r'^([A-Za-z0-9_-]{11})_(\d+)\.jpg$', f)
        if mm and mm.group(1) in M:
            sc[mv(f'{sheets}/{f}', f'pipeline/annotations/sheets/{M[mm.group(1)]["stem"]}_{mm.group(2)}.jpg')] += 1
        elif re.match(r'^TB-\d{3}_', f):
            sc['already'] += 1
        else:
            sc['unmatched'] += 1; log('sheet unmatched', f)
log('sheets:', dict(sc))

# ---------- 7. dataset files ----------
def kf_new_from_legacy(path):
    # raw/tiabtc/keyframes/<vid>/<sec>.jpg  or <vid>/<sec>.jpg
    mm = re.search(r'([A-Za-z0-9_-]{11})/(\d+)\.jpg$', path)
    if not mm: return path
    vid = mm.group(1)
    if vid not in M: return path
    return f'{new_kf_rel(vid)}/{mm.group(2)}.jpg'

if not DRY:
    # records
    outR = []
    for r in R:
        vid = r['meta']['video_id']; x = M[vid]
        o = OrderedDict()
        o['chrono_id'] = x['chrono_id']; o['published_date_utc'] = x['published_date_utc']
        o['published_date_pt'] = x['published_date_pt']; o['batch_id'] = x['batch_id']
        for k, v in r.items():
            if k in ('chrono_id', 'published_date_utc', 'published_date_pt', 'batch_id'): continue
            o[k] = v
        tp = o['meta'].get('transcript_path')
        if tp and tp.startswith('raw/tiabtc/'):
            o['meta']['transcript_path'] = stem_dir('transcripts_json', vid) + '.json'
        outR.append(o)
    with open(P('dataset', 'records.jsonl'), 'w') as f:
        for o in outR: f.write(json.dumps(o, ensure_ascii=False) + '\n')
    # plans
    PL = [json.loads(l) for l in open(P(plans_path))]
    def pnum(pid):
        mm = re.search(r'-P(\d+)$', pid); return int(mm.group(1)) if mm else 0
    PL.sort(key=lambda p: (p['published_at_utc'], p['video_id'], pnum(p['plan_id']), p['plan_id']))
    outP = []
    for p in PL:
        vid = p['video_id']; x = M[vid]
        o = OrderedDict()
        o['chrono_id'] = x['chrono_id']; o['published_date_utc'] = x['published_date_utc']; o['batch_id'] = x['batch_id']
        for k, v in p.items():
            if k in ('chrono_id', 'published_date_utc', 'batch_id'): continue
            o[k] = v
        if isinstance(o.get('frames'), list):
            o['frames'] = [kf_new_from_legacy(s) for s in o['frames']]
        ls = o.get('level_selection')
        if isinstance(ls, dict) and isinstance(ls.get('frame'), str):
            ls['frame'] = kf_new_from_legacy(ls['frame'])
        outP.append(o)
    with open(P('dataset', 'trade_plans.jsonl'), 'w') as f:
        for o in outP: f.write(json.dumps(o, ensure_ascii=False) + '\n')
    plan_count = Counter(p['video_id'] for p in PL)

    # playbook files
    for f in ['playbook.md', 'playbook_stats.json', 'playbook_stats.md', 'trade_plans.md']:
        if exists(f): mv(f, 'dataset/' + f)
    if exists(fam_path) and fam_path != 'dataset/playbook_families.json': mv(fam_path, 'dataset/playbook_families.json')
    if exists('annotations_vision', 'playbook_desc.json'): mv('annotations_vision/playbook_desc.json', 'dataset/playbook_desc.json')

    # summary.csv (513, chronological)
    cols = ['chrono_id', 'seq_desc', 'batch_id', 'video_id', 'published_date_utc', 'published_at_utc', 'published_date_pt', 'title',
            'duration_sec', 'publish_spot_price', 't1_close', 't1_pct', 't3_close', 't3_pct', 't7_close', 't7_pct',
            't7_mfe_pct', 't7_mae_pct', 'bias', 'conviction_overall', 'n_structural_levels', 'n_rules', 'record_has_extraction', 'plan_count', 'keyframe_count', 'stem']
    def kfcount(vid):
        d = P(new_kf_rel(vid))
        return len([f for f in os.listdir(d) if f.endswith('.jpg') and not is_ad(f)]) if os.path.isdir(d) else 0
    rows = []
    for o in outR:
        vid = o['meta']['video_id']; x = M[vid]; mo = o.get('market_outcome') or {}
        def g(k, kk):
            v = mo.get(k) or {}; return v.get(kk)
        rows.append(dict(chrono_id=x['chrono_id'], seq_desc=x['seq_desc'], batch_id=x['batch_id'], video_id=vid,
            published_date_utc=x['published_date_utc'], published_at_utc=x['published_at_utc'], published_date_pt=x['published_date_pt'],
            title=x['title'], duration_sec=x['duration_sec'], publish_spot_price=mo.get('publish_spot_price', (o.get('freshness_check') or {}).get('publish_spot_price')),
            t1_close=g('t1_24h', 'close'), t1_pct=g('t1_24h', 'pct_change'), t3_close=g('t3_72h', 'close'), t3_pct=g('t3_72h', 'pct_change'),
            t7_close=g('t7_168h', 'close'), t7_pct=g('t7_168h', 'pct_change'), t7_mfe_pct=g('t7_168h', 'mfe_pct'), t7_mae_pct=g('t7_168h', 'mae_pct'),
            bias=o.get('bias'), conviction_overall=o.get('conviction_overall'), n_structural_levels=len(o['structural_levels']) if 'structural_levels' in o else None,
            n_rules=len(o['logic_and_triggers']) if 'logic_and_triggers' in o else None, record_has_extraction='logic_and_triggers' in o, plan_count=plan_count[vid], keyframe_count=kfcount(vid), stem=x['stem']))
        x['plan_count'] = plan_count[vid]; x['keyframe_count'] = kfcount(vid)
    with open(P('dataset', 'summary.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    log('dataset written')

# ---------- 8. index ----------
if not DRY:
    cols = ['chrono_id', 'seq_desc', 'source_order', 'batch_id', 'video_id', 'published_date_utc', 'published_at_utc', 'published_date_pt',
            'year', 'duration_sec', 'title', 'url', 'is_btc', 'plan_count', 'keyframe_count', 'stem',
            'meta_path', 'transcript_txt_path', 'transcript_json_path', 'keyframes_dir', 'ocr_json_path', 'ocr_txt_path']
    man = []
    for vid, x in M.items():
        if 'plan_count' not in x:
            x['plan_count'] = None
        man.append(dict(chrono_id=x['chrono_id'], seq_desc=x['seq_desc'], source_order=x['source_order'], batch_id=x['batch_id'], video_id=vid,
            published_date_utc=x['published_date_utc'], published_at_utc=x['published_at_utc'], published_date_pt=x['published_date_pt'],
            year=x['year'], duration_sec=x['duration_sec'], title=x['title'], url=x['url'], is_btc=x['is_btc'],
            plan_count=x.get('plan_count'), keyframe_count=x.get('keyframe_count'), stem=x['stem'],
            meta_path=stem_dir('meta', vid) + '.json', transcript_txt_path=stem_dir('transcripts', vid) + '.txt',
            transcript_json_path=stem_dir('transcripts_json', vid) + '.json', keyframes_dir=stem_dir('keyframes', vid),
            ocr_json_path=stem_dir('ocr', vid) + '.json', ocr_txt_path=stem_dir('ocr', vid) + '.txt'))
    with open(P('index', 'video_manifest.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(man)
    json.dump(man, open(P('index', 'video_manifest.json'), 'w'), ensure_ascii=False, indent=1)
    # batch map
    bm = OrderedDict()
    for x in man:
        b = bm.setdefault(x['batch_id'], dict(batch_id=x['batch_id'], legacy_batch_name='pilot20' if x['batch_id'] == 'B01' else 'batch' + str(int(x['batch_id'][1:])),
                                             video_count=0, chrono=[], dates=[], plan_count=0, seq_desc=[]))
        b['video_count'] += 1; b['chrono'].append(x['chrono_id']); b['dates'].append(x['published_date_utc']); b['plan_count'] += x['plan_count'] or 0; b['seq_desc'].append(x['seq_desc'])
    with open(P('index', 'batch_date_map.csv'), 'w', newline='') as f:
        w = csv.writer(f); w.writerow(['batch_id', 'legacy_batch_name', 'video_count', 'chrono_id_range', 'chrono_ids', 'date_range_utc', 'seq_desc_range', 'plan_count'])
        for b in sorted(bm.values(), key=lambda b: b['batch_id']):
            ch = sorted(b['chrono']); ds = sorted(b['dates']); sd = sorted(b['seq_desc'])
            contig = all(int(ch[i][3:]) + 1 == int(ch[i + 1][3:]) for i in range(len(ch) - 1))
            rng = f'{ch[0]}..{ch[-1]}' + ('' if contig else ' (不连续)')
            w.writerow([b['batch_id'], b['legacy_batch_name'], b['video_count'], rng, ' '.join(ch) if not contig else '', f'{ds[0]} ~ {ds[-1]}', f'{sd[-1]}..{sd[0]}', b['plan_count']])
    # skipped
    skipped = []
    for r in summ.values():
        if r['video_id'] in M: continue
        if r.get('in_2y_window') == 'True':
            skipped.append(dict(video_id=r['video_id'], title=r['title'], url=r['url'], published_at_utc=r['published_at_utc'] or None,
                                published_day=r.get('published_day') or r.get('published_day_tubealfred') or None, source_order=int(r['order']),
                                is_btc=r['is_btc_analysis'] == 'True', reason=r['skip_reason'] or '未纳入'))
    json.dump(dict(note='2 年窗口（2024-12-23 ~ 2026-12-22 UTC）内未纳入 BTC 数据集的视频。窗口外的更早视频不在此列出，见 index/channel_summary_all.csv。',
                   count=len(skipped), videos=skipped), open(P('index', 'skipped_videos.json'), 'w'), ensure_ascii=False, indent=1)
    log('index written; skipped', len(skipped))

# ---------- 9. move remaining legacy content ----------
if not DRY:
    # channel-level metadata
    if exists('raw', 'tiabtc', 'index', 'channel_index_2y.json'): mv('raw/tiabtc/index/channel_index_2y.json', 'index/channel_index_2y.json')
    if exists('summary.csv'): mv('summary.csv', 'index/channel_summary_all.csv')
    if exists('summary.md'): mv('summary.md', 'index/summary_legacy_rounds1-3.md')
    if exists('raw', 'tiabtc'):
        for n in sorted(os.listdir(P('raw', 'tiabtc'))):
            if is_ad(n): continue
            if n in ('2024', '2025', '2026', 'text', 'keyframes'):
                rest = [f for f in os.listdir(P('raw', 'tiabtc', n)) if not is_ad(f)]
                if rest: log('legacy dir not empty', n, rest[:5]); mv(f'raw/tiabtc/{n}', f'raw/channel_meta/legacy_{n}')
                continue
            if n == '_tmp' and not os.listdir(P('raw', 'tiabtc', n)): continue
            if n == 'index':
                os.makedirs(P('raw', 'channel_meta', 'index'), exist_ok=True)
                for f in sorted(os.listdir(P('raw', 'tiabtc', 'index'))):
                    if is_ad(f): continue
                    mv(f'raw/tiabtc/index/{f}', f'raw/channel_meta/index/{f}')
                continue
            mv(f'raw/tiabtc/{n}', f'raw/channel_meta/{n}')
    for n in ['mac_pull', 'pre_merge_backup_20261222', 'tiabtc_2y_raw.tar.gz']:
        if exists('raw', n): mv(f'raw/{n}', f'pipeline/legacy/{n}')
    # pipeline
    if exists('scripts'):
        for n in sorted(os.listdir(P('scripts'))):
            if n == '__pycache__' or is_ad(n): continue
            mv(f'scripts/{n}', f'pipeline/scripts/{n}')
    if exists('annotations_vision'):
        for n in sorted(os.listdir(P('annotations_vision'))):
            if n == '__pycache__' or is_ad(n): continue
            if n == 'frames_ocr':
                rest = [f for f in os.listdir(P('annotations_vision', 'frames_ocr')) if not is_ad(f) and f != '_done']
                if rest: log('frames_ocr leftover', rest[:5])
                else: shutil.rmtree(P('annotations_vision', 'frames_ocr'))
                continue
            if n == 'sheets':
                if exists('pipeline', 'annotations', 'sheets'):
                    for f in os.listdir(P('annotations_vision', 'sheets')):
                        if not is_ad(f): mv(f'annotations_vision/sheets/{f}', f'pipeline/annotations/sheets/{f}')
                else:
                    mv('annotations_vision/sheets', 'pipeline/annotations/sheets')
                continue
            mv(f'annotations_vision/{n}', f'pipeline/annotations/{n}')
    if exists('annotations'): mv('annotations', 'pipeline/annotations_rounds1-3')
    # reports
    if exists('reports', 'tiabtc_relation_forge_report.md'): mv('reports/tiabtc_relation_forge_report.md', 'reports/profile/2026-12-22_tiabtc_relation_forge_report.md')
    for n in ['corpus_summary.json', 'corpus_video_metrics.json']:
        if exists('reports', n): mv(f'reports/{n}', f'reports/profile/2026-12-22_{n}')
    for n in ['analyze_corpus.py', 'ctx.py']:
        if exists('reports', n): mv(f'reports/{n}', f'pipeline/scripts/{n}')
    if exists('reports', 'relation-forge-ref'): mv('reports/relation-forge-ref', 'pipeline/external_refs/relation-forge')
    for n in ['records.jsonl', 'trade_plans.jsonl']:
        if exists(n): os.remove(P(n))  # content rewritten into dataset/
    log('legacy content moved')

# ---------- 10. cleanup ----------
removed = Counter()
if not DRY:
    for dp, dn, fn in os.walk(ROOT, topdown=False):
        for f in fn:
            if f == '.DS_Store' or is_ad(f) or f.endswith('.pyc') or f.endswith('.tmp') or (f.endswith('.tar.gz') and 'legacy' not in dp) or f.endswith('.tar'):
                os.remove(os.path.join(dp, f)); removed[f if not is_ad(f) else '._*'] += 1
        for d in dn:
            p = os.path.join(dp, d)
            if d == '__pycache__' or (dp == ROOT and d == 'backups'):
                shutil.rmtree(p); removed[d] += 1
    # empty legacy dirs
    for d in ['annotations_vision/sheets', 'raw/tiabtc/_tmp', 'raw/tiabtc/2024', 'raw/tiabtc/2025', 'raw/tiabtc/2026', 'raw/tiabtc/text', 'raw/tiabtc/keyframes', 'raw/tiabtc/index', 'raw/tiabtc',
              'annotations_vision/frames_ocr', 'annotations_vision', 'scripts', 'pipeline/annotations/frames_ocr']:
        p = P(d)
        if os.path.isdir(p):
            rest = [f for f in os.listdir(p) if not is_ad(f)]
            if not rest: shutil.rmtree(p); removed['emptydir:' + d] += 1
            else: log('not empty, kept:', d, rest[:8])
    for d in ['reports/distillation', 'reports/backtests', 'reports/experiments']:
        if not os.listdir(P(d)): open(P(d, '.gitkeep'), 'w').close()
log('cleanup removed:', dict(removed))
log('done')
