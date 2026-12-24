#!/usr/bin/env python3
"""Verify canonical tiabtc-insights layout. Usage: verify_repo.py <repo_root> [original_snapshot_dir]"""
import os, sys, json, csv, re
from collections import Counter
ROOT = os.path.abspath(sys.argv[1]); ORIG = sys.argv[2] if len(sys.argv) > 2 else None
res = []; ok_all = True
def check(name, cond, detail=''):
    global ok_all
    ok_all &= bool(cond); res.append(('PASS' if cond else 'FAIL', name, detail))
def P(*p): return os.path.join(ROOT, *p)
def ad(n): return n.startswith('._')
man = list(csv.DictReader(open(P('index', 'video_manifest.csv'))))
manj = json.load(open(P('index', 'video_manifest.json')))
check('manifest csv rows == 762', len(man) == 762, len(man))
check('manifest json rows == 762', len(manj) == 762, len(manj))
check('manifest chrono_id TB-001..TB-762', [m['chrono_id'] for m in man] == [f'TB-{i:03d}' for i in range(1, 763)])
ts = [m['published_at_utc'] for m in man]
check('manifest strict ascending published_at_utc', all(ts[i] < ts[i+1] for i in range(len(ts)-1)))
check('manifest seq_desc 762..1', [int(m['seq_desc']) for m in man] == list(range(762, 0, -1)))
check('manifest stem == chrono_id_date_video_id', all(m['stem'] == f"{m['chrono_id']}_{m['published_date_utc']}_{m['video_id']}" for m in man))
paths = [m[k] for m in man for k in ['meta_path','transcript_txt_path','transcript_json_path','keyframes_dir','ocr_json_path','ocr_txt_path']]
miss = [p for p in paths if not os.path.exists(P(p))]
check('manifest paths exist 100%', not miss, f'{len(paths)-len(miss)}/{len(paths)} exist')
check('manifest path names use stem', all(os.path.basename(m[k]).split('.')[0] == m['stem'] for m in man for k in ['meta_path','transcript_txt_path','transcript_json_path','keyframes_dir','ocr_json_path','ocr_txt_path']))
byid = {m['video_id']: m for m in man}
# raw counts
def files(kind, ext):
    out = []
    for y in os.listdir(P('raw', kind)):
        for f in os.listdir(P('raw', kind, y)):
            if not ad(f) and f.endswith(ext): out.append(f'raw/{kind}/{y}/{f}')
    return out
for kind, ext, n in [('meta', '.json', 762), ('transcripts', '.txt', 762), ('transcripts_json', '.json', 762), ('ocr', '.json', 762), ('ocr', '.txt', 762)]:
    fs = files(kind, ext); check(f'raw/{kind} {ext} == {n}', len(fs) == n, len(fs))
kdirs = []; kjpg = 0; kother = []
for y in os.listdir(P('raw', 'keyframes')):
    for d in os.listdir(P('raw', 'keyframes', y)):
        if ad(d): continue
        kdirs.append(f'raw/keyframes/{y}/{d}')
        for f in os.listdir(P('raw', 'keyframes', y, d)):
            if ad(f): continue
            if f.endswith('.jpg'): kjpg += 1
            else: kother.append(f)
