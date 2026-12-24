import json, os, glob
os.chdir('/workspace/tiabtc-dataset')
ids = json.load(open('annotations_vision/batch8_ids.json'))
plan = json.load(open('annotations_vision/batch8_frame_plan.json'))
okj = okt = 0; errs = []; nocal = 0; tot = 0
for v in ids:
    jp = f'annotations_vision/frames_ocr/{v}.json'; tp = f'annotations_vision/frames_ocr/{v}.txt'
    if os.path.exists(tp): okt += 1
    if not os.path.exists(jp): errs.append((v, 'no json')); continue
    rs = json.load(open(jp))
    if len(rs) != len(plan[v]): errs.append((v, 'count', len(rs), len(plan[v])))
    else: okj += 1
    for f in rs:
        tot += 1
        if 'error' in f: errs.append((v, f['error'][:100]))
        elif not f.get('calib'): nocal += 1
print('json ok', okj, 'txt', okt, 'frames', tot, 'frame errors', errs, 'frames without calib', nocal)
