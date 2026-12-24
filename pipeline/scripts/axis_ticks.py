#!/usr/bin/env python3
"""Print candidate price-axis tick-label rows (and label boxes) for a TradingView frame.
Usage: axis_ticks.py frame.jpg [x0 x1]"""
import sys
from PIL import Image
import numpy as np
f = sys.argv[1]
im = np.asarray(Image.open(f).convert('RGB')).astype(int)
H, W, _ = im.shape
if len(sys.argv) > 3:
    x0, x1 = int(sys.argv[2]), int(sys.argv[3])
else:
    # locate axis text columns in right 15%
    sub = im[40:int(H*0.8), int(W*0.76):]
    mx = sub.max(axis=2)
    cols = np.where((mx > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    # the axis labels are the left-most dense cluster; watchlist is further right
    x0 = cols.min(); x1 = x0 + 75
sub = im[:int(H*0.86), x0:x1]
mx = sub.max(axis=2)
rows = (mx > 110).sum(axis=1)
ys = np.where(rows >= 4)[0]
groups = []
for y in ys:
    if groups and y - groups[-1][-1] <= 3: groups[-1].append(y)
    else: groups.append([y])
print('x', x0, x1, [(round(float(np.mean(g)), 1), len(g)) for g in groups])
