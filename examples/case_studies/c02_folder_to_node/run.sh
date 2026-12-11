#!/usr/bin/env bash
# Case 2: turn a folder of files into a running GeoNode, then call it with curl and Python.
#   Input : a GeoJSON and a CSV (Kenya's 47 counties and their 2020 population)
#   Output: a node on http://127.0.0.1:${PORT:-9841} serving both as data cards
set -euo pipefail
cd "$(dirname "$0")"
PORT="${PORT:-9841}"
rm -rf out && mkdir -p out/kenya-2020
cp ../data/kenya_counties.geojson ../data/kenya_county_population_2020.csv out/kenya-2020/

echo "== 1. scan the folder into a draft node"
geonode-factory init out/kenya-2020 --node-id ke-admin-2020 --name "Kenya counties 2020" \
  --operator "GeoNexus case studies" --endpoint "http://127.0.0.1:${PORT}" \
  --include-local-compute --output out/node
python -c "import json; print([g['code'] for g in json.load(open('out/node/readiness-gaps.json'))])"
cp out/node/inventory.json out/inventory.draft.json        # case 12 starts from this draft

echo "== 2. complete what only the owner can know: licence, release, source, extent"
python complete_inventory.py out/node/inventory.json

echo "== 3. serve it (the key is generated here and never written to disk)"
export GEONEXUS_NODE_API_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
geonode-factory serve out/node/inventory.json --port "$PORT" > out/node.log 2>&1 &
NODE_PID=$!
trap 'kill $NODE_PID 2>/dev/null' EXIT
until curl -sf "http://127.0.0.1:${PORT}/health" > /dev/null; do sleep 0.2; done

echo "== 4. call it"
curl -s "http://127.0.0.1:${PORT}/health"; echo
curl -s -o /dev/null -w "geo.capabilities without a key: HTTP %{http_code}\n" -X POST "http://127.0.0.1:${PORT}/geomcp" \
  -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"geo.capabilities","params":{}}'
curl -s -X POST "http://127.0.0.1:${PORT}/geomcp" -H "X-API-Key: ${GEONEXUS_NODE_API_KEY}" \
  -H 'content-type: application/json' -d '{"jsonrpc":"2.0","id":1,"method":"geo.capabilities","params":{}}' \
  | python -c "import json,sys; r=json.load(sys.stdin)['result']; print('tools:', sorted(s['name'] for s in r['skills']))"
python call.py "http://127.0.0.1:${PORT}"
