#!/usr/bin/env python3
"""ocr_txt.py BATCH : write frames_ocr/<video_id>.txt (pilot text format) from frames_ocr/<video_id>.json."""
import json, sys
B = '/workspace/tiabtc-dataset/annotations_vision/'
ids = json.load(open(B + f'{sys.argv[1]}_ids.json'))
for v in ids:
    rs = json.load(open(B + f'frames_ocr/{v}.json'))
    L = []
    for f in rs:
        fr = f.get('frame', '').replace('/workspace/tiabtc-dataset/', '')
        if 'error' in f:
            L.append(f"== {fr} | ERROR {f['error']}"); continue
        tf = ' | '.join(f"{a}-{b}:{t}" for a, b, t in f.get('tf_buttons', []))
        L.append(f"== {fr} | tf: {tf} | calib {f.get('calib')}")
        L.append('   lines: ' + '; '.join(f"{l['color']}@{l['y']}={l.get('price')}({l.get('px')})" for l in f.get('lines', [])))
        L.append('   axlbl: ' + '; '.join(f"{a.get('bg')}:{a.get('text')}@{a.get('y')}~{a.get('price_at_row')}" for a in f.get('axis_labels', [])))
    open(B + f'frames_ocr/{v}.txt', 'w').write('\n'.join(L) + '\n')
print(len(ids), 'txt written')
