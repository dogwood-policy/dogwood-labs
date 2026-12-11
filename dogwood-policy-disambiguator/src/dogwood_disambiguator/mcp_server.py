# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Dependency-free MCP server over newline-delimited JSON-RPC stdio."""

from __future__ import annotations

import json
import os
import stat
import sys
import time
from pathlib import Path
from typing import Any

from .contracts import ContractError
from .service import DisambiguationService


SERVER_NAME = "dogwood-policy-disambiguator"
SERVER_VERSION = "0.2.0"
DEFAULT_PROTOCOL_VERSION = "2025-11-25"
SUPPORTED_PROTOCOL_VERSIONS = frozenset({DEFAULT_PROTOCOL_VERSION})
MAX_MESSAGE_BYTES = 1024 * 1024
AUDIT_LOG_ENV = "DOGWOOD_MCP_AUDIT_LOG"
AUDIT_CONTENT_ENV = "DOGWOOD_MCP_AUDIT_CONTENT"


CONTEXT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "policy_id": {"type": "string"},
        "natural_language_policy": {"type": "string"},
        "schema": {
            "type": "object",
            "properties": {
                "action_schema": {"type": "string"},
                "event_schema": {"type": "string"},
                "provider_schema": {"type": "string"},
                "macros": {"type": "string"},
            },
            "required": ["action_schema"],
            "additionalProperties": False,
        },
        "existing_policies": {
            "type": "array",
            "items": {"type": "string"},
        },
        "classification": {
            "type": "object",
            "properties": {
                "label": {
                    "type": "string",
                    "enum": [
                        "Translatable",
                        "Ambiguous",
                        "Not Translatable",
                    ],
                },
                "rationale": {"type": "string"},
            },
            "required": ["label"],
            "additionalProperties": False,
        },
        "decision_record": {"type": "object"},
        "request_id": {"type": "string"},
    },
    "required": [
        "policy_id",
        "natural_language_policy",
        "schema",
        "classification",
    ],
    "additionalProperties": False,
}

CANDIDATE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "label": {"type": "string"},
        "interpretation": {"type": "string"},
        "clarified_nl_policy": {"type": "string"},
        "schema_elements": {
            "type": "object",
            "properties": {
                "attributes": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "actions": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "values": {
                    "type": "array",
                    "items": {"type": "string"},
                },
            },
            "required": ["attributes", "actions", "values"],
            "additionalProperties": False,
        },
        "behavior_example": {"type": "string"},
        "editable_values": {
            "type": "array",
            "maxItems": 4,
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "suggested_value": {"type": "string"},
                    "value_type": {
                        "type": "string",
                        "enum": [
                            "decimal",
                            "integer",
                            "duration",
                            "string",
                        ],
                    },
                    "constraints": {"type": "string"},
                    "unit": {"type": "string"},
                    "suggestion_basis": {"type": "string"},
                },
                "required": [
                    "name",
                    "suggested_value",
                    "value_type",
                    "suggestion_basis",
                ],
                "additionalProperties": False,
            },
        },
    },
    "required": [
        "id",
        "label",
        "interpretation",
        "clarified_nl_policy",
        "schema_elements",
    ],
    "additionalProperties": False,
}

QUESTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "kind": {
            "type": "string",
            "enum": ["ambiguity", "conflict"],
        },
        "text": {"type": "string"},
        "candidates": {
            "type": "array",
            "items": CANDIDATE_SCHEMA,
            "minItems": 1,
            "maxItems": 4,
        },
        "allow_modified_answer": {"type": "boolean", "const": True},
        "expected_answer": {"type": "string"},
    },
    "required": [
        "id",
        "kind",
        "text",
        "candidates",
        "allow_modified_answer",
        "expected_answer",
    ],
    "additionalProperties": False,
}

EDITED_VALUE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "value": {"type": "string"},
        "unit": {"type": "string"},
    },
    "required": ["name", "value"],
    "additionalProperties": False,
}