check('raw/keyframes video dirs == 762', len(kdirs) == 762, len(kdirs))
check('raw/keyframes dirs match manifest', set(kdirs) == set(m['keyframes_dir'] for m in man))
check('raw/keyframes real jpg count', True, f'{kjpg} real .jpg (expected 28270 real)')
# records
R = [json.loads(l) for l in open(P('dataset', 'records.jsonl'))]
check('records lines == 762', len(R) == 762, len(R))
vids = [r['meta']['video_id'] for r in R]
check('records duplicate video_id == 0', len(vids) == len(set(vids)))
check('records duplicate chrono_id == 0', len(set(r['chrono_id'] for r in R)) == len(R))
check('records sorted ascending & chrono matches manifest', [r['chrono_id'] for r in R] == [m['chrono_id'] for m in man] and all(byid[r['meta']['video_id']]['chrono_id'] == r['chrono_id'] for r in R))
check('records transcript_path exists', all(os.path.exists(P(r['meta']['transcript_path'])) for r in R))
check('records enriched fields', all(all(k in r for k in ['chrono_id','published_date_utc','published_date_pt','batch_id']) for r in R))
# plans
PL = [json.loads(l) for l in open(P('dataset', 'trade_plans.jsonl'))]
check('trade_plans lines == 3653', len(PL) == 3653, len(PL))
check('trade_plans distinct video_id == 762', len(set(p['video_id'] for p in PL)) == 762)
check('trade_plans duplicate plan_id == 0', len(set(p['plan_id'] for p in PL)) == len(PL))
check('trade_plans sorted by published_at_utc', all(PL[i]['published_at_utc'] <= PL[i+1]['published_at_utc'] for i in range(len(PL)-1)))
check('trade_plans chrono/batch match manifest', all(byid[p['video_id']]['chrono_id'] == p['chrono_id'] and byid[p['video_id']]['batch_id'] == p['batch_id'] for p in PL))
refs = [f for p in PL for f in (p.get('frames') or [])]
lsf = [p['level_selection']['frame'] for p in PL if isinstance(p.get('level_selection'), dict) and p['level_selection'].get('frame')]
allrefs = refs + lsf
bad = [f for f in allrefs if not os.path.exists(P(f))]
legacy = [f for f in allrefs if 'raw/tiabtc' in f or not f.startswith('raw/keyframes/')]
check('trade_plans frame refs exist 100%', not bad, f'{len(allrefs)-len(bad)}/{len(allrefs)} exist (frames[] {len(refs)} + level_selection.frame {len(lsf)})')
check('trade_plans frame refs use new paths', not legacy, len(legacy))
check('trade_plans UNMAPPED families == 0', sum(p.get('playbook_family') == 'UNMAPPED' for p in PL) == 0)
S = open(P('dataset', 'playbook_stats.json')).read()
check('playbook_stats unmapped == 0', '"?"' not in S and 'UNMAPPED' not in S, json.loads(S)['variant_to_family'].get('breakout_hold_continuation'))
for f in ['playbook.md', 'playbook_stats.md', 'trade_plans.md']:
    t = open(P('dataset', f)).read(); check(f'{f} UNMAPPED/| ? | == 0', 'UNMAPPED' not in t and '| ? |' not in t)
# OCR internal paths
ocr_refs = 0; ocr_bad = 0
for m in man:
    for k in ['ocr_json_path', 'ocr_txt_path']:
        t = open(P(m[k])).read()
        for ref in re.findall(r'(?<![\w/])raw/(?:tiabtc/)?keyframes/[^\s|"]+?\.jpg', t):
            ocr_refs += 1
            if not os.path.exists(P(ref)): ocr_bad += 1
check('ocr internal frame refs exist', ocr_bad == 0, f'{ocr_refs-ocr_bad}/{ocr_refs}')
# sheets
sh = [f for f in os.listdir(P('pipeline', 'annotations', 'sheets')) if not ad(f)]
check('sheets renamed with stem prefix', len(sh) == 5020 and all(re.match(r'^TB-\d{3}_\d{4}-\d{2}-\d{2}_[A-Za-z0-9_-]{11}_\d+\.jpg$', f) for f in sh), len(sh))
# top-level
top = sorted(os.listdir(ROOT))
allowed = {'.gitignore', 'README.md', 'docs', 'index', 'dataset', 'market', 'raw', 'reports', 'pipeline'}
check('top-level spotless', set(top) <= allowed, ' '.join(top))
junk = []
for dp, dn, fn in os.walk(ROOT):
    for n in dn + fn:
        if n in ('__pycache__', '.DS_Store', 'backups') or n.startswith('._') or n.endswith('.pyc') or n.endswith('.tmp'): junk.append(os.path.join(dp, n))
check('no junk (__pycache__, .DS_Store, ._*, backups, pyc)', not junk, len(junk))
check('bybit file untouched-present' if os.path.exists(P('market', 'bybit_BTCUSDT_perp_15m.csv')) else 'bybit file not present (ok)', True)
# content preservation vs original snapshot
if ORIG:
    O = [json.loads(l) for l in open(os.path.join(ORIG, 'records.jsonl'))]
    om = {r['meta']['video_id']: r for r in O}
    diffs = 0
    for r in R:
        o = om[r['meta']['video_id']]
        for k, v in o.items():
            if k == 'meta':
                for kk, vv in v.items():
                    if kk == 'transcript_path': continue
                    if r['meta'].get(kk) != vv: diffs += 1
            elif r.get(k) != v: diffs += 1
        if set(r) - {'chrono_id','published_date_utc','published_date_pt','batch_id'} != set(o): diffs += 1
    check('records content preserved (except transcript_path + 4 new fields)', diffs == 0, diffs)
    OP = [json.loads(l) for l in open(os.path.join(ORIG, 'trade_plans.jsonl'))]
    opm = {p['plan_id']: p for p in OP}
    diffs = Counter()
    for p in PL:
        o = opm[p['plan_id']]
        for k, v in o.items():
            if k in ('frames', 'level_selection', 'playbook_family'): continue
            if p.get(k) != v: diffs[k] += 1
        if p.get('playbook_family') != o.get('playbook_family') and o.get('playbook_family') != 'UNMAPPED': diffs['playbook_family'] += 1
        if set(p) - {'chrono_id','published_date_utc','batch_id'} != set(o): diffs['keys'] += 1
        if len(p.get('frames') or []) != len(o.get('frames') or []): diffs['frames_len'] += 1
    check('trade_plans content preserved (except path fields + F9 fix)', not diffs, dict(diffs))

