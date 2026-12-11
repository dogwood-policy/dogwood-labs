# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Regression checks for the conflict-analysis decision boundary."""

from __future__ import annotations

import unittest
from importlib.resources import files


class ConflictPromptTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.prompt = files(
            "dogwood_disambiguator.prompts"
        ).joinpath("analyze_conflicts.md").read_text(encoding="utf-8")
        cls.normalized_prompt = " ".join(cls.prompt.split())

    def test_uses_v5_semantic_boundary(self) -> None:
        self.assertIn(
            "Prompt version: `conflict-analysis-v5`",
            self.normalized_prompt,
        )
        self.assertIn(
            "Do not decide from the presence or absence of exception "
            "keywords alone",
            self.normalized_prompt,
        )
        self.assertIn(
            "direct affirmative authorization",
            self.normalized_prompt,
        )
        self.assertIn(
            "ordinary broad candidate permit",
            self.normalized_prompt,
        )
        self.assertIn(
            "A `clarification` decision selects the meaning of the candidate "
            "policy; it does not decide whether an existing policy should be "
            "preserved, revised, or removed",
            self.normalized_prompt,
        )

    def test_preserves_negative_boundaries(self) -> None:
        self.assertIn(
            "actions, principal/resource scopes, or conditions are disjoint",
            self.normalized_prompt,
        )
        self.assertIn(
            "When a relevant prior conflict resolution exists",
            self.normalized_prompt,
        )
        self.assertIn(
            "never singles out the forbidden subset as authorized",
            self.normalized_prompt,
        )

    def test_requires_complete_affected_id_retrieval(self) -> None:
        self.assertIn(
            "Include every supplied existing forbid",
            self.normalized_prompt,
        )
        self.assertIn(
            "Exclude unrelated or disjoint policies",
            self.normalized_prompt,
        )

    def test_does_not_contain_evaluation_examples(self) -> None:
        self.assertNotIn("hard_conflict_family_", self.prompt)
        self.assertNotIn("conflict-bedrock-", self.prompt)
        self.assertNotIn("LAB-2024", self.prompt)


if __name__ == "__main__":
    unittest.main()
