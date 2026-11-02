# Dogwood Policy Disambiguation

This project adds multi-turn clarification and conflict handling to Dogwood
policy authoring.

The complete workflow uses three separate components:

1. [Dogwood CLI](https://github.com/dogwood-policy/dogwood/tree/main/dogwood-cli) validates generated `.dw` policies.
2. [Dogwood authoring skill](https://github.com/dogwood-policy/dogwood/blob/main/.claude/skills/autoformalize-policies/SKILL.md) tells a coding agent how to write Dogwood.
3. **This project** provides the disambiguation skill and MCP server.

Installing this project does not install Dogwood itself, so please complete the steps below in order.

## Requirements

- Python 3.10 or later
- Rust and Cargo with Rust 2024 edition support
- a checkout of the Dogwood repository
- Claude Code, Codex CLI, Kiro CLI, or another MCP-compatible coding agent
- optional: AWS credentials and Amazon Bedrock access for live model output

The examples below use this layout:

```text
workspace/
├── dogwood/                         # Dogwood repository
├── dogwood-policy-disambiguator/    # this directory
└── policy-project/                  # project where policies will be written
```

Replace these directory names with your own paths.

## 1. Install the Dogwood CLI

Clone Dogwood and install its command-line tool:

```bash
git clone https://github.com/dogwood-policy/dogwood.git
cd dogwood
cargo install --locked --path dogwood-cli
```

Confirm that the executable is available:

```bash
dogwood --version
```

The output should show `dogwood 1.0.0` or a later compatible version.

## 2. Install the MCP server

From this project's root directory:

```bash
python3 -m venv .venv
source .venv/bin/activate
python3 -m pip install --upgrade pip
python3 -m pip install -e '.[bedrock]'
```

This installs the `dogwood-disambiguator` command. Confirm both executables
and run the included checks:

```bash
command -v dogwood
command -v dogwood-disambiguator
DOGWOOD_BIN="$(command -v dogwood)" ./scripts/validate.sh
```

The checks should finish with `OK`, followed by successful Dogwood schema and
policy validation.

## 3. Choose the values for the MCP configuration

These are environment variables read by the MCP server when the coding agent
starts it. You do not edit them in the Python source, and you do not need to
export them globally in your shell.

Put them in one of these two places:

- the Claude Code, Codex CLI, or Kiro CLI registration command in Step 4; or
- the `env` object in [`mcp.example.json`](mcp.example.json).

### Local fixture

For a local setup test without AWS, put this value in the MCP configuration:

```json
{
  "env": {
    "DOGWOOD_DISAMBIGUATOR_BACKEND": "fixture"
  }
}
```

The fixture handles only the included refund example.

### Amazon Bedrock

For general policy requests, put these values in the MCP configuration:

```json
{
  "env": {
    "DOGWOOD_DISAMBIGUATOR_BACKEND": "bedrock",
    "DOGWOOD_DISAMBIGUATOR_AWS_REGION": "us-west-2",
    "DOGWOOD_DISAMBIGUATOR_MODEL_ID": "global.anthropic.claude-sonnet-5"
  }
}
```

Before starting the coding agent, confirm that AWS authentication works in the
same shell:

```bash
aws sts get-caller-identity
```

The server uses the standard AWS SDK credential chain. Do not put access keys,
session tokens, or other credentials in an MCP configuration file.

The Step 4 commands below already include these Bedrock values, so you only
need to replace the absolute path to the MCP executable.

## 4. Register the MCP server

This is a standard-input/standard-output MCP server. Do not run it as a
separate background service: the coding agent starts the command and
communicates with it directly.

Use the executable inside this project's virtual environment. This avoids
depending on whether the coding agent activates your shell environment.

First set its absolute path:

```bash
DISAMBIGUATOR_ROOT="/absolute/path/to/dogwood-policy-disambiguator"
MCP_COMMAND="${DISAMBIGUATOR_ROOT}/.venv/bin/dogwood-disambiguator"
```

### Claude Code

```bash
claude mcp add --scope project dogwood-disambiguator \
  -e DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock \
  -e DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2 \
  -e DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5 \
  -- "${MCP_COMMAND}"

claude mcp get dogwood-disambiguator
```

### Codex CLI

```bash
codex mcp add dogwood-disambiguator \
  --env DOGWOOD_DISAMBIGUATOR_BACKEND=bedrock \
  --env DOGWOOD_DISAMBIGUATOR_AWS_REGION=us-west-2 \
  --env DOGWOOD_DISAMBIGUATOR_MODEL_ID=global.anthropic.claude-sonnet-5 \
  -- "${MCP_COMMAND}"

codex mcp get dogwood-disambiguator
```

### Kiro CLI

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

To use the local fixture instead, replace the three Bedrock environment
variables with:

```text
DOGWOOD_DISAMBIGUATOR_BACKEND=fixture
```

[`mcp.example.json`](mcp.example.json) contains the equivalent JSON configuration.

## 5. Install the two coding-agent skills

The coding agent needs both:

- `dogwood-policy-disambiguation` from this project; and
- `autoformalize-policies` from the Dogwood repository.

Set the three repository paths:

```bash
DOGWOOD_ROOT="/absolute/path/to/dogwood"
DISAMBIGUATOR_ROOT="/absolute/path/to/dogwood-policy-disambiguator"
POLICY_PROJECT="/absolute/path/to/policy-project"
```

Install the skills for the agent you use:

### Claude Code

```bash
mkdir -p "${POLICY_PROJECT}/.claude/skills"
cp -R "${DISAMBIGUATOR_ROOT}/skills/dogwood-policy-disambiguation" \
  "${POLICY_PROJECT}/.claude/skills/"
cp -R "${DOGWOOD_ROOT}/.claude/skills/autoformalize-policies" \
  "${POLICY_PROJECT}/.claude/skills/"
cp -R "${DOGWOOD_ROOT}/dogwood-docs" "${POLICY_PROJECT}/"
```

### Codex CLI

```bash
mkdir -p "${POLICY_PROJECT}/.agents/skills"
cp -R "${DISAMBIGUATOR_ROOT}/skills/dogwood-policy-disambiguation" \
  "${POLICY_PROJECT}/.agents/skills/"
cp -R "${DOGWOOD_ROOT}/.claude/skills/autoformalize-policies" \
  "${POLICY_PROJECT}/.agents/skills/"
cp -R "${DOGWOOD_ROOT}/dogwood-docs" "${POLICY_PROJECT}/"
```

### Kiro CLI

```bash
mkdir -p "${POLICY_PROJECT}/.kiro/skills"
cp -R "${DISAMBIGUATOR_ROOT}/skills/dogwood-policy-disambiguation" \
  "${POLICY_PROJECT}/.kiro/skills/"
cp -R "${DOGWOOD_ROOT}/.claude/skills/autoformalize-policies" \
  "${POLICY_PROJECT}/.kiro/skills/"
cp -R "${DOGWOOD_ROOT}/dogwood-docs" "${POLICY_PROJECT}/"
```

The copied `dogwood-docs` directory is required because the Dogwood authoring
skill reads the language guide before writing a policy.

Run the coding agent from `policy-project` so it can discover these files.

## 6. Verify the agent setup

Copy the included refund schema and existing policy into the policy project:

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

1. classify `low-risk` as ambiguous;
2. call `generate_clarification`;
3. show the MCP-generated question and candidates to the user;
4. send the user selected answer to `resolve_clarification`;
5. write a `.dw` policy using the Dogwood authoring skill;
6. run `dogwood validate`; and
7. call `analyze_conflicts` after validation succeeds.

The three MCP tools should appear as:

- `generate_clarification`
- `resolve_clarification`
- `analyze_conflicts`

## MCP responsibilities

The MCP server generates and resolves clarification and conflict questions. It
does not write the final Dogwood policy. The coding agent writes the policy and
the Dogwood CLI validates it.

The server communicates through standard input and output and does not open a
network listener.

## Data handling

When the Bedrock backend is enabled, policy text, schemas, existing policies,
and relevant prior decisions are sent to the configured Bedrock model. Only
use it with data that may be sent to that AWS account and region.

Audit logging is disabled by default. Setting `DOGWOOD_MCP_AUDIT_LOG` writes
complete MCP requests and responses to the selected local file. These records
may contain confidential policy and schema content.

## Troubleshooting

### `dogwood: command not found`

Ensure Cargo's binary directory is on `PATH`:

```bash
export PATH="${HOME}/.cargo/bin:${PATH}"
```

### MCP server starts but Bedrock calls fail

Check:

```bash
aws sts get-caller-identity
```

Then confirm the configured account and region can invoke the selected model.

### Coding agent cannot find the MCP server

Use the absolute `.venv/bin/dogwood-disambiguator` path in the MCP
configuration. Do not rely on activating the virtual environment after the
coding agent has started.

If you run `dogwood-disambiguator` directly and it appears to wait without
printing anything, that is expected: it is waiting for MCP JSON-RPC input.

### Coding agent calls the MCP server but does not write Dogwood

Confirm that both skills and the `dogwood-docs` directory were copied into the
policy project, and that `dogwood` is available on `PATH`.

## Evaluation

The design, evaluation method, current results, and limitations are summarized
in [`docs/DESIGN_AND_EVALUATION.md`](docs/DESIGN_AND_EVALUATION.md).

## Limitations

- The Dogwood repository provides a reference interpreter and is not intended
  to be used directly as a production authorization engine.
- Conflict analysis uses the supplied policy context and is not a formal proof
  of policy-set consistency.
- The fixture backend supports only the included refund example.
- Model-generated candidates require user confirmation.
