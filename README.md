<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Dogwood Labs

Dogwood Labs contains experimental tools and research prototypes for [Dogwood](https://github.com/dogwood-policy/dogwood), a governance language designed for AI agents and their tools.

The projects in this repository explore workflows around policy authoring, validation, and evaluation. They complement the Dogwood reference interpreter but are not intended for production authorization enforcement.

📖 **[Get started with the policy disambiguator →](dogwood-policy-disambiguator/README.md)**

## Key features

- **Coding-agent integration** — use Dogwood workflows with Claude Code, Codex CLI, Kiro CLI, and other MCP-compatible coding agents
- **Clarification based on the policy schema** — identify wording that could lead to different authorization results before an agent writes a policy
- **Multi-turn resolution** — preserve user decisions across clarification and conflict-resolution turns
- **Dogwood validation** — validate generated `.dw` policies with the Dogwood CLI before accepting them

## Repository layout

| Path | Description |
|------|-------------|
| [`dogwood-policy-disambiguator/`](dogwood-policy-disambiguator/README.md) | MCP server and coding-agent skill for clarifying ambiguous natural-language policies |
| [`dogwood-policy-disambiguator/skills/`](dogwood-policy-disambiguator/skills/dogwood-policy-disambiguation/SKILL.md) | Policy-disambiguation skill and supporting references |
| [`dogwood-policy-disambiguator/examples/`](dogwood-policy-disambiguator/examples/refund-policy/) | Example files for testing the clarification workflow, including a refund schema and an existing refund policy |
| [`dogwood-policy-disambiguator/docs/`](dogwood-policy-disambiguator/docs/DESIGN_AND_EVALUATION.md) | Design, evaluation results, and limitations |

## Quick start

Install the [Dogwood CLI](https://github.com/dogwood-policy/dogwood/tree/main/dogwood-cli), then set up the policy disambiguator:

```bash
cd dogwood-policy-disambiguator

python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e '.[bedrock]'

DOGWOOD_BIN="$(command -v dogwood)" ./scripts/validate.sh
```

The validation script runs the Python test suite and checks the included Dogwood schema and policies. See the [complete setup guide](dogwood-policy-disambiguator/README.md) for Dogwood installation, Amazon Bedrock configuration, and MCP registration commands.

## Worked example

Consider this natural-language policy:

```text
Users with the Finance role may issue low-risk refunds.
```

`low-risk` could refer to a fraud assessment, an amount threshold, or another domain-specific rule. The policy-disambiguation workflow prevents the coding agent from silently choosing one interpretation:

```text
Natural-language policy
        |
        v
Classify policy ambiguity
        |
        v
Ask a clarification question based on the policy schema
        |
        v
Resolve the user's answer
        |
        v
Author and validate Dogwood
        |
        v
Check interactions with existing policies
```

The MCP server exposes three tools for this workflow:

- `generate_clarification`
- `resolve_clarification`
- `analyze_conflicts`

The coding agent remains responsible for writing the final Dogwood policy, and the Dogwood CLI remains responsible for validating it.

## AI agent integration

The current prototype includes:

- an MCP server communicating over standard input and output;
- a policy-disambiguation skill for the coding agent;
- a local test backend and an Amazon Bedrock backend; and
- setup instructions for Claude Code, Codex CLI, and Kiro CLI.

See [Register the MCP server](dogwood-policy-disambiguator/README.md#4-register-the-mcp-server) and [Install the coding-agent skills](dogwood-policy-disambiguator/README.md#5-install-the-two-skills) for detailed instructions.

## Security and limitations

- The Dogwood repository provides a reference interpreter and is not intended to be used directly as a production authorization engine.
- The policy disambiguator is an experimental authoring aid. Model-generated candidates require user confirmation.
- When the Bedrock backend is enabled, policy text, schemas, existing policies, and prior decisions are sent to the configured AWS account and region.
- Conflict analysis is not a formal proof that a policy set is consistent.
- The local test backend supports only the included refund example.

See the [design and evaluation summary](dogwood-policy-disambiguator/docs/DESIGN_AND_EVALUATION.md) for current results and limitations.
