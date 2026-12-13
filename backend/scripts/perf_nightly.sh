#!/usr/bin/env bash
# Nightly performance numbers: for each size, seed up to it and time every budgeted route; at 4,000 also a 50-user load run.
#   perf_nightly.sh <dsn of an empty database> <out dir>      PERF_SIZES="1000 4000 10000"  PERF_CALLS=20  PERF_TODAY=YYYY-MM-DD
# Writes api-<size>.json, load-4000.json and report.md into <out dir>; exit 1 when any step failed, else the report's exit code.
# Spec: docs/superpowers/specs/2026-12-13-perf-harness.md
set -u
dsn=$1
mkdir -p "$2"
out=$(cd "$2" && pwd)
cd "$(dirname "$0")/.."
sizes=${PERF_SIZES:-"1000 4000 10000"}
calls=${PERF_CALLS:-20}
port=${PERF_PORT:-8011}
failed=0

load_run() {  # 50 users against the API in the environment `time` uses; the server is always stopped
  if curl -s -o /dev/null "http://127.0.0.1:$port/api/health"; then
    echo "perf_nightly: something already listens on port $port" >&2
    failed=1
    return
  fi
  python scripts/perf_budget.py serve --dsn "$dsn" --port $port &
  server=$!
  ready=0
  for _ in $(seq 60); do
    kill -0 "$server" 2>/dev/null || break
    curl -s -o /dev/null "http://127.0.0.1:$port/api/health" && { ready=1; break; }
    sleep 1
  done
  if [ $ready = 1 ]; then
    python scripts/perf_budget.py load --url "http://127.0.0.1:$port" --users 50 --seconds 45 --companies 4000 --out "$out/load-4000.json" || failed=1
  else
    echo "perf_nightly: the API did not start on port $port" >&2
    failed=1
  fi
  kill "$server" 2>/dev/null
  for _ in $(seq 10); do  # requests still in flight can hold a graceful stop up; then it is killed
    kill -0 "$server" 2>/dev/null || break
    sleep 1
  done
  kill -9 "$server" 2>/dev/null
  wait "$server" 2>/dev/null
}

for size in $sizes; do
  if ! python scripts/perf_seed.py --dsn "$dsn" --companies "$size" >/dev/null; then
    failed=1
    break  # a refused or failed seed skips this size and every later one
  fi
  python scripts/perf_budget.py time --dsn "$dsn" --companies "$size" --calls "$calls" --out "$out/api-$size.json" || failed=1
  [ "$size" = 4000 ] && load_run
done

python scripts/perf_budget.py report --dir "$out" ${PERF_TODAY:+--today "$PERF_TODAY"} >"$out/report.md"
report=$?
[ $failed = 1 ] && exit 1
exit $report
