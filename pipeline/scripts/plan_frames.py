#!/usr/bin/env python3
"""plan_frames.py BATCH_NAME : pick keyframe timestamps for a batch of videos (resumable, reusable).

Usage: python3 scripts/plan_frames.py batch2 [--n 40]
- batch ids: annotations_vision/<batch>_ids.json if it exists; otherwise the next N BTC videos, newest first,
  that have no plans in trade_plans.jsonl (and are not in another batch ids file).
- candidate timestamps = records keyframe_timestamps_sec (+3s) U structural_levels/rule timestamps (+3s)
  U transcript cues (timeframe switches, '这条线/这个位置/这里' pointing words, level words) +2s
  U a coarse grid every 30s.  Candidates closer than 6s are merged.
Output: annotations_vision/<batch>_frame_plan.json  {video_id: [sec,...]}
"""
import json, os, re, sys
B = '/workspace/tiabtc-dataset/'
AV = B + 'annotations_vision/'
batch = sys.argv[1]
n = int(sys.argv[sys.argv.index('--n') + 1]) if '--n' in sys.argv else 40
R = [json.loads(l) for l in open(B + 'records.jsonl')]
meta = {r['meta']['video_id']: r for r in R}
planned = set()
if os.path.exists(B + 'trade_plans.jsonl'):
    planned = set(json.loads(l)['video_id'] for l in open(B + 'trade_plans.jsonl'))
idp = AV + f'{batch}_ids.json'
if os.path.exists(idp):
    ids = json.load(open(idp))
else:
    other = set()
    for f in os.listdir(AV):
        if f.endswith('_ids.json') and not f.startswith(batch):
            try: other |= set(json.load(open(AV + f)))
            except Exception: pass
    Ms = sorted((r['meta'] for r in R), key=lambda m: m['published_at_utc'] or '', reverse=True)
    ids = [m['video_id'] for m in Ms if m.get('is_btc_analysis') and m['video_id'] not in planned and m['video_id'] not in other][:n]
    json.dump(ids, open(idp, 'w'))

CUES = re.compile(r'日線|週線|周線|4 ?小時|四小時|1 ?小時|一小時|15 ?分|十五分|小級別|大級別|這條線|這一條線|這個位置|這樣的一個位置|這邊|這裡|前高|前低|低點|高點|缺口|盤整|區間|斐波那契|0\.618|0\.66|POC|VAH|VAL|邊緣|上沿|下沿|頸線|趨勢線|目標')
TF = re.compile(r'日線|週線|周線|4 ?小時|四小時|1 ?小時|一小時|15 ?分|十五分')

def transcript_lines(v):
    out = []
    p = B + f'raw/tiabtc/text/{v}.txt'
    if os.path.exists(p):
        for l in open(p):
            m = re.match(r'\[\d+:\d+\|(\d+)\] (.*)', l.strip())
            if m: out.append((int(m.group(1)), m.group(2)))
        return out
    tp = meta[v]['meta'].get('transcript_path')
    if tp and os.path.exists(B + tp):
        for s in json.load(open(B + tp))['transcript']:
            out.append((int(s['start_ms'] // 1000), s['text']))
    return out

plan = {}
for v in ids:
    r = meta[v]; m = r['meta']; dur = m.get('duration_sec') or 600
    cand = set()
    for t in m.get('keyframe_timestamps_sec') or []: cand |= {t, t + 3}
    for s in r.get('structural_levels') or []:
        t = s.get('timestamp_sec')
        if t is not None: cand |= {t, t + 3}
    for s in r.get('logic_and_triggers') or []:
        t = s.get('timestamp_sec')
        if t is not None: cand.add(t + 3)
    lines = transcript_lines(v)
    last_tf = None
    for t, txt in lines:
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
print(batch, len(ids), 'videos,', sum(len(x) for x in plan.values()), 'frames')
for v in ids: print(v, len(plan[v]))
