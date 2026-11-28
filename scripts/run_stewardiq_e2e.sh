#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"

TIER="all"
BACKEND_ONLY=0
FRONTEND_ONLY=0
COLLECT_ONLY=0

usage() {
  cat <<'EOF'
Usage: ./scripts/run_stewardiq_e2e.sh [OPTIONS]

Run the StewardIQ opaque-box E2E test suite (backend pytest + frontend node:test).

Options:
  --tier 1|2|3|4|all   Select E2E tier to execute (default: all)
  --backend-only       Run only backend pytest E2E tests
  --frontend-only      Run only frontend Node E2E tests
  --collect-only       Collect/syntax-check selected tests without executing them
  -h, --help           Show this help message and exit
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --tier)
      if [[ $# -lt 2 ]]; then
        echo "Error: --tier requires an argument (1|2|3|4|all)" >&2
        usage >&2
        exit 2
      fi
      TIER="$2"
      shift 2
      ;;
    --tier=*)
      TIER="${1#*=}"
      shift
      ;;
    --backend-only)
      BACKEND_ONLY=1
      shift
      ;;
    --frontend-only)
      FRONTEND_ONLY=1
      shift
      ;;
    --collect-only)
      COLLECT_ONLY=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Error: unknown option '$1'" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$TIER" in
  1|2|3|4|all) ;;
  *)
    echo "Error: invalid --tier '$TIER' (expected 1, 2, 3, 4, or all)" >&2
    usage >&2
    exit 2
    ;;
esac

if [[ "$BACKEND_ONLY" -eq 1 && "$FRONTEND_ONLY" -eq 1 ]]; then
  echo "Error: --backend-only and --frontend-only cannot be combined" >&2
  usage >&2
  exit 2
fi

select_pytest() {
  if [[ -x "$BACKEND_DIR/.venv/bin/pytest" ]]; then
    echo "$BACKEND_DIR/.venv/bin/pytest"
  elif command -v pytest >/dev/null 2>&1; then
    command -v pytest
  else
    echo "Error: pytest not found in $BACKEND_DIR/.venv/bin/pytest or PATH" >&2
    return 1
  fi
}

run_backend() {
  local pytest_bin
  pytest_bin="$(select_pytest)" || return $?
  local args=(-q tests/e2e_stewardiq)

  if [[ "$TIER" != "all" ]]; then
    args+=(-m "tier${TIER}")
  fi
  if [[ "$COLLECT_ONLY" -eq 1 ]]; then
    args=(--collect-only "${args[@]}")
  fi

  echo "[stewardiq-e2e] Backend: $pytest_bin ${args[*]}"
  (cd "$BACKEND_DIR" && "$pytest_bin" "${args[@]}") || return $?
}

frontend_tier_files() {
  case "$TIER" in
    1) echo "tests/e2e_stewardiq/t1_feature_coverage.test.ts" ;;
    2) echo "tests/e2e_stewardiq/t2_boundary_cases.test.ts" ;;
    3) echo "tests/e2e_stewardiq/t3_cross_feature.test.ts" ;;
    4) echo "tests/e2e_stewardiq/t4_real_world_scenarios.test.ts" ;;
    all)
      echo "tests/e2e_stewardiq/t1_feature_coverage.test.ts"
      echo "tests/e2e_stewardiq/t2_boundary_cases.test.ts"
      echo "tests/e2e_stewardiq/t3_cross_feature.test.ts"
      echo "tests/e2e_stewardiq/t4_real_world_scenarios.test.ts"
      ;;
  esac
}

run_frontend() {
  if ! command -v node >/dev/null 2>&1; then
    echo "Error: node is required to run frontend StewardIQ E2E tests" >&2
    return 1
  fi

  local files=()
  while IFS= read -r f; do
    [[ -n "$f" ]] && files+=("$f")
  done < <(frontend_tier_files)

  for f in "${files[@]}"; do
    if [[ ! -f "$FRONTEND_DIR/$f" ]]; then
      echo "Error: missing frontend E2E test file '$FRONTEND_DIR/$f'" >&2
      return 1
    fi
  done

  if [[ "$COLLECT_ONLY" -eq 1 ]]; then
    echo "[stewardiq-e2e] Frontend syntax check: ${files[*]}"
    for f in "${files[@]}"; do
      (cd "$FRONTEND_DIR" && node --experimental-strip-types --check "$f") || return $?
    done
    if [[ -f "$FRONTEND_DIR/tests/e2e_stewardiq/helpers.ts" ]]; then
      (cd "$FRONTEND_DIR" && node --experimental-strip-types --check "tests/e2e_stewardiq/helpers.ts") || return $?
    fi
    if [[ -x "$FRONTEND_DIR/node_modules/.bin/oxlint" ]]; then
      echo "[stewardiq-e2e] Frontend oxlint check: tests/e2e_stewardiq"
      (cd "$FRONTEND_DIR" && ./node_modules/.bin/oxlint tests/e2e_stewardiq) || return $?
    fi
  else
    echo "[stewardiq-e2e] Frontend: node --test --experimental-strip-types ${files[*]}"
    (cd "$FRONTEND_DIR" && node --test --experimental-strip-types "${files[@]}") || return $?
  fi
  return 0
}

STATUS=0
if [[ "$FRONTEND_ONLY" -eq 0 ]]; then
  run_backend || STATUS=$?
fi

if [[ "$BACKEND_ONLY" -eq 0 ]]; then
  run_frontend || STATUS=$?
fi

exit "$STATUS"
