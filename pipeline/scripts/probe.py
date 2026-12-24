
import sys, json, numpy as np
sys.path.insert(0, '/workspace/tiabtc-dataset/scripts')
src=open('/workspace/tiabtc-dataset/scripts/frame_report2.py').read()
exec(src[:src.index("if __name__")])
from PIL import Image
# usage: probe.py frame x0 x1 ytop ybot  -> finds non-background horizontal/colored pixels rows in region and maps to price
f = sys.argv[1]; x0,x1,yt,yb = map(int, sys.argv[2:6])
im = Image.open(f).convert('RGB'); W,H = im.size
labels, ax0 = axis_labels(im, W, H)
p, pts, info = fit(labels)
a = np.asarray(im).astype(int)
sub = a[yt:yb, x0:x1]
mx = sub.max(axis=2); mn = sub.min(axis=2)
fg = mx > 60
cnt = fg.sum(axis=1)
print('calib', info)
for i,c in enumerate(cnt):
    if c >= max(3, (x1-x0)*float(__import__("os").environ.get("THR","0.15"))):
        y = yt+i
        px = sub[i][fg[i]]
        med = np.median(px, axis=0).astype(int)
        print(y, int(c), tuple(med.tolist()), round(p(y)) if p else None)
