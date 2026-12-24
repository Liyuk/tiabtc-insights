#!/usr/bin/env python3
"""compact_batch.py BATCH : write compact text record + transcript for each video of a batch (for plan writing).
Output: annotations_vision/<batch>_compact/<video_id>.txt"""
import json, os, sys
B = '/workspace/tiabtc-dataset/'
batch = sys.argv[1]
ids = json.load(open(B + f'annotations_vision/{batch}_ids.json'))
out = B + f'annotations_vision/{batch}_compact'; os.makedirs(out, exist_ok=True)
R = {json.loads(l)['meta']['video_id']: json.loads(l) for l in open(B + 'records.jsonl')}
def j(x): return json.dumps(x, ensure_ascii=False)
for v in ids:
    r = R.get(v); m = r['meta']
    L = [f"===== {v} {m['title']} pub {m['published_at_utc']} dur {m['duration_sec']} spot {r['freshness_check'].get('publish_spot_price')} kf {m.get('keyframe_timestamps_sec')}",
         f"  kf_note: {m.get('keyframe_note')}",
         f"  structure: {r.get('market_structure')} | bias: {r.get('bias')} | conv: {r.get('conviction_overall')}",
         f"  methods: {j(r.get('analysis_methods'))}",
         f"  timeframes: {j(r['price_and_structure'].get('timeframes'))} | price_action: {j(r.get('price_action'))}",
         f"  external: {j(r['price_and_structure'].get('external_indicators'))}"]
    for s in r.get('structural_levels') or []:
        L.append(f"  LV {j(s)}")
    for s in r.get('logic_and_triggers') or []:
        e = s.get('expected_then') or {}
        L.append(f"  {s.get('rule_id')} [{s.get('timestamp_sec')}s] prem=\"{s.get('premise_state')}\" if=\"{s.get('trigger_if')}\" tt={s.get('trigger_type')} lvl={s.get('trigger_level')} then={j({k: e.get(k) for k in ('direction','entry_condition','target_prices','target_note','invalidation_price','note') if e.get(k) not in (None, [], '')})} conv={s.get('conviction')}")
        L.append(f"      Q: {s.get('quote')}")
    L.append('----- transcript')
    p = B + f"raw/tiabtc/text/{v}.txt"
    if os.path.exists(p):
        L += [l.rstrip() for l in open(p)]
    open(f'{out}/{v}.txt', 'w').write('\n'.join(L) + '\n')
print(len(ids), 'written to', out)
