#!/usr/bin/env python3
"""Apply 3-year archive on Mac: renumber old TB-001..513 -> TB-250..762, add 249 new 2024 videos, install regenerated files."""
import os, re, csv, json, shutil, hashlib
from collections import Counter
REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
T7 = os.path.expanduser('~/tiabtc_pull/t7')
ST = T7 + '/stage'
KFSRC = os.path.expanduser('~/tiabtc_pull/kf_2024')
os.chdir(REPO)
man = list(csv.DictReader(open(ST + '/index/video_manifest.csv')))
newman = {m['video_id']: m for m in man}
old = list(csv.DictReader(open(T7 + '/mac_manifest_2y.csv')))
assert len(old) == 513 and len(man) == 762
ren = {}  # old stem -> new stem
for m in old:
    n = newman[m['video_id']]
    assert int(n['chrono_id'][3:]) == int(m['chrono_id'][3:]) + 249
    ren[m['stem']] = n['stem']
log = Counter()
# detect state
already = os.path.exists('raw/keyframes/2024/' + newman[old[-1]['video_id']]['stem'])
if not already:
    # 1. rename via temp suffix, descending old id
    jobs = []
    for kind, exts in [('meta', ['.json']), ('transcripts', ['.txt']), ('transcripts_json', ['.json']), ('ocr', ['.json', '.txt']), ('keyframes', [''])]:
        for y in sorted(os.listdir('raw/' + kind)):
            for f in os.listdir('raw/%s/%s' % (kind, y)):
                if f.startswith('._'): continue
                stem = f
                ext = ''
                for e in exts:
                    if e and f.endswith(e): stem = f[:-len(e)]; ext = e
                if stem in ren:
                    jobs.append(('raw/%s/%s/%s' % (kind, y, f), 'raw/%s/%s/%s%s' % (kind, y, ren[stem], ext), int(stem[3:6])))
    sh = 'pipeline/annotations/sheets'
    for f in os.listdir(sh):
        if f.startswith('._'): continue
        mm = re.match(r'^(TB-\d{3}_\d{4}-\d{2}-\d{2}_[A-Za-z0-9_-]{11})_(\d+)\.jpg$', f)
        assert mm, f
        if mm.group(1) in ren:
            jobs.append((sh + '/' + f, sh + '/%s_%s.jpg' % (ren[mm.group(1)], mm.group(2)), int(mm.group(1)[3:6])))
    jobs.sort(key=lambda j: -j[2])
    for src, dst, k in jobs:
        assert not os.path.exists(dst + '.__renaming__')
        os.rename(src, src + '.__renaming__')
    for src, dst, k in jobs:
        assert not os.path.exists(dst), dst
        os.rename(src + '.__renaming__', dst)
    log['renamed'] = len(jobs)
    # 2. rewrite OCR internal keyframe paths
    nrw = 0
    for m in old:
        n = newman[m['video_id']]
        for key in ['ocr_json_path', 'ocr_txt_path']:
            p = n[key]
            s = open(p).read()
            t = s.replace('/' + m['stem'] + '/', '/' + n['stem'] + '/')
            if t != s: open(p, 'w').write(t); nrw += 1
    log['ocr_rewritten'] = nrw
else:
    log['rename_skipped_already_done'] = 1
print(dict(log))

# 3. new raw files from stage
added = Counter()
for sub in ['raw/meta/2024', 'raw/transcripts/2024', 'raw/transcripts_json/2024', 'raw/ocr/2024', 'pipeline/annotations/sheets']:
    for f in os.listdir(ST + '/' + sub):
        if f.startswith('._'): continue
        dst = sub + '/' + f
        shutil.copy2(ST + '/' + sub + '/' + f, dst); added[sub] += 1
# 4. keyframes locally
for m in man:
    if int(m['chrono_id'][3:]) > 249: continue
    src = KFSRC + '/' + m['video_id']; dst = m['keyframes_dir']
    os.makedirs(dst, exist_ok=True)
    for f in os.listdir(src):
        if f.startswith('._') or f == '.DS_Store': continue
        shutil.copy2(src + '/' + f, dst + '/' + f)
    added['keyframes_dirs'] += 1
print('added', dict(added))

# 5. dataset / index / market
for sub in ['dataset', 'index', 'market']:
    for f in os.listdir(ST + '/' + sub):
        if f.startswith('._'): continue
        shutil.copy2(ST + '/' + sub + '/' + f, sub + '/' + f)
# 6. pipeline additions (scripts: copy box versions; annotations batch26..38)
pc = Counter()
for sub in ['pipeline/scripts', 'pipeline/annotations']:
    for n in os.listdir(ST + '/' + sub):
        if n.startswith('._'): continue
        s = ST + '/' + sub + '/' + n; d = sub + '/' + n
        if os.path.isdir(s):
            if os.path.exists(d): shutil.rmtree(d)
            shutil.copytree(s, d); pc[sub + ':dir'] += 1
        else:
            if os.path.exists(d) and open(d, 'rb').read() == open(s, 'rb').read(): pc[sub + ':same'] += 1; continue
            if os.path.exists(d): pc[sub + ':updated'] += 1
            else: pc[sub + ':new'] += 1
            shutil.copy2(s, d)
print('pipeline', dict(pc))
print('done')
