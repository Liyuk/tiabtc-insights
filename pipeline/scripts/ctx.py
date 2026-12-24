import os,re,random,sys
D='/workspace/tiabtc-dataset/raw/tiabtc/text'
files=sorted(os.listdir(D))
def load(vid):
  lines=open(f'{D}/{vid}.txt').read().splitlines()
  txt=''; ts=[]
  for l in lines:
    m=re.match(r'\[([^\]|]*)\|(\d+)\] ?(.*)',l)
    if not m: continue
    ts.append((len(txt),m.group(1))); txt+=m.group(3)
  return txt,ts
def ctx(pat,n=12,w=30,seed=1):
  random.seed(seed); hits=[]
  for f in files:
    txt,ts=load(f[:-4])
    for mm in re.finditer(pat,txt):
      t=[x for p,x in ts if p<=mm.start()][-1]
      hits.append((f[:-4],t,txt[max(0,mm.start()-w):mm.end()+w]))
  print(f'##### {pat}: {len(hits)} hits in {len(set(h[0] for h in hits))} videos')
  for h in random.sample(hits,min(n,len(hits))): print('  ',h)
if __name__=='__main__':
  n=int(sys.argv[2]) if len(sys.argv)>2 else 12
  for p in sys.argv[1].split('||'): ctx(p,n)
