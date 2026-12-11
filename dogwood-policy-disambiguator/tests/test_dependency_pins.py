# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Checks that reviewed supply-chain versions remain reproducible."""

from __future__ import annotations

import unittest
from pathlib import Path


MVP_ROOT = Path(__file__).resolve().parents[1]
DOGWOOD_COMMIT = "996d756de1013b7ae209a14f566a80375a59f2f0"


class DependencyPinTest(unittest.TestCase):
    def test_bedrock_dependencies_are_exactly_pinned(self) -> None:
        project = (MVP_ROOT / "pyproject.toml").read_text()
        constraints = (
            MVP_ROOT / "constraints-bedrock.txt"
        ).read_text().splitlines()

        self.assertIn('bedrock = ["boto3==1.42.97"]', project)
        for requirement in constraints:
            if requirement and not requirement.startswith("#"):
                self.assertRegex(
                    requirement,
                    r"^[A-Za-z0-9_.-]+==[A-Za-z0-9_.+-]+$",
                )

    def test_documented_dogwood_revision_is_immutable(self) -> None:
        readme = (MVP_ROOT / "README.md").read_text()
        validation_script = (
            MVP_ROOT / "scripts" / "validate.sh"
        ).read_text()

        self.assertIn(
            f"git checkout --detach {DOGWOOD_COMMIT}",
            readme,
        )
        self.assertIn(
            'EXPECTED_DOGWOOD_VERSION="dogwood 1.0.0"',
            validation_script,
        )


if __name__ == "__main__":
    unittest.main()
