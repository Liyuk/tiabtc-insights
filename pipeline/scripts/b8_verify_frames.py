import json, os, sys
plan = json.load(open(sys.argv[1])); root = sys.argv[2]
tot = 0; bad = []
for v, secs in plan.items():
    d = os.path.join(root, v)
    have = set(int(f[:-4]) for f in os.listdir(d) if f.endswith('.jpg') and f[:-4].isdigit() and not f.startswith('._')) if os.path.isdir(d) else set()
    small = [s for s in secs if os.path.exists(os.path.join(d, f'{s}.jpg')) and os.path.getsize(os.path.join(d, f'{s}.jpg')) <= 5000]
    side = [f for f in os.listdir(d) if f.startswith('._')] if os.path.isdir(d) else []
    extra = have - set(secs); miss = set(secs) - have
    tot += len(have)
    if miss or extra or small or side: bad.append((v, sorted(miss), sorted(extra), small, side))
print(root, 'videos', len(plan), 'frames', tot, 'planned', sum(len(x) for x in plan.values()), 'problems', bad)
