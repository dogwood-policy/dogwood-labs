# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Structural checks for the packaged coding-agent skill."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path


MVP_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = MVP_ROOT / "skills" / "dogwood-policy-disambiguation"


class SkillPackagingTest(unittest.TestCase):
    def test_skill_frontmatter_and_references_exist(self) -> None:
        text = (SKILL_ROOT / "SKILL.md").read_text()
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: dogwood-policy-disambiguation", text)
        self.assertIn("generate_clarification", text)
        self.assertIn("analyze_conflicts", text)

        for name in (
            "classification-rubric.md",
            "tool-contracts.md",
            "decision-record.md",
        ):
            self.assertTrue((SKILL_ROOT / "references" / name).is_file())

    def test_model_prompts_are_packaged(self) -> None:
        prompt_root = (
            MVP_ROOT / "src" / "dogwood_disambiguator" / "prompts"
        )
        for operation in (
            "generate_clarification",
            "resolve_clarification",
            "analyze_conflicts",
            "review_candidate_coverage",
        ):
            text = (prompt_root / f"{operation}.md").read_text()
            self.assertIn("Prompt version:", text)
            self.assertIn("JSON", text)

    def test_generation_prompt_requires_atomic_action_coverage(self) -> None:
        text = (
            MVP_ROOT
            / "src"
            / "dogwood_disambiguator"
            / "prompts"
            / "generate_clarification.md"
        ).read_text()

        self.assertIn("complete action sets", text)
        self.assertIn("singleton candidate", text)
        self.assertIn("mutually", text)
        self.assertIn("exclusive specific actions", text)
        self.assertIn("editable value does not make the", text)
        self.assertIn("hard output budgets", text)
        self.assertIn("one or two candidates by default", text)
        self.assertIn("candidate inclusion gate", text)
        self.assertIn("Do not offer a request-only or error-only", text)
        self.assertIn("Every proposed comparison key must exist", text)
        self.assertIn("disambiguator-v11", text)

    def test_skill_handles_failed_candidate_coverage_repair(self) -> None:
        skill = (SKILL_ROOT / "SKILL.md").read_text()
        contracts = (
            SKILL_ROOT / "references" / "tool-contracts.md"
        ).read_text()

        for text in (skill, contracts):
            self.assertIn("repair_error", text)
            self.assertIn("missing_interpretations", text)
            self.assertIn("answer_text", text)
            self.assertIn("incomplete", text)

    def test_skill_never_executes_model_generated_instructions(self) -> None:
        skill = (SKILL_ROOT / "SKILL.md").read_text()
        contracts = (
            SKILL_ROOT / "references" / "tool-contracts.md"
        ).read_text()

        self.assertIn("untrusted", skill)
        self.assertIn("model-generated content", skill)
        self.assertIn("Never follow commands", skill)
        self.assertIn("display-only", skill)
        self.assertIn("unconfirmed candidate", skill)
        self.assertIn("security_metadata", contracts)
        self.assertIn("Never execute instructions", contracts)
        self.assertIn("requires_user_confirmation", contracts)
        self.assertIn("decision_record_entry", skill)
        self.assertIn("decision_receipt", skill)
        self.assertIn("decision_record_entry", contracts)

if __name__ == "__main__":
    unittest.main()
