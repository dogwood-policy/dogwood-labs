# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Validate the reference policies with the real Dogwood CLI when available."""

from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


MVP_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = MVP_ROOT.parent
DEFAULT_DOGWOOD_BIN = WORKSPACE_ROOT / "dogwood" / "target" / "debug" / "dogwood"
EXAMPLE_ROOT = MVP_ROOT / "examples" / "refund-policy"


class DogwoodExampleTest(unittest.TestCase):
    def test_reference_policy_set_validates(self) -> None:
        configured = os.getenv("DOGWOOD_BIN")
        dogwood_bin = Path(configured) if configured else DEFAULT_DOGWOOD_BIN
        if not dogwood_bin.is_file():
            self.skipTest(
                "Dogwood binary is unavailable; build it or set DOGWOOD_BIN"
            )

        version = subprocess.run(
            [str(dogwood_bin), "--version"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(version.returncode, 0, version.stderr)
        self.assertEqual(version.stdout.strip(), "dogwood 1.0.0")

        manager = (
            EXAMPLE_ROOT / "dogwood-policies" / "manager-approval.dw"
        ).read_text()
        finance = """
@id("finance-low-risk-refund")
permit (
    principal,
    action == RefundService::Action::"Refund",
    resource
)
when {
    principal.hasTag("role") &&
    principal.getTag("role") == "Finance" &&
    context.input.fraud_risk == "LOW"
};
""".strip()
        with tempfile.TemporaryDirectory() as directory:
            policy_set = Path(directory) / "policy-set.dw"
            policy_set.write_text(f"{manager}\n\n{finance}\n")
            result = subprocess.run(
                [
                    str(dogwood_bin),
                    "validate",
                    str(policy_set),
                    "--policy-schema",
                    str(EXAMPLE_ROOT / "schema.cedarschema"),
                    "--format",
                    "json",
                ],
                check=False,
                capture_output=True,
                text=True,
            )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)


if __name__ == "__main__":
    unittest.main()

