# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Validation helpers for the public MCP tool contracts."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from typing import Any


class ContractError(ValueError):
    """Raised when a tool request or model response violates its contract."""


VALID_STATUSES = {
    "needs_user_input",
    "resolved",
    "not_translatable",
    "no_conflict",
    "indeterminate",
    "error",
}

VALID_QUESTION_KINDS = {"ambiguity", "conflict"}
VALID_NEXT_ACTIONS = {
    "reclassify",
    "recheck_conflicts",
    "revise_existing_policies",
    "abandon_candidate",
}
ALLOWED_STATUSES_BY_TOOL = {
    "generate_clarification": {
        "needs_user_input",
        "resolved",
        "not_translatable",
        "error",
    },
    "resolve_clarification": {
        "needs_user_input",
        "resolved",
        "not_translatable",
        "error",
    },
    "analyze_conflicts": {
        "needs_user_input",
        "no_conflict",
        "indeterminate",
        "error",
    },
}


def require_object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ContractError(f"{name} must be an object")
    return value


def require_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ContractError(f"{name} must be a non-empty string")
    return value.strip()


def require_bounded_string(
    value: Any, name: str, max_characters: int
) -> str:
    result = require_string(value, name)
    if len(result) > max_characters:
        raise ContractError(
            f"{name} must contain at most {max_characters} characters"
        )
    return result


def optional_string(value: Any, name: str) -> str | None:
    if value is None:
        return None
    return require_string(value, name)


def require_string_list(
    value: Any,
    name: str,
    *,
    allow_empty: bool = False,
) -> list[str]:
    if not isinstance(value, list):
        raise ContractError(f"{name} must be an array")
    result: list[str] = []
    for index, item in enumerate(value):
        if allow_empty:
            if not isinstance(item, str):
                raise ContractError(f"{name}[{index}] must be a string")
            result.append(item)
        else:
            result.append(require_string(item, f"{name}[{index}]"))
    return result


