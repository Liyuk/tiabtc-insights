import json, os, hashlib, sys
plan = json.load(open(sys.argv[1])); root = sys.argv[2]
rows = []
for v in plan:
    d = os.path.join(root, v)
    for f in os.listdir(d):
        if f.startswith('._'): print('SIDECAR', v, f)
        if f.endswith('.jpg'):
            p = os.path.join(d, f)
            rows.append((v + '/' + f, hashlib.sha256(open(p, 'rb').read()).hexdigest()))
rows.sort()
with open(sys.argv[3], 'w') as o:
    for k, h in rows: o.write(f"{h}  {k}\n")
print('files', len(rows), 'planned', sum(len(x) for x in plan.values()))
