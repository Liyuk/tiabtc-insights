#!/bin/bash
cd /workspace/tiabtc-dataset
mkdir -p backups/b10 && cp records.jsonl trade_plans.jsonl trade_plans.md playbook.md playbook_stats.* backups/b10/
sed 's/batch9/batch10/g' scripts/add_batch9_meta_records.py > scripts/add_batch10_meta_records.py
grep -n batch scripts/add_batch10_meta_records.py
for v in $(python3 -c "import json;print(' '.join(json.load(open('annotations_vision/batch10_ids.json'))))"); do ls raw/tiabtc/2026/${v}_transcript.json >/dev/null || echo missing $v; done
python3 scripts/add_batch10_meta_records.py; wc -l records.jsonl
python3 - <<'EOF'
import json
ids=[json.loads(l)['meta']['video_id'] for l in open('records.jsonl')]
print(len(ids),len(set(ids)))
for l in open('records.jsonl').readlines()[200:]:
  r=json.loads(l);print(r['meta']['video_id'],r['meta']['published_at_utc'],r['meta']['title'],r['meta']['is_btc_analysis'],r['freshness_check']['publish_spot_price'])
EOF
cd annotations_vision
mkdir -p b10_tx b10_dg b10_view batch10_plans
sed 's/batch9/batch10/g;s/b9_/b10_/g' b9_txbuild.py > b10_txbuild.py
sed 's/b9_/b10_/g;s/batch9/batch10/g' b9_dg.py > b10_dg.py
sed 's/b9_/b10_/g' b9_view.py > b10_view.py
sed 's/b9_/b10_/g' b9_px.py > b10_px.py
python3 b10_txbuild.py && python3 b10_dg.py
wc -c b10_tx/*.txt | tail -1; wc -c b10_dg/*