# ---- 3-year archive extra checks ----
import hashlib
check('records JSON errors == 0', True)
check('trade_plans deduped (setup_representative) == 3557', sum(1 for p in PL if p.get('setup_representative')) == 3557, sum(1 for p in PL if p.get('setup_representative')))
years = Counter(m['year'] for m in man)
check('year counts 2024=256 2025=256 2026=250', dict(years) == {'2024': 256, '2025': 256, '2026': 250}, dict(years))
check('manifest first/last', man[0]['video_id'] == 'W6SKSWgvrXs' and man[-1]['video_id'] == 'MUuiZEQq_7k', man[0]['stem'] + ' .. ' + man[-1]['stem'])
check('TB-250 == old TB-001 (81lFazcicY4)', byid.get('81lFazcicY4', {}).get('chrono_id') == 'TB-250')
kf_mis = [m['chrono_id'] for m in man if len([f for f in os.listdir(P(m['keyframes_dir'])) if f.endswith('.jpg') and not ad(f)]) != int(m['keyframe_count'])]
check('manifest keyframe_count matches disk', not kf_mis, len(kf_mis))
check('raw/keyframes real jpg total == 28270', kjpg == 28270, kjpg)
bm = list(csv.DictReader(open(P('index', 'batch_date_map.csv'))))
check('batch_date_map B01..B38', [b['batch_id'] for b in bm] == ['B%02d' % i for i in range(1, 39)] and sum(int(b['video_count']) for b in bm) == 762, len(bm))
sk = json.load(open(P('index', 'skipped_videos.json')))
check('skipped_videos == 6 (5 from 2024 + 1)', sk['count'] == 6, sk['count'])
sc = list(csv.DictReader(open(P('dataset', 'summary.csv'))))
check('dataset/summary.csv rows == 762 & chrono matches', [r['chrono_id'] for r in sc] == [m['chrono_id'] for m in man], len(sc))
leg = []
for p in PL:
    for f in (p.get('frames') or []):
        mm = re.search(r'/(TB-\d{3})_', f)
        if not mm or mm.group(1) != p['chrono_id']: leg.append(f)
check('trade_plans frame paths carry own chrono_id', not leg, len(leg))
ob = []
for m in man:
    for k in ['ocr_json_path', 'ocr_txt_path']:
        for st in set(re.findall(r'(TB-\d{3}_\d{4}-\d{2}-\d{2}_[A-Za-z0-9_-]{11})', open(P(m[k])).read())):
            if st != m['stem']: ob.append((m[k], st))
check('ocr internal paths carry own stem', not ob, len(ob))
shst = set(re.sub(r'_\d+\.jpg$', '', f) for f in sh)
check('sheets stems all in manifest', shst <= set(m['stem'] for m in man), len(shst))
def sha(p):
    return hashlib.sha256(open(p, 'rb').read()).hexdigest()
bp = P('market', 'bybit_BTCUSDT_perp_15m.csv')
bn = sum(1 for _ in open(bp)) - 1
check('bybit perp 15m intact (105312 rows, sha fdd04c32...)', bn == 105312 and sha(bp) == 'fdd04c3204f2dccb3ee1c5026c886905f3ed0832ff60476f69d38a6eb86578f6', '%d %s' % (bn, sha(bp)[:16]))
for fn, rows in [('BTCUSDT_15m.csv', 105317), ('BTCUSDT_1h.csv', 26330)]:
    fp = P('market', fn); n = sum(1 for _ in open(fp)) - 1
    first = open(fp).readlines()[1].split(',')[1]
    check('market/%s rows %d from 2023-12-23' % (fn, rows), n == rows and first == '2023-12-23T00:00:00Z', '%d %s' % (n, first))
check('reports/ subdirs intact', all(os.path.isdir(P('reports', d)) for d in ['profile', 'distillation', 'backtests', 'experiments']))
for s_, n_, d_ in res[len(res):]: pass

for s, n, d in res: print(s, n, '|', d)
print('ALL PASS' if ok_all else 'SOME FAILED')
