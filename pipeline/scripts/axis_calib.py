#!/usr/bin/env python3
"""Find price-axis tick rows in a TradingView frame (right axis text), print candidate rows."""
import sys
from PIL import Image
import numpy as np
f = sys.argv[1]
x0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1740
x1 = int(sys.argv[3]) if len(sys.argv) > 3 else 1820
im = np.asarray(Image.open(f).convert('RGB')).astype(int)
sub = im[:1000, x0:x1]
mx = sub.max(axis=2); mn = sub.min(axis=2)
grey = (mx - mn < 25) & (mx > 80) & (mx < 210)
rows = grey.sum(axis=1)
ys = np.where(rows >= 5)[0]
groups = []
for y in ys:
    if groups and y - groups[-1][-1] <= 3: groups[-1].append(y)
    else: groups.append([y])
print([round(float(np.mean(g)), 1) for g in groups if len(g) >= 4])
