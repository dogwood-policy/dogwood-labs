# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: Apache-2.0

"""Protocol-level tests for the dependency-free MCP dispatcher."""

from __future__ import annotations

import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


MVP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MVP_ROOT / "src"))

from dogwood_disambiguator.mcp_server import (  # noqa: E402
    AUDIT_CONTENT_ENV,
    AUDIT_LOG_ENV,
    McpDispatcher,
    _append_audit_event,
    serve,
)
from dogwood_disambiguator.model_client import FixtureModelClient  # noqa: E402
from dogwood_disambiguator.service import DisambiguationService  # noqa: E402


EXAMPLE_ROOT = MVP_ROOT / "examples" / "refund-policy"


class McpDispatcherTest(unittest.TestCase):
    def setUp(self) -> None:
        service = DisambiguationService(
            FixtureModelClient(),
            decision_signing_key=b"t" * 32,
        )
        self.dispatcher = McpDispatcher(service)
        self.schema = (EXAMPLE_ROOT / "schema.cedarschema").read_text()

    def test_initialize_accepts_supported_protocol(self) -> None:
        response = self.dispatcher.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )

        self.assertEqual(
            response["result"]["protocolVersion"], "2025-11-25"
        )
        self.assertIn("tools", response["result"]["capabilities"])

    def test_initialize_rejects_unsupported_protocol(self) -> None:
        response = self.dispatcher.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2099-01-01"},
            }
        )

        self.assertEqual(
            response["result"]["protocolVersion"], "2025-11-25"
        )

    def test_notification_has_no_response(self) -> None:
        self.assertIsNone(
            self.dispatcher.dispatch(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                }
            )
        )

    def test_tools_list_exposes_three_operations(self) -> None:
        response = self.dispatcher.dispatch(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
        )

        self.assertEqual(
            {tool["name"] for tool in response["result"]["tools"]},
            {
                "generate_clarification",
                "resolve_clarification",
                "analyze_conflicts",
            },
        )
        resolve = next(
            tool
            for tool in response["result"]["tools"]
            if tool["name"] == "resolve_clarification"
        )
        answer_properties = resolve["inputSchema"]["properties"]["answer"][
            "properties"
        ]
        self.assertIn("edited_values", answer_properties)
        generate = next(
            tool
            for tool in response["result"]["tools"]
            if tool["name"] == "generate_clarification"
        )
        classification_properties = generate["inputSchema"]["properties"][
            "context"
        ]["properties"]["classification"]["properties"]
        self.assertNotIn("ambiguity_kind", classification_properties)

    def test_tools_call_returns_text_and_structured_content(self) -> None:
        response = self.dispatcher.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "generate_clarification",
                    "arguments": {
                        "context": {
                            "policy_id": "refund",
                            "natural_language_policy": (
                                "Users with the Finance role may issue "
                                "low-risk refunds."
                            ),
                            "schema": {"action_schema": self.schema},
                            "existing_policies": [],
                            "classification": {
                                "label": "Ambiguous",
                                "rationale": "low-risk is unclear",
                            },
                            "decision_record": {
                                "version": 1,
                                "decisions": [],
                            },
                        }
                    },
                },
            }
        )

        tool_result = response["result"]
        self.assertFalse(tool_result["isError"])
        self.assertEqual(
            tool_result["structuredContent"]["status"],
            "needs_user_input",
        )
        self.assertEqual(tool_result["content"][0]["type"], "text")

    def test_invalid_arguments_return_tool_error(self) -> None:
        response = self.dispatcher.dispatch(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {
                    "name": "generate_clarification",
                    "arguments": {},
                },
            }
        )

        self.assertTrue(response["result"]["isError"])
        self.assertEqual(
            response["result"]["structuredContent"]["code"],
            "invalid_arguments",
        )

    def test_unknown_method_returns_json_rpc_error(self) -> None:
        response = self.dispatcher.dispatch(
            {"jsonrpc": "2.0", "id": 5, "method": "unknown"}
        )
        self.assertEqual(response["error"]["code"], -32601)

    def test_internal_error_response_preserves_request_id(self) -> None:
        request = {
            "jsonrpc": "2.0",
            "id": 7,
            "method": "tools/call",
            "params": {},
        }
        standard_input = io.TextIOWrapper(
            io.BytesIO((json.dumps(request) + "\n").encode()),
            encoding="utf-8",
        )
        standard_output = io.StringIO()

        with (
            patch.object(sys, "stdin", standard_input),
            patch.object(sys, "stdout", standard_output),
            patch.object(sys, "stderr", io.StringIO()),
            patch(
                "dogwood_disambiguator.mcp_server.DisambiguationService",
                return_value=self.dispatcher.service,
            ),
            patch.object(
                McpDispatcher,
                "dispatch",
                side_effect=RuntimeError("unexpected"),
            ),
        ):
            serve()

        response = json.loads(standard_output.getvalue())
        self.assertEqual(response["id"], 7)
        self.assertEqual(response["error"]["code"], -32603)

    def test_audit_events_default_to_metadata_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            with patch.dict(os.environ, {AUDIT_LOG_ENV: str(path)}):
                _append_audit_event(
                    {
                        "direction": "request",
                        "message": {"method": "tools/list"},
                    }
                )
            event = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(event["direction"], "request")
        self.assertEqual(event["method"], "tools/list")
        self.assertEqual(event["content_mode"], "metadata")
        self.assertNotIn("message", event)
        self.assertIsInstance(event["timestamp_unix"], float)

    def test_full_audit_content_requires_explicit_opt_in(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            with patch.dict(
                os.environ,
                {
                    AUDIT_LOG_ENV: str(path),
                    AUDIT_CONTENT_ENV: "full",
                },
            ):
                _append_audit_event(
                    {
                        "direction": "request",
                        "message": {
                            "method": "tools/call",
                            "params": {
                                "name": "generate_clarification",
                                "arguments": {"secret": "policy content"},
                            },
                        },
                    }
                )
            event = json.loads(path.read_text(encoding="utf-8"))

        self.assertEqual(event["content_mode"], "full")
        self.assertEqual(
            event["message"]["params"]["arguments"]["secret"],
            "policy content",
        )

    def test_audit_log_file_permissions_are_owner_only(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "audit.jsonl"
            with patch.dict(os.environ, {AUDIT_LOG_ENV: str(path)}):
                _append_audit_event(
                    {
                        "direction": "request",
                        "message": {"method": "tools/list"},
                    }
                )
            permissions = stat.S_IMODE(path.stat().st_mode)

        self.assertEqual(permissions, 0o600)

    def test_audit_log_rejects_symlink(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "target.jsonl"
            target.write_text("", encoding="utf-8")
            path = Path(directory) / "audit.jsonl"
            path.symlink_to(target)

            with (
                patch.dict(os.environ, {AUDIT_LOG_ENV: str(path)}),
                self.assertRaisesRegex(OSError, "symlink"),
            ):
                _append_audit_event(
                    {
                        "direction": "request",
                        "message": {"method": "tools/list"},
                    }
                )


if __name__ == "__main__":
    unittest.main()

