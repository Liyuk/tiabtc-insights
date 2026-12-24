#!/usr/bin/env python3
"""Locate coloured axis labels (blue drawing labels, green last-price label, dotted VAL lines) by row.
Usage: label_rows.py frame.jpg [x0] [x1]"""
import sys
from PIL import Image
import numpy as np
f = sys.argv[1]
x0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1735
x1 = int(sys.argv[3]) if len(sys.argv) > 3 else 1815
im = np.asarray(Image.open(f).convert('RGB')).astype(int)
sub = im[:1000, x0:x1]
R, G, B = sub[..., 0], sub[..., 1], sub[..., 2]
masks = {
 'blue_label': (B > 150) & (B - R > 80) & (G > 60) & (G < 170),
 'green_label': (G > 140) & (G - R > 60) & (G - B > 20),
 'red_label': (R > 150) & (R - G > 60) & (R - B > 40),
}
for name, m in masks.items():
    rows = np.where(m.sum(axis=1) > 25)[0]
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] <= 3: groups[-1].append(y)
        else: groups.append([y])
    print(name, [round(float(np.mean(g)), 1) for g in groups])
# dotted horizontal lines across chart
chart = im[:900, 80:1700]
R, G, B = chart[..., 0], chart[..., 1], chart[..., 2]
blueish = (B > 90) & (B - R > 40)
cnt = blueish.sum(axis=1)
ys = np.where(cnt > 150)[0]
groups = []
for y in ys:
    if groups and y - groups[-1][-1] <= 2: groups[-1].append(y)
    else: groups.append([y])
print('blue_rows_chart', [(round(float(np.mean(g)),1), int(cnt[g].max())) for g in groups])
