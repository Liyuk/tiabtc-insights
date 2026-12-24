#!/usr/bin/env python3
"""Detect horizontal drawn lines / level labels in a TradingView keyframe and convert pixel rows to prices.

Usage: frame_levels.py <frame.jpg> [--calib y1 p1 y2 p2]
Without --calib, tries to calibrate from axis tick labels is NOT done automatically; supply two tick rows.
Outputs JSON: header info (symbol/timeframe text is read visually), lines detected by colour, label boxes on axis.
"""
import sys, json
from PIL import Image
import numpy as np

def groups_of(rows, gap=2):
    groups = []
    for y in rows:
        if groups and y - groups[-1][-1] <= gap: groups[-1].append(y)
        else: groups.append([int(y)])
    return groups

def main():
    f = sys.argv[1]
    im = np.asarray(Image.open(f).convert('RGB')).astype(int)
    H, W, _ = im.shape
    calib = None
    if '--calib' in sys.argv:
        i = sys.argv.index('--calib'); calib = list(map(float, sys.argv[i+1:i+5]))
    def price(y):
        if not calib: return None
        y1, p1, y2, p2 = calib
        return round(p1 + (y - y1) * (p2 - p1) / (y2 - y1), 1)
    # chart area: exclude left toolbar (~60px) and right axis/watchlist
    x_right = int(W * 0.80)
    chart = im[:int(H*0.86), 60:x_right]
    R, G, B = chart[..., 0], chart[..., 1], chart[..., 2]
    masks = {
      'blue': (B > 70) & (B - R > 30) & (B - G > 20),
      'green': (G > 90) & (G - R > 30) & (G - B > 20),
      'yellow': (R > 150) & (G > 130) & (B < 110),
      'white': (R > 170) & (G > 170) & (B > 170),
      'red': (R > 120) & (R - G > 40) & (R - B > 30),
      'orange': (R > 180) & (G > 90) & (G < 170) & (B < 80),
      'grey': (abs(R-G) < 12) & (abs(G-B) < 12) & (R > 90) & (R < 190),
    }
    width = chart.shape[1]
    out = []
    for name, m in masks.items():
        cnt = m.sum(axis=1)
        thr = max(60, int(width * (0.10 if name != 'grey' else 0.25)))
        rows = np.where(cnt >= thr)[0]
        for g in groups_of(rows):
            yc = float(np.mean(g))
            cols = np.where(m[g].any(axis=0))[0]
            # dotted? count runs
            line = m[g].any(axis=0)
            runs = int(np.sum(line[1:] & ~line[:-1]) + (1 if line[0] else 0))
            out.append({'colour': name, 'y': round(yc, 1), 'cols': int(cnt[g].max()), 'x_from': int(cols.min()+60), 'x_to': int(cols.max()+60), 'runs': runs, 'price_est': price(yc)})
    out.sort(key=lambda d: d['y'])
    print(json.dumps({'frame': f, 'size': [W, H], 'calib': calib, 'lines': out}, ensure_ascii=False))

if __name__ == '__main__':
    main()