def validate_edited_values(
    value: Any,
    name: str,
    declared_values: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    if value is None:
        return []
    if not isinstance(value, list) or not 1 <= len(value) <= 4:
        raise ContractError(f"{name} must contain 1 to 4 items")

    declared_by_name = {
        item["name"]: item for item in (declared_values or [])
    }
    seen_names: set[str] = set()
    result: list[dict[str, str]] = []
    for index, item_value in enumerate(value):
        item = require_object(item_value, f"{name}[{index}]")
        item_name = require_string(item.get("name"), f"{name}[{index}].name")
        if item_name in seen_names:
            raise ContractError(f"{name} names must be unique")
        seen_names.add(item_name)
        edited_value = require_string(
            item.get("value"), f"{name}[{index}].value"
        )
        unit = optional_string(item.get("unit"), f"{name}[{index}].unit")

        declared = declared_by_name.get(item_name)
        if declared_values is not None and declared is None:
            raise ContractError(
                f"{name}[{index}].name is not editable on the selected "
                "candidate"
            )
        if declared is not None:
            _validate_edited_value_type(
                edited_value,
                unit or declared.get("unit"),
                declared["value_type"],
                f"{name}[{index}].value",
            )

        normalized = {"name": item_name, "value": edited_value}
        if unit is not None:
            normalized["unit"] = unit
        result.append(normalized)
    return result


def _validate_edited_value_type(
    value: str,
    unit: Any,
    value_type: str,
    name: str,
) -> None:
    if value_type == "integer":
        if re.fullmatch(r"[+-]?\d+", value) is None:
            raise ContractError(f"{name} must be an integer")
        return
    if value_type == "decimal":
        try:
            parsed = Decimal(value)
        except InvalidOperation as error:
            raise ContractError(f"{name} must be a decimal") from error
        if not parsed.is_finite():
            raise ContractError(f"{name} must be a finite decimal")
        return
    if value_type == "duration":
        try:
            numeric = float(value)
        except ValueError:
            numeric = math.nan
        if math.isfinite(numeric):
            if not isinstance(unit, str) or not unit.strip():
                raise ContractError(
                    f"{name} requires a unit for a numeric duration"
                )
            return
        if (
            re.fullmatch(
                r"P(?=.*\d)(?:\d+(?:\.\d+)?[YMWD])*"
                r"(?:T(?:\d+(?:\.\d+)?[HMS])+)?",
                value.upper(),
            )
            is None
        ):
            raise ContractError(
                f"{name} must be a numeric duration with a unit or an "
                "ISO-8601 duration"
            )


def validate_decision_record(value: Any) -> dict[str, Any]:
    decision_record = require_object(value, "decision_record")
    version = decision_record.get("version", 1)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ContractError("decision_record.version must be a positive integer")

    decisions = decision_record.get("decisions", [])
    if not isinstance(decisions, list):
        raise ContractError("decision_record.decisions must be an array")
    for index, decision_value in enumerate(decisions):
        decision = require_object(
            decision_value, f"decision_record.decisions[{index}]"
        )
        require_string(
            decision.get("question_id"),
            f"decision_record.decisions[{index}].question_id",
        )
        decision_kind = optional_string(
            decision.get("decision_kind"),
            f"decision_record.decisions[{index}].decision_kind",
        )
        if decision_kind not in {
            None,
            "clarification",
            "conflict_resolution",
        }:
            raise ContractError(
                f"decision_record.decisions[{index}].decision_kind must be "
                "clarification or conflict_resolution"
            )
        selected = optional_string(
            decision.get("selected_candidate_id"),
            f"decision_record.decisions[{index}].selected_candidate_id",
        )
        answer_text = optional_string(
            decision.get("answer_text"),
            f"decision_record.decisions[{index}].answer_text",
        )
        edited_values = validate_edited_values(
            decision.get("edited_values"),
            f"decision_record.decisions[{index}].edited_values",
        )
        if selected is None and answer_text is None and not edited_values:
            raise ContractError(
                f"decision_record.decisions[{index}] requires "
                "selected_candidate_id, edited_values, or answer_text"
            )
        if edited_values and selected is None:
            raise ContractError(
                f"decision_record.decisions[{index}].edited_values requires "
                "selected_candidate_id"
            )
        optional_string(
            decision.get("normalized_meaning"),
            f"decision_record.decisions[{index}].normalized_meaning",
        )
        optional_string(
            decision.get("prompt_version"),
            f"decision_record.decisions[{index}].prompt_version",
        )
    return decision_record


def validate_context(value: Any) -> dict[str, Any]:
    context = require_object(value, "context")
    require_string(context.get("policy_id"), "context.policy_id")
    require_string(
        context.get("natural_language_policy"),
        "context.natural_language_policy",
    )
    schema = require_object(context.get("schema"), "context.schema")
    require_string(schema.get("action_schema"), "context.schema.action_schema")

    for key in ("event_schema", "provider_schema", "macros"):
        optional_string(schema.get(key), f"context.schema.{key}")

    existing = context.get("existing_policies", [])
    require_string_list(existing, "context.existing_policies")

    classification = context.get("classification")
    if classification is not None:
        classification = require_object(
            classification, "context.classification"
        )
        label = require_string(
            classification.get("label"),
            "context.classification.label",
        )
        if label not in {"Translatable", "Ambiguous", "Not Translatable"}:
            raise ContractError(
                "context.classification.label must be Translatable, "
                "Ambiguous, or Not Translatable"
            )
        optional_string(
            classification.get("rationale"),
            "context.classification.rationale",
        )
    validate_decision_record(
        context.get("decision_record", {"version": 1, "decisions": []})
    )

    optional_string(context.get("request_id"), "context.request_id")
    return context


def validate_question(value: Any) -> dict[str, Any]:
    question = require_object(value, "question")
    question_id = require_string(question.get("id"), "question.id")
    if question_id != question["id"]:
        raise ContractError(
            "question.id must not have leading or trailing whitespace"
        )
    kind = require_string(question.get("kind"), "question.kind")
    if kind not in VALID_QUESTION_KINDS:
        raise ContractError("question.kind must be ambiguity or conflict")
    text = require_bounded_string(
        question.get("text"), "question.text", 500
    )
    if not text.endswith("?"):
        raise ContractError("question.text must end with '?'")

    candidates = question.get("candidates")
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 4:
        raise ContractError("question.candidates must contain 1 to 4 items")

    seen_ids: set[str] = set()
    seen_interpretations: set[str] = set()
    seen_policies: set[str] = set()
    for index, candidate_value in enumerate(candidates):
        candidate = require_object(
            candidate_value, f"question.candidates[{index}]"
        )
        candidate_id = require_string(
            candidate.get("id"), f"question.candidates[{index}].id"
        )
        if candidate_id != candidate["id"]:
            raise ContractError(
                f"question.candidates[{index}].id must not have leading "
                "or trailing whitespace"
            )
        if candidate_id in seen_ids:
            raise ContractError("question candidate ids must be unique")
        seen_ids.add(candidate_id)
        require_bounded_string(
            candidate.get("label"),
            f"question.candidates[{index}].label",
            160,
        )
        interpretation = require_bounded_string(
            candidate.get("interpretation"),
            f"question.candidates[{index}].interpretation",
            1200,
        )
        normalized_interpretation = " ".join(
            interpretation.casefold().split()
        )
        if normalized_interpretation in seen_interpretations:
            raise ContractError(
                "question candidate interpretations must be distinct"
            )
        seen_interpretations.add(normalized_interpretation)
        clarified_policy = require_bounded_string(
            candidate.get("clarified_nl_policy"),
            f"question.candidates[{index}].clarified_nl_policy",
            3000,
        )
        normalized_policy = " ".join(clarified_policy.casefold().split())
        if normalized_policy in seen_policies:
            raise ContractError(
                "question candidate clarified policies must be distinct"
            )
        seen_policies.add(normalized_policy)
        elements = require_object(
            candidate.get("schema_elements"),
            f"question.candidates[{index}].schema_elements",
        )
        for key in ("attributes", "actions"):
            require_string_list(
                elements.get(key, []),
                f"question.candidates[{index}].schema_elements.{key}",
            )
        # Empty text can be the actual literal in a policy condition, such as
        # `protocol_id == ""`; only identifiers must be non-empty.
        require_string_list(
            elements.get("values", []),
            f"question.candidates[{index}].schema_elements.values",
            allow_empty=True,
        )
        behavior_example = optional_string(
            candidate.get("behavior_example"),
            f"question.candidates[{index}].behavior_example",
        )
        if behavior_example is not None and len(behavior_example) > 1000:
            raise ContractError(
                f"question.candidates[{index}].behavior_example must "
                "contain at most 1000 characters"
            )
        editable_values = candidate.get("editable_values", [])
        if not isinstance(editable_values, list) or len(editable_values) > 4:
            raise ContractError(
                f"question.candidates[{index}].editable_values must contain "
                "0 to 4 items"
            )
        seen_editable_names: set[str] = set()
        for value_index, editable_value_value in enumerate(editable_values):
            editable_value = require_object(
                editable_value_value,
                f"question.candidates[{index}].editable_values[{value_index}]",
            )
            prefix = (
                f"question.candidates[{index}].editable_values[{value_index}]"
            )
            editable_name = require_string(
                editable_value.get("name"), f"{prefix}.name"
            )
            if editable_name != editable_value["name"]:
                raise ContractError(
                    f"{prefix}.name must not have leading or trailing "
                    "whitespace"
                )
            if editable_name in seen_editable_names:
                raise ContractError(
                    f"question.candidates[{index}].editable_values names "
                    "must be unique"
                )
            seen_editable_names.add(editable_name)
            require_string(
                editable_value.get("suggested_value"),
                f"{prefix}.suggested_value",
            )
            value_type = require_string(
                editable_value.get("value_type"), f"{prefix}.value_type"
            )
            if value_type not in {"decimal", "integer", "duration", "string"}:
                raise ContractError(
                    f"{prefix}.value_type must be decimal, integer, "
                    f"duration, or string; got {value_type!r}"
                )
            optional_string(
                editable_value.get("constraints"), f"{prefix}.constraints"
            )
            optional_string(editable_value.get("unit"), f"{prefix}.unit")
            require_string(
                editable_value.get("suggestion_basis"),
                f"{prefix}.suggestion_basis",
            )

    if question.get("allow_modified_answer") is not True:
        raise ContractError("question.allow_modified_answer must be true")
    require_string(
        question.get("expected_answer"),
        "question.expected_answer",
    )
    return question


def validate_tool_result(tool_name: str, value: Any) -> dict[str, Any]:
    result = require_object(value, "tool result")
    status = require_string(result.get("status"), "tool result.status")
    if status not in VALID_STATUSES:
        raise ContractError(f"unsupported tool result status: {status}")
    allowed = ALLOWED_STATUSES_BY_TOOL.get(tool_name)
    if allowed is None or status not in allowed:
        raise ContractError(
            f"{tool_name} cannot return status {status}"
        )

    if status == "needs_user_input":
        question = validate_question(result.get("question"))
        if (
            tool_name == "generate_clarification"
            and question["kind"] != "ambiguity"
        ):
            raise ContractError(
                "generate_clarification questions must have kind ambiguity"
            )
        if tool_name == "analyze_conflicts":
            if question["kind"] != "conflict":
                raise ContractError(
                    "analyze_conflicts questions must have kind conflict"
                )
            finding = require_object(result.get("finding"), "finding")
            require_string(finding.get("kind"), "finding.kind")
            require_string(
                finding.get("description"), "finding.description"
            )
    if status == "resolved":
        require_string(
            result.get("clarified_natural_language_policy"),
            "tool result.clarified_natural_language_policy",
        )
        next_action = require_string(
            result.get("next_action"), "tool result.next_action"
        )
        if next_action not in VALID_NEXT_ACTIONS:
            raise ContractError(
                "tool result.next_action must be reclassify, "
                "recheck_conflicts, revise_existing_policies, or "
                "abandon_candidate"
            )
        applied = result.get("applied_decisions")
        require_string_list(applied, "tool result.applied_decisions")
    if tool_name == "analyze_conflicts" and status == "no_conflict":
        require_string(result.get("summary"), "tool result.summary")
    if status in {"not_translatable", "indeterminate"}:
        require_string(result.get("reason"), "tool result.reason")
    if status == "error":
        require_string(result.get("code"), "tool result.code")
        require_string(result.get("message"), "tool result.message")

    require_string(result.get("prompt_version"), "tool result.prompt_version")
    return result
