#!/usr/bin/env python3
"""frames_compact_batch.py BATCH : compact per-frame OCR summary (timeframe, symbol, last price, drawn lines -> price, axis labels).
Marks frames that are near-duplicates of the previous kept frame (mean pixel diff on a small grayscale thumbnail).
Output: annotations_vision/<batch>_frames_compact.txt"""
import json, sys, os, re
import numpy as np
from PIL import Image
B = '/workspace/tiabtc-dataset/'
D = B + 'annotations_vision/frames_ocr'
batch = sys.argv[1]
ids = json.load(open(B + f'annotations_vision/{batch}_ids.json'))
THR = 2.5
def tf_of(r):
    sym = ' '.join(t for x0, x1, t in r.get('tf_buttons', []))
    tfs = []
    for x0, x1, t in r.get('tf_buttons', []):
        c = (x0 + x1) / 2
        lab = None
        for a, b, n in [(225,255,'1m'),(270,300,'5m'),(300,340,'15m'),(342,370,'1h'),(371,398,'4h'),(399,421,'1D'),(422,446,'1W')]:
            if a <= c <= b: lab = n
        if lab: tfs.append(lab)
    s = 'ETH' if 'ETH' in sym else ('BTC' if 'BTC' in sym else '?')
    return s, '/'.join(tfs) if tfs else '-'
def feat(p):
    return np.asarray(Image.open(p).convert('L').resize((192, 108))).astype(float)
L = []
for v in ids:
    f = f'{D}/{v}.json'
    if not os.path.exists(f): L.append(f'######## {v} missing'); continue
    rs = json.load(open(f))
    rs.sort(key=lambda r: int(re.search(r'/(\d+)\.jpg', r['frame']).group(1)))
    L.append('######## ' + v)
    prev = None
    for r in rs:
        sec = re.search(r'/(\d+)\.jpg', r['frame']).group(1)
        path = B + f'raw/tiabtc/keyframes/{v}/{sec}.jpg'
        dup = ''
        try:
            ft = feat(path)
            if prev is not None and np.abs(ft - prev).mean() <= THR: dup = ' ~dup'
            else: prev = ft
        except Exception: pass
        if 'error' in r: L.append(f'  {sec:>4}s ERR {r["error"]}'); continue
        s, tf = tf_of(r)
        lines = []
        for l in r['lines']:
            if l['y'] > 880 or l['y'] < 25: continue
            if l['price'] is not None and l['price'] < 1000: continue
            lines.append(f"{l['color'][0]}{l['price']}")
        ax = []
        for d in r['axis_labels']:
            if d['bg'] in ('blue_bg',) or (d['v'] and d['bg'] != 'green_bg'):
                ax.append(f"{d['bg'][0]}:{d['text']}")
        last = [d['text'] for d in r['axis_labels'] if d['bg'] in ('green_bg', 'red_bg') and d['v'] and d['v'] > 10000]
        L.append(f"  {sec:>4}s {s} {tf:<5} last={last[:1]} | lines: {' '.join(lines)} | axlbl: {' '.join(ax)}" + ('' if r['calib'] else ' | NOCALIB') + dup)
open(B + f'annotations_vision/{batch}_frames_compact.txt', 'w').write('\n'.join(L) + '\n')
print(len(L), 'lines')
