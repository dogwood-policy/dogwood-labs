"""Stateless application service behind the MCP tools."""

from __future__ import annotations

import json
import re
from typing import Any

from .contracts import (
    ContractError,
    optional_string,
    require_object,
    require_string,
    require_string_list,
    validate_context,
    validate_decision_record,
    validate_edited_values,
    validate_question,
    validate_tool_result,
)
from .model_client import ModelClient, model_client_from_environment


MAX_REQUEST_BYTES = 512 * 1024


def _declared_action_names(action_schema: str) -> list[str]:
    """Extract action names without treating comments or prose as syntax."""
    tokens: list[tuple[str, str]] = []
    index = 0
    while index < len(action_schema):
        character = action_schema[index]

        if character.isspace():
            index += 1
            continue
        if action_schema.startswith("//", index):
            newline = action_schema.find("\n", index + 2)
            index = len(action_schema) if newline < 0 else newline + 1
            continue
        if action_schema.startswith("/*", index):
            comment_end = action_schema.find("*/", index + 2)
            index = (
                len(action_schema)
                if comment_end < 0
                else comment_end + 2
            )
            continue
        if character == '"':
            literal_start = index
            index += 1
            escaped = False
            while index < len(action_schema):
                current = action_schema[index]
                index += 1
                if escaped:
                    escaped = False
                elif current == "\\":
                    escaped = True
                elif current == '"':
                    break
            literal = action_schema[literal_start:index]
            try:
                value = json.loads(literal)
            except (json.JSONDecodeError, TypeError):
                value = literal[1:-1]
            tokens.append(("string", value))
            continue
        if character.isalpha() or character == "_":
            identifier_start = index
            index += 1
            while index < len(action_schema):
                current = action_schema[index]
                if not (current.isalnum() or current == "_"):
                    break
                index += 1
            tokens.append(
                (
                    "identifier",
                    action_schema[identifier_start:index],
                )
            )
            continue

        tokens.append(("symbol", character))
        index += 1

    actions: set[str] = set()
    for token_index, (kind, value) in enumerate(tokens):
        if kind != "identifier" or value != "action":
            continue
        name_index = token_index + 1
        expect_name = True
        while name_index < len(tokens):
            next_kind, next_value = tokens[name_index]
            if expect_name:
                if next_kind not in {"identifier", "string"}:
                    break
                actions.add(next_value)
                expect_name = False
            else:
                if next_kind != "symbol" or next_value != ",":
                    break
                expect_name = True
            name_index += 1

    return sorted(actions)


