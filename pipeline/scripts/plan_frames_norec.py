#!/usr/bin/env python3
"""plan_frames_norec.py BATCH : same candidate logic as plan_frames.py, but for videos that have no
records.jsonl entry yet, fall back to raw meta (duration) + transcript cues + 30s grid.
Requires annotations_vision/<batch>_ids.json."""
import json, os, re, sys, glob
B = '/workspace/tiabtc-dataset/'
AV = B + 'annotations_vision/'
batch = sys.argv[1]
ids = json.load(open(AV + f'{batch}_ids.json'))
R = {json.loads(l)['meta']['video_id']: json.loads(l) for l in open(B + 'records.jsonl')}
CUES = re.compile(r'日線|週線|周線|4 ?小時|四小時|1 ?小時|一小時|15 ?分|十五分|小級別|大級別|這條線|這一條線|這個位置|這樣的一個位置|這邊|這裡|前高|前低|低點|高點|缺口|盤整|區間|斐波那契|0\.618|0\.66|POC|VAH|VAL|邊緣|上沿|下沿|頸線|趨勢線|目標')
TF = re.compile(r'日線|週線|周線|4 ?小時|四小時|1 ?小時|一小時|15 ?分|十五分')
def transcript_lines(v):
    out = []
    p = B + f'raw/tiabtc/text/{v}.txt'
    for l in open(p):
        m = re.match(r'\[\d+:\d+\|(\d+)\] (.*)', l.strip())
        if m: out.append((int(m.group(1)), m.group(2)))
    return out
plan = {}; norec = []
for v in ids:
    r = R.get(v)
    if r: m = r['meta']
    else:
        norec.append(v); r = {}
        m = json.load(open(glob.glob(B + f'raw/tiabtc/20??/{v}_meta.json')[0]))
    dur = m.get('duration_sec') or 600
    cand = set()
    for t in m.get('keyframe_timestamps_sec') or []: cand |= {t, t + 3}
    for s in r.get('structural_levels') or []:
        t = s.get('timestamp_sec')
        if t is not None: cand |= {t, t + 3}
    for s in r.get('logic_and_triggers') or []:
        t = s.get('timestamp_sec')
        if t is not None: cand.add(t + 3)
    last_tf = None
    for t, txt in transcript_lines(v):
        mm = TF.search(txt)
        if mm and mm.group(0) != last_tf:
            last_tf = mm.group(0); cand.add(t + 4)
        elif CUES.search(txt):
            cand.add(t + 2)
    cand |= set(range(15, dur - 3, 30))
    cand = sorted(c for c in cand if 3 <= c <= dur - 2)
    merged = []
    for c in cand:
        if not merged or c - merged[-1] >= 6: merged.append(int(c))
    plan[v] = merged
json.dump(plan, open(AV + f'{batch}_frame_plan.json', 'w'), indent=0)
print(batch, len(ids), 'videos,', sum(len(x) for x in plan.values()), 'frames; no-record videos:', len(norec))
for v in ids: print(v, len(plan[v]), '(no record)' if v in norec else '')
