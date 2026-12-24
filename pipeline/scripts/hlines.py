
import sys, numpy as np
from PIL import Image
# usage: hlines.py frame x0 x1
f, x0, x1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
im = np.asarray(Image.open(f).convert('RGB')).astype(int)
print('size', im.shape)
sub = im[:im.shape[0]-80, x0:x1]
R,G,B = sub[...,0],sub[...,1],sub[...,2]
mx = sub.max(axis=2); mn = sub.min(axis=2)
masks = {
 'blue': (B>90)&(B-R>35)&(B-G>15),
 'red': (R>90)&(R-G>35)&(R-B>25),
 'orange': (R>120)&(G>60)&(G<170)&(B<90)&(R-B>70),
 'yellow': (R>140)&(G>140)&(B<110),
 'green': (G>110)&(G-R>40)&(G-B>20),
 'white': (mn>150),
 'grey': (mx-mn<18)&(mx>70)&(mx<150),
}
W = x1-x0
for n,m in masks.items():
    cnt = m.sum(axis=1)
    ys = np.where(cnt > max(12, W*0.12))[0]
    groups=[]
    for y in ys:
        if groups and y-groups[-1][-1]<=2: groups[-1].append(y)
        else: groups.append([y])
    if groups: print(n, [(round(float(np.mean(g)),1), int(cnt[g].max())) for g in groups])
