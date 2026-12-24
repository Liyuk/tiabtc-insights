#!/workspace/tiabtc-dataset/.venv_ocr/bin/python
"""ocr_batch.py BATCH [workers] : run frame_report2 OCR on every keyframe of a batch, resumable per video.
Output: annotations_vision/frames_ocr/<video_id>.json / .txt (same format as pilot)."""
import json, os, sys, glob, subprocess
from multiprocessing import Pool
B = '/workspace/tiabtc-dataset/'
sys.path.insert(0, B + 'scripts')
batch = sys.argv[1]; workers = int(sys.argv[2]) if len(sys.argv) > 2 else 4
ids = json.load(open(B + f'annotations_vision/{batch}_ids.json'))
OUT = B + 'annotations_vision/frames_ocr'
def do(v):
    dst = f'{OUT}/{v}.json'
    frames = sorted(glob.glob(B + f'raw/tiabtc/keyframes/{v}/[0-9]*.jpg'), key=lambda p: int(os.path.basename(p)[:-4]))
    if os.path.exists(dst):
        try:
            if len(json.load(open(dst))) == len(frames): return v, 'skip', len(frames)
        except Exception: pass
    import frame_report2 as fr
    res = []
    for f in frames:
        try: res.append(fr.process(f))
        except Exception as e: res.append(dict(frame=f, error=repr(e)))
    json.dump(res, open(dst, 'w'), ensure_ascii=False, indent=1)
    return v, 'ok', len(frames)
if __name__ == '__main__':
    with Pool(workers) as p:
        for v, st, n in p.imap_unordered(do, ids):
            print(v, st, n, flush=True)
    print('DONE')
