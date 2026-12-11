#!/usr/bin/env bash
# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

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

EXPECTED_DOGWOOD_VERSION="dogwood 1.0.0"
ACTUAL_DOGWOOD_VERSION="$("${DOGWOOD_BIN}" --version)"
if [[ "${ACTUAL_DOGWOOD_VERSION}" != "${EXPECTED_DOGWOOD_VERSION}" ]]; then
  echo "Unsupported Dogwood version: ${ACTUAL_DOGWOOD_VERSION}" >&2
  echo "Expected: ${EXPECTED_DOGWOOD_VERSION}" >&2
  exit 1
fi

EXAMPLE_ROOT="${MVP_ROOT}/examples/refund-policy"

"${DOGWOOD_BIN}" schema action \
  "${EXAMPLE_ROOT}/schema.cedarschema"

"${DOGWOOD_BIN}" validate \
  "${EXAMPLE_ROOT}/dogwood-policies/manager-approval.dw" \
  --policy-schema "${EXAMPLE_ROOT}/schema.cedarschema"

