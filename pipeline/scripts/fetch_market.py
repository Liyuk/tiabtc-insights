#!/usr/bin/env python3
"""Cache BTCUSDT 15m/1h klines (Binance data-api, fallback api.binance.com, then Coinbase BTC-USD).
Usage: fetch_market.py START_ISO_UTC [END_ISO_UTC]. Merges with existing cache (dedupe by open time)."""
import sys, json, time, csv, pathlib, urllib.request
from datetime import datetime, timezone
ROOT = pathlib.Path(__file__).resolve().parents[1]; MKT = ROOT/'market'
def get(url):
    req = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(req, timeout=30) as r: return json.load(r)
def ms(s): return int(datetime.fromisoformat(s.replace('Z','+00:00')).timestamp()*1000)
def binance(interval, start, end):
    out=[]; t=start
    step = 900000 if interval=='15m' else 3600000
    while t < end:
        data=None
        for base in ('https://data-api.binance.vision','https://api.binance.com'):
            try:
                data=get(f'{base}/api/v3/klines?symbol=BTCUSDT&interval={interval}&startTime={t}&endTime={end}&limit=1000'); src=base; break
            except Exception as e: err=e
        if data is None: raise err
        if not data: break
        out += [[int(k[0]),float(k[1]),float(k[2]),float(k[3]),float(k[4]),float(k[5]),int(k[6])] for k in data]
        t = int(data[-1][0]) + step; time.sleep(0.2)
    return out, 'binance:'+src
def coinbase(interval, start, end):
    gran = 900 if interval=='15m' else 3600; out=[]; t=start//1000
    while t < end//1000:
        e=min(t+gran*300, end//1000)
        f=lambda x: datetime.fromtimestamp(x,timezone.utc).isoformat()
        d=get(f'https://api.exchange.coinbase.com/products/BTC-USD/candles?granularity={gran}&start={f(t)}&end={f(e)}')
        out += [[int(k[0])*1000,float(k[3]),float(k[2]),float(k[1]),float(k[4]),float(k[5]),int(k[0])*1000+gran*1000-1] for k in d]
        t=e; time.sleep(0.35)
    return out, 'coinbase:BTC-USD'
def main():
    start=ms(sys.argv[1]); end=ms(sys.argv[2]) if len(sys.argv)>2 else int(time.time()*1000)
    MKT.mkdir(exist_ok=True)
    for iv in ('15m','1h'):
        try: rows,src=binance(iv,start,end)
        except Exception as e:
            print('binance failed',e); rows,src=coinbase(iv,start,end)
        p=MKT/f'BTCUSDT_{iv}.csv'; old={}
        if p.exists():
            for r in csv.reader(open(p)):
                if r[0]=='open_time_ms': continue
                rest=r[1:]
                # tolerate caches that already store open_time_utc as column 2
                if rest and rest[0].endswith('Z'): rest=rest[1:]
                old[int(r[0])]=rest
        for r in rows: old[r[0]]=[str(v) for v in r[1:]]
        with open(p,'w',newline='') as f:
            w=csv.writer(f); w.writerow(['open_time_ms','open_time_utc','open','high','low','close','volume','close_time_ms'])
            for k in sorted(old):
                v=old[k]; w.writerow([k, datetime.fromtimestamp(k/1000,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')]+v)
        ks=sorted(old)
        print(iv, src, 'rows', len(ks), 'from', datetime.fromtimestamp(ks[0]/1000,timezone.utc), 'to', datetime.fromtimestamp(ks[-1]/1000,timezone.utc))
        json.dump({'interval':iv,'source':src,'fetched_at_utc':datetime.now(timezone.utc).isoformat(),'rows':len(ks)}, open(MKT/f'BTCUSDT_{iv}.source.json','w'))
if __name__=='__main__': main()
