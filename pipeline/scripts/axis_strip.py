#!/usr/bin/env python3
"""Axis ruler strips: crop the price axis of several frames side by side with y-rulers.
Usage: axis_strip.py out.jpg frame1 frame2 ..."""
import sys
from PIL import Image, ImageDraw, ImageFont
out = sys.argv[1]; frames = sys.argv[2:]
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 16)
strips = []
for f in frames:
    im = Image.open(f).convert('RGB')
    W, H = im.size
    import numpy as np
    a = np.asarray(im).astype(int)
    sub = a[40:int(H*0.8), int(W*0.76):]
    mx = sub.max(axis=2)
    cols = np.where((mx > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    x0 = int(cols.min()) - 5
    top, bot = 30, 930
    c = im.crop((x0, top, min(W, x0+120), bot))
    sc = 2
    c = c.resize((c.width*sc, c.height*sc), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    for y in range(top, bot, 10):
        yy = (y-top)*sc
        L = 22 if y % 50 == 0 else 10
        d.line([(0, yy), (L, yy)], fill=(255, 60, 60))
        if y % 50 == 0:
            d.text((24, yy-8), str(y), fill=(255, 80, 80), font=font)
    strips.append((f, c))
Wt = sum(c.width+10 for _, c in strips)
canvas = Image.new('RGB', (Wt, strips[0][1].height + 30), 'black')
x = 0
d = ImageDraw.Draw(canvas)
for f, c in strips:
    canvas.paste(c, (x, 30))
    parts = f.split('/')
    d.text((x+5, 5), parts[-2][:6] + '/' + parts[-1], fill='yellow', font=font)
    x += c.width + 10
canvas.save(out, quality=90)
print(out, canvas.size)
