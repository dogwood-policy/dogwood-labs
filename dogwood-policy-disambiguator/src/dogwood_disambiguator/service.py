# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Stateless application service behind the MCP tools."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import stat
import sys
from pathlib import Path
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
DECISION_SIGNING_KEY_BYTES = 32
DECISION_SIGNING_KEY_FILENAME = "decision-signing.key"


def _default_decision_signing_key_path() -> Path:
    if sys.platform == "darwin":
        state_root = Path.home() / "Library" / "Application Support"
    elif os.name == "nt":
        state_root = Path(
            os.getenv("LOCALAPPDATA", Path.home() / "AppData" / "Local")
        )
    else:
        configured_root = os.getenv("XDG_STATE_HOME")
        state_root = (
            Path(configured_root).expanduser()
            if configured_root
            else Path.home() / ".local" / "state"
        )
    return (
        state_root
        / "dogwood-policy-disambiguator"
        / DECISION_SIGNING_KEY_FILENAME
    )


def _read_decision_signing_key(path: Path) -> bytes:
    if path.is_symlink():
        raise RuntimeError(
            f"decision signing key path must not be a symlink: {path}"
        )
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        file_status = os.fstat(descriptor)
        if not stat.S_ISREG(file_status.st_mode):
            raise RuntimeError(
                f"decision signing key path is not a regular file: {path}"
            )
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "rb") as key_file:
            descriptor = -1
            key = key_file.read(DECISION_SIGNING_KEY_BYTES + 1)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    if len(key) != DECISION_SIGNING_KEY_BYTES:
        raise RuntimeError(
            "decision signing key file must contain exactly "
            f"{DECISION_SIGNING_KEY_BYTES} bytes: {path}"
        )
    return key


def _load_or_create_decision_signing_key(path: Path) -> bytes:
    directory = path.parent
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory_status = directory.lstat()
    if not stat.S_ISDIR(directory_status.st_mode) or directory.is_symlink():
        raise RuntimeError(
            f"decision signing key directory is not secure: {directory}"
        )
    os.chmod(directory, 0o700)

    key = secrets.token_bytes(DECISION_SIGNING_KEY_BYTES)
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, "O_NOFOLLOW", 0)
    )
    try:
        descriptor = os.open(path, flags, 0o600)
    except FileExistsError:
        return _read_decision_signing_key(path)

    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as key_file:
            descriptor = -1
            key_file.write(key)
            key_file.flush()
            os.fsync(key_file.fileno())
    finally:
        if descriptor >= 0:
            os.close(descriptor)
    return key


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