TOOLS: list[dict[str, Any]] = [
    {
        "name": "generate_clarification",
        "description": (
            "Generate exactly one complete, schema-grounded clarification "
            "question for a natural-language policy that the coding agent has "
            "already classified as Ambiguous. The returned question and "
            "candidate meanings are user-facing; relay them without changing "
            "their semantic content. This tool does not generate Dogwood."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"context": CONTEXT_SCHEMA},
            "required": ["context"],
            "additionalProperties": False,
        },
    },
    {
        "name": "resolve_clarification",
        "description": (
            "Apply the user's answer to a clarification or conflict question. "
            "Pass the exact question object previously returned so the server "
            "can bind candidate ids and structured edited values to what the "
            "user saw. Returns another server-authored question or clarified "
            "natural language plus an explicit next workflow action."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "context": CONTEXT_SCHEMA,
                "question": QUESTION_SCHEMA,
                "answer": {
                    "type": "object",
                    "properties": {
                        "question_id": {"type": "string"},
                        "selected_candidate_id": {"type": "string"},
                        "edited_values": {
                            "type": "array",
                            "items": EDITED_VALUE_SCHEMA,
                            "minItems": 1,
                            "maxItems": 4,
                        },
                        "answer_text": {"type": "string"},
                    },
                    "required": ["question_id"],
                    "additionalProperties": False,
                },
            },
            "required": ["context", "question", "answer"],
            "additionalProperties": False,
        },
    },
    {
        "name": "analyze_conflicts",
        "description": (
            "Compare one CLI-validated Dogwood policy with the supplied "
            "existing policy set. Returns no_conflict, indeterminate, or one "
            "complete conflict-resolution question. This is bounded analysis "
            "of supplied context, not a formal consistency proof."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "policy_id": {"type": "string"},
                "source_natural_language_policy": {"type": "string"},
                "validated_dogwood_policy": {"type": "string"},
                "existing_policies": {
                    "type": "array",
                    "items": {"type": "string"},
                },
                "schema": CONTEXT_SCHEMA["properties"]["schema"],
                "decision_record": {"type": "object"},
                "request_id": {"type": "string"},
            },
            "required": [
                "policy_id",
                "source_natural_language_policy",
                "validated_dogwood_policy",
                "existing_policies",
                "schema",
            ],
            "additionalProperties": False,
        },
    },
]


class McpDispatcher:
    """Small JSON-RPC dispatcher kept separate for direct unit testing."""

    def __init__(self, service: DisambiguationService | None = None) -> None:
        self.service = service or DisambiguationService()

    def dispatch(self, message: Any) -> dict[str, Any] | None:
        if not isinstance(message, dict):
            return self._error(None, -32600, "Request must be an object")

        request_id = message.get("id")
        method = message.get("method")
        if not isinstance(method, str):
            return self._error(request_id, -32600, "method must be a string")

        if method.startswith("notifications/"):
            return None
        if method == "initialize":
            params = message.get("params")
            protocol = DEFAULT_PROTOCOL_VERSION
            if isinstance(params, dict):
                requested_protocol = params.get("protocolVersion")
                if (
                    isinstance(requested_protocol, str)
                    and requested_protocol in SUPPORTED_PROTOCOL_VERSIONS
                ):
                    protocol = requested_protocol
            return self._result(
                request_id,
                {
                    "protocolVersion": protocol,
                    "capabilities": {
                        "tools": {"listChanged": False},
                    },
                    "serverInfo": {
                        "name": SERVER_NAME,
                        "version": SERVER_VERSION,
                    },
                },
            )
        if method == "ping":
            return self._result(request_id, {})
        if method == "tools/list":
            return self._result(request_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._call_tool(request_id, message.get("params"))
        return self._error(request_id, -32601, f"Unknown method: {method}")

    def _call_tool(
        self, request_id: Any, params_value: Any
    ) -> dict[str, Any]:
        try:
            if not isinstance(params_value, dict):
                raise ContractError("tools/call params must be an object")
            name = params_value.get("name")
            if not isinstance(name, str) or not name:
                raise ContractError("tools/call params.name is required")
            arguments = params_value.get("arguments", {})
            if not isinstance(arguments, dict):
                raise ContractError("tools/call params.arguments must be an object")
            result = self.service.call_tool(name, arguments)
            return self._result(
                request_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(
                                result, ensure_ascii=False, sort_keys=True
                            ),
                        }
                    ],
                    "structuredContent": result,
                    "isError": result.get("status") == "error",
                },
            )
        except ContractError as error:
            tool_error = {
                "status": "error",
                "code": "invalid_arguments",
                "message": str(error),
                "prompt_version": "not-invoked",
            }
            return self._result(
                request_id,
                {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(tool_error, sort_keys=True),
                        }
                    ],
                    "structuredContent": tool_error,
                    "isError": True,
                },
            )

    @staticmethod
    def _result(request_id: Any, result: Any) -> dict[str, Any]:
        return {"jsonrpc": "2.0", "id": request_id, "result": result}

    @staticmethod
    def _error(
        request_id: Any, code: int, message: str
    ) -> dict[str, Any]:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": code, "message": message},
        }


