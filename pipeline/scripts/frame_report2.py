
#!/workspace/tiabtc-dataset/.venv_ocr/bin/python
"""frame_report2.py out.json frame... : per frame -> timeframe (highlighted button), symbol, calibrated horizontal lines/labels -> prices."""
import sys, re, json, numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR
ocr = RapidOCR()
def run(img):
    res,_ = ocr(np.asarray(img)); return res or []
def num(t):
    t = t.strip().replace(' ', '')
    t = t.replace('.', ',', ) if t.count('.')>1 else t
    # '50.950.6' -> 50,950.6 ; '48.000.0' -> 48,000.0
    if re.fullmatch(r'\d{1,3}([.,]\d{3})+[.,]\d', t):
        d = re.split(r'[.,]', t)
        return float(''.join(d[:-1]) + '.' + d[-1])
    if re.fullmatch(r'\d{1,3}([.,]\d{3})+', t):
        return float(re.sub(r'[.,]','',t))
    m = re.fullmatch(r'(\d{4,6})[.,](\d)', t)
    if m: return float(m.group(1)+'.'+m.group(2))
    return None
TFS = ['1m','3m','5m','15m','30m','1h','2h','4h','D','W','M']
def timeframe(im, W):
    s = W/1920.0
    a = np.asarray(im).astype(int)
    y0,y1 = int(4*s), int(41*s)
    band = a[y0:y1, :]
    bg = np.median(band.reshape(-1,3), axis=0).max()
    colb = np.median(band.max(axis=2), axis=0)
    hi = colb > bg + 18
    # groups of highlighted columns
    xs = np.where(hi)[0]
    groups=[]
    for x in xs:
        if groups and x-groups[-1][-1] <= int(4*s): groups[-1].append(x)
        else: groups.append([x])
    groups=[g for g in groups if len(g) > 8*s]
    res=[]
    for g in groups:
        gx0,gx1=g[0],g[-1]
        if gx0 > W*0.6: continue
        c = im.crop((max(0,gx0-int(3*s)), 0, gx1+int(4*s), int(45*s)))
        c = c.resize((c.width*4, c.height*4), Image.LANCZOS)
        txt = ' '.join(t[1] for t in run(c))
        res.append((int(gx0), int(gx1), txt))
    return res
def axis_labels(im, W, H):
    a = np.asarray(im).astype(int); s=W/1920
    sub = a[40:int(H*0.8), int(W*0.76):]
    cols = np.where((sub.max(axis=2) > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    x0 = int(cols.min()) - 6
    ax = im.crop((x0, 0, min(W, x0+int(100*s)), int(H*0.86)))
    sc=3; ax = ax.resize((ax.width*sc, ax.height*sc), Image.LANCZOS)
    aa = np.asarray(ax).astype(int)
    out=[]
    for box, txt, conf in run(ax):
        ys=[p[1] for p in box]; xs=[p[0] for p in box]
        yc=sum(ys)/4/sc
        patch = aa[int(min(ys)):int(max(ys))+1, int(min(xs)):int(max(xs))+1]
        col='?'
        if patch.size:
            # background colour = median of patch
            med = np.median(patch.reshape(-1,3), axis=0)
            R,G,B = med
            if B>90 and B-R>40: col='blue_bg'
            elif G>90 and G-R>40 and G-B>15: col='green_bg'
            elif R>90 and R-G>40 and R-B>30: col='red_bg'
            else: col='dark'
        out.append(dict(y=round(yc,1), text=txt, v=num(txt), bg=col))
    out.sort(key=lambda d:d['y'])
    return out, x0
def hlines(im, x0, x1):
    a = np.asarray(im).astype(int)
    sub = a[:a.shape[0]-80, x0:x1]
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
    Wd = x1-x0; res=[]
    for n,m in masks.items():
        cnt = m.sum(axis=1)
        ys = np.where(cnt > max(12, Wd*0.10))[0]
        groups=[]
        for y in ys:
            if groups and y-groups[-1][-1]<=2: groups[-1].append(y)
            else: groups.append([y])
        for g in groups:
            res.append(dict(color=n, y=round(float(np.mean(g)),1), px=int(cnt[g].max())))
    res.sort(key=lambda d:d['y'])
    return res
def fit(labels):
    pts=[(d['y'], d['v']) for d in labels if d['v'] and d['v']>1000 and d['bg']=='dark' and 40 < d['y'] < 930]
    if len(pts) < 3: return None, pts, None
    ys=np.array([p[0] for p in pts]); vs=np.array([p[1] for p in pts])
    # linear fit with outlier rejection (log scale check)
    best=None
    for logmode in (False, True):
        vv = np.log(vs) if logmode else vs
        keep=np.ones(len(ys),bool)
        for _ in range(3):
            A=np.vstack([ys[keep], np.ones(keep.sum())]).T
            coef,_,_,_=np.linalg.lstsq(A, vv[keep], rcond=None)
            pred=coef[0]*ys+coef[1]
            err=np.abs(pred-vv)
            tol = (0.004 if logmode else 0.004*np.median(vs))
            keep = err < tol
            if keep.sum()<3: break
        if keep.sum()>=3:
            resid = float(np.median(err[keep]))
            if best is None or keep.sum()>best[3] or (keep.sum()==best[3] and resid<best[4]):
                best=(coef, logmode, keep, int(keep.sum()), resid)
    if best is None: return None, pts, None
    coef, logmode, keep = best[0], best[1], best[2]
    def p(y):
        v = coef[0]*y+coef[1]
        return float(np.exp(v)) if logmode else float(v)
    return p, pts, dict(log=logmode, used=int(keep.sum()), n=len(pts), resid=round(best[4],5))
def process(f):
    im = Image.open(f).convert('RGB'); W,H = im.size
    tf = timeframe(im, W)
    labels, ax0 = axis_labels(im, W, H)
    p, pts, info = fit(labels)
    lines = hlines(im, int(W*0.30), ax0-15)
    for L in lines:
        L['price'] = round(p(L['y'])) if p else None
    axis_special = [dict(y=d['y'], text=d['text'], v=d['v'], bg=d['bg']) for d in labels if d['bg']!='dark']
    for d in axis_special:
        d['price_at_row'] = round(p(d['y'])) if p else None
    return dict(frame=f, tf_buttons=tf, calib=info, ticks=[(y,v) for y,v in pts], lines=lines, axis_labels=axis_special)
if __name__=='__main__':
    out=sys.argv[1]; res=[]
    for f in sys.argv[2:]:
        try: res.append(process(f))
        except Exception as e: res.append(dict(frame=f, error=repr(e)))
    json.dump(res, open(out,'w'), ensure_ascii=False, indent=1)
    for r in res:
        if 'error' in r: print(r); continue
        tfb = ' | '.join(f"{x0}-{x1}:{t}" for x0,x1,t in r['tf_buttons'])
        print('==', r['frame'].split('keyframes/')[-1], '| tf:', tfb, '| calib', r['calib'])
        print('   lines:', '; '.join(f"{L['color']}@{L['y']}={L['price']}({L['px']})" for L in r['lines']))
        print('   axlbl:', '; '.join(f"{d['bg']}:{d['text']}@{d['y']}~{d['price_at_row']}" for d in r['axis_labels']))
