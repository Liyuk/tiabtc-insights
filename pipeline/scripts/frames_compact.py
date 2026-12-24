
import json, sys, os, re
D='/workspace/tiabtc-dataset/annotations_vision/frames_ocr'
ids=json.load(open('/workspace/tiabtc-dataset/annotations_vision/pilot20_ids.json'))
def tf_of(r):
    sym=' '.join(t for x0,x1,t in r.get('tf_buttons',[]))
    tfs=[]
    for x0,x1,t in r.get('tf_buttons',[]):
        c=(x0+x1)/2
        lab=None
        for a,b,n in [(225,255,'1m'),(270,300,'5m'),(300,340,'15m'),(342,370,'1h'),(371,398,'4h'),(399,421,'1D'),(422,446,'1W')]:
            if a<=c<=b: lab=n
        if lab: tfs.append(lab if not t or t==lab.replace('1D','D').replace('1W','W') else f'{lab}?{t}')
    s = 'ETH' if 'ETH' in sym else ('BTC' if 'BTC' in sym else '?')
    return s, '/'.join(tfs) if tfs else '-'
want = sys.argv[1:] or ids
for v in want:
    f=f'{D}/{v}.json'
    if not os.path.exists(f): print('####', v, 'missing'); continue
    rs=json.load(open(f))
    rs.sort(key=lambda r:int(re.search(r'/(\d+)\.jpg', r['frame']).group(1)))
    print('########', v)
    for r in rs:
        sec=re.search(r'/(\d+)\.jpg', r['frame']).group(1)
        if 'error' in r: print(' ', sec, 'ERR', r['error']); continue
        s,tf=tf_of(r)
        cal=r['calib']
        lines=[]
        for L in r['lines']:
            if L['y']>880 or L['y']<25: continue
            if L['price'] is not None and L['price']<1000: continue
            lines.append(f"{L['color'][0]}{L['price']}")
        ax=[]
        for d in r['axis_labels']:
            if d['bg'] in ('blue_bg',) or (d['v'] and d['bg']!='green_bg'):
                ax.append(f"{d['bg'][0]}:{d['text']}")
        last=[d['text'] for d in r['axis_labels'] if d['bg'] in ('green_bg','red_bg') and d['v'] and d['v']>10000]
        print(f"  {sec:>4}s {s} {tf:<5} last={last[:1]} | lines: {' '.join(lines)} | axlbl: {' '.join(ax)}" + ('' if cal else ' | NOCALIB'))