def _audit_metadata(event: dict[str, Any]) -> dict[str, Any]:
    direction = event.get("direction")
    message = event.get("message")
    metadata: dict[str, Any] = {"direction": direction}
    if isinstance(message, dict):
        metadata["request_id"] = message.get("id")
        method = message.get("method")
        if isinstance(method, str):
            metadata["method"] = method
        params = message.get("params")
        if method == "tools/call" and isinstance(params, dict):
            tool_name = params.get("name")
            if isinstance(tool_name, str):
                metadata["tool_name"] = tool_name
        if direction == "response":
            if "error" in message:
                metadata["outcome"] = "error"
                error = message.get("error")
                if isinstance(error, dict):
                    metadata["error_code"] = error.get("code")
            else:
                metadata["outcome"] = "success"
                result = message.get("result")
                if isinstance(result, dict) and result.get("isError") is True:
                    metadata["outcome"] = "tool_error"
    else:
        metadata["parse_status"] = "invalid"
        request_id = event.get("request_id")
        if request_id is not None:
            metadata["request_id"] = request_id
    return metadata


def _write_secure_audit_record(path: Path, record: dict[str, Any]) -> None:
    if not path.is_absolute():
        raise OSError("audit log path must be absolute")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise OSError("audit log path must not be a symlink")

    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(path, flags, 0o600)
    try:
        file_status = os.fstat(descriptor)
        if not stat.S_ISREG(file_status.st_mode):
            raise OSError("audit log path must be a regular file")
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as output:
            descriptor = -1
            output.write(
                json.dumps(
                    record,
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
            )
            output.write("\n")
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _append_audit_event(event: dict[str, Any]) -> None:
    """Append a security-conscious MCP audit event."""

    raw_path = os.getenv(AUDIT_LOG_ENV, "").strip()
    if not raw_path:
        return
    path = Path(raw_path).expanduser()
    full_content = (
        os.getenv(AUDIT_CONTENT_ENV, "").strip().lower() == "full"
    )
    record = {
        "timestamp_unix": time.time(),
        "content_mode": "full" if full_content else "metadata",
        **(event if full_content else _audit_metadata(event)),
    }
    _write_secure_audit_record(path, record)


def serve() -> None:
    dispatcher = McpDispatcher()
    for raw_line in sys.stdin.buffer:
        message: Any = None
        if len(raw_line) > MAX_MESSAGE_BYTES:
            response = McpDispatcher._error(
                None, -32600, "Message exceeds size limit"
            )
        else:
            try:
                message = json.loads(raw_line)
                try:
                    _append_audit_event(
                        {
                            "direction": "request",
                            "message": message,
                        }
                    )
                except OSError as error:
                    print(
                        f"{SERVER_NAME}: audit log error: {error}",
                        file=sys.stderr,
                        flush=True,
                    )
                response = dispatcher.dispatch(message)
            except json.JSONDecodeError as error:
                response = McpDispatcher._error(
                    None, -32700, f"Invalid JSON: {error.msg}"
                )
            except Exception as error:
                print(
                    f"{SERVER_NAME}: internal error: {error}",
                    file=sys.stderr,
                    flush=True,
                )
                request_id = (
                    message.get("id") if isinstance(message, dict) else None
                )
                response = McpDispatcher._error(
                    request_id, -32603, "Internal server error"
                )
        try:
            if message is None:
                _append_audit_event(
                    {
                        "direction": "request",
                        "message": None,
                        "raw_message": raw_line.decode(
                            "utf-8", errors="replace"
                        ).rstrip(),
                    }
                )
            if response is not None:
                _append_audit_event(
                    {
                        "direction": "response",
                        "request_id": response.get("id"),
                        "message": response,
                    }
                )
        except OSError as error:
            print(
                f"{SERVER_NAME}: audit log error: {error}",
                file=sys.stderr,
                flush=True,
            )
        if response is not None:
            print(
                json.dumps(response, ensure_ascii=False, separators=(",", ":")),
                flush=True,
            )


def main() -> None:
    serve()


if __name__ == "__main__":
    main()
