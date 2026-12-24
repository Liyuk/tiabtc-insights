#!/usr/bin/env python3
"""Fetch Bybit BTCUSDT linear perpetual 15m klines -> market/bybit_BTCUSDT_perp_15m.csv
Usage: python3 fetch_bybit_btc_15m.py [--start 2023-12-23T00:00:00Z] [--end-open 2026-12-23T23:45:00Z]
--end-open = open time of the last candle to include. If omitted, uses the latest completed 15m candle.
Supports incremental update: if the output CSV exists, resumes from the last stored candle.
"""
import argparse, csv, json, os, sys, time, datetime as dt
import urllib.request, urllib.error

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "market", "bybit_BTCUSDT_perp_15m.csv")
HOSTS = ["https://api.bybit.com", "https://api.bytick.com"]
STEP = 900_000
COLS = ["open_time_ms", "open_time_utc", "open", "high", "low", "close", "volume", "turnover"]

def parse_iso(s):
    return int(dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc).timestamp() * 1000)

def iso(ms):
    return dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def get(url, tries=6):
    delay = 1.0
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "tiabtc-dataset/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.loads(r.read())
            if d.get("retCode") == 0:
                return d["result"]["list"]
            print("api error", d.get("retCode"), d.get("retMsg"), file=sys.stderr)
        except Exception as e:
            print("request error", e, file=sys.stderr)
        time.sleep(delay); delay *= 2
    raise RuntimeError("failed: " + url)

def fetch(start, end_open):
    rows = {}
    host_i = 0
    cur_end = end_open
    while cur_end >= start:
        url = (f"{HOSTS[host_i]}/v5/market/kline?category=linear&symbol=BTCUSDT&interval=15"
               f"&limit=1000&start={start}&end={cur_end}")
        try:
            lst = get(url)
        except RuntimeError:
            if host_i + 1 < len(HOSTS):
                host_i += 1; continue
            raise
        if not lst:
            break
        ts = [int(x[0]) for x in lst]
        for x in lst:
            t = int(x[0])
            if start <= t <= end_open:
                rows[t] = x
        mn = min(ts)
        if mn <= start or mn - STEP >= cur_end:
            break
        cur_end = mn - STEP
        time.sleep(0.08)
    return rows

def validate(path, start, end_open):
    with open(path) as f:
        rd = csv.DictReader(f); data = list(rd)
    ts = [int(r["open_time_ms"]) for r in data]
    dups = len(ts) - len(set(ts))
    asc = all(a < b for a, b in zip(ts, ts[1:]))
    gaps = []
    for a, b in zip(ts, ts[1:]):
        if b - a != STEP:
            t = a + STEP
            while t < b:
                gaps.append(iso(t)); t += STEP
    bad = 0
    for r in data:
        o, h, l, c = (float(r[k]) for k in ("open", "high", "low", "close"))
        if not (l <= min(o, c) and max(o, c) <= h and l > 0 and float(r["volume"]) >= 0):
            bad += 1
    missing_edges = []
    if ts and ts[0] != start: missing_edges.append(f"starts at {iso(ts[0])}, expected {iso(start)}")
    if ts and ts[-1] != end_open: missing_edges.append(f"ends at {iso(ts[-1])}, expected {iso(end_open)}")
    rep = dict(count=len(ts), first=iso(ts[0]) if ts else None, last=iso(ts[-1]) if ts else None,
               strictly_ascending=asc, duplicates=dups, missing_intervals=len(gaps),
               missing_list=gaps[:50], ohlc_bad=bad, edge_notes=missing_edges,
               expected_count=(end_open - start) // STEP + 1)
    return rep

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", default="2023-12-23T00:00:00Z")
    ap.add_argument("--end-open", default=None)
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args()
    start = parse_iso(a.start)
    if a.end_open:
        end_open = parse_iso(a.end_open)
    else:
        now = int(time.time() * 1000)
        end_open = (now // STEP) * STEP - STEP  # last fully closed candle
    existing = {}
    if os.path.exists(a.out):
        with open(a.out) as f:
            for r in csv.DictReader(f):
                existing[int(r["open_time_ms"])] = r
    fetch_from = start
    if existing and min(existing) <= start:
        fetch_from = max(existing)  # refetch last stored candle in case it was incomplete
    rows = fetch(fetch_from, end_open)
    merged = {t: r for t, r in existing.items() if start <= t <= end_open}
    for t, x in rows.items():
        merged[t] = dict(zip(COLS, [t, iso(t), x[1], x[2], x[3], x[4], x[5], x[6]]))
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f); w.writerow(COLS)
        for t in sorted(merged):
            r = merged[t]; w.writerow([r[c] for c in COLS])
    os.replace(tmp, a.out)
    rep = validate(a.out, start, end_open)
    rep.update(source=HOSTS[0] + "/v5/market/kline?category=linear&symbol=BTCUSDT&interval=15",
               fetched_at_utc=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               file=os.path.basename(a.out), bytes=os.path.getsize(a.out))
    with open(os.path.splitext(a.out)[0] + ".source.json", "w") as f:
        json.dump(rep, f, indent=2, ensure_ascii=False)
    print(json.dumps(rep, indent=2, ensure_ascii=False))

if __name__ == "__main__":
    main()
