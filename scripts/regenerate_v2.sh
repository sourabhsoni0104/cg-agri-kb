#!/usr/bin/env bash
# Regenerate every v2 number, in order. About 30-40 minutes with a warm
# OCR cache on an M-series Mac. Usage:
#   bash scripts/regenerate_v2.sh [adapter_dir]        (default: models/adapters/cg-agri-extract-v2)
set -euo pipefail
cd "$(dirname "$0")/.."
PY=.venv/bin/python
ADAPTER=${1:-models/adapters/cg-agri-extract-v2}
LABEL=$(basename "$ADAPTER" | sed 's/cg-agri-extract-v1/adapted/; s/cg-agri-extract-v2/adapted_v2/')

FROM=${2:-tests}   # start stage: tests | workflow | snapshot
if [ "$FROM" = tests ]; then
echo "== tests";                 $PY -m pytest tests -q
echo "== challenge experiments"; $PY -W ignore -m evaluation.experiments.challenge_experiments E1 E2 E3 E4 E5 E6 E7
echo "== held out set";          for c in baseline adapted adapted_v2; do
                                   [ -f evaluation/configs/$c.yaml ] && $PY -W ignore -m evaluation.harness --config evaluation/configs/$c.yaml
                                 done
fi
if [ "$FROM" != snapshot ]; then
echo "== workflow evaluation";   $PY -W ignore -m evaluation.agents.run_agent_eval --label baseline
                                 $PY -W ignore -m evaluation.agents.run_agent_eval --label "$LABEL" --adapter "$ADAPTER"
echo "== unseen documents";      $PY -W ignore -m scripts.unseen_test --adapter "$ADAPTER"
fi
echo "== snapshot + queries";    $PY -c "import shutil,sys; shutil.copyfile(sys.argv[1], 'db/snapshots/agri_v2.db')" "eval_${LABEL}.db"
                                 $PY -m scripts.run_queries
RUN=$($PY -c "import json;print(json.load(open('evaluation/results/agent_eval_${LABEL}.json'))['run_id'])")
RUNB=$($PY -c "import json;print(json.load(open('evaluation/results/agent_eval_baseline.json'))['run_id'])")
echo "== automation reports";    $PY -m scripts.automation_report "$RUN" --db db/snapshots/agri_v2.db --out evaluation/results/automation_${LABEL}.md
                                 $PY -m scripts.automation_report "$RUNB" --db eval_baseline.db --out evaluation/results/automation_baseline.md
$PY -c "import shutil,sys,pathlib; d=pathlib.Path('evaluation/results/runs'); d.mkdir(exist_ok=True); [p.unlink() for p in d.glob('*.json')]; [shutil.copyfile(f'runs/{r}.json', d/f'{r}.json') for r in sys.argv[1:]]" "$RUN" "$RUNB"
echo "== traces";                for it in imd_raipur_agromet_bulletin_latest cgmfp_godown_list_2025_26 fcs_kms_2024_25_paddy_policy \
                                           fcs_kms_2023_24_paddy_maize_policy cgswc_branch_offices nasa_power_kms_2024_25 cgmfp_tendu_gazette_2026; do
                                   $PY -m scripts.demo_trace "$it" --db db/snapshots/agri_v2.db --max-steps 60 --out "docs/pipeline/traces/$it.txt"
                                 done
echo "== dashboard data";        $PY -m scripts.build_dashboard_data
echo "done"
