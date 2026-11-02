#!/usr/bin/env bash
set -euo pipefail

MVP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PYTHON_BIN="${PYTHON_BIN:-python3}"
export PYTHONDONTWRITEBYTECODE=1

PYTHONPATH="${MVP_ROOT}/src" "${PYTHON_BIN}" -m unittest discover \
  -s "${MVP_ROOT}/tests" -v

if [[ -z "${DOGWOOD_BIN:-}" ]]; then
  echo "DOGWOOD_BIN is not set; skipping the Dogwood CLI example check."
  exit 0
fi

if [[ ! -x "${DOGWOOD_BIN}" ]]; then
  echo "DOGWOOD_BIN is not executable: ${DOGWOOD_BIN}" >&2
  exit 1
fi

EXAMPLE_ROOT="${MVP_ROOT}/examples/refund-policy"

"${DOGWOOD_BIN}" schema action \
  "${EXAMPLE_ROOT}/schema.cedarschema"

"${DOGWOOD_BIN}" validate \
  "${EXAMPLE_ROOT}/dogwood-policies/manager-approval.dw" \
  --policy-schema "${EXAMPLE_ROOT}/schema.cedarschema"

