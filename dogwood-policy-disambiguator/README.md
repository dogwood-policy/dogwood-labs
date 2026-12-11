<!-- Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved. -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Dogwood Policy Disambiguation

This project helps coding agents clarify ambiguous natural-language policies before writing Dogwood policies. It asks the user to choose between interpretations that would produce different authorization results, preserves the answer for later turns, and checks the validated policy against existing policies.

The workflow uses three components:

1. The [Dogwood CLI](https://github.com/dogwood-policy/dogwood/tree/main/dogwood-cli) validates generated `.dw` policies.
2. The [Dogwood authoring skill](https://github.com/dogwood-policy/dogwood/blob/main/.claude/skills/autoformalize-policies/SKILL.md) tells the coding agent how to write Dogwood.
3. This project tells the coding agent when to ask the user for clarification and checks the completed policy against existing policies.

Installing this project does not install Dogwood. Complete the steps below in order.

## What the MCP server does

| Tool | Purpose |
|------|---------|
| `generate_clarification` | Creates a question and candidate interpretations based on the natural-language policy and policy schema |
| `resolve_clarification` | Applies the user's answer and records the decision |
| `analyze_conflicts` | Checks a validated policy against available existing policies |

The MCP server generates and resolves questions. It does not write the final Dogwood policy. The coding agent writes the policy, and the Dogwood CLI validates it.

The server communicates through standard input and output. It does not open a network listener or run as a separate background service.

## Requirements

- Python 3.10 or later
- Rust and Cargo with Rust 2024 edition support
- a checkout of the Dogwood repository
- Claude Code, Codex CLI, Kiro CLI, or another MCP-compatible coding agent
- optional: AWS credentials and Amazon Bedrock access for general policy requests

The examples below use this directory layout:

```text
workspace/
├── dogwood/                         # Dogwood repository
├── dogwood-policy-disambiguator/    # this directory
└── policy-project/                  # project where policies will be written
```

Replace the example directories with your own paths.

## Installation

### 1. Install the Dogwood CLI

Clone Dogwood and install its command-line tool:

```bash
git clone https://github.com/dogwood-policy/dogwood.git
cd dogwood
git checkout --detach 996d756de1013b7ae209a14f566a80375a59f2f0
cargo install --locked --path dogwood-cli
```

Confirm that the executable is available:

```bash
dogwood --version
```

The command should print `dogwood 1.0.0`. The pinned commit above is the
revision tested with this project. Update the commit and expected CLI version
together after validating a newer Dogwood release.

### 2. Install the MCP server

From the `dogwood-policy-disambiguator` directory, create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
```

Choose one installation:

```bash
# Local test backend:
python3 -m pip install -e .

# Or Amazon Bedrock:
python3 -m pip install -c constraints-bedrock.txt -e '.[bedrock]'
```

`constraints-bedrock.txt` pins the complete tested Bedrock dependency set.
Update it together with the `boto3` version in `pyproject.toml` after running
the full test suite.

This installs the `dogwood-disambiguator` command. Confirm both executables and run the included checks:

```bash
command -v dogwood
command -v dogwood-disambiguator
DOGWOOD_BIN="$(command -v dogwood)" ./scripts/validate.sh
```

The checks should finish with successful Python tests followed by successful Dogwood schema and policy validation.

### 3. Choose a backend

| Backend | Configuration value | AWS required | Intended use |
|---------|---------------------|--------------|--------------|
| Local test backend | `fixture` | No | Testing the included refund example |
| Amazon Bedrock | `bedrock` | Yes | General policy requests |

For the local test backend, set:

```text
DOGWOOD_DISAMBIGUATOR_BACKEND=fixture
```

For Amazon Bedrock, set:

```text
DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock
DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2
DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5
```

The server reads these values when the coding agent starts it. Put non-secret
backend settings in the agent's MCP registration command in Step 4 or in the
`env` object in [`mcp.example.json`](mcp.example.json). You do not need to edit
the Python source or export the values globally.

Before using Bedrock, confirm that AWS authentication works in the same shell:

```bash
aws sts get-caller-identity
```

The server uses the standard AWS SDK credential chain. Do not put access keys, session tokens, or other credentials in an MCP configuration file.

### 4. Register the MCP server

Use the executable inside this project's virtual environment so the coding agent does not depend on your shell activating the environment:

```bash
DISAMBIGUATOR_ROOT="/absolute/path/to/dogwood-policy-disambiguator"
MCP_COMMAND="${DISAMBIGUATOR_ROOT}/.venv/bin/dogwood-disambiguator"
```

The commands below configure Amazon Bedrock. To use the local test backend, remove the region and model variables and set only `DOGWOOD_DISAMBIGUATOR_BACKEND=fixture`.

#### Claude Code

```bash
claude mcp add --scope project \
  --env DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock \
  --env DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2 \
  --env DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5 \
  dogwood-disambiguator -- "${MCP_COMMAND}"

claude mcp get dogwood-disambiguator
```

#### Codex CLI

```bash
codex mcp add dogwood-disambiguator \
  --env DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock \
  --env DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2 \
  --env DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5 \
  -- "${MCP_COMMAND}"

codex mcp get dogwood-disambiguator
```

#### Kiro CLI

```bash
kiro-cli mcp add \
  --scope workspace \
  --name dogwood-disambiguator \
  --command "${MCP_COMMAND}" \
  --env DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock \
  --env DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2 \
  --env DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5

kiro-cli mcp status --name dogwood-disambiguator
```

[`mcp.example.json`](mcp.example.json) contains the equivalent JSON configuration.

### 5. Install the two skills

The coding agent needs:

- `dogwood-policy-disambiguation` from this project; and
- `autoformalize-policies` from the Dogwood repository.

Choose the skill directory for your coding agent:

| Coding agent | Skill directory |
|--------------|-----------------|
| Claude Code | `${POLICY_PROJECT}/.claude/skills` |
| Codex CLI | `${POLICY_PROJECT}/.agents/skills` |
| Kiro CLI | `${POLICY_PROJECT}/.kiro/skills` |

Set the repository paths and `AGENT_SKILLS_DIR`. This example uses Codex CLI:

```bash
DOGWOOD_ROOT="/absolute/path/to/dogwood"
DISAMBIGUATOR_ROOT="/absolute/path/to/dogwood-policy-disambiguator"
POLICY_PROJECT="/absolute/path/to/policy-project"
AGENT_SKILLS_DIR="${POLICY_PROJECT}/.agents/skills"
```

Copy both skills and the Dogwood documentation:

```bash
mkdir -p "${AGENT_SKILLS_DIR}"
cp -R "${DISAMBIGUATOR_ROOT}/skills/dogwood-policy-disambiguation" \
  "${AGENT_SKILLS_DIR}/"
cp -R "${DOGWOOD_ROOT}/.claude/skills/autoformalize-policies" \
  "${AGENT_SKILLS_DIR}/"
cp -R "${DOGWOOD_ROOT}/dogwood-docs" "${POLICY_PROJECT}/"
```

The Dogwood authoring skill reads the language guide from the copied `dogwood-docs` directory. Run the coding agent from `${POLICY_PROJECT}` so it can discover both skills and the documentation.

### 6. Verify the setup

Copy the included refund schema and existing Manager-approval policy into the policy project:

```bash
mkdir -p "${POLICY_PROJECT}/existing-policies"
cp "${DISAMBIGUATOR_ROOT}/examples/refund-policy/schema.cedarschema" \
  "${POLICY_PROJECT}/schema.cedarschema"
cp "${DISAMBIGUATOR_ROOT}/examples/refund-policy/dogwood-policies/manager-approval.dw" \
  "${POLICY_PROJECT}/existing-policies/"
```

Start the coding agent from `${POLICY_PROJECT}`, then ask:

```text
Create a Dogwood policy for this requirement:
Users with the Finance role may issue low-risk refunds.

Use schema.cedarschema in this project.
```

A correct setup should:

1. identify `low-risk` as ambiguous;
2. call `generate_clarification`;
3. show the generated question and candidates to the user;
4. send the user's answer to `resolve_clarification`;
5. write a `.dw` policy using the Dogwood authoring skill;
6. run `dogwood validate`; and
7. call `analyze_conflicts` after validation succeeds.

## Data handling

When the Bedrock backend is enabled, policy text, schemas, existing policies, and relevant prior decisions are sent to the configured Bedrock model. Use it only with data that may be sent to that AWS account and region.

### Saved decisions

When a user answers a clarification question, the server protects the saved
decision against later changes or reuse with another policy. This protection
continues to work after the server restarts. No setup is required.

### Audit logs

Logging is off by default. For production or other security-sensitive work,
choose a log file by setting an absolute path:

```text
DOGWOOD_MCP_AUDIT_LOG=/absolute/path/to/dogwood-audit.jsonl
```

The default log records which MCP tools were called and whether they succeeded.
It does not record policy text or user answers. The log file is accessible only
to the current user.

For troubleshooting, set `DOGWOOD_MCP_AUDIT_CONTENT=full` to also record
complete requests and responses. Full logs may contain sensitive policy data
and user decisions, so enable this option only when necessary and store the
file securely.

## Troubleshooting

### `dogwood: command not found`

Ensure Cargo's binary directory is on `PATH`:

```bash
export PATH="${HOME}/.cargo/bin:${PATH}"
```

### MCP server starts but Bedrock calls fail

Run `aws sts get-caller-identity`, then confirm that the configured account and region can invoke the selected model.

### Coding agent cannot find the MCP server

Use the absolute `.venv/bin/dogwood-disambiguator` path in the MCP configuration. Do not rely on activating the virtual environment after the coding agent has started.

Running `dogwood-disambiguator` directly may appear to hang because it is waiting for MCP JSON-RPC input.

### Coding agent calls the MCP server but does not write Dogwood

Confirm that both skills and the `dogwood-docs` directory were copied into the policy project and that `dogwood` is available on `PATH`.

## Evaluation

See [`docs/DESIGN_AND_EVALUATION.md`](docs/DESIGN_AND_EVALUATION.md) for the design, evaluation method, current results, and limitations.

## Limitations

- The Dogwood repository provides a reference interpreter and is not intended to be used directly as a production authorization engine.
- Conflict analysis uses the supplied policy context and is not a formal proof that a policy set is consistent.
- The local test backend supports only the included refund example.
- Model-generated candidates require user confirmation.