class DisambiguationService:
    """Validate tool inputs, invoke a model backend, and validate outputs."""

    def __init__(self, model_client: ModelClient | None = None) -> None:
        self.model_client = model_client or model_client_from_environment()

    def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        self._check_request_size(arguments)
        if name == "generate_clarification":
            request = self._validate_generate(arguments)
        elif name == "resolve_clarification":
            request = self._validate_resolve(arguments)
        elif name == "analyze_conflicts":
            request = self._validate_conflicts(arguments)
        else:
            raise ContractError(f"unknown tool: {name}")

        try:
            result = self.model_client.generate_structured(name, request)
            result = validate_tool_result(name, result)
            if name == "generate_clarification":
                result = self._review_action_candidate_coverage(
                    request, result
                )
            return validate_tool_result(name, result)
        except ContractError as error:
            return {
                "status": "error",
                "code": "model_contract_error",
                "message": str(error),
                "prompt_version": "invalid-response",
            }
        except Exception as error:
            return {
                "status": "error",
                "code": "model_backend_error",
                "message": str(error),
                "prompt_version": "unavailable",
            }

    def _review_action_candidate_coverage(
        self,
        request: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, Any]:
        if result.get("status") != "needs_user_input":
            return result
        classification = request["context"].get("classification", {})
        rationale = str(classification.get("rationale", "")).casefold()
        action_sets = {
            tuple(
                sorted(
                    candidate.get("schema_elements", {}).get(
                        "actions", []
                    )
                )
            )
            for candidate in result["question"]["candidates"]
        }
        action_choice_visible = len(action_sets) > 1
        mentions_action = re.search(r"\bactions?\b", rationale) is not None
        if not mentions_action and not action_choice_visible:
            return result

        review_method = getattr(
            self.model_client, "review_candidate_coverage", None
        )
        if not callable(review_method):
            return result

        review_request = {
            "natural_language_policy": request["context"][
                "natural_language_policy"
            ],
            "classification": classification,
            "declared_actions": request["coverage_hints"][
                "declared_actions"
            ],
            "question": result["question"],
        }
        try:
            review = review_method(review_request)
        except Exception as error:
            result["quality_metadata"] = {
                "generation_passes": 1,
                "coverage_review_status": "error",
                "coverage_review_error": (
                    f"{type(error).__name__}: {error}"
                )[:1000],
            }
            result["pipeline_calls"] = [
                self._model_call_metadata(
                    "generate_clarification", result
                )
            ]
            return result

        if review["status"] == "pass":
            result["quality_metadata"] = {
                "generation_passes": 1,
                "coverage_review_status": "pass",
                "coverage_review_prompt_version": review[
                    "prompt_version"
                ],
            }
            result["pipeline_calls"] = [
                self._model_call_metadata(
                    "generate_clarification", result
                ),
                self._model_call_metadata(
                    "review_candidate_coverage", review
                ),
            ]
            return result

        repair_request = dict(request)
        repair_request["candidate_coverage_review"] = {
            "missing_interpretations": review[
                "missing_interpretations"
            ],
            "problems": review["problems"],
        }
        try:
            repaired = self.model_client.generate_structured(
                "generate_clarification", repair_request
            )
        except Exception as error:
            result["quality_metadata"] = {
                "generation_passes": 1,
                "coverage_review_status": "repair_error",
                "coverage_review_prompt_version": review[
                    "prompt_version"
                ],
                "missing_interpretations": review[
                    "missing_interpretations"
                ],
                "repair_error": f"{type(error).__name__}: {error}"[:1000],
            }
            result["pipeline_calls"] = [
                self._model_call_metadata(
                    "generate_clarification", result
                ),
                self._model_call_metadata(
                    "review_candidate_coverage", review
                ),
            ]
            return result
        repaired["quality_metadata"] = {
            "generation_passes": 2,
            "coverage_review_status": "revision_requested",
            "coverage_review_prompt_version": review["prompt_version"],
        }
        repaired["pipeline_calls"] = [
            self._model_call_metadata("generate_clarification", result),
            self._model_call_metadata(
                "review_candidate_coverage", review
            ),
            self._model_call_metadata(
                "generate_clarification_repair", repaired
            ),
        ]
        return repaired

    @staticmethod
    def _model_call_metadata(
        operation: str, result: dict[str, Any]
    ) -> dict[str, Any]:
        return {
            "operation": operation,
            "prompt_version": result.get("prompt_version"),
            "model_attempts": result.get("model_attempts"),
            "model_usage": result.get("model_usage"),
            "stop_reason": result.get("stop_reason"),
            "http_retry_attempts": result.get("http_retry_attempts"),
            "aws_request_id": result.get("aws_request_id"),
        }

    @staticmethod
    def _validate_generate(arguments: Any) -> dict[str, Any]:
        payload = require_object(arguments, "arguments")
        context = validate_context(payload.get("context"))
        classification = context.get("classification")
        if (
            not isinstance(classification, dict)
            or classification.get("label") != "Ambiguous"
        ):
            raise ContractError(
                "generate_clarification requires an Ambiguous classification"
            )
        return {
            "context": context,
            "coverage_hints": DisambiguationService._coverage_hints(context),
        }

    @staticmethod
    def _validate_resolve(arguments: Any) -> dict[str, Any]:
        payload = require_object(arguments, "arguments")
        context = validate_context(payload.get("context"))
        question = validate_question(payload.get("question"))
        answer = require_object(payload.get("answer"), "answer")
        question_id = require_string(
            answer.get("question_id"), "answer.question_id"
        )
        if question_id != question["id"]:
            raise ContractError(
                "answer.question_id must match the supplied question.id"
            )
        selected = optional_string(
            answer.get("selected_candidate_id"),
            "answer.selected_candidate_id",
        )
        answer_text = optional_string(
            answer.get("answer_text"), "answer.answer_text"
        )
        selected_candidate = None
        if selected is not None:
            selected_candidate = next(
                (
                    candidate
                    for candidate in question["candidates"]
                    if candidate["id"] == selected
                ),
                None,
            )
            if selected_candidate is None:
                raise ContractError(
                    "answer.selected_candidate_id is not present in the "
                    "supplied question"
                )
        edited_values = validate_edited_values(
            answer.get("edited_values"),
            "answer.edited_values",
            (
                selected_candidate.get("editable_values", [])
                if selected_candidate is not None
                else None
            ),
        )
        if selected is None and answer_text is None and not edited_values:
            raise ContractError(
                "answer requires selected_candidate_id, edited_values, "
                "or answer_text"
            )
        if edited_values and selected is None:
            raise ContractError(
                "answer.edited_values requires selected_candidate_id"
            )
        if edited_values and answer_text is not None:
            raise ContractError(
                "answer.edited_values cannot be combined with answer_text"
            )

        normalized_answer = dict(answer)
        if edited_values:
            normalized_answer["edited_values"] = edited_values
        return {
            "context": context,
            "question": question,
            "answer": normalized_answer,
        }

    @staticmethod
    def _validate_conflicts(arguments: Any) -> dict[str, Any]:
        payload = require_object(arguments, "arguments")
        require_string(payload.get("policy_id"), "policy_id")
        require_string(
            payload.get("source_natural_language_policy"),
            "source_natural_language_policy",
        )
        require_string(
            payload.get("validated_dogwood_policy"),
            "validated_dogwood_policy",
        )
        require_string_list(
            payload.get("existing_policies", []), "existing_policies"
        )
        schema = require_object(payload.get("schema"), "schema")
        require_string(schema.get("action_schema"), "schema.action_schema")
        for key in ("event_schema", "provider_schema", "macros"):
            optional_string(schema.get(key), f"schema.{key}")
        validate_decision_record(
            payload.get("decision_record", {"version": 1, "decisions": []})
        )
        optional_string(payload.get("request_id"), "request_id")
        return payload

    @staticmethod
    def _check_request_size(arguments: Any) -> None:
        try:
            encoded = json.dumps(arguments, ensure_ascii=False).encode("utf-8")
        except (TypeError, ValueError) as error:
            raise ContractError("arguments must be JSON serializable") from error
        if len(encoded) > MAX_REQUEST_BYTES:
            raise ContractError(
                f"tool request exceeds {MAX_REQUEST_BYTES} bytes"
            )

    @staticmethod
    def _coverage_hints(context: dict[str, Any]) -> dict[str, list[str]]:
        schema = context["schema"]
        action_schema = schema["action_schema"]
        event_schema = schema.get("event_schema") or ""
        actions = _declared_action_names(action_schema)
        event_kinds = sorted(
            set(
                re.findall(
                    r"::(request|response|error)\b",
                    event_schema,
                )
            )
        )
        return {
            "declared_actions": actions,
            "declared_event_kinds": event_kinds,
        }
