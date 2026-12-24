#!/usr/bin/env python3
"""Detect horizontal drawn lines in a TradingView keyframe and map their pixel rows to prices.
Usage: axis_lines.py <frame.jpg> <y1> <p1> <y2> <p2> [--xmax 1560]
Calibration: two price-axis tick rows (pixel y) with known prices p1, p2 (linear axis).
Prints rows where a near-horizontal line of a drawing colour spans many columns."""
import sys
from PIL import Image
import numpy as np
f = sys.argv[1]; y1, p1, y2, p2 = map(float, sys.argv[2:6])
xmax = int(sys.argv[sys.argv.index('--xmax')+1]) if '--xmax' in sys.argv else 1560
im = np.asarray(Image.open(f).convert('RGB')).astype(int)
H, W, _ = im.shape
scale = (p2 - p1) / (y2 - y1)
def price(y): return p1 + (y - y1) * scale
sub = im[:, 60:xmax]
R, G, B = sub[..., 0], sub[..., 1], sub[..., 2]
masks = {
  'blue': (B > 70) & (B - R > 30) & (B - G > 20),
  'green': (G > 90) & (G - R > 30) & (G - B > 20),
  'yellow': (R > 150) & (G > 130) & (B < 110),
  'white': (R > 170) & (G > 170) & (B > 170),
  'red': (R > 150) & (R - G > 60) & (R - B > 40),
  'orange': (R > 180) & (G > 90) & (G < 170) & (B < 80),
  'purple': (R > 90) & (B > 140) & (G < 100),
}
for name, m in masks.items():
    counts = m.sum(axis=1)
    rows = np.where(counts > 60)[0]
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] <= 2: groups[-1].append(y)
        else: groups.append([y])
    for g in groups:
        yc = float(np.mean(g))
        print(f'{name:6s} y={yc:6.1f} span_cols={int(counts[g].max()):4d} price~{price(yc):,.0f}')
