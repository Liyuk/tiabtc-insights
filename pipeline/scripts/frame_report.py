#!/usr/bin/env python3
"""frame_report.py frame.jpg [frame2 ...]
For each frame: detected axis text groups (row -> likely role), detected horizontal lines with pixel rows,
and price estimates IF two calibration anchors are known. Here anchors are inferred only from rows; prices must be
assigned by the reader. Prints rows so the reader can assign prices from the axis strip."""
import sys, json, subprocess
from PIL import Image
import numpy as np

def axis_groups(f):
    im = np.asarray(Image.open(f).convert('RGB')).astype(int)
    H, W, _ = im.shape
    sub = im[40:int(H*0.8), int(W*0.76):]
    mx = sub.max(axis=2)
    cols = np.where((mx > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    x0 = int(cols.min()); x1 = x0 + 75
    s = im[:int(H*0.86), x0:x1]
    R, G, B = s[..., 0], s[..., 1], s[..., 2]
    bright = s.max(axis=2) > 110
    rows = bright.sum(axis=1)
    ys = np.where(rows >= 4)[0]
    groups = []
    for y in ys:
        if groups and y - groups[-1][-1] <= 3: groups[-1].append(y)
        else: groups.append([y])
    out = []
    for g in groups:
        gg = s[g]
        # coloured background label?
        bluebg = ((gg[..., 2] > 150) & (gg[..., 0] < 120)).mean()
        greenbg = ((gg[..., 1] > 120) & (gg[..., 0] < 120) & (gg[..., 2] < 140)).mean()
        redbg = ((gg[..., 0] > 150) & (gg[..., 1] < 100) & (gg[..., 2] < 120)).mean()
        role = 'label' if max(bluebg, greenbg, redbg) > 0.25 or len(g) > 14 else 'tick'
        col = 'blue' if bluebg > 0.25 else 'green' if greenbg > 0.25 else 'red' if redbg > 0.25 else ''
        out.append((round(float(np.mean(g)), 1), len(g), role, col))
    return x0, out

for f in sys.argv[1:]:
    x0, ag = axis_groups(f)
    d = json.loads(subprocess.run(['python3', 'scripts/frame_levels.py', f], capture_output=True, text=True).stdout)
    print('==', f)
    print(' axis', ' '.join(f"{y}{'*' if r!='tick' else ''}{c[:1]}" for y, n, r, c in ag))
    print(' lines', [(l['colour'], l['y'], l['cols'], l['runs']) for l in d['lines'] if l['cols'] > 150])
