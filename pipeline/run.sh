#!/usr/bin/env bash
# Pipeline completo: Finviz + FRED + 10-K de la SEC -> site/data.json
# Local: FINVIZ_AUTH=xxxx bash pipeline/run.sh
set -euo pipefail
cd "$(dirname "$0")/.."
python3 pipeline/fetch_inputs.py
python3 pipeline/sec_extract.py data/fv_tickers.txt
python3 pipeline/compute.py
python3 pipeline/build_data.py
cp data/app_data.json site/data.json
echo "site/data.json actualizado"
