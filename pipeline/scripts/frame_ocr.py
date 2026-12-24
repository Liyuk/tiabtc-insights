
#!/workspace/tiabtc-dataset/.venv_ocr/bin/python
"""frame_ocr.py frame... : OCR timeframe label + price-axis labels (with rows) + coloured axis price labels."""
import sys, re, numpy as np
from PIL import Image
from rapidocr_onnxruntime import RapidOCR
ocr = RapidOCR()
def run(img):
    res, _ = ocr(np.asarray(img))
    return res or []
for f in sys.argv[1:]:
    im = Image.open(f).convert('RGB'); W,H = im.size
    s = W/1920
    tf = im.crop((int(60*s),0,int(480*s),int(45*s))).resize((int(420*s*3),int(45*s*3)), Image.LANCZOS)
    tfs = ' '.join(t[1] for t in run(tf))
    # axis strip
    a = np.asarray(im).astype(int)
    sub = a[40:int(H*0.8), int(W*0.76):]
    cols = np.where((sub.max(axis=2) > 110).sum(axis=0) > 30)[0] + int(W*0.76)
    x0 = int(cols.min()) - 6
    ax = im.crop((x0, 0, min(W, x0+int(100*s)), int(H*0.86)))
    sc = 3
    ax = ax.resize((ax.width*sc, ax.height*sc), Image.LANCZOS)
    out=[]
    for box, txt, conf in run(ax):
        ys = [p[1] for p in box]; yc = sum(ys)/4/sc
        out.append((round(yc,1), txt, round(float(conf),2)))
    out.sort()
    print('==', f, '| tf:', tfs)
    print('   ', '; '.join(f'{y}:{t}' for y,t,c in out))
