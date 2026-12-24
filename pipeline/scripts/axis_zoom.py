#!/usr/bin/env python3
"""axis_zoom.py out.png frame... : zoomed price-axis crops (x3) with y ruler, side by side."""
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFont
font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', 20)
out = sys.argv[1]; strips = []
top, bot, sc = 30, 930, 3
for f in sys.argv[2:]:
    im = Image.open(f).convert('RGB'); W, H = im.size
    a = np.asarray(im).astype(int)
    sub = a[40:int(H*0.8), int(W*0.76):]
    cols = np.where((sub.max(axis=2) > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    x0 = int(cols.min()) - 4
    c = im.crop((x0, top, min(W, x0+95), bot))
    c = c.resize((c.width*sc, c.height*sc), Image.LANCZOS)
    d = ImageDraw.Draw(c)
    for y in range(top, bot, 10):
        yy = (y-top)*sc
        d.line([(0, yy), (24 if y % 50 == 0 else 10, yy)], fill=(255, 40, 40))
        if y % 20 == 0:
            d.text((26, yy-10), str(y), fill=(255, 40, 40), font=font)
    strips.append((f, c))
Wt = sum(c.width+8 for _, c in strips)
canvas = Image.new('RGB', (Wt, strips[0][1].height+34), 'black')
d = ImageDraw.Draw(canvas); x = 0
for f, c in strips:
    canvas.paste(c, (x, 34)); p = f.split('/')
    d.text((x+4, 6), p[-2][:5]+'/'+p[-1], fill='yellow', font=font); x += c.width+8
canvas.save(out); print(out, canvas.size)
