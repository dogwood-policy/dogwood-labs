<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Refund policy demo

When asked to author or modify a Dogwood policy from natural language:

1. Read `../../skills/dogwood-policy-disambiguation/SKILL.md`.
2. For translatable wording, follow the Dogwood repository's
   `autoformalize-policies` skill, but use only its formalization and
   validation steps. Skip its disambiguation step.
3. Validate every generated policy with the Dogwood CLI and
   `schema.cedarschema`.

The disambiguation MCP server owns all clarification and conflict-resolution
questions. Do not invent alternatives in the coding agent.