def _unqualified_action_name(action_reference: str) -> str:
    """Return the schema action name from a qualified Cedar reference."""
    candidate = action_reference.rsplit("::", 1)[-1]
    if (
        len(candidate) >= 2
        and candidate.startswith('"')
        and candidate.endswith('"')
    ):
        try:
            decoded = json.loads(candidate)
        except (json.JSONDecodeError, TypeError):
            return candidate[1:-1]
        if isinstance(decoded, str):
            return decoded
    return candidate


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _json_sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _text_sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class DisambiguationService:
    """Validate tool inputs, invoke a model backend, and validate outputs."""

    def __init__(
        self,
        model_client: ModelClient | None = None,
        decision_signing_key: bytes | None = None,
        decision_signing_key_path: Path | None = None,
    ) -> None:
        self.model_client = model_client or model_client_from_environment()
        if decision_signing_key is None:
            key_path = (
                decision_signing_key_path
                or _default_decision_signing_key_path()
            )
            decision_signing_key = _load_or_create_decision_signing_key(
                key_path
            )
        if len(decision_signing_key) < DECISION_SIGNING_KEY_BYTES:
            raise ValueError(
                "decision_signing_key must contain at least "
                f"{DECISION_SIGNING_KEY_BYTES} bytes"
            )
        self._decision_signing_key = decision_signing_key
        self._decision_signing_key_id = hashlib.sha256(
            decision_signing_key
        ).hexdigest()[:16]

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

        self._verify_decision_record(name, request)

        try:
            result = self.model_client.generate_structured(name, request)
            result = validate_tool_result(name, result)
            if name == "generate_clarification":
                result = self._review_action_candidate_coverage(
                    request, result
                )
            result = validate_tool_result(name, result)
            self._validate_referenced_actions(name, request, result)
            result["security_metadata"] = {
                "model_output_untrusted": True,
                "must_not_execute_as_instructions": True,
                "requires_user_confirmation": (
                    result.get("status") == "needs_user_input"
                ),
            }
            if (
                name == "resolve_clarification"
                and result.get("status") != "error"
            ):
                result["decision_record_entry"] = (
                    self._create_decision_record_entry(request, result)
                )
            return result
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
            review_status = review["status"]
            review_prompt_version = review["prompt_version"]
            if review_status == "needs_revision":
                missing_interpretations = review[
                    "missing_interpretations"
                ]
                review_problems = review["problems"]
            elif review_status != "pass":
                raise ValueError(
                    "candidate coverage review status must be pass or "
                    "needs_revision"
                )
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

        if review_status == "pass":
            result["quality_metadata"] = {
                "generation_passes": 1,
                "coverage_review_status": "pass",
                "coverage_review_prompt_version": review_prompt_version,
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
            "missing_interpretations": missing_interpretations,
            "problems": review_problems,
        }
        try:
            repaired = validate_tool_result(
                "generate_clarification",
                self.model_client.generate_structured(
                    "generate_clarification", repair_request
                ),
            )
        except Exception as error:
            result["quality_metadata"] = {
                "generation_passes": 1,
                "coverage_review_status": "repair_error",
                "coverage_review_prompt_version": review_prompt_version,
                "missing_interpretations": missing_interpretations,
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
            "coverage_review_prompt_version": review_prompt_version,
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
    def _validate_referenced_actions(
        operation: str,
        request: dict[str, Any],
        result: dict[str, Any],
    ) -> None:
        if result.get("status") != "needs_user_input":
            return

        if operation == "analyze_conflicts":
            action_schema = request["schema"]["action_schema"]
        else:
            action_schema = request["context"]["schema"]["action_schema"]
        declared_actions = set(_declared_action_names(action_schema))

        for candidate_index, candidate in enumerate(
            result["question"]["candidates"]
        ):
            references = candidate["schema_elements"].get("actions", [])
            for action_reference in references:
                action_name = _unqualified_action_name(action_reference)
                if action_name not in declared_actions:
                    raise ContractError(
                        "question.candidates"
                        f"[{candidate_index}].schema_elements.actions "
                        f"references undeclared action {action_reference!r}"
                    )

    @staticmethod
    def _decision_answer_payload(decision: dict[str, Any]) -> dict[str, Any]:
        payload = {"question_id": decision["question_id"]}
        for key in (
            "selected_candidate_id",
            "answer_text",
            "edited_values",
        ):
            value = decision.get(key)
            if value not in (None, [], ""):
                payload[key] = value
        return payload

    def _create_decision_record_entry(
        self,
        request: dict[str, Any],
        result: dict[str, Any],
    ) -> dict[str, Any]:
        context = request["context"]
        question = request["question"]
        answer = self._decision_answer_payload(request["answer"])
        input_policy = context["natural_language_policy"]
        output_policy = result.get(
            "clarified_natural_language_policy", input_policy
        )
        receipt_payload = {
            "version": 1,
            "key_id": self._decision_signing_key_id,
            "policy_id": context["policy_id"],
            "input_policy_sha256": _text_sha256(input_policy),
            "output_policy_sha256": _text_sha256(output_policy),
            "question_sha256": _json_sha256(question),
            "answer_sha256": _json_sha256(answer),
        }
        signature = hmac.new(
            self._decision_signing_key,
            _canonical_json(receipt_payload),
            hashlib.sha256,
        ).hexdigest()
        entry = {
            **answer,
            "decision_kind": (
                "clarification"
                if question["kind"] == "ambiguity"
                else "conflict_resolution"
            ),
            "prompt_version": result["prompt_version"],
            "question_sha256": receipt_payload["question_sha256"],
            "decision_receipt": {
                **receipt_payload,
                "signature": signature,
            },
        }
        return entry

    def _verify_decision_record(
        self,
        operation: str,
        request: dict[str, Any],
    ) -> None:
        if operation == "analyze_conflicts":
            policy_id = request["policy_id"]
            current_policy = request["source_natural_language_policy"]
            decision_record = request.get(
                "decision_record", {"version": 1, "decisions": []}
            )
        else:
            context = request["context"]
            policy_id = context["policy_id"]
            current_policy = context["natural_language_policy"]
            decision_record = context.get(
                "decision_record", {"version": 1, "decisions": []}
            )

        decisions = decision_record.get("decisions", [])
        previous_output_hash: str | None = None
        for index, decision in enumerate(decisions):
            receipt = decision.get("decision_receipt")
            if not isinstance(receipt, dict):
                raise ContractError(
                    f"decision_record.decisions[{index}] requires a signed "
                    "decision_receipt; ask the user to reconfirm the decision"
                )
            signature = receipt.get("signature")
            if not isinstance(signature, str):
                raise ContractError(
                    f"decision_record.decisions[{index}].decision_receipt "
                    "requires signature"
                )
            receipt_payload = {
                key: value
                for key, value in receipt.items()
                if key != "signature"
            }
            expected_signature = hmac.new(
                self._decision_signing_key,
                _canonical_json(receipt_payload),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(signature, expected_signature):
                raise ContractError(
                    f"decision_record.decisions[{index}] has an invalid "
                    "decision_receipt signature"
                )
            if receipt.get("key_id") != self._decision_signing_key_id:
                raise ContractError(
                    f"decision_record.decisions[{index}] was signed by a "
                    "different server key"
                )
            if receipt.get("policy_id") != policy_id:
                raise ContractError(
                    f"decision_record.decisions[{index}] belongs to a "
                    "different policy"
                )
            answer = self._decision_answer_payload(decision)
            if receipt.get("answer_sha256") != _json_sha256(answer):
                raise ContractError(
                    f"decision_record.decisions[{index}] answer was modified"
                )
            if receipt.get("question_sha256") != decision.get(
                "question_sha256"
            ):
                raise ContractError(
                    f"decision_record.decisions[{index}] question hash was "
                    "modified"
                )
            input_hash = receipt.get("input_policy_sha256")
            output_hash = receipt.get("output_policy_sha256")
            if (
                previous_output_hash is not None
                and input_hash != previous_output_hash
            ):
                raise ContractError(
                    f"decision_record.decisions[{index}] does not continue "
                    "the signed policy decision chain"
                )
            if not isinstance(output_hash, str):
                raise ContractError(
                    f"decision_record.decisions[{index}] has an invalid "
                    "output policy hash"
                )
            previous_output_hash = output_hash

        if (
            previous_output_hash is not None
            and previous_output_hash != _text_sha256(current_policy)
        ):
            raise ContractError(
                "decision_record does not belong to the current policy content"
            )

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
